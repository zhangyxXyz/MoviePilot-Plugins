"""纯策略，不依赖 MoviePilot。标签管理权与个人考核结论分别计算。"""

import math
import re
import time
from typing import Literal, Annotated
from pydantic import BaseModel, Field, model_validator, field_validator


def tags(value):
    values = value if isinstance(value, (list, set, tuple)) else [value or ""]
    return list(dict.fromkeys(t.strip() for v in values for t in re.split("[,，\n]", str(v)) if t.strip()))


# 即便旧配置给过来源标签的删除权限，也不允许借考核达标移除它们。
IMMUTABLE = {"保留", "勿删", "辅种", "刷流", "转移做种"}
NEGATIVE = {"pending", "failed"}
POSITIVE = {"passed", "exempt", "pardoned"}
LABELS = {
    "pending": "站点仍在考察",
    "failed": "未达标或有警告",
    "passed": "站点已达标",
    "exempt": "本次明确免考",
    "pardoned": "本次已免罪",
}


class QueryOptions(BaseModel):
    interval_minutes: int | None = Field(None, ge=5, le=1440)
    ttl_minutes: int | None = Field(None, ge=1, le=1440)
    page_limit: int | None = Field(None, ge=1, le=5)
    gap_seconds: int | None = Field(None, ge=5, le=3600)
    backoff_minutes: int | None = Field(None, ge=1, le=1440)
    remind_hours: int | None = Field(None, ge=0, le=720)
    notify: bool | None = None
    apply_tags: bool | None = None
    allow_pause: bool | None = None


class Defaults(QueryOptions):
    @model_validator(mode="after")
    def fill(self):
        for key, value in dict(
            interval_minutes=30,
            ttl_minutes=30,
            page_limit=5,
            gap_seconds=5,
            backoff_minutes=30,
            remind_hours=24,
            notify=False,
            apply_tags=False,
            allow_pause=False,
        ).items():
            if getattr(self, key) is None:
                setattr(self, key, value)
        return self


class SiteRule(QueryOptions):
    site_id: int = Field(gt=0)
    detection: Literal["marked", "all", "none", "detail"] = "marked"
    zero_reseed: bool = Field(default=False, strict=True)
    stall_reclaim_mib: int = Field(default=0, strict=True, ge=0, le=1024)
    detail_ttl_hours: int = Field(default=168, ge=1, le=720)
    detail_batch: int = Field(default=3, ge=1, le=10)
    tracker_hosts: list[str] = Field(default_factory=list)
    extra_tags: list[str] = Field(default_factory=list)
    seed_hours: float = Field(default=168, ge=0, allow_inf_nan=False)
    ratio: float = Field(default=0, ge=0, allow_inf_nan=False)
    ratio_basis: Literal["client", "full_size"] = "client"
    local_match: Literal["any", "all"] = "any"
    require_complete: bool = True
    mode: Literal["local", "prefer", "only"] = "local"
    adapter: Literal["carpt", "audiences"] | None = None
    account_id: str = Field(default="", pattern=r"^(?:[1-9][0-9]{0,19})?$")
    trigger: Literal["completed", "added", "unknown"] = "unknown"
    deadline_hours: int | None = Field(None, ge=1, le=8760)
    rule_seed_hours: float = Field(default=0, ge=0, allow_inf_nan=False)
    rule_ratio: float = Field(default=0, ge=0, allow_inf_nan=False)
    rule_ratio_basis: Literal["client", "full_size"] = "client"
    rule_match: Literal["any", "all"] = "any"

    @field_validator("extra_tags", mode="before")
    @classmethod
    def normalize(cls, v):
        return tags(v)

    @field_validator("tracker_hosts")
    @classmethod
    def hosts(cls, values):
        result = []
        for value in values:
            host = value.lower().strip().rstrip(".")
            if (
                len(host) > 253
                or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", host)
                or ".." in host
            ):
                raise ValueError("Tracker 只填写域名，不含协议、端口、路径或密钥")
            if host not in result:
                result.append(host)
        return result

    @model_validator(mode="after")
    def target(self):
        if self.detection == "detail":
            from .detail import PARSERS
            if self.adapter not in PARSERS or self.mode == "local":
                raise ValueError("详情核验需要支持该能力的站点并启用个人考核查询")
        if self.seed_hours <= 0 and self.ratio <= 0:
            raise ValueError("时长和分享指标至少启用一项")
        if self.mode != "local" and not (self.adapter and self.account_id):
            raise ValueError("在线模式需要选择个人考核页并绑定账号数字 ID")
        return self

    def options(self, defaults):
        return Defaults(
            **{
                k: getattr(self, k) if getattr(self, k) is not None else v
                for k, v in defaults.model_dump().items()
            }
        )


class ScanTask(BaseModel):
    id: str = Field(min_length=1)
    name: str
    enabled: bool = True
    downloader: str = Field(min_length=1)
    cron: str = "7,22,37,52 * * * *"
    extra_tags: list[str] = Field(default_factory=list)
    fallback_hours: float = Field(default=168, gt=0, allow_inf_nan=False)
    remove_extra_tags: bool = False  # 兼容读入旧配置，停用该写权限。
    site_ids: list[int] | None = None
    reclaim_exempt: bool = Field(default=False, strict=True)
    exempt_site_ids: list[Annotated[int, Field(strict=True, gt=0)]] = Field(default_factory=list)

    def matches_sites(self, site_ids):
        return self.site_ids is None or bool(set(self.site_ids) & set(site_ids))

    @field_validator("extra_tags", mode="before")
    @classmethod
    def normalize(cls, v):
        return tags(v)


class Config(BaseModel):
    enabled: bool = False
    confirmed_tag: str = "H&R"
    pending_tag: str = "H&R待核验"
    tag_aliases: list[str] = Field(default_factory=list)
    defaults: Defaults = Field(default_factory=Defaults)
    sites: list[SiteRule] = Field(default_factory=list)
    tasks: list[ScanTask] = Field(default_factory=list)
    started_at: float = 0

    @model_validator(mode="after")
    def validate_all(self):
        self.enabled = any(t.enabled for t in self.tasks)
        for label in (self.confirmed_tag, self.pending_tag):
            if len(tags(label)) != 1 or tags(label)[0] != label or len(label) > 80 or label in IMMUTABLE:
                raise ValueError("保护标签须为单个名称，不与保留或来源标签重名")
        if self.confirmed_tag == self.pending_tag:
            raise ValueError("确认标签与待确认标签须不同")
        names = [t.downloader for t in self.tasks]
        if len(names) != len(set(names)):
            raise ValueError("每个下载器只配置一个扫描任务，避免重复维护标签")
        if len({t.id for t in self.tasks}) != len(self.tasks):
            raise ValueError("扫描任务标识不可重复")
        if len({s.site_id for s in self.sites}) != len(self.sites):
            raise ValueError("站点规则不可重复")
        hosts = [host for s in self.sites for host in s.tracker_hosts]
        if len(set(hosts)) != len(hosts):
            raise ValueError("同一 Tracker 域名不可分给多个站点")
        from apscheduler.triggers.cron import CronTrigger

        for task in self.tasks:
            CronTrigger.from_crontab(task.cron)
            task.exempt_site_ids = sorted(set(task.exempt_site_ids))
            if not task.exempt_site_ids:
                task.reclaim_exempt = False
            if not set(task.exempt_site_ids) <= {s.site_id for s in self.sites} or any(
                not task.matches_sites([sid]) for sid in task.exempt_site_ids
            ):
                raise ValueError("免考站点须有站点规则且在当前下载器的扫描范围内")
        return self

    @property
    def protection(self):
        return {self.confirmed_tag, self.pending_tag, *self.tag_aliases} - IMMUTABLE


def finite(value):
    try:
        value = float(value)
        return value if math.isfinite(value) and value >= 0 else None
    except (ValueError, TypeError, OverflowError):
        return None


def satisfies(row, rule, official=False):
    """两套条件分别估算；站规估算绝不能当成本人已通过。"""
    prefix = "rule_" if official else ""
    hours = getattr(rule, prefix + "seed_hours")
    ratio = getattr(rule, prefix + "ratio")
    metric = finite(row.get("ratio"))
    seed = finite(row.get("seed_seconds"))
    if getattr(rule, prefix + "ratio_basis") == "full_size":
        uploaded, size = finite(row.get("uploaded")), finite(row.get("total_size"))
        metric = uploaded / size if uploaded is not None and size else None
    checks = []
    if hours:
        checks.append(seed is not None and seed >= hours * 3600)
    if ratio:
        checks.append(metric is not None and metric >= ratio)
    match = rule.rule_match if official else rule.local_match
    return bool(checks) and (all(checks) if match == "all" else any(checks))


def evaluate(row, rules, record, task, config, online=None, now=None):
    """逐站计算。来源不明的标签只读，所有义务取交集。"""
    online = online or {}
    now = now or time.time()
    tags_now = set(row["tags"])
    owned = set(record.get("owned", [])) & config.protection & tags_now
    source = tags_now - owned
    manual = bool(source & (config.protection | {"保留", "勿删", "勿暂停", "勿转移"}))
    extra = bool(source & (set(task.extra_tags) - config.protection))
    signals = record.get("signals", {})
    ids = set(row["site_ids"]) | {int(s) for s in signals}
    evidence = record.get("restrictions", {})
    ids.update(int(s) for s in evidence)
    if not row["sites_complete"] or not ids:
        ids.add(0)
    details = []
    for sid in sorted(ids):
        rule = rules.get(sid)
        info = {"site_id": sid, "state": "unknown", "can_pause": False, "apply": False}
        details.append(info)
        if rule is None:
            info["reason"] = f"站点归属不清，保留保护（参考目标 {task.fallback_hours:g} 小时）"
            continue
        opts = rule.options(config.defaults)
        result = online.get(sid, {})
        status = result.get("status")
        signal = signals.get(str(sid))
        # 额外保护和其他下载器复制来的标签不能当成站点证据。
        extra_protection = extra or bool(source & (set(rule.extra_tags) - config.protection))
        marker = result.get("marker")
        detail_mode = rule.detection == "detail"
        hr = rule.detection == "all" or signal is True or (detail_mode and marker is True)
        uncertain = (detail_mode or (rule.detection == "marked" and signal is None) or extra_protection)
        checked_empty = (detail_mode and marker is False and result.get("confirmed_no_prior")
                         and row.get("sites_complete") and not hr)
        local = (row["completed"] or not rule.require_complete) and satisfies(row, rule)
        info.update(
            apply=opts.apply_tags,
            marker=marker,
            detail_checked_at=result.get("detail_checked_at"),
            detail_reason=result.get("detail_reason"),
            valid_until=result.get("valid_until"),
            local_met=local,
            rule_estimate=satisfies(row, rule, True),
            mode=rule.mode,
            online=status,
            online_reason=result.get("reason", ""),
            error=result.get("error") or "",
            checked_at=result.get("checked_at"),
            account_id=rule.account_id,
            remaining=result.get("remaining"),
            window=result.get("window"),
        )
        triggered = (
            row["added_at"]
            if rule.trigger == "added" and "added_at" in row
            else (row.get("completed_at") if rule.trigger == "completed" else None)
        )
        deadline = result.get("deadline") or (
            triggered + rule.deadline_hours * 3600 if triggered and rule.deadline_hours else None
        )
        # 配置免考只对当前下载器的单一、已确认站点生效。在线策略仍核对本人限制。
        exempt = (
            sid in task.exempt_site_ids and task.enabled and task.matches_sites([sid])
            and record.get("downloader") == task.downloader and row.get("sites_complete")
            and len(ids) == 1 and set(row["site_ids"]) == {sid}
            and record.get("added_at") == row.get("added_at") and finite(row.get("added_at"))
            and record.get("hash") == row.get("hash") and not record.get("identity_conflict")
            and not manual and not record.get("history_exempt") and not record.get("legacy_review")
            and not result.get("inactive") and not result.get("error")
            and (rule.mode == "local" or result.get("confirmed_no_prior") is True)
        )
        previous = evidence.get(str(sid))
        if status in NEGATIVE or previous and status not in POSITIVE:
            info.update(state="protected", reason=LABELS.get(status, "上次站点限制尚未解除"))
        elif result.get("identity_error"):
            info.update(reason="站点或下载身份有冲突，等待核对")
        elif status in POSITIVE:
            info.update(state="released", reason=LABELS[status])
        elif result.get("zero_reseed"):
            if manual or owned & {"已整理", "勿暂停", "勿转移"}:
                info.update(apply=False, reason="零下载辅种仍有手工保护或标签归属冲突")
            else:
                info.update(state="clear", zero_reseed=True, torrent_id=result["torrent_id"],
                            completed_at=row["completed_at"],
                            reason="IYUU 零下载辅种，本人四类考核均无此种")
        elif result.get("zero_wait"):
            info.update(zero_wait=True, reason=result["reason"])
        elif exempt:
            info.update(state="clear", exempt=True, reason="按当前下载器配置免考")
        elif checked_empty:
            info.update(state="clear", reason="本人记录已核对，本站种子详情无考核标记")
        elif detail_mode and not result.get("confirmed_no_prior"):
            info.update(state="protected" if hr else "unknown",
                        reason=result.get("reason") or "等待本人考核核验")
        elif detail_mode and marker is None and signal is not True:
            info.update(reason=result.get("detail_reason") or "详情证据不足，保留待核验")
        elif result.get("inherited"):
            info.update(state="released", reason="已确认同次交接，沿用来源的达标结论")
        elif not (hr or uncertain):
            info.update(state="clear", reason="按识别范围无额外考核")
        elif rule.mode != "only" and local:
            info.update(state="released", reason="本地达标")
        else:
            info.update(
                state="protected" if hr else "unknown",
                reason=result.get("reason")
                or ("等待本站个人结论" if rule.mode == "only" else "等待完成及本地达标"),
            )
        if info["state"] in {"unknown", "protected"}:
            if rule.mode == "local" and not local and not previous and status not in NEGATIVE:
                info["local_wait"] = True
            if deadline:
                info["deadline"] = deadline
                info["urgent"] = bool(opts.remind_hours and 0 < deadline - now <= opts.remind_hours * 3600)
        # 未完成可停只限本次下载从开始即被观察、旧记录查全、站点允许。
        info["can_pause"] = bool(
            opts.allow_pause
            and rule.trigger == "completed"
            and not row["completed"]
            and row.get("never_completed") is True
            and not record.get("ever_completed")
            and record.get("from_start")
            and not previous
            and not result.get("identity_error")
            and result.get("confirmed_no_prior")
            and (not detail_mode or checked_empty)
            and status not in NEGATIVE
        )
    states = {d["state"] for d in details}
    state = next(v for v in ("protected", "unknown", "released", "clear") if v in states)
    reason = " · ".join(f"#{d['site_id']} {d['reason']}" for d in details)
    apply = all(d["apply"] for d in details)
    allowed = apply and not manual and not record.get("identity_conflict")
    if manual:
        reason += " · 手动保留或非助手所有的保护标签"
    if record.get("identity_conflict"):
        reason += " · 本次下载身份有冲突"
    desired = {"protected": {config.confirmed_tag}, "unknown": {config.pending_tag}}.get(state, set())
    if not row["sites_complete"] or not row.get("site_ids"):
        allowed = False
    if record.get("identity_conflict"):
        state, desired = "unknown", owned or {config.pending_tag}
    return dict(
        state=state,
        reason=reason,
        details=details,
        exempt=bool(len(details) == 1 and details[0].get("exempt")),
        apply=apply,
        desired=desired,
        owned=owned,
        can_transfer=bool(allowed and row["completed"] and state in {"released", "clear"}),
        can_pause=bool(allowed and all(d["can_pause"] for d in details)),
    )


def decision(row, rules, record, task, config):
    result = evaluate(row, rules, record, task, config)
    return result["state"], result["reason"], result["desired"]
