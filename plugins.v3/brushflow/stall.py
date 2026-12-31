"""Flow 停滞让位。进度和短时占位只在内存中，暂停归属及重试次数随原任务保存。"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Callable

RUNNING = {"downloading", "stalledDL"}
STOPPED = {"pausedDL", "stoppedDL"}
BUSY = RUNNING | {"forcedDL", "queuedDL", "checkingDL", "forcedMetaDL", "metaDL", "allocating"}
HOLD = {
    "保留",
    "勿删",
    "勿暂停",
    "辅种",
    "转移做种",
    "转移已暂停",
    "转移校验中",
    "转移待上报",
    "转移待核对",
}
MARKS = {"刷流停滞", "刷流过期", "刷流异常"}


def tags(row):
    return {i.strip() for i in str(row.get("tags") or "").split(",") if i.strip()}


def read(qb, key):
    rows, error = qb.get_torrents(ids=[key])
    if error or not rows or len(rows) != 1 or rows[0].get("hash") != key:
        return {}
    return rows[0]


def read_after(qb, h, before, confirmed):
    """qB 接受指令后可能暂时返回旧状态。只重读，绝不重放动作。"""
    for delay in (0, 0.15, 0.35, 0.5, 1, 2):
        if delay:
            time.sleep(delay)
        current = read(qb, h)
        if not current:
            continue
        if confirmed(current) or not before(current):
            return current
    return current


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def incomplete(row):
    return (
        number(row.get("completed"))
        and row["completed"] >= 0
        and number(row.get("progress"))
        and 0 <= row["progress"] < 1
        and number(row.get("amount_left"))
        and row["amount_left"] > 0
        and row.get("completion_on") in (0, -1)
    )


def slot_rows(service):
    """qB 的 downloading 过滤器不保证包含所有排队和校验状态。"""
    if getattr(service, "type", None) != "qbittorrent":
        return service.instance.get_downloading_torrents()
    rows, error = service.instance.get_torrents()
    if error or rows is None:
        return None
    return [
        r
        for r in rows
        if r.get("state") in BUSY
        or (r.get("state") in {"moving", "checkingResumeData"} and r.get("amount_left", 1) > 0)
    ]


@dataclass
class Watch:
    progress: dict = field(default_factory=dict)
    reserved: dict = field(default_factory=dict)
    alerts: dict = field(default_factory=dict)
    slots: dict = field(default_factory=dict)
    review: dict = field(default_factory=dict)

    def reserve(self, name, key, tag, now):
        self.reserved[name, key] = (tag, now + 300)

    def unseen(self, name, rows, now, tag=None):
        known = {r.get("hash") if hasattr(r, "get") else getattr(r, "hashString", None) for r in rows}
        for k, (_, until) in list(self.reserved.items()):
            if until <= now or (k[0] == name and k[1] in known):
                self.reserved.pop(k, None)
        return sum(1 for (n, _), (t, _) in self.reserved.items() if n == name and (not tag or t == tag))

    def forget_missing(self, task_id, present):
        for identity in self.progress.keys() | self.review.keys():
            if identity[0] == task_id and identity[1] not in present:
                self.progress.pop(identity, None)
                self.review.pop(identity, None)

    def _confirm_pause(self, qb, h, rec, task, pending, stopped, allowed):
        """只跟进已受理的暂停。标签写入没有布尔回执，以下载器读回为准。"""
        hold = pending["hold"]
        mark = hold["reason"]
        original = set(pending["tags"])

        def same(r, expected):
            return (r.get("added_on") == hold["added"] and incomplete(r)
                    and [r["completed"], r.get("downloaded")] == hold["baseline"]
                    and r["amount_left"] == pending["left"] and tags(r) == expected
                    and not r.get("dlspeed") and not r.get("upspeed"))

        def marked(r):
            return r.get("state") in STOPPED and same(r, original | {mark})

        if stopped.get("state") not in STOPPED or not allowed(stopped):
            return "暂停状态或考核许可变化，保留任务"
        if not pending["sent"]:
            if not same(stopped, original):
                return "暂停后任务身份、进度或标签变化，保留任务"
            self.reserved.pop((task.downloader, h), None)
            pending["sent"] = True
            rec["flow_pause_pending"] = pending
            qb.set_torrents_tag(ids=[h], tags=[mark])
            stopped = read_after(qb, h, lambda r: r.get("state") in STOPPED and same(r, original), marked)
            if not stopped or (stopped.get("state") in STOPPED and same(stopped, original)):
                return "已暂停，标记未确认，下轮复核"
            rec.pop("flow_pause_pending", None)
        if not marked(stopped):
            return "已暂停，标记未确认，需人工核对"
        self.progress.pop((task.id, h), None)
        rec["flow_hold"] = hold
        return mark + "，已确认暂停"

    def evaluate(
        self,
        row,
        rec,
        task,
        cfg,
        now,
        expiry,
        qb,
        allowed: Callable,
        can_start: Callable,
        still_free: Callable,
    ):
        h, state = row["hash"], row.get("state")
        label, added, current = task.brush_tag, row.get("added_on"), tags(row)
        identity = (task.id, h)
        cutoff = getattr(cfg, "global_stall_after", "")
        if cutoff:
            from datetime import datetime
            if not number(added) or added <= datetime.fromisoformat(cutoff).timestamp():
                self.progress.pop(identity, None)
                if incomplete(row) and state in RUNNING:
                    why = "接管前的下载" if number(added) else "添加时间未知"
                    if number(expiry) and now >= expiry:
                        why += "，免费期已过"
                    if "H&R" in current or "H&R待核验" in current:
                        why += "，带考核标签"
                    return why + "，仅观察，仍占用下载位"
                return None
        own = rec.get("flow_hold") or {}
        if (own.get("reason") == "重试中" and own.get("added") == added and not current & MARKS
                and state in {"stalledUP", "queuedUP", "uploading"} and row.get("progress") == 1
                and row.get("amount_left") == 0 and (row.get("completion_on") or 0) > 0):
            rec.pop("flow_hold", None)
            self.progress.pop(identity, None)
            return
        # 不能认领仅有标签或从旧记录重新添加的任务。
        valid = (
            task.enabled
            and not rec.get("deleted")
            and rec.get("task_id") == task.id
            and rec.get("site") == task.site_id
            and rec.get("page_url")
            and label
            and label in current
            and "刷流" in current
            and not current & HOLD
            and not any(t.startswith("MP转移1/") for t in current)
            and number(added)
            and added > 0
            and number(rec.get("time"))
            and abs(added - rec["time"]) <= 180
            and rec.get("flow_added_at", added) == added
            and incomplete(row)
        )
        # 只消费一次。上轮未收到暂停回执的任务、旧暂停及仅带标签的任务没有此凭据。
        pending = rec.pop("flow_pause_pending", None)
        if pending:
            self.progress.pop(identity, None)
            hold = pending["hold"]
            expected = set(pending["tags"]) | ({hold["reason"]} if pending["sent"] else set())
            if (not valid or state not in STOPPED or own.get("reason") == "人工接管"
                    or not cfg.global_stall_pause or not task.allow_stall_pause
                    or not 0 <= now - hold["time"] <= min(2 * task.check_interval, cfg.global_retry_minutes) * 60
                    or hold["added"] != added or current != expected
                    or hold["baseline"] != [row["completed"], row.get("downloaded")]
                    or pending["left"] != row["amount_left"]):
                return "暂停复核超时或任务变化，不自动重试"
            fresh = read(qb, h)
            return self._confirm_pause(qb, h, rec, task, pending, fresh, allowed)
        if (
            own
            and own.get("reason") == "刷流停滞"
            and (
                not valid
                or own.get("added") != added
                or current & MARKS != {"刷流停滞"}
                or state not in STOPPED
            )
        ):
            self.progress.pop(identity, None)
            own["reason"] = "人工接管"
            return "暂停归属、标签或状态变化，不再自动重试"
        if own.get("reason") == "重试中" and (
            not valid or own.get("added") != added or state in STOPPED or current & MARKS
        ):
            own.update(reason="人工接管", exhausted=False)
            self.progress.pop(identity, None)
            return "重试期间身份或暂停状态变化，交给人工处理"
        if not valid or own.get("reason") in {"人工接管", "启动待核实", "刷流过期", "刷流异常"}:
            self.progress.pop(identity, None)
            return
        expired = bool(number(expiry) and now >= expiry)
        if own.get("reason") == "重试中":
            # 只累计连续失败。哪怕只收到一部分未构成完整分块的字节，也重新观察。
            if (own.get("baseline") is not None
                    and own["baseline"] != [row["completed"], row.get("downloaded")]):
                rec.pop("flow_hold", None)
                own = {}
                self.progress.pop(identity, None)

        def matches(fresh, states, expected):
            return (
                fresh.get("state") in states
                and fresh.get("added_on") == added
                and fresh.get("completed") == row.get("completed")
                and fresh.get("amount_left") == row.get("amount_left")
                and fresh.get("downloaded") == row.get("downloaded")
                and not fresh.get("dlspeed") and not fresh.get("upspeed")
                and tags(fresh) == expected
                and incomplete(fresh)
            )

        if state not in RUNNING:
            self.progress.pop(identity, None)
            if state not in STOPPED or own.get("reason") != "刷流停滞":
                return
            if expired or own["attempts"] >= cfg.global_retry_limit:
                mark = "刷流过期" if expired else "刷流异常"
                if cfg.global_stall_pause and task.allow_stall_pause:
                    if matches(read(qb, h), STOPPED, current):
                        qb.set_torrents_tag(ids=[h], tags=[mark])
                        if matches(read(qb, h), STOPPED, current | {mark}):
                            own["reason"] = mark
                            qb.remove_torrents_tag(ids=[h], tag="刷流停滞")
                return mark + "，不自动恢复"
            if now < own["time"] + 60 * cfg.global_retry_minutes:
                return "等待下次重试"
            if not (
                task.allow_stall_pause
                and cfg.global_stall_resume
                and number(expiry)
                and expiry > now
                and number(rec.get("downloadvolumefactor"))
                and rec["downloadvolumefactor"] == 0
                and allowed(row)
                and can_start()
            ):
                return "等待免费、考核、容量及空位确认"
            if not still_free(rec):
                return "未核实当前免费状态"
            if not can_start() or not still_free(rec):
                return "重试前可用名额或免费状态变化"
            fresh = read(qb, h)
            if not matches(fresh, STOPPED, current) or not allowed(fresh):
                return "重试前状态变化"
            # 超时可能已经生效，先保留名额。失败或身份不一致不再重复启动。
            if own.get("baseline") and own["baseline"] != [row["completed"], row.get("downloaded")]:
                own["reason"] = "人工接管"
                return "暂停期间数据有变化，不再自动重试"
            own.update(reason="启动待核实", time=now, attempts=own["attempts"] + 1)
            self.reserve(task.downloader, h, label, now)
            qb.start_torrents(ids=[h])
            result = read_after(qb, h, lambda r: matches(r, STOPPED, current),
                                lambda r: r.get("state") in RUNNING | {"queuedDL"})
            if (
                result.get("state") in RUNNING | {"queuedDL"}
                and result.get("added_on") == added
                and tags(result) == current
                and incomplete(result)
            ):
                qb.remove_torrents_tag(ids=[h], tag="刷流停滞")
                latest = read_after(
                    qb, h, lambda r: r.get("added_on") == added and tags(r) == current,
                    lambda r: "刷流停滞" not in tags(r),
                )
                if (latest.get("added_on") == added and tags(latest) == current - {"刷流停滞"}
                        and latest.get("state") in RUNNING | {"queuedDL"} and incomplete(latest)):
                    own["reason"] = "重试中"
                    if (getattr(cfg, "global_stall_reclaim", False)
                            and own.get("baseline") == [row["completed"], row.get("downloaded")]
                            and own.get("verified_retries", 0) == own["attempts"] - 1):
                        own["verified_retries"] = own["attempts"]
                    return "已普通启动重试"
            return "启动待核实，暂不再次尝试"

        done = row["completed"]
        if current & MARKS:
            self.progress.pop(identity, None)
            return
        last = self.progress.get(identity)
        if (last is None or last[:2] != (added, done) or now < last[2]
                or last[3] != row.get("downloaded") or row.get("dlspeed") or row.get("upspeed")):
            self.progress[identity] = added, done, now, row.get("downloaded")
        if not expired and now - self.progress[identity][2] < 60 * cfg.global_stall_minutes:
            return
        attempts = own.get("attempts", 0) if own.get("added") == added else 0
        mark = "刷流过期" if expired else ("刷流异常" if attempts >= cfg.global_retry_limit else "刷流停滞")
        if (
            not task.allow_stall_pause
            or not cfg.global_stall_pause
            or (expired and not cfg.global_pause_expired)
        ):
            return mark + "，仅提醒"
        if not allowed(row):
            return mark + "，考核保护或结论不明"
        fresh = read(qb, h)
        if not matches(fresh, RUNNING, current) or not allowed(fresh):
            return "暂停前状态变化"
        if qb.stop_torrents(ids=[h]) is not True:
            return "暂停指令未获确认，需人工核对"
        hold = dict(
            added=added, reason=mark, time=now, attempts=attempts,
            baseline=[done, row.get("downloaded")],
            verified_retries=own.get("verified_retries", 0) if own.get("reason") == "重试中" else 0,
            exhausted=bool(mark == "刷流异常" and own.get("reason") == "重试中"
                           and attempts == cfg.global_retry_limit and attempts > 0
                           and own.get("verified_retries") == attempts and not expired),
        )
        pending = dict(hold=hold, tags=sorted(current), left=row["amount_left"], sent=False)
        self.progress.pop(identity, None)
        stopped = read_after(qb, h, lambda r: matches(r, RUNNING, current),
                             lambda r: matches(r, STOPPED, current))
        if not stopped or matches(stopped, RUNNING, current):
            rec["flow_pause_pending"] = pending
            return "暂停待核实，下轮复核"
        if not matches(stopped, STOPPED, current):
            return "暂停后任务身份、进度或标签变化，保留任务"
        return self._confirm_pause(qb, h, rec, task, pending, stopped, allowed)
