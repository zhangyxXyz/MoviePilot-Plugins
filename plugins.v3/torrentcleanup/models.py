"""清理任务及站点规则的配置合同。"""

import re
from pathlib import PurePosixPath
from typing import Literal
from urllib.parse import urlsplit

from apscheduler.triggers.cron import CronTrigger
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .policy import Rule


class SitePolicy(BaseModel):
    """站点身份映射及保种要求；未知要求不允许执行清理。"""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    site_id: int = Field(gt=0)
    tracker_hosts: list[str] = Field(default_factory=list, max_length=20)
    hr_mode: Literal["unknown", "none", "minimum", "managed"] = "unknown"
    hr_detection: Literal['marked', 'all'] = 'marked'
    hr_required_hours: float = Field(default=48, ge=1, le=8760)
    hr_buffer_hours: float = Field(default=24, ge=1, le=8760)
    hr_deadline_days: int = Field(default=14, ge=1, le=365)
    hr_seed_ratio: float = Field(default=0, ge=0, le=1000000)
    hr_ratio_basis: Literal['client', 'full_size'] = 'client'
    min_seed_hours: float = Field(default=168, ge=0, le=876000)
    verification: Literal["unsupported", "nexusphp", "mteam"] = "unsupported"
    api_url: str = Field(default='', max_length=2048)
    auto_discover: bool = True
    search_url_template: str = Field(default="", max_length=2048)
    detail_path: str = Field(default="/details.php", max_length=200)
    detail_id_param: str = Field(default="id", pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    check_interval_hours: float = Field(default=6, ge=1, le=168)
    request_gap_seconds: float = Field(default=2, ge=1, le=30)
    max_requests_per_hour: int = Field(default=20, ge=1, le=120)
    max_detail_candidates: int = Field(default=5, ge=1, le=10)
    detail_requests_per_hour: int = Field(default=100, ge=0, le=10000)
    search_requests_per_day: int = Field(default=1000, ge=0, le=100000)
    torrent_downloads_per_hour: int = Field(default=100, ge=0, le=10000)
    torrent_downloads_per_day: int = Field(default=1000, ge=0, le=100000)
    allow_torrent_verification: bool = False
    error_cache_minutes: float = Field(default=10, ge=1, le=1440)
    torrent_download_path: str = Field(default='/download.php?id={id}', max_length=2048)
    torrent_download_hosts: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_site_paths(self):
        """搜索模板限定站内相对路径，替换值只允许进入查询参数。"""
        import re
        from string import Formatter
        path = self.torrent_download_path
        if path:
            target = urlsplit(path)
            if (not path.startswith('/') or path.startswith('//') or target.netloc or target.scheme
                    or target.fragment or '\\' in path or '..' in target.path.split('/') or '{' in target.path):
                raise ValueError('种子下载模板必须为本站相对路径，占位符仅允许在查询参数中')
            if any(field is not None and (field != 'id' or fmt or conv) for _, field, fmt, conv in Formatter().parse(path)):
                raise ValueError('种子下载模板只支持 {id}')
        if self.api_url:
            parsed_api = urlsplit(self.api_url)
            if (parsed_api.scheme != 'https' or not parsed_api.hostname or parsed_api.username or parsed_api.password
                    or parsed_api.query or parsed_api.fragment or parsed_api.path.rstrip('/') not in ['', '/api']):
                raise ValueError('API 地址必须为 HTTPS 站点根地址或 /api 路径，不填写凭据')
        for value in [self.detail_path, self.search_url_template]:
            if not value:
                continue
            parsed = urlsplit(value)
            if (not value.startswith("/") or value.startswith("//") or parsed.netloc
                    or parsed.scheme or ".." in parsed.path.split("/") or "\\" in value):
                raise ValueError("请填写本站相对路径，例如 /torrents.php?search={hash}")
        if "?" in self.detail_path or "#" in self.detail_path or "{" in self.detail_path:
            raise ValueError("详情路径不能包含参数或占位符")
        if self.search_url_template:
            parsed = urlsplit(self.search_url_template)
            if "{" in parsed.path or parsed.fragment:
                raise ValueError("搜索占位符只能放在查询参数内")
            fields = list(Formatter().parse(self.search_url_template))
            if any(field is not None and (field not in {"hash", "name", "keyword"} or fmt or conv)
                   for _, field, fmt, conv in fields):
                raise ValueError("搜索模板只支持 {hash}、{name}、{keyword}")
            if not re.search(r"\{(?:hash|name|keyword)\}", parsed.query):
                raise ValueError("搜索模板至少需要一个搜索占位符")
        return self

    @field_validator("tracker_hosts", "torrent_download_hosts")
    @classmethod
    def validate_hosts(cls, values: list[str]) -> list[str]:
        """只接受精确主机名，不接受通配符、路径或认证信息。"""
        result = []
        for value in values:
            value = value.strip().lower().rstrip(".")
            if not value or any(c in value for c in "/:@* ?#") or "." not in value:
                raise ValueError("Tracker 域名仅填写主机名，例如 tracker.carpt.net")
            result.append(value)
        return sorted(set(result))


class CleanupTask(BaseModel):
    """独立任务配置；只有明确启用后才参与定时处理。"""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str = ""
    name: str = Field(min_length=1, max_length=100)
    enabled: bool = False
    downloader: str = Field(min_length=1, max_length=100)
    site_ids: list[int] = Field(default_factory=list, max_length=100)
    mode: Literal["retention", "invalid", "download_error", "conditions"] = "retention"
    states: list[str] = Field(default_factory=list, max_length=40)
    error_keywords: list[str] = Field(default_factory=list, max_length=30)
    completion: Literal['all', 'completed', 'incomplete'] = 'completed'
    require_healthy: bool = True
    filter_seed: bool = True
    filter_ratio: bool = True
    verify_invalid: bool = False
    observe_state: bool = False
    require_idle_download: bool = False
    filter_age: bool = False
    filter_progress: bool = False
    all_sites: bool = False
    categories: list[str] = Field(default_factory=list, max_length=100)
    only_moviepilot: bool = False
    max_upload_speed_kib: float | None = Field(default=None, ge=0)
    error_states: list[Literal["error", "missingFiles", "stalledDL", "metaDL", "forcedMetaDL"]] = Field(default_factory=lambda: ["error", "missingFiles"], min_length=1)
    error_min_age_hours: float = Field(default=24, ge=0, le=8760)
    error_observation_hours: float = Field(default=6, ge=0.25, le=8760)
    error_min_observations: int = Field(default=3, ge=2, le=100)
    error_gap_minutes: float = Field(default=15, ge=1, le=1440)
    error_max_progress: float = Field(default=99.9, ge=0, lt=100)
    error_protect_unknown_hr: bool = True
    hr_local_conditions: bool = False
    hr_tags: list[str] = Field(default_factory=list, max_length=100)
    hr_seed_hours: float = Field(default=168, ge=0, le=876000)
    hr_upload_gb: float = Field(default=0, ge=0, le=100000000)
    action: Literal["preview", "mark", "pause", "delete", "deletefile"] = "preview"
    cron: str = "0 */6 * * *"
    min_seed_hours: float = Field(default=168, ge=0, le=876000)
    min_ratio: float = Field(default=0, ge=0, le=1000000)
    min_size_gb: float = Field(default=0, ge=0)
    max_size_gb: float | None = Field(default=None, gt=0)
    path_prefix: str = Field(default="", max_length=1024)
    include_tags: list[str] = Field(default_factory=list, max_length=100)
    protect_tags: list[str] = Field(default_factory=lambda: ["H&R", "保留", "勿删"], max_length=100)
    observation_hours: float = Field(default=48, ge=1, le=8760)
    min_observations: int = Field(default=3, ge=2, le=100)
    observation_gap_hours: float = Field(default=6, ge=1, le=720)
    max_count: int = Field(default=10, ge=1, le=100)
    max_gb: float = Field(default=100, gt=0, le=100000)
    notify: bool = False

    @field_validator('hr_tags', 'protect_tags', 'include_tags', mode='before')
    @classmethod
    def normalize_tags(cls, values):
        values = values if isinstance(values, list) else [values]
        return sorted({tag.strip() for value in values for tag in re.split(r'[,，\n]', str(value or '')) if tag.strip()})

    @field_validator("cron")
    @classmethod
    def validate_cron(cls, value: str) -> str:
        """保存前验证五段 Cron，防止加载时破坏宿主调度。"""
        CronTrigger.from_crontab(value)
        return value

    @model_validator(mode="after")
    def validate_ranges(self):
        """拒绝空标签、无效站点和互相矛盾的体积范围。"""
        self.site_ids = sorted(set(self.site_ids))
        if self.all_sites and self.mode not in {'download_error', 'conditions'}:
            raise ValueError('当前条件不允许不限站点')
        if self.verify_invalid and self.all_sites:
            raise ValueError('站点失效复核需要明确选择作用站点')
        allowed = {'downloading','stalleddl','uploading','stalledup','error','pauseddl','pausedup','stoppeddl','stoppedup','missingfiles','checkingdl','checkingup','checkingresumedata','forceddl','queueddl','forcedup','queuedup','allocating','metadl','forcedmetadl','moving','unknown','0','1','2','3','4','5','6'}
        self.states = sorted(set(v.strip() for v in self.states if v.strip()))
        if any(v.lower() not in allowed for v in self.states):
            raise ValueError('任务状态不在下载器状态字典内')
        self.error_keywords = sorted(set(v.strip() for v in self.error_keywords if v.strip()))
        if any(len(v) > 200 for v in self.error_keywords):
            raise ValueError('错误关键词最长 200 字符')
        if self.observe_state and not self.states and not self.error_keywords:
            raise ValueError('持续观察需要至少选择一个状态或错误关键词')
        if not self.site_ids and not self.all_sites:
            raise ValueError('请选择站点，或在下载错误策略中明确选择不限站点')
        self.categories = sorted(set(v.strip() for v in self.categories if v.strip()))
        self.error_states = sorted(set(self.error_states))
        if any(v <= 0 for v in self.site_ids):
            raise ValueError("站点 ID 无效")
        if self.max_size_gb is not None and self.max_size_gb < self.min_size_gb:
            raise ValueError("体积上限不能小于下限")
        self.include_tags = sorted({v.strip() for v in self.include_tags if v.strip()})
        self.protect_tags = sorted({v.strip() for v in self.protect_tags if v.strip()})
        if self.hr_local_conditions and (self.mode != 'conditions' or not (self.hr_seed_hours > 0 or self.hr_upload_gb > 0)):
            raise ValueError('本地 H&R 条件仅用于按勾选条件筛选，且至少启用时间或上传量一项')
        if self.path_prefix and (not self.path_prefix.startswith("/") or ".." in self.path_prefix.split("/")):
            raise ValueError("目录范围必须为下载器中的绝对路径")
        return self

    def rule(self) -> Rule:
        """将接口配置转换为无依赖策略模型。"""
        return Rule(self.id, self.downloader, frozenset(self.site_ids), self.mode,
                    self.action, self.min_seed_hours, self.min_ratio,
                    frozenset(self.include_tags), frozenset(self.protect_tags),
                    self.observation_hours, self.min_observations,
                    self.observation_gap_hours, self.max_count, int(self.max_gb * 1024**3), self.all_sites)


def _directory(path):
    """目录映射只接受明确的绝对目录。"""
    value = PurePosixPath(path)
    if (not value.is_absolute() or len(value.parts) < 2 or '..' in value.parts
            or '\\' in path or '\x00' in path or path.startswith('//')):
        raise ValueError('请填写完整的绝对目录，不能映射整个根目录')
    return str(value)


class ReviewMapping(BaseModel):
    """同一下载器允许配置多对映射，按最长目录前缀匹配。"""

    model_config = ConfigDict(extra='forbid')
    downloader: str = Field(min_length=1, max_length=100)
    source: str = Field(max_length=1024)
    target: str = Field(max_length=1024)
    temporary: str = Field(default='', max_length=1024)

    @field_validator('source', 'target')
    @classmethod
    def directory(cls, value):
        return _directory(value)

    @field_validator('temporary')
    @classmethod
    def temporary_directory(cls, value):
        return _directory(value) if value else ''


class ReviewSettings(BaseModel):
    """只读巡检与旧版回收各自调度，任何写动作均需单独授权。"""

    model_config = ConfigDict(extra='forbid')
    downloaders: list[str] = Field(default_factory=list, max_length=30)
    mappings: list[ReviewMapping] = Field(default_factory=list, max_length=100)
    all_sites: bool = False
    site_ids: list[int] = Field(default_factory=list, max_length=100)
    use_hr: bool = False
    patrol_enabled: bool = False
    patrol_cron: str = '15 7,19 * * *'
    patrol_notify: bool = False
    pause_minutes: int = Field(default=30, ge=1, le=10080)
    duplicate_downloader: str = Field(default='', max_length=100)
    duplicate_auto: bool = Field(default=False, strict=True)
    duplicate_limit: int = Field(default=5, ge=1, le=20, strict=True)
    duplicate_max_age_minutes: int = Field(default=120, ge=5, le=360, strict=True)
    orphan_downloader: str = Field(default='', max_length=100)
    orphan_roots: list[str] = Field(default_factory=list, max_length=30)
    orphan_min_retention_hours: int = Field(default=48, ge=0, le=87600, strict=True)
    orphan_hours: int = Field(default=48, ge=1, le=8760)
    orphan_limit: int = Field(default=5, ge=1, le=20)
    orphan_auto: bool = Field(default=False, strict=True)
    orphan_legacy: bool = Field(default=False, strict=True)
    orphan_legacy_hashes: list[str] = Field(default_factory=list, max_length=200)
    orphan_verified_sites: list[int] = Field(default_factory=list, max_length=100)
    archive_enabled: bool = False
    archive_cron: str = '35 * * * *'
    archive_target: str = Field(default='', max_length=100)
    archive_roots: list[str] = Field(default_factory=list, max_length=30)
    retire_library: bool = False
    library_roots: list[str] = Field(default_factory=list, max_length=30)
    grace_hours: int = Field(default=24, ge=24, le=8760)
    retire_task: bool = False
    reclaim_files: bool = False
    archive_notify: bool = False

    unregistered_enabled: bool = False
    unregistered_auto: bool = False
    unregistered_notify: bool = True
    unregistered_sites: list[int] = Field(default_factory=list, max_length=100)
    unregistered_cron: str = '45 */6 * * *'
    unregistered_hours: float = Field(default=6, ge=1, le=720, allow_inf_nan=False)
    unregistered_limit: int = Field(default=3, ge=1, le=20)

    @field_validator('archive_cron', 'patrol_cron', 'unregistered_cron')
    @classmethod
    def schedule(cls, value):
        CronTrigger.from_crontab(value)
        return value

    @model_validator(mode='after')
    def validate_scope(self):
        self.downloaders = list(dict.fromkeys(s.strip() for s in self.downloaders if s.strip()))
        self.site_ids = sorted(set(self.site_ids))
        if any(sid <= 0 for sid in self.site_ids):
            raise ValueError('请选择有效站点')
        self.unregistered_sites = sorted(set(self.unregistered_sites))
        if any(s <= 0 for s in self.unregistered_sites):
            raise ValueError('失效退种需明确指定站点')
        if self.unregistered_enabled and (not self.unregistered_sites or
                not self.all_sites and not set(self.unregistered_sites).issubset(self.site_ids)):
            raise ValueError('请选择核对范围内的失效退种站点')
        if (self.patrol_enabled or self.archive_enabled or self.unregistered_enabled) and not self.downloaders:
            raise ValueError('定时检查前请选择下载器')
        sources = {(m.downloader, m.source) for m in self.mappings}
        if len(sources) != len(self.mappings):
            raise ValueError('同一下载器的映射来源不能重复')
        if self.archive_enabled and self.archive_target not in self.downloaders:
            raise ValueError('归档端必须在核对范围内')
        self.archive_roots = sorted({_directory(p) for p in self.archive_roots})
        self.library_roots = sorted({_directory(p) for p in self.library_roots})
        if self.retire_library and (not self.retire_task or not self.archive_roots or not self.library_roots):
            raise ValueError('需要允许退出旧任务，并分别指定下载目录和媒体库目录')
        if self.duplicate_downloader and (
                self.duplicate_downloader not in self.downloaders or self.archive_target not in self.downloaders
                or self.duplicate_downloader == self.archive_target or not self.use_hr):
            raise ValueError('重复辅种交接须在巡检范围内选择不同的来源和归档端，并启用 H&R 助手')
        if self.duplicate_auto and not (self.duplicate_downloader and self.patrol_enabled
                                        and (self.all_sites or self.site_ids)):
            raise ValueError('自动交接重复辅种须开启定时巡检并选择来源、归档端和站点范围')
        self.orphan_roots = sorted({_directory(p) for p in self.orphan_roots})
        if self.orphan_downloader and (self.orphan_downloader not in self.downloaders
                                       or self.orphan_downloader == self.archive_target):
            raise ValueError('遗留辅种只能选择巡检范围内的非归档下载器')
        self.orphan_legacy_hashes = sorted({h.strip().lower() for h in self.orphan_legacy_hashes})
        if any(not re.fullmatch(r'[a-f0-9]{40}(?:[a-f0-9]{24})?', h) for h in self.orphan_legacy_hashes):
            raise ValueError('历史辅种须填写完整的种子哈希')
        self.orphan_verified_sites = sorted(set(self.orphan_verified_sites))
        if (any(i <= 0 for i in self.orphan_verified_sites)
                or not self.all_sites and not set(self.orphan_verified_sites).issubset(self.site_ids)):
            raise ValueError('请选择共用范围内的核验站点')
        if self.orphan_legacy and not self.orphan_legacy_hashes:
            raise ValueError('请指定允许核验的历史辅种哈希')
        if (self.orphan_legacy or self.orphan_verified_sites) and not (self.orphan_downloader and self.use_hr):
            raise ValueError('历史辅种与核验站点需要指定下载器并启用 H&R 助手')
        if self.orphan_auto and not (self.orphan_downloader and self.orphan_roots
                                     and self.use_hr and self.patrol_enabled and (self.all_sites or self.site_ids)):
            raise ValueError('自动回收遗留辅种须启用定时巡检与 H&R 助手，并指定下载器、站点范围及目录')
        for root in self.orphan_roots:
            if any(PurePosixPath(root).is_relative_to(d) or PurePosixPath(d).is_relative_to(root)
                   for d in self.archive_roots + self.library_roots):
                raise ValueError('遗留辅种目录不得与归档或媒体库目录重合或嵌套')
        for root in self.library_roots:
            if any(PurePosixPath(root).is_relative_to(d) or PurePosixPath(d).is_relative_to(root) for d in self.archive_roots):
                raise ValueError('媒体库目录和下载目录不能重合或嵌套')
        if self.reclaim_files and (not self.retire_task or not self.archive_roots):
            raise ValueError('回收文件需要先允许退出旧任务，并限定旧文件所在的下载目录')
        return self


class SettingsPayload(BaseModel):
    """全局运行开关与站点级规则。"""

    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    show_sidebar: bool = True
    show_preview: bool = True
    review: ReviewSettings = Field(default_factory=ReviewSettings)
    hr_enabled: bool = False
    hr_downloaders: list[str] = Field(default_factory=list, max_length=30)
    hr_check_minutes: int = Field(default=15, ge=5, le=120)
    hr_auto_release: bool = False
    sites: list[SitePolicy] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_unique(self):
        """拒绝重复站点和可能使任务归属不确定的域名映射。"""
        ids = [v.site_id for v in self.sites]
        hosts = [h for v in self.sites for h in v.tracker_hosts]
        eligible = {s.site_id for s in self.sites if s.verification == 'nexusphp' and s.tracker_hosts}
        if self.review.unregistered_enabled and not set(self.review.unregistered_sites) <= eligible:
            raise ValueError('失效退种只支持已配置完整 Tracker 域名的 NexusPHP 站点')
        if len(ids) != len(set(ids)) or len(hosts) != len(set(hosts)):
            raise ValueError("站点和 Tracker 域名不能重复配置")
        return self


class RunPayload(BaseModel):
    """手动执行必须引用尚未过期的预览。"""

    plan_id: str = Field(min_length=1, max_length=64)


class TaskOrderPayload(BaseModel):
    """提交全部任务的稳定 ID 顺序，服务端校验并发变化。"""

    model_config = ConfigDict(extra='forbid')
    ids: list[str] = Field(max_length=100)


class HRGuardPayload(BaseModel):
    """供刷流在执行删除前查询实时保护结果。"""
    downloader: str
    hashes: list[str] = Field(max_length=10000)


class HRResolvePayload(BaseModel):
    """用户明确确认单个托管任务的 H&R 属性。"""
    downloader: str
    hash: str = Field(pattern=r'^[0-9a-fA-F]{40}$')
    is_hr: bool


class BindPayload(BaseModel):
    """显式建立站点详情与种子 Hash 的可验证关联。"""

    downloader: str
    hash: str = Field(pattern=r"^[0-9a-fA-F]{40}$")
    site_id: int = Field(gt=0)
    url: str = Field(default="", max_length=2048)

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        """拒绝非 HTTP 地址和 URL 中嵌入的认证信息。"""
        parsed = urlsplit(value)
        if not value.strip():
            return ""
        if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
            raise ValueError("请输入站点详情页地址")
        return value
