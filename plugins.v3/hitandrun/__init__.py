"""H&R助手：统一识别、标签保护与达标解除，不删除下载任务。"""

import copy
import re
import threading
import time
from apscheduler.triggers.cron import CronTrigger
from fastapi import Depends, HTTPException
from app.sdk.plugin import _PluginBase
from app.sdk.events import Event, eventmanager
from app.schemas.types import EventType, MessageType
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.scheduler import add_plugin_once_job, remove_plugin_once_job
from app.api.dependencies.auth import get_current_active_manage_user
from .policy import Config, finite
from . import engine, online, detail, reseed, duplicate, zero_reseed, transfer
from .gateway import Gateway

_LOCK = threading.RLock()


class HitAndRun(_PluginBase):
    plugin_name = "H&R助手"
    plugin_desc = "按站点核对个人 H&R，默认只预览，仅管理自有标签。"
    plugin_icon = (
        "https://raw.githubusercontent.com/InfinityPacer/MoviePilot-Plugins/main/icons/hitandrun.png"
    )
    plugin_version = "2.8.2"
    plugin_author = "seiun, InfinityPacer"
    author_url = "https://github.com/zhangyxXyz/MoviePilot-Plugins"
    plugin_config_prefix = "hitandrun_"
    plugin_order = 24
    auth_level = 1

    def __init__(self):
        super().__init__()
        self._stop = threading.Event()
        self._config = Config()
        self._fresh = {}
        self._resolver = None
        self._running = threading.Lock()
        self._last = None

    def init_plugin(self, config=None):
        self.stop_service()
        self._stop = threading.Event()
        if (config or {}).get("_migration") and not self.get_data("migration_done"):
            migration = config["_migration"]
            self.save_data("records", migration.get("records", {}))
            self.save_data("events", migration.get("events", {}))
            self.save_data("migration_done", time.time())
        self._config = Config.model_validate(config or {})
        started = self._config.enabled and not self._config.started_at
        if started:
            self._config.started_at = time.time()
        if started or config and config.get("enabled") != self._config.enabled:
            self.update_config(self._config.model_dump())

    def get_state(self):
        return True  # 保持配置入口可见，运行由各任务开关控制

    @staticmethod
    def get_render_mode():
        return "vue", "dist/assets"

    def get_form(self):
        return [], self._config.model_dump()

    def get_page(self):
        return []

    @staticmethod
    def get_command():
        return []

    def get_sidebar_nav(self):
        return [
            {
                "nav_key": "main",
                "title": "H&R助手",
                "icon": "mdi-shield-check-outline",
                "section": "organize",
                "permission": "manage",
                "order": 47,
            }
        ]

    def get_service(self):
        return [
            {
                "id": f"HitAndRun_{t.id}",
                "name": f"H&R：{t.name}",
                "trigger": CronTrigger.from_crontab(t.cron, timezone=settings.TZ),
                "func": self.run,
                "func_kwargs": {"task_id": t.id},
            }
            for t in self._config.tasks
            if t.enabled and self._config.enabled
        ]

    def stop_service(self):
        self._stop.set()
        self._fresh.clear()
        self._resolver = None
        remove_plugin_once_job(self.__class__.__name__, "events")
        for task_id in ["all", *[t.id for t in self._config.tasks]]:
            remove_plugin_once_job(self.__class__.__name__, f"manual_{task_id}")

    def get_api(self):
        return [
            {"path": p, "endpoint": f, "methods": [m], "auth": "bear", "summary": f.__doc__ or p}
            for p, f, m in [
                ("/status", self.status, "GET"),
                ("/settings", self.save_settings, "POST"),
                ("/scan", self.scan, "POST"),
                ("/verify", self.verify, "POST"),
                ("/reseeds", self.verify_reseeds, "POST"),
                ("/transfers", self.verify_transfers, "POST"),
                ("/duplicate", self.verify_duplicate, "POST"),
            ]
        ]

    def status(self, _: object = Depends(get_current_active_manage_user)):
        gateway = Gateway(self._config.sites)
        return {
            "success": True,
            "data": {
                "config": self._config.model_dump(),
                "options": {
                    "detail_adapters": sorted(detail.PARSERS),
                    "sites": [{"title": s["name"], "value": s["id"]} for s in gateway.sites.values()],
                    "downloaders": [
                        {"title": c.name, "value": c.name} for c in gateway.helper.get_configs().values()
                    ],
                },
                "records": [{k: v for k, v in record.items() if k != "verified_pass"}
                            for record in (self.get_data("records") or {}).values()],
                "runs": self.get_data("runs") or [],
                "checks": {
                    sid: online.summary(value)
                    for sid, value in (self.get_data("site_checks") or {}).items()
                },
                "last_run": self._last or self.get_data("last_run") or {},
            },
        }

    def save_settings(self, payload: Config, _: object = Depends(get_current_active_manage_user)):
        """保存规则；改名保留旧标签保护，扫描先加新标签再移除旧标签。"""
        with _LOCK:
            payload.started_at = self._config.started_at or time.time()
            payload.tag_aliases = sorted(
                set(self._config.tag_aliases + [self._config.confirmed_tag, self._config.pending_tag])
                - {payload.confirmed_tag, payload.pending_tag}
            )
            online_rules = [s for s in payload.sites if s.mode != "local"]
            gateway = Gateway(payload.sites)
            saved = self.get_data("site_checks") or {}
            for rule in payload.sites:
                if any(gateway.resolve_site(h) != rule.site_id for h in rule.tracker_hosts):
                    raise HTTPException(409, "Tracker 域名与已保存站点归属冲突")
            for rule in online_rules:
                cache = saved.get(str(rule.site_id), {})
                site = gateway.sites.get(rule.site_id, {})
                if (not (cache.get("tested") or online.personal_ready(rule, cache))
                        or cache.get("binding") != online.fingerprint(rule, site)):
                    raise HTTPException(409, "先用仅本地模式保存账号，测试本人记录通过后再启用在线核验")
            for task in payload.tasks:
                task.remove_extra_tags = False
            self._fresh.clear()
            self._resolver = None
            self._config = payload
            self.update_config(payload.model_dump())
        from app.sdk.scheduler import update_plugin_job

        update_plugin_job(self.__class__.__name__)
        return {"success": True}

    def scan(self, payload: dict | None = None, _: object = Depends(get_current_active_manage_user)):
        """立即检查选定下载器；不传 task_id 时检查全部已启用任务。"""
        task_id = (payload or {}).get("task_id")
        if task_id and not any(t.id == task_id and t.enabled for t in self._config.tasks):
            raise HTTPException(409, "任务不存在或已停用")
        if not self._config.enabled:
            raise HTTPException(409, "请先启用至少一个下载器任务")
        queued = add_plugin_once_job(
            self.__class__.__name__,
            f"manual_{task_id or 'all'}",
            self.run,
            "H&R 标签扫描",
            delay_seconds=1,
            func_kwargs={"task_id": task_id, "preview": True},
        )
        if not queued:
            raise HTTPException(409, "检查已排队，请稍后查看记录")
        return {"success": True}

    @eventmanager.register(EventType.DownloadAdded)
    def download_added(self, event: Event = None):
        data = getattr(event, "event_data", None) or {}
        torrent = getattr(data.get("context"), "torrent_info", None)
        if torrent:
            self._event(data, torrent, False)

    @eventmanager.register(EventType.PluginTriggered)
    def brush_added(self, event: Event = None):
        data = getattr(event, "event_data", None) or {}
        if data.get("event_name") == "brushflow_download_added" and data.get("data"):
            self._event(data, data["data"], True)

    def _event(self, data, torrent, brush):
        if not self._config.enabled:
            return
        name, h = data.get("downloader"), str(data.get("hash") or "").lower()
        if not any(t.enabled and t.downloader == name for t in self._config.tasks) or not re.fullmatch(
            "[0-9a-f]{40}|[0-9a-f]{64}", h
        ):
            return
        get = torrent.get if isinstance(torrent, dict) else lambda k, d=None: getattr(torrent, k, d)
        try:
            sid = int(get("site"))
        except (ValueError, TypeError):
            return
        if not any(
            t.enabled and t.downloader == name and t.matches_sites([sid]) for t in self._config.tasks
        ):
            return
        signal = (
            True
            if get("hit_and_run") is True
            else False
            if brush and get("hit_and_run") is False and get("hr_verified") is True
            else None
        )
        with _LOCK:
            events = self.get_data("events") or {}
            key = f"{name}:{h}"
            item = events.setdefault(key, {"at": time.time(), "signals": {}})
            item["at"] = time.time()
            if item["signals"].get(str(sid)) is not True:
                item["signals"][str(sid)] = signal
            rule = next((s for s in self._config.sites if s.site_id == sid), None)
            if rule and rule.adapter:
                page = get("page_url")
                tid = online.detail_id(page, rule.adapter)
                direct_id = online.carpt_download_id(get("enclosure"), rule.adapter)
                if page in (None, ""):
                    tid = direct_id
                elif tid and direct_id and tid != direct_id:
                    item["identity_conflict"] = True
                if tid:
                    previous = item.setdefault("torrent_ids", {}).get(str(sid))
                    if previous and previous != tid:
                        item["identity_conflict"] = True
                    else:
                        item["torrent_ids"][str(sid)] = tid
            self._fresh.pop(key, None)
            self.save_data("events", events)
        add_plugin_once_job(
            self.__class__.__name__, "events", self.run, "H&R 下载事件检查", delay_seconds=2
        )

    def verify_transfers(self, payload: dict, _: object = Depends(get_current_active_manage_user)):
        """补核旧版交接。仅管理员可提交已核实的绑定。默认预览，按哈希逐个复核。"""
        keys = payload.get("hashes")
        if (not isinstance(keys, list) or not 1 <= len(keys) <= 10
                or not all(isinstance(k, str) and re.fullmatch("[a-f0-9]{40}", k) for k in keys)
                or len(set(keys)) != len(keys)):
            raise HTTPException(400, "请提交 1 至 10 个不同的历史任务")
        if not self._running.acquire(blocking=False):
            raise HTTPException(409, "正在核验，请稍后重试")
        try:
            # 接口只能点选管理员已在本机逐项核实的交接，不能上传站内编号或伪造达标数据。
            manifest = transfer.manifest(self.get_data_path(), keys, time.time())
            if not manifest:
                raise HTTPException(409, "无有效的本地交接核对清单")
            apply = payload.get("apply") is True
            results = []
            with _LOCK:
                cfg, stop = self._config, self._stop
                records = self.get_data("records") or {}
                events = self.get_data("events") or {}
                caches = self.get_data("site_checks") or {}
            gateway = Gateway(cfg.sites)
            changed = {}
            for h in keys:
                detail = dict(hash=h, eligible=False, removed=[])
                results.append(detail)
                if stop.is_set() or self._config is not cfg:
                    detail.update(reason="设置已更改，请重新核对")
                    continue
                item = manifest["items"][h]
                source, archive = manifest["source"], manifest["archive"]
                try:
                    verdict = transfer.legacy(cfg, gateway, self.get_data, records, events, caches,
                                              source, archive, item, time.time())
                except Exception as exc:
                    detail.update(reason=f"补核未完成（{type(exc).__name__}）")
                    continue
                if isinstance(verdict, str):
                    detail.update(reason=verdict)
                    continue
                current, outcome, basis = verdict
                bind_only = not outcome["would_remove"]
                detail.update(eligible=not bind_only, bind_only=bind_only, reason=basis)
                if not apply:
                    continue
                key, sk = f"{archive}:{h}", f"{source}:{h}"
                with _LOCK:
                    latest = self.get_data("events") or {}
                    if (stop.is_set() or self._config is not cfg or key in latest
                            or latest.get(sk) != events.get(sk)):
                        detail.update(eligible=False, reason="核对期间任务变化")
                        continue
                    self._fresh.pop(key, None)
                    if bind_only:
                        if payload.get("bind_pending") is not True:
                            continue
                        current.update(outcome)
                        current.update(checked_at=time.time())
                        changed[key] = current
                        continue
                    _, removed = engine.write_labels(gateway, current, outcome, stop, current["tags"])
                    if not removed:
                        detail.update(eligible=False, reason="标签写入或读回未确认，请复查")
                        continue
                    current.update(outcome)
                    current.update(tags=sorted(set(current["tags"]) - set(removed)), checked_at=time.time())
                    changed[key] = current
                    detail.update(removed=removed)
            if changed:
                with _LOCK:
                    latest = self.get_data("records") or {}
                    merged = {k: v for k, v in changed.items() if latest.get(k) == records.get(k)}
                    if merged:
                        latest.update(merged)
                        self.save_data("records", latest)
                    for detail in results:
                        detail["recorded"] = f'{manifest["archive"]}:{detail["hash"]}' in merged
            return {"success": True, "data": results}
        finally:
            self._running.release()

    def verify_duplicate(self, payload: dict, _: object = Depends(get_current_active_manage_user)):
        """管理员复核重复种。可导入已核实的历史详情绑定，不改任务、标签和普通考核结论。"""
        args = [payload.get(k) for k in ("source", "archive", "hash", "source_added", "archive_added", "site_id")]
        binding = payload if payload.get("bind") is True else None
        verdict = self.duplicate_exit(*args, _binding=binding)
        return {"success": True, "data": verdict}

    def duplicate_exit(self, source, archive, key, source_added, archive_added, sid, *, _binding=None):
        """仅限归档端继续保种时移除副本。调用方负责文件完整、Tracker 成功和空闲复核。"""
        if not _LOCK.acquire(blocking=False):
            return dict(allowed=False)
        try:
            if self._stop.is_set() or self._running.locked():
                return dict(allowed=False)
            verdict, proof = duplicate.check(self._config, Gateway(self._config.sites), self.get_data,
                                             source, archive, key, source_added, archive_added, sid,
                                             binding=_binding)
            if proof and _binding is not None:
                entries = self.get_data("duplicate_bindings") or {}
                if entries.get(f"{source}:{key}") != proof:
                    entries[f"{source}:{key}"] = proof
                    self.save_data("duplicate_bindings", entries)
            return verdict
        except Exception:
            return dict(allowed=False)
        finally:
            _LOCK.release()

    def verify_reseeds(self, payload: dict, _: object = Depends(get_current_active_manage_user)):
        """补核指定 IYUU 历史辅种，不修改下载器。通过后供下一次正式检查使用。"""
        cfg, stop = self._config, self._stop
        rule = next((s for s in cfg.sites if s.site_id == payload.get("site_id")), None)
        task = next((t for t in cfg.tasks if t.enabled and t.downloader == payload.get("downloader")), None)
        selections = payload.get("selections")
        if (not cfg.enabled or not rule or not task or not task.matches_sites([rule.site_id])
                or not isinstance(selections, dict) or not 1 <= len(selections) <= 10):
            raise HTTPException(409, "请核对已启用的站点、下载器及辅种清单")
        if not self._running.acquire(blocking=False):
            raise HTTPException(409, "正在核验，请稍后重试")
        try:
            origins = set()
            for item in self.get_data(plugin_id="IYUUAutoSeed") or []:
                if isinstance(item.value, list):
                    for event in item.value:
                        if (isinstance(event, dict) and event.get("downloader") == task.downloader
                                and isinstance(event.get("torrents"), list)):
                            origins.update(h for h in event["torrents"] if isinstance(h, str))
            if not set(selections) <= origins:
                raise HTTPException(409, "未找到本下载器对应的 IYUU 辅种记录")
            gateway = Gateway(cfg.sites)
            caches = self.get_data("site_checks") or {}
            cache = caches.get(str(rule.site_id), {})
            now = time.time()
            if now < cache.get("reseed_next_at", 0):
                raise HTTPException(409, "补核请求间隔未到，请稍后再试")
            try:
                proofs = reseed.collect(rule, task, cfg, gateway, cache, selections, stop)
            except online.CheckError as exc:
                cache["reseed_next_at"] = time.time() + max(60, exc.retry_after)
                if exc.login or exc.retry_after:
                    cache["next_at"] = max(cache.get("next_at", 0), cache["reseed_next_at"])
                    cache.update(error=str(exc), login=exc.login)
                raise HTTPException(409, str(exc)) from None
            except Exception:
                cache["reseed_next_at"] = time.time() + 60
                raise HTTPException(409, "页面或下载器数据无法核验，未保存补核结果") from None
            finally:
                if self._config is cfg and not stop.is_set() and cache:
                    self.save_data("site_checks", caches)
            with _LOCK:
                if self._config is not cfg or stop.is_set():
                    raise HTTPException(409, "配置有变化，请重新核验")
                keep = {k:v for k,v in (self.get_data("reseed_checks") or {}).items()
                        if isinstance(v, dict) and (finite(v.get("at")) or 0) > now - 86400}
                self.save_data("reseed_checks", {**keep, **proofs})
                for key in proofs:
                    self._fresh.pop(key, None)
            return {"success": True, "data": {"message": f"已核实 {len(proofs)} 条零下载辅种，下一次正式扫描重新判断回收许可。"}}
        finally:
            self._running.release()

    def verify(self, payload: dict, _: object = Depends(get_current_active_manage_user)):
        """个人记录测试和单颗预览，沿用相同账号限频，不写下载器。"""
        cfg = self._config
        rule = next((s for s in cfg.sites if s.site_id == payload.get("site_id")), None)
        if not rule or not rule.adapter or not rule.account_id:
            raise HTTPException(409, "先在仅本地模式下保存站点、个人考核页和账号数字 ID")
        h = str(payload.get("hash") or "").lower()
        name = payload.get("downloader")
        task = next(
            (
                t
                for t in cfg.tasks
                if t.enabled and t.downloader == name and t.matches_sites([rule.site_id])
            ),
            None,
        )
        if h and (not task or not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", h)):
            raise HTTPException(409, "请选择启用的下载器和完整 Hash")
        if not self._running.acquire(blocking=False):
            raise HTTPException(409, "正在检查，稍后再试")
        try:
            gateway = Gateway(cfg.sites)
            caches = self.get_data("site_checks") or {}
            msg = self._collect(gateway, cfg, caches, rule, test=True)
            check = online.summary(caches.get(str(rule.site_id), {}))
            result = dict(message=msg, check=check)
            if h:
                rows = gateway.snapshot(name, h)
                if len(rows) != 1 or rows[0]["hash"] != h or rule.site_id not in rows[0]["site_ids"]:
                    raise HTTPException(409, "无法确认所选站点与该下载归属")
                key = f"{name}:{h}"
                record = engine.prepare(
                    rows[0],
                    task,
                    cfg,
                    (self.get_data("records") or {}).get(key),
                    (self.get_data("events") or {}).get(key),
                )
                if rule.mode == "local":
                    gateway.policies[rule.site_id] = rule.model_copy(update={"mode": "only"})
                if rule.detection == "detail":
                    self._details(gateway, cfg, caches, [(task,rows)], only=rule.site_id)
                    result["check"] = online.summary(caches.get(str(rule.site_id), {}))
                origin = zero_reseed.origins(self.get_data).get(key) if zero_reseed.enabled(rule) else None
                plan = engine.plan(rows[0], task, cfg, record, gateway, caches, time.time(), origin=origin)
                plan.update(can_transfer=False, can_pause=False, apply=False, reclaim_until=0)
                result.update(plan=plan, name=rows[0]["name"], tags=rows[0]["tags"])
            return {"success": True, "data": result}
        finally:
            self._running.release()

    def _collect(self, gateway, cfg, caches, rule, test=False):
        key = str(rule.site_id)
        opts = rule.options(cfg.defaults)
        cache = caches.setdefault(key, {})
        before = copy.deepcopy(cache)
        site = gateway.sites.get(rule.site_id, {})
        msg = online.refresh(rule, opts, site, cache, self._stop, test=test)
        if before != cache:
            with _LOCK:
                if self._config is not cfg or self._stop.is_set():
                    return "配置已修改，请重新核验"
                self.save_data("site_checks", caches)
                # 新证据到达后，先取消该站旧的放行结论，下一轮扫描重新发布。
                for k, v in list(self._fresh.items()):
                    if rule.site_id in v["site_ids"]:
                        self._fresh.pop(k, None)
            if not test and opts.notify and before.get("error") != cache.get("error"):
                name = site.get("name") or key
                self._notify([f"{name} · {cache.get('error') or '个人记录查询恢复'}"])
        return msg

    def _details(self, gateway, cfg, caches, tasks, only=None, budget=None):
        """详情请求在写锁之外合并，单颗预览与定时扫描共用站点预算和退避。"""
        for rule in cfg.sites:
            if rule.detection != "detail" or (only and rule.site_id != only):
                continue
            selected = [(task, rows) for task, rows in tasks if task.matches_sites([rule.site_id])]
            if not selected or self._config is not cfg or self._stop.is_set():
                continue
            cache = caches.setdefault(str(rule.site_id), {})
            before = copy.deepcopy(cache)
            detail.collect(rule, cfg, gateway, cache, selected, self.get_data("records") or {},
                           self.get_data("events") or {}, self._stop, budget=budget, explicit=only is not None)
            if cache != before:
                with _LOCK:
                    if self._config is not cfg or self._stop.is_set():
                        return
                    self.save_data("site_checks", caches)
                    for key, item in list(self._fresh.items()):
                        if rule.site_id in item["site_ids"] and (
                                cache.get("login") or cache["details"].get(key.rsplit(":", 1)[-1])
                                != before.get("details", {}).get(key.rsplit(":", 1)[-1])):
                            self._fresh.pop(key, None)

    def _notify(self, lines):
        if not lines:
            return
        text = "\n".join(lines[:12])
        if len(lines) > 12:
            text += f"\n其余 {len(lines) - 12} 条请在助手中查看"
        try:
            self.post_message(mtype=MessageType.SiteMessage, title="H&R 核验变化", text=text)
        except Exception as exc:
            logger.warning(f"H&R 通知失败（{type(exc).__name__}）")

    def confirmed_protection_tag(self):
        """只返回当前确认标签，不把待核验标签和历史别名授予退源逻辑。"""
        return self._config.confirmed_tag if self._config.enabled and not self._stop.is_set() else None

    def protection_tags(self):
        """仅公开当前及历史保护标签名。"""
        return sorted(self._config.protection)

    def tracker_site(self, hosts):
        """沿用最近一次扫描的站点域名与映射，不为每条辅种重复请求站点表。"""
        gateway = self._resolver
        if self._stop.is_set() or not gateway or not hosts or isinstance(hosts, str):
            return None
        ids = {gateway.resolve_site(host.strip().lower().rstrip(".")) for host in hosts}
        if len(ids) == 1:
            sid, = ids
            if sid in gateway.sites and gateway.sites[sid].get("is_active", True):
                return sid
        return None

    def retirement_assessment(self, downloader, torrent_hash, added_at, site, tid, tags):
        """失效退种专用，不能把下载器免考当成本人记录。"""
        from .retirement import assessment
        return assessment(self, _LOCK, downloader, torrent_hash, added_at, site, tid, tags)

    def stall_assessment(self, downloader, torrent_hash, added_at, site_id, page_url, tags,
                         stopped_at, downloaded, completed, total_size):
        """仅供刷流重试耗尽后复核。不会解除标签或授予其他清理权限。"""
        from .stall import assessment
        return assessment(self, _LOCK, downloader, torrent_hash, added_at, site_id, page_url, tags,
                          stopped_at, downloaded, completed, total_size)

    def assessment(self, downloader, torrent_hash, added_at, site_ids=None):
        """fresh 只表示本次扫描仍有效。各项动作权限须分别核对。"""
        blocked = dict(
            state="unknown", can_transfer=False, can_pause=False, can_reclaim=False, reason="等待本人考核及本次下载身份复查",
            fresh=False, exempt=False, zero_reseed=False, valid_until=0, reclaim_until=0,
        )
        h = str(torrent_hash).lower()
        if self._stop.is_set() or not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", h):
            return blocked
        if not _LOCK.acquire(blocking=False):
            return blocked
        try:
            key = f"{downloader}:{h}"
            item = self._fresh.get(key)
            if (
                not item
                or time.time() >= item["until"]
                or not finite(added_at)
                or finite(added_at) != item["added_at"]
                or site_ids is not None
                and set(site_ids) != set(item["site_ids"])
            ):
                return blocked
            if item.get("zero_origin"):
                if self._running.locked():
                    return blocked
                if (not zero_reseed.recheck(self.get_data, self._resolver, key, item)
                        or time.time() >= item["until"]):
                    self._fresh.pop(key, None)
                    return blocked
            return dict(
                state=item["state"], can_transfer=item["can_transfer"], can_pause=item["can_pause"],
                reason=item["reason"], fresh=True, exempt=item.get("exempt", False), valid_until=item["until"],
                zero_reseed=bool(item.get("zero_origin")),
                reclaim_until=min(item.get("reclaim_until", 0), item["until"]),
                can_reclaim=bool(
                    site_ids and len(item["site_ids"]) == 1
                    and (item["can_transfer"] or item["can_pause"])
                    and time.time() < item.get("reclaim_until", 0)
                ),
            )
        finally:
            _LOCK.release()

    def inherit_assessment(self, source_name, target_name, torrent_hash, source_added_at, target_added_at, *, copied_labels=()):
        """仅供交接确认后调用。两端须同哈希、同站点、同次下载，目标仍有考核时拒绝。"""
        if source_name == target_name or not finite(target_added_at) or not finite(source_added_at):
            return False
        if not _LOCK.acquire(blocking=False):
            return False
        try:
            h = str(torrent_hash).lower()
            source_result = self.assessment(source_name, h, source_added_at)
            if not source_result["can_transfer"] or source_result.get("zero_reseed"):
                return False
            cfg = self._config
            target = next((t for t in cfg.tasks if t.enabled and t.downloader == target_name), None)
            if not target:
                return False
            gateway = Gateway(cfg.sites)
            a, b = gateway.snapshot(source_name, h), gateway.snapshot(target_name, h)
            if len(a) != 1 or len(b) != 1:
                return False
            src, dst = a[0], b[0]
            if any(
                not t["completed"]
                or not t["sites_complete"]
                or t["hash"] != h
                or t["added_at"] != finite(added)
                or set(t["tags"]) & {"保留", "勿删"}
                for t, added in ((src, source_added_at), (dst, target_added_at))
            ):
                return False
            if src["site_ids"] != dst["site_ids"] or not target.matches_sites(dst["site_ids"]):
                return False
            if not self.assessment(source_name, h, source_added_at, src["site_ids"])["can_transfer"]:
                return False
            db = self.get_data("records") or {}
            sk, tk = f"{source_name}:{h}", f"{target_name}:{h}"
            original = db.get(sk)
            if not original or original.get("added_at") != src["added_at"]:
                return False
            if any(sid not in gateway.policies or sid not in gateway.sites for sid in src["site_ids"]):
                return False
            events = self.get_data("events") or {}
            if sk in events or tk in events or original.get("downloader") != source_name:
                return False
            current = engine.prepare(dst, target, cfg, db.get(tk), None)
            if current.get("downloader") != target_name:
                return False
            caches = self.get_data("site_checks") or {}
            if not transfer.inherit(src, dst, original, current, cfg, target, gateway, caches,
                                    copied_labels, source_result.get("exempt"), time.time()):
                return False
            if source_result.get("exempt") and not current["torrent_ids"] and not current["transfer_source"]["copied"]:
                return True
            # 交接记录本身不签发任何操作许可。下次扫描由目标侧重新生成。
            current.pop("verified_pass", None)
            current.update(can_pause=False, can_transfer=False, reclaim_until=0)
            db[tk] = current
            self.save_data("records", db)
            self._fresh.pop(tk, None)
            return True
        except Exception:
            return False
        finally:
            _LOCK.release()

    def run(self, task_id=None, preview=False):
        """站点请求在事件锁外执行。每轮归并记录，逐颗标签写入前重查下载身份。"""
        cfg = self._config
        if not cfg.enabled or self._stop.is_set() or not self._running.acquire(blocking=False):
            return
        tasks = [t for t in cfg.tasks if t.enabled and (not task_id or t.id == task_id)]
        report = dict(
            started_at=time.time(), checked=0, changed=0, failed=0, errors=[], tasks=[], preview=preview
        )
        alerts = []
        try:
            gateway = Gateway(cfg.sites)
            caches = self.get_data("site_checks") or {}
            for rule in cfg.sites:
                if self._config is not cfg or self._stop.is_set():
                    return
                if rule.mode != "local" and any(t.matches_sites([rule.site_id]) for t in tasks):
                    self._collect(gateway, cfg, caches, rule)
            budget = {s.site_id:s.detail_batch for s in cfg.sites if s.detection == "detail"}
            for task in tasks:
                if self._config is not cfg or self._stop.is_set():
                    return
                result = dict(
                    task_id=task.id,
                    name=task.name,
                    downloader=task.downloader,
                    checked=0,
                    changed=0,
                    failed=0,
                    details=[],
                )
                report["tasks"].append(result)
                try:
                    rows = gateway.snapshot(task.downloader)
                    if budget:
                        self._details(gateway, cfg, caches, [(task, rows)], budget=budget)
                    with _LOCK:
                        if self._config is not cfg or self._stop.is_set():
                            return
                        if not preview:
                            self._resolver = gateway
                        self._process(cfg, task, rows, gateway, caches, result, alerts, preview)
                except Exception as exc:
                    result.update(failed=1, error=f"读取失败（{type(exc).__name__}）")
                    report["errors"].append(f"{task.downloader}：{result['error']}")
                    self._fresh = {
                        k: v for k, v in self._fresh.items() if v["downloader"] != task.downloader
                    }
                for key in ("checked", "changed", "failed"):
                    report[key] += result[key]
        except Exception as exc:
            report.update(failed=1, errors=[f"检查失败（{type(exc).__name__}）"])
            self._fresh.clear()
        finally:
            try:
                if self._config is cfg and not self._stop.is_set():
                    report["finished_at"] = time.time()
                    self._last = report
                    previous = self.get_data("last_run") or {}
                    different = lambda item: {
                        k: v for k, v in item.items() if k not in ("started_at", "finished_at")
                    }
                    if different(report) != different(previous) or report["changed"] or preview:
                        self.save_data("last_run", report)
                        self.save_data("runs", ([report] + (self.get_data("runs") or []))[:100])
                    if not preview:
                        self._notify(alerts)
            finally:
                self._running.release()

    def _process(self, cfg, task, rows, gateway, caches, result, alerts, preview):
        now = time.time()
        stored = self.get_data("records")
        supplemental = self.get_data("reseed_checks") or {}
        origins = zero_reseed.origins(self.get_data) if any(
            zero_reseed.enabled(rule) and task.matches_sites([rule.site_id]) for rule in cfg.sites
        ) else {}
        records = copy.deepcopy(stored) if stored else {}
        events = self.get_data("events") or {}
        before = copy.deepcopy(records)
        changed_events = False
        present = {r["hash"] for r in rows}
        # 可选的批量补查只发生在刷流来源明确但缺少下载事件的已完成任务。
        missing = [r["hash"] for r in rows if r["completed"] and "刷流" in r["tags"]
                   and not records.get(f"{task.downloader}:{r['hash']}", {}).get("torrent_ids")]
        pages = {}
        if missing:
            try:
                from app.sdk.plugin import PluginManager
                found = PluginManager().run_plugin_method("BrushFlow", "source_pages", task.downloader, missing)
                if isinstance(found, dict):
                    pages = found
            except Exception:
                pass  # 未安装或不可用时继续原有识别流程。
        fresh = {}
        for record in records.values():
            if record.get("downloader") == task.downloader and record.get("hash") not in present:
                record["absent"] = True
        for row in rows:
            if self._stop.is_set() or self._config is not cfg:
                return
            key = f"{task.downloader}:{row['hash']}"
            previous = records.get(key, {})
            record = engine.prepare(row, task, cfg, previous, events.get(key))
            associated = set(row["site_ids"]) | {int(k) for k in record.get("signals", {})}
            if not task.matches_sites(associated):
                continue
            if record.get("history_exempt") and not preview and key not in origins:
                continue
            if row["hash"] in pages:
                engine.bind_source_page(row, record, gateway.policies, pages[row["hash"]])
            outcome = engine.plan(row, task, cfg, record, gateway, caches, now, origin=origins.get(key))
            if record.get("history_exempt") and not preview:
                continue
            if key in supplemental and not preview:
                reseed.apply(supplemental[key], record, row, task, cfg, gateway, caches, outcome, now)
            intended = outcome["would_add"] + outcome["would_remove"]
            if preview:
                outcome.update(apply=False, can_transfer=False, can_pause=False, reclaim_until=0)
            added, removed = engine.write_labels(gateway, record, outcome, self._stop, row["tags"])
            record.update(outcome)
            record.update(tags=sorted((set(row["tags"]) | set(added)) - set(removed)))
            if record != previous or "checked_at" not in record:
                record.update(
                    checked_at=now,
                    seed_hours=None
                    if row["seed_seconds"] is None
                    else round(row["seed_seconds"] / 3600, 2),
                )
            records[key] = record
            if not preview:
                if events.pop(key, None):
                    changed_events = True
                until = engine.fresh(record, cfg, now)
                # 配置免考的许可只保存在当轮内存快照，配置更改或重启立即作废。
                fresh[key] = dict(
                    downloader=task.downloader,
                    added_at=row["added_at"],
                    site_ids=sorted(associated),
                    until=until,
                    exempt=record.get("exempt", False),
                    reclaim_until=(
                        until if task.reclaim_exempt and record.get("exempt") and record["can_transfer"]
                        else record.get("reclaim_until", 0)
                    ),
                    reason=record.get("error") or record["reason"],
                    state=record["state"],
                    can_transfer=record["can_transfer"],
                    can_pause=record["can_pause"],
                )
                if record["can_pause"] and row.get("stall_bytes") and "刷流异常" in record["tags"]:
                    fresh[key].update(stall_bytes=row["stall_bytes"], stall_at=now, stall_tid=row.get("detail_id"))
                if record["can_transfer"] and any(d.get("zero_reseed") for d in record["details"]):
                    fresh[key].update(zero_origin=origins[key], zero_done=row["completed_at"],
                                      zero_size=row["total_size"], zero_tags=record["tags"])
                if engine.notice_key(record) != engine.notice_key(previous):
                    if any(s.site_id in associated and s.options(cfg.defaults).notify for s in cfg.sites):
                        if (
                            previous
                            or record.get("error")
                            or any(
                                d.get("urgent") or d.get("online") == "failed" for d in record["details"]
                            )
                        ):
                            alerts.append(
                                f"{task.downloader} · {row['hash'][:10]} · {record.get('error') or record['reason']}"
                            )
            if (added or removed or record.get("error") or intended and not outcome["apply"]) and len(
                result["details"]
            ) < 200:
                result["details"].append(
                    dict(
                        hash=row["hash"],
                        name=row["name"],
                        site_ids=row["site_ids"],
                        added=added,
                        removed=removed,
                        would_add=record["would_add"],
                        would_remove=record["would_remove"],
                        reason=record["reason"],
                        error=record.get("error", ""),
                    )
                )
            result["checked"] += 1
            result["changed"] += int(bool(added or removed))
            result["failed"] += int(bool(record.get("error")))
        if preview:
            return
        if before != records or stored is None:
            self.save_data("records", records)
        if changed_events:
            self.save_data("events", events)
        self._fresh = {k: v for k, v in self._fresh.items() if v["downloader"] != task.downloader}
        self._fresh.update(fresh)
