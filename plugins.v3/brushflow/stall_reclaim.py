"""只回收刷流插件已确认用尽重试的未完成下载。共享/考核/回执不明时不删文件。"""

from collections.abc import Mapping, Sequence
from datetime import datetime
import hashlib
import json
import re
import time

from .guarded_cleanup import retention_reason
from .hr_labels import protection_tags
from .stall import HOLD, MARKS, STOPPED, incomplete, number, tags
from .stall_files import prove_files, purge_files


def _required_tags(task):
    return {task.brush_tag, "刷流", "已整理", "刷流异常"}


def _no_complete_pieces(qb, h):
    props = qb.torrents_properties(torrent_hash=h)
    states = qb.torrents_piece_states(torrent_hash=h)
    return (isinstance(states, Sequence) and not isinstance(states, (str, bytes))
            and type(props.get("pieces_num")) is int and props["pieces_num"] == len(states) > 0
            and type(props.get("pieces_have")) is int and props["pieces_have"] == 0
            and all(type(s) is int and s in (0, 1) for s in states))


def _confirmed(task, row, rec, qb, *, retired=False):
    from app.sdk.plugin import PluginManager

    manager = PluginManager()
    labels = tags(row)
    extra = labels - _required_tags(task)
    if rec.get("hit_and_run") is True or extra:
        # 站点考核标记只能走专项。助手停用、旧版本、不属于助手的标签均不得改走普通回收。
        total, left = row.get("total_size"), row.get("amount_left")
        if (row["uploaded"] != 0 or len(extra) != 1 or row["progress"] >= 0.01
                or any(type(x) is not int for x in (total, left, row["completed"]))
                or not 0 <= total - left <= max(row["downloaded"], row["completed"])):
            return False
        try:
            confirmed = manager.run_plugin_method("HitAndRun", "confirmed_protection_tag")
            if confirmed not in extra:
                return False
            result = manager.run_plugin_method(
                "HitAndRun", "stall_assessment", task.downloader, row["hash"], row["added_on"],
                task.site_id, rec["page_url"], sorted(labels), rec["flow_hold"]["time"],
                row["downloaded"], row["completed"], total,
            )
            # 退种后只复核原快照的个人考核。qB 此时已无该任务。
            return (isinstance(result, dict) and result.get("can_reclaim_stall") is True
                    and result.get("owned_tag") == confirmed and number(result.get("valid_until"))
                    and (retired or _no_complete_pieces(qb, row["hash"]))
                    and result["valid_until"] > time.time())
        except Exception:
            return False
    result = manager.run_plugin_method(
        "HitAndRun", "assessment", task.downloader, row["hash"], row["added_on"], [task.site_id]
    )
    return (isinstance(result, dict) and result.get("fresh") is True and result.get("state") == "clear"
            and result.get("can_pause") is True and result.get("can_reclaim") is True
            and number(result.get("valid_until")) and result["valid_until"] > time.time())


def _eligible(plugin, task, row, rec):
    own, labels = rec["flow_hold"], tags(row)
    required = _required_tags(task)
    extra = labels - required
    protected = protection_tags()
    blocked = HOLD | {"H&R待核验", "待校验", "待恢复", "MOVIEPILOT"}
    blocked.update(t.strip() for t in re.split(r"[,，\n]", plugin._global_delete_except_tags or "") if t.strip())
    # 专项只能覆盖全局默认的 H&R。站点明确排除的标签、全局额外保护始终优先。
    if extra == {"H&R"}:
        blocked.discard("H&R")
    for value in (task.delete_except_tags, plugin._global_hr_tags):
        blocked.update(t.strip() for t in re.split(r"[,，\n]", value or "") if t.strip())
    added, limit = row.get("added_on"), plugin._global_retry_limit
    cutoff = plugin._global_stall_after
    if cutoff and (not number(added) or added <= datetime.fromisoformat(cutoff).timestamp()):
        return False
    return (
        task.enabled and task.allow_stall_pause and not task.site_hr_active and plugin._enabled
        and plugin._global_stall_enabled and plugin._global_stall_pause
        and plugin._global_stall_resume and plugin._global_stall_reclaim
        and limit > 0 and own.get("exhausted") is True and own.get("reason") == "刷流异常"
        and own.get("attempts") == own.get("verified_retries") == limit
        and own.get("baseline") == [row.get("completed"), row.get("downloaded")]
        and rec.get("deleted") is False and rec.get("task_id") == task.id and rec.get("site") == task.site_id
        and rec.get("page_url") and (rec.get("hit_and_run") is None or type(rec["hit_and_run"]) is bool)
        and type(added) is int and 0 < added <= time.time() and own.get("added") == added == rec.get("flow_added_at")
        and number(rec.get("time")) and abs(rec["time"] - added) <= 180
        and re.fullmatch("[a-f0-9]{40}(?:[a-f0-9]{24})?", row.get("hash", ""))
        and row.get("state") in STOPPED and incomplete(row) and row.get("force_start") is False
        and all(row.get(k) == 0 for k in ("upspeed", "dlspeed", "num_seeds", "num_leechs", "seeding_time"))
        and all(type(row.get(k)) is int and row[k] >= 0 for k in ("uploaded", "downloaded"))
        and task.brush_tag and required <= labels and len(extra) <= 1 and extra <= protected
        and not (required & protected)
        and row.get("category") == (task.qb_category or "")
        and not (labels & blocked) and not any(t.startswith("MP转移1/") for t in labels)
    )


def _snapshot(row):
    keys = ("hash", "added_on", "name", "tags", "category", "save_path", "content_path", "download_path",
            "root_path", "total_size", "state", "completed", "progress", "amount_left", "uploaded", "downloaded")
    return {key: row.get(key) for key in keys}


def _read(qb):
    rows = qb.torrents_info()
    if (not isinstance(rows, Sequence) or isinstance(rows, (str, bytes))
            or any(not isinstance(t, Mapping) or not t.get("hash") for t in rows) or len({t["hash"] for t in rows}) != len(rows)):
        raise ValueError("任务清单不完整")
    return {t["hash"]: t for t in rows}


def _retire(plugin, task, row, rec, roots, proof, digest, active, retention):
    service = plugin.service_info
    qb = service.instance.qbc
    h = row["hash"]
    intent = dict(hash=h, added=row["added_on"], identity=digest, task=task.id)
    # 先写入不可自动重放的意图。崩溃、超时、读回不完整时只保留现场。
    if plugin.get_data("stall_pending") or plugin.get_data("guard_pending"):
        return "已有回收等待核实"
    before = _read(qb)
    fresh = before.get(h)
    def on_hold():
        return (retention != getattr(plugin, "_global_min_retention_hours", 48)
                or retention_reason(fresh, retention, time.time()))

    if (not active() or not fresh or on_hold() or _snapshot(fresh) != _snapshot(row)
            or plugin._global_cleanup_roots != roots or not _eligible(plugin, task, fresh, rec)
            or not _confirmed(task, fresh, rec, qb)):
        return "退出前状态变化，保留任务和文件"
    plugin.save_data("stall_pending", intent)
    if plugin.get_data("stall_pending") != intent or not active():
        raise ValueError("回收意图未保存或已停用")
    if on_hold():
        plugin.save_data("stall_pending", {})
        return "最低保留期变化，等待下轮复查"
    last = dict(hash=h, state="unconfirmed", at=time.time(), files=0)
    try:
        qb.torrents_delete(delete_files=False, torrent_hashes=[h])
        for _ in range(6):
            remaining = _read(qb)
            if h not in remaining and before.keys() - {h} <= remaining.keys():
                break
            time.sleep(0.35)
        else:
            return "退种回执不明，停止自动回收并保留文件"
        rec.update(deleted=True, deleted_time=time.time(), delete_reason="停滞重试耗尽，个人考核核验通过")
        last["state"] = "files_held"
        if (not active() or on_hold() or not plugin._global_stall_reclaim or plugin._global_cleanup_roots != roots
                or not _confirmed(task, fresh, rec, qb, retired=True)):
            return "已退种，核验状态发生变化，保留文件"
        last["files"] = purge_files(plugin, service, fresh, roots, proof)
        last["state"] = "reclaimed"
        return f"重试耗尽，已退种并回收 {last['files']} 个独占文件"
    except Exception:
        return "退出或文件回收未完整确认，请核对记录"
    finally:
        plugin.save_data("stall_last", last)
        if last["state"] != "unconfirmed":
            plugin.save_data("stall_pending", {})


def check(plugin, task, row, rec, owners, active):
    key = (task.id, row["hash"])
    previous = plugin._watch.review.pop(key, None)
    own = rec.get("flow_hold") or {}
    if not own.get("exhausted") or rec.get("deleted"):
        return None
    if row.get("state") not in STOPPED or tags(row) & MARKS != {"刷流异常"}:
        own.update(reason="人工接管", exhausted=False)
        return "暂停或标签变化，停止自动处理"
    retention = getattr(plugin, "_global_min_retention_hours", 48)
    hold = retention_reason(row, retention, time.time())
    if hold:
        return "重试耗尽，" + hold
    if owners != 1 or not active() or not _eligible(plugin, task, row, rec):
        return "重试耗尽，归属、标签或个人考核未放行"
    if plugin.get_data("stall_pending") or plugin.get_data("guard_pending"):
        return "已有回收等待核实"
    roots = list(plugin._global_cleanup_roots)
    service = plugin.service_info
    if not service or service.name != task.downloader or service.type != "qbittorrent":
        return "无法确认下载器，保留任务"
    if not _confirmed(task, row, rec, service.instance.qbc):
        return "重试耗尽，个人考核或分块未核实，保留任务"
    try:
        proof = prove_files(plugin, service, row, roots)
    except (OSError, ValueError):
        return "文件存在共享、路径或引用不明，保留任务"
    evidence = [proof, _snapshot(row), task.site_id, rec["page_url"], own, task.downloader, roots, retention]
    digest = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    now = time.time()
    if not previous or previous[0] != digest or now < previous[1]:
        plugin._watch.review[key] = (digest, now)
        return "重试耗尽，等待下一轮复核独占文件和个人考核"
    if now - previous[1] < 60:
        plugin._watch.review[key] = previous
        return "重试耗尽，等待下一轮复核独占文件和个人考核"
    return _retire(plugin, task, row, rec, roots, proof, digest, active, retention)
