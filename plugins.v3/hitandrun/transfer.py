"""转移只传递下载身份、标签来源。目标重新按自己的策略核验。"""
import json
import re

from . import engine, online
from .policy import finite


def bind(src, dst, original, current, cfg, copied_labels):
    """只认同一次转移可证明复制到目标的助手标签，不把普通标签当作授权。"""
    if (not isinstance(copied_labels, (list, tuple, set, frozenset))
            or any(not isinstance(label, str) for label in copied_labels)):
        return False
    for row, rec in ((src, original), (dst, current)):
        if (rec.get("hash") != row["hash"] or rec.get("added_at") != row["added_at"]
                or rec.get("absent") or rec.get("restrictions") or rec.get("identity_conflict")
                or rec.get("legacy_review") or rec.get("error")
                or set(row["tags"]) & {"勿删", "保留", "勿暂停", "勿转移"}
                or set(rec.get("site_ids", [])) != set(row["site_ids"])):
            return False
    if src["added_at"] > dst["added_at"] or src["site_ids"] != dst["site_ids"]:
        return False
    ids = dict(current.get("torrent_ids", {}))
    sites = {str(i) for i in src["site_ids"]}
    for k, tid in original.get("torrent_ids", {}).items():
        if k in ids and ids[k] != tid:
            return False
        ids[k] = tid
    if any(k not in sites or not isinstance(tid, str) or not re.fullmatch("[1-9][0-9]{0,18}", tid)
           for k, tid in ids.items()):
        return False
    # 未核实的种子备注仅用于发现冲突。不能凭备注关联另一条个人回执。
    if len(sites) == 1:
        seen = {r.get("detail_id") for r in (src, dst)} - {None, ""}
        if len(seen | set(ids.values())) > 1:
            return False
    source_tags = set(src["tags"]) & cfg.protection
    copied = (set(copied_labels) & source_tags & set(original.get("owned", []))
              & set(original.get("tags", [])) & set(dst["tags"]))
    owned = (set(current.get("owned", [])) & cfg.protection & set(dst["tags"])) | copied
    if source_tags - copied or (set(dst["tags"]) & cfg.protection) - owned:
        return False
    origin = finite(original.get("origin_added_at") or src["added_at"])
    if (not origin or origin > src["added_at"] or current.get("origin_added_at", origin) != origin
            or not sites or set(original.get("signals", {})) - sites or set(current.get("signals", {})) - sites):
        return False
    current.update(torrent_ids=ids, owned=sorted(owned), origin_added_at=origin, history_exempt=False,
                   transfer_source=dict(downloader=original["downloader"], added_at=src["added_at"],
                                        copied=sorted(copied)))
    return True


def inherit(src, dst, original, current, cfg, task, gateway, caches, copied_labels, exempt, now):
    if not bind(src, dst, original, current, cfg, copied_labels):
        return False
    if exempt or set(dst["site_ids"]) & set(task.exempt_site_ids):
        # 双方独立命中免考时也保留已确认的编号，绝不借用源端免考或回收资格。
        outcome = engine.plan(dst, task, cfg, current, gateway, caches, now)
        return bool(outcome["exempt"] and outcome["can_transfer"]
                    and not outcome["would_add"] and not outcome["would_remove"])
    for k, value in original.get("signals", {}).items():
        if current["signals"].get(k) is not True:
            current["signals"][k] = value
    current["inherited"] = {
        str(sid): dict(binding=online.fingerprint(gateway.policies[sid], gateway.sites[sid]),
                       policy=gateway.policies[sid].model_dump())
        for sid in src["site_ids"]
    }
    return True


def manifest(directory, keys, now):
    """一次性核对清单只读自插件私有目录。未准备清单时禁用历史写入。"""
    path = directory / "verified-transfers.json"
    try:
        if path.is_symlink() or path.stat().st_size > 1024 * 1024:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if (not 0 <= now - data["verified_at"] < 3600
                or not all(isinstance(data[k], str) and data[k] for k in ("source", "archive"))
                or not all(data["items"][h]["hash"] == h for h in keys)):
            return None
        ids = {(v["site_id"], v["torrent_id"]) for v in data["items"].values()}
        if len(ids) == len(data["items"]):
            return data
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def legacy(cfg, gateway, read, records, events, caches, source, archive, evidence, now):
    """管理员提供已核对的详情绑定。归属和达标条件另外从插件、下载器和个人记录核实。"""
    from . import duplicate, reseed

    key, sid, tid = (evidence.get(k) for k in ("hash", "site_id", "torrent_id"))
    if (type(sid) is not int or not isinstance(key, str) or not re.fullmatch("[a-f0-9]{40}", key)
            or not isinstance(tid, str) or not re.fullmatch("[1-9][0-9]{0,18}", tid)
            or evidence.get("detail_hash") != key or not cfg.enabled or source == archive):
        return "详情绑定不完整"
    rule = gateway.policies.get(sid)
    site, cache = gateway.sites.get(sid, {}), caches.get(str(sid), {})
    tasks = {t.downloader: t for t in cfg.tasks if t.enabled and t.matches_sites([sid])}
    if (not rule or source not in tasks or archive not in tasks or sid in tasks[archive].exempt_site_ids
            or rule.account_id != evidence.get("account_id") or not rule.options(cfg.defaults).apply_tags):
        return "下载器或站点策略不匹配"
    ttl = rule.options(cfg.defaults).ttl_minutes * 60
    verified = reseed.valid_round(rule, site, cache, ttl, now, allow_refreshing_passes=True)
    if not verified:
        return "等待本人考核分类查全"
    sk, tk = f"{source}:{key}", f"{archive}:{key}"
    src, dst, event = records.get(sk, {}), records.get(tk, {}), events.get(sk, {})
    added = finite(src.get("added_at") or event.get("at"))
    checked = finite(src.get("checked_at"))
    target = finite(dst.get("added_at"))
    reviewed = evidence.get("review_readded") is True
    if reviewed:
        # 旧源记录已被后续重加覆盖，不能用后来的 owned 或添加时间。要求逐颗授权及首次入库时间。
        if (not target or not added or added <= target or added != evidence.get("readded_at")
                or not checked or checked < added or src.get("state") != "released"
                or event or src.get("owned") or evidence.get("release_label") != cfg.confirmed_tag):
            return "缺少重加前的独立核对或单次清标授权"
        added = finite(evidence.get("download_at"))
        checked = finite(evidence.get("library_at"))
    elif src.get("state") != "protected":
        return "缺少原保护记录"
    if (not added or not checked or not target or not added <= checked < target <= verified
            or not finite(evidence.get("download_at")) or abs(evidence["download_at"] - added) > 180
            or evidence.get("archive_added") != target or evidence.get("source_added") != added
            or tk in events or event and (abs(added - event["at"]) > 180
                                         or set(event.get("signals", {})) != {str(sid)})
            or not src.get("absent") or dst.get("absent")
            or dst.get("transfer_source") or dst.get("origin_added_at") or dst.get("inherited")
            or src.get("downloader") != source or dst.get("downloader") != archive
            or any(r.get("hash") != key or r.get("site_ids") != [sid] for r in (src, dst))
            or any(r.get("identity_conflict") or r.get("restrictions") or r.get("legacy_review")
                   or r.get("error") or r.get("torrent_ids", {}).get(str(sid), tid) != tid
                   or set(r.get("torrent_ids", {})) - {str(sid)} for r in (src, dst, event))):
        return "源和目标不属于同一轮转移，或已有其他保护"
    proof = read(key=f"{source}-{key}", plugin_id="TorrentTransfer") or {}
    if (proof.get("to_download") != archive or proof.get("to_download_id") != key
            or proof.get("delete_source") is not True or "created_target" in proof
            or gateway.service(source).type != "qbittorrent" or gateway.service(archive).type != "transmission"
            or gateway.snapshot(source, key)):
        return "缺少旧交接记录或源任务仍在"
    rows = gateway.snapshot(archive, key)
    if len(rows) != 1:
        return "目标任务缺失或不唯一"
    row = rows[0]
    labels = set(row["tags"])
    copied = labels & cfg.protection
    if (row["hash"] != key or row["added_at"] != target or not row["completed"]
            or not row["sites_complete"] or row["site_ids"] != [sid]
            or row.get("detail_id") not in (None, "", tid)
            or "转移做种" not in labels or labels & duplicate.KEEP
            or any(label.startswith("MP转移1/") for label in labels)
            or labels != set(evidence.get("labels", [])) or labels != set(dst.get("tags", [])) or dst.get("owned")
            or copied != {cfg.confirmed_tag} or not reviewed and copied != set(src.get("owned", []))
            or not reviewed and "tags" in src and not copied <= set(src["tags"])):
        return "下载身份、标签归属或手动保护待核实"
    current = engine.prepare(row, tasks[archive], cfg, dst, None)
    current.update(torrent_ids={str(sid): tid}, owned=sorted(copied), origin_added_at=added,
                   transfer_source=dict(downloader=source, added_at=added, copied=sorted(copied), legacy=True))
    if not reviewed and src.get("signals", {}).get(str(sid)) is True:
        current["signals"][str(sid)] = True
    entries = list(cache["rows"].get(tid, {}).values())
    seconds = finite(evidence.get("site_seed_seconds"))
    if reviewed:
        current["transfer_source"].update(copied=[], manual_release=True)
        if not entries:
            if not seconds or not seconds <= (finite(evidence.get("personal_seconds")) or 0) <= now - checked:
                return "未确认本站本人做种时长"
            current["transfer_source"].update(site_seconds=seconds, binding=cache["binding"], tid=tid)
    outcome = engine.plan(row, tasks[archive], cfg, current, gateway, caches, now)
    info = outcome["details"][0]
    # 归属已证实、但个人列表没有回执且本地未到线。先补编号，标签留给后续正常扫描。
    if (not reviewed and len(outcome["details"]) == 1 and outcome["state"] == "protected"
            and not info["local_met"] and not entries and not current.get("restrictions")
            and not outcome["would_remove"] and not outcome["would_add"] and outcome["apply"]
            and not outcome["exempt"] and not outcome["can_transfer"] and not outcome["can_pause"]
            and seconds and seconds <= now - added
            and online.lookup(rule, rule.options(cfg.defaults), site, cache, current, row, now).get("confirmed_no_prior")):
        basis = "只补录站内编号与归属，未达到本地条件，继续保护"
        current["transfer_source"]["basis"] = basis
        outcome.update(reclaim_until=0)
        return current, outcome, basis
    if (len(outcome["details"]) != 1 or not outcome["apply"] or not outcome["can_transfer"]
            or outcome["state"] != "released" or outcome["exempt"] or outcome["would_add"]
            or set(outcome["would_remove"]) != copied or current.get("restrictions")):
        return outcome["reason"]
    if entries:
        if (len(entries) != 1 or info["online"] != "passed" or entries[0]["torrent_id"] != tid
                or not added <= entries[0]["completed_at"] <= target
                or reviewed and abs(checked - entries[0]["completed_at"]) >= 60):
            return "未确认本次个人达标记录"
        basis = "本人已达标"
    else:
        # 无记录不能当作已达标。另需本地达标，并扣除最早可能考核期之后的全部时间。
        if (not info["local_met"] or rule.trigger != "completed" or not rule.deadline_hours
                or not rule.rule_seed_hours or rule.rule_match != "any" or not seconds
                or seconds > now - added or seconds - max(0, now - added - rule.deadline_hours * 3600)
                < rule.rule_seed_hours * 3600):
            return "无个人达标回执且本地或站内做种时长证据不足"
        basis = "本地达标且本人站内考核期做种时长足够"
    outcome.update(can_transfer=False, can_pause=False, reclaim_until=0)
    current["transfer_source"]["basis"] = basis
    return current, outcome, basis
