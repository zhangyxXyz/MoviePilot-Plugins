"""只接收已核对的洗版关系。旧版退出、下载文件回收和媒体库入口互相独立。"""

import math
import time
from pathlib import Path

from .file_guard import identify, loss_reason, remove_one
from .hr_labels import blocked_tags, protection, protection_tags
from .patrol import full_hash, selected


class Hold(Exception):
    """保留操作原因，仅包含受控文案。"""


def require(condition, reason):
    if not condition:
        raise Hold(reason)


def evidence_files(record):
    """不按标题、媒体文件名或短哈希推断替代关系。"""
    old, new = record['old_hash'], record['new_hash']
    require(full_hash(old) and full_hash(new) and old.lower() != new.lower(), '新旧种子身份不明')
    require(record.get('media_key') and isinstance(record['files'], list) and record['files'],
            '缺少已核验的版本和文件关系')
    paths = {}
    for entry in record['files']:
        previous = entry['old_path']
        require(previous not in paths and previous != entry['new_path'], '替换关系重复或下载路径重合')
        require(all(isinstance(entry[k], str) and Path(entry[k]).is_absolute()
                    for k in ('old_path', 'new_path', 'library_path')), '文件关系缺少完整路径')
        paths[previous] = entry
    for field in ('new_path', 'library_path'):
        require(len({e[field] for e in paths.values()}) == len(paths), '多个旧文件指向同一新版，待人工核实')
    return paths


def library_identity(entry, new_file):
    """针对硬链接入库，复查下载数据和媒体库入口仍指向同一可读文件。"""
    library = Path(entry['library_path'])
    require(str(library) not in {entry['old_path'], entry['new_path']}, '库入口与下载路径重合')
    identity = identify(library, [library.parent])
    require(identity == new_file, '新版库入口与实际下载文件不一致')
    with library.open('rb') as source:
        require(source.read(1), '新版媒体不可读取')
    return list(identity)


def positive(row, now):
    """各站点需在本次启动、完成后成功上报。导入已完成文件时 doneDate 可为 0。"""
    if (not row.added_at or not row.started_at or row.completed_at is None
            or not row.torrent.site_ids or not row.torrent.sites_complete):
        return False
    since = max(row.added_at, row.started_at, row.completed_at, now - 7200)
    for sid in row.torrent.site_ids:
        reports = [s for s in row.trackers.get(sid, []) if s.get('time')]
        if not reports:
            return False
        latest = max(s['time'] for s in reports)
        if not since <= latest <= now or any(
                s.get('announced') is not True or s.get('success') is not True or s.get('timed_out') is not False
                for s in reports if s['time'] == latest):
            return False
    return True


def idle(row):
    return row.idle_peers and row.download_speed == 0 and row.upload_speed == 0


class Archive:
    """保存经过核验的连续观察起点与操作回执。预览绝不调用下载器写接口。"""

    def __init__(self, gateway, config, read, save, stopped):
        self.gateway = gateway
        self.config = config
        self.read, self.save, self.stopped = read, save, stopped
        self.labels = protection_tags()
        self.history = read('archive_receipts') or {}

    def load(self):
        raw = self.read('verified_upgrades', plugin_id='DownloadGuard')
        if raw is None:
            return {}
        require(isinstance(raw, dict), '洗版完成记录格式异常，保留旧任务和文件')
        return raw

    def inspect(self, record, now):
        paths = evidence_files(record)
        verified = float(record['verified_at'])
        require(math.isfinite(verified) and 0 < verified <= now, '缺少可信的完成时间')
        hashes = [record['old_hash'].lower(), record['new_hash'].lower()]
        rows = self.gateway.snapshot(self.config.archive_target, hashes=hashes)
        by_hash = {r.torrent.hash.lower(): r for r in rows}
        require(len(rows) == 2 and set(by_hash) == set(hashes), '新旧任务未同时存在于归档端')
        old, new = (by_hash[h] for h in hashes)
        for row in (old, new):
            t = row.torrent
            require(t.sites_complete and t.site_ids and selected(self.config, t)
                    and (self.config.all_sites or t.site_ids.issubset(self.config.site_ids)), '站点范围或归属不明确')
            require(t.completed and t.healthy and not row.has_error and row.client_state == '6'
                    and row.added_at and row.added_at <= now, '新旧任务需要完整且正常做种，暂停或异常时保留')
        require('转移做种' in old.torrent.tags, '没有旧任务归档来源，不能自动退出')
        require(not blocked_tags(new.torrent.tags, self.labels), '新版仍在交接、考核或手工保护中')
        require(positive(new, now), '等待新版在所有站点成功上报')
        deny = protection(old, self.config.use_hr, self.labels, require_verified=self.config.use_hr)
        require(not deny, deny)
        prior = self.gateway.inspect(old, blocks=False)
        replacement = self.gateway.inspect(new, blocks=False)
        for manifest in (prior, replacement):
            require(manifest.mapped and manifest.selected_complete and not manifest.temporary, '目录、临时文件或选集完整性待核验')
        require(prior.wanted == set(paths), '只替换了部分选集，保留旧任务和跨集分块')
        require({e['new_path'] for e in paths.values()}.issubset(replacement.wanted), '新版归档缺少对应选集')
        files = []
        for path, entry in sorted(paths.items()):
            source, dest = prior.files[path], replacement.files[entry['new_path']]
            require(source[:2] != dest[:2], '新旧版本实际指向相同文件')
            for field, observed in [('old_stamp', source), ('new_stamp', dest)]:
                require(entry.get(field) == list(observed[:4]), '文件与入库时记录的身份不同或缺少证明')
            old_link = entry.get('old_library')
            if old_link and old_link != entry['library_path']:
                require(old_link not in {path, entry['new_path']}, '旧库入口与下载路径重合')
                require(identify(old_link, [Path(old_link).parent]) == source, '旧库入口已变化，保留文件')
            else:
                old_link = ''
            files.append({'path': path, 'old_library': old_link, 'old': list(source), 'new': list(dest),
                          'library': library_identity(entry, dest)})
        proof = {'record': record, 'files': files, 'selected': sorted(replacement.wanted),
                 'added': [old.added_at, new.added_at], 'sites': [sorted(r.torrent.site_ids) for r in (old, new)],
                 'target': self.config.archive_target}
        return old, proof

    def file_checks(self, proof, skip_hash=None):
        """仅在数据回收预览和执行边界检查全量引用，避免日常扫盘。"""
        roots = self.config.archive_roots
        if not roots:
            return '未指定下载目录，保留文件'
        references, complete = self.gateway.references(self.stopped, skip_hash)
        for item in proof['files']:
            previous = item['old_library']
            if previous:
                if not self.config.retire_library:
                    return '旧库入口仍在使用，保留旧数据'
                reason = loss_reason(previous, self.config.library_roots, item['old'], references, complete, links=2)
                if reason:
                    return reason
            reason = loss_reason(item['path'], roots, item['old'], references, complete, links=2 if previous else 1)
            if reason:
                return reason
        return ''

    def _commit(self, key, status, reason):
        self.history[key] = {'status': status, 'reason': reason, 'time': time.time()}
        self.save('archive_receipts', self.history)
        require((self.read('archive_receipts') or {}).get(key) == self.history[key], '回执保存失败，停止操作')

    def execute(self, key, proof, allow_files):
        record = proof['record']
        require(self.load().get(key) == record, '替换关系已更新或回滚')
        old, fresh = self.inspect(record, time.time())
        require(fresh == proof and idle(old), '旧任务有连接、传输或现场已变化')
        require(not self.stopped(), '已停用，保留旧任务')
        self._commit(key, 'requested', '退出请求待核实，禁止自动重试')
        require(not self.stopped(), '已停用，保留旧任务')
        require(self.gateway.apply(old.torrent, 'delete') and self.gateway.confirm(old.torrent, 'delete', []),
                '退出结果待核实，保留全部下载数据')
        self._commit(key, 'retired', '已确认退出旧任务，保留数据')
        if not allow_files or self.stopped():
            return
        # 不把删除数据委托给下载器。旧任务确实已消失后再查一次全端引用。
        hold = self.file_checks(proof)
        require(not hold, hold)
        result = self.gateway.snapshot(self.config.archive_target, hashes=[record['new_hash']])
        require(len(result) == 1 and result[0].torrent.hash.lower() == record['new_hash'].lower()
                and result[0].added_at == proof['added'][1] and result[0].client_state == '6'
                and result[0].torrent.completed and not result[0].has_error and positive(result[0], time.time()),
                '新版归档状态变化，保留旧数据')
        current = self.gateway.inspect(result[0], blocks=False)
        require(sorted(current.wanted) == proof['selected'] and current.selected_complete,
                '新版选集变化，保留旧数据')
        paths = evidence_files(record)
        for item in proof['files']:
            path = item['path']
            require(not self.stopped() and self.load().get(key) == record, '已停用或发生回滚，保留剩余文件')
            entry = paths[path]
            require(identify(entry['new_path'], [Path(entry['new_path']).parent]) == tuple(item['new']),
                    '新版文件已变化，停止回收')
            library_identity(entry, tuple(item['new']))
            original = item['old']
            if item['old_library']:
                require(self.config.retire_library and identify(path, self.config.archive_roots) == tuple(original),
                        '旧数据身份发生变化，保留旧库入口')
                remove_one(item['old_library'], original, links=2)
                original = [*original[:4], 1]
                require(identify(path, self.config.archive_roots) == tuple(original), '退出旧库入口后身份变化')
            library_identity(entry, tuple(item['new']))
            if self.config.reclaim_files:
                require(not self.stopped(), '已停止，保留剩余文件')
                remove_one(path, original)
            library_identity(entry, tuple(item['new']))
        self._commit(key, 'reclaimed', '已退出旧任务并逐项回收旧文件' if self.config.reclaim_files else
                     '已退出旧任务并移除旧库入口，保留下载数据')

    def scan(self, *, automatic=False):
        cfg = self.config
        before = self.read('archive_candidates') or {}
        candidates, items, errors = {}, [], []
        try:
            data = self.load()
        except Hold as error:
            errors.append(str(error))
            data = {}
        if not cfg.archive_target or cfg.archive_target not in cfg.downloaders or not (cfg.all_sites or cfg.site_ids):
            errors.append('请指定归档下载器和站点范围')
        # 暂无已确认的替换关系是正常空结果。旧观察仍须清空，避免回滚后沿用。
        for key, record in (data.items() if not errors else []):
            if self.stopped():
                raise InterruptedError()
            now = time.time()
            item = {'key': key, 'kind': '保留', 'name': str(key), 'bytes': 0, 'files': []}
            items.append(item)
            try:
                item.update(name=str(record['media_key']), old_hash=record['old_hash'], new_hash=record['new_hash'])
                if key in self.history:
                    item.update(kind='操作回执', reason=self.history[key]['reason'])
                    continue
                old, proof = self.inspect(record, now)
                prior = before.get(key, {})
                same = prior.get('proof') == proof and 0 < prior.get('since', 0) <= now
                since = prior['since'] if same else now
                candidate = candidates[key] = {'since': since, 'proof': proof}
                due = since + cfg.grace_hours * 3600
                item.update(files=record['files'], since=since, due=due, site_ids=sorted(old.torrent.site_ids))
                if now < due:
                    item.update(kind='宽限期', reason='从入库、选集完整和成功上报均已核实时开始计时')
                    continue
                if not idle(old):
                    item.update(kind='保留', reason='旧任务有连接、传输或状态未知，暂缓退出')
                    continue
                hold = self.file_checks(proof, old.torrent.hash)
                if not hold:
                    item['bytes'] = sum(f['old'][2] for f in proof['files'])
                actions = [cfg.retire_task, cfg.retire_library, cfg.reclaim_files, cfg.library_roots, cfg.archive_roots]
                candidate.update(reviewed=True, files_ok=not hold, actions=actions)
                remove_files = cfg.reclaim_files or (cfg.retire_library and any(f['old_library'] for f in proof['files']))
                # 联动回收时，引用不明也要保留旧任务。仅退出任务的独立策略不删除文件。
                if remove_files and hold:
                    item.update(kind='保留', reason=hold)
                    continue
                item.update(kind='可退出旧任务', reason=hold or '未发现其他引用，可单独回收旧文件')
                # 到期先跑一轮完整预览。新开放的文件权限不能复用未知引用的预览。
                if (automatic and cfg.archive_enabled and cfg.retire_task and same and
                        prior.get('reviewed') and prior.get('actions') == actions
                        and (not remove_files or prior.get('files_ok'))):
                    self.execute(key, proof, remove_files)
                    item.update(kind='操作回执', reason=self.history[key]['reason'])
                    candidates.pop(key, None)
            except Exception as exc:
                why = str(exc) if isinstance(exc, Hold) else f'核对失败，保留数据（{type(exc).__name__}）'
                if key in self.history:
                    why = self.history[key]['reason'] + '。' + why
                    self._commit(key, self.history[key]['status'], why)
                item.update(kind='保留', reason=why)
                candidates.pop(key, None)
        if candidates != before:
            self.save('archive_candidates', candidates)
        return {'total': len(data), 'errors': errors, 'items': items}
