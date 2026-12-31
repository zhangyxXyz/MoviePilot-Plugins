"""辅种事后巡检。仅调用读取接口，不接管 IYUU 的队列和暂停状态。"""

import re
from collections import Counter, defaultdict
from itertools import combinations

from .hr_labels import protection, protection_tags


CHECKING = {'checkingDL', 'checkingUP', 'checkingResumeData', 'moving', '1', '2'}
STOPPED = {'pausedUP', 'stoppedUP', 'pausedDL', 'stoppedDL', '0'}
MISSING = {'missingFiles', 'error'}
STATES = {'0': '暂停', '1': '等待校验', '2': '校验中', '3': '下载排队',
          '4': '下载中', '5': '做种排队', '6': '做种中', 'stalledUP': '等待上传',
          'uploading': '上传中', 'queuedUP': '做种排队', 'forcedUP': '强制做种',
          'stoppedUP': '完成后暂停', 'pausedUP': '完成后暂停', 'missingFiles': '报缺文件'}


def full_hash(value):
    return isinstance(value, str) and bool(re.fullmatch(r'(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})', value))


def selected(config, torrent):
    return config.all_sites or bool(set(config.site_ids).intersection(torrent.site_ids))


def key(row):
    return row.torrent.downloader, row.torrent.hash.lower()


def announce(row):
    """qB 的工作状态不携带精确上报时间，不能补造。"""
    all_stats = [stat for stats in row.trackers.values() for stat in stats]
    if not all_stats:
        return '待核验', None
    # 某个 Tracker 刚成功不能掩盖其他 Tracker 的拒绝或超时。
    failed = [s for s in all_stats if s.get('success') is not True or s.get('timed_out')]
    if failed:
        stamp = max((s.get('time') or 0 for s in failed), default=0)
        return ('部分未成功' if len(failed) < len(all_stats) else '未确认成功'), stamp or None
    stamp = max(s.get('time') or 0 for s in all_stats)
    return ('成功', stamp) if stamp else ('工作中，时间未知', None)


def patrol(gateway, config, now, stopped):
    """先读取三端列表，只有重复、暂停、错误或可能复用的任务才展开文件。"""
    rows, errors = {}, set()
    if not config.downloaders or not (config.all_sites or config.site_ids):
        return {'items': [], 'errors': ['请选择下载器与站点范围'], 'total': 0}
    for name in config.downloaders:
        if stopped():
            raise InterruptedError()
        try:
            for row in gateway.snapshot(name, quick=True):
                rows[key(row)] = row
        except Exception:
            errors.add(f'{name} 未连接，无法核实跨端引用')
    counts = Counter(key(row)[1] for row in rows.values())
    candidates, paths, detailed = set(), defaultdict(set), {}
    for k, row in rows.items():
        torrent = row.torrent
        if row.client_state in CHECKING:
            continue
        if row.content_path:
            paths[row.content_path].add(k)
        if (counts[k[1]] > 1 or row.client_state in STOPPED | MISSING
                or row.has_error or row.archive_files_suspect or
                (torrent.completed and row.downloaded == 0 and not {'刷流', '转移做种', '辅种'}.intersection(torrent.tags))):
            candidates.add(k)
    for related in paths.values():
        if candidates.intersection(related):
            candidates.update(related)
    # 复用任务的伙伴也要查，即使它本身没有“辅种”标签。
    for name in config.downloaders:
        hashes = sorted(h for n, h in candidates if n == name)
        for i in range(0, len(hashes), 32):
            if stopped():
                raise InterruptedError()
            try:
                for row in gateway.snapshot(name, hashes=hashes[i:i+32]):
                    if key(row) in candidates and row.client_state not in CHECKING:
                        detailed[key(row)] = row
            except Exception:
                errors.add(f'{name} 候选读取失败，结果不完整')
    protection_labels = protection_tags()
    details, checks = {}, {}
    same, copies = defaultdict(list), defaultdict(set)
    for k, row in sorted(detailed.items()):
        if stopped():
            raise InterruptedError()
        t = row.torrent
        if not selected(config, t):
            continue
        complete_id = full_hash(t.hash) and t.sites_complete and t.site_ids
        if complete_id:
            for site in t.site_ids:
                if config.all_sites or site in config.site_ids:
                    same[(site, k[1])].append(k)
        manifest = gateway.inspect(row, blocks=(row.client_state in STOPPED or counts[k[1]] > 1))
        details[k] = manifest
        if manifest.mapped:
            for path in manifest.wanted.intersection(manifest.files):
                copies[manifest.files[path][:2]].add(k)
        result, stamp = announce(row)
        checks[k] = {
            'downloader': k[0], 'hash': k[1], 'id': row.task_id, 'added_at': row.added_at,
            'state': STATES.get(row.client_state, row.client_state),
            'announce': result, 'announce_at': stamp, 'files': manifest.describe(),
            'hr': protection(row, config.use_hr, protection_labels) or '无已知考核限制',
        }
    items = []

    def add(kind, keys, reason, site_ids=None):
        row = detailed[keys[0]]
        sites = sorted(row.torrent.site_ids if site_ids is None else site_ids)
        items.append({'key': f'{kind}:{sites}:' + '|'.join(n + ':' + h for n, h in keys),
                      'kind': kind, 'name': row.torrent.name, 'site_ids': sites,
                      'reason': reason, 'ends': [checks[k] for k in keys]})

    for (sid, _), holders in sorted(same.items()):
        for pair in combinations(holders, 2):
            add('重复持有', pair, '同站同哈希。排队不代表重复上报，先核对归档端选集和两端考核，保留任务及文件', [sid])
    shared = set()
    for holders in copies.values():
        for a, b in combinations(holders, 2):
            first, second = detailed[a].torrent, detailed[b].torrent
            if (first.sites_complete and second.sites_complete and first.site_ids and second.site_ids
                    and first.site_ids.isdisjoint(second.site_ids)):
                shared.update([a, b])
    for k, manifest in details.items():
        row = detailed[k]
        t = row.torrent
        if not t.sites_complete or not t.site_ids or not full_hash(t.hash):
            add('归属待核验', [k], '完整哈希或站点身份不明确，不判断重复')
        if (k in shared and '辅种' not in t.tags and row.downloaded == 0 and
                not t.tags.intersection({'刷流', '转移做种'})):
            add('来源待核实', [k], '发现跨站共用文件且无下载记录，保留任务，不自动补标签')
        if row.client_state in MISSING or row.has_error:
            add('下载器异常', [k], '检查临时文件、目录挂载与站点回报，保留下载数据')
        if row.client_state not in STOPPED:
            if (k[0] == config.archive_target and t.completed and row.client_state in {'5', '6'}
                    and (not manifest.mapped or not manifest.selected_complete)):
                reason = ('下载器显示完成，但选中文件缺失、长度不符或未完成。保留任务，不自动校验或补下载'
                          if manifest.mapped else '归档目录映射或文件清单待核实，不能认定文件丢失')
                add('归档文件待核验', [k], reason)
            continue
        if row.added_at and 0 <= now - row.added_at < config.pause_minutes * 60:
            continue
        if not manifest.mapped:
            add('文件待核验', [k], '路径映射、挂载或文件清单不明确，不能认定文件丢失')
        elif manifest.full and t.completed:
            add('完整但暂停', [k], '暂停原因未知，可能为手动操作。核对归属与考核后再决定，保持暂停')
        elif manifest.pieces is False or not manifest.selected_complete or len(manifest.wanted) < manifest.count:
            add('缺块或选集', [k], '不自动补下载，保持暂停')
        else:
            add('分块待核验', [k], '客户端未提供完整证据，保持暂停')
    return {'errors': sorted(errors), 'items': items, 'total': len(rows)}


def signature(item):
    """时间戳随上报更新，单独的时间变化不触发重复通知。"""
    return [item['kind'], item['reason'], item.get('due'), item.get('bytes'),
            [[end['state'], end['announce'], end['files'], end['hr']] for end in item.get('ends', [])]]


def changed(before, result):
    previous = {item['key']: signature(item) for item in before.get('items', [])}
    return [item for item in result['items'] if previous.get(item['key']) != signature(item)]
