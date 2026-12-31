"""停滞主种的专项核验。只读助手已有证据，不访问站点或修改标签。"""

import re
import time

from .online import detail_id, trusted_host
from .retirement import _personal, _timestamp


def _check(helper, downloader, h, added, sid, page, tags, stopped, downloaded, completed, total):
    now = time.time()
    cfg = helper._config
    if (not cfg.enabled or helper._running.locked() or type(sid) is not int
            or not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", h)
            or type(added) is not int or not _timestamp(stopped) or not 0 < added <= stopped <= now):
        return 0
    rule, = [s for s in cfg.sites if s.site_id == sid]
    task, = [t for t in cfg.tasks if t.enabled and t.downloader == downloader and t.matches_sites([sid])]
    options = rule.options(cfg.defaults)
    if (not rule.stall_reclaim_mib or rule.trigger != "completed" or rule.mode == "local"
            or rule.detection == "detail" or not options.apply_tags or not options.allow_pause
            or sid in task.exempt_site_ids or not trusted_host(page, rule.adapter)):
        return 0

    # 两个计数分别覆盖下载流量和本地已有数据。按较大值判断，不使用四舍五入后的进度。
    amounts = (downloaded, completed, total)
    if (not all(type(v) is int and v >= 0 for v in amounts)
            or max(downloaded, completed) > rule.stall_reclaim_mib * 1024**2
            or max(downloaded, completed) * 100 >= total):
        return 0
    key = f"{downloader}:{h}"
    tid = detail_id(page, rule.adapter)
    item = helper._fresh.get(key, {})
    if (not tid or item.get("stall_tid") not in (None, "", tid)
            or item.get("stall_bytes") != amounts or not stopped <= item["stall_at"] <= now
            or item["site_ids"] != [sid] or item["added_at"] != added or item["until"] <= now
            or item["can_pause"] is not True or item["state"] != "protected" or item.get("exempt")
            or key in (helper.get_data("events") or {})):
        return 0

    record = helper.get_data("records")[key]
    label = cfg.confirmed_tag
    current = set(tags)
    if (record["hash"] != h or record["downloader"] != downloader or record["added_at"] != added
            or record["site_ids"] != [sid] or record["torrent_ids"] != {str(sid): tid}
            or record.get("from_start") is not True or record.get("ever_completed") is not False
            or record.get("absent") is not False or record["can_pause"] is not True
            or record["state"] != "protected" or record["owned"] != [label]
            or set(record["tags"]) != current or current & cfg.protection != {label}
            or not {"刷流", "已整理", "刷流异常"} <= current
            or current & ((set(task.extra_tags) | set(rule.extra_tags)) - cfg.protection)
            or any(record.get(k) for k in ("error", "identity_conflict", "restrictions", "history_exempt",
                                           "legacy_review", "transfer_source", "origin_added_at", "inherited",
                                           "detail_positive", "would_add", "would_remove", "verified_pass"))):
        return 0
    detail, = record["details"]
    if (detail["site_id"] != sid or detail["account_id"] != rule.account_id
            or detail.get("online") or detail.get("error") or detail.get("exempt")):
        return 0

    # 缓存可能在两次检查之间更新。最后一次暂停前的空表不能证明此后没有考核。
    site = helper._resolver.sites[sid]
    cache = helper.get_data("site_checks")[str(sid)]
    if (not _personal(cfg.model_dump(), rule.model_dump(), site, cache, stopped, now)
            or cache.get("failures") or tid in cache["rows"]):
        return 0
    start, end = cache["negative_started"], cache["negative_checked"]
    if not stopped <= start["pending"] <= end["pending"] <= start["failed"] <= end["failed"]:
        return 0
    return min(item["until"], start["pending"] + options.ttl_minutes * 60)


def assessment(helper, lock, *args):
    denied = dict(can_reclaim_stall=False, owned_tag="", valid_until=0)
    if not lock.acquire(blocking=False):
        return denied
    try:
        until = _check(helper, *args)
        if not helper._stop.is_set() and _timestamp(until) and time.time() < until:
            return dict(can_reclaim_stall=True, owned_tag=helper._config.confirmed_tag, valid_until=until)
    except Exception:
        # 旧版数据、缺字段或读库失败时不发放许可。
        pass
    finally:
        lock.release()
    return denied
