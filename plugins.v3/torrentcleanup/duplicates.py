"""只向已正常做种的归档端交接重复辅种。巡检不暂停任何一端，也不删除数据。"""

import math
import time

from .hr_labels import blocked_tags, protection, protection_tags
from .orphans import Hold, origins, verified_site
from .patrol import full_hash


class Duplicates:
    def __init__(self, gateway, cfg, read, save, stopped):
        self.gateway, self.cfg, self.read, self.save, self.stopped = gateway, cfg, read, save, stopped
        self.source, self.archive = cfg.duplicate_downloader, cfg.archive_target

    def history(self):
        return origins(self.read(plugin_id='IYUUAutoSeed'), self.source)

    def clients(self):
        source, archive = self.gateway.service(self.source), self.gateway.service(self.archive)
        if source.type != 'qbittorrent' or archive.type != 'transmission':
            raise Hold('仅支持从指定的 qBittorrent 交接给 Transmission')
        return source.instance.qbc, archive.instance.trc

    def exit_proof(self, h, sid, source, archive, labels):
        """仅退出同一账号的重复辅种。归档端不动，手工保护与交接中的标签始终生效。"""
        # 配置别名也不能把“勿删”等固定标签变成可忽略的 H&R 标签。
        hr = {tag for tag in labels if tag in {'H&R', 'H&R待核验'} or not blocked_tags({tag})}
        extra = source.torrent.tags - {'辅种', '已整理'}
        if extra - hr or blocked_tags(archive.torrent.tags - hr):
            return None
        try:
            from app.sdk.plugin import PluginManager
            verdict = PluginManager().run_plugin_method(
                'HitAndRun', 'duplicate_exit', self.source, self.archive, h,
                source.added_at, archive.added_at, sid)
        except Exception:
            return None
        if not isinstance(verdict, dict) or verdict.get('allowed') is not True:
            return None
        until, owned = verdict.get('valid_until'), verdict.get('owned')
        if (type(until) not in (int, float) or not math.isfinite(until) or until <= time.time()
                or not isinstance(owned, list) or not all(isinstance(t, str) for t in owned)
                or set(owned) != extra):
            return None
        return until, sorted(owned)

    def check(self, h, sid, ends):
        """每次读取两端同一任务。只有全部文件和分块完整才能替代源端。"""
        if not self.gateway.sites.get(sid, {}).get('is_active'):
            raise Hold('站点未启用')
        archive, = self.gateway.snapshot(self.archive, hashes=[h])
        source, = self.gateway.snapshot(self.source, hashes=[h])
        now = time.time()
        for row, name in ((source, self.source), (archive, self.archive)):
            t = row.torrent
            if (t.downloader != name or t.hash.lower() != h or not t.sites_complete or t.site_ids != {sid}
                    or not row.added_at or not row.completed_at or not 0 < row.added_at <= row.completed_at <= now
                    or row.added_at != ends[name].get('added_at') or row.task_id != ends[name].get('id')):
                raise Hold(f'{name} 的任务身份、完成时间或站点不确定')
            if not (t.completed and t.healthy and not row.has_error and row.total_size and row.download_speed == 0):
                raise Hold(f'{name} 仍在下载、任务未完整或下载器报错')
        if '辅种' not in source.torrent.tags or source.downloaded != 0:
            raise Hold('来源缺少辅种标签或有实际下载量')
        if (source.client_state not in {'stalledUP', 'queuedUP'} or source.force_start is not False
                or not source.idle_peers or source.upload_speed != 0):
            raise Hold('来源仍在传输、已暂停或受强制做种保护')
        if (archive.client_state != '6' or not archive.archive_verified or not archive.started_at
                or archive.total_size != source.total_size):
            raise Hold('归档端未正常做种、仍有未校验数据或任务大小不一致')

        # 不用“最近一次成功”替代全部 Tracker，曾成功但当前被拒绝的任务必须保留。
        checks = archive.trackers[sid]
        origin = source.trackers[sid]
        if not checks or not origin or {x['host'] for x in checks} != {x['host'] for x in origin}:
            raise Hold('两端 Tracker 域名不一致')
        if any(x['success'] is not True or x.get('message') for x in origin):
            raise Hold('辅种端 Tracker 尚有失败或冲突')
        since = max(archive.started_at, archive.completed_at, source.completed_at)
        for check in checks:
            if (check['success'] is not True or check['announced'] is not True or check['timed_out'] is not False
                    or str(check.get('message') or '').strip().lower() not in ('', 'success')):
                raise Hold('归档端仍有 Tracker 拒绝、超时或上报未确认')
            stamp = check['time']
            if not stamp or not since < stamp <= now or now - stamp > 60 * self.cfg.duplicate_max_age_minutes:
                raise Hold('等待所有归档 Tracker 在本次启动和双方完成后重新成功上报')
        resolved = verified_site(checks)
        if type(resolved) is not int or resolved != sid:
            raise Hold('H&R 助手尚未确认同一站点')

        proof = []
        for row in (archive, source):
            manifest = self.gateway.inspect(row, blocks=True)
            if (not manifest.full or manifest.temporary or
                    sum(f[2] for f in manifest.files.values()) != row.total_size):
                raise Hold(f'{row.torrent.downloader} 文件、选集或分块不完整，或存在临时文件')
            proof.append((row.path, row.completed_at, row.torrent.tags, manifest.files))
        labels = protection_tags()
        holds = []
        for row in (archive, source):
            reason = protection(row, True, labels, handoff=True)
            ends[row.torrent.downloader]['hr'] = reason or 'H&R 允许交接'
            if reason:
                holds.append(f'{row.torrent.downloader} · {reason}')
        if holds:
            permit = self.exit_proof(h, sid, source, archive, labels)
            if permit is None:
                raise Hold('，'.join(holds))
            proof.append(permit)
            ends[self.source]['hr'] = 'H&R 助手已核准仅退出重复辅种'
            ends[self.archive]['hr'] = '保留归档任务及原有保护'
        elif source.torrent.tags - {'辅种', '已整理'}:
            raise Hold('来源有其他标签，保留任务')
        proof.append((archive.started_at, source.uploaded, sorted(x['host'] for x in checks)))
        return source.torrent, proof

    def run(self, result, scheduled):
        cfg = self.cfg
        if not self.source or not self.archive or not cfg.use_hr or self.source == self.archive:
            return
        auto = scheduled and cfg.patrol_enabled and cfg.duplicate_auto
        candidates = [item for item in result['items'] if item['kind'] == '重复持有'
                      and {e['downloader'] for e in item['ends']} == {self.source, self.archive}]
        if not candidates:
            return
        try:
            history = self.history() if not result['errors'] else {}
        except Exception:
            history = {}
        attempted = 0
        for item in candidates:
            if self.stopped():
                raise InterruptedError()
            # 同一任务也可能出现在其他报告中，不修改其他用途的考核文案。
            item['ends'] = [dict(e) for e in item['ends']]
            ends = {e['downloader']: e for e in item['ends']}
            h = ends[self.source]['hash']
            sid, = item['site_ids']
            if (not full_hash(h) or h != ends[self.archive]['hash']
                    or not (cfg.all_sites or sid in cfg.site_ids)):
                continue
            try:
                if result['errors']:
                    raise Hold('本轮巡检不完整，保留任务')
                main = history.get(h)
                if not main or len(main) != 1 or h in main:
                    raise Hold('未确认唯一的 IYUU 辅种来源，保留任务')
                clients = self.clients()
                _, proof = self.check(h, sid, ends)
                if not auto:
                    item['reason'] = f'核对通过。可退出 {self.source} 的重复辅种并保留文件，本次仅预览'
                    continue
                if attempted >= cfg.duplicate_limit:
                    raise Hold('已达到本轮交接上限，等待下轮核对')
                if self.stopped():
                    raise InterruptedError()
                receipt = dict(source=self.source, archive=self.archive, hash=h, site=sid,
                               added_at=ends[self.source]['added_at'], at=time.time(), status='checking')
                # 保留最近一次操作，不按时间增长，也不在重启后重放。
                self.save('duplicate_last', receipt)
                if self.read('duplicate_last') != receipt or self.history().get(h) != main:
                    raise Hold('操作记录或辅种来源变化，保留任务')
                torrent, current = self.check(h, sid, ends)
                if current != proof or self.clients() != clients or self.stopped():
                    raise Hold('任务、文件或运行状态变化，保留任务')
                attempted += 1
                if not self.gateway.apply(torrent, 'delete') or not self.gateway.confirm(torrent, 'delete', []):
                    raise Hold('未确认来源任务退出，文件保留，下轮重新核对')
                item.update(kind='已交接辅种', reason=f'{self.archive} 已正常做种，仅退出 {self.source} 的重复任务，文件保留')
                self.save('duplicate_last', {**receipt, 'status': 'confirmed'})
            except Hold as exc:
                item['reason'] = str(exc)
            except InterruptedError:
                raise
            except Exception:
                item['reason'] = '交接结果未确认，请检查两端连接、任务和映射。未请求删除文件'
