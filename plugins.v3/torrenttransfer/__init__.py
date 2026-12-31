import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event, RLock
from typing import Any, List, Dict, Tuple, Optional, Union

import pytz
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from bencode import bdecode, bencode
from qbittorrentapi import TorrentDictionary

from app.sdk.config import settings
from app.sdk.services import DownloaderHelper
from app.sdk.logging import logger
from app.modules.qbittorrent import Qbittorrent
from app.modules.transmission import Transmission
from app.sdk.plugin import _PluginBase
from app.schemas import ServiceInfo
from app.schemas.types import MessageType as NotificationType
from app.sdk.utilities import StringUtils


class TorrentTransfer(_PluginBase):
    # 插件名称
    plugin_name = "自动转移做种"
    # 插件描述
    plugin_desc = "定期转移下载器中的做种任务到另一个下载器。"
    # 插件图标
    plugin_icon = "seed.png"
    # 插件版本
    plugin_version = "3.1.6"
    # 插件作者
    plugin_author = "seiun, jxxghp"
    # 作者主页
    author_url = "https://github.com/zhangyxXyz/MoviePilot-Plugins"
    # 插件配置项ID前缀
    plugin_config_prefix = "torrenttransfer_"
    # 加载顺序
    plugin_order = 18
    # 可使用的用户级别
    auth_level = 2

    # 私有属性
    _scheduler = None

    # 开关
    _enabled = False
    _cron = None
    _onlyonce = False
    _fromdownloader = None
    _todownloader = None
    _frompath = None
    _topath = None
    _notify = False
    _nolabels = None
    _includelabels = None
    _includecategory = None
    _nopaths = None
    _deletesource = False
    _deleteduplicate = False
    _fromtorrentpath = None
    _autostart = False
    _skipverify = False
    _transferemptylabel = False
    _add_torrent_tags = None
    _remainoldcat = False
    _remainoldtag = False
    _preserve_tag_names = ""
    # 退出事件
    _event = None
    _preview_only = True
    _require_hr = False
    _local_root = ""
    _incomplete_mapping = ""
    _exempt_tags = "免考"
    _announce_timeout = 600
    _batch_size = 1
    _added_after = 0
    _scope = frozenset()
    _historical_hashes = frozenset()
    _history_pending = frozenset()
    _filter = ""
    _lock = RLock()
    _last_scan = ""
    _pending = None
    _discover = True
    # 任务标签
    _torrent_tags = []

    def init_plugin(self, config: dict = None):
        # 先停止旧配置的校验任务，避免使用新下载器处理上一轮的选集。
        self.stop_service()
        self._lock = RLock()
        self._event = Event()
        self._pending = set()
        self._path_repairs = {}
        self._discover = True
        self._duplicates = {}
        self._history_pending = set()
        self._results = {}
        self._last_summary = {}
        self._last_scan = ""

        # 原配置没有新开关时先预览，旧的删除权限不会在升级时自行生效。
        config = config or {}
        self._preview_only = config.get("preview_only") is not False
        self._local_root = (config.get("local_root") or "").strip()
        self._incomplete_mapping = (config.get("incomplete_mapping") or "").strip()
        self._require_hr = config.get("require_hr") is True
        self._exempt_tags = config.get("exempt_tags", "免考")
        self._filter = (config.get("filter") or "").strip().lower()
        try:
            stamp=(config.get("added_after") or "").strip()
            cutoff=datetime.fromisoformat(stamp) if stamp else None
            self._added_after=int(cutoff.timestamp()) if cutoff and cutoff.tzinfo else (-1 if stamp else 0)
        except (ValueError,TypeError,AttributeError):
            self._added_after=-1
        self._scope = frozenset(self.__split_tag_names(
            (config.get("include_hashes") or "").replace("\n", ",").lower()))
        self._historical_hashes = frozenset(self.__split_tag_names(
            (config.get("historical_hashes") or "").replace("\n", ",").lower()))
        self._batch_size = self.__bounded(config.get("batch_size", 1), 1, 50)
        self._announce_timeout = self.__bounded(config.get("announce_timeout", 600), 30, 86400)
        check_once = config.get("check_once") is True
        if config:
            self._enabled = config.get("enabled") is True
            self._onlyonce = config.get("onlyonce") is True
            self._cron = config.get("cron")
            self._notify = config.get("notify") is True
            self._nolabels = config.get("nolabels")
            self._includelabels = config.get("includelabels", "已整理")
            self._includecategory = config.get("includecategory")
            self._frompath = config.get("frompath")
            self._topath = config.get("topath")
            self._fromdownloader = config.get("fromdownloader")
            self._todownloader = config.get("todownloader")
            self._deletesource = config.get("deletesource") is True
            self._deleteduplicate = config.get("deleteduplicate") is True
            self._fromtorrentpath = config.get("fromtorrentpath")
            self._nopaths = config.get("nopaths")
            self._autostart = config.get("autostart") is True
            self._skipverify = config.get("skipverify") is True
            self._transferemptylabel = config.get("transferemptylabel")
            self._add_torrent_tags = config.get("add_torrent_tags") or ""
            self._torrent_tags = self.__split_tag_names(self._add_torrent_tags)
            self._remainoldcat = config.get("remainoldcat")
            self._remainoldtag = config.get("remainoldtag")
            self._preserve_tag_names = config.get("preserve_tag_names") or ""

        # 启动定时任务 & 立即运行一次
        if self.get_state() or self._onlyonce or check_once:
            if not self.__validate_config():
                self._enabled = False
                self._onlyonce = False
                config["enabled"] = self._enabled
                config["check_once"] = False
                config["onlyonce"] = self._onlyonce
                self.update_config(config=config)
                return

            # 定时服务
            self._scheduler = BackgroundScheduler(timezone=settings.TZ)

            # 手动只读检查永不接管既有任务。恢复只在明确启用或执行交接时开放。
            if not self._preview_only and (self.get_state() or (self._onlyonce and not check_once)):
                self._scheduler.add_job(self.check_recheck, 'interval', seconds=30)

            if self._onlyonce or check_once:
                config["check_once"] = False
                self._scheduler.add_job(self.preview if check_once else self.transfer, 'date',
                                        run_date=datetime.now(tz=pytz.timezone(settings.TZ)) + timedelta(
                                            seconds=3))
                self._onlyonce = False
                config["onlyonce"] = self._onlyonce
                self.update_config(config=config)
            # 启动服务
            if self._scheduler.get_jobs():
                self._scheduler.start()

    @staticmethod
    def service_info(name: str) -> Optional[ServiceInfo]:
        """
        服务信息
        """
        if not name:
            logger.warning("尚未配置下载器，请检查配置")
            return None

        service = DownloaderHelper().get_service(name)
        if not service or not service.instance:
            logger.warning(f"获取下载器 {name} 实例失败，请检查配置")
            return None

        if service.instance.is_inactive():
            logger.warning(f"下载器 {name} 未连接，请检查配置")
            return None

        return service

    def get_state(self):
        return True if self._enabled \
                       and self._cron \
                       and self._fromdownloader \
                       and self._todownloader \
                       and self._fromtorrentpath else False

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        pass

    def get_api(self) -> List[Dict[str, Any]]:
        pass

    def get_service(self) -> List[Dict[str, Any]]:
        """
        注册插件公共服务
        [{
            "id": "服务ID",
            "name": "服务名称",
            "trigger": "触发器：cron/interval/date/CronTrigger.from_crontab()",
            "func": self.xxx,
            "kwargs": {} # 定时器参数
        }]
        """
        if self.get_state():
            return [
                {
                    "id": "TorrentTransfer",
                    "name": "转移做种服务",
                    "trigger": CronTrigger.from_crontab(self._cron),
                    "func": self.transfer,
                    "kwargs": {}
                }
            ]
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """
        拼装插件配置页面，需要返回两块数据：1、页面配置；2、数据结构
        """
        downloader_options = [{"title": config.name, "value": config.name}
                              for config in DownloaderHelper().get_configs().values()]
        return [
            {
                'component': 'VForm',
                'content': [
                    {
                        'component': 'VAlert',
                        'props': {'type': 'info', 'variant': 'tonal'},
                        'text': 'qB → TR 会在校验与上报通过后交接。只读检查不暂停、不启动、不移除。'
                                '单独使用时需要明确免考标签，选择助手联动后要求有效考核结论。'
                                '保存后可在详情查看各任务原因。保留、勿删、勿转移始终保护。'
                                '其他方向只暂停添加，需人工交接。',
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {'component': 'VCol', 'props': {'cols': 12, 'md': 4},
                             'content': [{'component': component, 'props': {'model': key, 'label': label}}]}
                            for component, key, label in [
                                ('VSwitch', 'preview_only', '只预览（不操作下载器）'),
                                ('VSwitch', 'check_once', '立即检查一次（只读）'),
                                ('VSwitch', 'require_hr', '必须有 H&R 助手放行'),
                                ('VTextField', 'exempt_tags', '独立使用时确认免考的标签'),
                                ('VTextField', 'local_root', 'MP 本地源根目录（留空同源）'),
                                ('VTextField', 'incomplete_mapping', '空格原名校验用临时目录（TR 绝对路径=MP 绝对路径）'),
                                ('VTextField', 'announce_timeout', '上报等待秒数（30–86400）'),
                                ('VTextField', 'batch_size', '每批最多交接（1–50）'),
                                ('VTextField', 'filter', '详情筛选（名称、哈希、原因，仅影响显示）'),
                                ('VTextField', 'added_after', '仅交接此后添加的任务（带时区，例如 2026-12-30T08:00:00+08:00，留空不限）'),
                                ('VTextField', 'include_hashes', '仅处理这些完整哈希（逗号分隔，留空不限）'),
                            ]
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 3
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'enabled',
                                            'label': '启用插件',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 3
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'notify',
                                            'label': '发送通知',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 3
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'transferemptylabel',
                                            'label': '转移无标签种子',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 3
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'onlyonce',
                                            'label': '按当前模式执行一次',
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 4
                                },
                                'content': [
                                    {
                                        'component': 'VCronField',
                                        'props': {
                                            'model': 'cron',
                                            'label': '执行周期',
                                            'placeholder': '0 0 0 ? *'
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 4
                                },
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'add_torrent_tags',
                                            'label': '添加种子标签',
                                            'placeholder': '已整理,转移做种'
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 4
                                },
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'includecategory',
                                            'label': '转移种子分类',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 6
                                },
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'nolabels',
                                            'label': '不转移种子标签',
                                        }
                                    }
                                ]
                            }, {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 6
                                },
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'includelabels',
                                            'label': '转移种子标签',
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12
                                },
                                'content': [
                                    {
                                        'component': 'VSelect',
                                        'props': {
                                            'model': 'fromdownloader',
                                            'label': '源下载器',
                                            'items': downloader_options
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 6
                                },
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'fromtorrentpath',
                                            'label': '源下载器种子文件路径',
                                            'placeholder': 'BT_backup、torrents'
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 6
                                },
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'frompath',
                                            'label': '源数据文件根路径',
                                            'placeholder': '根路径，留空不进行路径转换'
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12
                                },
                                'content': [
                                    {
                                        'component': 'VSelect',
                                        'props': {
                                            'model': 'todownloader',
                                            'label': '目的下载器',
                                            'items': downloader_options
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12
                                },
                                'content': [
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'topath',
                                            'label': '目的数据文件根路径',
                                            'placeholder': '根路径，留空不进行路径转换'
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12
                                },
                                'content': [
                                    {
                                        'component': 'VTextarea',
                                        'props': {
                                            'model': 'nopaths',
                                            'label': '不转移数据文件目录',
                                            'rows': 3,
                                            'placeholder': '每一行一个目录'
                                        }
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 3
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'autostart',
                                            'label': '校验完成后自动开始',
                                        }
                                    }
                                ]
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 3},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {
                                            "model": "skipverify",
                                            "label": "跳过校验(仅QB有效)",
                                        },
                                    }
                                ],
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 3
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'deletesource',
                                            'label': '成功上报后只移除源任务',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 3
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'deleteduplicate',
                                            'label': '允许核实后去重（需同时允许移除源任务）',
                                            'hint': '与新建共用批次名额。仅在源端空闲、两端保护允许且归档端成功上报后移除源任务，保留文件。',
                                            'persistent-hint': True,
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {'cols': 12},
                                'content': [
                                    {
                                        'component': 'VTextarea',
                                        'props': {
                                            'model': 'historical_hashes',
                                            'label': '历史重复交接（完整哈希，逗号或换行分隔，留空关闭）',
                                            'rows': 2,
                                            'hint': '只处理添加时间起点及以前、两端已有的任务。代替源端包含标签，'
                                                    '独立于普通去重开关。需允许移除源任务和 H&R 助手双端放行。'
                                                    '明确重复上报时会暂停空闲源等待归档上报，失败恢复。'
                                                    '请等交接结束后再移出名单。',
                                            'persistent-hint': True,
                                        }
                                    },
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'remainoldcat',
                                            'label': '保留原分类',
                                            'hide-details': True,
                                        }
                                    },
                                    {
                                        'component': 'div',
                                        'props': {'class': 'text-caption text-medium-emphasis mt-1'},
                                        'text': '转入 Transmission 时，将原分类转换为“分类/原分类”标签。',
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {'cols': 12},
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'remainoldtag',
                                            'label': '保留原标签',
                                            'hide-details': True,
                                        }
                                    },
                                    {
                                        'component': 'VTextField',
                                        'props': {
                                            'model': 'preserve_tag_names',
                                            'label': '仅保留这些原标签',
                                            'class': 'mt-3',
                                            'placeholder': 'H&R,保留,勿删',
                                            'hint': '开启保留原标签后生效，留空保留全部。多个标签用逗号分隔，按名称精确匹配，不影响分类标签和转移后新增标签。',
                                            'persistent-hint': True,
                                        }
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ], {
            "enabled": False,
            "preview_only": True,
            "check_once": False,
            "require_hr": False,
            "exempt_tags": "免考",
            "local_root": "",
            "incomplete_mapping": "",
            "announce_timeout": 600,
            "batch_size": 1,
            "filter": "",
            "include_hashes": "",
            "historical_hashes": "",
            "added_after": "",
            "notify": False,
            "onlyonce": False,
            "cron": "",
            "nolabels": "",
            "includelabels": "已整理",
            "includecategory": "",
            "frompath": "",
            "topath": "",
            "fromdownloader": "",
            "todownloader": "",
            "deletesource": False,
            "deleteduplicate": False,
            "fromtorrentpath": "",
            "nopaths": "",
            "autostart": True,
            "skipverify": False,
            "transferemptylabel": False,
            "add_torrent_tags": "已整理,转移做种",
            "remainoldcat": False,
            "remainoldtag": False,
            "preserve_tag_names": ""
        }

    def get_page(self) -> List[dict]:
        rows = [row for row in list(getattr(self, "_results", {}).values())
                if self._filter in " ".join(row.values()).lower()]
        summary = "只预览" if self._preview_only else "已允许执行"
        return [
            {"component": "VAlert", "props": {"type": "info", "variant": "tonal"},
             "text": f"{self._fromdownloader or '未选源端'} → {self._todownloader or '未选目标'} · "
                     f"{summary} · {self._last_scan or '尚未检查'} · 显示 {len(rows)} 条。"
                     "详情只在本次运行中保留。交接进度按下载器标签恢复。"},
            {"component": "VDataTable", "props": {
                "headers": [{"title": "名称", "key": "name"}, {"title": "哈希", "key": "hash"},
                            {"title": "处理情况", "key": "reason"}],
                "items": rows, "items-per-page": 20, "density": "compact", "item-value": "hash"}},
        ]

    @staticmethod
    def __bounded(value, minimum, maximum):
        try:
            number = int(str(value))
            return number if minimum <= number <= maximum else 0
        except (TypeError, ValueError):
            return 0

    def __validate_config(self) -> bool:
        """
        校验配置
        """
        if self._added_after < 0:
            self.systemmessage.put("新增任务起点必须是带时区的时间", title="自动转移做种")
            return False
        if any(not re.fullmatch("[a-f0-9]{40}", tid) for tid in self._scope | self._historical_hashes):
            self.systemmessage.put("试运行和历史交接范围需完整的 40 位种子哈希", title="自动转移做种")
            return False
        if not (self._fromdownloader and self._todownloader and self._fromtorrentpath
                and self._batch_size and self._announce_timeout):
            self.systemmessage.put("请配置两端下载器、种子目录和有效的批次及超时值", title="自动转移做种")
            return False
        if self._fromtorrentpath and not Path(self._fromtorrentpath).exists():
            logger.error(f"源下载器种子文件保存路径不存在：{self._fromtorrentpath}")
            self.systemmessage.put(f"源下载器种子文件保存路径不存在：{self._fromtorrentpath}", title="自动转移做种")
            return False
        if self._fromdownloader == self._todownloader:
            logger.error(f"源下载器和目的下载器不能相同")
            self.systemmessage.put(f"源下载器和目的下载器不能相同", title="自动转移做种")
            return False
        return True

    @staticmethod
    def __split_tag_names(value: str) -> List[str]:
        """解析配置中的标签名称，兼容中文逗号并保持顺序。"""
        return list(dict.fromkeys(
            name.strip() for name in (value or "").replace("，", ",").split(",") if name.strip()
        ))

    def source_labels(self, torrent: Any, source_type: str) -> List[str]:
        """添加任务和核对标签来源使用同一份筛选规则。"""
        if not self._remainoldtag:
            return []
        allowed = set(self.__split_tag_names(self._preserve_tag_names))
        return [label for label in self.__get_label(torrent, source_type)
                if label and (not allowed or label in allowed)]

    def __transfer_labels(self, torrent: Any, source_type: str, category_label: bool) -> List[str]:
        """筛选原标签后合并转移标签；TR 的分类映射独立于原标签开关。"""
        labels = self.source_labels(torrent, source_type)
        labels.extend(self._torrent_tags)
        if category_label and self._remainoldcat:
            category = self.__get_category(torrent, source_type)
            if category:
                labels.append(f"分类/{category}")
        return list(dict.fromkeys(label.strip() for label in labels if label and label.strip()))

    def __download(self, service: ServiceInfo, content: bytes,
                   save_path: str, torrent: TorrentDictionary,
                   unwanted: Optional[List[int]] = None, markers=None) -> Optional[str]:
        """
        添加下载任务
        """
        if not service or not service.instance:
            return
        downloader = service.instance
        from_service = self.service_info(self._fromdownloader)
        downloader_helper = DownloaderHelper()
        if downloader_helper.is_downloader("qbittorrent", service=service):
            # 生成随机Tag
            tag = StringUtils.generate_random_str(10)
            new_tag = self.__transfer_labels(torrent, from_service.type, category_label=False)
            new_tag.append(tag)
            if self._remainoldcat:
                # 获取种子分类
                torrent_category = self.__get_category(torrent, from_service.type)
            else:
                torrent_category = None
            state = downloader.add_torrent(content=content,
                                           download_dir=save_path,
                                           is_paused=True,
                                           tag=new_tag,
                                           category=torrent_category,
                                           is_skip_checking=self._skipverify)
            if not state:
                return None
            else:
                # 获取种子Hash
                torrent_hash = downloader.get_torrent_id_by_tag(tags=tag)
                if not torrent_hash:
                    logger.error(f"{downloader} 下载任务添加成功，但获取任务信息失败！")
                    return None
            return torrent_hash
        elif downloader_helper.is_downloader("transmission", service=service):
            # 添加任务
            new_tag = self.__transfer_labels(torrent, from_service.type, category_label=True)
            if markers:
                new_tag = list(dict.fromkeys(new_tag + markers))
            if unwanted:
                # MoviePilot 包装层没有暴露此参数。创建时一次性传入，避免覆盖并发添加的同哈希任务。
                added = downloader.trc.add_torrent(torrent=content, download_dir=save_path,
                                                   paused=True, labels=new_tag, files_unwanted=unwanted)
            else:
                added = downloader.add_torrent(content=content, download_dir=save_path,
                                               is_paused=True, labels=new_tag)
            return self.__get_hash(added, "transmission") if added else None

        logger.error(f"不支持的下载器类型")
        return None

    def record_handoff(self, source, target, torrent_hash, download_id, *,
                       created_target, source_added_at, target_added_at):
        """区分本次新建与同哈希去重，避免把已有目标的手动标签当成转移所得。"""
        self.save_data(key=f"{source.name}-{torrent_hash}",
                       value={
                           "to_download": target.name,
                           "to_download_id": download_id,
                           "created_target": created_target,
                           "source_added_at": source_added_at,
                           "target_added_at": target_added_at,
                           "delete_source": self._deletesource,
                           "delete_duplicate": self._deleteduplicate,
                       })

    def add_paused(self, *args):
        return self.__download(*args)

    def note(self, tid, name, reason):
        self._results[tid] = {"hash": tid, "name": name, "reason": reason}

    def preview(self):
        self.__scan(preview=True)

    def transfer(self):
        self.__scan(preview=self._preview_only)

    def check_recheck(self):
        if self._preview_only or (not self._discover and not self._pending and not self._history_pending):
            return
        self.__scan(preview=False, resume=True)

    def __scan(self, preview, resume=False):
        from .handoff import Handoff, SelectionError

        if not self._lock.acquire(blocking=False):
            return
        try:
            if self._event.is_set() or not self.__validate_config():
                return
            if self._pending is None:
                self._pending, self._duplicates = set(), {}
                self._history_pending = set()
                self._results, self._last_summary = {}, {}
            source = self.service_info(self._fromdownloader)
            target = self.service_info(self._todownloader)
            if (not source or not target or source.name != self._fromdownloader
                    or target.name != self._todownloader):
                raise SelectionError("下载器未连接或名称不匹配，未执行新动作")
            self._results.pop("", None)
            if source.type == "qbittorrent" and target.type == "transmission":
                Handoff(self, source, target, preview).scan(resume)
            elif preview:
                self._results.clear()
                self.note("", "", "当前方向仅支持原有暂停添加流程，未操作下载器")
            elif resume:
                self._discover = False
            else:
                self.__legacy_transfer()
        except Exception as err:
            reason = str(err) if isinstance(err, SelectionError) else type(err).__name__
            if self._pending is not None:
                self.note("", "", f"本轮暂缓，等待复查（{reason}）")
        else:
            self._last_scan = ("预览 " if preview else "检查 ") + datetime.now().strftime("%m-%d %H:%M:%S")
        finally:
            self._lock.release()
        if self._notify and not preview and self._pending is not None:
            changes = {tid: item["reason"] for tid, item in self._results.copy().items()}
            if changes != self._last_summary:
                count = sum(self._last_summary.get(k) != v for k, v in changes.items())
                self._last_summary = changes
                if count:
                    self.post_message(mtype=NotificationType.SiteMessage, title="【转移做种状态变化】",
                                      text=f"{count} 条状态变化，请在插件详情查看。")

    def __legacy_transfer(self):
        """其它下载器方向仅沿用原生添加流程，不通过这条路径处理 qB → TR。"""
        from_service = self.service_info(self._fromdownloader)
        from_downloader: Optional[Union[Qbittorrent, Transmission]] = from_service.instance if from_service else None
        to_service = self.service_info(self._todownloader)
        to_downloader: Optional[Union[Qbittorrent, Transmission]] = to_service.instance if to_service else None

        if not from_downloader or not to_downloader:
            return

        downloader_helper = DownloaderHelper()
        source_is_qb = downloader_helper.is_downloader("qbittorrent", service=from_service)
        if source_is_qb and to_service.type == "transmission":
            return

        torrents = from_downloader.get_completed_torrents()
        if torrents:
            logger.info(f"下载器 {from_service.name} 已做种的种子数：{len(torrents)}")
        else:
            logger.info(f"下载器 {from_service.name} 没有已做种的种子")
            return

        # 过滤种子，记录保存目录
        trans_torrents = []
        for torrent in torrents:
            if self._event.is_set():
                logger.info(f"转移服务停止")
                return

            # 获取种子hash
            hash_str = self.__get_hash(torrent, from_service.type)
            if self._scope and hash_str not in self._scope:
                continue
            # 获取保存路径
            save_path = self.__get_save_path(torrent, from_service.type)

            if self._nopaths and save_path:
                # 过滤不需要转移的路径
                nopath_skip = False
                for nopath in self._nopaths.split('\n'):
                    if os.path.normpath(save_path).startswith(os.path.normpath(nopath)):
                        logger.info(f"种子 {hash_str} 保存路径 {save_path} 不需要转移，跳过 ...")
                        nopath_skip = True
                        break
                if nopath_skip:
                    continue

            # 获取种子标签
            torrent_labels = self.__get_label(torrent, from_service.type)
            # 获取种子分类
            torrent_category = self.__get_category(torrent, from_service.type)
            # 种子为无标签,则进行规范化
            is_torrent_labels_empty = torrent_labels == [''] or torrent_labels == [] or torrent_labels is None
            if is_torrent_labels_empty:
                torrent_labels = []
            if {"勿转移", "保留", "勿删", "误删", "勿暂停", "H&R", "H&R待核验"}.intersection(torrent_labels):
                continue

            # 如果分类项存在数值，则进行判断
            if self._includecategory:
                # 排除未标记的分类
                if torrent_category not in self._includecategory.split(','):
                    logger.info(f"种子 {hash_str} 不含有转移分类 {self._includecategory}，跳过 ...")
                    continue
            # 根据设置决定是否转移无标签的种子
            if is_torrent_labels_empty:
                if not self._transferemptylabel:
                    continue
            else:
                # 排除含有不转移的标签
                if self._nolabels:
                    is_skip = False
                    for label in self._nolabels.split(','):
                        if label in torrent_labels:
                            logger.info(f"种子 {hash_str} 含有不转移标签 {label}，跳过 ...")
                            is_skip = True
                            break
                    if is_skip:
                        continue
                # 排除不含有转移标签的种子
                if self._includelabels:
                    is_skip = False
                    for label in self._includelabels.split(','):
                        if label not in torrent_labels:
                            logger.info(f"种子 {hash_str} 不含有转移标签 {label}，跳过 ...")
                            is_skip = True
                            break
                    if is_skip:
                        continue

            # 添加转移数据
            trans_torrents.append({
                "hash": hash_str,
                "save_path": save_path,
                "torrent": torrent
            })

        # 开始转移任务
        if trans_torrents:
            logger.info(f"需要转移的种子数：{len(trans_torrents)}")
            # 记数
            total = len(trans_torrents)
            # 总成功数
            success = 0
            # 总失败数
            fail = 0
            # 跳过数
            skip = 0
            # 删除重复数
            del_dup = 0
            pending = 0

            for torrent_item in trans_torrents:
                torrent_hash = torrent_item["hash"]
                # 检查种子文件是否存在
                torrent_file = Path(self._fromtorrentpath) / f"{torrent_hash}.torrent"
                if not torrent_file.exists():
                    logger.error(f"种子文件不存在：{torrent_file}")
                    # 失败计数
                    fail += 1
                    continue

                # 查询hash值是否已经在目的下载器中
                torrent_info, query_error = to_downloader.get_torrents(ids=[torrent_hash])
                if query_error or torrent_info is None:
                    logger.warning(f"{torrent_hash} 查询目标任务失败，跳过转移")
                    fail += 1
                    continue
                # 先确认源选择，失败时禁止回退到默认全选，也不能在下轮按重复任务删除。
                download_dir = self.__convert_save_path(torrent_item.get('save_path'),
                                                        self._frompath, self._topath)
                if torrent_info:
                    skip += 1
                    continue
                if not download_dir:
                    logger.error(f"转换保存路径失败：{torrent_item.get('save_path')}")
                    # 失败计数
                    fail += 1
                    continue

                # 同一份内容用于选集匹配和提交，避免校验后文件被替换。
                try:
                    content = torrent_file.read_bytes()
                    if not content:
                        raise OSError("空种子文件")
                except OSError:
                    logger.warning(f"读取种子文件失败：{torrent_file}")
                    fail += 1
                    continue
                # 如果源下载器是QB检查是否有Tracker，没有的话额外获取
                if source_is_qb:
                    # 读取trackers
                    try:
                        torrent_main = bdecode(content)
                        main_announce = torrent_main.get('announce')
                    except Exception as err:
                        logger.warn(f"解析种子文件 {torrent_file} 失败：{type(err).__name__}")
                        fail += 1
                        continue

                    if not main_announce:
                        logger.info(f"{torrent_hash} 未发现tracker信息，尝试补充tracker信息...")
                        # 读取fastresume文件
                        fastresume_file = Path(self._fromtorrentpath) / f"{torrent_hash}.fastresume"
                        if not fastresume_file.exists():
                            logger.warn(f"fastresume文件不存在：{fastresume_file}")
                            fail += 1
                            continue
                        # 尝试补充trackers
                        try:
                            # 解析fastresume文件
                            fastresume = fastresume_file.read_bytes()
                            torrent_fastresume = bdecode(fastresume)
                            # 读取trackers
                            fastresume_trackers = torrent_fastresume.get('trackers')
                            if isinstance(fastresume_trackers, list) \
                                    and len(fastresume_trackers) > 0 \
                                    and fastresume_trackers[0]:
                                # 重新赋值
                                torrent_main['announce'] = fastresume_trackers[0][0]
                                # 保留其他tracker，避免单一tracker无法连接
                                if len(fastresume_trackers) > 1 or len(fastresume_trackers[0]) > 1:
                                    torrent_main['announce-list'] = fastresume_trackers
                                content = bencode(torrent_main)
                        except Exception as err:
                            logger.error(f"解析fastresume文件 {fastresume_file} 出错：{type(err).__name__}")
                            fail += 1
                            continue

                # 发送到另一个下载器中下载：默认暂停、传输下载路径、关闭自动管理模式
                logger.info(f"添加转移做种任务到下载器 {to_service.name}：{torrent_file}")
                try:
                    download_id = self.__download(service=to_service,
                                                  content=content,
                                                  save_path=download_dir,
                                                  torrent=torrent_item.get('torrent'))
                except Exception as err:
                    logger.warning(f"添加失败，保留源任务：{type(err).__name__}")
                    fail += 1
                    continue
                if not download_id:
                    # 下载失败
                    fail += 1
                    logger.error(f"添加下载任务失败：{torrent_file}")
                    continue
                else:
                    # 下载成功
                    logger.info(f"成功添加转移做种任务，种子文件：{torrent_file}")

                    # 其他方向缺少完整上报证明，仅支持暂停添加，不启动目标或自动清理源端。
                    if downloader_helper.is_downloader("qbittorrent", service=to_service) and not self._skipverify:
                        to_downloader.recheck_torrents(ids=[download_id])
                    success += 1
            # 发送通知
            if self._notify:
                self.post_message(
                    mtype=NotificationType.SiteMessage,
                    title="【转移做种任务执行完成】",
                    text=f"总数：{total}，成功：{success}，待校验：{pending}，失败：{fail}，跳过：{skip}，删除重复：{del_dup}"
                )
        else:
            logger.info(f"没有需要转移的种子")
        logger.info("转移做种任务执行完成")

    @staticmethod
    def __get_hash(torrent: Any, dl_type: str):
        """
        获取种子hash
        """
        try:
            if dl_type == "qbittorrent":
                return torrent.get("hash")
            return getattr(torrent, "hash_string", None) or torrent.hashString
        except Exception as e:
            print(str(e))
            return ""

    @staticmethod
    def __get_label(torrent: Any, dl_type: str):
        """
        获取种子标签
        """
        try:
            return [str(tag).strip() for tag in (torrent.get("tags") or "").split(',')] \
                if dl_type == "qbittorrent" else torrent.labels or []
        except Exception as e:
            print(str(e))
            return []

    @staticmethod
    def __get_category(torrent: Any, dl_type: str):
        """
        获取种子分类
        """
        try:
            return (torrent.get("category") or "").strip() \
                if dl_type == "qbittorrent" else ""
        except Exception as e:
            print(str(e))
            return ""

    @staticmethod
    def __get_save_path(torrent: Any, dl_type: str):
        """
        获取种子保存路径
        """
        try:
            return torrent.get("save_path") if dl_type == "qbittorrent" else torrent.download_dir
        except Exception as e:
            print(str(e))
            return ""

    @staticmethod
    def __convert_save_path(save_path: str, from_root: str, to_root: str):
        """
        转换保存路径
        """
        try:
            # 没有保存目录，以目的根目录为准
            if not save_path:
                return to_root
            # 没有设置根目录时返回save_path
            if not to_root or not from_root:
                return save_path
            # 统一目录格式
            save_path = os.path.normpath(save_path).replace("\\", "/")
            from_root = os.path.normpath(from_root).replace("\\", "/")
            to_root = os.path.normpath(to_root).replace("\\", "/")
            # 替换根目录
            if save_path.startswith(from_root):
                return save_path.replace(from_root, to_root, 1)
        except Exception as e:
            print(str(e))
        return None

    def stop_service(self):
        """先阻止新写入，再等待进行中的扫描退出，防止配置重载穿插交接。"""
        if self._event is not None:
            self._event.set()
        try:
            if self._scheduler:
                self._scheduler.remove_all_jobs()
                if self._scheduler.running:
                    self._scheduler.shutdown()
                self._scheduler = None
        finally:
            with self._lock:
                self._event = Event()
                self._event.set()
