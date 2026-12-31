import math
import re
from pathlib import PurePosixPath
from datetime import datetime
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, BeforeValidator, Field, field_validator, model_validator


class BrushTaskOrderPayload(BaseModel):
    ids: list[str]


def reorder_tasks(tasks, ids):
    """与自动订阅一致：完整 ID 列表重排，不修改任务对象。"""
    if len(ids) != len(tasks) or len(set(ids)) != len(ids) or set(ids) != set(tasks):
        raise ValueError('任务列表已变化，请刷新后重新排序')
    return {task_id: tasks[task_id] for task_id in ids}


def _normalize_optional_positive_number(value):
    """把历史配置中的空值和 0 统一转换为未设置。"""
    if value is None or value == "":
        return None
    try:
        if float(value) == 0:
            return None
    except (TypeError, ValueError):
        return value
    return value


def _normalize_seed_hours(value):
    """空白沿用上级规则，只有明确填写 0 才取消累计做种要求。"""
    if isinstance(value, bool):
        raise ValueError("累计做种时长须为非负数")
    return None if value == "" else value


SeedHours = Annotated[Optional[float], Field(ge=0, allow_inf_nan=False), BeforeValidator(_normalize_seed_hours)]


class BrushTaskPayload(BaseModel):
    """
    刷流任务新增与更新请求模型
    """

    id: Optional[str] = None
    name: str = Field(..., min_length=1, max_length=80)
    enabled: bool = True
    notify: bool = True
    site_id: int = Field(..., gt=0)
    downloader: str = Field(..., min_length=1, max_length=80)
    brush_interval: int = Field(10, ge=1, le=1440)
    check_interval: int = Field(5, ge=1, le=1440)
    cron: Optional[str] = None
    active_time_range: Optional[str] = None
    site_ratio_control: bool = False
    site_ratio_target: Optional[float] = Field(None, gt=0)
    disksize: Optional[float] = Field(None, gt=0)
    maxupspeed: Optional[float] = Field(None, gt=0)
    maxdlspeed: Optional[float] = Field(None, gt=0)
    maxdlcount: Optional[int] = Field(None, gt=0)
    freeleech: Literal["", "free", "2xfree"] = "free"
    hr: Literal["yes", "no"] = "yes"
    include: Optional[str] = None
    exclude: Optional[str] = None
    size: Optional[str] = None
    seeder: Optional[str] = None
    timezone_offset: float = 0
    pubtime: Optional[str] = None
    min_seed_hours: SeedHours = None
    seed_time: Optional[float] = Field(None, gt=0)
    hr_seed_time: Optional[float] = Field(None, gt=0)
    hr_seed_ratio: Optional[float] = Field(None, ge=0, allow_inf_nan=False)
    hr_ratio_basis: Literal['client', 'full_size'] = 'client'
    seed_ratio: Optional[float] = Field(None, gt=0)
    seed_size: Optional[float] = Field(None, gt=0)
    download_time: Optional[float] = Field(None, gt=0)
    seed_avgspeed: Optional[float] = Field(None, gt=0)
    seed_inactivetime: Optional[float] = Field(None, gt=0)
    delete_size_range: Optional[str] = None
    up_speed: Optional[float] = Field(None, gt=0)
    dl_speed: Optional[float] = Field(None, gt=0)
    auto_archive_days: Optional[float] = Field(None, gt=0)
    save_path: Optional[str] = None
    delete_except_tags: Optional[str] = None
    dedupe_hash: bool = True
    demand_priority: bool = Field(False, strict=True)
    dedupe_downloaders: list[str] = Field(default_factory=list)
    dedupe_site_id: bool = True
    except_subscribe: bool = True
    proxy_delete: bool = False
    del_no_free: Optional[bool] = None
    qb_category: Optional[str] = None
    allow_stall_pause: bool = False
    site_hr_active: bool = False
    site_skip_tips: bool = False
    rss_support: bool = False
    tag: Optional[str] = None

    @field_validator(
        "disksize",
        "maxupspeed",
        "maxdlspeed",
        "maxdlcount",
        "site_ratio_target",
        "seed_time",
        "hr_seed_time",
        "seed_ratio",
        "seed_size",
        "download_time",
        "seed_avgspeed",
        "seed_inactivetime",
        "up_speed",
        "dl_speed",
        "auto_archive_days",
        mode="before",
    )
    @classmethod
    def normalize_optional_positive_number(cls, value):
        """兼容旧版用 0 表示未配置的可选正数配置。"""
        return _normalize_optional_positive_number(value)

    @field_validator("dedupe_downloaders")
    @classmethod
    def normalize_downloaders(cls, value: list[str]) -> list[str]:
        if any(not n.strip() or len(n.strip()) > 80 for n in value):
            raise ValueError("请选择有效的判重下载器")
        return list(dict.fromkeys(n.strip() for n in value))

    @field_validator("name", "downloader")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        """清理必填文本并拒绝纯空白内容"""
        cleaned = str(value or "").strip()
        if not cleaned:
            raise ValueError("字段不能为空")
        return cleaned

    @field_validator(
        "cron",
        "active_time_range",
        "include",
        "exclude",
        "size",
        "seeder",
        "pubtime",
        "delete_size_range",
        "save_path",
        "delete_except_tags",
        "qb_category",
        "tag",
        mode="before",
    )
    @classmethod
    def normalize_optional_text(cls, value):
        """把空白可选文本统一转换为 None"""
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    @field_validator("tag")
    @classmethod
    def validate_tag(cls, value: Optional[str]) -> Optional[str]:
        """qBittorrent 标签不允许包含逗号"""
        if value and "," in value:
            raise ValueError("下载器标签不能包含逗号")
        return value

    @field_validator("size", "seeder", "pubtime", "delete_size_range")
    @classmethod
    def validate_number_range(cls, value: Optional[str]) -> Optional[str]:
        """校验单值或数字范围配置"""
        if value and not re.fullmatch(r"\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?", value):
            raise ValueError("请输入数字或数字范围，例如 10 或 10-80")
        return value

    @field_validator("active_time_range")
    @classmethod
    def validate_active_time_range(cls, value: Optional[str]) -> Optional[str]:
        """校验每日开启时间段格式并允许跨越午夜"""
        if not value:
            return None
        if not re.fullmatch(r"\d{2}:\d{2}-\d{2}:\d{2}", value):
            raise ValueError("开启时间段格式应为 HH:MM-HH:MM")
        start, end = value.split("-", 1)
        datetime.strptime(start, "%H:%M")
        datetime.strptime(end, "%H:%M")
        return value

    @field_validator("include", "exclude")
    @classmethod
    def validate_regex(cls, value: Optional[str]) -> Optional[str]:
        """提前校验选种正则表达式"""
        if value:
            re.compile(value)
        return value

    @model_validator(mode="after")
    def validate_site_ratio_control(self):
        """启用站点分享率控制时要求同时配置有效目标值。"""
        if self.site_ratio_control and self.site_ratio_target is None:
            raise ValueError("启用站点分享率控制时必须设置目标分享率")
        return self


class BrushTaskStatePayload(BaseModel):
    """
    刷流任务启停请求模型
    """

    enabled: bool


class BrushFlowSettingsPayload(BaseModel):
    """
    刷流插件全局设置请求模型
    """

    global_seed_ratio: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    global_seed_size: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    global_download_time: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    global_seed_avgspeed: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    global_hr_seed_time: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    global_del_no_free: bool = False
    global_delete_except_tags: str = "MOVIEPILOT,H&R"
    global_min_retention_hours: int = Field(48, ge=0, le=87600, strict=True)
    global_queued_retention_hours: int = Field(168, ge=0, le=87600, strict=True)
    global_stale_demand_hours: int = Field(0, ge=0, le=87600, strict=True)
    global_tracker_grace_hours: int = Field(0, ge=0, le=2, strict=True)
    global_low_yield_mib: int = Field(1, ge=0, le=1024, strict=True)
    global_low_yield_reclaim: bool = Field(False, strict=True)
    global_on_demand_cleanup: bool = Field(False, strict=True)
    global_cleanup_mode: Literal["preview","retire","reclaim"] = "preview"
    global_cleanup_roots: list[str] = Field(default_factory=list)
    global_iyuu_reclaim: bool = Field(False, strict=True)
    global_iyuu_grace_hours: int = Field(0, ge=0, le=87600, strict=True)
    global_stall_after: str = ""

    @field_validator("global_stall_after")
    @classmethod
    def valid_start(cls, value):
        value = value.strip()
        if value and datetime.fromisoformat(value).tzinfo is None:
            raise ValueError("起点需带时区")
        return value

    global_stall_enabled: bool = True
    global_stall_pause: bool = False
    global_pause_expired: bool = True
    global_stall_resume: bool = False
    global_stall_minutes: int = Field(30, ge=1, le=43200)
    global_retry_minutes: int = Field(120, ge=1, le=43200)
    global_retry_limit: int = Field(3, ge=0, le=20)
    global_stall_notify: bool = False
    global_stall_reclaim: bool = Field(False, strict=True)
    global_hr_guard_enabled: bool = False
    global_hr_tags: str = ""
    global_inactive_hours: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    global_min_seed_hours: SeedHours = None
    enabled: bool = True
    show_sidebar_nav: bool = True
    global_disksize: Optional[float] = Field(None, gt=0)
    global_maxdlcount: Optional[int] = Field(None, gt=0)
    global_maxupspeed: Optional[float] = Field(None, gt=0)
    global_maxdlspeed: Optional[float] = Field(None, gt=0)
    global_proxy_delete: bool = False
    global_delete_size_range: Optional[str] = None

    @field_validator("global_stale_demand_hours")
    @classmethod
    def validate_demand_hours(cls, value: int) -> int:
        if 0 < value < 48:
            raise ValueError("Tracker 观察期至少 48 小时，填 0 关闭")
        return value

    @model_validator(mode="before")
    @classmethod
    def clear_global_delete_size_range_when_disabled(cls, data):
        """关闭全局动态删种时忽略隐藏阈值，确保无效草稿不会阻止保存。"""
        if not isinstance(data, dict):
            return data
        enabled = data.get("global_proxy_delete", False)
        if enabled not in (False, None, 0, "", "0", "false", "False"):
            return data
        normalized = dict(data)
        normalized["global_delete_size_range"] = None
        return normalized

    @field_validator(
        "global_inactive_hours",
        "global_seed_ratio",
        "global_seed_size",
        "global_download_time",
        "global_seed_avgspeed",
        "global_hr_seed_time",

        "global_disksize",
        "global_maxdlcount",
        "global_maxupspeed",
        "global_maxdlspeed",
        mode="before",
    )
    @classmethod
    def normalize_optional_positive_number(cls, value):
        """兼容全局限额中用于表示不限的空值和 0。"""
        return _normalize_optional_positive_number(value)

    @field_validator("global_delete_size_range", mode="before")
    @classmethod
    def normalize_global_delete_size_range(cls, value):
        """清理全局动态删种阈值中的空白值。"""
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    @field_validator("global_delete_size_range")
    @classmethod
    def validate_global_delete_size_range(cls, value: Optional[str]) -> Optional[str]:
        """校验全局动态删种的单值或区间阈值。"""
        if value and not re.fullmatch(r"\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?", value):
            raise ValueError("请输入数字或数字范围，例如 100 或 50-100")
        if value:
            limits = [float(item) for item in value.split("-")]
            if any(not math.isfinite(item) or item <= 0 for item in limits) or (len(limits) > 1 and limits[0] >= limits[1]):
                raise ValueError("动态删种区间下限必须小于上限")
        return value

    @model_validator(mode="after")
    def validate_global_dynamic_delete(self):
        """启用全局动态删种时要求配置有效体积阈值。"""
        if self.global_proxy_delete and not self.global_delete_size_range:
            raise ValueError("启用全局动态删种时必须设置动态删种阈值")
        if self.global_proxy_delete and "-" not in self.global_delete_size_range:
            raise ValueError("全局删除策略需分别设置开始清理和停止清理容量")
        if self.global_on_demand_cleanup and not (
            self.global_proxy_delete and self.global_cleanup_mode == "reclaim"
            and self.global_disksize and math.isfinite(self.global_disksize)
        ):
            raise ValueError("按需清理需要开启容量清理、允许回收文件并设置刷流容量上限")
        if self.global_stall_reclaim and not (
            self.global_stall_enabled and self.global_stall_pause and self.global_stall_resume
            and self.global_retry_limit > 0
        ):
            raise ValueError("停滞回收需要启用检查、暂停和重试，并允许至少一次重试")
        if self.global_stall_reclaim or (self.global_proxy_delete and self.global_cleanup_mode == "reclaim"):
            roots = [PurePosixPath(value) for value in self.global_cleanup_roots]
            if not roots or any(
                path.anchor != "/" or len(path.parts) < 2 or ".." in path.parts or "\x00" in str(path)
                for path in roots
            ):
                raise ValueError("回收文件需指定独立刷流目录的绝对路径，不可使用根目录或上级目录")
        return self
