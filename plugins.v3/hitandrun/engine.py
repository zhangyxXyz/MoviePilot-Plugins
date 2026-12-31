"""下载事件与站点快照合并。只让亲自添加且身份连续的标签进入可移除集合。"""

from copy import deepcopy
from .online import lookup, fingerprint
from . import detail, receipt, zero_reseed
from .policy import NEGATIVE, POSITIVE, evaluate, finite


def prepare(row, task, cfg, old, event):
    key = row["hash"]
    now_added = finite(row.get("added_at"))
    old = deepcopy(old or {})
    event = event or {}
    if event and now_added and event.get("at", 0) + 5 < now_added:
        event = {}
    if old and (old.get("absent") or now_added != old.get("added_at")):
        old = {}
    record = old or dict(downloader=task.downloader, hash=key, owned=[], signals={})
    if old and not now_added:
        record["owned"] = []
    rule_tags = set(task.extra_tags) | cfg.protection
    for r in cfg.sites:
        if r.site_id in row["site_ids"]:
            rule_tags.update(r.extra_tags)
    extra = bool(set(row["tags"]) & rule_tags)
    existed = not old or old.get("history_exempt")
    # 展示历史普通任务，只做预览，检测到旧 H&R 或额外标签才纳管。
    history = existed and not (event or extra) and (not now_added or now_added < cfg.started_at)
    record.update(
        name=row["name"],
        added_at=now_added,
        absent=False,
        site_ids=row["site_ids"],
        history_exempt=bool(history),
        ever_completed=bool(record.get("ever_completed") or row["completed"]),
    )
    if event:
        for sid, signal in event.get("signals", {}).items():
            if record.setdefault("signals", {}).get(sid) is not True:
                record["signals"][sid] = signal
        # 事件晚到或针对历史任务时，不能将记录冒充新一轮下载。
        if now_added and abs(now_added - event.get("at", 0)) <= 180:
            if not row["completed"] and row.get("never_completed"):
                record["from_start"] = True
            for sid, tid in event.get("torrent_ids", {}).items():
                previous = record.setdefault("torrent_ids", {}).get(sid)
                if previous and previous != tid:
                    record["identity_conflict"] = True
                else:
                    record["torrent_ids"][sid] = tid
            if event.get("identity_conflict"):
                record["identity_conflict"] = True
    return record


def bind_source_page(row, record, policies, page):
    """只补站内编号。不改标签归属、考核结果，也不伪造从下载开始就有观察的记录。"""
    from .online import trusted_host, detail_id

    if (not isinstance(page, dict) or not row["completed"] or not row["sites_complete"]
            or row["site_ids"] != [page.get("site")] or row["added_at"] != page.get("added")
            or not row["added_at"] or row["hash"] != record["hash"]
            or not {"刷流", page.get("label")} <= set(row["tags"]) or "辅种" in row["tags"]
            or record.get("torrent_ids") or record.get("identity_conflict")):
        return
    rule = policies.get(page["site"])
    if not rule or rule.mode == "local" or not trusted_host(page.get("url"), rule.adapter):
        return
    tid = detail_id(page["url"], rule.adapter)
    if tid and row.get("detail_id") in (None, "", tid):
        record["torrent_ids"] = {str(rule.site_id): tid}


def plan(row, task, cfg, record, gateway, caches, now, *, origin=None):
    sites = getattr(gateway, "sites", {})
    ids = set(row["site_ids"]) | {int(s) for s in record.get("signals", {})}
    online = {}
    restrictions = record.setdefault("restrictions", {})
    for sid in ids:
        rule = gateway.policies.get(sid)
        if not rule:
            continue
        k = str(sid)
        options = rule.options(cfg.defaults)
        site, cache = sites.get(sid, {}), caches.get(k, {})
        detail_mode = rule.detection == "detail"
        marker = cache.get("details", {}).get(row["hash"], {}) if detail_mode else {}
        usable = (detail_mode and detail.valid(marker, rule, now)
                  and cache.get("binding") == fingerprint(rule, site)
                  and marker["at"] >= (row.get("added_at") or now + 1)
                  and record["hash"] == row["hash"] and record.get("added_at") == row.get("added_at")
                  and row.get("sites_complete") and row.get("site_ids") == [sid])
        if usable:
            stored = record.setdefault("torrent_ids", {}).get(k)
            if any(tid and tid != marker["tid"] for tid in (stored, row.get("detail_id"))):
                record["identity_conflict"] = True
                usable = False
            else:
                record["torrent_ids"][k] = marker["tid"]
                record["detail_tracked"] = True
                if marker["marker"]:
                    record.setdefault("detail_positive", {})[k] = True
        entry = dict(lookup(rule, options, site, cache, record, row, now))
        entry["inactive"] = sid not in sites or not site.get("is_active", True)
        if rule.mode != "local" and (cache.get("login") or cache.get("error")):
            entry["error"] = cache.get("error") or "站点登录失效"
        if origin and len(ids) == 1:
            zero_reseed.check(origin, row, record, task, rule, options, site, cache, entry, now)
        if detail_mode:
            if usable:
                entry.update(marker=marker["marker"], detail_checked_at=marker["at"],
                             detail_reason="详情页有考核标记" if marker["marker"] else "详情页未见考核标记")
                limits = [marker["at"] + rule.detail_ttl_hours * 3600]
                if cache.get("completed_round"):
                    limits.append(cache["completed_round"] + options.ttl_minutes*60)
                limits.extend(t + options.ttl_minutes*60 for t in cache.get("negative_checked", {}).values())
                entry["valid_until"] = min(limits)
            else:
                if marker.get("error"):
                    entry["error"] = marker["error"]
                entry["detail_reason"] = marker.get("error") or "等待核对详情、账号及种子哈希"
                if not record.get("torrent_ids", {}).get(k):
                    entry.pop("confirmed_no_prior", None)
        if sid in task.exempt_site_ids and rule.mode != "local" and entry.get("confirmed_no_prior"):
            times = [cache.get("negative_checked", {}).get(s, 0) for s in NEGATIVE]
            times.append(cache.get("completed_round", 0))
            start = row.get("completed_at") if row["completed"] else row.get("added_at")
            if not start or min(times) < start:
                entry.pop("confirmed_no_prior", None)
            else:
                expires = min(times) + options.ttl_minutes * 60
                entry["valid_until"] = min(entry.get("valid_until") or expires, expires)
        inherited = record.get("inherited", {}).get(k, {})
        if (
            inherited
            and not detail_mode
            and rule.mode == "local"
            and not entry.get("status")
            and not entry.get("identity_error")
            and k not in restrictions
            and inherited.get("binding") == fingerprint(rule, sites.get(sid, {}))
            # 旧交接记录不含刷流停滞选项。该选项不参与已完成任务的交接。
            and isinstance(inherited.get("policy"), dict)
            and {k: v for k, v in inherited["policy"].items() if k != "stall_reclaim_mib"}
            == rule.model_dump(exclude={"stall_reclaim_mib"})
            and row["completed"]
        ):
            entry = {"inherited": True}
        online[sid] = entry
        if entry.get("status") in NEGATIVE:
            restrictions[k] = dict(id=entry["id"], status=entry["status"], account_id=rule.account_id)
        elif entry.get("status") in POSITIVE and not record.get("identity_conflict"):
            restrictions.pop(k, None)
    # 经本人核实的历史做种时长只用于原归档的本地时长判断。仍由 evaluate 优先处理站点限制。
    proof = record.get("transfer_source", {})
    seconds = finite(proof.get("site_seconds"))
    if seconds and proof.get("manual_release") and proof.get("legacy") and len(ids) == 1:
        sid, = ids
        rule = gateway.policies.get(sid)
        if (rule and rule.mode == "prefer" and rule.adapter == "carpt" and row["completed"]
                and row["sites_complete"] and row["site_ids"] == [sid] and not record.get("identity_conflict")
                and record.get("hash") == row["hash"] and record.get("added_at") == row.get("added_at")
                and record.get("downloader") == task.downloader
                and proof.get("tid") == record.get("torrent_ids", {}).get(str(sid))
                and proof.get("binding") == fingerprint(rule, sites.get(sid, {}))):
            row = dict(row, seed_seconds=max(seconds, finite(row.get("seed_seconds")) or 0))
    result = evaluate(row, gateway.policies, record, task, cfg, online, now)
    # 清理要有本次个人记录或明确的免考证据。本地时长、继承结论和暂停许可都不能代替。
    if (not result["exempt"] and not record.get("transfer_source", {}).get("legacy")
            and len(ids) == 1 and (result["can_transfer"] or result["can_pause"])):
        site_id, = ids
        policy = gateway.policies.get(site_id)
        answer = online.get(site_id, {})
        cache = caches.get(str(site_id), {})
        cleared = (result["state"] == "clear" and answer.get("confirmed_no_prior") is True
                   and not record.get("detail_positive") and not any(record.get("signals", {}).values())
                   and policy and (
                       policy.detection == "detail" and answer.get("marker") is False
                       or policy.detection == "marked" and record.get("signals", {}).get(str(site_id)) is False
                       or policy.detection == "none"))
        # 站点可能只精确到分钟。不能把同一账号之前的一次完成回执用于本任务。
        completed = finite(row.get("completed_at"))
        remote = finite(answer.get("completed_at"))
        passed = (result["state"] == "released" and result["can_transfer"]
                  and answer.get("status") in POSITIVE and not answer.get("inherited")
                  and completed and remote and abs(completed - remote) < 60)
        if (policy and policy.mode != "local" and (passed or cleared)
                and not answer.get("inactive") and not answer.get("error")
                and not record.get("restrictions") and not record.get("identity_conflict")):
            ttl = policy.options(cfg.defaults).ttl_minutes * 60
            times = [cache.get("negative_checked", {}).get(k, 0) for k in NEGATIVE]
            times.append(answer.get("checked_at") if passed else cache.get("completed_round"))
            start = completed if row["completed"] else finite(row.get("added_at"))
            if start and start >= row["added_at"] and all(
                finite(t) and start <= t <= now and now - t < ttl for t in times
            ):
                result["reclaim_until"] = min(times) + ttl
    result.setdefault("reclaim_until", 0)
    if result["can_transfer"] and len(result["details"]) == 1 and result["details"][0].get("zero_reseed"):
        result["reclaim_until"] = result["details"][0]["valid_until"]
        record["history_exempt"] = False
    desired = result.pop("desired")
    owned = result.pop("owned")
    add = desired - set(row["tags"])
    remove = owned - desired
    if (result["state"] == "unknown" and not record.get("restrictions")
            and len(online) == 1 and next(iter(online.values())).get("zero_wait")):
        # 个人记录过期时撤销许可，保持上一次标签。明确待考和失败仍会立即恢复保护。
        add, remove = set(), set()
    # 来源保护只作待核验。其他策略已有保护仍由原规则解除，不在升级时切换标签。
    if (result["state"] == "unknown" and owned and not record.get("restrictions")
            and not any(d.get("detail_reason") for d in result["details"])):
        add, remove = set(), set()
    # 没有新证据时，不批量改标已核对的旧任务。仍禁止交接和暂停。
    if (result["state"] == "unknown" and not record.get("restrictions")
            and any(d.get("detail_reason") for d in result["details"])
            and not record.get("identity_conflict")):
        if owned or set(row["tags"]) & cfg.protection or record.get("state") in ("released","clear"):
            add, remove = set(), set()
            if not owned and not set(row["tags"]) & cfg.protection:
                record["awaiting_refresh"] = True
        if record.get("awaiting_refresh") and not owned:
            add = set()
    else:
        record.pop("awaiting_refresh", None)
    # 旧版把来源标签误当成阳性。只转换本插件自有、从未有阳性证据的标签。
    # 先补待核验，读回确认后才移除旧标签，禁止恢复、转移和暂停。
    if (result["state"] == "unknown" and cfg.confirmed_tag in owned
            and owned <= {cfg.confirmed_tag, cfg.pending_tag}
            and not record.get("restrictions") and not record.get("identity_conflict")
            and not record.get("detail_positive") and not any(record.get("signals", {}).values())
            and not any(d.get("marker") or d.get("online") for d in record.get("details", []))
            and len(result["details"]) == 1 and result["details"][0].get("detail_reason")
            and row.get("sites_complete") and set(row["tags"]) & set(task.extra_tags)
            and not (set(row["tags"]) - owned) & (cfg.protection | {"保留", "勿删"})):
        add, remove = {cfg.pending_tag} - owned, {cfg.confirmed_tag}
        result["reason"] += " · 来源标签不证明考核，改为待核验"
    result.update(owned=sorted(owned), would_add=sorted(add), would_remove=sorted(remove))
    if record.get("legacy_review") or (
        record.get("state") in ("released", "clear") and record.get("owned") and "details" not in record
    ):
        record["legacy_review"] = True
        result["reason"] += " · 历史标签归属需人工复核"
    if record.get("history_exempt") or not row.get("added_at") or record.get("legacy_review"):
        result.update(apply=False, can_transfer=False, can_pause=False, reclaim_until=0)
    if len(ids) == 1:
        sid, = ids
        receipt.update(record, row, task, gateway.policies.get(sid), sites.get(sid, {}),
                       caches.get(str(sid), {}), online.get(sid, {}), result, now, cfg.defaults)
    else:
        record.pop("verified_pass", None)
    return result


def write_labels(gateway, record, new, stop, tags=None):
    """先加后减。读回失败的新增标签保持未知归属，不能在重启后自动认领。"""
    added, removed = [], []
    owned = set(new["owned"])
    record.pop("error", None)
    if new["apply"]:
        try:
            for label in new["would_add"]:
                if stop.is_set():
                    raise RuntimeError("已停用")
                gateway.hr_tags(
                    record["downloader"], record["hash"], add={label}, added_at=record["added_at"],
                    expected_tags=set(tags) | set(added) if tags is not None else None
                )
                added.append(label)
                owned.add(label)
            if new["would_remove"]:
                if stop.is_set():
                    raise RuntimeError("已停用")
                zero = next((d for d in new["details"] if d.get("zero_reseed")), None)
                gateway.hr_tags(
                    record["downloader"],
                    record["hash"],
                    remove=set(new["would_remove"]),
                    added_at=record["added_at"],
                    expected_tags=set(tags) | set(added) if tags is not None else None,
                    **({"zero_completed_at": zero["completed_at"]} if zero else {}),
                )
                removed = new["would_remove"]
                owned.difference_update(removed)
        except Exception as exc:
            record["error"] = f"标签更新未确认（{type(exc).__name__}），继续保护"
            new.update(can_transfer=False, can_pause=False, reclaim_until=0)
            record.pop("verified_pass", None)
    new.update(owned=sorted(owned))
    if added:
        new["would_add"] = []
    if removed:
        new["would_remove"] = []
    return added, removed


def notice_key(record):
    return (
        record.get("state"),
        record.get("error"),
        tuple((i["site_id"], i.get("online"), i.get("urgent")) for i in record.get("details", [])),
    )


def fresh(record, cfg, now):
    expiry = []
    for d in record["details"]:
        rule = next((s for s in cfg.sites if s.site_id == d["site_id"]), None)
        if not rule:
            return 0
        ttl = rule.options(cfg.defaults).ttl_minutes * 60
        expiry.append(min(now, d.get("checked_at") or now) + ttl)
        if d.get("valid_until"):
            expiry.append(d["valid_until"])
    return min(expiry, default=0)
