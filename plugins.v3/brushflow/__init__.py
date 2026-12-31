import base64
import copy
import hashlib
import json
import math
import re
import shutil
import threading
import time
import uuid
from functools import wraps
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple, Union
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urljoin, urlparse, urlunparse
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger
from fastapi import Query

from app import schemas
from app.api.endpoints.plugin import register_plugin_api
from app.chain.download import DownloadChain
from app.chain.torrents import TorrentsChain
from app.sdk.config import settings
from app.sdk.media import MediaInfo
from app.sdk.events import Event, eventmanager
from app.sdk.media import MetaInfo
from app.db.oper.site import SiteOper
from app.db.oper.subscribe import SubscribeOper
from app.sdk.services import DownloaderHelper
from app.sdk.network import SitesHelper
from app.runtime.thread import ThreadHelper
from app.sdk.logging import logger
from app.modules.qbittorrent import Qbittorrent
from app.modules.transmission import Transmission
from app.plugins import _PluginBase
from app.scheduler import Scheduler
from app.schemas import MediaType, NotificationType, ServiceInfo, TorrentInfo
from app.schemas.types import EventType
from app.sdk.network import RequestUtils
from app.sdk.utilities import StringUtils

from .dedupe import (
    DuplicateTorrent, IdentityUnavailable, adding, check_other_downloaders, content_hashes, detail_keys, inventory,
)

from .models import BrushFlowSettingsPayload, BrushTaskPayload, BrushTaskStatePayload, BrushTaskOrderPayload, reorder_tasks


def config_serialized(method):
    """排序和编辑共用配置锁，避免并发保存覆盖任务。"""
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self._config_lock:
            return method(self, *args, **kwargs)
    return wrapped


TASK_CONFIG_FIELDS = (
    "enabled",
    "notify",
    "site_id",
    "downloader",
    "brush_interval",
    "check_interval",
    "cron",
    "active_time_range",
    "site_ratio_control",
    "site_ratio_target",
    "disksize",
    "maxupspeed",
    "maxdlspeed",
    "maxdlcount",
    "freeleech",
    "hr",
    "include",
    "exclude",
    "size",
    "seeder",
    "timezone_offset",
    "pubtime",
    "min_seed_hours",
    "seed_time",
    "hr_seed_time",
    "hr_seed_ratio",
    "hr_ratio_basis",
    "seed_ratio",
    "seed_size",
    "download_time",
    "seed_avgspeed",
    "seed_inactivetime",
    "delete_size_range",
    "up_speed",
    "dl_speed",
    "auto_archive_days",
    "save_path",
    "delete_except_tags",
    "dedupe_hash",
    "demand_priority",
    "dedupe_downloaders",
    "dedupe_site_id",
    "except_subscribe",
    "proxy_delete",
    "del_no_free",
    "qb_category",
    "allow_stall_pause",
    "site_hr_active",
    "site_skip_tips",
    "rss_support",
    "tag",
)

LEGACY_SITE_OVERRIDE_FIELDS = {
    "freeleech",
    "hr",
    "include",
    "exclude",
    "size",
    "seeder",
    "timezone_offset",
    "pubtime",
    "min_seed_hours",
    "seed_time",
    "hr_seed_time",
    "hr_seed_ratio",
    "hr_ratio_basis",
    "seed_ratio",
    "seed_size",
    "download_time",
    "seed_avgspeed",
    "seed_inactivetime",
    "save_path",
    "proxy_delete",
    "qb_category",
    "allow_stall_pause",
    "site_hr_active",
    "site_skip_tips",
    "del_no_free",
    "rss_support",
}

GLOBAL_LIMIT_FIELDS = (
    "global_seed_ratio",
    "global_seed_size",
    "global_download_time",
    "global_seed_avgspeed",
    "global_hr_seed_time",

    "global_min_seed_hours",
    "global_inactive_hours",
    "global_disksize",
    "global_maxdlcount",
    "global_maxupspeed",
    "global_maxdlspeed",
)

STALL_DEFAULTS = {'global_stall_after':'','global_cleanup_mode':'preview','global_cleanup_roots':[],'global_stall_enabled': True, 'global_stall_pause': False, 'global_pause_expired': True, 'global_stall_resume': False, 'global_stall_minutes': 30, 'global_retry_minutes': 120, 'global_retry_limit': 3, 'global_stall_notify': False, 'global_stall_reclaim': False,
                  'global_iyuu_reclaim': False, 'global_iyuu_grace_hours': 0, 'global_min_retention_hours': 48,
                  'global_on_demand_cleanup': False, 'global_queued_retention_hours': 168,
                  'global_stale_demand_hours': 0, 'global_tracker_grace_hours': 0, 'global_low_yield_mib': 1,
                  'global_low_yield_reclaim': False}

GLOBAL_DYNAMIC_DELETE_FIELDS = (
    *STALL_DEFAULTS,
    "global_hr_tags",
    "global_hr_guard_enabled",
    "global_del_no_free",
    "global_delete_except_tags",
    "global_proxy_delete",
    "global_delete_size_range",
)


class BrushTaskConfig:
    """
    单个站点刷流任务的运行配置
    """

    def __init__(self, config: dict):
        """读取并标准化一项刷流任务配置"""
        self.id = str(config.get("id") or uuid.uuid4().hex)
        self.name = str(config.get("name") or "刷流任务").strip()
        self.dedupe_hash = bool(config.get("dedupe_hash", True))
        self.demand_priority = config.get("demand_priority") is True
        self.dedupe_downloaders = config.get("dedupe_downloaders", [])
        self.dedupe_site_id = bool(config.get("dedupe_site_id", True))
        self.enabled = bool(config.get("enabled", True))
        self.notify = bool(config.get("notify", True))
        self.site_id = int(config.get("site_id") or 0)
        self.downloader = str(config.get("downloader") or "").strip()
        self.brush_interval = max(int(self._parse_number(config.get("brush_interval")) or 10), 1)
        self.check_interval = max(int(self._parse_number(config.get("check_interval")) or 5), 1)
        self.cron = self._clean_text(config.get("cron"))
        self.active_time_range = self._clean_text(config.get("active_time_range"))
        self.site_ratio_control = bool(config.get("site_ratio_control", False))
        self.site_ratio_target = self._parse_number(config.get("site_ratio_target"))
        self.disksize = self._parse_number(config.get("disksize"))
        self.maxupspeed = self._parse_number(config.get("maxupspeed"))
        self.maxdlspeed = self._parse_number(config.get("maxdlspeed"))
        self.maxdlcount = self._parse_number(config.get("maxdlcount"))
        self.freeleech = config.get("freeleech", "free")
        self.hr = config.get("hr", "yes")
        self.include = self._clean_text(config.get("include"))
        self.exclude = self._clean_text(config.get("exclude"))
        self.size = self._clean_text(config.get("size"))
        self.seeder = self._clean_text(config.get("seeder"))
        self.timezone_offset = float(self._parse_number(config.get("timezone_offset")) or 0)
        self.pubtime = self._clean_text(config.get("pubtime"))
        target = config.get("min_seed_hours")
        self.min_seed_hours = None if isinstance(target, bool) else self._parse_number(target)
        self.seed_time = self._parse_number(config.get("seed_time"))
        self.hr_seed_time = self._parse_number(config.get("hr_seed_time"))
        self.hr_seed_ratio = self._parse_number(config.get("hr_seed_ratio"))
        self.hr_ratio_basis = config.get("hr_ratio_basis") or "client"
        self.seed_ratio = self._parse_number(config.get("seed_ratio"))
        self.seed_size = self._parse_number(config.get("seed_size"))
        self.download_time = self._parse_number(config.get("download_time"))
        self.seed_avgspeed = self._parse_number(config.get("seed_avgspeed"))
        self.seed_inactivetime = self._parse_number(config.get("seed_inactivetime"))
        self.delete_size_range = self._clean_text(config.get("delete_size_range"))
        self.up_speed = self._parse_number(config.get("up_speed"))
        self.dl_speed = self._parse_number(config.get("dl_speed"))
        self.auto_archive_days = self._parse_number(config.get("auto_archive_days"))
        self.save_path = self._clean_text(config.get("save_path"))
        self.delete_except_tags = self._clean_text(config.get("delete_except_tags"))
        self.except_subscribe = bool(config.get("except_subscribe", True))
        self.proxy_delete = bool(config.get("proxy_delete", False))
        self.del_no_free = config.get("del_no_free")
        self.qb_category = self._clean_text(config.get("qb_category"))
        self.allow_stall_pause = config.get("allow_stall_pause") is True
        self.site_hr_active = bool(config.get("site_hr_active", False))
        self.site_skip_tips = bool(config.get("site_skip_tips", False))
        self.rss_support = bool(config.get("rss_support", False))
        self.tag = self._clean_text(config.get("tag"))

    @property
    def brush_tag(self) -> str:
        """保留自定义标签；默认按站点名称生成，站点不存在时回退到任务 ID。"""
        if self.tag:
            return self.tag
        site_name = BrushFlow._get_site_name(self.site_id) if self.site_id else None
        return f"刷流-{site_name}" if site_name else f"刷流-{self.id[:8]}"

    @staticmethod
    def _clean_text(value: Any) -> Optional[str]:
        """把空白文本标准化为 None"""
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    @staticmethod
    def _parse_number(value: Any) -> Optional[Union[int, float]]:
        """兼容解析历史配置中的整数、浮点数和空值"""
        if value is None or value == "":
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return int(number) if number.is_integer() else number

    def to_dict(self) -> Dict[str, Any]:
        """返回可持久化和供前端编辑的任务配置"""
        data = {"id": self.id, "name": self.name}
        data.update({field: getattr(self, field) for field in TASK_CONFIG_FIELDS})
        return data


class BrushFlow(_PluginBase):
    """
    多站点独立任务刷流插件
    """

    plugin_name = "站点刷流"
    plugin_desc = "自动托管多个站点刷流任务，并独立调度、统计与诊断。"
    plugin_icon = "brush-flow.png"
    plugin_version = "6.13.1"
    plugin_author = "seiun, jxxghp,InfinityPacer,Seed680"
    author_url = "https://github.com/zhangyxXyz/MoviePilot-Plugins"
    plugin_config_prefix = "brushflow_"
    plugin_order = 21
    auth_level = 2

    DATA_SCHEMA_VERSION = 2
    MAX_RUN_HISTORY = 50
    GLOBAL_BRUSH_TAG = "刷流"
    TASK_DATA_NAMES = ("torrents", "archived", "unmanaged", "statistic", "runs", "download_failures")

    def init_plugin(self, config: dict = None) -> None:
        """初始化全局开关、任务配置、运行锁和历史数据迁移"""
        raw_config = config or {}
        self._config_lock = threading.RLock()
        self._task_context = threading.local()
        self._task_locks: Dict[str, threading.Lock] = {}
        self._brush_lock = threading.RLock()
        from .stall import Watch
        self._watch = Watch()
        controls = {k: raw_config.get(k, v) for k, v in STALL_DEFAULTS.items()}
        if controls["global_on_demand_cleanup"]:
            controls.update({k: raw_config.get(k) for k in
                             ("global_proxy_delete", "global_delete_size_range", "global_disksize")})
        parsed = BrushFlowSettingsPayload(**controls)
        for key in STALL_DEFAULTS:
            setattr(self, "_" + key, getattr(parsed, key))
        self._global_delete_lock = threading.Lock()
        self._manual_capacity = None
        self._next_yield_sample = 0
        self._runtime_lock = threading.Lock()
        self._runtime: Dict[str, dict] = {}
        self._subscribe_infos: Dict[str, List[str]] = {}
        self._enabled = bool(raw_config.get("enabled", False))
        self._show_sidebar_nav = bool(raw_config.get("show_sidebar_nav", True))

        legacy_config = not isinstance(raw_config.get("tasks"), list) and bool(raw_config.get("brushsites"))
        for field in GLOBAL_LIMIT_FIELDS:
            value = raw_config.get(field)
            if value is None and legacy_config:
                value = raw_config.get(field.removeprefix("global_"))
            parsed_value = BrushTaskConfig._parse_number(value)
            if field == "global_min_seed_hours" and parsed_value == 0 and not isinstance(value, bool):
                setattr(self, f"_{field}", 0)
            else:
                setattr(self, f"_{field}", parsed_value if parsed_value and parsed_value > 0 else None)
        global_proxy_delete = raw_config.get(
            "global_proxy_delete",
            raw_config.get("proxy_delete", False) if legacy_config else False,
        )
        self._global_del_no_free = bool(raw_config.get("global_del_no_free", False))
        self._global_delete_except_tags = raw_config.get("global_delete_except_tags", "MOVIEPILOT,H&R")
        self._global_hr_guard_enabled = bool(raw_config.get('global_hr_guard_enabled', False))
        self._global_hr_tags = str(raw_config.get('global_hr_tags') or '')
        legacy_delete_range = raw_config.get("delete_size_range") if legacy_config else None
        self._global_proxy_delete, self._global_delete_size_range = self._validate_global_dynamic_delete_config(
            global_proxy_delete,
            raw_config.get("global_delete_size_range", legacy_delete_range),
        )

        task_rows = raw_config.get("tasks") if isinstance(raw_config.get("tasks"), list) else None
        migrated = task_rows is None and bool(raw_config.get("brushsites"))
        if migrated:
            task_rows = self._migrate_legacy_config(raw_config)
        task_rows = task_rows or []

        self._task_configs: Dict[str, BrushTaskConfig] = {}
        for row in task_rows:
            if not isinstance(row, dict):
                continue
            task = BrushTaskConfig(row)
            if not self._validate_task_reference(task, notify=False):
                task.enabled = False
            self._task_configs[task.id] = task
            self._task_locks[task.id] = threading.Lock()
            self._runtime[task.id] = {"state": "idle", "operation": None, "last_error": None}

        normalized = self._current_config()
        if migrated or raw_config != normalized:
            self.update_config(normalized)
        self._migrate_legacy_data()
        self._migrate_torrent_identity_data()

        # V5 为任务增加了唯一标签；启动时回收升级前已经失去任务配置的孤立标签。
        if self._enabled:
            try:
                ThreadHelper().submit(self._cleanup_unused_task_tags)
            except Exception as err:
                logger.warning(f"提交刷流标签清理任务失败：{str(err)}")

        if migrated and raw_config.get("onlyonce") and self._enabled:
            for task in self._task_configs.values():
                if task.enabled:
                    ThreadHelper().submit(self.brush, task.id)
                    ThreadHelper().submit(self.check, task.id)

    def get_state(self) -> bool:
        """返回插件全局启用状态"""
        return bool(getattr(self, "_enabled", False))

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        """当前插件不注册远程命令"""
        return []

    @staticmethod
    def get_render_mode() -> Tuple[str, str]:
        """声明使用 Vue 联邦组件渲染插件界面"""
        return "vue", "dist/assets"

    def get_sidebar_nav(self) -> List[Dict[str, Any]]:
        """向主界面整理分组注册刷流任务入口"""
        if not self.get_state() or not getattr(self, "_show_sidebar_nav", True):
            return []
        return [
            {
                "nav_key": "main",
                "title": "站点刷流",
                "icon": "mdi-sync",
                "section": "organize",
                "permission": "manage",
                "order": 45,
            }
        ]

    def get_api(self) -> List[Dict[str, Any]]:
        """注册 Vue 工作台使用的刷流任务 API"""
        return [
            {
                "path": "/tasks/order",
                "endpoint": self.reorder_task_list,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "调整刷流任务展示顺序",
            },
            {
                "path": "/status",
                "endpoint": self.get_status,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取刷流任务总览",
            },
            {
                "path": "/yield",
                "endpoint": self.get_yield,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "读取刷流收益与低收益预览",
            },
            {
                "path": "/settings",
                "endpoint": self.update_settings,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "更新刷流插件设置",
            },
            {
                "path": "/tasks",
                "endpoint": self.create_task,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "创建刷流任务",
            },
            {
                "path": "/tasks/{task_id}",
                "endpoint": self.get_task_detail,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取刷流任务详情",
            },
            {
                "path": "/tasks/{task_id}",
                "endpoint": self.update_task,
                "methods": ["PUT"],
                "auth": "bear",
                "summary": "更新刷流任务",
            },
            {
                "path": "/tasks/{task_id}",
                "endpoint": self.delete_task,
                "methods": ["DELETE"],
                "auth": "bear",
                "summary": "删除刷流任务",
            },
            {
                "path": "/tasks/{task_id}/state",
                "endpoint": self.update_task_state,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "启用或暂停刷流任务",
            },
            {
                "path": "/tasks/{task_id}/run",
                "endpoint": self.run_task,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "立即执行刷流刷新",
            },
            {
                "path": "/tasks/{task_id}/check",
                "endpoint": self.check_task,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "立即检查刷流种子",
            },
            {
                "path": "/tasks/{task_id}/clear",
                "endpoint": self.clear_task_data,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "清除单个刷流任务数据",
            },
        ]

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """Vue 配置组件只需要接收当前配置模型"""
        return [], self._current_config()

    def get_page(self) -> List[dict]:
        """Vue 详情组件自行通过插件 API 获取页面数据"""
        return []

    def get_dashboard(self, key: str, **kwargs) -> Optional[Tuple[Dict[str, Any], Dict[str, Any], None]]:
        """保留原有仪表板入口并改由 Vue 组件渲染"""
        if not self.get_state():
            return None
        return (
            {"cols": 12, "sm": 6, "md": 6},
            {
                "title": "站点刷流",
                "subtitle": "多任务运行概览",
                "refresh": 30,
                "border": True,
            },
            None,
        )

    def get_service(self) -> List[Dict[str, Any]]:
        """为每个启用任务注册独立的刷流刷新和状态检查服务"""
        if not self.get_state():
            return []
        services: List[Dict[str, Any]] = []
        for task in self._task_configs.values():
            if not task.enabled:
                continue
            if task.cron:
                try:
                    brush_trigger: Union[str, CronTrigger] = CronTrigger.from_crontab(task.cron)
                    brush_kwargs: Dict[str, Any] = {}
                except ValueError as err:
                    logger.error(f"刷流任务 [{task.name}] CRON 表达式无效：{str(err)}")
                    brush_trigger = "interval"
                    brush_kwargs = {"minutes": task.brush_interval}
            else:
                brush_trigger = "interval"
                brush_kwargs = {"minutes": task.brush_interval}
            services.append(
                {
                    "id": f"Task_{task.id}_Brush",
                    "name": f"刷流刷新 - {task.name}",
                    "trigger": brush_trigger,
                    "func": self.brush,
                    "kwargs": brush_kwargs,
                    "func_kwargs": {"task_id": task.id},
                }
            )
            services.append(
                {
                    "id": f"Task_{task.id}_Check",
                    "name": f"刷流检查 - {task.name}",
                    "trigger": "interval",
                    "func": self.check,
                    "kwargs": {"minutes": task.check_interval},
                    "func_kwargs": {"task_id": task.id},
                }
            )
            promotion_expiry = self._next_promotion_expiry(task)
            if promotion_expiry:
                services.append(
                    {
                        "id": f"Task_{task.id}_PromotionExpiry",
                        "name": f"促销到期检查 - {task.name}",
                        "trigger": "date",
                        "func": self._check_promotion_expiry,
                        "kwargs": {"run_date": promotion_expiry},
                        "func_kwargs": {"task_id": task.id},
                    }
                )
        return services

    def stop_service(self) -> None:
        """插件不再维护私有调度器，公共服务由宿主统一停止"""
        self._enabled = False
        with getattr(self, "_runtime_lock", threading.Lock()):
            for runtime in getattr(self, "_runtime", {}).values():
                runtime.update({"state": "idle", "operation": None})

    @property
    def service_info(self) -> Optional[ServiceInfo]:
        """获取当前任务绑定的下载器服务"""
        task = self._get_task_config()
        if not task or not task.downloader:
            return None
        service = DownloaderHelper().get_service(name=task.downloader)
        if not service:
            self._log_and_notify_error(f"刷流任务 [{task.name}] 获取下载器实例失败，请检查配置")
            return None
        if service.instance.is_inactive():
            self._log_and_notify_error(f"刷流任务 [{task.name}] 下载器未连接")
            return None
        return service

    @property
    def downloader(self) -> Optional[Union[Qbittorrent, Transmission]]:
        """返回当前任务绑定的下载器实例"""
        service = self.service_info
        return service.instance if service else None

    def get_status(self) -> schemas.Response:
        """返回全局设置、任务摘要和前端可选项"""
        return schemas.Response(success=True, data=self._build_status_data())

    def get_yield(self) -> schemas.Response:
        """只读已保存的采样，打开面板不触发刷流、退种或站点请求。"""
        from .flow_insights import overview
        return schemas.Response(success=True, data=overview(self))

    @config_serialized
    def update_settings(self, payload: BrushFlowSettingsPayload) -> schemas.Response:
        """更新插件全局开关并刷新宿主任务调度"""
        global_dynamic_delete_was_enabled = self._global_dynamic_delete_enabled()
        if not payload.enabled or not payload.global_stall_enabled:
            self._watch.progress.clear()
            self._watch.alerts.clear()
        self._watch.review.clear()
        self._enabled = payload.enabled
        self._show_sidebar_nav = payload.show_sidebar_nav
        for field in GLOBAL_LIMIT_FIELDS:
            setattr(self, f"_{field}", getattr(payload, field))
        for field in GLOBAL_DYNAMIC_DELETE_FIELDS:
            setattr(self, f"_{field}", getattr(payload, field))
        if (global_dynamic_delete_was_enabled and not self._global_dynamic_delete_enabled()
                and not self._guarded_delete_enabled()):
            for task in self._task_configs.values():
                if task.proxy_delete and not task.delete_size_range:
                    task.proxy_delete = False
        self._save_config()
        self._refresh_scheduler()
        return schemas.Response(success=True, data=self._build_status_data())

    @config_serialized
    def reorder_task_list(self, payload: BrushTaskOrderPayload) -> schemas.Response:
        """只保存展示顺序，不重建调度、不修改任务或运行记录。"""
        try:
            ordered = reorder_tasks(self._task_configs, payload.ids)
        except ValueError as err:
            return schemas.Response(success=False, message=str(err))
        previous = self._task_configs
        self._task_configs = ordered
        try:
            self._save_config()
        except Exception:
            self._task_configs = previous
            raise
        return schemas.Response(success=True)

    @config_serialized
    def create_task(self, payload: BrushTaskPayload) -> schemas.Response:
        """创建一个站点与下载器均独立的刷流任务"""
        task_data = payload.model_dump()
        task_data["id"] = uuid.uuid4().hex
        if "dedupe_downloaders" not in payload.model_fields_set:
            task_data["dedupe_downloaders"] = list(DownloaderHelper().get_configs())
        task = BrushTaskConfig(task_data)
        if not self._validate_task_reference(task):
            return schemas.Response(success=False, message="站点或下载器配置无效")
        self._task_configs[task.id] = task
        self._task_locks[task.id] = threading.Lock()
        self._runtime[task.id] = {"state": "idle", "operation": None, "last_error": None}
        self._save_config()
        self._refresh_scheduler()
        return schemas.Response(success=True, data=self._build_task_detail(task.id))

    def get_task_detail(
        self,
        task_id: str,
        state: str = Query("active", pattern="^(active|deleted|all)$"),
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=10, le=200),
    ) -> schemas.Response:
        """分页返回任务配置、统计、诊断记录和种子明细"""
        if task_id not in self._task_configs:
            return schemas.Response(success=False, message="刷流任务不存在")
        return schemas.Response(
            success=True,
            data=self._build_task_detail(task_id, state=state, page=page, page_size=page_size),
        )

    @config_serialized
    def update_task(self, task_id: str, payload: BrushTaskPayload) -> schemas.Response:
        """更新任务配置并保持原任务 ID 与历史数据关联"""
        if task_id not in self._task_configs:
            return schemas.Response(success=False, message="刷流任务不存在")
        if self._is_task_busy(task_id):
            return schemas.Response(success=False, message="任务正在执行，请稍后再修改")
        task_data = payload.model_dump()
        task_data["id"] = task_id
        if "dedupe_downloaders" not in payload.model_fields_set:
            task_data["dedupe_downloaders"] = self._task_configs[task_id].dedupe_downloaders
        task = BrushTaskConfig(task_data)
        if not self._validate_task_reference(task):
            return schemas.Response(success=False, message="站点或下载器配置无效")
        self._task_configs[task_id] = task
        self._save_config()
        self._refresh_scheduler()
        return schemas.Response(success=True, data=self._build_task_detail(task_id))

    @config_serialized
    def delete_task(self, task_id: str) -> schemas.Response:
        """删除没有活跃种子的任务及其独立历史数据"""
        task = self._task_configs.get(task_id)
        if not task:
            return schemas.Response(success=False, message="刷流任务不存在")
        if self._is_task_busy(task_id):
            return schemas.Response(success=False, message="任务正在执行，请稍后再删除")
        torrents = self._get_task_data(task_id, "torrents") or {}
        active_count = sum(1 for item in torrents.values() if not item.get("deleted"))
        if active_count:
            return schemas.Response(success=False, message="任务仍有活跃种子，请先处理后再删除")
        self._task_configs.pop(task_id, None)
        self._task_locks.pop(task_id, None)
        self._runtime.pop(task_id, None)
        for data_name in self.TASK_DATA_NAMES:
            self.del_data(self._task_data_key(task_id, data_name))
        self._save_config()
        self._refresh_scheduler()
        try:
            # 删除接口不应被下载器网络请求阻塞，标签清理由后台线程完成。
            ThreadHelper().submit(self._cleanup_unused_task_tag, task)
        except Exception as err:
            logger.warning(f"提交刷流任务标签清理失败：{str(err)}")
        return schemas.Response(success=True, data=self._build_status_data())

    @config_serialized
    def update_task_state(self, task_id: str, payload: BrushTaskStatePayload) -> schemas.Response:
        """启用或暂停单个任务并更新对应宿主调度"""
        task = self._task_configs.get(task_id)
        if not task:
            return schemas.Response(success=False, message="刷流任务不存在")
        task.enabled = payload.enabled
        self._save_config()
        self._refresh_scheduler()
        return schemas.Response(success=True, data=self._build_task_detail(task_id))

    def run_task(self, task_id: str) -> schemas.Response:
        """异步提交单个任务的立即刷流刷新"""
        return self._submit_task_operation(task_id, "brush")

    def check_task(self, task_id: str) -> schemas.Response:
        """异步提交单个任务的立即状态检查"""
        return self._submit_task_operation(task_id, "check")

    def clear_task_data(self, task_id: str) -> schemas.Response:
        """清除单个任务的统计、历史与托管记录"""
        if task_id not in self._task_configs:
            return schemas.Response(success=False, message="刷流任务不存在")
        if self._is_task_busy(task_id):
            return schemas.Response(success=False, message="任务正在执行，请稍后再清除")
        for data_name in self.TASK_DATA_NAMES:
            self._save_task_data(task_id, data_name, {} if data_name != "runs" else [])
        return schemas.Response(success=True, data=self._build_task_detail(task_id))

    @eventmanager.register(EventType.PluginReload)
    def reload(self, event: Event) -> None:
        """插件重载后重新注册动态 API 和任务调度"""
        if event and event.event_data.get("plugin_id") == self.__class__.__name__:
            register_plugin_api(plugin_id=self.__class__.__name__)
            Scheduler().update_plugin_job(self.__class__.__name__)

    def _current_config(self) -> Dict[str, Any]:
        """返回插件当前可持久化配置快照"""
        config = {
            "schema_version": self.DATA_SCHEMA_VERSION,
            "enabled": bool(getattr(self, "_enabled", False)),
            "show_sidebar_nav": bool(getattr(self, "_show_sidebar_nav", True)),
            "tasks": [task.to_dict() for task in getattr(self, "_task_configs", {}).values()],
        }
        config.update({field: getattr(self, f"_{field}", None) for field in GLOBAL_LIMIT_FIELDS})
        config.update({field: getattr(self, f"_{field}", None) for field in GLOBAL_DYNAMIC_DELETE_FIELDS})
        return config

    def _save_config(self) -> None:
        """保存全局设置和全部任务配置"""
        self.update_config(self._current_config())

    def _refresh_scheduler(self) -> None:
        """通知宿主按最新任务列表重建插件服务"""
        try:
            Scheduler().update_plugin_job(self.__class__.__name__)
        except Exception as err:
            logger.error(f"更新站点刷流调度失败：{str(err)}")

    def _guarded_delete_enabled(self) -> bool:
        """有保种策略时统一交由共享文件保护执行器删除，避免普通删种绕过保护。"""
        return bool(getattr(self, "_global_hr_tags", "")
                    or getattr(self, "_global_hr_guard_enabled", False)
                    or (getattr(self, "_global_cleanup_mode", None) == "reclaim" and self._global_dynamic_delete_enabled())
                    or getattr(self, "_global_min_seed_hours", None)
                    or getattr(self, "_global_inactive_hours", None)
                    or getattr(self, "_global_del_no_free", False)
                    or any(getattr(self, f"_{field}", None) for field in ('global_seed_ratio', 'global_seed_size', 'global_download_time', 'global_seed_avgspeed', 'global_hr_seed_time'))
                    or any(getattr(t, "min_seed_hours", None) for t in self._task_configs.values())
                    or (self._global_dynamic_delete_enabled() and any(
                        any(getattr(t, field, None) for field in ("min_seed_hours", "seed_time", "seed_ratio", "seed_size", "download_time", "seed_avgspeed", "hr_seed_time", "hr_seed_ratio", "seed_inactivetime", "del_no_free"))
                        for t in self._task_configs.values())))

    def _global_dynamic_delete_enabled(self) -> bool:
        """返回全局动态删种开关与阈值是否同时有效"""
        return bool(
            getattr(self, "_global_proxy_delete", False)
            and getattr(self, "_global_delete_size_range", None)
        )

    @staticmethod
    def _validate_global_dynamic_delete_config(enabled: Any, size_range: Any) -> Tuple[bool, Optional[str]]:
        """复用设置模型校验持久化或迁移得到的全局动态删种配置。"""
        try:
            payload = BrushFlowSettingsPayload.model_validate(
                {
                    "global_proxy_delete": enabled,
                    "global_delete_size_range": size_range,
                }
            )
        except ValueError as err:
            logger.warning(f"全局动态删种配置无效，已自动关闭：{str(err)}")
            return False, None
        return payload.global_proxy_delete, payload.global_delete_size_range

    @staticmethod
    def _promotion_expiry_at(freedate_origin: Any, timezone_offset: float) -> Optional[datetime]:
        """把站点促销截止时间换算为宿主时区中的实际到期时刻"""
        if not freedate_origin:
            return None
        try:
            freedate_text = str(freedate_origin).strip().replace("T", " ").removesuffix("Z")
            site_expiry = datetime.strptime(freedate_text, "%Y-%m-%d %H:%M:%S")
            local_expiry = site_expiry + timedelta(hours=timezone_offset)
            return local_expiry.replace(tzinfo=ZoneInfo(settings.TZ))
        except (TypeError, ValueError) as err:
            logger.warning(f"解析促销截止时间失败：{str(err)}")
            return None

    def _next_promotion_expiry(self, task: BrushTaskConfig) -> Optional[datetime]:
        """返回任务中下一项未完成下载的促销截止时间"""
        if not task.del_no_free and not (getattr(self, "_global_stall_enabled", False) and self._global_pause_expired):
            return None
        now = datetime.now(ZoneInfo(settings.TZ))
        expiries: List[datetime] = []
        torrent_tasks = self._get_task_data(task.id, "torrents") or {}
        for torrent_task in torrent_tasks.values():
            if not isinstance(torrent_task, dict) or torrent_task.get("deleted"):
                continue
            if self._torrent_complete(torrent_task) is not False:
                continue
            expiry = self._promotion_expiry_at(torrent_task.get("freedate"), task.timezone_offset)
            if expiry and expiry > now:
                expiries.append(expiry)
        return min(expiries) if expiries else None

    def _check_promotion_expiry(self, task_id: str) -> None:
        """在最近促销截止时等待当前操作结束，检查后重排下一截止任务"""
        try:
            self.check(task_id, wait_for_lock=True)
        finally:
            self._refresh_scheduler()

    def _validate_task_reference(self, task: BrushTaskConfig, notify: bool = True) -> bool:
        """校验任务引用的私有站点和下载器是否仍然存在"""
        site = SiteOper().get(task.site_id)
        downloader_configs = DownloaderHelper().get_configs()
        valid = bool(
            site
            and not getattr(site, "public", False)
            and task.downloader
            and task.downloader in downloader_configs
        )
        if notify and not valid:
            self._log_and_notify_error(f"刷流任务 [{task.name}] 引用的站点或下载器不存在")
        return valid

    @staticmethod
    def _torrent_has_tag(torrent: Any, tag: str) -> bool:
        """判断 qBittorrent 种子是否仍绑定指定标签"""
        if not isinstance(torrent, dict):
            return False
        tags = {
            item.strip()
            for item in str(torrent.get("tags") or "").split(",")
            if item.strip()
        }
        return tag in tags

    @staticmethod
    def _delete_qbittorrent_tags(service: Any, tags: Union[str, List[str]]) -> bool:
        """删除 qBittorrent 全局标签定义，不调用需要种子 Hash 的 removeTags。"""
        client = getattr(getattr(service, "instance", None), "qbc", None)
        if not client or not tags:
            return False
        client.torrents_delete_tags(tags=tags)
        return True

    def _cleanup_unused_task_tag(
        self,
        task: BrushTaskConfig,
        torrents: Optional[List[Any]] = None,
    ) -> None:
        """仅删除不再被任何 qBittorrent 种子使用的任务唯一标签"""
        if not task or not task.downloader:
            return
        try:
            helper = DownloaderHelper()
            service = helper.get_service(name=task.downloader)
            if not service or not service.instance or not helper.is_downloader("qbittorrent", service=service):
                return
            if torrents is None:
                torrents, error = service.instance.get_torrents()
                if error:
                    logger.warning(f"清理刷流任务 [{task.name}] 标签时获取下载器种子失败")
                    return
            if any(self._torrent_has_tag(torrent, task.brush_tag) for torrent in torrents or []):
                return
            if self._delete_qbittorrent_tags(service, task.brush_tag):
                logger.info(f"清理刷流任务 [{task.name}] 未使用标签：{task.brush_tag}")
        except Exception as err:
            # 标签清理失败不应影响刷流检查或任务删除主流程。
            logger.warning(f"清理刷流任务 [{task.name}] 标签失败：{str(err)}")

    def _cleanup_unused_task_tags(self) -> None:
        """扫描全部 qBittorrent 下载器，清理历史遗留的刷流唯一标签"""
        try:
            helper = DownloaderHelper()
            downloader_names = set(helper.get_configs().keys())
            for downloader_name in downloader_names:
                service = helper.get_service(name=downloader_name)
                if not service or not service.instance or not helper.is_downloader("qbittorrent", service=service):
                    continue
                client = getattr(service.instance, "qbc", None)
                if not client:
                    continue
                all_tags = [str(tag).strip() for tag in client.torrents_tags() or [] if str(tag).strip()]
                task_tags = [tag for tag in all_tags if tag.startswith("刷流-")]
                if not task_tags:
                    continue
                torrents, error = service.instance.get_torrents()
                if error:
                    logger.warning(f"扫描下载器 [{downloader_name}] 刷流标签时获取种子失败")
                    continue
                used_tags = {
                    tag
                    for torrent in torrents or []
                    for tag in {
                        item.strip()
                        for item in str(torrent.get("tags") or "").split(",")
                        if item.strip()
                    }
                }
                unused_tags = [tag for tag in task_tags if tag not in used_tags]
                if unused_tags and self._delete_qbittorrent_tags(service, unused_tags):
                    logger.info(f"清理下载器 [{downloader_name}] 未使用刷流标签：{','.join(unused_tags)}")
        except Exception as err:
            logger.warning(f"扫描清理历史刷流标签失败：{str(err)}")

    def _migrate_legacy_config(self, config: dict) -> List[dict]:
        """把旧全局配置和站点覆盖 JSON 拆分为一站点一任务"""
        overrides = self._parse_legacy_site_overrides(config)
        tasks: List[dict] = []
        for site_id in config.get("brushsites") or []:
            site = SiteOper().get(site_id)
            if not site or getattr(site, "public", False):
                continue
            task_data = {field: config.get(field) for field in TASK_CONFIG_FIELDS if field in config}
            site_override = overrides.get(site.name, {})
            task_data.update(site_override)
            # 旧版会把全局时区小时数转换成分钟后再次持久化，站点覆盖 JSON 则始终保留小时数。
            if "timezone_offset" not in site_override:
                timezone_offset = BrushTaskConfig._parse_number(config.get("timezone_offset")) or 0
                task_data["timezone_offset"] = float(timezone_offset) / 60
            task_data.update(
                {
                    "id": uuid.uuid4().hex,
                    "name": site.name,
                    "site_id": site.id,
                    "enabled": True,
                    "brush_interval": 10,
                    "check_interval": 5,
                }
            )
            tasks.append(BrushTaskConfig(task_data).to_dict())
        return tasks

    @staticmethod
    def _parse_legacy_site_overrides(config: dict) -> Dict[str, dict]:
        """解析旧版允许注释的站点覆盖 JSON"""
        if not config.get("enable_site_config") or not config.get("site_config"):
            return {}
        try:
            content = re.sub(r"//.*?(?:\n|$)", "", str(config.get("site_config"))).strip()
            rows = json.loads(content)
        except (TypeError, ValueError) as err:
            logger.error(f"解析旧版站点独立配置失败：{str(err)}")
            return {}
        overrides: Dict[str, dict] = {}
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict) or not row.get("sitename"):
                continue
            overrides[str(row["sitename"])] = {
                key: row[key] for key in LEGACY_SITE_OVERRIDE_FIELDS if key in row
            }
        return overrides

    def _migrate_legacy_data(self) -> None:
        """按站点把旧全局种子、归档和未托管记录迁移到任务命名空间"""
        if (self.get_data("task_data_schema_version") or 0) >= self.DATA_SCHEMA_VERSION:
            return
        tasks = list(self._task_configs.values())
        by_site_id = {str(task.site_id): task for task in tasks}
        by_site_name = {
            self._get_site_name(task.site_id): task for task in tasks if self._get_site_name(task.site_id)
        }
        for data_name in ("torrents", "archived", "unmanaged"):
            legacy_rows = self.get_data(data_name) or {}
            buckets: Dict[str, dict] = {task.id: {} for task in tasks}
            for item_id, item in legacy_rows.items() if isinstance(legacy_rows, dict) else []:
                task = by_site_id.get(str(item.get("site"))) or by_site_name.get(item.get("site_name"))
                if not task and len(tasks) == 1:
                    task = tasks[0]
                if not task:
                    continue
                migrated_item = dict(item)
                migrated_item.update({"task_id": task.id, "task_name": task.name})
                buckets[task.id][item_id] = migrated_item
            for task_id, rows in buckets.items():
                current = self._get_task_data(task_id, data_name)
                if not current and rows:
                    self._save_task_data(task_id, data_name, rows)
        for task in tasks:
            self._recalculate_statistics(task.id)
        self.save_data("task_data_schema_version", self.DATA_SCHEMA_VERSION)

    def _migrate_torrent_identity_data(self) -> None:
        """移除任务记录中未参与业务判断的旧 IMDb ID 字段。"""
        for task in self._task_configs.values():
            for data_name in ("torrents", "archived", "unmanaged"):
                rows = self._get_task_data(task.id, data_name)
                if not isinstance(rows, dict):
                    continue
                changed = False
                for item in rows.values():
                    if isinstance(item, dict) and "imdbid" in item:
                        item.pop("imdbid", None)
                        changed = True
                if changed:
                    self._save_task_data(task.id, data_name, rows)

    @staticmethod
    def _get_site_name(site_id: int) -> Optional[str]:
        """按站点 ID 获取名称并兼容已删除站点"""
        site = SiteOper().get(site_id)
        return site.name if site else None

    @contextmanager
    def _task_scope(self, task_id: str) -> Iterator[BrushTaskConfig]:
        """在当前线程中绑定任务上下文，供深层核心逻辑读取"""
        previous = getattr(self._task_context, "task_id", None)
        self._task_context.task_id = task_id
        try:
            task = self._task_configs.get(task_id)
            if not task:
                raise KeyError(f"刷流任务不存在：{task_id}")
            yield task
        finally:
            if previous is None:
                if hasattr(self._task_context, "task_id"):
                    delattr(self._task_context, "task_id")
            else:
                self._task_context.task_id = previous

    @contextmanager
    def _all_task_locks_scope(self) -> Iterator[None]:
        """按任务 ID 顺序锁定全部任务，保护跨任务删种的数据一致性"""
        acquired_locks: List[threading.Lock] = []
        try:
            for task_id in sorted(self._task_configs):
                task_lock = self._task_locks.setdefault(task_id, threading.Lock())
                task_lock.acquire()
                acquired_locks.append(task_lock)
            yield
        finally:
            for task_lock in reversed(acquired_locks):
                task_lock.release()

    def _get_task_config(self, task_id: Optional[str] = None) -> Optional[BrushTaskConfig]:
        """获取显式任务或当前线程绑定的任务配置"""
        resolved_id = task_id or getattr(self._task_context, "task_id", None)
        return self._task_configs.get(resolved_id) if resolved_id else None

    def __get_brush_config(self, sitename: str = None) -> Optional[BrushTaskConfig]:
        """兼容核心逻辑获取当前任务配置"""
        task = self._get_task_config()
        if task or not sitename:
            return task
        return next(
            (item for item in self._task_configs.values() if self._get_site_name(item.site_id) == sitename),
            None,
        )

    @staticmethod
    def _task_data_key(task_id: str, data_name: str) -> str:
        """生成任务独立的插件数据键"""
        return f"task.{task_id}.{data_name}"

    def _get_task_data(self, task_id: str, data_name: str) -> Any:
        """读取指定任务的独立持久化数据"""
        return self.get_data(self._task_data_key(task_id, data_name))

    def _save_task_data(self, task_id: str, data_name: str, value: Any) -> None:
        """保存指定任务的独立持久化数据"""
        self.save_data(self._task_data_key(task_id, data_name), value)

    def _current_task_data(self, data_name: str, default: Any = None) -> Any:
        """读取当前线程任务的数据并提供缺省值"""
        task = self._get_task_config()
        if not task:
            return default
        value = self._get_task_data(task.id, data_name)
        return default if value is None else value

    def _save_current_task_data(self, data_name: str, value: Any) -> None:
        """保存当前线程任务的数据"""
        task = self._get_task_config()
        if task:
            self._save_task_data(task.id, data_name, value)

    def _submit_task_operation(self, task_id: str, operation: str) -> schemas.Response:
        """校验运行条件后把手动操作提交到宿主线程池"""
        task = self._task_configs.get(task_id)
        if not task:
            return schemas.Response(success=False, message="刷流任务不存在")
        if not self.get_state() or not task.enabled:
            return schemas.Response(success=False, message="插件或任务未启用")
        if not self._mark_task_queued(task_id, operation):
            return schemas.Response(success=False, message="任务已有操作正在执行")
        target = self.brush if operation == "brush" else self.check
        try:
            if operation=="check":
                ThreadHelper().submit(target, task_id, preview=True)
            else:
                ThreadHelper().submit(target, task_id)
        except Exception as err:
            self._set_runtime(task_id, state="idle", operation=None, last_error=str(err))
            logger.error(f"提交刷流任务 [{task.name}] 失败：{str(err)}")
            return schemas.Response(success=False, message="任务提交失败")
        return schemas.Response(success=True, message="任务已提交", data=self._task_summary(task_id))

    def _is_task_busy(self, task_id: str) -> bool:
        """判断任务是否已经排队或正在执行，保护运行中的配置与数据"""
        task_lock = self._task_locks.get(task_id)
        with self._runtime_lock:
            runtime = self._runtime.get(task_id, {})
            return bool(
                runtime.get("state") in {"queued", "running"}
                or (task_lock and task_lock.locked())
            )

    def _mark_task_queued(self, task_id: str, operation: str) -> bool:
        """以原子方式把空闲任务标记为排队，避免重复提交手动操作"""
        with self._runtime_lock:
            runtime = self._runtime.setdefault(
                task_id,
                {"state": "idle", "operation": None, "last_error": None},
            )
            if runtime.get("state") in {"queued", "running"}:
                return False
            runtime.update({"state": "queued", "operation": operation, "last_error": None})
            return True

    def _set_runtime(self, task_id: str, **updates: Any) -> None:
        """线程安全地更新任务瞬时运行状态"""
        with self._runtime_lock:
            runtime = self._runtime.setdefault(task_id, {"state": "idle", "operation": None, "last_error": None})
            runtime.update(updates)

    def _append_run(self, task_id: str, report: dict) -> None:
        """保存最近的刷流或检查诊断记录"""
        history = self._get_task_data(task_id, "runs") or []
        stored_report = {
            **report,
            "reason_counts": dict(report.get("reason_counts") or {}),
        }
        history.insert(0, stored_report)
        self._save_task_data(task_id, "runs", history[: self.MAX_RUN_HISTORY])

    def _build_status_data(self) -> Dict[str, Any]:
        """组装工作台总览、任务摘要和可选站点下载器"""
        site_user_data = (
            self._latest_site_user_data_by_domain()
            if any(task.site_ratio_control for task in self._task_configs.values())
            else {}
        )
        task_rows = [
            self._task_summary(task_id, site_user_data_by_domain=site_user_data)
            for task_id in self._task_configs
        ]
        aggregate = {
            "task_count": len(task_rows),
            "enabled_count": sum(1 for row in task_rows if row.get("enabled")),
            "running_count": sum(
                1 for row in task_rows if row.get("state") in {"running", "brush", "check"}
            ),
            "active_count": sum(row.get("statistic", {}).get("active", 0) for row in task_rows),
            "uploaded": sum(row.get("statistic", {}).get("uploaded", 0) for row in task_rows),
            "downloaded": sum(row.get("statistic", {}).get("downloaded", 0) for row in task_rows),
            "seeding_size": sum(row.get("seeding_size", 0) for row in task_rows),
        }
        site_options = [
            {"title": site.get("name"), "value": site.get("id")}
            for site in SitesHelper().get_indexers()
            if not site.get("public")
        ]
        downloader_options = [
            {"title": item.name, "value": item.name}
            for item in DownloaderHelper().get_configs().values()
        ]
        return {
            "enabled": self.get_state(),
            "show_sidebar_nav": self._show_sidebar_nav,
            "stall_alerts": dict(self._watch.alerts) if getattr(self,"_watch",None) else {},
            "slot_snapshot": dict(self._watch.slots) if getattr(self, "_watch", None) else {},
            "capacity_preview": getattr(self, "_manual_capacity", None) or self.get_data("guard_last_run") or {},
            "stall_reclaim": {
                "enabled": getattr(self, "_global_stall_reclaim", False),
                "pending": bool(self.get_data("stall_pending")),
                "observing": len(getattr(getattr(self, "_watch", None), "review", {})),
                "last": self.get_data("stall_last") or {},
            },
            "guarded_delete_enabled": self._guarded_delete_enabled(),
            **{field: getattr(self, f"_{field}", None) for field in GLOBAL_LIMIT_FIELDS},
            **{field: getattr(self, f"_{field}", None) for field in GLOBAL_DYNAMIC_DELETE_FIELDS},
            "summary": aggregate,
            "tasks": task_rows,
            "options": {"sites": site_options, "downloaders": downloader_options},
        }

    def _task_summary(
        self,
        task_id: str,
        site_user_data_by_domain: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """组装单个任务在左侧任务列表和仪表板中的摘要"""
        task = self._task_configs.get(task_id)
        if not task:
            return {}
        statistic = self._get_statistic_info(task_id)
        torrents = self._get_task_data(task_id, "torrents") or {}
        history = self._get_task_data(task_id, "runs") or []
        runtime = dict(self._runtime.get(task_id, {}))
        site_ratio = self._build_site_ratio_status(task, site_user_data_by_domain)
        if not self.get_state():
            display_state = "disabled"
        elif not task.enabled:
            display_state = "paused"
        elif runtime.get("state") in {"queued", "running"}:
            display_state = runtime.get("operation") or "running"
        elif site_ratio["enabled"] and not site_ratio["available"]:
            display_state = "ratio_unavailable"
        elif site_ratio["reached"]:
            display_state = "waiting_ratio"
        elif not self._is_current_time_in_range(task):
            display_state = "waiting"
        elif runtime.get("last_error"):
            display_state = "error"
        else:
            display_state = "running"
        return {
            "id": task.id,
            "name": task.name,
            "enabled": task.enabled,
            "site_id": task.site_id,
            "site_name": self._get_site_name(task.site_id) or "站点已删除",
            "downloader": task.downloader,
            "brush_interval": task.brush_interval,
            "check_interval": task.check_interval,
            "cron": task.cron,
            "active_time_range": task.active_time_range,
            "state": display_state,
            "operation": runtime.get("operation"),
            "last_error": runtime.get("last_error"),
            "next_run_at": self._next_run_at(task, history),
            "last_run": history[0] if history else None,
            "statistic": statistic,
            "seeding_size": self.__calculate_seeding_torrents_size(torrents),
            "site_ratio": site_ratio,
        }

    @staticmethod
    def _latest_site_user_data_by_domain() -> Dict[str, Any]:
        """按标准化域名索引各站点最新一条有效用户统计。"""
        result: Dict[str, Any] = {}
        for row in SiteOper().get_userdata_latest() or []:
            domain = StringUtils.get_url_domain(getattr(row, "domain", None))
            if domain and domain not in result:
                result[domain] = row
        return result

    def _build_site_ratio_status(
        self,
        task: BrushTaskConfig,
        site_user_data_by_domain: Optional[Dict[str, Any]] = None,
        site: Any = None,
    ) -> Dict[str, Any]:
        """组装任务绑定站点的当前分享率、目标值和控制状态。"""
        status = {
            "enabled": bool(task.site_ratio_control),
            "target": task.site_ratio_target,
            "current": None,
            "available": False,
            "unlimited": False,
            "reached": False,
            "updated_at": None,
        }
        if not task.site_ratio_control or not task.site_ratio_target:
            return status
        site = site or SiteOper().get(task.site_id)
        if not site:
            return status
        if site_user_data_by_domain is None:
            site_user_data_by_domain = self._latest_site_user_data_by_domain()
        domain = StringUtils.get_url_domain(getattr(site, "domain", None))
        user_data = site_user_data_by_domain.get(domain)
        if not user_data:
            return status
        if getattr(user_data, "err_msg", None):
            return status
        ratio = BrushTaskConfig._parse_number(getattr(user_data, "ratio", None))
        if ratio is None:
            return status
        upload = BrushTaskConfig._parse_number(getattr(user_data, "upload", None)) or 0
        download = BrushTaskConfig._parse_number(getattr(user_data, "download", None)) or 0
        unlimited = float(ratio) == 0 and float(upload) > 0 and float(download) <= 0
        if float(ratio) == 0 and float(upload) <= 0 and float(download) <= 0:
            return status
        updated_day = getattr(user_data, "updated_day", None)
        updated_time = getattr(user_data, "updated_time", None)
        status.update(
            {
                "current": None if unlimited else float(ratio),
                "available": True,
                "unlimited": unlimited,
                "reached": unlimited or float(ratio) >= float(task.site_ratio_target),
                "updated_at": " ".join(value for value in (updated_day, updated_time) if value) or None,
            }
        )
        return status

    def _evaluate_site_ratio_control(
        self,
        task: BrushTaskConfig,
        site: Any = None,
    ) -> Tuple[bool, Optional[str], Dict[str, Any]]:
        """判断站点分享率是否允许当前任务继续新增种子。"""
        status = self._build_site_ratio_status(task, site=site)
        if not status["enabled"]:
            return True, None, status
        if not status["available"]:
            return False, "暂无站点分享率统计，等待数据更新", status
        if status["reached"]:
            current = "无限" if status["unlimited"] else f"{status['current']:.2f}"
            return (
                False,
                f"站点分享率 {current}，已达到目标 {float(status['target']):.2f}",
                status,
            )
        return True, None, status

    def _build_task_detail(
        self,
        task_id: str,
        state: str = "active",
        page: int = 1,
        page_size: int = 50,
    ) -> Dict[str, Any]:
        """组装任务编辑、概览、诊断与分页种子数据"""
        task = self._task_configs[task_id]
        torrents = self._get_task_data(task_id, "torrents") or {}
        archived = self._get_task_data(task_id, "archived") or {}
        rows = list(torrents.values())
        if state == "active":
            rows = [row for row in rows if not row.get("deleted")]
        elif state == "deleted":
            rows = [row for row in rows if row.get("deleted")] + list(archived.values())
        else:
            rows.extend(archived.values())
        rows.sort(key=lambda item: item.get("time") or 0, reverse=True)
        total = len(rows)
        start = (page - 1) * page_size
        selected_rows = rows[start : start + page_size]
        return {
            "task": task.to_dict(),
            "summary": self._task_summary(task_id),
            "runs": (self._get_task_data(task_id, "runs") or [])[:20],
            "torrents": {
                "items": selected_rows,
                "total": total,
                "page": page,
                "page_size": page_size,
                "state": state,
            },
        }

    @staticmethod
    def _next_run_at(task: BrushTaskConfig, history: List[dict]) -> Optional[str]:
        """按 CRON 或固定间隔估算任务下一次刷新时间"""
        now = datetime.now().astimezone()
        try:
            if task.cron:
                next_time = CronTrigger.from_crontab(task.cron, timezone=settings.TZ).get_next_fire_time(None, now)
            else:
                last_brush = next((item for item in history if item.get("kind") == "brush"), None)
                if last_brush and last_brush.get("started_at"):
                    base = datetime.fromisoformat(last_brush["started_at"])
                    next_time = max(base + timedelta(minutes=task.brush_interval), now)
                else:
                    next_time = now + timedelta(minutes=task.brush_interval)
            return next_time.isoformat(timespec="minutes") if next_time else None
        except (TypeError, ValueError):
            return None

    def brush(self, task_id: Optional[str] = None) -> None:
        """执行单个任务的站点刷新、选种和下载流程"""
        task = self._get_task_config(task_id)
        if not task or not self.get_state() or not task.enabled:
            return
        task_lock = self._task_locks.setdefault(task.id, threading.Lock())
        if not task_lock.acquire(blocking=False):
            logger.info(f"刷流任务 [{task.name}] 已有操作执行中，本轮跳过")
            return
        report = self._new_run_report("brush")
        self._set_runtime(task.id, state="running", operation="brush", last_error=None)
        try:
            with self._brush_lock, self._task_scope(task.id):
                self._run_brush(task, report)
            report["success"] = report.get("result") not in {"downloader_unavailable", "site_missing"}
        except Exception as err:
            report.update({"success": False, "error": str(err)})
            self._set_runtime(task.id, last_error=str(err))
            logger.error(f"刷流任务 [{task.name}] 执行失败：{str(err)}")
        finally:
            report["finished_at"] = self._now_iso()
            self._append_run(task.id, report)
            self._set_runtime(task.id, state="idle", operation=None)
            task_lock.release()
            if report.get("added_count"):
                self._refresh_scheduler()

    def _run_brush(self, task: BrushTaskConfig, report: dict) -> None:
        """在已绑定任务上下文中执行刷流核心流程"""
        if not self._validate_task_reference(task) or not self.downloader:
            report["result"] = "downloader_unavailable"
            return
        if not self._is_current_time_in_range(task):
            report["result"] = "outside_active_time"
            report["reason_counts"]["不在开启时间段"] = 1
            return
        site = SiteOper().get(task.site_id)
        if not site:
            report["result"] = "site_missing"
            return
        ratio_passed, ratio_reason, ratio_status = self._evaluate_site_ratio_control(task, site=site)
        if ratio_status["enabled"]:
            report["site_ratio"] = ratio_status
        if not ratio_passed:
            report["result"] = "site_ratio_blocked"
            report["reason_counts"][ratio_reason] = 1
            return
        torrent_tasks: Dict[str, dict] = self._current_task_data("torrents", {})
        seeding_size = self.__calculate_seeding_torrents_size(torrent_tasks)
        global_seeding_size = self._calculate_global_seeding_size(task.id, torrent_tasks)
        passed, reason = self.__evaluate_size_condition_for_brush(
            seeding_size,
            global_torrents_size=global_seeding_size,
        )
        if not passed and not self._may_request_space(task, seeding_size, global_seeding_size, 0):
            report["result"] = "precondition_blocked"
            report["reason_counts"][reason] = 1
            return
        passed, reason = self.__evaluate_pre_conditions_for_brush()
        if not passed:
            report["result"] = "precondition_blocked"
            report["reason_counts"][reason] = 1
            return
        all_torrent_tasks = self._load_all_torrent_tasks()
        subscribe_titles = self.__get_subscribe_titles()
        self.__brush_site_torrents(
            site=site,
            torrent_tasks=torrent_tasks,
            all_torrent_tasks=all_torrent_tasks,
            subscribe_titles=subscribe_titles,
            report=report,
            global_seeding_size=global_seeding_size,
        )
        self._save_current_task_data("torrents", torrent_tasks)
        self._recalculate_statistics(task.id)

    def _load_all_torrent_tasks(self) -> Dict[str, dict]:
        """聚合所有任务的当前记录以保持跨站点重复种子保护"""
        rows: Dict[str, dict] = {}
        for task_id in self._task_configs:
            task_rows = self._get_task_data(task_id, "torrents") or {}
            rows.update(task_rows)
        return rows

    def _calculate_global_seeding_size(
        self,
        current_task_id: Optional[str] = None,
        current_torrent_tasks: Optional[Dict[str, dict]] = None,
    ) -> float:
        """汇总所有任务未删除种子的体积，并允许使用当前任务的内存快照。"""
        total_size = 0.0
        for task_id in self._task_configs:
            if task_id == current_task_id and current_torrent_tasks is not None:
                task_rows = current_torrent_tasks
            else:
                task_rows = self._get_task_data(task_id, "torrents") or {}
            total_size += self.__calculate_seeding_torrents_size(task_rows)
        return total_size

    def __brush_site_torrents(
        self,
        site: Any,
        torrent_tasks: Dict[str, dict],
        all_torrent_tasks: Dict[str, dict],
        subscribe_titles: Set[str],
        report: dict,
        global_seeding_size: float,
    ) -> None:
        """获取当前任务站点候选并逐项执行保留的选种规则"""
        task = self._get_task_config()
        try:
            _, existing_details = inventory(self.service_info, include_details=task.dedupe_site_id) if (task.dedupe_hash or task.dedupe_site_id) else (set(), set())
        except IdentityUnavailable as err:
            report["reason_counts"][str(err)] += 1
            report["result"] = "precondition_blocked"
            return
        logger.info(f"刷流任务 [{task.name}] 开始获取站点 {site.name} 的新种子")
        torrents = TorrentsChain().rss(domain=site.domain) if task.rss_support else TorrentsChain().browse(domain=site.domain)
        if not torrents:
            report["result"] = "no_candidates"
            return
        report["source_count"] = len(torrents)
        if task.except_subscribe:
            before_count = len(torrents)
            torrents = self.__filter_torrents_contains_subscribe(torrents, subscribe_titles)
            report["subscription_excluded"] = before_count - len(torrents)
            if report["subscription_excluded"]:
                report["reason_counts"]["命中订阅内容"] = report["subscription_excluded"]
        report["candidate_count"] = len(torrents)
        torrents.sort(key=lambda item: item.pubdate or "", reverse=True)
        from .selection import coverage, ordered
        priority = getattr(task, "demand_priority", False)
        report["demand_counts"] = coverage(torrents)
        previous_count = self._get_statistic_info(task.id)["count"] if priority else 0
        seeding_size = self.__calculate_seeding_torrents_size(torrent_tasks)

        def candidates():
            # 直下仍按发布时间排序。每次新增都会改变余量，按最新账本决定是否延后。
            deferred = []
            for item in ordered(torrents, priority, lambda: previous_count + report["added_count"]):
                if item.size and self._may_request_space(task, seeding_size, global_seeding_size, item.size):
                    deferred.append(item)
                else:
                    yield item
            # 仍优先最小缺口，同体积保留本轮的选种顺序。
            yield from sorted(deferred, key=lambda item: item.size)

        attempted_cleanup = False
        for torrent in candidates():
            if attempted_cleanup:
                break
            if not getattr(self, "_enabled", True) or not task.enabled or self._get_task_config(task.id) is not task:
                report["result"] = "task_disabled"
                break
            passed, reason = self.__evaluate_pre_conditions_for_brush(include_network_conditions=False)
            if not passed:
                report["reason_counts"][reason] += 1
                report["result"] = "precondition_blocked"
                break
            passed, reason = self.__evaluate_size_condition_for_brush(
                seeding_size,
                torrent.size,
                global_torrents_size=global_seeding_size,
            )
            needs_space = not passed
            if needs_space and (not torrent.size or not self._may_request_space(
                    task, seeding_size, global_seeding_size, torrent.size)):
                report["reason_counts"][reason] += 1
                continue
            passed, reason = self.__evaluate_conditions_for_brush(torrent, all_torrent_tasks)
            if not passed:
                report["reason_counts"][reason] += 1
                continue
            if task.dedupe_site_id and detail_keys(torrent.page_url) & existing_details:
                report["reason_counts"]["下载器已有同站点种子 ID"] += 1
                continue
            try:
                if needs_space:
                    if not self._admission_free(task, torrent):
                        report["reason_counts"]["免费期未确认，未按需回收"] += 1
                        continue
                    attempted_cleanup = True
                    # 先保存本轮新增。回收会修改各站点的记录，之后必须重读，避免覆盖退种结果。
                    self._save_current_task_data("torrents", torrent_tasks)
                    try:
                        prepared = self._make_room(task, torrent, global_seeding_size, report)
                    finally:
                        latest = dict(self._current_task_data("torrents", {}))
                        torrent_tasks.clear()
                        torrent_tasks.update(latest)
                        all_torrent_tasks = self._load_all_torrent_tasks()
                        seeding_size = self.__calculate_seeding_torrents_size(torrent_tasks)
                        global_seeding_size = self._calculate_global_seeding_size(task.id, torrent_tasks)
                    if not prepared:
                        break
                    if not self.__evaluate_size_condition_for_brush(seeding_size, torrent.size, global_seeding_size)[0]:
                        report["reason_counts"]["回收后配额仍不足"] += 1
                        continue
                    hash_string = self.__download(torrent, prepared=prepared)
                elif getattr(self, "_global_on_demand_cleanup", False):
                    content = self.__prepare_download(torrent)
                    if content:
                        size = self._direct_size(content[0], torrent.size)
                        if size is None:
                            report["reason_counts"]["直下体积未知，暂缓新增"] += 1
                            continue
                        if size != torrent.size:
                            # 站点低估时只跳过超额候选，不据此临时触发回收。
                            torrent.size = size
                            passed, reason = self.__evaluate_size_condition_for_brush(
                                seeding_size, size, global_seeding_size)
                            if passed:
                                passed, reason = self.__evaluate_conditions_for_brush(torrent, all_torrent_tasks)
                            if not passed:
                                report["reason_counts"][f"直下体积复核未通过，{reason}"] += 1
                                continue
                    hash_string = self.__add_download(content, mandatory_check=False)
                else:
                    hash_string = self.__download(torrent)
            except DuplicateTorrent as err:
                report["reason_counts"][str(err)] += 1
                continue
            except IdentityUnavailable as err:
                report["reason_counts"][str(err)] += 1
                report["result"] = "precondition_blocked"
                break
            if not hash_string:
                report["reason_counts"]["下载器添加失败"] += 1
                continue
            if getattr(self, "_watch", None):
                self._watch.reserve(task.downloader, hash_string, task.brush_tag, time.time())
            torrent_task = self._torrent_to_task_record(torrent, site, task)
            torrent_tasks[hash_string] = torrent_task
            all_torrent_tasks[hash_string] = torrent_task
            seeding_size += torrent.size
            global_seeding_size += torrent.size
            report["added_count"] += 1
            report["added_titles"].append(torrent.title)
            self.eventmanager.send_event(
                etype=EventType.PluginTriggered,
                data={
                    "plugin_id": self.__class__.__name__,
                    "event_name": "brushflow_download_added",
                    "hash": hash_string,
                    "data": torrent_task,
                    "downloader": self.service_info.name,
                },
            )
            logger.info(f"刷流任务 [{task.name}] 新增种子：{torrent.title}|{torrent.description}")
            self.__send_add_message(torrent)
        report["filtered_count"] = max(report["candidate_count"] - report["added_count"], 0)
        if report["result"] != "precondition_blocked":
            report["result"] = "completed"

    @staticmethod
    def _torrent_to_task_record(torrent: TorrentInfo, site: Any, task: BrushTaskConfig) -> dict:
        """把站点候选种子转换为可持久化的任务记录"""
        from .selection import counts
        peers, seeders = counts(torrent)
        try:
            indexer = SitesHelper().get_indexer(site.domain) or {}
            fields = (indexer.get('browse') or {}).get('fields') or (indexer.get('torrents') or {}).get('fields') or {}
            hr_verified = not task.rss_support and bool((fields.get('hr') or {}).get('selector'))
        except Exception:
            hr_verified = False
        return {
            "task_id": task.id,
            "task_name": task.name,
            "site": site.id,
            "site_name": site.name,
            "title": torrent.title,
            "size": torrent.size,
            "pubdate": torrent.pubdate,
            "description": torrent.description,
            "page_url": torrent.page_url,
            "date_elapsed": torrent.date_elapsed,
            "initial_peers": peers,
            "initial_seeders": seeders,
            "freedate": torrent.freedate,
            "uploadvolumefactor": torrent.uploadvolumefactor,
            "downloadvolumefactor": torrent.downloadvolumefactor,
            "hit_and_run": torrent.hit_and_run or task.site_hr_active,
            "hr_verified": hr_verified or task.site_hr_active,
            "volume_factor": torrent.volume_factor,
            "freedate_diff": torrent.freedate_diff,
            "ratio": 0,
            "downloaded": 0,
            "uploaded": 0,
            "seeding_time": 0,
            "deleted": False,
            "time": time.time(),
        }

    @staticmethod
    def _new_run_report(kind: str) -> dict:
        """创建一条结构稳定的运行诊断记录"""
        return {
            "id": uuid.uuid4().hex,
            "kind": kind,
            "started_at": BrushFlow._now_iso(),
            "finished_at": None,
            "success": None,
            "result": None,
            "error": None,
            "source_count": 0,
            "subscription_excluded": 0,
            "candidate_count": 0,
            "filtered_count": 0,
            "added_count": 0,
            "deleted_count": 0,
            "active_count": 0,
            "reason_counts": Counter(),
            "added_titles": [],
        }

    @staticmethod
    def _now_iso() -> str:
        """返回带本地时区且精确到秒的时间文本"""
        return datetime.now().astimezone().isoformat(timespec="seconds")

    def _may_request_space(self, task, site_bytes, reserved, size):
        if (not getattr(self, "_global_on_demand_cleanup", False)
                or self._global_cleanup_mode != "reclaim" or not self._global_dynamic_delete_enabled()
                or not task.proxy_delete or not self._global_disksize or not self._global_cleanup_roots
                or type(size) not in (int, float) or not math.isfinite(size) or size < 0):
            return False
        limit = self._global_disksize * 1024 ** 3
        return (size <= limit < reserved + size
                and (not task.disksize or site_bytes + size <= task.disksize * 1024 ** 3))

    def _admission_free(self, task, torrent):
        expiry = self._promotion_expiry_at(torrent.freedate, task.timezone_offset)
        return bool(torrent.enclosure and detail_keys(torrent.page_url)
                    and type(torrent.downloadvolumefactor) in (float, int) and torrent.downloadvolumefactor == 0
                    and expiry and expiry.timestamp() > time.time() + 60)

    def _make_room(self, task, torrent, reserved, report):
        """仅为一条新候选尝试一次按需回收，原有下载和重试调度照常运行。"""
        from .admission import SpaceRequest, try_admission
        from .guarded_cleanup import execute
        prepared = None
        limit = int(self._global_disksize * 1024 ** 3)
        started = time.monotonic()
        checked = set()
        blocked = None

        def available():
            return min(shutil.disk_usage(root).free for root in self._global_cleanup_roots)

        def validate():
            nonlocal prepared, blocked
            if (not self.get_state() or self._get_task_config(task.id) is not task or not task.enabled
                    or not self._global_on_demand_cleanup or not self._is_current_time_in_range(task)
                    or not self._admission_free(task, torrent) or time.monotonic() - started > 90
                    or not self.__evaluate_pre_conditions_for_brush(instant=True)[0]):
                return False
            service = self.service_info
            if not service or service.type != "qbittorrent":
                return False
            if prepared is None:
                prepared = self.__prepare_download(torrent)
                if not prepared:
                    return False
                try:
                    _, exact_size = content_hashes(prepared[0], with_size=True)
                except IdentityUnavailable:
                    return False
                torrent.size = request.size = exact_size
            site_size = self.__calculate_seeding_torrents_size(self._current_task_data("torrents", {}))
            if (request.size > limit or (task.disksize and site_size + request.size > task.disksize * 1024 ** 3)
                    or not self.__evaluate_conditions_for_brush(torrent, self._load_all_torrent_tasks())[0]):
                return False
            hashes, _ = inventory(service)
            if hashes & prepared[2]:
                return False
            if not checked or hashes - checked:
                hashes, details = inventory(service, include_details=True)
                if hashes & prepared[2] or details & detail_keys(torrent.page_url):
                    return False
                checked.update(hashes)
            # 每组退种前也要核对，避免为其他下载器已有的种子腾空间。
            try:
                check_other_downloaders(task, prepared[2], DownloaderHelper())
            except (DuplicateTorrent, IdentityUnavailable) as err:
                # 让清理器先完成已执行组的记账，再把具体原因交回刷流调度。
                blocked = err
                return False
            return self._admission_free(task, torrent) and time.monotonic() - started <= 90

        with try_admission(self, task) as acquired:
            if not acquired or not torrent.size or reserved != self._calculate_global_seeding_size():
                report["reason_counts"]["其他任务处理中，暂缓按需回收"] += 1
                return None
            request = SpaceRequest(reserved, torrent.size, limit, validate, available)
            count = execute(self, request=request)
            report["deleted_count"] += count
            report["admission"] = dict(status=request.status, needed=request.shortfall,
                                       reclaimed=request.reclaimed)
            if blocked:
                raise blocked
            if request.status != 'target_reached' or request.reclaimed < request.shortfall:
                report["reason_counts"]["按需回收未满足缺口或等待复核"] += 1
                return None
            if (not validate() or self._calculate_global_seeding_size() + torrent.size > limit
                    or available() < torrent.size):
                if blocked:
                    raise blocked
                report["reason_counts"]["回收后候选、空间或下载位变化"] += 1
                return None
            return prepared

    def __evaluate_size_condition_for_brush(
        self,
        torrents_size: float,
        add_torrent_size: float = 0.0,
        global_torrents_size: Optional[float] = None,
    ) -> Tuple[bool, Optional[str]]:
        """校验当前任务及所有任务新增种子后是否超过保种体积。"""
        task = self._get_task_config()
        if not task:
            return False, "任务配置不存在"
        estimated_size = torrents_size + (add_torrent_size or 0)
        if task.disksize:
            limit_size = float(task.disksize) * 1024 ** 3
            if estimated_size > limit_size:
                reason = (
                    f"预计做种体积 {self.__bytes_to_gb(estimated_size):.1f} GB，"
                    f"超过任务保种上限 {task.disksize} GB"
                )
                return False, reason
        global_disksize = getattr(self, "_global_disksize", None)
        if global_disksize:
            if global_torrents_size is None:
                global_torrents_size = self._calculate_global_seeding_size()
            estimated_global_size = global_torrents_size + (add_torrent_size or 0)
            if estimated_global_size > float(global_disksize) * 1024 ** 3:
                reason = (
                    f"预计全局做种体积 {self.__bytes_to_gb(estimated_global_size):.1f} GB，"
                    f"超过全局保种上限 {global_disksize} GB"
                )
                return False, reason
        return True, None

    def __evaluate_pre_conditions_for_brush(
        self,
        include_network_conditions: bool = True, *, instant: bool = False,
    ) -> Tuple[bool, Optional[str]]:
        """校验单任务与全局下载并发及上传下载带宽。"""
        task = self._get_task_config()
        if not task:
            return False, "任务配置不存在"
        global_maxdlcount = getattr(self, "_global_maxdlcount", None)
        if global_maxdlcount and self.__get_global_downloading_count() >= int(global_maxdlcount):
            sample = getattr(getattr(self, "_watch", None), "slots", {})
            if sample.get("unavailable"):
                return False, "下载器状态不可用，暂缓添加"
            reason = f"全局同时下载任务数达到上限 {global_maxdlcount}"
            if sample.get("stalled"):
                reason += f"（其中 {sample['stalled']} 个等待下载数据）"
            return False, reason
        if task.maxdlcount and self.__get_downloading_count() >= int(task.maxdlcount):
            return False, f"同时下载任务数达到上限 {task.maxdlcount}"
        global_maxupspeed = getattr(self, "_global_maxupspeed", None)
        global_maxdlspeed = getattr(self, "_global_maxdlspeed", None)
        if not include_network_conditions or not any((global_maxupspeed, global_maxdlspeed, task.maxupspeed, task.maxdlspeed)):
            return True, None
        avg_upload_speed, avg_download_speed = (self.__get_average_bandwidth(sample_count=1)
                                                if instant else self.__get_average_bandwidth())
        if avg_upload_speed is None or avg_download_speed is None:
            return False, "下载器带宽尚未核实"
        if global_maxupspeed and avg_upload_speed >= float(global_maxupspeed) * 1024:
            return False, f"全局总上传带宽达到上限 {global_maxupspeed} KB/s"
        if global_maxdlspeed and avg_download_speed >= float(global_maxdlspeed) * 1024:
            return False, f"全局总下载带宽达到上限 {global_maxdlspeed} KB/s"
        if task.maxupspeed and avg_upload_speed >= float(task.maxupspeed) * 1024:
            return False, f"总上传带宽达到上限 {task.maxupspeed} KB/s"
        if task.maxdlspeed and avg_download_speed >= float(task.maxdlspeed) * 1024:
            return False, f"总下载带宽达到上限 {task.maxdlspeed} KB/s"
        return True, None

    def __evaluate_conditions_for_brush(
        self,
        torrent: TorrentInfo,
        torrent_tasks: Dict[str, dict],
    ) -> Tuple[bool, Optional[str]]:
        """按原有促销、H&R、规则、体积、人数和发布时间筛选候选"""
        task = self._get_task_config()
        if not task:
            return False, "任务配置不存在"
        task_key = f"{torrent.site_name}{torrent.title}"
        if any(task_key == f"{item.get('site_name')}{item.get('title')}" for item in torrent_tasks.values()):
            return False, "重复种子"
        if torrent.page_url:
            page_key = f"{torrent.site_name}{torrent.page_url}"
            if any(page_key == f"{item.get('site_name')}{item.get('page_url')}" for item in torrent_tasks.values()):
                return False, "重复种子"
        if torrent.title and any(
            torrent.site_name != item.get("site_name")
            and torrent.title == item.get("title")
            and not item.get("deleted")
            and (item.get("downloaded") or 0) < (item.get("size") or 0)
            for item in torrent_tasks.values()
        ):
            return False, "其他站点存在尚未下载完成的相同种子"
        if task.freeleech and torrent.downloadvolumefactor != 0:
            return False, "非免费种子"
        if task.freeleech == "2xfree" and torrent.uploadvolumefactor != 2:
            return False, "非双倍上传种子"
        if task.hr == "yes" and torrent.hit_and_run:
            return False, "存在 H&R"
        if task.include:
            include_match = bool(
                (torrent.title and re.search(task.include, torrent.title, re.I))
                or (torrent.description and re.search(task.include, torrent.description, re.I))
            )
            if not include_match:
                return False, "不符合包含规则"
        if task.exclude:
            exclude_match = bool(
                (torrent.title and re.search(task.exclude, torrent.title, re.I))
                or (torrent.description and re.search(task.exclude, torrent.description, re.I))
            )
            if exclude_match:
                return False, "符合排除规则"
        if task.size:
            if torrent.size is None:
                return False, "种子体积未知，无法核实大小范围"
            size_range = [float(value) * 1024 ** 3 for value in task.size.split("-")]
            if len(size_range) == 1 and torrent.size < size_range[0]:
                return False, "种子大小低于下限"
            if len(size_range) > 1 and not size_range[0] <= torrent.size <= size_range[1]:
                return False, "种子大小不在范围内"
        if task.seeder:
            seeder_range = [float(value) for value in task.seeder.split("-")]
            seeders = torrent.seeders or 0
            if len(seeder_range) == 1 and seeders > seeder_range[0]:
                return False, "做种人数超过上限"
            if len(seeder_range) > 1 and not seeder_range[0] <= seeders <= seeder_range[1]:
                return False, "做种人数不在范围内"
        if task.pubtime:
            pubdate_minutes = self.__get_pubminutes(torrent.pubdate) - task.timezone_offset * 60
            pubtime_range = [float(value) for value in task.pubtime.split("-")]
            if len(pubtime_range) == 1 and pubdate_minutes > pubtime_range[0]:
                return False, "发布时间超过上限"
            if len(pubtime_range) > 1 and not pubtime_range[0] <= pubdate_minutes <= pubtime_range[1]:
                return False, "发布时间不在范围内"
        return True, None

    def check(self, task_id: Optional[str] = None, wait_for_lock: bool = False, preview: bool = False) -> None:
        """执行状态同步、删种和归档，到期检查可等待同任务的当前操作"""
        task = self._get_task_config(task_id)
        if not task or not self.get_state() or not task.enabled:
            return
        task_lock = self._task_locks.setdefault(task.id, threading.Lock())
        if not task_lock.acquire(blocking=wait_for_lock):
            logger.info(f"刷流任务 [{task.name}] 已有操作执行中，本轮检查跳过")
            return
        report = self._new_run_report("check")
        report["preview"] = preview
        self._set_runtime(task.id, state="running", operation="check", last_error=None)
        try:
            with self._brush_lock, self._task_scope(task.id):
                self._run_check(task, report)
            report["success"] = report.get("result") not in {"downloader_unavailable", "downloader_error"}
        except Exception as err:
            report.update({"success": False, "error": str(err)})
            self._set_runtime(task.id, last_error=str(err))
            logger.error(f"刷流任务 [{task.name}] 检查失败：{str(err)}")
        finally:
            task_lock.release()
        if report.get("success") and self._global_dynamic_delete_enabled():
            try:
                global_deleted_count = self._run_global_dynamic_delete(preview=preview)
                report["global_deleted_count"] = global_deleted_count
                report["deleted_count"] = report.get("deleted_count", 0) + global_deleted_count
            except Exception as err:
                report.update({"success": False, "error": str(err)})
                self._set_runtime(task.id, last_error=str(err))
                logger.error(f"全局动态删种失败：{str(err)}")
        report["finished_at"] = self._now_iso()
        self._append_run(task.id, report)
        self._set_runtime(task.id, state="idle", operation=None)

    def source_pages(self, downloader, hashes):
        """为缺失下载事件的助手提供原始详情链接。只返回在管且唯一的本次下载。"""
        if not self._enabled:
            return {}
        pages = {}
        for task in self._task_configs.values():
            if not task.enabled or task.downloader != downloader:
                continue
            records = self._get_task_data(task.id, "torrents") or {}
            for h in set(hashes) & records.keys():
                rec = records[h]
                if rec.get("deleted") is not False:
                    continue
                added, created = rec.get("flow_added_at"), rec.get("time")
                if (h in pages or rec.get("site") != task.site_id or rec.get("task_id") != task.id
                        or type(added) is not int or added <= 0 or not isinstance(created, (int, float))
                        or not abs(created - added) <= 180):
                    pages[h] = None
                    continue
                pages[h] = dict(added=added, site=task.site_id, label=task.brush_tag, url=rec.get("page_url"))
        return {h: page for h, page in pages.items() if page}

    def _check_stalls(self, task, rows, records, report):
        from types import SimpleNamespace
        from app.sdk.plugin import PluginManager
        from .stall import number, tags
        cfg = SimpleNamespace(**{k: getattr(self, "_" + k) for k in STALL_DEFAULTS})
        watch = self._watch
        if report.get("preview"):
            cfg.global_stall_pause = cfg.global_stall_resume = False
            # 预览不得重置连续停滞计时、覆盖提醒或认领暂停任务。
            watch = copy.deepcopy(watch)
            records = copy.deepcopy(records)
        now = time.time()
        catalogue = None
        searches = {}
        owners = Counter()
        for other in self._task_configs.values():
            if other.downloader == task.downloader:
                rows_for_task = records if other.id == task.id else (self._get_task_data(other.id, "torrents") or {})
                owners.update(h for h,rec in rows_for_task.items() if not rec.get("deleted"))

        def active():
            return (self._enabled and task.enabled and self._get_task_config(task.id) is task and self._global_stall_enabled
                    and cfg.global_stall_pause==self._global_stall_pause and cfg.global_stall_resume==self._global_stall_resume)

        def can_start():
            return (active() and self._is_current_time_in_range(task)
                    and self.__evaluate_pre_conditions_for_brush()[0]
                    and self.__evaluate_size_condition_for_brush(
                        self.__calculate_seeding_torrents_size(records),
                        global_torrents_size=self._calculate_global_seeding_size(task.id, records))[0]
                    and self._evaluate_site_ratio_control(task, site=SiteOper().get(task.site_id))[0])

        def still_free(record):
            nonlocal catalogue
            if not record.get("page_url"):
                return False
            if catalogue is None:
                site = SiteOper().get(task.site_id)
                catalogue = TorrentsChain().browse(domain=site.domain) or []
            matches = [t for t in catalogue if t.page_url == record["page_url"]]
            # 两小时后种子可能已翻页。标题只用来缩小查询范围，不凭标题认领下载。
            title = record.get("title")
            if not matches and isinstance(title, str) and title.strip():
                if title not in searches:
                    site = SiteOper().get(task.site_id)
                    searches[title] = TorrentsChain().browse(domain=site.domain, keyword=title) or []
                matches = [t for t in searches[title] if t.page_url == record["page_url"]]
            if len(matches) != 1:
                return False
            latest = matches[0]
            deadline = self._promotion_expiry_at(latest.freedate, task.timezone_offset)
            prior = self._promotion_expiry_at(record.get("freedate"), task.timezone_offset)
            return bool(number(latest.downloadvolumefactor) and latest.downloadvolumefactor == 0
                        and (task.freeleech != "2xfree" or latest.uploadvolumefactor == 2)
                        and deadline and prior and min(deadline.timestamp(), prior.timestamp()) > time.time() + 30)

        def allowed(t):
            if not active() or owners[t["hash"]] != 1:
                return False
            verdict = PluginManager().run_plugin_method("HitAndRun", "assessment", task.downloader,
                                                         t["hash"], t["added_on"], [task.site_id])
            if isinstance(verdict, dict):
                return verdict.get("can_pause") is True
            rec = records[t["hash"]]
            from .hr_labels import protection_tags
            return (verdict is None and not self._global_hr_guard_enabled and not task.site_hr_active
                    and rec.get("hr_verified") is True and rec.get("hit_and_run") is False
                    and not tags(t) & (protection_tags() | {"H&R","H&R待核验"}))

        alerts = {}
        for row in rows:
            if not report.get("preview") and not active():
                break
            key = row["hash"]
            record = records[key]
            if (not report.get("preview") and number(row.get("added_on")) and number(record.get("time"))
                    and record.get("page_url") and abs(row["added_on"]-record["time"])<=180):
                record.setdefault("flow_added_at",row["added_on"])
            expiry = self._promotion_expiry_at(record.get("freedate"), task.timezone_offset)
            try:
                # 暂停和打标成功的当轮仍持有旧的下载中快照，只在下一轮开始复核。
                exhausted = (record.get("flow_hold") or {}).get("exhausted") is True
                message = watch.evaluate(row, record, task, cfg, now,
                                               expiry.timestamp() if expiry else None,
                                               self.downloader, allowed, can_start, still_free)
                if exhausted and cfg.global_stall_reclaim and not report.get("preview"):
                    from .stall_reclaim import check
                    outcome = check(self, task, row, record, owners[key], active)
                    if outcome:
                        message = outcome
                        if record.get("deleted"):
                            report["deleted_count"] = report.get("deleted_count", 0) + 1
            except Exception as err:
                watch.review.pop((task.id, key), None)
                message = "状态待核验 " + type(err).__name__
            if message:
                alerts[key] = message
        previous = watch.alerts.get(task.id, {})
        watch.alerts[task.id] = alerts
        changed = [h[:10] + " " + m for h, m in alerts.items() if previous.get(h) != m]
        if changed and cfg.global_stall_notify and not report.get("preview"):
            try:
                self.post_message(title="刷流检查 · " + task.name, text="\n".join(changed[:12]))
            except Exception as err:
                logger.warning(f"刷流检查提醒失败（{type(err).__name__}）")
        report["stall_alerts"] = alerts

    def _run_check(self, task: BrushTaskConfig, report: dict) -> None:
        """在已绑定任务上下文中执行刷流种子检查"""
        if not self._validate_task_reference(task) or not self.downloader:
            report["result"] = "downloader_unavailable"
            return
        torrent_tasks: Dict[str, dict] = self._current_task_data("torrents", {})
        unmanaged_tasks: Dict[str, dict] = self._current_task_data("unmanaged", {})
        downloader = self.downloader
        seeding_torrents, error = downloader.get_torrents()
        if error or seeding_torrents is None:
            self._watch.forget_missing(task.id, set())
            report["result"] = "downloader_error"
            raise RuntimeError("连接下载器出错")
        seeding_torrents_dict = {self.__get_hash(torrent): torrent for torrent in seeding_torrents}
        if report.get("preview"):
            records = torrent_tasks
            current = [r for h, r in seeding_torrents_dict.items() if h in records]
            if self._global_stall_enabled and DownloaderHelper().is_downloader("qbittorrent", service=self.service_info):
                self._check_stalls(task, current, records, report)
            report.update(result="preview",active_count=len(current),deleted_count=0)
            return
        self.__update_seeding_tasks_based_on_tags(torrent_tasks, unmanaged_tasks, seeding_torrents_dict)
        self._watch.forget_missing(task.id, set(torrent_tasks) & set(seeding_torrents_dict))
        check_hashes = list(torrent_tasks.keys())
        if not check_hashes:
            self._cleanup_unused_task_tag(task, torrents=seeding_torrents)
            report.update({"result": "no_managed_torrents", "active_count": 0})
            self._recalculate_statistics(task.id)
            return
        check_torrents = [seeding_torrents_dict[item] for item in check_hashes if item in seeding_torrents_dict]
        self.__update_torrent_tasks_state(check_torrents, torrent_tasks)
        self.__update_undeleted_torrents_missing_in_downloader(torrent_tasks, check_hashes, seeding_torrents)
        if (getattr(self, "_global_stall_enabled", False) and self._enabled and task.enabled
                and DownloaderHelper().is_downloader("qbittorrent", service=self.service_info)):
            self._check_stalls(task, check_torrents, torrent_tasks, report)
        filtered_torrents = self.__filter_torrents_by_tag(check_torrents, task.delete_except_tags)
        if self._global_dynamic_delete_enabled() or self._guarded_delete_enabled():
            # 保种策略启用后，普通删种不得绕过全局执行器的共享文件检查。
            need_delete_hashes = []
        else:
            # 旧版各站点仅提供预览。和实际退出使用相同的最低保留期。
            from .guarded_cleanup import retention_reason
            now = time.time()
            if DownloaderHelper().is_downloader("qbittorrent", service=self.service_info):
                filtered_torrents = [t for t in filtered_torrents
                                     if not retention_reason(t, getattr(self, "_global_min_retention_hours", 48), now)]
            if task.proxy_delete and task.delete_size_range:
                need_delete_hashes = self.__delete_torrent_for_proxy(filtered_torrents, torrent_tasks)
            else:
                need_delete_hashes = self.__delete_torrent_for_evaluate_conditions(filtered_torrents, torrent_tasks)
        need_delete_hashes = list(dict.fromkeys(need_delete_hashes or []))
        if need_delete_hashes:
            report["preview_hashes"] = need_delete_hashes
        self.__auto_archive_tasks(torrent_tasks)
        self._cleanup_unused_task_tag(task,torrents=seeding_torrents)
        self._save_current_task_data("torrents", torrent_tasks)
        self._recalculate_statistics(task.id)
        report.update(
            {
                "result": "completed",
                "deleted_count": report.get("deleted_count", 0),
                "active_count": sum(1 for item in torrent_tasks.values() if not item.get("deleted")),
            }
        )

    def __update_torrent_tasks_state(self, torrents: List[Any], torrent_tasks: Dict[str, dict]) -> None:
        """更新当前任务种子的上下传、分享率和做种时间"""
        for torrent in torrents:
            torrent_hash = self.__get_hash(torrent)
            torrent_task = torrent_tasks.get(torrent_hash)
            if not torrent_task:
                continue
            torrent_info = self.__get_torrent_info(torrent)
            torrent_task.update(
                {
                    "downloaded": torrent_info.get("downloaded"),
                    "progress": torrent_info.get("progress"),
                    "uploaded": torrent_info.get("uploaded"),
                    "ratio": torrent_info.get("ratio"),
                    "seeding_time": torrent_info.get("seeding_time"),
                }
            )

    def __update_seeding_tasks_based_on_tags(
        self,
        torrent_tasks: Dict[str, dict],
        unmanaged_tasks: Dict[str, dict],
        seeding_torrents_dict: Dict[str, Any],
    ) -> None:
        """按任务唯一标签同步 qBittorrent 中的纳管和移除状态"""
        task = self._get_task_config()
        if not task or not DownloaderHelper().is_downloader("qbittorrent", service=self.service_info):
            return
        added_tasks: List[dict] = []
        removed_tasks: List[dict] = []
        reset_tasks: List[dict] = []
        for torrent_hash, torrent in seeding_torrents_dict.items():
            tags = self.__get_label(torrent)
            has_unique_tag = task.brush_tag in tags
            has_global_tag = self.GLOBAL_BRUSH_TAG in tags
            existing = torrent_hash in torrent_tasks
            adopt_legacy = (
                has_global_tag
                and not existing
                and self._is_primary_task_for_torrent(task, torrent)
            )
            managed = has_unique_tag or (has_global_tag and existing) or adopt_legacy
            if managed:
                if not existing:
                    torrent_task = unmanaged_tasks.pop(torrent_hash, None) or self.__convert_torrent_info_to_task(torrent)
                    torrent_task.update({"task_id": task.id, "task_name": task.name})
                    torrent_tasks[torrent_hash] = torrent_task
                    added_tasks.append(torrent_task)
                elif torrent_tasks[torrent_hash].get("deleted"):
                    torrent_tasks[torrent_hash]["deleted"] = False
                    torrent_tasks[torrent_hash].pop("deleted_time", None)
                    reset_tasks.append(torrent_tasks[torrent_hash])
            elif existing:
                unmanaged_tasks[torrent_hash] = torrent_tasks.pop(torrent_hash)
                unmanaged_tasks[torrent_hash].pop("flow_pause_pending", None)
                if unmanaged_tasks[torrent_hash].get("flow_hold"):
                    unmanaged_tasks[torrent_hash]["flow_hold"]["reason"] = "人工接管"
                removed_tasks.append(unmanaged_tasks[torrent_hash])
        if added_tasks or removed_tasks or reset_tasks:
            self._save_current_task_data("torrents", torrent_tasks)
            self._save_current_task_data("unmanaged", unmanaged_tasks)
        if added_tasks:
            self.__log_and_send_torrent_task_update_message(
                "【刷流任务种子加入】", "纳入刷流管理", "刷流任务标签匹配", added_tasks
            )
        if removed_tasks:
            self.__log_and_send_torrent_task_update_message(
                "【刷流任务种子移除】", "移除刷流管理", "刷流任务标签移除", removed_tasks
            )
        if reset_tasks:
            self.__log_and_send_torrent_task_update_message(
                "【刷流任务状态更新】", "恢复为正常", "下载器中仍存在对应种子", reset_tasks
            )

    def _is_primary_task_for_torrent(self, task: BrushTaskConfig, torrent: Any) -> bool:
        """仅让同站点第一项任务接管没有唯一标签的旧版刷流种子"""
        site_id, _ = self.__get_site_by_torrent(torrent)
        if site_id != task.site_id:
            return False
        site_tasks = [item for item in self._task_configs.values() if item.site_id == site_id]
        return bool(site_tasks and site_tasks[0].id == task.id)

    def __evaluate_conditions_for_delete(
        self,
        torrent_info: dict,
        torrent_task: dict,
    ) -> Tuple[bool, str]:
        """评估普通与 H&R 种子的原有删除条件"""
        task = self._get_task_config()
        if not task:
            return False, "任务配置不存在"
        promotion_expired, promotion_reason = self.__promotion_expired(torrent_info, torrent_task)
        if promotion_expired:
            return True, promotion_reason
        if task.seed_time and torrent_info.get("seeding_time", 0) >= float(task.seed_time) * 3600:
            return True, f"做种时间达到 {task.seed_time} 小时"
        if (
            task.seed_ratio
            and self._torrent_complete(torrent_info) is True
            and torrent_info.get("ratio", 0) >= float(task.seed_ratio)
        ):
            return True, f"分享率达到 {task.seed_ratio}"
        if task.seed_size and torrent_info.get("uploaded", 0) >= float(task.seed_size) * 1024 ** 3:
            return True, f"上传量达到 {task.seed_size} GB"
        if (
            task.download_time
            and self._torrent_complete(torrent_info) is False
            and torrent_info.get("dltime", 0) >= float(task.download_time) * 3600
        ):
            return True, f"下载耗时达到 {task.download_time} 小时"
        if (
            task.seed_avgspeed
            and torrent_info.get("avg_upspeed", 0) <= float(task.seed_avgspeed) * 1024
            and torrent_info.get("seeding_time", 0) >= 30 * 60
        ):
            return True, f"平均上传速度低于 {task.seed_avgspeed} KB/s"
        if task.seed_inactivetime and torrent_info.get("iatime", 0) >= float(task.seed_inactivetime) * 60:
            return True, f"未活动时间达到 {task.seed_inactivetime} 分钟"
        return False, "尚未满足删除条件"

    def __promotion_expired(self, torrent_info: dict, torrent_task: dict) -> Tuple[bool, str]:
        """判断免费促销是否结束且种子仍未完成下载"""
        task = self._get_task_config()
        if (
            not task
            or not task.del_no_free
            or self._torrent_complete(torrent_info) is not False
        ):
            return False, ""
        expiry = self._promotion_expiry_at(torrent_task.get("freedate"), task.timezone_offset)
        if not expiry:
            return False, ""
        expired = datetime.now(expiry.tzinfo) >= expiry
        return expired, "促销已过期" if expired else ""

    def __delete_torrent_for_evaluate_conditions(
        self,
        torrents: List[Any],
        torrent_tasks: Dict[str, dict],
        dynamic: bool = False,
    ) -> List[str]:
        """只读预览历史单站规则，实际回收统一交由 guarded_cleanup。"""
        delete_hashes: List[str] = []
        for torrent in torrents:
            torrent_hash = self.__get_hash(torrent)
            torrent_task = torrent_tasks.get(torrent_hash)
            if not torrent_task:
                continue
            torrent_info = self.__get_torrent_info(torrent)
            should_delete, reason = self.__evaluate_conditions_for_delete(torrent_info, torrent_task)
            if not should_delete:
                continue
            delete_hashes.append(torrent_hash)
        return delete_hashes

    def __delete_torrent_for_evaluate_proxy_pre_conditions(
        self,
        torrents: List[Any],
        torrent_tasks: Dict[str, dict],
    ) -> List[str]:
        """动态删种前优先清理促销过期或下载超时且无保护标签的种子"""
        task = self._get_task_config()
        delete_hashes: List[str] = []
        for torrent in torrents:
            torrent_hash = self.__get_hash(torrent)
            torrent_task = torrent_tasks.get(torrent_hash)
            if not task or not torrent_task:
                continue
            torrent_info = self.__get_torrent_info(torrent)
            expired, reason = self.__promotion_expired(torrent_info, torrent_task)
            timed_out = bool(
                task.download_time
                and self._torrent_complete(torrent_info) is False
                and torrent_info.get("dltime", 0) >= float(task.download_time) * 3600
            )
            if not expired and not timed_out:
                continue
            if timed_out and not reason:
                reason = f"下载耗时达到 {task.download_time} 小时"
            delete_hashes.append(torrent_hash)
        return delete_hashes

    @staticmethod
    def _select_global_dynamic_deletions(
        candidates: List[dict],
        total_size: float,
        min_size: float,
        max_size: float,
    ) -> Tuple[List[dict], float, bool]:
        """按 V4 优先级从跨任务候选中生成全局动态删种计划"""
        selected: List[dict] = []
        selected_keys: Set[Tuple[str, str]] = set()
        remaining_size = total_size

        def select(
            candidate: dict,
            reason: str,
            reason_field: Optional[str] = None,
            dynamic_reason: bool = False,
        ) -> None:
            """把未选候选加入计划并扣减预计做种体积"""
            nonlocal remaining_size
            candidate_key = (
                candidate["downloader_name"],
                candidate["torrent_hash"],
            )
            if candidate_key in selected_keys:
                return
            selected_keys.add(candidate_key)
            task_delete_reasons: Dict[str, str] = {}
            for task, _ in candidate.get(
                "associated_records",
                [(candidate["task"], candidate.get("torrent_task"))],
            ):
                task_reason = (
                    candidate.get("task_condition_reasons", {}).get(task.id, {}).get(reason_field)
                    if reason_field
                    else None
                ) or reason
                if dynamic_reason:
                    task_reason = f"触发全局动态删除阈值，{task_reason}"
                task_delete_reasons[task.id] = task_reason
            selected.append(
                {
                    **candidate,
                    "delete_reason": reason,
                    "task_delete_reasons": task_delete_reasons,
                }
            )
            remaining_size = max(remaining_size - float(candidate.get("size") or 0), 0)

        for candidate in candidates:
            if candidate.get("pre_delete_reason"):
                select(
                    candidate,
                    candidate["pre_delete_reason"],
                    reason_field="pre_delete_reason",
                )

        threshold_triggered = remaining_size >= max_size
        if not threshold_triggered:
            return selected, remaining_size, False

        for candidate in candidates:
            if remaining_size <= min_size:
                break
            if not candidate.get("proxy_delete") and candidate.get("conditional_reason"):
                select(
                    candidate,
                    candidate["conditional_reason"],
                    reason_field="conditional_reason",
                )

        if remaining_size > min_size:
            for candidate in candidates:
                if remaining_size <= min_size:
                    break
                if candidate.get("proxy_delete") and candidate.get("conditional_reason"):
                    select(
                        candidate,
                        f"触发全局动态删除阈值，{candidate['conditional_reason']}",
                        reason_field="conditional_reason",
                        dynamic_reason=True,
                    )

        fallback_candidates = sorted(
            (
                candidate
                for candidate in candidates
                if candidate.get("proxy_delete")
                and candidate.get("completed")
                and not candidate.get("hit_and_run")
            ),
            key=lambda item: item.get("seeding_time", 0),
            reverse=True,
        )
        for candidate in fallback_candidates:
            if remaining_size <= min_size:
                break
            select(candidate, "触发全局动态删除阈值，系统按做种时间清理")

        return selected, remaining_size, True

    def _collect_global_dynamic_delete_candidates(
        self,
    ) -> Tuple[List[dict], float, Dict[str, Dict[str, dict]], Dict[str, ServiceInfo]]:
        """汇总启用任务的最新下载器状态、做种体积和全局删种候选"""
        candidate_rows: Dict[Tuple[str, str], List[dict]] = {}
        total_size = 0.0
        task_records: Dict[str, Dict[str, dict]] = {}
        services: Dict[str, ServiceInfo] = {}
        downloader_cache: Dict[str, Tuple[ServiceInfo, List[Any]]] = {}
        counted_torrents: Set[Tuple[str, str]] = set()
        associated_records: Dict[Tuple[str, str], List[Tuple[BrushTaskConfig, dict]]] = {}
        downloader_helper = DownloaderHelper()

        for task in self._task_configs.values():
            torrent_tasks: Dict[str, dict] = self._get_task_data(task.id, "torrents") or {}
            task_records[task.id] = torrent_tasks
            for torrent_hash, torrent_task in torrent_tasks.items():
                if torrent_task.get("deleted"):
                    continue
                torrent_key = (task.downloader, torrent_hash)
                associated_records.setdefault(torrent_key, []).append((task, torrent_task))

        for task in self._task_configs.values():
            if not task.enabled:
                continue
            torrent_tasks = task_records[task.id]
            if task.downloader not in downloader_cache:
                service = downloader_helper.get_service(name=task.downloader)
                if not service or not service.instance or service.instance.is_inactive():
                    raise RuntimeError(
                        f"全局动态删种无法获取下载器 [{task.downloader}] 实时状态，本轮已中止"
                    )
                torrents, error = service.instance.get_torrents()
                if error or torrents is None:
                    raise RuntimeError(
                        f"全局动态删种获取下载器 [{task.downloader}] 种子失败，本轮已中止"
                    )
                downloader_cache[task.downloader] = (service, torrents)
                services[task.downloader] = service

            service, downloader_torrents = downloader_cache[task.downloader]
            with self._task_scope(task.id):
                downloader_torrent_map: Dict[str, Any] = {}
                for torrent in downloader_torrents:
                    torrent_hash = self.__get_hash(torrent)
                    if torrent_hash:
                        downloader_torrent_map[torrent_hash] = torrent
                check_hashes = list(torrent_tasks)
                check_torrents = [
                    downloader_torrent_map[torrent_hash]
                    for torrent_hash in check_hashes
                    if torrent_hash in downloader_torrent_map
                ]
                self.__update_torrent_tasks_state(check_torrents, torrent_tasks)
                self.__update_undeleted_torrents_missing_in_downloader(
                    torrent_tasks,
                    check_hashes,
                    downloader_torrents,
                )
                self._save_task_data(task.id, "torrents", torrent_tasks)
                for torrent in check_torrents:
                    torrent_hash = self.__get_hash(torrent)
                    torrent_task = torrent_tasks.get(torrent_hash)
                    if not torrent_task or torrent_task.get("deleted"):
                        continue
                    torrent_key = (task.downloader, torrent_hash)
                    if torrent_key not in counted_torrents:
                        torrent_info = self.__get_torrent_info(torrent)
                        total_size += float(
                            torrent_info.get("total_size") or torrent_task.get("size") or 0
                        )
                        counted_torrents.add(torrent_key)

                filtered_torrents = self.__filter_torrents_by_tag(check_torrents, task.delete_except_tags)
                for torrent in filtered_torrents:
                    torrent_hash = self.__get_hash(torrent)
                    torrent_task = torrent_tasks.get(torrent_hash)
                    if not torrent_task or torrent_task.get("deleted"):
                        continue
                    torrent_key = (task.downloader, torrent_hash)
                    torrent_info = self.__get_torrent_info(torrent)
                    pre_delete_reason = ""
                    expired, expired_reason = self.__promotion_expired(torrent_info, torrent_task)
                    timed_out = bool(
                        task.download_time
                        and self._torrent_complete(torrent_info) is False
                        and torrent_info.get("dltime", 0) >= float(task.download_time) * 3600
                    )
                    if expired:
                        pre_delete_reason = expired_reason
                    elif timed_out:
                        pre_delete_reason = f"下载耗时达到 {task.download_time} 小时"
                    should_delete, conditional_reason = self.__evaluate_conditions_for_delete(
                        torrent_info,
                        torrent_task,
                    )
                    torrent_size = float(torrent_info.get("total_size") or torrent_task.get("size") or 0)
                    candidate_rows.setdefault(torrent_key, []).append(
                        {
                            "task": task,
                            "torrent_hash": torrent_hash,
                            "torrent_task": torrent_task,
                            "downloader_name": task.downloader,
                            "size": torrent_size,
                            "pre_delete_reason": pre_delete_reason,
                            "conditional_reason": conditional_reason if should_delete else "",
                            "proxy_delete": task.proxy_delete,
                            "completed": self._torrent_complete(torrent_info) is True,
                            "hit_and_run": bool(torrent_task.get("hit_and_run")),
                            "seeding_time": torrent_info.get("seeding_time", 0),
                        }
                    )

        candidates: List[dict] = []
        for torrent_key, rows in candidate_rows.items():
            associations = associated_records.get(torrent_key, [])
            if len(rows) != len(associations):
                continue
            candidate = dict(rows[0])
            candidate.update(
                {
                    "associated_records": associations,
                    "proxy_delete": all(row["proxy_delete"] for row in rows),
                    "completed": all(row["completed"] for row in rows),
                    "hit_and_run": any(row["hit_and_run"] for row in rows),
                    "pre_delete_reason": (
                        rows[0]["pre_delete_reason"]
                        if all(row["pre_delete_reason"] for row in rows)
                        else ""
                    ),
                    "conditional_reason": (
                        rows[0]["conditional_reason"]
                        if all(row["conditional_reason"] for row in rows)
                        else ""
                    ),
                    "seeding_time": max(row["seeding_time"] for row in rows),
                    "task_condition_reasons": {
                        row["task"].id: {
                            "pre_delete_reason": row["pre_delete_reason"],
                            "conditional_reason": row["conditional_reason"],
                        }
                        for row in rows
                    },
                }
            )
            candidates.append(candidate)
        return candidates, total_size, task_records, services

    def _send_global_dynamic_delete_summary(
        self,
        deleted_entries: List[dict],
        remaining_size: float,
    ) -> None:
        """按受影响任务通知开关发送全局区间删种汇总"""
        notified_tasks = {
            task.id: task
            for entry in deleted_entries
            for task, _ in entry.get(
                "associated_records",
                [(entry["task"], entry.get("torrent_task"))],
            )
            if task.notify
        }
        if not notified_tasks:
            return
        task_names = "、".join(task.name for task in notified_tasks.values())
        self.post_message(
            mtype=NotificationType.SiteMessage,
            title="【刷流任务全局动态删除】",
            text=(
                f"任务：{task_names}\n"
                f"删除：{len(deleted_entries)} 个种子\n"
                f"当前做种：{self.__bytes_to_gb(remaining_size):.1f} GB"
            ),
        )

    def _run_global_dynamic_delete(self, preview=False) -> int:
        """串行执行跨任务、跨下载器的全局动态删种并返回成功删除数"""
        if not self._global_dynamic_delete_enabled():
            return 0
        global_lock = getattr(self, "_global_delete_lock", None)
        if global_lock is None:
            self._global_delete_lock = threading.Lock()
            global_lock = self._global_delete_lock
        if not global_lock.acquire(blocking=False):
            logger.info("已有全局动态删种正在执行，本轮跳过")
            return 0

        try:
            with self._all_task_locks_scope():
                if not self.get_state() or not self._global_dynamic_delete_enabled():
                    return 0
                from .guarded_cleanup import execute
                return execute(self, dry_run=preview)
        finally:
            global_lock.release()

    def __delete_torrent_for_proxy(
        self,
        torrents: List[Any],
        torrent_tasks: Dict[str, dict],
    ) -> List[str]:
        """按动态体积阈值执行前置、条件和兜底删种"""
        task = self._get_task_config()
        if not task or not task.proxy_delete or not task.delete_size_range:
            return []
        torrent_info_map = {
            self.__get_hash(torrent): self.__get_torrent_info(torrent) for torrent in torrents
        }
        total_size = self.__calculate_seeding_torrents_size(torrent_tasks)
        pre_delete_hashes = self.__delete_torrent_for_evaluate_proxy_pre_conditions(torrents, torrent_tasks)
        total_size -= sum(torrent_info_map[item].get("total_size", 0) for item in pre_delete_hashes if item in torrent_info_map)
        remaining_torrents = [torrent for torrent in torrents if self.__get_hash(torrent) not in pre_delete_hashes]
        limits = [float(value) * 1024 ** 3 for value in task.delete_size_range.split("-")]
        min_size = limits[0]
        max_size = limits[1] if len(limits) > 1 else limits[0]
        if total_size < max_size:
            return pre_delete_hashes
        delete_hashes = list(pre_delete_hashes)
        conditional_hashes = self.__delete_torrent_for_evaluate_conditions(
            remaining_torrents, torrent_tasks, dynamic=True
        )
        delete_hashes.extend(conditional_hashes)
        total_size -= sum(
            torrent_info_map[item].get("total_size", 0)
            for item in conditional_hashes
            if item in torrent_info_map
        )
        planned_hashes = set(delete_hashes)
        remaining_hashes = [
            torrent_hash
            for torrent_hash, info in torrent_info_map.items()
            if torrent_hash
            and torrent_hash not in planned_hashes
            and torrent_hash in torrent_tasks
            and not torrent_tasks[torrent_hash].get("hit_and_run")
            and self._torrent_complete(info) is True
        ]
        # qBittorrent may interpret an empty ID filter as all torrents.
        if total_size > min_size and remaining_hashes:
            completed = self.downloader.get_completed_torrents(ids=remaining_hashes) or []
            completed_hashes = {self.__get_hash(torrent) for torrent in completed}
            candidates = [
                (torrent_hash, torrent_info_map[torrent_hash])
                for torrent_hash in remaining_hashes
                if torrent_hash in completed_hashes
            ]
            candidates.sort(key=lambda item: item[1].get("seeding_time", 0), reverse=True)
            for torrent_hash, torrent_info in candidates:
                if total_size <= min_size:
                    break
                delete_hashes.append(torrent_hash)
                total_size -= torrent_info.get("total_size", 0)
        return delete_hashes

    def __update_undeleted_torrents_missing_in_downloader(
        self,
        torrent_tasks: Dict[str, dict],
        torrent_check_hashes: List[str],
        torrents: List[Any],
    ) -> None:
        """把下载器中已不存在但仍标记正常的记录更新为已删除"""
        existing_hashes = set(self.__get_all_hashes(torrents))
        missing_hashes = [
            item for item in torrent_check_hashes
            if item not in existing_hashes and not torrent_tasks[item].get("deleted")
        ]
        deleted_tasks: List[dict] = []
        for torrent_hash in missing_hashes:
            torrent_task = torrent_tasks[torrent_hash]
            torrent_task.update({"deleted": True, "deleted_time": time.time()})
            torrent_task.pop("flow_pause_pending", None)
            if torrent_task.get("flow_hold"):
                torrent_task["flow_hold"]["reason"] = "人工接管"
            deleted_tasks.append(torrent_task)
        if deleted_tasks:
            self.__log_and_send_torrent_task_update_message(
                "【刷流任务状态更新】", "更新为已删除", "下载器中找不到对应种子", deleted_tasks
            )

    def __convert_torrent_info_to_task(self, torrent: Any) -> dict:
        """把下载器种子转换为当前任务的托管记录"""
        torrent_info = self.__get_torrent_info(torrent)
        site_id, site_name = self.__get_site_by_torrent(torrent)
        task = self._get_task_config()
        return {
            "task_id": task.id if task else None,
            "task_name": task.name if task else None,
            "site": site_id,
            "site_name": site_name,
            "title": torrent_info.get("title", ""),
            "size": torrent_info.get("total_size", 0),
            "pubdate": None,
            "description": None,
            "page_url": None,
            "date_elapsed": None,
            "freedate": None,
            "uploadvolumefactor": None,
            "downloadvolumefactor": None,
            "hit_and_run": False,
            "volume_factor": None,
            "freedate_diff": None,
            "ratio": torrent_info.get("ratio", 0),
            "downloaded": torrent_info.get("downloaded", 0),
            "progress": torrent_info.get("progress"),
            "uploaded": torrent_info.get("uploaded", 0),
            "seeding_time": torrent_info.get("seeding_time", 0),
            "deleted": False,
            "time": torrent_info.get("add_on", time.time()),
        }

    @staticmethod
    def __get_redict_url(
        url: str,
        proxies: str = None,
        ua: str = None,
        cookie: str = None,
    ) -> Optional[str]:
        """解析带请求参数的跳转下载链接并返回真实地址"""
        match = re.search(r"\[(.*)](.*)", url)
        if not match:
            return None
        base64_str, request_url = match.group(1), match.group(2)
        if not base64_str:
            return request_url
        try:
            request_text = base64.b64decode(base64_str.encode("utf-8")).decode("utf-8")
            request_params: Dict[str, dict] = json.loads(request_text)
        except (ValueError, UnicodeDecodeError) as err:
            logger.error(f"解析种子跳转下载参数失败：{str(err)}")
            return None
        if not request_params.get("cookie"):
            cookie = None
        headers = request_params.get("header") or None
        request = RequestUtils(ua=ua, proxies=proxies, cookies=cookie, headers=headers)
        if request_params.get("method") == "get":
            response = request.get_res(request_url, params=request_params.get("params"))
        else:
            response = request.post_res(request_url, params=request_params.get("params"))
        if not response:
            return None
        result_path = request_params.get("result")
        if not result_path:
            return response.text
        data = response.json()
        success_key = request_params.get("success")
        if success_key and not data.get(success_key):
            return None
        for key in str(result_path).split("."):
            if not isinstance(data, dict):
                return None
            data = data.get(key)
            if data is None:
                return None
        result_url_path = request_params.get("result_path")
        result_query_param = request_params.get("result_query_param")
        if result_url_path and result_query_param:
            result_url = urljoin(
                f"{str(request_params.get('result_base_url')).rstrip('/')}/",
                str(result_url_path).lstrip("/"),
            )
            return f"{result_url}?{urlencode({result_query_param: data})}"
        return str(data)

    @staticmethod
    def __reset_download_url(torrent_url: str, site_id: int) -> str:
        """为支持的 NexusPHP 站点追加跳过下载提示参数"""
        try:
            if not torrent_url or torrent_url.startswith("magnet"):
                return torrent_url
            site = next(
                (item for item in SitesHelper().get_indexers() if item.get("id") == site_id),
                None,
            )
            if not site or site.get("name") in {"天空"} or not site.get("schema", "").startswith("Nexus"):
                return torrent_url
            parsed_url = urlparse(torrent_url)
            query_params = dict(parse_qsl(parsed_url.query))
            query_params["letdown"] = "1"
            return str(urlunparse(parsed_url._replace(query=urlencode(query_params))))
        except Exception as err:
            logger.error(f"处理种子下载提示地址失败：{str(err)}")
            return torrent_url

    def __active_download_failures(self) -> Dict[str, float]:
        """清理到期的间接下载退避记录。"""
        stored = self._current_task_data("download_failures", {})
        if not isinstance(stored, dict):
            return {}
        now = time.time()
        active = {
            key: retry_at
            for key, retry_at in stored.items()
            if isinstance(retry_at, (int, float)) and math.isfinite(retry_at) and retry_at > now
        }
        if len(active) != len(stored):
            self._save_current_task_data("download_failures", active)
        return active

    def __record_download_failure(self, key: str, failures: Dict[str, float]) -> None:
        now = datetime.now(ZoneInfo(settings.TZ))
        next_day = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        failures[key] = next_day.timestamp()
        if len(failures) > 256:
            failures = dict(sorted(failures.items(), key=lambda item: item[1], reverse=True)[:256])
        self._save_current_task_data("download_failures", failures)

    def __prepare_download(self, torrent: TorrentInfo):
        """只获取并核验元数据，按需回收前先确认能获取有效种子。"""
        task = self._get_task_config()
        if not task or not torrent.enclosure:
            logger.error(f"获取种子下载链接失败：{torrent.title}")
            return None
        torrent_content: Union[str, bytes] = torrent.enclosure
        proxies = settings.PROXY if torrent.site_proxy else None
        cookies = torrent.site_cookie
        indirect_download = isinstance(torrent_content, str) and torrent_content.startswith("[")
        failure_key = None
        if indirect_download:
            identity = f"{torrent.site}\x1f{torrent.page_url or ''}\x1f{torrent_content}"
            failure_key = hashlib.sha256(identity.encode("utf-8")).hexdigest()
            failures = self.__active_download_failures()
            if failure_key in failures:
                logger.info(f"刷流任务 [{task.name}] 跳过当日退避种子：{torrent.title}")
                return None
            torrent_content = self.__get_redict_url(
                torrent_content,
                proxies=proxies,
                ua=torrent.site_ua,
                cookie=cookies,
            )
            cookies = None
        if not torrent_content:
            return None
        if task.site_skip_tips and isinstance(torrent_content, str):
            torrent_content = self.__reset_download_url(torrent_content, torrent.site)
        downloader = self.downloader
        service = self.service_info
        if not downloader or not service:
            return None
        if isinstance(torrent_content, str) and not torrent_content.startswith("magnet:"):
            if indirect_download:
                response = RequestUtils(cookies=None, proxies=proxies, ua=torrent.site_ua).get_res(
                    url=torrent_content
                )
                if response is None or not response.ok:
                    return None
                torrent_content = response.content
            else:
                download_torrent = copy.copy(torrent)
                download_torrent.enclosure = torrent_content
                download_torrent.site_cookie = cookies
                torrent_content, _, _ = DownloadChain().download_torrent(download_torrent)
                if not torrent_content:
                    return None
        try:
            if isinstance(torrent_content, bytes) and torrent_content.startswith(b"magnet:"):
                torrent_content = torrent_content.decode("utf-8")
            candidate_hashes = content_hashes(torrent_content)
        except (IdentityUnavailable, UnicodeError):
            if failure_key is not None:
                self.__record_download_failure(failure_key, failures)
            logger.warning(f"刷流任务 [{task.name}] 返回内容不是有效的种子或磁力链接：{torrent.title}")
            return None
        return torrent_content, cookies, candidate_hashes

    @staticmethod
    def _direct_size(content, estimate):
        """直下优先使用种子精确体积。磁力或纯 v2 仍可按站点预估值添加。"""
        if isinstance(content, bytes):
            try:
                return content_hashes(content, with_size=True)[1]
            except IdentityUnavailable:
                pass
        if type(estimate) in (int, float) and math.isfinite(estimate) and estimate > 0:
            return estimate
        return None

    def __download(self, torrent: TorrentInfo, *, prepared=None) -> Optional[str]:
        """按当前任务配置向 qBittorrent 或 Transmission 添加种子"""
        return self.__add_download(prepared or self.__prepare_download(torrent), mandatory_check=prepared is not None)

    def __add_download(self, content, *, mandatory_check: bool) -> Optional[str]:
        if not content:
            return None
        with adding(content[2]):
            return self.__submit_download(content, mandatory_check=mandatory_check)

    def __submit_download(self, content, *, mandatory_check: bool) -> Optional[str]:
        """种子内容可用后再锁定同一 Hash，在锁内复核各下载器并提交。"""
        torrent_content, cookies, candidate_hashes = content
        task = self._get_task_config()
        service = self.service_info
        if not task or not service or not service.instance:
            return None
        downloader = service.instance
        up_speed = int(task.up_speed) if task.up_speed else None
        down_speed = int(task.dl_speed) if task.dl_speed else None
        downloader_helper = DownloaderHelper()
        if task.dedupe_hash or mandatory_check:
            current_hashes, _ = inventory(service, candidates=candidate_hashes)
            if candidate_hashes & current_hashes:
                raise DuplicateTorrent("下载器已有相同 Hash（含辅种任务）")
            check_other_downloaders(task, candidate_hashes, downloader_helper)
        def confirmed(value):
            key = value.strip().lower() if isinstance(value, str) else ""
            if key not in candidate_hashes:
                raise IdentityUnavailable("新增回执与提交的种子不匹配，暂停本轮新增")
            return key

        def hold_slot():
            # 请求发出后即便接口超时，下载器仍可能新增任务。
            if getattr(self, "_watch", None):
                self._watch.reserve(task.downloader, min(candidate_hashes, key=lambda k: (len(k), k)),
                                    task.brush_tag, time.time())

        if downloader_helper.is_downloader("qbittorrent", service=service):
            up_limit = up_speed * 1024 if up_speed else None
            down_limit = down_speed * 1024 if down_speed else None
            random_tag = StringUtils.generate_random_str(10)
            try:
                result = downloader.add_torrent(
                    content=torrent_content,
                    download_dir=task.save_path,
                    cookie=cookies,
                    category=task.qb_category,
                    tag=["已整理", self.GLOBAL_BRUSH_TAG, task.brush_tag, random_tag],
                    upload_limit=up_limit,
                    download_limit=down_limit,
                )
                # 新宿主返回 (成功, ID 列表)，旧宿主只返回布尔值。
                added, ids = result if isinstance(result, tuple) else (result, [])
                if added is not True or not isinstance(ids, list) or len(ids) > 1:
                    raise IdentityUnavailable("下载器未确认添加，暂停本轮新增")
                if not ids:
                    return confirmed(downloader.get_torrent_id_by_tag(tags=random_tag))
                key = confirmed(ids[0])
            except Exception as exc:
                hold_slot()
                if isinstance(exc, IdentityUnavailable):
                    raise
                raise IdentityUnavailable("下载器添加结果不明，暂停本轮新增") from None
            # 直接取得 ID 时未走宿主按标签查找的清理逻辑。
            try:
                downloader.delete_torrents_tag(ids=key, tag=random_tag)
            except Exception:
                logger.warning("刷流新增已确认，临时标签未能移除")
            return key
        if downloader_helper.is_downloader("transmission", service=service):
            try:
                added_torrent = downloader.add_torrent(
                    content=torrent_content,
                    download_dir=task.save_path,
                    cookie=cookies,
                    labels=["已整理", self.GLOBAL_BRUSH_TAG, task.brush_tag],
                )
                key = confirmed(added_torrent.hashString)
            except Exception:
                hold_slot()
                raise IdentityUnavailable("Transmission 添加结果不明，暂停本轮新增") from None
            if task.up_speed or task.dl_speed:
                downloader.change_torrent(
                    hash_string=key,
                    upload_limit=up_speed,
                    download_limit=down_speed,
                )
            return key
        return None

    def __get_hash(self, torrent: Any) -> str:
        """兼容获取 qBittorrent 与 Transmission 种子 Hash"""
        try:
            service = self.service_info
            if service and DownloaderHelper().is_downloader("qbittorrent", service=service):
                return torrent.get("hash") or ""
            return getattr(torrent, "hashString", "") or ""
        except Exception as err:
            logger.error(f"获取种子 Hash 失败：{str(err)}")
            return ""

    def __get_all_hashes(self, torrents: List[Any]) -> List[str]:
        """提取下载器种子列表中的全部有效 Hash"""
        return [torrent_hash for torrent in torrents if (torrent_hash := self.__get_hash(torrent))]

    def __get_label(self, torrent: Any) -> List[str]:
        """兼容获取 qBittorrent 标签和 Transmission Labels"""
        try:
            service = self.service_info
            if service and DownloaderHelper().is_downloader("qbittorrent", service=service):
                return [item.strip() for item in str(torrent.get("tags") or "").split(",") if item.strip()]
            return [str(item).strip() for item in getattr(torrent, "labels", None) or [] if str(item).strip()]
        except Exception as err:
            logger.error(f"获取种子标签失败：{str(err)}")
            return []

    @staticmethod
    def _torrent_complete(info: dict) -> Optional[bool]:
        """优先使用下载器完成度，旧记录缺少该字段时才沿用传输量。"""
        try:
            if "progress" in info:
                progress = float(info["progress"])
                return progress >= 1 if math.isfinite(progress) and 0 <= progress <= 1 else None
            size = float(info.get("total_size") or info.get("size"))
            downloaded = float(info["downloaded"])
            if math.isfinite(size) and math.isfinite(downloaded) and size > 0 and downloaded >= 0:
                return downloaded >= size
        except (KeyError, TypeError, ValueError):
            pass
        return None

    def __get_torrent_info(self, torrent: Any) -> dict:
        """统一提取 qBittorrent 与 transmission-rpc v7 种子状态"""
        now_timestamp = int(time.time())
        service = self.service_info
        if service and DownloaderHelper().is_downloader("qbittorrent", service=service):
            torrent_id = torrent.get("hash")
            title = torrent.get("name")
            added_on = torrent.get("added_on") or 0
            completion_on = torrent.get("completion_on") or 0
            last_activity = torrent.get("last_activity") or 0
            dltime = now_timestamp - added_on if added_on > 0 else 0
            # 排队和暂停不算做种，展示与容量清理使用同一份下载器累计值。
            duration = torrent.get("seeding_time")
            seeding_time = duration if type(duration) is int and duration >= 0 else 0
            iatime = now_timestamp - last_activity if last_activity > 0 else 0
            ratio = torrent.get("ratio") or 0
            uploaded = torrent.get("uploaded") or 0
            downloaded = torrent.get("downloaded") or 0
            progress = torrent.get("progress")
            total_size = torrent.get("total_size") or 0
            tags = torrent.get("tags") or ""
            tracker = torrent.get("tracker") or ""
        else:
            torrent_id = getattr(torrent, "hashString", "")
            title = getattr(torrent, "name", "")
            done_date = getattr(torrent, "done_date", None) or getattr(torrent, "date_done", None)
            added_date = getattr(torrent, "added_date", None) or getattr(torrent, "date_added", None)
            activity_date = getattr(torrent, "activity_date", None) or getattr(torrent, "date_active", None)
            done_timestamp = int(done_date.timestamp()) if done_date and done_date.timestamp() > 0 else 0
            added_on = int(added_date.timestamp()) if added_date and added_date.timestamp() > 0 else 0
            activity_timestamp = int(activity_date.timestamp()) if activity_date and activity_date.timestamp() > 0 else 0
            seeding_time = now_timestamp - done_timestamp if done_timestamp else 0
            dltime = now_timestamp - added_on if added_on else 0
            iatime = now_timestamp - activity_timestamp if activity_timestamp else 0
            total_size = getattr(torrent, "total_size", 0) or 0
            percentage = getattr(torrent, "progress", None)
            progress = percentage / 100 if percentage is not None else None
            downloaded = getattr(torrent, "downloaded_ever", None)
            if downloaded is None:
                downloaded = int(total_size * (progress or 0))
            ratio = getattr(torrent, "ratio", 0) or 0
            uploaded = getattr(torrent, "uploaded_ever", None)
            if uploaded is None:
                uploaded = int(downloaded * ratio)
            tags = getattr(torrent, "labels", None) or ""
            tracker_list = getattr(torrent, "tracker_list", None)
            tracker = tracker_list[0] if tracker_list else ""
        avg_upspeed = int(uploaded / dltime) if dltime else uploaded
        return {
            "hash": torrent_id,
            "title": title,
            "seeding_time": seeding_time,
            "ratio": ratio,
            "uploaded": uploaded,
            "downloaded": downloaded,
            "progress": progress,
            "avg_upspeed": avg_upspeed,
            "iatime": iatime,
            "dltime": dltime,
            "total_size": total_size,
            "add_time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(added_on)),
            "add_on": added_on,
            "tags": tags,
            "tracker": tracker,
        }

    def __get_average_bandwidth(
        self,
        sample_count: int = 5,
        interval: float = 3.0,
    ) -> Tuple[Optional[float], Optional[float]]:
        """多次采样所有下载器带宽并返回平均值"""
        upload_speeds: List[float] = []
        download_speeds: List[float] = []
        for index in range(sample_count):
            downloader_info = self.__get_downloader_info()
            if downloader_info:
                upload_speeds.append(downloader_info.upload_speed or 0)
                download_speeds.append(downloader_info.download_speed or 0)
            if index < sample_count - 1:
                time.sleep(interval)
        if not upload_speeds or not download_speeds:
            return None, None
        return sum(upload_speeds) / len(upload_speeds), sum(download_speeds) / len(download_speeds)

    def __get_downloader_info(self) -> Optional[schemas.DownloaderInfo]:
        """通过插件链汇总当前所有下载器的实时传输信息"""
        result = schemas.DownloaderInfo()
        transfer_infos = self.chain.run_module("downloader_info")
        if not transfer_infos:
            return None
        for transfer_info in transfer_infos:
            result.download_speed += transfer_info.download_speed
            result.upload_speed += transfer_info.upload_speed
            result.download_size += transfer_info.download_size
            result.upload_size += transfer_info.upload_size
        return result

    def __get_downloading_count(self) -> int:
        """获取带当前任务唯一标签的下载中种子数量"""
        task = self._get_task_config()
        downloader = self.downloader
        if not task or not downloader:
            return 10**9
        try:
            from .stall import slot_rows, tags
            if getattr(self.service_info,"type",None)=="qbittorrent":
                rows = slot_rows(self.service_info)
                torrents = [r for r in rows if task.brush_tag in tags(r)] if rows is not None else None
            else:
                torrents = downloader.get_downloading_torrents(tags=task.brush_tag)
            if torrents is None:
                return 10**9
            return len(torrents) + (self._watch.unseen(task.downloader, torrents, time.time(), task.brush_tag)
                                    if getattr(self, "_watch", None) else 0)
        except Exception as err:
            logger.error(f"获取任务 [{task.name}] 下载数量失败：{str(err)}")
            return 10**9

    def __get_global_downloading_count(self) -> int:
        """兼容旧站点标签与定制版全局标签，按下载器去重统计下载数量。"""
        total_count = stalled = reserved = 0
        watch = getattr(self, "_watch", None)

        def unavailable():
            if watch:
                watch.slots = dict(at=time.time(), unavailable=True)
            return 10**9

        downloader_names = {task.downloader for task in self._task_configs.values() if task.downloader}
        downloader_helper = DownloaderHelper()
        for downloader_name in downloader_names:
            try:
                service = downloader_helper.get_service(name=downloader_name)
                if not service or not service.instance:
                    return unavailable()
                task_tags = {
                    task.brush_tag for task in self._task_configs.values() if task.downloader == downloader_name
                } | {self.GLOBAL_BRUSH_TAG}
                from .stall import slot_rows, tags
                torrents = slot_rows(service)
                if torrents is None:
                    return unavailable()
                managed = [row for row in torrents if task_tags.intersection(
                    tags(row) if hasattr(row,"get") and "tags" in row else getattr(row,"labels",[]) or [])]
                if watch:
                    reserved += watch.unseen(downloader_name, managed, time.time())
                    if getattr(service, "type", None) == "qbittorrent":
                        stalled += sum(row.get("state") == "stalledDL" for row in managed)
                total_count += len(managed)
            except Exception as err:
                logger.error(f"获取下载器 [{downloader_name}] 全局刷流下载数量失败（{type(err).__name__}）")
                return unavailable()
        if watch:
            # 沿用本次准入检查，工作台轮询不额外访问下载器。
            watch.slots = dict(at=time.time(), used=total_count + reserved, reserved=reserved,
                               stalled=stalled, limit=getattr(self, "_global_maxdlcount", None))
        return total_count + reserved

    @staticmethod
    def __get_pubminutes(pubdate: str) -> float:
        """计算站点发布时间距当前时间的分钟数"""
        if not pubdate:
            return 0
        try:
            publish_time = datetime.strptime(pubdate.replace("T", " ").replace("Z", ""), "%Y-%m-%d %H:%M:%S")
            return (datetime.now() - publish_time).total_seconds() / 60
        except (TypeError, ValueError) as err:
            logger.error(f"解析发布时间 {pubdate} 失败：{str(err)}")
            return 0

    def __filter_torrents_by_tag(self, torrents: List[Any], exclude_tag: Optional[str]) -> List[Any]:
        """过滤包含任一删除排除标签的种子"""
        from .hr_labels import protection_tags
        effective = exclude_tag or getattr(self, "_global_delete_except_tags", "")
        excluded_tags = protection_tags() | {item.strip() for item in re.split(r"[,，\n]", effective or "") if item.strip()}
        return [
            torrent for torrent in torrents
            if not excluded_tags.intersection(self.__get_label(torrent))
        ]

    def __get_subscribe_titles(self) -> Set[str]:
        """识别并缓存当前订阅可用于排除匹配的标题集合"""
        task = self._get_task_config()
        if not task or not task.except_subscribe:
            return set()
        subscribes = SubscribeOper().list() or []
        for subscribe in subscribes:
            cache_key = f"{subscribe.id}_{subscribe.name}"
            if cache_key in self._subscribe_infos:
                continue
            titles = [subscribe.name]
            try:
                meta = MetaInfo(subscribe.name)
                meta.year = subscribe.year
                meta.begin_season = subscribe.season or None
                meta.type = MediaType(subscribe.type)
                mediainfo: MediaInfo = self.chain.recognize_media(
                    meta=meta,
                    mtype=meta.type,
                    media_source=subscribe.media_source,
                    media_id=subscribe.media_id,
                    cache=True,
                )
                if mediainfo:
                    titles.extend(mediainfo.names)
            except Exception as err:
                logger.error(f"识别订阅 {subscribe.name} 失败：{str(err)}")
            self._subscribe_infos[cache_key] = [item.strip() for item in titles if item and item.strip()]
        current_keys = {f"{subscribe.id}_{subscribe.name}" for subscribe in subscribes}
        for cache_key in set(self._subscribe_infos) - current_keys:
            self._subscribe_infos.pop(cache_key, None)
        return {title for titles in self._subscribe_infos.values() for title in titles}

    @staticmethod
    def __filter_torrents_contains_subscribe(
        torrents: List[TorrentInfo],
        subscribe_titles: Set[str],
    ) -> List[TorrentInfo]:
        """排除标题或描述命中任一订阅名称的候选种子"""
        if not subscribe_titles:
            return torrents
        included: List[TorrentInfo] = []
        for torrent in torrents:
            title = torrent.title or ""
            description = torrent.description or ""
            if any(item in title or item in description for item in subscribe_titles):
                logger.info(f"命中订阅内容，排除种子：{title}|{description}")
                continue
            included.append(torrent)
        return included

    @staticmethod
    def __bytes_to_gb(size_in_bytes: float) -> float:
        """把字节数转换为 GB"""
        return float(size_in_bytes or 0) / 1024 ** 3

    @staticmethod
    def __calculate_seeding_torrents_size(torrent_tasks: Dict[str, dict]) -> float:
        """计算未删除托管种子的总做种体积"""
        return sum(
            item.get("size", 0) or 0
            for item in torrent_tasks.values()
            if not item.get("deleted")
        )

    def __auto_archive_tasks(self, torrent_tasks: Dict[str, dict]) -> None:
        """按当前任务保留天数归档已删除种子记录"""
        task = self._get_task_config()
        if not task or not task.auto_archive_days or task.auto_archive_days <= 0:
            return
        archived_tasks: Dict[str, dict] = self._current_task_data("archived", {})
        threshold = float(task.auto_archive_days) * 86400
        now_timestamp = time.time()
        archive_hashes = []
        for torrent_hash, item in torrent_tasks.items():
            if not item.get("deleted"):
                continue
            deleted_time = item.get("deleted_time")
            if deleted_time is None or (
                isinstance(deleted_time, (int, float))
                and now_timestamp - deleted_time > threshold
            ):
                archive_hashes.append(torrent_hash)
        for torrent_hash in archive_hashes:
            archived_tasks[torrent_hash] = torrent_tasks.pop(torrent_hash)
        self._save_current_task_data("archived", archived_tasks)

    def _recalculate_statistics(self, task_id: str) -> Dict[str, int]:
        """从当前和归档记录重新计算单任务统计"""
        torrents = self._get_task_data(task_id, "torrents") or {}
        archived = self._get_task_data(task_id, "archived") or {}
        combined = {**archived, **torrents}
        statistic = {
            "count": len(combined),
            "deleted": sum(1 for item in combined.values() if item.get("deleted")),
            "uploaded": sum(item.get("uploaded", 0) or 0 for item in combined.values()),
            "downloaded": sum(item.get("downloaded", 0) or 0 for item in combined.values()),
            "unarchived": sum(1 for item in torrents.values() if item.get("deleted")),
            "active": sum(1 for item in torrents.values() if not item.get("deleted")),
            "active_uploaded": sum(
                item.get("uploaded", 0) or 0 for item in torrents.values() if not item.get("deleted")
            ),
            "active_downloaded": sum(
                item.get("downloaded", 0) or 0 for item in torrents.values() if not item.get("deleted")
            ),
        }
        self._save_task_data(task_id, "statistic", statistic)
        return statistic

    def _get_statistic_info(self, task_id: str) -> Dict[str, int]:
        """读取单任务统计并为历史空数据补齐字段"""
        defaults = {
            "count": 0,
            "deleted": 0,
            "uploaded": 0,
            "downloaded": 0,
            "unarchived": 0,
            "active": 0,
            "active_uploaded": 0,
            "active_downloaded": 0,
        }
        statistic = self._get_task_data(task_id, "statistic") or {}
        return {**defaults, **statistic}

    @staticmethod
    def _is_valid_time_range(time_range: Optional[str]) -> bool:
        """校验 HH:MM-HH:MM 格式的每日时间段"""
        if not time_range or not re.fullmatch(r"\d{2}:\d{2}-\d{2}:\d{2}", time_range):
            return False
        try:
            start, end = time_range.split("-", 1)
            datetime.strptime(start, "%H:%M")
            datetime.strptime(end, "%H:%M")
            return True
        except ValueError:
            return False

    def _is_current_time_in_range(self, task: Optional[BrushTaskConfig] = None) -> bool:
        """判断当前时间是否处于任务允许的每日开启区间"""
        task = task or self._get_task_config()
        if not task or not self._is_valid_time_range(task.active_time_range):
            return True
        start_text, end_text = task.active_time_range.split("-", 1)
        start_time = datetime.strptime(start_text, "%H:%M").time()
        end_time = datetime.strptime(end_text, "%H:%M").time()
        current_time = datetime.now().time()
        if start_time <= end_time:
            return start_time <= current_time <= end_time
        return current_time >= start_time or current_time <= end_time

    @staticmethod
    def __get_site_by_torrent(torrent: Any) -> Tuple[int, str]:
        """根据 Tracker 或磁力链接识别种子所属站点"""
        trackers: List[str] = []
        last_domain = "未知"
        tracker_url = torrent.get("tracker") if isinstance(torrent, dict) else None
        if not tracker_url:
            tracker_list = getattr(torrent, "tracker_list", None)
            tracker_url = tracker_list[0] if tracker_list else None
        if tracker_url:
            trackers.append(tracker_url)
        magnet_link = torrent.get("magnet_uri") if isinstance(torrent, dict) else getattr(torrent, "magnet_link", None)
        if magnet_link:
            trackers.extend(unquote(item) for item in parse_qs(urlparse(magnet_link).query).get("tr", []))
        tracker_mappings = {
            "chdbits.xyz": "ptchdbits.co",
            "agsvpt.trackers.work": "agsvpt.com",
            "tracker.cinefiles.info": "audiences.me",
        }
        for tracker in trackers:
            if not tracker:
                continue
            domain = next(
                (mapped for keyword, mapped in tracker_mappings.items() if keyword in tracker),
                StringUtils.get_url_domain(tracker),
            )
            last_domain = domain or last_domain
            site = SitesHelper().get_indexer(domain)
            if site:
                return site.get("id"), site.get("name")
        return 0, last_domain

    def _log_and_notify_error(self, message: str) -> None:
        """记录错误并写入系统消息中心"""
        logger.error(message)
        self.systemmessage.put(message, title="站点刷流")

    def __send_delete_message(self, torrent_task: dict, reason: str) -> None:
        """发送包含任务、站点、种子和原因的删种通知"""
        task = self._get_task_config()
        if not task or not task.notify:
            return
        text = (
            f"任务：{task.name}\n"
            f"站点：{torrent_task.get('site_name') or '未知'}\n"
            f"标题：{torrent_task.get('title') or '未知'}\n"
            f"原因：{reason}"
        )
        self.post_message(mtype=NotificationType.SiteMessage, title="【刷流任务种子删除】", text=text)

    @staticmethod
    def __build_add_message_text(torrent: Union[TorrentInfo, dict], task_name: str) -> str:
        """兼容候选对象和任务字典构建新增通知文本"""
        def read_value(key: str, default: Any = None) -> Any:
            """统一读取候选对象或字典字段"""
            return torrent.get(key, default) if isinstance(torrent, dict) else getattr(torrent, key, default)

        lines = [f"任务：{task_name}"]
        labels = {
            "site_name": "站点",
            "title": "标题",
            "description": "内容",
            "size": "大小",
            "pubdate": "发布时间",
            "seeders": "做种数",
            "volume_factor": "促销",
            "hit_and_run": "Hit&Run",
        }
        for key, label in labels.items():
            value = read_value(key)
            if key == "size" and value:
                value = StringUtils.str_filesize(value)
            if value not in (None, "", False):
                lines.append(f"{label}：{'是' if key == 'hit_and_run' else value}")
        return "\n".join(lines)

    def __send_add_message(self, torrent: Union[TorrentInfo, dict]) -> None:
        """发送当前任务新增刷流种子的通知"""
        task = self._get_task_config()
        if not task or not task.notify:
            return
        self.post_message(
            mtype=NotificationType.SiteMessage,
            title="【刷流任务种子下载】",
            text=self.__build_add_message_text(torrent, task.name),
        )

    def __send_message(self, title: str, text: str) -> None:
        """按当前任务通知开关发送通用站点消息"""
        task = self._get_task_config()
        if task and task.notify:
            self.post_message(mtype=NotificationType.SiteMessage, title=title, text=text)

    def __log_and_send_torrent_task_update_message(
        self,
        title: str,
        status: str,
        reason: str,
        torrent_tasks: List[dict],
    ) -> None:
        """记录并汇总发送标签同步导致的任务状态变更"""
        if not torrent_tasks:
            return
        task = self._get_task_config()
        first_title = torrent_tasks[0].get("title") or "未知种子"
        text = (
            f"任务：{task.name if task else '未知'}\n"
            f"内容：{first_title} 等 {len(torrent_tasks)} 个种子已{status}\n"
            f"原因：{reason}"
        )
        logger.info(f"{title}，{text}")
        self.__send_message(title, text)
