"""只读核对同一刷流主种带来的 IYUU 辅种，不接管其他下载或全局 H&R 策略。"""

import re
from urllib.parse import urlsplit

from .guarded_cleanup import CleanupHold, iyuu_grace, number, retention_reason, seed_hold, tags


def _manifest(files):
    paths = {}
    for f in files:
        path, size = f['path'], f['size']
        if (not f['valid'] or not f['wanted'] or path in paths or not path
                or type(size) is not int or size < 0):
            raise ValueError('共享清单未完成或存在选集')
        paths[path] = size
    if not paths:
        raise ValueError('缺少共享文件清单')
    return paths


def _tracker_site(trackers, sites, manager):
    """只传递主机名给助手。宿主站点域名与助手结论有冲突时保留整组。"""
    hosts = set()
    for tracker in trackers:
        if tracker['tier'] == -1:
            continue
        url = urlsplit(tracker['url'])
        if url.scheme not in ('http', 'https', 'udp') or not url.hostname or url.username is not None:
            raise ValueError('辅种 Tracker 地址不明')
        hosts.add(url.hostname.rstrip('.'))
    if not hosts:
        raise ValueError('缺少真实 Tracker')
    hosts = sorted(hosts)
    sid = manager.run_plugin_method('HitAndRun', 'tracker_site', hosts)
    if type(sid) is not int or not any(site.id == sid and site.is_active for site in sites):
        raise ValueError('辅种不是单一已启用站点')
    for site in sites:
        domain = (site.domain or urlsplit(site.url).hostname or '').lower().removeprefix('www.').rstrip('.')
        if domain and site.id != sid and any(h == domain or h.endswith('.' + domain) for h in hosts):
            raise ValueError('辅种 Tracker 归属冲突')
    return sid, hosts


def _assessment(manager, row, name, sid, now):
    h, added = row['hash'], row['added_on']
    labels = tags(row)
    # 历史 IYUU 可能只留下“已整理”。完全没有来源标签的同哈希重加不予接管。
    if not labels.intersection({'已整理', '辅种'}) or labels.intersection({'保留', '勿删', '勿暂停'}):
        raise CleanupHold('缺少辅种来源标签或已手动保留', h)
    labels -= {'已整理', '辅种'}
    if labels:
        raise CleanupHold('辅种存在保护标签', h)
    result = manager.run_plugin_method('HitAndRun', 'assessment', name, h, added, [sid])
    if (not isinstance(result, dict) or result.get('can_reclaim') is not True
            or result.get('fresh') is not True or result.get('state') not in ('clear', 'released')
            or number(result.get('valid_until') or 0) <= now):
        raise CleanupHold('辅种个人考核尚未放行', h)
    return 'exempt' if result.get('exempt') is True else result['state']


def group_evidence(plugin, name, rows, files, hashes, now, trackers_by_hash=None, *, demand_checked=False, low_yield=False):
    """返回可重复比对的证据，不保存 Tracker URL、动态计时或核验剩余时间。"""
    try:
        return _group_evidence(plugin, name, rows, files, hashes, now, trackers_by_hash, demand_checked, low_yield)
    except ValueError:
        raise
    except Exception:
        raise ValueError('IYUU 辅种记录、下载器或站点核验不完整') from None


def _group_evidence(plugin, name, rows, files, hashes, now, trackers_by_hash, demand_checked, low_yield):
    from app.db.oper.site import SiteOper
    from app.sdk.plugin import PluginManager
    from app.sdk.services import DownloaderHelper

    if (getattr(plugin, '_global_iyuu_reclaim', False) is not True
            or getattr(plugin, '_global_cleanup_mode', None) != 'reclaim'):
        raise ValueError('未启用 IYUU 整组回收')
    keys = set(hashes)
    if (len(keys) < 2 or len(keys) != len(hashes)
            or any(rows[h]['hash'] != h or not re.fullmatch(r'[0-9a-f]{40}(?:[0-9a-f]{24})?', h)
                   for h in keys)):
        raise ValueError('共享组任务身份异常')
    mains = [h for h in keys if '刷流' in tags(rows[h])]
    if len(mains) != 1:
        raise ValueError('共享组没有唯一刷流主种')
    main, = mains
    members = sorted(keys - {main})
    history = plugin.get_data(key=main, plugin_id='IYUUAutoSeed') or []
    if not any(item.get('downloader') == name and isinstance(item.get('torrents'), list)
               and set(members) <= set(item['torrents']) for item in history):
        raise ValueError('缺少本下载器主种到辅种的 IYUU 成功记录')

    source = rows[main]
    manifest = _manifest(files[main])
    size = sum(manifest.values())
    hours = number(plugin._global_inactive_hours)
    grace_hours = getattr(plugin, '_global_iyuu_grace_hours', 0)
    # 旧版只有成功历史。新版另有本次添加身份时，不能让同哈希重加的任务借用旧记录。
    origins = plugin.get_data(key='reseed_origins', plugin_id='IYUUAutoSeed') if grace_hours else None
    if origins is not None and not isinstance(origins, dict):
        raise ValueError('IYUU 来源记录无效')
    for h in members:
        row = rows[h]
        if (row['added_on'] < source['added_on'] or
                ('辅种' not in tags(row) and row.get('downloaded') != 0)):
            raise CleanupHold('历史辅种记录与本次下载不符', h)
        if (row['save_path'] != source['save_path'] or row['category'] != source['category']
                or _manifest(files[h]) != manifest or size != row['total_size'] or size != source['total_size']):
            raise CleanupHold('共享组只有部分文件重合或分类不同', h)
        grace = iyuu_grace(row, grace_hours)
        origin_key = f'{name}:{h}'
        if grace and origins and origin_key in origins:
            origin = origins[origin_key]
            if (not isinstance(origin, dict) or origin.get('source_hash') != main
                    or origin.get('hash') != h or origin.get('downloader') != name
                    or origin.get('added_at') != row['added_on'] or origin.get('zero_verified') is not True):
                raise CleanupHold('IYUU 辅种添加身份或零下载校验不符', h)
        if grace and retention_reason(row, grace, now):
            raise CleanupHold(f'零流量辅种未满 {grace} 小时或完成时间不明', h)
        hold = seed_hold(row, {'inactive_hours': (grace or hours) if hours > 0 else 0}, now,
                         require_seed_time=False, demand_checked=demand_checked, low_yield=low_yield)
        if hold:
            raise CleanupHold(hold, h)

    manager = PluginManager()
    sites = SiteOper().list()
    if trackers_by_hash is None:
        qbc = DownloaderHelper().get_service(name=name).instance.qbc
        trackers_by_hash = {h: qbc.torrents_trackers(torrent_hash=h) for h in members}
    evidence = []
    for h in members:
        row = rows[h]
        try:
            sid, hosts = _tracker_site(trackers_by_hash[h], sites, manager)
        except (ValueError, KeyError, TypeError):
            raise CleanupHold('辅种 Tracker 未匹配到唯一启用站点', h) from None
        verdict = _assessment(manager, row, name, sid, now)
        identity = {field: row.get(field) for field in (
            'hash', 'name', 'category', 'added_on', 'completion_on', 'last_activity', 'uploaded',
            'downloaded', 'save_path', 'download_path', 'content_path', 'root_path', 'total_size')}
        identity.update(site_id=sid, hosts=hosts, tags=sorted(tags(row)), assessment=verdict)
        evidence.append(identity)
    return dict(main=main, members=members, evidence=evidence, inactive_hours=hours,
                grace_hours=grace_hours)
