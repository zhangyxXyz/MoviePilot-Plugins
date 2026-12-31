"""MoviePilot v3 standard submission guard. Does not start, delete or move downloads."""
from contextvars import ContextVar
from pathlib import Path
from threading import RLock
import time
import json
import re

from app.sdk.plugin import _PluginBase, PluginManager
from app.sdk.services import DownloaderHelper
from app.sdk.events import eventmanager
from app.sdk.logging import logger
from app.schemas.types import EventType, ChainEventType
from .admission import manifest, locations, conflicts, Claims
from .safety import duplicate, names
from .occupancy import check_queued
from . import upgrade

_current = ContextVar("downloadguard_candidate", default=None)
_claims = Claims()
_mutex = RLock()


def _display(value):
    # 资源名称和异常都可能来自站点，不在通知中输出链接或下载凭据。
    return re.sub(r"(?i)https?://\S+|magnet:\?\S+|(?:passkey|token|apikey)=\S+",
                  "…", " ".join(str(value or "").split()))


class DownloadGuard(_PluginBase):
    plugin_name = "下载保护"
    plugin_desc = "标准下载前核对跨端任务、选集和路径。保护洗版，保留仍在做种的文件。"
    plugin_icon = "seed.png"
    plugin_version = "1.0.2"
    plugin_author = "seiunzhang"
    plugin_config_prefix = "downloadguard_"
    plugin_order = 1
    auth_level = 1

    def init_plugin(self, config=None):
        self.cfg = dict(config or {})
        self.enabled = self.cfg.get("enabled") is True
        self.block = self.cfg.get("block") is True
        self.target = self.cfg.get("target")
        self.checks = names(self.cfg.get("downloaders"))
        self.archive = self.cfg.get("archive") or ""
        self.quality = self.cfg.get("quality") is True
        self.audit = {}
        self.pending = {}
        if self.enabled:
            self.pending = self.get_data("pending_upgrades") or {}
            self.audit = self.get_data("last_decisions") or {}

    def get_state(self):
        return self.enabled

    def stop_service(self):
        self.enabled = False
        _current.set(None)

    def get_api(self):
        return []

    def get_service(self):
        if not self.enabled or not self.quality or not self.block:
            return []
        from apscheduler.triggers.interval import IntervalTrigger
        return [{"id":"guard_reconcile", "name":"核对洗版入库结果",
                 "trigger":IntervalTrigger(minutes=15), "func":self.reconcile, "kwargs":{}}]

    def get_command(self):
        return []

    def get_module(self):
        return {"download": self.download} if self.enabled else {}

    def get_form(self):
        choices = [{"title":x, "value":x} for x in DownloaderHelper().get_configs()]
        form = [{"component":"VAlert","props":{"type":"info","variant":"tonal"},
                 "text":"只处理指定 qB 的标准下载。先在记录模式检查目录和三端可用性。直接添加与外部辅种不受拦截。"}]
        for key, label, component in (
            ("enabled","启用检查","VSwitch"),("target","写入下载器（qBittorrent）","VSelect"),
            ("downloaders","必查下载器","VSelect"),("archive","长期归档端","VSelect"),
            ("block","正式拦截（关闭时仅记录）","VSwitch"),
            ("quality","核验新洗版订阅和入库结果","VSwitch"),
            ("allow_replace","允许验证通过后覆盖同名硬链接","VSwitch"),
            ("audio","必需音轨语言代码，逗号分隔","VTextField"),
            ("subtitles","必需内嵌字幕语言代码，逗号分隔","VTextField"),
            ("notify","仅通知新增或变化的冲突","VSwitch")):
            props={"model":key,"label":label}
            if component=="VSelect":
                props.update(items=choices,multiple=key=="downloaders",chips=key=="downloaders")
            form.append({"component":component,"props":props})
        return [{"component":"VForm","content":form}], {
            "enabled":False,"block":False,"downloaders":[],"target":"","archive":"","quality":False,
            "allow_replace":False,"audio":"","subtitles":"","notify":False}

    def get_page(self):
        rows = [("当前策略", "未启用" if not self.enabled else "正式拦截" if self.block else "仅记录")]
        for n in self.checks:
            try:
                svc=DownloaderHelper().get_service(n)
                ok=svc and svc.instance and not svc.instance.get_torrents()[1]
                desc="可连接" if ok else "连接待核实"
                if ok and n==self.target:
                    prefs=svc.instance.qbc.application.preferences
                    desc+=f" · 保存 {prefs.get('save_path')} · 临时 {prefs.get('temp_path')}"
            except Exception:
                desc="连接或路径未确认"
            rows.append((n,desc))
        rows += [(h[:12],task["state"]+" · "+task["title"]) for h,task in self.pending.items()]
        rows += [(k[:64],v) for k,v in reversed(list(self.audit.items()))]
        return [{"component":"VList","content":[{"component":"VListItem","props":{"title":key,"subtitle":value}}
                                                    for key,value in rows]}]

    def _note(self, key, reason, warn=True):
        try:
            with _mutex:
                if self.audit.get(key)==reason:
                    return
                self.audit[key]=reason
                self.audit=dict(list(self.audit.items())[-80:])
                self.save_data("last_decisions",self.audit)
            if warn and self.cfg.get("notify"):
                self.post_message(title="下载保护 · "+("已拦截" if self.block else "预览"), text=reason)
        except Exception as exc:
            logger.warning("下载保护无法记录结果 %s", type(exc).__name__)

    @eventmanager.register(ChainEventType.ResourceDownload, priority=1)
    def capture(self, event):
        _current.set(None)
        if not self.enabled:
            return
        data=event.event_data
        if data.cancel:
            return
        title = getattr(getattr(getattr(data, "context", None), "torrent_info", None), "title", "")
        try:
            candidate=upgrade.scope(data) or {}
            _current.set(candidate or {"title": title})
        except Exception:
            _current.set({"invalid":True, "title":title})

    def download(self, content, download_dir, cookie, episodes=None, category=None, label=None, downloader=None):
        request=_current.get() or {}
        _current.set(None)
        if not self.enabled or not self.target:
            return None
        key="目录核对"
        try:
            if not downloader:
                configs=DownloaderHelper().get_configs()
                downloader=next((n for n,c in configs.items() if c.default), None)
                if not downloader:
                    raise ValueError("默认下载器未知")
            if downloader!=self.target:
                return None
            if self.target not in self.checks or (self.archive and self.archive not in self.checks):
                raise ValueError("必查范围缺少写入或归档端")
            if request.get("invalid") and self.quality:
                raise ValueError("洗版目标无法确认")
            key,all_files,selected=manifest(content, episodes)
            conflict=duplicate(self.checks,key,selected.items(),self.archive)
            if conflict:
                raise ValueError(conflict)
            service=DownloaderHelper().get_service(name=downloader)
            roots=locations(service,download_dir,category)
            paths=conflicts(roots,all_files)
            check_queued(self.checks, paths)
            proposal=upgrade.plan(request,selected,roots) if request.get("best") and self.quality else None
            if self.block:
                _claims.reserve(key,paths)
                if proposal:
                    proposal["downloader"]=downloader
                    with _mutex:
                        if key in self.pending:
                            raise ValueError("该升级已有待定记录")
                        self.pending[key]=proposal
                        self.save_data("pending_upgrades",self.pending)
            elif self.enabled:
                self._note(key,"预览通过 · "+str(download_dir),False)
            return None
        except Exception as exc:
            reason = str(exc) if type(exc) is ValueError and not str(exc).startswith(("b'", "http")) else type(exc).__name__+"，暂不能确认路径或选集"
            title = _display(request.get("title"))[:100]
            reason = (f"{title} · " if title else "") + _display(reason)[:230]
            self._note(f"{key} · {request.get('sid','')} · {sorted(episodes or [])}",reason)
            if not self.block:
                return None
            if request.get("sid"):
                try:
                    PluginManager().run_plugin_method("SubscribeAssistantEnhanced","cancel_guard_pending",
                        request["sid"], request["enclosure"],request["page_url"],request["title"],request["episodes"])
                except Exception:
                    pass
            return None,None,None,"下载保护 · "+reason

    @eventmanager.register(EventType.DownloadAdded)
    def accepted(self,event):
        if not self.enabled:
            return
        data=event.event_data or {}
        key=data.get("hash")
        with _mutex:
            item=self.pending.get(key)
            if item and item.get("state")=="等待入库" and not item.get("accepted"):
                try:
                    origin,raw=str(data.get("source") or "").split("|",1)
                    if (origin!="Subscribe" or int(json.loads(raw)["id"])!=item["sid"]
                            or data.get("downloader")!=item["downloader"]
                            or set(data.get("episodes") or [])!=set(item["episodes"])):
                        return
                except (ValueError,TypeError,KeyError):
                    return
                item["accepted"]=True
                self.save_data("pending_upgrades",self.pending)

    @eventmanager.register(ChainEventType.SubscribeCompletionCheck)
    def hold(self,event):
        if not (self.enabled and self.block and self.quality):
            return
        data=event.event_data
        if any(t["sid"]==getattr(data.subscribe,"id",None) and t["state"]!="已回退"
               for t in self.pending.values()):
            data.cancel=True
            data.source=self.plugin_name
            data.reason="新版仍需逐集入库确认"

    @eventmanager.register(ChainEventType.TransferOverwriteCheck,priority=9999)
    def overwrite(self,event):
        self._before(event.event_data,True)

    @eventmanager.register(ChainEventType.TransferIntercept,priority=9999)
    def intercept(self,event):
        self._before(event.event_data,False)

    def _before(self, data, is_overwrite):
        if not (self.enabled and self.block and self.quality and self.pending):
            return
        with _mutex:
            match=None
            try:
                match=upgrade.locate(self.pending,data.fileitem.path)
                if not match:
                    return
                key,task,ep,item=match
                if task["state"]=="已回退":
                    raise ValueError("同包已有入库回退，停止自动重试，请人工核对")
                if not task.get("accepted") or task["state"]!="等待入库":
                    raise ValueError("提交或此前入库结果未核实")
                if data.target_storage!="local" or data.transfer_type not in ("link","hardlink"):
                    raise ValueError("只允许本地硬链接升级")
                if not is_overwrite and list(upgrade.identity(data.mediainfo))!=task["media"]:
                    raise ValueError("媒体身份变更")
                if is_overwrite:
                    if data.overwrite_mode not in {"size","always"} or not self.cfg.get("allow_replace") or getattr(data,"overwrite",None) is False:
                        raise ValueError("未授权覆盖同名版本")
                    if str(data.target_path)!=item.get("old_library"):
                        raise ValueError("同名文件不属于原版")
                if not is_overwrite:
                    from app.schemas.types import SystemConfigKey
                    directories=self.systemconfig.get(SystemConfigKey.Directories) or []
                    matches=[r for r in directories if r.get("download_path") and
                             Path(data.fileitem.path).is_relative_to(r["download_path"])]
                    if not matches or any(r.get("overwrite_mode") not in {"size","never","always"} for r in matches):
                        raise ValueError("目录覆盖方式不明或会清除其他版本")
                upgrade.prepare_link(task,item,data.fileitem.path,data.target_path,
                                     names(self.cfg.get("audio")),names(self.cfg.get("subtitles")))
                self.save_data("pending_upgrades",self.pending)
                if is_overwrite:
                    data.overwrite=True
                    data.reason="已核验新旧实片并保留恢复链接"
            except Exception as exc:
                if is_overwrite:
                    data.overwrite=False
                else:
                    data.cancel=True
                    data.source=self.plugin_name
                data.reason=str(exc)[:160] if type(exc) is ValueError else "实片或恢复链接无法验证"
                if match and task.get("accepted") and task["state"]=="等待入库":
                    self._rollback(key,task,data.reason)

    @eventmanager.register(EventType.TransferComplete)
    def complete(self,event):
        self._settle(event.event_data,True)

    @eventmanager.register(EventType.TransferFailed)
    def failed(self,event):
        self._settle(event.event_data,False)

    def _settle(self,data,success):
        if not self.enabled or not self.block or not self.quality or not isinstance(data,dict):
            return
        key=data.get("download_hash")
        with _mutex:
            task=self.pending.get(key)
            if not task or task["state"]!="等待入库" or not task.get("accepted"):
                return
            source=getattr(data.get("fileitem"),"path",None)
            if not source:
                return
            match=upgrade.locate({key:task},source)
            if not match:
                return
            _,_,ep,item=match
            if item.get("done"):
                return
            try:
                if not success:
                    raise ValueError("整理未成功")
                if upgrade.finish(task,item):
                    verified=self.get_data("verified_upgrades") or {}
                    upgrade.publish(verified,task,key)
                    self.save_data("verified_upgrades",verified)
                    self.pending.pop(key)
                    for t in task["targets"].values():
                        if t.get("backup"):
                            b=Path(t["backup"])
                            try:
                                if b.exists() and upgrade.stamp(b)==t["stamp"] and upgrade.stamp(t["old_path"])==t["stamp"]:
                                    b.unlink()
                            except (OSError,ValueError):
                                self._note(key+"-恢复链接","保留旧链接，等待核对",False)
                    self._note(key,"逐集入库已确认",False)
            except Exception as exc:
                self._rollback(key,task,type(exc).__name__)
            finally:
                self.save_data("pending_upgrades",self.pending)

    def _rollback(self,key,task,reason):
        task["state"]="等待人工复核"
        try:
            upgrade.undo(task)
            upgrade.restore_score(task, list(task["targets"]))
            # MoviePilot may retry this path or process another episode from the same pack.
            task["state"]="已回退"
        except Exception:
            pass
        self._note(key,reason+" · "+task["state"])
        self.save_data("pending_upgrades",self.pending)

    def reconcile(self):
        """Cover lost broadcasts without touching a downloader. Confirm by hash, path and durable history."""
        from app.db.oper.downloadhistory import DownloadHistoryOper
        from .safety import lookup
        from types import SimpleNamespace
        if not (self.enabled and self.block and self.quality):
            return
        with _mutex:
            for key,task in list(self.pending.items()):
                if task["state"]!="等待入库" or time.time()-task["started"]<900:
                    continue
                try:
                    if not task.get("accepted"):
                        history=DownloadHistoryOper().get_by_hash(key)
                        active=lookup(self.target,key)
                        if active is None:
                            continue
                        if not active and not history:
                            self.pending.pop(key)
                            self.save_data("pending_upgrades",self.pending)
                            self._note(key,"客户端未接单，已释放候选",False)
                            continue
                        if (not history or not active or history.downloader!=task["downloader"]
                                or str(history.media_id)!=task["media"][1] or not isinstance(history.note,dict)
                                or not str(history.note.get("source","")).startswith("Subscribe|")
                                or int(json.loads(history.note["source"].split("|",1)[1])["id"])!=task["sid"]):
                            self._note(key,"客户端与下载历史不一致，保留待定")
                            continue
                        task["accepted"]=True
                        self.save_data("pending_upgrades",self.pending)
                    for h in sorted(upgrade.TransferHistoryOper().list_by_hash(key) or [],
                                    key=lambda row:row.id,reverse=True):
                        match=upgrade.locate({key:task},h.src) if h.src else None
                        if not match or match[-1].get("done"):
                            continue
                        if not match[-1].get("new_stamp") or not h.status:
                            self._note(key,"整理结果证据不足，等待人工复核")
                            break
                        if h.dest==match[-1]["library_path"]:
                            self._settle({"download_hash":key,"fileitem":SimpleNamespace(path=h.src)},True)
                            if key not in self.pending:
                                break
                except Exception:
                    self._note(key,"核对入库失败，保留任务和原文件")
