"""本人通过凭证绑定到一次下载。仅补充回收证据，不改变标签、转移或暂停判断。"""

import re

from .online import fingerprint
from .policy import NEGATIVE, finite


def _identity(row, task, rule, site, record):
    if (not rule or rule.mode == "local" or not rule.account_id or not rule.adapter
            or not task.enabled or not task.matches_sites(row["site_ids"])
            or record.get("downloader") != task.downloader or record.get("hash") != row["hash"]
            or record.get("added_at") != row.get("added_at") or not row.get("sites_complete")
            or row["site_ids"] != [rule.site_id] or not row.get("completed")
            or record.get("absent") or record.get("identity_conflict") or record.get("restrictions")
            or record.get("inherited") or record.get("origin_added_at")
            or record.get("legacy_review") or record.get("history_exempt")):
        return None
    tid = record.get("torrent_ids", {}).get(str(rule.site_id))
    added, done = finite(row.get("added_at")), finite(row.get("completed_at"))
    if (not isinstance(tid, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", tid)
            or row.get("detail_id") not in (None, "", tid) or not added or not done or done < added):
        return None
    return dict(site_id=rule.site_id, account_id=rule.account_id, binding=fingerprint(rule, site),
                downloader=task.downloader, hash=row["hash"], torrent_id=tid,
                added_at=added, completed_at=done)


def _recent_checks(cache, verified_at, ttl, now):
    """两类限制均须在凭证之后从首页读到末页，不能沿用半轮访问前的截止时间。"""
    cursor = cache.get("cursor")
    if cursor and cursor[0] in NEGATIVE and cursor != ["pending", 0]:
        return 0
    starts = cache.get("negative_started", {})
    ends = cache.get("negative_checked", {})
    stamps = [finite(d.get(k)) for k in ("pending", "failed") for d in (starts, ends)]
    if (not all(stamps) or stamps != sorted(stamps) or stamps[0] < verified_at
            or stamps[-1] > now or now - stamps[0] >= ttl):
        return 0
    return stamps[0] + ttl


def update(record, row, task, rule, site, cache, answer, result, now, defaults):
    """在线确认过本人本次完成记录后保存一次，历史行消失时只签发短期回收许可。"""
    old = record.get("verified_pass")
    if not old and not result.get("reclaim_until"):
        return
    identity = _identity(row, task, rule, site, record)
    if (not identity or answer.get("identity_error") or answer.get("status") in NEGATIVE
            or cache.get("binding") != identity["binding"] or cache.get("account_id") != rule.account_id
            or cache.get("adapter") != rule.adapter):
        record.pop("verified_pass", None)
        return
    if not isinstance(old, dict) or old.get("identity") != identity:
        record.pop("verified_pass", None)
        old = None

    if (answer.get("inactive") or answer.get("error") or cache.get("error") or cache.get("login")
            or not cache.get("tested") or not result["can_transfer"] or result["exempt"]
            or result["state"] != "released" or answer.get("inherited")):
        return
    tid = identity["torrent_id"]
    rows = cache.get("rows", {})
    group = rows.get(tid, {})
    # 同一站内编号可有多次下载。只认本次唯一的考核，旧轮次不能覆盖新一轮。
    current = [r for r in group.values() if finite(r.get("completed_at"))
               and r["completed_at"] >= identity["added_at"]]
    if len(current) > 1:
        record.pop("verified_pass", None)
        result["reclaim_until"] = 0
        return
    if answer.get("status") in {"passed", "pardoned"} and result["reclaim_until"] > now:
        hrid = answer.get("id")
        if (not isinstance(hrid, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", hrid)
                or answer.get("torrent_id") != tid or not current or group.get(hrid) != current[0]):
            record.pop("verified_pass", None)
            result["reclaim_until"] = 0
            return
        receipt = dict(identity=identity, id=hrid, status=answer["status"], remote_at=answer["completed_at"])
        if not old or any(old.get(k) != v for k, v in receipt.items()):
            record["verified_pass"] = dict(receipt, verified_at=answer["checked_at"])
        return
    if not old or answer.get("status") or not answer.get("can_recheck_pass"):
        return
    hrid = old.get("id")
    remote, verified = finite(old.get("remote_at")), finite(old.get("verified_at"))
    # 允许历史正向行消失，尚在缓存的行则必须与凭证一致。
    cached = current[0] if current else None
    same_row = (isinstance(hrid, str) and cached and group.get(hrid) == cached and cached.get("id") == hrid
                and cached.get("torrent_id") == tid and cached.get("status") == old.get("status")
                and cached.get("completed_at") == remote)
    if (not isinstance(hrid, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", hrid)
            or old.get("status") not in ("passed", "pardoned") or not remote or not verified
            or not identity["added_at"] <= remote <= verified <= now
            or not identity["completed_at"] <= verified or abs(remote - identity["completed_at"]) >= 60
            or any(hrid in other for key, other in rows.items() if key != tid)
            or ((hrid in group or current) and not same_row)):
        record.pop("verified_pass", None)
        return
    ttl = rule.options(defaults).ttl_minutes * 60
    expires = _recent_checks(cache, verified, ttl, now)
    if expires > now:
        result["reclaim_until"] = expires
        result["details"][0]["receipt_used"] = True
        result["reason"] += " · 本次通过凭证已复核，当前无待考或失败记录"
