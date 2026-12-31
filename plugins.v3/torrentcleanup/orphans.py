"""仅回收不再与主种共享的 IYUU 辅种。手动预览不累计通过次数。"""
from collections import defaultdict
import time

from . import file_guard as guard
from .hr_labels import protection, protection_tags
from .patrol import STOPPED, full_hash, selected

MIN_GAP = 60
LEGACY_KEY = 'orphan_legacy_bindings'


class Hold(Exception):
    """证据不足，保留数据。"""


def origins(history, downloader, legacy=()):
    result = defaultdict(set)
    repeated = set()
    for record in history or []:
        if not full_hash(record.key) or not isinstance(record.value, list):
            continue
        for group in record.value:
            if not isinstance(group, dict) or group.get('downloader') != downloader:
                continue
            members = group.get('torrents')
            if isinstance(members, list):
                for h in members:
                    if full_hash(h):
                        h = h.lower()
                        if h in legacy and h in result:
                            repeated.add(h)
                        result[h].add(record.key.lower())
    # 重复成功记录可能对应多次添加，旧任务缺少逐次时间，不能选择其中一次。
    for h in repeated:
        result.pop(h, None)
    return result


def verified_site(checks):
    from app.sdk.plugin import PluginManager
    return PluginManager().run_plugin_method('HitAndRun', 'tracker_site', sorted({t['host'] for t in checks}))


def check_trackers(checks, sid):
    """所有 Tracker 都须上报成功、人数明确为零，并且助手确认同一站点。"""
    if not checks:
        raise Hold('没有可核验的 Tracker 上报记录')
    if any(x.get('success') is not True for x in checks):
        raise Hold('尚未确认所有 Tracker 上报成功')
    counts = [x.get('leeches') for x in checks]
    if any(type(n) is not int or n < 0 for n in counts):
        raise Hold('Tracker 已上报，但下载人数未知')
    if max(counts) > 0:
        # 多个 Tracker 可能返回相同的下载者，人数不能相加。
        raise Hold(f'Tracker 显示仍有 {max(counts)} 名下载者，暂不回收')
    try:
        confirmed = verified_site(checks)
    except Exception:
        raise Hold('读取 H&R 助手的站点识别结果失败') from None
    if type(confirmed) is not int:
        raise Hold('H&R 助手尚未确认站点，等待助手扫描后再核对 Tracker 映射')
    if confirmed != sid:
        raise Hold(f'站点识别不一致，种子清理识别为 #{sid}，H&R 助手识别为 #{confirmed}')


def quiet(t, now, hours, min_retention_hours):
    if t.get('state') not in {'queuedUP', 'stalledUP'} or t.get('force_start') is not False:
        raise Hold('仅回收未强制启动且处于排队或等待上传的辅种')
    if any(type(t.get(k)) is not int or t[k] != 0 for k in ('num_leechs', 'num_seeds', 'num_incomplete')):
        raise Hold('下载器仍有连接、下载需求或人数未知')
    if any(type(t.get(k)) is not int or t[k] != 0 for k in ('upspeed', 'dlspeed')):
        raise Hold('下载器仍在传输或速度未知')
    if any(type(t.get(k)) is not int or t[k] != 0 for k in ('downloaded', 'amount_left')):
        raise Hold('未确认辅种已完成且累计下载为零')
    if (any(type(t.get(k)) is not int or t[k] < 0 for k in
                   ('last_activity', 'added_on', 'completion_on', 'uploaded', 'completed', 'total_size'))
            or not 0 < t['added_on'] <= now or not 0 < t['completion_on'] <= now
            or not 0 < t['last_activity'] <= now
            or t['total_size'] <= 0 or t['total_size'] != t['completed'] or t.get('progress') != 1):
        raise Hold('时间、流量或文件大小记录不完整，无法确认完整复用')
    if now - max(t['added_on'], t['completion_on']) < min_retention_hours * 3600:
        raise Hold(f'从加入或完成的较晚时间算起，尚未达到最短保留时长 {min_retention_hours} 小时')
    if t['completion_on'] < t['added_on']:
        raise Hold('完成时间早于加入时间，保留任务待核验')
    if now - max(t['completion_on'], t['last_activity']) < hours * 3600:
        raise Hold(f'连续闲置还未满 {hours} 小时')


class Orphans:
    def __init__(self, gateway, cfg, read, save, stopped):
        self.gateway, self.cfg, self.read, self.save, self.stopped = gateway, cfg, read, save, stopped
        self.name = cfg.orphan_downloader
        self.legacy = set()
        self.bindings = {}

    def legacy_bindings(self, sources, current, automatic):
        """IYUU 无添加时间。只认领白名单中首次巡检所见的那一次，重加不继承。"""
        if not self.legacy:
            return {}
        stored = self.read(LEGACY_KEY)
        if stored is None:
            stored = {}
        bindings = dict(stored.get(self.name, {}))
        new = self.legacy - bindings.keys()
        for h in new:
            parents = sources.get(h, set())
            item = current.get(h)
            # 首次启用时不存在或归属不明，也不能自动认领将来的同哈希任务。
            bindings[h] = None
            if (len(parents) == 1 and item and type(item.get('added_on')) is int
                    and type(item.get('completion_on')) is int
                    and 0 < item['added_on'] <= item['completion_on'] <= time.time()):
                bindings[h] = [next(iter(parents)), item['added_on'], item['completion_on']]
        if automatic and new:
            self.save(LEGACY_KEY, {**stored, self.name: bindings})
            if (self.read(LEGACY_KEY) or {}).get(self.name) != bindings:
                raise Hold('历史辅种身份未能保存，暂停本轮回收')
        return bindings

    def references(self):
        owners = {}
        refs, ok = guard.download_references(self.gateway.helper, self.stopped, set(self.cfg.downloaders),
                                             self.cfg.mappings, owners=owners)
        if not ok:
            raise Hold('下载器引用未查全')
        names = defaultdict(set)
        for group in owners.values():
            for name, h in group:
                names[h.lower()].add(name)
        return refs, owners, names

    def inspect(self, h, main, snapshot, now, *, report_sites=None):
        refs, owners, names = snapshot
        if names.get(h) != {self.name} or main in names:
            raise Hold('主种仍在或同一辅种有多个持有者')
        row, item, checks = self.check_task(h, main, now, report_sites=report_sites)
        client = self.service.instance.qbc
        mappings = [(m.target, m.source) for m in self.cfg.mappings if m.downloader == self.name]
        mappings = mappings or self.service.config.path_mapping
        files = {}
        for f in client.torrents_files(torrent_hash=h):
            if f.get('progress') != 1 or not f.get('priority', 0) > 0:
                raise Hold('存在选集或未完成的文件')
            path = guard.mapped_path(item['save_path'], f['name'], mappings)
            identity = guard.identify(path, self.cfg.orphan_roots)
            keys = guard.references_for(path, identity)
            if (path in files or identity[2] != f['size'] or identity[4] != 1
                    or any(owners.get(k) != {(self.name, h)} for k in keys)):
                raise Hold('文件长度异常、存在其他任务引用或硬链接')
            reason = guard.loss_reason(path, self.cfg.orphan_roots, identity, refs - keys, True)
            if reason:
                raise Hold(reason)
            files[path] = list(identity)
        if not files or sum(f[2] for f in files.values()) != item['total_size']:
            raise Hold('文件清单不完整')
        return row, self.proof(row, item, checks, main, files)

    def check_task(self, h, main, now, *, report_sites=None):
        if self.gateway.service(self.name).instance.qbc is not self.service.instance.qbc:
            raise Hold('下载器连接已变化')
        row, = self.gateway.snapshot(self.name, hashes=[h])
        torrent = row.torrent
        legacy = h in self.legacy and torrent.tags == {'已整理'}
        if torrent.hash != h or torrent.downloader != self.name:
            raise Hold('下载器或任务身份发生变化')
        if not torrent.sites_complete or len(torrent.site_ids) != 1 or not selected(self.cfg, torrent):
            raise Hold('未确认唯一的巡检范围内站点')
        sid, = torrent.site_ids
        # 只回填本次报告，回收和复核仍各自读取现场数据。
        if report_sites is not None:
            report_sites.append(sid)
        if not (legacy or {'辅种'} <= torrent.tags <= {'辅种', '已整理'}):
            raise Hold('辅种标签不符合回收范围')
        if row.client_state in STOPPED:
            raise Hold('任务已暂停，保留任务和文件')
        if not torrent.completed or not torrent.healthy:
            raise Hold('任务未完成或下载器状态异常')
        if not self.gateway.sites.get(sid, {}).get('is_active'):
            raise Hold('站点未启用')
        checks = row.trackers.get(sid)
        check_trackers(checks, sid)
        client = self.service.instance.qbc
        item, = client.torrents_info(torrent_hashes=h)
        quiet(item, now, self.cfg.orphan_hours, self.cfg.orphan_min_retention_hours)
        tags = {v.strip() for v in item['tags'].split(',') if v.strip()}
        if (item['hash'] != h or item['added_on'] != row.added_at or tags != torrent.tags
                or item['uploaded'] != row.uploaded or item['state'] != row.client_state):
            raise Hold('任务身份、标签或活动状态发生变化')
        if h in self.legacy and self.bindings.get(h) != [main, item['added_on'], item['completion_on']]:
            raise Hold('历史辅种首次核验未通过或本次添加身份不符')
        reason = protection(row, True, protection_tags(), require_exempt=sid not in self.cfg.orphan_verified_sites,
                            require_verified=legacy or sid in self.cfg.orphan_verified_sites)
        if reason:
            raise Hold(reason)
        return row, item, checks

    def proof(self, row, item, checks, main, files):
        h, tags = row.torrent.hash, row.torrent.tags
        sid, = row.torrent.site_ids
        proof = dict(downloader=self.name, main=main, hash=h, site=sid, files=files,
                     tags=sorted(tags), hosts=sorted(t['host'] for t in checks),
                     hours=self.cfg.orphan_hours, roots=self.cfg.orphan_roots,
                     allow_verified=sid in self.cfg.orphan_verified_sites,
                     min_retention_hours=self.cfg.orphan_min_retention_hours,
                     **{k: item[k] for k in ('added_on','completion_on','last_activity','uploaded',
                                             'save_path','category','name','content_path','download_path')})
        return proof

    def reclaim(self, h, main, expected):
        # 不让下载器递归删除目录。先退出唯一目标，再次核实所有引用后逐文件处理。
        if self.stopped() or self.sources().get(h) != {main}:
            raise Hold('来源变化或巡检已停止')
        row, current = self.inspect(h, main, self.references(), time.time())
        if h in self.legacy and (self.read(LEGACY_KEY) or {}).get(self.name, {}).get(h) != self.bindings.get(h):
            raise Hold('历史辅种身份记录已变化')
        if self.sources().get(h) != {main}:
            raise Hold('辅种来源复核不一致')
        row, item, checks = self.check_task(h, main, time.time())
        if (current != expected or self.proof(row, item, checks, main, current['files']) != expected
                or self.gateway.service(self.name).instance.qbc is not self.service.instance.qbc or self.stopped()):
            raise Hold('复核期间任务或文件改变')
        if not self.gateway.apply(row.torrent, 'delete'):
            raise Hold('未确认任务退出，保留文件')
        for _ in range(5):
            if self.gateway.confirm(row.torrent, 'delete', []):
                break
            time.sleep(.2)
        else:
            raise Hold('未确认任务退出，保留文件')
        refs, _, names = self.references()
        if h in names or main in names:
            raise Hold('任务重新出现，保留文件')
        for path, expected in current['files'].items():
            reason = guard.loss_reason(path, self.cfg.orphan_roots, expected, refs, True)
            if reason or self.stopped():
                raise Hold(reason or '巡检已停止')
        for path, expected in current['files'].items():
            if self.stopped():
                raise Hold('巡检已停止')
            guard.remove_one(path, expected)

    def sources(self):
        return origins(self.read(plugin_id='IYUUAutoSeed'), self.name, self.legacy)

    def run(self, result, scheduled):
        cfg = self.cfg
        if not self.name or not cfg.use_hr or not cfg.orphan_roots:
            return
        automatic = scheduled and cfg.orphan_auto and cfg.patrol_enabled
        prior = self.read('orphan_review') or {}
        pending = {}
        try:
            if result['errors']:
                return
            self.service = self.gateway.service(self.name)
            if self.service.type != 'qbittorrent' or self.name == cfg.archive_target:
                raise Hold('只支持指定的非归档 qBittorrent 下载器')
            self.legacy = set(cfg.orphan_legacy_hashes) if cfg.orphan_legacy else set()
            sources = self.sources()
            if not sources:
                raise Hold('未读取到本下载器的 IYUU 成功记录')
            current = {t['hash']:t for t in self.service.instance.qbc.torrents_info()}
            self.bindings = self.legacy_bindings(sources, current, automatic)
            candidates = []
            for h, parents in sources.items():
                if len(parents) != 1 or h not in current or parents.intersection(current):
                    continue
                tags = {v.strip() for v in current[h]['tags'].split(',') if v.strip()}
                if '辅种' in tags or (h in self.legacy and tags == {'已整理'}):
                    candidates.append((h, next(iter(parents))))
            if not candidates:
                return
            snapshot = self.references()
            now, attempts = time.time(), 0
            for h, main in candidates:
                if self.stopped():
                    raise InterruptedError()
                t = current[h]
                report = dict(key=f'orphan:{self.name}:{h}', kind='遗留辅种', downloader=self.name,
                              hash=h, name=t['name'], site_ids=[], bytes=t['total_size'])
                result['items'].append(report)
                try:
                    _, proof = self.inspect(h, main, snapshot, now, report_sites=report['site_ids'])
                    old = prior.get(h, {})
                    if not automatic:
                        report['reason'] = '预览通过，手动检查不会退出任务或删除文件'
                    elif old.get('proof') != proof or not 0 < old.get('at', 0) <= now:
                        pending[h] = dict(proof=proof, at=now)
                        report.update(reason='闲置、无需求、文件独占且考核允许回收，等待下轮复核', due=now+MIN_GAP)
                    elif now < old['at'] + MIN_GAP or attempts >= cfg.orphan_limit:
                        pending[h] = old
                        report.update(reason='等待下轮定时复核', due=old['at']+MIN_GAP)
                    else:
                        attempts += 1
                        # 先消费本轮许可。中断后不能依靠旧许可再次执行。
                        self.save('orphan_review', {k:v for k,v in prior.items() if k != h})
                        prior.pop(h, None)
                        self.reclaim(h, main, proof)
                        report.update(kind='已回收遗留辅种', reason='已退出任务并删除独占文件')
                except Hold as exc:
                    report['reason'] = str(exc)
                except Exception:
                    report['reason'] = '现场复核或回收未完成，检查任务与文件'
        except Hold as exc:
            result['errors'].append(str(exc))
        except InterruptedError:
            raise
        except Exception as exc:
            result['errors'].append(f'遗留辅种复查未完成（{type(exc).__name__}），保留任务')
        finally:
            if scheduled and pending != prior:
                self.save('orphan_review', pending)
