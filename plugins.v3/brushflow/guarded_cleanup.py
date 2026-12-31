"""Capacity cleanup with alternative cumulative seed-time or inactivity criteria.

All qBittorrent tasks are inspected, including tasks without the brush tag.
Missing metadata fails closed. No background tagging race is used for protection.
"""
import hashlib
import json
import math
import os
import re
import time
from collections import defaultdict
from pathlib import Path

from .demand import DemandWindow, activity_reason, quiet_row, tracker_report

GIB = 1024 ** 3
REVISION = "20261231.2"
# 两个站点的五分钟检查可能紧挨着执行，不能当作两次独立确认。
REVIEW_GAP_SECONDS = 60
LOW_IDLE_HOURS = 6


def low_yield_limit(plugin):
    """仅在已启用文件回收的容量清理中，允许按小额上传缩短闲置时间。"""
    limit = getattr(plugin, '_global_low_yield_mib', 0)
    if (getattr(plugin, '_global_low_yield_reclaim', False) is True
            and getattr(plugin, '_global_proxy_delete', False) is True
            and getattr(plugin, '_global_cleanup_mode', '') == 'reclaim'
            and type(limit) is int and 0 < limit <= 1024):
        return limit
    return 0


def configured_hr_tags():
    from .hr_labels import protection_tags
    return protection_tags()


def tags(torrent):
    return {v.strip() for v in str(torrent.get("tags", "")).split(",") if v.strip()}


def number(value):
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise ValueError("Missing or invalid numeric metadata")
    return value



def optional_number(value):
    try:
        return number(value)
    except (ValueError, TypeError):
        return None


def match_rules(torrent, complete, required_hours, inactive_hours, now, policy,
                is_hr=False, promotion_expiry=None):
    """Original conditions remain alternatives, HR has its own time/ratio branch."""
    seed = optional_number(torrent.get("seeding_time"))
    ratio = optional_number(torrent.get("ratio"))
    ratio_target = policy.get("seed_ratio", 0)
    rules = []
    added = optional_number(torrent.get("added_on"))
    age = now - added if added is not None and 0 < added <= now else None
    if not complete:
        # Never use completed-seed conditions to delete an unfinished transfer.
        if policy.get("download_time", 0) and age is not None and age >= policy["download_time"] * 3600:
            rules.append(f"下载耗时达到 {policy['download_time']:g} 小时")
        expiry = optional_number(promotion_expiry)
        if policy.get("del_no_free") and expiry is not None and 0 < expiry <= now:
            rules.append("促销已过期且下载未完成")
        return rules
    if required_hours > 0 and seed is not None and seed >= required_hours * 3600:
        rules.append(f"累计做种达到 {required_hours:g} 小时")
    if inactive_hours > 0:
        last = optional_number(torrent.get("last_activity"))
        done = optional_number(torrent.get("completion_on"))
        if last is not None and last > 0 and done is not None:
            last = max(last, done)
            no_transfer = optional_number(torrent.get("upspeed")) == 0 and optional_number(torrent.get("dlspeed")) == 0
            if last <= now and now - last >= inactive_hours * 3600 and no_transfer:
                rules.append(f"连续未活动达到 {inactive_hours:g} 小时")
    if ratio_target and ratio is not None and ratio >= ratio_target:
        rules.append(f"分享率达到 {ratio_target:g}")
    uploaded = optional_number(torrent.get("uploaded"))
    if policy.get("seed_size", 0) and uploaded is not None and uploaded >= policy["seed_size"] * GIB:
        rules.append(f"上传量达到 {policy['seed_size']:g} GB")
    if (policy.get("seed_avgspeed", 0) and uploaded is not None and age and age > 0
            and seed is not None and seed >= 1800 and uploaded / age <= policy["seed_avgspeed"] * 1024):
        rules.append(f"平均上传速度低于 {policy['seed_avgspeed']:g} KB/s")
    return rules


POLICY_FIELDS = ("seed_ratio", "seed_size", "download_time", "seed_avgspeed", "hr_seed_time", "del_no_free")


def resolve_task_policy(plugin, task):
    """Resolve each field independently. Explicit false overrides; empty inherits."""
    def resolve(field, global_field=None):
        value = getattr(task, field, None)
        return getattr(plugin, "_global_" + (global_field or field), None) if value is None or value == "" else value
    policy = {key: resolve(key) for key in POLICY_FIELDS}
    for key in POLICY_FIELDS[:-1]:
        policy[key] = number(policy[key] or 0)
    policy["del_no_free"] = bool(policy["del_no_free"])
    policy['hr_seed_ratio'] = getattr(task, 'hr_seed_ratio', None)
    policy['hr_ratio_basis'] = getattr(task, 'hr_ratio_basis', 'client')
    hours = getattr(task, "min_seed_hours", None)
    if hours is None:
        hours = getattr(task, "seed_time", None) or None
    if hours is None:
        hours = getattr(plugin, "_global_min_seed_hours", None)
    policy["min_seed_hours"] = number(hours or 0)
    # 只有用户明确填写 0 时解除累计小时门槛。旧版未配置的任务仍然保留。
    policy["skip_seed_target"] = type(hours) in (int, float) and hours == 0
    policy["queue_hours"] = number(getattr(plugin, "_global_queued_retention_hours", 168))
    minutes = getattr(task, "seed_inactivetime", None)
    policy["custom_inactive"] = minutes is not None
    policy["inactive_hours"] = number(minutes) / 60 if minutes is not None else number(getattr(plugin, "_global_inactive_hours", None) or 0)
    policy["protected_tags"] = {v.strip() for v in str(resolve("delete_except_tags") or "").split(",") if v.strip()}
    return policy


def policies_by_hash(plugin, downloader_name):
    """Each recorded owner must pass its own effective policy before shared deletion."""
    result = defaultdict(list)
    for task in plugin._task_configs.values():
        if task.downloader == downloader_name:
            policy = resolve_task_policy(plugin, task)
            for h in (plugin._get_task_data(task.id, "torrents") or {}):
                result[h].append(policy)
    return dict(result)


def retention_reason(row, hours, now):
    """按下载器当前记录计算最早退出时间。最低保留期不作为独立清理理由。"""
    if type(hours) is not int or not 0 <= hours <= 87600:
        raise ValueError("最低保留时长无效")
    if not hours:
        return ""
    added, done = row.get("added_on"), row.get("completion_on")
    left, progress = row.get("amount_left"), row.get("progress")
    invalid = "加入或完成时间待核验"
    if (type(added) is not int or not 0 < added <= now or type(left) is not int or left < 0
            or type(progress) not in (int, float) or not 0 <= progress <= 1
            or (progress == 1) != (left == 0)):
        return invalid
    if left == 0:
        if type(done) is not int or not 0 < done <= now:
            return invalid
        added = max(added, done)
    if now - added < hours * 3600:
        return "主种或辅种未满最低保留期"
    return ""


def iyuu_grace(row, hours):
    """只筛选可能适用短观察期的副本。执行前还须由 group_evidence 核对归属和文件。"""
    if (type(hours) is int and 0 < hours <= 87600 and '辅种' in tags(row)
            and '刷流' not in tags(row) and row.get('progress') == 1 and row.get('amount_left') == 0
            and all(type(row.get(k)) is int and row[k] == 0 for k in ('downloaded', 'uploaded'))):
        return hours
    return 0


class CleanupHold(ValueError):
    """仅传递本地生成的跳过原因，不把客户端异常或 Tracker URL 写进报告。"""

    def __init__(self, reason, member=None):
        super().__init__(reason)
        self.member = member


def _skip(skipped, details, reason, rows, main, blocked=None, progress=None):
    """一次判定每组只计一次，保留本轮首个阻塞成员，时间只精确到整小时。"""
    skipped[reason] = skipped.get(reason, 0) + 1
    if len(details) >= 256:
        return

    def title(h):
        text = str(rows[h].get('name') or '')
        if '://' in text or '/' in text or '\\' in text:
            return ''
        return ' '.join(text.split())[:180]

    item = dict(reason=reason, hash=main, name=title(main))
    if blocked and blocked != main:
        item.update(member_hash=blocked, member_name=title(blocked))
    if progress:
        item['progress'] = progress
    details.append(item)


def _elapsed(label, seconds, hours):
    if seconds is None or seconds < 0:
        return f'{label}时间待核验'
    return f'{label} {int(seconds // 3600)}/{hours:g} 小时'


def _idle_progress(row, role, hours, now):
    last, done = optional_number(row.get('last_activity')), optional_number(row.get('completion_on'))
    return _elapsed(role + '连续闲置', now - max(last, done) if last and done else None, hours)


def _unmatched(row, role, complete, policy, now):
    if not complete:
        return role + '尚未完成，未达到未完成任务的清理条件'
    if activity := activity_reason(row):
        return role + activity
    if policy['inactive_hours'] > 0:
        return _idle_progress(row, role, policy['inactive_hours'], now)
    if policy['min_seed_hours'] > 0:
        return _elapsed(role + '累计做种', optional_number(row.get('seeding_time')), policy['min_seed_hours'])
    return role + '未达到站点设置的分享率、上传量或速度条件'


def build_plan(rows, files, min_hours, protected_hashes=(), protected_tags=(),
               required_tags=("刷流",), min_hours_by_hash=None, inactive_hours=0, now=None, policy=None, hr_hashes=(), promotion_expiries=None, task_policies=None, hr_decisions=None, hr_tags=(), always_protected_tags=(), iyuu_owners=(),
               min_retention_hours=0, iyuu_grace_hours=0, low_groups=None):
    """Pure planner. files maps hash to [{path, size, valid}], in canonical paths."""
    task_policies = task_policies or {}
    policy = dict(policy or {})
    for key in ("seed_ratio", "seed_size", "download_time", "seed_avgspeed", "hr_seed_time"):
        policy[key] = number(policy.get(key) or 0)
    hr_hashes = set(hr_hashes)
    hr_tags = set(hr_tags)
    promotion_expiries = promotion_expiries or {}
    required_tags, protected_tags = set(required_tags), set(protected_tags)
    protected_hashes = set(protected_hashes)
    min_hours = number(min_hours)
    inactive_hours = number(inactive_hours)
    now = number(time.time() if now is None else now)
    min_hours_by_hash = {h: number(v) for h, v in (min_hours_by_hash or {}).items()}
    if not required_tags or (min_hours <= 0 and not min_hours_by_hash and inactive_hours <= 0 and not any(policy.values()) and not task_policies):
        raise ValueError("At least one positive deletion criterion and selection tags are required")
    by_hash = {t["hash"]: t for t in rows}
    parent = {h: h for h in by_hash}

    def find(h):
        while parent[h] != h:
            parent[h] = parent[parent[h]]
            h = parent[h]
        return h

    owners, sizes = defaultdict(set), {}
    brush_hashes, brush_paths = set(), set()
    for h, t in by_hash.items():
        if not files.get(h):
            raise ValueError("Cannot establish shared-file ownership without full manifests")
        selected = required_tags.issubset(tags(t))
        if selected:
            brush_hashes.add(h)
        for f in files[h]:
            p, size = f["path"], int(number(f["size"]))
            if p in sizes and sizes[p] != size:
                raise ValueError("Conflicting sizes for a shared path")
            sizes[p] = size
            owners[p].add(h)
            if selected:
                brush_paths.add(p)
    for hashes in owners.values():
        hashes = list(hashes)
        for h in hashes[1:]:
            parent[find(h)] = find(hashes[0])
    groups = defaultdict(set)
    for h in by_hash:
        groups[find(h)].add(h)
    eligible, skipped, details = [], {}, []
    for hashes in groups.values():
        if not hashes.intersection(brush_hashes):
            continue
        selected = hashes & brush_hashes
        linked = (len(hashes) > 1 and len(selected) == 1 and selected == hashes.intersection(iyuu_owners))
        # 先检查主种，再按哈希检查关联任务，避免同一组在不同巡检中随机切换原因。
        main = min(selected)
        hold = ''
        for h in sorted(selected) + sorted(hashes - selected):
            row = by_hash[h]
            grace = iyuu_grace(row, iyuu_grace_hours) if linked and h not in selected else 0
            minimum = grace or min_retention_hours
            hold = retention_reason(row, minimum, now)
            if hold:
                role = '主种' if h in selected else ('零流量辅种' if grace else '辅种' if linked else '共享任务')
                progress = None
                if '最低保留期' in hold:
                    start = max(row['added_on'], row['completion_on']) if row['amount_left'] == 0 else row['added_on']
                    progress = _elapsed('已保留', now - start, minimum)
                    hold = f'最低保留期未满 {minimum} 小时'
                _skip(skipped, details, role + hold, by_hash, h if h in selected else main, h, progress)
                break
        if hold:
            continue
        short_idle = bool(low_groups and low_groups.get(main) == tuple(sorted(hashes))
                          and not any(p.get("custom_inactive") for p in task_policies.get(main, []))
                          and (linked or len(hashes) == 1))
        reason = None
        seed_times = []
        matched_rules = {}
        for h in sorted(selected if linked else hashes):
            role = '主种' if h in selected else '共享任务'
            t = by_hash[h]
            effective_tags = tags(t)
            effective = task_policies.get(h) or [{**policy, "min_seed_hours": min_hours_by_hash.get(h, min_hours),
                                                     "inactive_hours": inactive_hours, "protected_tags": protected_tags}]
            if h in protected_hashes or effective_tags.intersection(always_protected_tags) or any(effective_tags.intersection(p.get("protected_tags", protected_tags)) for p in effective):
                if activity := activity_reason(t):
                    reason = role + activity
                elif effective_tags & {"H&R", "H&R待核验"}:
                    reason = role + "有 H&R 保护标签，等待考核放行"
                elif effective_tags & {'保留', '勿删', '勿暂停'}:
                    reason = role + "有手动保护标签"
                elif t.get('state') in {'pausedUP', 'stoppedUP', 'pausedDL', 'stoppedDL'}:
                    reason = role + "已暂停"
                elif effective_tags.intersection(always_protected_tags) or any(
                        effective_tags.intersection(p.get("protected_tags", protected_tags)) for p in effective):
                    reason = role + "命中保护标签"
                else:
                    reason = role + "不在当前刷流托管范围或状态不可清理"
                break
            try:
                progress, left = number(t.get("progress")), number(t.get("amount_left"))
                complete = progress >= 1 and left == 0 and number(t.get("completion_on")) > 0
                incomplete = progress < 1 and left > 0
            except (ValueError, TypeError):
                reason = "缺少完成信息"
                break
            state = str(t.get("state", "")).lower()
            valid_state = (complete and state in {"uploading", "stalledup", "queuedup", "pausedup", "stoppedup", "forcedup"}) or (
                incomplete and state in {"downloading", "stalleddl", "queueddl", "pauseddl", "stoppeddl", "forceddl"})
            if not valid_state:
                reason = "任务状态异常或完成信息不一致"
                break
            if not all(f.get("valid", False) or (incomplete and f.get("path_safe", False)) for f in files[h]):
                reason = "文件状态或路径无法验证"
                break
            seed_time = optional_number(t.get("seeding_time")) or 0
            owner_rules = [match_rules(t, complete, p["min_seed_hours"],
                                       LOW_IDLE_HOURS if short_idle else p["inactive_hours"], now, p,
                                       h in hr_hashes or bool(tags(t) & hr_tags), promotion_expiries.get(h)) for p in effective]
            rules = sorted({rule for matches in owner_rules for rule in matches}) if all(owner_rules) else []
            if not rules:
                failed = next(p for p, matches in zip(effective, owner_rules) if not matches)
                reason = _unmatched(t, role, complete, failed, now)
                break
            matched_rules[h] = rules
            seed_times.append(seed_time)
        if reason:
            _skip(skipped, details, reason, by_hash, h if h in selected else main, h)
            continue
        all_paths = {f["path"] for h in hashes for f in files[h]}
        accounted_paths = all_paths.intersection(brush_paths)
        eligible.append({
            "hashes": sorted(hashes), "names": [by_hash[h]["name"] for h in sorted(hashes)],
            "bytes": sum(sizes[p] for p in accounted_paths),
            "paths": sorted(all_paths), "seed_seconds": min(seed_times),
            "matched_rules": matched_rules,
            "required_hours": {h: max(p["min_seed_hours"] for p in task_policies[h]) if task_policies.get(h) else min_hours_by_hash.get(h, min_hours) for h in sorted(hashes)},
        })
        if short_idle:
            eligible[-1]['low_yield'] = True
            matched_rules[main].append(f'整组小额上传，连续闲置至少 {LOW_IDLE_HOURS} 小时')
    eligible.sort(key=lambda g: (any(by_hash[h].get("upspeed", 0) for h in g["hashes"]),
                                 -g["seed_seconds"],
                                 max(optional_number(by_hash[h].get("last_activity")) or 0 for h in g["hashes"]),
                                 sum(optional_number(by_hash[h].get("uploaded")) or 0 for h in g["hashes"]), g["hashes"]))
    return {"total_bytes": sum(sizes[p] for p in brush_paths), "groups": eligible,
            "skipped": dict(skipped), "skip_details": details, "brush_count": len(brush_hashes)}


def manifest_for(qbc, row):
    """单独改名、变更选集不会改变顶层目录，退种前复读同一份文件清单。"""
    manifest = list(qbc.torrents_files(torrent_hash=row['hash']))
    if not manifest:
        raise ValueError("Cannot read complete file manifest")
    save_path = row.get("save_path")
    if not save_path or not os.path.isabs(save_path):
        raise ValueError("Missing absolute save path")
    files = []
    for f in manifest:
        name = f["name"]
        if not name or os.path.isabs(name) or ".." in Path(name).parts or ".." in Path(save_path).parts:
            raise ValueError("Unsafe torrent file path")
        canonical = os.path.normpath(os.path.join(save_path, name))
        files.append({"path": canonical, "size": f["size"], "valid": number(f.get("progress")) == 1,
                      "wanted": f.get("priority") in (1, 4, 6, 7), "path_safe": True})
    return files


def snapshot(qbc):
    """Read all manifests in one downloader's path namespace, including untagged reseeds."""
    rows = list(qbc.torrents_info())
    manifests = {t["hash"]: manifest_for(qbc, t) for t in rows}
    # Unknown newly added tasks cannot be omitted from shared-file ownership.
    fresh = list(qbc.torrents_info())
    def signature(ts):
        return {t["hash"]: (t.get("added_on"), t.get("save_path"), t.get("download_path"),
                            t.get("content_path"), t.get("root_path")) for t in ts}
    if len(manifests) != len(rows) or len(rows) != len(fresh) or signature(fresh) != signature(rows):
        raise RuntimeError("Task ownership changed during manifest collection")
    return fresh, manifests


def protected_brush_hashes(plugin, downloader_name):
    protected, managed = set(), set()
    for task in plugin._task_configs.values():
        if task.downloader != downloader_name:
            continue
        records = plugin._get_task_data(task.id, "torrents") or {}
        managed.update(h for h,r in records.items() if not r.get("deleted") and r.get("task_id") == task.id)
        for h, record in records.items():
            if not task.enabled or not task.proxy_delete:
                protected.add(h)
    return protected, managed



def minimum_hours_by_hash(plugin, downloader_name):
    """Resolve task ownership from persisted records; overlapping owners take the maximum."""
    result = {}
    for task in plugin._task_configs.values():
        if task.downloader != downloader_name:
            continue
        value = getattr(task, "min_seed_hours", None)
        if value is None or value == "":
            continue
        hours = number(value)
        if hours <= 0:
            continue
        for h in (plugin._get_task_data(task.id, "torrents") or {}):
            result[h] = max(result.get(h, 0), hours)
    return result



def policy_metadata(plugin, downloader_name):
    hr_hashes, expiry_values = set(), defaultdict(list)
    for task in plugin._task_configs.values():
        if task.downloader != downloader_name:
            continue
        for h, record in (plugin._get_task_data(task.id, "torrents") or {}).items():
            if record.get("hit_and_run") or task.site_hr_active:
                hr_hashes.add(h)
            # All recorded owners must have a known expiry, then use the latest one.
            expiry = None
            if resolve_task_policy(plugin, task)["del_no_free"]:
                parsed = plugin._promotion_expiry_at(record.get("freedate"), task.timezone_offset)
                expiry = parsed.timestamp() if parsed else None
            expiry_values[h].append(expiry)
    expiries = {h: max(values) for h, values in expiry_values.items() if values and all(v is not None for v in values)}
    return hr_hashes, expiries


def seed_hold(row, policy, now, *, require_seed_time=True, demand_checked=False, low_yield=False):
    """返回阻止整组回收的首个条件。累计做种、排队和闲置各自计时。"""
    role = '主种' if require_seed_time else '辅种'
    if activity := activity_reason(row):
        return role + activity
    if not quiet_row(row, now) or type(row.get('seeding_time')) is not int or row['seeding_time'] < 0:
        return role + '状态或做种统计不完整'
    if row['num_incomplete'] and not demand_checked:
        return role + '存在未核对的下载需求'
    if require_seed_time:
        if policy.get('skip_seed_target'):
            if row['state'] == 'queuedUP':
                if not policy['queue_hours']:
                    return '排队主种按设置始终保留'
                elapsed = now - row['completion_on']
                if not 0 < policy['queue_hours'] * 3600 <= elapsed:
                    return _elapsed('排队主种自完成起已保留', elapsed, policy['queue_hours'])
        elif not 0 < policy['min_seed_hours'] * 3600 <= row['seeding_time']:
            if not policy['min_seed_hours']:
                return '主种未配置累计做种目标'
            return _elapsed('主种累计做种', row['seeding_time'], policy['min_seed_hours'])
    if not policy['inactive_hours'] > 0:
        return role + '未设置连续闲置时长'
    idle = min(policy['inactive_hours'], LOW_IDLE_HOURS) if low_yield else policy['inactive_hours']
    if now - max(row['last_activity'], row['completion_on']) < idle * 3600:
        return _idle_progress(row, role, idle, now)
    return ''


def execute(plugin, *, dry_run=False, request=None):
    """Run one capacity cycle; this is the only deletion path in guarded mode."""
    from app.sdk.services import DownloaderHelper
    min_hours = number(plugin._global_min_seed_hours or 0)
    inactive_hours = number(getattr(plugin, "_global_inactive_hours", None) or 0)
    limits = [number(v) for v in str(plugin._global_delete_size_range).split("-")]
    low, high = limits[0], limits[-1]
    if not 0 < low < high:
        raise ValueError("Invalid capacity/minimum-time settings")
    enabled_tasks = [t for t in plugin._task_configs.values() if t.enabled]
    downloader_names = {t.downloader for t in enabled_tasks}
    if len(downloader_names) != 1:
        raise ValueError("Minimum-time shared-file protection currently requires a single downloader")
    downloader_name = next(iter(downloader_names))
    required = {"刷流"}
    protected_tags = {v.strip() for v in str(getattr(plugin, "_global_delete_except_tags", "MOVIEPILOT,H&R") or "").split(",") if v.strip()}
    policy = {key: getattr(plugin, f"_global_{key}", None) for key in
              ("seed_ratio", "seed_size", "download_time", "seed_avgspeed", "hr_seed_time", "del_no_free")}
    helper = DownloaderHelper()
    service = helper.get_service(name=downloader_name)
    if not service or not getattr(service.instance, "qbc", None):
        raise RuntimeError("Guarded cleanup requires an available qBittorrent downloader")
    qbc = service.instance.qbc

    from .file_guard import download_references, identify, loss_reason, mapped_path, remove_one

    mode = getattr(plugin, '_global_cleanup_mode', 'preview')
    if mode not in {'preview', 'retire', 'reclaim'}:
        mode = 'preview'
    roots = getattr(plugin, '_global_cleanup_roots', []) or []
    if not isinstance(roots, list) or not all(
            os.path.isabs(path) and len(Path(path).parts) >= 2 and '..' not in Path(path).parts for path in roots):
        raise ValueError('请指定刷流下载目录的绝对路径')
    roots = list(roots)
    mappings = [tuple(pair) for pair in (getattr(service.config, 'path_mapping', None) or [])]
    retention = getattr(plugin, '_global_min_retention_hours', 48)
    grace = getattr(plugin, '_global_iyuu_grace_hours', 0)
    thresholds = plugin._global_delete_size_range
    reclaim = mode == 'reclaim'
    linked = reclaim and getattr(plugin, '_global_iyuu_reclaim', False) is True

    hours = getattr(plugin, '_global_stale_demand_hours', 0)
    tracker_grace = getattr(plugin, '_global_tracker_grace_hours', 0)
    low_limit = low_yield_limit(plugin)
    queued = getattr(plugin, '_global_queued_retention_hours', 168)
    window = DemandWindow(plugin, downloader_name, hours=hours, read_only=dry_run or not reclaim)
    if request and (dry_run or not reclaim or not getattr(plugin, '_global_on_demand_cleanup', False)):
        return 0

    def active():
        if (hours != getattr(plugin, '_global_stale_demand_hours', 0)
                or tracker_grace != getattr(plugin, '_global_tracker_grace_hours', 0)
                or low_limit != low_yield_limit(plugin)
                or queued != getattr(plugin, '_global_queued_retention_hours', 168)
                or request and not plugin._global_on_demand_cleanup):
            return False
        if (retention != getattr(plugin, '_global_min_retention_hours', 48)
                or grace != getattr(plugin, '_global_iyuu_grace_hours', 0)):
            return False
        return plugin._enabled and (
            not reclaim or (
                getattr(plugin, '_global_proxy_delete', None) is True
                and plugin._global_cleanup_mode == mode and plugin._global_delete_size_range == thresholds
                and (not linked or plugin._global_iyuu_reclaim is True)
                and plugin._global_cleanup_roots == roots
                and [tuple(pair) for pair in (service.config.path_mapping or [])] == mappings
                and service.instance.qbc is qbc
                and all(plugin._task_configs.get(task.id) is task and task.enabled for task in enabled_tasks)
            )
        )

    fixed_tags = {'保留', '勿删', 'H&R', 'H&R待核验', '辅种', '待校验', '待恢复',
                           '刷流异常', '刷流过期', '刷流停滞', '转移待上报', '转移待核对',
                           '转移校验中', '转移已暂停', '转移做种', '勿暂停'}

    fixed_tags.update(t.strip() for t in re.split(r'[,，\n]', getattr(plugin, '_global_hr_tags', '') or '') if t.strip())

    def small_uploads(by_hash):
        if not low_limit or inactive_hours <= LOW_IDLE_HOURS:
            return {}
        from .yield_stats import low_uploads
        now = time.time()
        # 只对确实受常规闲置时间阻挡的组尝试例外。常规清理继续用原 Tracker 规则。
        result = {}
        for main, keys in low_uploads(plugin, downloader_name, by_hash, low_limit, now).items():
            if not all(by_hash[h].get('state') == 'stalledUP' and quiet_row(by_hash[h], now)
                       and not by_hash[h]['num_incomplete'] for h in keys):
                continue
            idle = {h: now - max(by_hash[h]['last_activity'], by_hash[h]['completion_on']) for h in keys}
            if min(idle.values()) >= LOW_IDLE_HOURS * 3600 and any(
                    elapsed < inactive_hours * 3600 and (h == main or not iyuu_grace(by_hash[h], grace))
                    for h, elapsed in idle.items()):
                result[main] = keys
        return result

    def current():
        rows, files = snapshot(qbc)
        by_hash = {t['hash']: t for t in rows}
        low_groups = small_uploads(by_hash)
        protected, managed = protected_brush_hashes(plugin, downloader_name)
        protected.update(t['hash'] for t in rows if t['hash'] not in managed or '刷流' not in tags(t)
                         or t.get('state') not in {'stalledUP', 'queuedUP', 'uploading', 'forcedUP'}
                         or t.get('upspeed') != 0 or t.get('dlspeed') != 0 or activity_reason(t)
                         or any(label.startswith('MP转移1/') for label in tags(t)))
        helper_tags = configured_hr_tags()
        plan = build_plan(rows, files, min_hours, protected, protected_tags, required,
                          task_policies=policies_by_hash(plugin, downloader_name), low_groups=low_groups,
                          inactive_hours=inactive_hours, policy=policy,
                          always_protected_tags=fixed_tags | helper_tags, iyuu_owners=managed if linked else (),
                          min_retention_hours=retention, iyuu_grace_hours=grace)
        return plan, by_hash, files

    def check_demand(rows, hashes, main, low_yield=False):
        # 对全部成员复核，即使一项已阻止退出，也要暂停或作废其他成员过期的观察记录。
        checks, reasons = {}, []
        for h in [main, *(k for k in hashes if k != main)]:
            try:
                checks[h] = list(qbc.torrents_trackers(torrent_hash=h))
            except Exception:
                checks[h] = None
            reason = window.reason(rows[h], checks[h], now=time.time())
            if low_yield and not reason:
                report = tracker_report(checks[h], rows[h]['num_incomplete'])
                if report.error or report.updating or report.count:
                    reason = 'Tracker 未确认无人下载，不能使用小额上传例外'
            if reason:
                role = '主种' if h == main else '辅种'
                label = f'{role} {reason}' if reason.startswith('Tracker') else role + reason
                reasons.append(CleanupHold(label, h))
        if reasons:
            raise reasons[0]
        return checks

    def affiliates(rows, files, hashes, checks, low_yield):
        from .iyuu_group import group_evidence
        return group_evidence(plugin, downloader_name, rows, files, hashes, time.time(), trackers_by_hash=checks,
                              demand_checked=True, low_yield=low_yield)

    def prove(group, rows, files):
        hashes = group['hashes']
        mains = [key for key in hashes if '刷流' in tags(rows[key])]
        if len(mains) != 1:
            raise CleanupHold('共享组无法确定唯一刷流主种，保留整组')
        main = mains[0]
        if len(hashes) > 1 and not linked:
            raise ValueError('存在共享任务，保留整组')
        h = main
        row = rows[h]
        short_idle = group.get('low_yield', False)
        checks = check_demand(rows, hashes, main, short_idle) if reclaim else None
        owners = verified_owners(plugin, downloader_name, row, reclaim=reclaim, demand_checked=reclaim,
                                 low_yield=short_idle)
        if not owners:
            raise CleanupHold('主种没有匹配的刷流托管记录')
        if not mappings or mode == 'reclaim' and not roots:
            raise ValueError('缺少下载目录映射或回收范围')
        local_roots = roots or [local for local, _ in mappings]
        identities = {}
        for file in files[h]:
            if not file['valid'] or not file['wanted']:
                raise ValueError('文件未选或未完整，保留任务')
            rel = str(Path(file['path']).relative_to(row['save_path']))
            path = mapped_path(row['save_path'], rel, mappings)
            identity = identify(path, local_roots)
            if identity[2] != file['size'] or path in identities:
                raise ValueError('清单长度错误或存在重复路径')
            identities[path] = identity
        proof = [h, row['added_on'], row['save_path'], sorted(tags(row)), owners, identities,
                 group['matched_rules'], sorted(roots), mode, retention, row.get('completion_on')]
        evidence = None
        if reclaim:
            if group['bytes'] != row['total_size']:
                raise ValueError('文件清单或远端下载状态待核验')
            if len(hashes) > 1:
                evidence = affiliates(rows, files, hashes, checks, short_idle)
                group.update(main=main, members=evidence['members'])
                for key in evidence['members']:
                    group['matched_rules'][key] = ['IYUU 辅种整组闲置']
                    group['required_hours'][key] = 0
                proof.append(evidence)
            # 即使速度已归零，两次检查间发生的流量、换路径或重新完成也会取消上次放行。
            proof.extend([thresholds, hours, queued, downloader_name, mappings, row['downloaded'], row['uploaded'],
                          row['last_activity'], row['completion_on'], row['name'], row.get('content_path'),
                          row.get('download_path'), row.get('category')])
            if timing := window.proof(hashes):
                proof.append(timing)
            if short_idle:
                proof.append(['low_yield', low_limit, inactive_hours, LOW_IDLE_HOURS])
        digest = hashlib.sha256(json.dumps(proof, sort_keys=True).encode()).hexdigest()
        return h, digest, identities, evidence

    preview_index = None

    def data_guard(hashes, identities, *, preview=False, retired=False):
        nonlocal preview_index
        if preview and preview_index is not None:
            owners, complete = preview_index
        else:
            owners = {}
            _, complete = download_references(helper, lambda: not active(), [downloader_name], owners=owners)
            if preview:
                preview_index = owners, complete
        # 其他客户端的同哈希、退种后又被重新添加的任务也要保护。
        expected_owners = set() if retired else {(downloader_name, key) for key in hashes}
        observed = {owner for holders in owners.values() for owner in holders if owner[1] in hashes}
        if not complete or observed != expected_owners:
            return '跨下载器归属已变化或引用不完整'
        references = {ref for ref, holders in owners.items() if holders != expected_owners}
        for path, expected in identities.items():
            if len(hashes) > 1 and not retired:
                if (owners.get('path:' + path) != expected_owners
                        or owners.get(f'inode:{expected[0]}:{expected[1]}') != expected_owners):
                    return '组内文件引用不一致'
            reason = loss_reason(path, roots, expected, references, complete)
            if reason:
                return reason
        return ''

    def may_exit(before, manifests, group, main, exited, reviewed):
        # 在耗时的全端检查和每次退种后重新读取。新连接或新任务会终止本组操作。
        keys = [key for key in group['hashes'] if key not in exited]
        short_idle = group.get('low_yield', False)
        fields = ('tags', 'save_path', 'content_path', 'download_path', 'root_path', 'added_on',
                  'state', 'upspeed', 'dlspeed', 'amount_left', 'completion_on', 'last_activity',
                  'downloaded', 'uploaded', 'category', 'name', 'total_size', 'force_start',
                  'completed', 'progress', 'num_leechs', 'num_seeds', 'num_incomplete')

        def live_rows():
            latest = list(qbc.torrents_info())
            by_hash = {t['hash']: t for t in latest}
            if len(by_hash) != len(latest) or set(by_hash) != set(before) - exited:
                raise ValueError('下载器任务已变化')
            for key in keys:
                row = by_hash[key]
                if (activity_reason(row) or (reclaim and not quiet_row(row, time.time()))
                        or any(row.get(k) != before[key].get(k) for k in fields)):
                    if reclaim:
                        check_demand(by_hash, keys, main)
                    raise ValueError('任务状态或传输统计已变化')
            return by_hash

        try:
            by_hash = live_rows()
            for key in keys:
                row = by_hash[key]
                short = iyuu_grace(row, grace) if linked and key != main else 0
                if retention_reason(row, short or retention, time.time()):
                    return False
                if reclaim and manifest_for(qbc, row) != manifests[key]:
                    return False
            if short_idle:
                # 已退出的副本仍计入整组流量，不能在逐个退种时缩小统计范围。
                if small_uploads({**before, **by_hash}).get(main) != tuple(group['hashes']):
                    return False
            checks = check_demand(by_hash, keys, main, short_idle) if reclaim else None
            if len(keys) > 1:
                evidence = affiliates(by_hash, manifests, keys, checks, short_idle)
                previous = [item for item in reviewed['evidence'] if item['hash'] not in exited]
                if evidence['main'] != main or evidence['evidence'] != previous:
                    return False
            if not verified_owners(plugin, downloader_name, by_hash[main], reclaim=reclaim, demand_checked=reclaim,
                                   low_yield=short_idle):
                return False
            # 查询 Tracker 缓存及核对个人考核期间，原先无连接的任务也可能已开始传输。
            live_rows()
            return active()
        except CleanupHold as exc:
            record_hold(group, exc)
            return False
        except Exception:
            return False

    def record_hold(group, exc):
        main = next(h for h in group['hashes'] if '刷流' in tags(rows[h]))
        _skip(report['skipped'], report['skip_details'], str(exc), rows, main,
              exc.member if isinstance(exc, CleanupHold) else None)

    plan, rows, files = current()
    shared = shared_rows(rows, files)
    if hours and not dry_run and reclaim:
        observed = {h for h, row in rows.items() if '刷流' in tags(row)}
        if linked:
            observed.update(h for item in shared for h in item['hashes'])
        window.observe({h: rows[h] for h in observed}, qbc, now=time.time())
    if not dry_run and not request and mode != 'preview':
        # 只复用定时巡检的完整快照。收益统计不参与资格判断，也不阻断原有清理。
        from .flow_insights import record
        record(plugin, downloader_name, rows, files, shared, time.time())
    # 按需观察和定时清理独立，低于水位的常规巡检不能抹掉按需复核。
    report_key = 'guard_admission' if request else 'guard_last_run'
    previous = plugin.get_data(report_key) or {}
    pending = plugin.get_data('guard_pending') or (plugin.get_data('stall_pending') if reclaim else None) or {}
    report = {'revision': REVISION, 'started_at': time.strftime('%Y-%m-%d %H:%M:%S'),
              'before_gb': round(plan['total_bytes'] / GIB, 3), 'min_hours': min_hours,
              'min_retention_hours': retention, 'iyuu_grace_hours': grace if linked else 0,
              'inactive_hours': inactive_hours, 'condition_mode': 'any', 'policy': policy,
              'high_gb': high, 'low_gb': low, 'deleted': [], 'skipped': plan['skipped'],
              'mode': mode, 'groups': [], 'reviewed': {}, 'shared': shared, 'skip_details': plan['skip_details']}
    if reclaim:
        report.update(condition_mode='both', reviewed_since={})
    if request:
        report.update(shortfall_bytes=request.shortfall, trigger='admission')
    if not request and plan['total_bytes'] < high * GIB:
        report['status'] = 'below_threshold'
    elif pending:
        report.update(status='verification_failed', pending=pending)
    else:
        for group in plan['groups']:
            try:
                h, digest, identities, _ = prove(group, rows, files)
                if reclaim:
                    deny = data_guard(group['hashes'], identities, preview=True)
                    if deny:
                        record_hold(group, deny)
                        continue
                    since = (previous.get('reviewed_since') or {}).get(h)
                    now = time.time()
                    same = (previous.get('revision') == REVISION and previous.get('mode') == mode
                            and previous.get('reviewed', {}).get(h) == digest)
                    report['reviewed_since'][h] = since if same and type(since) in (int, float) and 0 < since <= now else now
                report['reviewed'][h] = digest
                # 不持久化每秒变化的累计计时，避免同一候选反复写盘。
                report['groups'].append({k: v for k, v in group.items() if k != 'seed_seconds'})
            except CleanupHold as exc:
                record_hold(group, exc)
            except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
                # 下载器和文件系统的原始错误可能含密钥或绝对路径，仅展示已知的本地原因。
                known = {'文件清单或远端下载状态待核验', '共享组只有部分文件重合或分类不同',
                         '存在共享任务，保留整组', '缺少本下载器主种到辅种的 IYUU 成功记录',
                         '共享组没有唯一刷流主种', '缺少下载目录映射或回收范围',
                         '文件未选或未完整，保留任务', '清单长度错误或存在重复路径',
                         '文件路径无效', '路径映射无效', '缺少明确的目录映射', '路径存在软链接',
                         '文件超出管理范围或存在软链接', '文件不可用', 'IYUU 来源记录无效'}
                record_hold(group, str(exc) if str(exc) in known else '共享、考核、归属或文件待核验')
        report['status'] = 'preview' if report['groups'] else 'no_eligible_group'
    if dry_run:
        # 手动预览使用生效策略，结果只供工作台查看，不推进或覆盖定时观察。
        plugin._manual_capacity = dict(report, mode='preview')
        return 0
    plugin._manual_capacity = None
    selected = report['groups']
    recent = {}
    if reclaim and len(selected) > 1:
        from .yield_stats import recent_uploads
        try:
            recent = recent_uploads(plugin, downloader_name, selected, rows)
        except (TypeError, KeyError, ValueError, AttributeError, RuntimeError):
            # 收益缺测时沿用原顺序，复核要求始终相同。
            pass
        if recent and not request:
            def recent_rank(g):
                return (recent[g.get('main', g['hashes'][0])] / g['bytes'],
                        max(rows[h]['last_activity'] for h in g['hashes']))

            known = [g for g in selected if g.get('main', g['hashes'][0]) in recent]
            ranked = iter(sorted(known, key=recent_rank))
            selected = [next(ranked) if g.get('main', g['hashes'][0]) in recent else g for g in selected]
    if request:
        # 只用两轮独立核验通过的组，先确认足够，再获取候选种子并比对本次 Hash。
        ready = [g for g in selected if time.time() - report['reviewed_since'][g.get('main', g['hashes'][0])] >= REVIEW_GAP_SECONDS]
        selected = request.select(ready, plan['total_bytes'], rows, recent)
        if not selected:
            report['status'] = 'insufficient_verified_space'
        elif not request.validate():
            report['status'] = 'candidate_changed'
            selected = []
        else:
            # 列表的容量常有取整，按原始种子清单重新选择。实际无缺口则直接进入添加复核。
            selected = request.select(ready, plan['total_bytes'], rows, recent)
            if not selected:
                report['status'] = 'insufficient_verified_space' if request.shortfall else 'target_reached'
        report['shortfall_bytes'] = request.shortfall
    reclaimed = 0
    for group in selected:
        if mode == 'preview' or not active():
            break
        hashes = group['hashes']
        h = group.get('main', hashes[0])
        digest = report['reviewed'][h]
        if previous.get('revision') != REVISION or previous.get('reviewed', {}).get(h) != digest:
            continue
        if reclaim and time.time() - report['reviewed_since'][h] < REVIEW_GAP_SECONDS:
            continue
        fresh, current_rows, current_files = current()
        if request and (reclaimed >= request.shortfall or
                        fresh['total_bytes'] + reclaimed != plan['total_bytes']):
            report['status'] = 'changed'
            break
        if not request and fresh['total_bytes'] <= low * GIB:
            report['status'] = 'target_reached'
            break
        if not request and reclaim and not report['deleted'] and fresh['total_bytes'] < high * GIB:
            report['status'] = 'below_threshold'
            report['reviewed'].clear()
            report['reviewed_since'].clear()
            break
        match = next((g for g in fresh['groups'] if g['hashes'] == hashes), None)
        if not match:
            report['status'] = 'changed'
            break
        try:
            _, fresh_digest, identities, evidence = prove(match, current_rows, current_files)
        except CleanupHold as exc:
            record_hold(group, exc)
            report['status'] = 'changed'
            break
        except (ValueError, OSError, RuntimeError, KeyError, TypeError):
            report['status'] = 'changed'
            break
        if digest != fresh_digest or (reclaim and data_guard(hashes, identities)):
            report['status'] = 'changed'
            break
        if request and not request.validate():
            report['status'] = 'candidate_changed'
            break
        # 先保存意图，慢速跨端查询与写入完成后再做末次现场检查。
        intent = {'hash': h, 'added_on': current_rows[h]['added_on'], 'mode': mode, 'identity': digest}
        members = match.get('members', [])
        if members:
            intent['members'] = members
        if not active() or plugin.get_data('guard_pending') or (reclaim and plugin.get_data('stall_pending')):
            report['status'] = 'changed'
            break
        plugin.save_data('guard_pending', intent)
        if plugin.get_data('guard_pending') != intent:
            raise RuntimeError('清理意图无法持久化')
        # 所有删除均只退任务。部分成功或操作结果不明确时不能执行文件回收。
        exited = set()
        for target in [*members, h]:
            if not active() or not may_exit(current_rows, current_files, group, h, exited, evidence):
                plugin.save_data('guard_pending', {})
                report['status'] = 'changed'
                if exited:
                    report['partial'] = {'main': h, 'retired': sorted(exited), 'files_held': True}
                break
            qbc.torrents_delete(delete_files=False, torrent_hashes=[target])
            exited.add(target)
            for _ in range(5):
                remaining_hashes = {t['hash'] for t in qbc.torrents_info()}
                if exited.isdisjoint(remaining_hashes) and set(current_rows) - exited <= remaining_hashes:
                    break
                time.sleep(0.4)
            else:
                raise RuntimeError('无法确认下载器退出结果，已停止后续回收')
        if h not in exited:
            break
        entry = {'hashes': hashes, 'names': match['names'], 'matched_rules': match['matched_rules'],
                 'status': 'confirmed', 'bytes': match['bytes'], 'reclaimed_bytes': 0}
        if members:
            entry.update(main=h, members=members)
        report['deleted'].append(entry)
        report['reviewed'].pop(h, None)
        remember_retirement(plugin, downloader_name, h, match['matched_rules'][h], reclaim=reclaim)
        if reclaim:
            report['reviewed_since'].pop(h, None)
            # 先核验完整清单，避免发现后一个文件被引用时前一个文件已经清除。
            if not active() or data_guard(hashes, identities, retired=True):
                entry['status'] = 'files_held'
            else:
                for path, expected in identities.items():
                    if not active() or loss_reason(path, roots, expected, set(), True):
                        entry['status'] = 'files_held'
                        break
                    remove_one(path, expected)
                    entry['reclaimed_bytes'] += expected[2]
        plugin.save_data('guard_pending', {})
        remaining = fresh['total_bytes'] - match['bytes']
        report['after_gb'] = round(remaining / GIB, 3)
        if entry['status'] == 'files_held':
            report['status'] = 'files_held'
            break
        reclaimed += entry['reclaimed_bytes']
        if (request and reclaimed >= request.shortfall) or (not request and remaining <= low * GIB):
            report['status'] = 'target_reached'
            break
        report['status'] = 'cycle_complete'
    if report['status'] == 'changed' and reclaim:
        report['reviewed'].pop(h, None)
        report['reviewed_since'].pop(h, None)
    if any(previous.get(k) != v for k, v in report.items() if k != 'started_at'):
        plugin.save_data(report_key, report)
    if request:
        request.reclaimed = reclaimed
        request.status = report['status']
    return len(report['deleted'])


def verified_owners(plugin, name, row, *, reclaim=False, demand_checked=False, low_yield=False):
    """拒绝无归属、同哈希重加、暂停、未解除考核与站点不明的任务。"""
    from app.sdk.plugin import PluginManager
    h, added = row['hash'], optional_number(row.get('added_on'))
    if not re.fullmatch(r'(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})', h) or not added or added > time.time():
        raise CleanupHold('主种哈希或加入时间待核验')
    if retention_reason(row, getattr(plugin, '_global_min_retention_hours', 48), time.time()):
        raise CleanupHold('主种保留期或完成时间待核验')
    owners = []
    for task in plugin._task_configs.values():
        if task.downloader != name:
            continue
        rec = (plugin._get_task_data(task.id, 'torrents') or {}).get(h)
        if not rec:
            continue
        created = optional_number(rec.get('time'))
        if (not task.enabled or not task.proxy_delete or rec.get('deleted') or rec.get('task_id') != task.id
                or not task.site_id or str(rec.get('site')) != str(task.site_id)
                or not rec.get('page_url') or not task.brush_tag or task.brush_tag not in tags(row)
                or not created or abs(created - added) > 180 or rec.get('flow_added_at', added) != added):
            raise CleanupHold('主种站点、加入时间或刷流托管记录不符')
        if reclaim:
            if owners or rec.get('deleted') is not False or rec.get('flow_added_at') != added:
                raise CleanupHold('主种缺少唯一且有效的本次刷流记录')
            if rec.get('flow_hold') or rec.get('hr_verified') is not True:
                raise CleanupHold('主种仍受刷流保护或尚未核实考核')
            if (tags(row) != {'刷流', task.brush_tag, '已整理'}
                    or row.get('category') != (getattr(task, 'qb_category', None) or '')):
                raise CleanupHold('主种标签或分类与托管记录不符')
            if low_yield and getattr(task, 'seed_inactivetime', None) is not None:
                raise CleanupHold('站点另有闲置要求，不能使用小额上传例外')
            hold = seed_hold(row, resolve_task_policy(plugin, task), time.time(), demand_checked=demand_checked,
                             low_yield=low_yield)
            if hold:
                raise CleanupHold(hold)
        try:
            verdict = PluginManager().run_plugin_method('HitAndRun', 'assessment', name, h, added, [task.site_id])
        except Exception:
            raise CleanupHold('主种个人考核查询失败') from None
        if reclaim:
            if (not isinstance(verdict, dict) or verdict.get('fresh') is not True
                    or (optional_number(verdict.get('valid_until')) or 0) <= time.time()):
                raise CleanupHold('主种个人考核结果缺失或已过期')
            if verdict.get('can_reclaim') is not True or verdict.get('state') not in {'released', 'clear'}:
                raise CleanupHold('主种个人考核尚未放行回收')
        if isinstance(verdict, dict):
            if verdict.get('can_transfer') is not True:
                raise CleanupHold('主种个人考核尚未放行退种')
        elif (verdict is not None or getattr(plugin, '_global_hr_guard_enabled', False)
              or task.site_hr_active or rec.get('hr_verified') is not True or rec.get('hit_and_run') is not False):
            raise CleanupHold('主种缺少有效的个人考核结论')
        owners.append((task.id, task.site_id, created))
    return sorted(owners)


def remember_retirement(plugin, name, h, rules, *, reclaim=False):
    for task in plugin._task_configs.values():
        if task.downloader != name:
            continue
        records = plugin._get_task_data(task.id, 'torrents') or {}
        if h in records:
            records[h].update(deleted=True, deleted_time=time.time(),
                              delete_reason='全局容量清理，' + ('，' if reclaim else '或').join(rules))
            plugin._save_task_data(task.id, 'torrents', records)
            plugin._recalculate_statistics(task.id)


def shared_rows(rows, files):
    """按实际路径交集列出关联任务，清单不授予关联任务删除权限。"""
    owners = defaultdict(set)
    for h, entries in files.items():
        for entry in entries:
            owners[entry['path']].add(h)
    return [{'path': path, 'hashes': sorted(keys), 'names': [rows[h]['name'] for h in sorted(keys)]}
            for path, keys in sorted(owners.items()) if len(keys) > 1 and any('刷流' in tags(rows[h]) for h in keys)]
