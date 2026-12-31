"""刷流看板。收益和低上传量预览不能作为退种凭据。"""
import time
from collections import defaultdict

from app.sdk.logging import logger

from . import yield_stats
from .demand import KEY as DEMAND_KEY, MULTI_HOURS
from .guarded_cleanup import tags, iyuu_grace, low_yield_limit, LOW_IDLE_HOURS

HOUR = 3600


def _group_times(plugin, rows, main, members, task):
    """界面只估算最低保留和闲置，不推断个人考核和文件删除许可。"""
    hold, quiet, eligible = 0, 0, True
    minimum = getattr(plugin, '_global_min_retention_hours', 48)
    queued = getattr(plugin, '_global_queued_retention_hours', 168)
    grace = getattr(plugin, '_global_iyuu_grace_hours', 0)
    idle = getattr(plugin, '_global_inactive_hours', 0) or 0
    override = getattr(task, 'seed_inactivetime', None)
    eta, timed = 0, True
    for h in members:
        r = rows[h]
        added, done, last = (r.get(k) for k in ('added_on', 'completion_on', 'last_activity'))
        if r.get('amount_left') != 0 or not all(type(t) is int and t > 0 for t in (added, done, last)):
            return dict(hold_until=0, quiet_from=0, signals_ok=False, eta=0)
        short = iyuu_grace(r, grace) if h != main else 0
        hold = max(hold, max(added, done) + (short or minimum) * HOUR)
        if h == main and r.get('state') == 'queuedUP':
            hold = max(hold, done + queued * HOUR)
            timed = bool(queued)
        quiet = max(quiet, last, done)
        hours = override / 60 if h == main and override is not None else (short or idle)
        timed = timed and hours > 0
        eta = max(eta, hold, max(last, done) + hours * HOUR)
        if (r.get('state') != 'stalledUP' or {'保留', '勿删', 'H&R', 'H&R待核验'} & tags(r)
                or any(r.get(key) != 0 for key in ('num_incomplete', 'num_leechs', 'num_seeds', 'upspeed', 'dlspeed'))):
            eligible = False
    return dict(hold_until=hold, quiet_from=quiet, signals_ok=eligible, eta=int(eta) if timed else 0)


def groups_for(plugin, downloader, rows, files, shared):
    """按同一下载器的完整文件清单分组，部分重叠、同哈希重加和多主种不作归因。"""
    neighbors = defaultdict(set)
    for entry in shared:
        for h in entry['hashes']:
            neighbors[h].update(entry['hashes'])
    groups = []
    for task in plugin._task_configs.values():
        if not task.enabled or task.downloader != downloader:
            continue
        records = plugin._get_task_data(task.id, 'torrents') or {}
        for h in records.keys() & rows.keys():
            rec, row = records[h], rows[h]
            added = row.get('added_on')
            if (rec.get('deleted') or rec.get('task_id') != task.id or str(rec.get('site')) != str(task.site_id)
                    or '刷流' not in tags(row) or task.brush_tag not in tags(row) or not added
                    or abs((rec.get('time') or 0) - added) > 180 or rec.get('flow_added_at', added) != added):
                continue
            others = neighbors[h] - {h}
            if any('刷流' in tags(rows[k]) for k in others):
                continue
            manifest = {(f['path'], f['size']) for f in files[h]}
            size = sum(length for _, length in manifest)
            if not size or len(manifest) != len(files[h]) or size != row.get('total_size'):
                continue
            if any(rows[k].get('total_size') != size or len(files[k]) != len(manifest)
                   or {(f['path'], f['size']) for f in files[k]} != manifest for k in others):
                continue
            members = [h, *sorted(others)]
            title = str(row.get('name') or '')
            clean = '' if '/' in title or chr(92) in title else ' '.join(title.split())[:180]
            groups.append(dict(hash=h, hashes=members, name=clean, size=size, site=task.name,
                               **_group_times(plugin, rows, h, members, task)))
    return sorted(groups, key=lambda g: g['hash'])


def record(plugin, downloader, rows, files, shared, now):
    """不新增 qB 或站点请求，单个插件实例在一小时内直接跳过重复采样。"""
    try:
        if now < getattr(plugin, '_next_yield_sample', 0):
            return
        if not yield_stats.due(plugin, downloader, now):
            return
        groups = groups_for(plugin, downloader, rows, files, shared)
        main_count = sum('刷流' in tags(r) for r in rows.values())
        if yield_stats.sample(plugin, downloader, rows, groups, now, main_count=main_count):
            plugin._next_yield_sample = int(now) + HOUR
    except Exception as exc:
        plugin._next_yield_sample = int(now) + HOUR
        logger.warning(f'刷流收益采样失败，本次不计入收益统计（{type(exc).__name__}）')


def _tracker(entries, group, hours):
    parts = []
    for h in group['hashes']:
        entry = entries.get(h) or {}
        peak = entry.get('peak', 0)
        label = '主种' if h == group['hash'] else '辅种'
        messages = []
        if peak and hours:
            limit = max(hours, MULTI_HOURS if peak > 1 else 48)
            messages.append(f"峰值 {peak} 人，已观察 {entry.get('elapsed', 0) // HOUR}/{limit} 小时")
        if entry.get('zero_since'):
            messages.append('短时归零，等待复核')
        if entry.get('last_reason'):
            messages.append('上次中断 · ' + entry['last_reason'])
        if messages:
            parts.append(label + ' ' + '，'.join(messages))
    return ' / '.join(parts)


def _low(group, threshold, sampled, entries):
    if not threshold:
        return False, '低上传量预览已关闭'
    day = group['day']
    if not day['complete']:
        return False, '待积累完整的 24 小时样本'
    if not group.get('hold_until') or sampled < group['hold_until']:
        return False, '未完成或仍在保留期'
    if not group.get('signals_ok') or day['downloaded']:
        return False, '仍有需求、传输或保护标记'
    if not group.get('quiet_from') or sampled - group['quiet_from'] < LOW_IDLE_HOURS * HOUR:
        return False, '最近活动未满 6 小时'
    if not day['uploaded']:
        return False, '24 小时无上传，沿用常规检查'
    if day['uploaded'] >= threshold * 1024**2:
        return False, '上传量已达预览阈值'
    for h in group['hashes']:
        e = entries.get(h) or {}
        if (not e.get('signal') or e.get('peak') != 0 or e.get('paused') is not False
                or abs(sampled - e.get('last', 0)) > 2 * HOUR):
            return False, 'Tracker 待复核'
    return True, '符合初筛，仍须复核流量、考核和文件引用'


def overview(plugin):
    tasks = [t for t in plugin._task_configs.values() if t.enabled]
    names = {t.downloader for t in tasks}
    downloader = next(iter(names)) if len(names) == 1 else None
    data = yield_stats.report(plugin, downloader)
    threshold = getattr(plugin, '_global_low_yield_mib', 1)
    enabled = bool(low_yield_limit(plugin) and (getattr(plugin, '_global_inactive_hours', 0) or 0) > LOW_IDLE_HOURS)
    data.update(low_yield_mib=threshold, low_yield_reclaim=enabled,
                tracker_grace_hours=getattr(plugin, '_global_tracker_grace_hours', 0),
                candidates=[])
    for task in tasks:
        runs = plugin._get_task_data(task.id, 'runs') or []
        latest = next((run for run in runs if run.get('demand_counts')), None)
        if latest:
            data['candidates'].append(dict(site=task.name, at=latest['started_at'], enabled=task.demand_priority,
                                           **latest['demand_counts']))
    check = plugin.get_data('guard_last_run') or {}
    reasons = {r['hash']: r['reason'] for r in check.get('skip_details', [])}
    window = plugin.get_data(DEMAND_KEY) or {}
    entries = window.get('entries', {}) if window.get('downloader') == downloader else {}
    for group in data['groups']:
        group['reason'] = reasons.get(group['hash'], '')
        group['tracker_reason'] = _tracker(entries, group, getattr(plugin, '_global_stale_demand_hours', 0))
        group['low_candidate'], group['low_preview'] = _low(group, threshold, data['sampled_at'], entries)
        if enabled and group['low_candidate'] and any(
                t.name == group['site'] and getattr(t, 'seed_inactivetime', None) is not None for t in tasks):
            group['low_candidate'], group['low_preview'] = False, '站点已单独设置闲置时间'
    return data
