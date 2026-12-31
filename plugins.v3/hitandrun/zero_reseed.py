"""用 IYUU 校验结果核对 CARPT 零下载辅种。来源仅对这一台 qB 的这次添加有效。"""

import re

from . import online
from .policy import NEGATIVE, POSITIVE, finite


def enabled(rule):
    return (rule.zero_reseed and rule.adapter == "carpt" and rule.detection == "all"
            and rule.mode in ("prefer", "only") and bool(rule.account_id))


def origins(read):
    try:
        data = read(key="reseed_origins", plugin_id="IYUUAutoSeed")
        if not isinstance(data, dict):
            return {}
        links = {}
        for item in data.values():
            if isinstance(item, dict):
                links.setdefault((item.get("site_id"), item.get("torrent_id")), set()).add(item.get("hash"))
        return {k: item for k, item in data.items() if isinstance(item, dict)
                and len(links[item.get("site_id"), item.get("torrent_id")]) == 1}
    except Exception:
        return {}  # 可选来源不可用时不签发零下载许可。


def complete(item):
    """qB 的进度按已选文件计算，须同时核对全种字节数。停止做种不影响完整性。"""
    size = item.get("total_size")
    return (
        item.get("state") in ("uploading", "stalledUP", "forcedUP", "pausedUP", "stoppedUP", "queuedUP")
        and type(item.get("progress")) in (int, float) and item["progress"] == 1
        and all(type(item.get(k)) is int and item[k] == 0 for k in ("amount_left", "downloaded"))
        and type(size) is int and size > 0 and type(item.get("completed")) is int and item["completed"] == size
        and ("pieces_num" not in item and "pieces_have" not in item or
             type(item.get("pieces_num")) is int and type(item.get("pieces_have")) is int
             and item["pieces_num"] == item["pieces_have"] > 0)
        and type(item.get("added_on")) is int and type(item.get("completion_on")) is int
        and 0 < item["added_on"] <= item["completion_on"]
    )


def matches(origin, row, downloader, sid):
    if not isinstance(origin, dict) or origin.get("zero_verified") is not True:
        return False
    key, source, tid = (origin.get(k) for k in ("hash", "source_hash", "torrent_id"))
    return (
        origin.get("downloader") == downloader
        and all(isinstance(h, str) and re.fullmatch("[a-f0-9]{40}(?:[a-f0-9]{24})?", h) for h in (key, source))
        and source != key and key == row["hash"]
        and type(origin.get("added_at")) is int and origin["added_at"] == row["added_at"] > 0
        and type(origin.get("site_id")) is int and origin["site_id"] == sid
        and row["sites_complete"] and row["site_ids"] == [sid]
        and isinstance(tid, str) and re.fullmatch("[1-9][0-9]{0,18}", tid)
        and row.get("detail_id") in (None, "", tid) and row.get("zero_complete") is True
        and row["completed"] and row.get("downloaded") == 0 and finite(row.get("total_size"))
        and row["added_at"] <= (finite(row.get("completed_at")) or 0)
    )


def _checked(cache, tid, done, now, ttl):
    # 已读完的整轮仍在有效期内时允许继续补翻历史通过页。限制类必须已从首页读到末页。
    cursor = cache.get("cursor")
    categories = online.CATEGORIES["carpt"][1]
    resolutions = cache.get("resolutions", {})
    if not isinstance(resolutions, dict) or any(
        not isinstance(r, dict) or not isinstance(r.get("torrent_id"), str)
        or not re.fullmatch("[1-9][0-9]{0,18}", r["torrent_id"]) or r["torrent_id"] == tid
        or r.get("status") not in POSITIVE for r in resolutions.values()
    ):
        return 0
    if (cache.get("tested") is not True or cache.get("error") or cache.get("login") or cache.get("failures")
            or cache.get("has_sample") is False
            or not isinstance(cache.get("categories"), list)
            or sorted(cache.get("categories") or []) != sorted(categories)
            or not all(isinstance(cache.get(k), dict) for k in ("negative_started", "negative_checked"))
            or not isinstance(cursor, list) or len(cursor) != 2 or type(cursor[1]) is not int
            or cursor[1] < 0 or cursor[0] not in categories
            or cursor[0] in NEGATIVE and cursor != ["pending", 0]):
        return 0
    stamps = [finite(cache.get(field, {}).get(category)) for category in ("pending", "failed")
              for field in ("negative_started", "negative_checked")]
    end = finite(cache.get("completed_round"))
    if (not end or not all(stamps) or stamps != sorted(stamps)
            or done > min(end, stamps[0]) or max(end, stamps[-1]) > now
            or cursor == ["pending", 0] and stamps[-1] > end):
        return 0
    checked = min(end, stamps[0])
    return checked if now - checked < ttl else 0


def check(origin, row, record, task, rule, options, site, cache, entry, now):
    """仅补充零下载证据，不把 IYUU 编号写成下载事件或通过凭证。"""
    sid = rule.site_id
    if (not enabled(rule) or not options.apply_tags or not task.enabled or not task.matches_sites([sid])
            or not matches(origin, row, task.downloader, sid)
            or record.get("hash") != row["hash"] or record.get("downloader") != task.downloader
            or record.get("added_at") != row["added_at"] or record.get("identity_conflict")
            or record.get("inherited") or record.get("origin_added_at") or record.get("legacy_review")
            or record.get("absent") or set(record.get("signals", {})) - {str(sid)}):
        return
    tid = origin["torrent_id"]
    if (record.get("torrent_ids", {}) not in ({}, {str(sid): tid})
            or any(d.get("zero_reseed") and d.get("torrent_id") != tid for d in record.get("details", []))):
        record["identity_conflict"] = True
        entry.update(identity_error=True)
        return
    bound = (site.get("is_active") is True and site.get("cookie") and online.trusted_host(site.get("url"), rule.adapter)
             and cache.get("binding") == online.fingerprint(rule, site)
             and cache.get("adapter") == rule.adapter and cache.get("account_id") == rule.account_id
             and isinstance(cache.get("rows"), dict))
    if bound and tid in cache["rows"]:
        # 即使事件缺失、缓存过期，已经看到的待考或失败仍须保护，直到本人同一考核明确解除。
        group = cache["rows"][tid]
        if not isinstance(group, dict) or not group or not all(isinstance(r, dict) for r in group.values()):
            entry.update(identity_error=True)
            return
        for item in group.values():
            if item.get("status") in NEGATIVE:
                if item.get("id"):
                    entry.update(item)
                else:
                    entry.update(identity_error=True)
                break
        return
    if (entry.get("status") or record.get("restrictions") or record.get("verified_pass")
            or record.get("detail_positive") or any(record.get("signals", {}).values())
            or any(d.get("marker") or d.get("online") for d in record.get("details", []))):
        return
    ttl = options.ttl_minutes * 60
    checked = bound and _checked(cache, tid, row["completed_at"], now, ttl)
    if not checked or entry.get("identity_error"):
        entry.update(zero_wait=True, reason="IYUU 零下载辅种，等待完成后的本人考核完整复查")
        return
    entry.update(zero_reseed=True, torrent_id=tid, checked_at=checked, valid_until=checked + ttl,
                 reason="本人四类考核记录未见此种")


def recheck(read, gateway, key, item):
    """授权动作前只复核这一颗的本地状态，不访问站点。"""
    try:
        origin = origins(read).get(key)
        if origin != item["zero_origin"]:
            return False
        row, = gateway.snapshot(item["downloader"], origin["hash"])
        return (matches(origin, row, item["downloader"], item["site_ids"][0])
                and row["completed_at"] == item["zero_done"] and row["total_size"] == item["zero_size"]
                and sorted(row["tags"]) == item["zero_tags"])
    except Exception:
        return False
