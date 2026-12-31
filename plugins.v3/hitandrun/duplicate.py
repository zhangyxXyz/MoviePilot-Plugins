"""同账号重复做种只允许退出零下载副本。永远不授予删文件、暂停或普通转移许可。"""
import re
import time

from . import online, reseed
from .policy import finite

DENIED = {"allowed": False}
KEEP = {"保留", "勿删", "勿暂停", "勿转移", "误删", "待核验", "待恢复", "待校验",
        "转移校验中", "转移待上报", "转移待核对", "转移已暂停"}


def check(cfg, gateway, read, source, archive, key, source_added, archive_added, sid, *, binding=None):
    """新任务沿用下载事件的站内 ID。旧任务只接受管理员核实的详情绑定，绝不通过片名或时间猜 ID。"""
    if (not cfg.enabled or source == archive or type(sid) is not int or not isinstance(key, str)
            or not re.fullmatch("[a-f0-9]{40}", key)):
        return DENIED, None
    rule = gateway.policies.get(sid)
    site = gateway.sites.get(sid, {})
    if not rule or rule.adapter != "carpt":
        return DENIED, None
    opts = rule.options(cfg.defaults)
    tasks = {t.downloader: t for t in cfg.tasks if t.enabled and t.matches_sites([sid])}
    if (not opts.apply_tags or source not in tasks or archive not in tasks
            or gateway.service(source).type != "qbittorrent" or gateway.service(archive).type != "transmission"):
        return DENIED, None
    records, events = read("records") or {}, read("events") or {}
    rows, ids = [], set()
    for name, added in ((source, source_added), (archive, archive_added)):
        ref = f"{name}:{key}"
        entry = records.get(ref) or {}
        if (not finite(added) or added != entry.get("added_at") or entry.get("hash") != key
                or entry.get("downloader") != name or entry.get("site_ids") != [sid] or events.get(ref)
                or any(entry.get(k) for k in ("absent", "error", "identity_conflict", "restrictions", "legacy_review"))):
            return DENIED, None
        tid = (entry.get("torrent_ids") or {}).get(str(sid))
        if tid:
            ids.add(tid)
        row, = gateway.snapshot(name, key)
        tags = set(row["tags"])
        if (not row["completed"] or not row["sites_complete"] or row["site_ids"] != [sid] or row["hash"] != key
                or row["added_at"] != added or not added <= row["completed_at"] <= time.time()
                or not row.get("announce_identity") or tags & KEEP
                or any(t.startswith("MP转移1/") for t in tags)):
            return DENIED, None
        if "H&R待核验" in tags or (tags & cfg.protection) - {cfg.confirmed_tag}:
            return DENIED, None
        if name == source:
            owned = set(entry.get("owned") or [])
            if (not owned <= {cfg.confirmed_tag} or (tags & cfg.protection) != owned
                    or tags & ((set(tasks[name].extra_tags) | set(rule.extra_tags)) - {"辅种"})
                    or row.get("downloaded") != 0):
                return DENIED, None
        rows.append(row)
    src, dst = rows
    if (not src.get("total_size") or src["total_size"] != dst["total_size"]
            or src["announce_identity"] != dst["announce_identity"]):
        return DENIED, None

    now = time.time()
    ttl = opts.ttl_minutes * 60
    cache = (read("site_checks") or {}).get(str(sid), {})
    checked = reseed.valid_round(rule, site, cache, ttl, now)
    if not checked or checked < max(src["completed_at"], dst["completed_at"]):
        return dict(allowed=False, reason="等待完整且有效的本人考核记录"), None
    identity = dict(source=source, archive=archive, site_id=sid, hash=key,
                    source_added=source_added, archive_added=archive_added, binding=cache["binding"],
                    tracker=src["announce_identity"])
    if binding is not None:
        # 仅管理员导入直连核实的详情片段。不保存页面、Cookie、Tracker 地址或下载链接。
        fragment, tid = binding.get("detail"), binding.get("torrent_id")
        if (not isinstance(tid, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", tid)
                or not isinstance(fragment, str) or not 0 < len(fragment) <= 16384
                or not reseed.detail_matches(fragment, rule, tid, key)):
            return DENIED, None
        ids.add(tid)
    else:
        saved = (read("duplicate_bindings") or {}).get(f"{source}:{key}")
        if saved and saved.get("identity") == identity:
            ids.add(saved["torrent_id"])
    if len(ids) != 1:
        return DENIED, None
    tid = ids.pop()
    rows = (cache["rows"].get(tid) or {}).values()
    if len(rows) != 1:
        return DENIED, None
    result = next(iter(rows))
    # 允许通过时间早于重新辅种时间；多轮、待考、失效及不同账号均不能推断通过。
    if (result.get("torrent_id") != tid or result.get("status") != "passed" or not result.get("id")
            or not 0 < result["completed_at"] <= result["checked_at"] <= now
            or result["checked_at"] + ttl <= now):
        return DENIED, None
    proof = dict(identity=identity, torrent_id=tid, id=result["id"])
    if binding is None and saved and saved.get("identity") == identity and saved != proof:
        return DENIED, None
    return dict(allowed=True, valid_until=min(checked, result["checked_at"]) + ttl,
                owned=sorted(owned), reason="同账号同种子已达标，仅可退出重复任务并保留文件"), proof
