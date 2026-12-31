"""qB → TR 交接。进度用下载器标签恢复，内存只用于轮询和防止重发。"""
import json
import os
import re
from collections.abc import Mapping, Sequence
from hashlib import sha1, sha256
from pathlib import Path
from time import time
from typing import Dict, List, Tuple
from urllib.parse import urlsplit

from bencode import bdecode, bencode

from . import literal

VERIFY = "转移校验中"
ANNOUNCE = "转移待上报"
REVIEW = "转移待核对"
PAUSED = "转移已暂停"
MARK = "MP转移1/"
TRIAL = "MP退源1/"
PHASES = {VERIFY, ANNOUNCE}
PROTECT = {"勿转移", "保留", "勿删", "误删", "勿暂停"}
RUNNING = {"uploading", "stalledUP", "forcedUP"}
STOPPED = {"pausedUP", "stoppedUP"}
TARGET_FIELDS = ["hashString", "downloadDir", "files", "fileStats", "status", "error",
                 "percentDone", "leftUntilDone", "haveUnchecked", "labels", "addedDate", "trackerStats",
                 "haveValid", "startDate", "downloadedEver"]


class SelectionError(ValueError):
    """无法安全地转移文件选集。"""


def _source_selection(downloader, torrent_hash: str) -> Dict[str, Tuple[int, bool]]:
    """按完整相对路径记录大小和选择，不能用 qB 的列表位置推断 TR 的文件编号。"""
    selection = {}
    for item in downloader.get_files(tid=torrent_hash) or []:
        name, size, priority = item.get("name"), item.get("size"), item.get("priority")
        if (not isinstance(name, str) or not name or name in selection
                or type(size) is not int or size < 0 or type(priority) is not int or priority < 0):
            raise SelectionError("源文件清单不完整或存在重名")
        if priority and size and item.get("progress") != 1:
            raise SelectionError("源任务所选文件未完成")
        selection[name] = (size, priority > 0)
    if not any(wanted for _, wanted in selection.values()):
        raise SelectionError("未能获取有效的源文件选集")
    return selection


def _unwanted_files(info: dict, torrent_hash: str, selection: dict) -> List[int]:
    """从种子元数据映射到 TR 索引，省略、改名、大小不符时拒绝猜测。"""
    if sha1(bencode(info)).hexdigest() != torrent_hash.lower():
        raise SelectionError("种子文件与源任务哈希不符")
    root = info.get("name.utf-8") or info["name"]
    files = info.get("files")
    if files is None:
        files = [{"length": info["length"], "path": []}]
    unmatched = selection.copy()
    unwanted = []
    for index, item in enumerate(files):
        path = item.get("path.utf-8") or item["path"]
        name = "/".join([root, *path])
        source = unmatched.pop(name, None)
        if source is None or source[0] != item["length"]:
            raise SelectionError("源文件路径或大小与种子元数据不符")
        if not source[1]:
            unwanted.append(index)
    if unmatched:
        raise SelectionError("源文件数量与种子元数据不符")
    return unwanted


def _selection_verified(torrent, torrent_hash: str, directory: str, selection: dict, allowed_status=(0,)) -> bool:
    """仅在 TR 正在校验或排队校验时返回 False。其他不确定状态都保留源任务。"""
    files, stats = torrent.get("files"), torrent.get("fileStats")
    if (torrent.get("hashString") != torrent_hash or not torrent.get("downloadDir")
            or os.path.normpath(torrent.get("downloadDir")) != os.path.normpath(directory)
            or not files or not stats or len(files) != len(stats) or len(files) != len(selection)):
        raise SelectionError("目标任务、路径或文件清单不符")
    unmatched = selection.copy()
    complete = True
    for item, stat in zip(files, stats):
        expected = unmatched.pop(item.get("name"), None)
        if (expected is None or expected[0] != item.get("length")
                or expected[1] is not stat.get("wanted")):
            raise SelectionError("目标文件选集与源任务不符")
        if expected[1] and item.get("bytesCompleted") != expected[0]:
            complete = False
    status = torrent.get("status")
    if status in (1, 2):
        return False
    if (status not in allowed_status or not complete
            or torrent.get("leftUntilDone") != 0 or torrent.get("percentDone") != 1
            or torrent.get("haveUnchecked") != 0):
        raise SelectionError("目标状态异常、所选文件缺块或校验未通过")
    return True


def _tag(value):
    return {s.strip() for s in (value or "").replace("，", ",").split(",") if s.strip()}


def _urls(rows, key):
    # qB 的 DHT/PeX/LSD 占位行不是真正的 Tracker。不要把 URL 或密钥写到日志、标签中。
    urls = set()
    for row in rows or []:
        url = row.get(key)
        if key == "url" and (row.get("tier") == -1 or str(url).startswith("** [")):
            continue
        if not isinstance(url, str) or not urlsplit(url).hostname:
            raise SelectionError("Tracker 身份无法核对")
        urls.add(url)
    if not urls:
        raise SelectionError("缺少 Tracker，无法核实做种上报")
    return sorted(urls)


def _paths(plugin, save):
    if not save or not Path(save).is_absolute() or ".." in Path(save).parts:
        raise SelectionError("源目录无效")
    src, dst = plugin._frompath, plugin._topath
    if not src and not dst and not plugin._local_root:
        return Path(save), Path(save)
    if not src or not Path(src).is_absolute() or not Path(save).is_relative_to(src):
        raise SelectionError("源目录不在配置的根路径内")
    relative = Path(save).relative_to(src)
    target = Path(dst or src)
    local = Path(plugin._local_root or src)
    if any(not p.is_absolute() or ".." in p.parts for p in (target, local)):
        raise SelectionError("目录映射必须使用绝对路径")
    return target / relative, local / relative


def _files(local, selection):
    """同长度替换也要停止交接，校验前后检查文件身份，不读取整段媒体。"""
    identities = []
    for name, (length, wanted) in sorted(selection.items()):
        if not wanted:
            continue
        f = local / name
        if (Path(name).is_absolute() or ".." in Path(name).parts or f.is_symlink()
                or not f.is_file() or not f.resolve().is_relative_to(local.resolve())):
            raise SelectionError("选中文件缺失、临时文件未改名或路径越界")
        try:
            with f.open("rb") as fp:
                st = os.fstat(fp.fileno())
        except OSError:
            raise SelectionError("选中文件不可读") from None
        if st.st_size != length:
            raise SelectionError("选中文件实际长度不符")
        identities.append((st.st_dev, st.st_ino, st.st_mtime_ns))
    return identities


def _metainfo(root, tid, selection, trackers):
    path = Path(root) / f"{tid}.torrent"
    if not path.is_file():
        raise SelectionError("找不到源种子文件")
    content = path.read_bytes()
    metadata = bdecode(content)
    unwanted = _unwanted_files(metadata["info"], tid, selection)
    if not metadata.get("announce"):
        tiers = metadata.get("announce-list")
        if not tiers:
            resume = path.with_suffix(".fastresume")
            if not resume.is_file():
                raise SelectionError("没有 Tracker 备份")
            tiers = bdecode(resume.read_bytes()).get("trackers")
        if not tiers or not tiers[0]:
            raise SelectionError("Tracker 备份为空")
        metadata["announce"] = tiers[0][0]
        metadata["announce-list"] = tiers
        content = bencode(metadata)
    advertised = {url for tier in metadata.get("announce-list", []) for url in tier}
    advertised.add(metadata["announce"])
    if sorted(advertised) != trackers:
        raise SelectionError("源种子与实际 Tracker 不一致")
    return content, unwanted


def _tracker_time(target):
    return max((int(row.get("lastAnnounceTime") or 0)
                for row in target.get("trackerStats") or []), default=0)


def _duplicate_rejection(stat):
    # TR 4.0.5 即使在站点拒绝同种多客户端时也可能把 lastAnnounceSucceeded 置为 true。
    message = str(stat.get("lastAnnounceResult") or "").lower()
    return "cannot seed the same torrent" in message and "client" in message


def _invalid_ack(stat):
    """TR 可能在收到站点错误消息后仍标记成功。兼容未提供文本的旧接口。"""
    result = stat.get("lastAnnounceResult")
    return (stat.get("lastAnnounceSucceeded") is True and (
            stat.get("lastAnnounceTimedOut") or
            (result is not None and str(result).strip().lower() not in ("", "success"))))


def _archive_accepted(target):
    """历史交接要求每一条归档 Tracker 都有明确成功回执。"""
    stats = target.get("trackerStats")
    return bool(stats) and all(
        stat.get("lastAnnounceSucceeded") is True and stat.get("lastAnnounceTimedOut") is False
        and str(stat.get("lastAnnounceResult") or "").strip().lower() == "success"
        for stat in stats)


def _accepted(target, started, baseline):
    """上报必须来自本次启动。每个 Tracker 层至少一个成功响应，不能复用历史成功。"""
    tiers, success = set(), set()
    for row in target.get("trackerStats") or []:
        if _duplicate_rejection(row):
            return False
        tier = row.get("tier", row.get("announce"))
        tiers.add(tier)
        stamp = int(row.get("lastAnnounceTime") or 0)
        if stamp <= baseline or stamp < started:
            continue
        if _invalid_ack(row):
            return False
        if row.get("lastAnnounceSucceeded") is True:
            success.add(tier)
    return bool(tiers) and tiers == success and target.get("status") == 6 and target.get("error") == 0


def _trial_receipt(target, started, baseline, limit):
    """TR 可能在源端暂停前就发起上报。校验本次单 Tracker 请求的起止时间和明确成功回执。"""
    stats = target.get("trackerStats") or []
    if len(stats) != 1 or not _archive_accepted(target) or not _accepted(target, started + 1, baseline):
        return False
    row = stats[0]
    sent = int(row.get("lastAnnounceStartTime") or 0)
    return started < sent <= _tracker_time(target) <= started + limit


def _fingerprint(*values):
    return sha256(json.dumps(values, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


def _phase_label(key, proof, start=0, baseline=0):
    return f"{MARK}{key}/{start}/{baseline}" + (f"/{proof}" if proof else "")


def _marker(labels):
    marks = [label for label in labels if label.startswith(MARK)]
    phases = PHASES.intersection(labels)
    if not marks and not phases:
        return None
    if len(marks) != 1 or len(phases) != 1:
        raise SelectionError("临时标签不完整，等待人工核对")
    try:
        _, key, stamp, baseline, *extra = marks[0].split("/")
        if extra and (len(extra) != 1 or not re.fullmatch(r"[0-9a-f]{24}", extra[0])):
            raise ValueError
        start, old = int(stamp), int(baseline)
        if not key or min(start, old) < 0 or (start > 0) != (ANNOUNCE in phases):
            raise ValueError
        # 旧标记没有复制凭据，仍可按原流程交接，但不能据此认领目标标签。
        return key, start, old, extra[0] if extra else ""
    except (TypeError, ValueError):
        raise SelectionError("临时标签身份不完整") from None


def _hr(method, *args, **kwargs):
    from app.sdk.plugin import PluginManager
    return PluginManager().run_plugin_method("HitAndRun", method, *args, **kwargs)


def _source_index(rows):
    """qB 的原生返回值是 UserList。空结果和异常/残缺结果必须分开。"""
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes, bytearray)):
        raise SelectionError("源列表不可用，稍后重试")
    index = {}
    for row in rows:
        tid = row.get("hash") if isinstance(row, Mapping) else None
        if (not isinstance(tid, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", tid)
                or tid in index or type(row.get("added_on")) is not int or row["added_on"] <= 0
                or not row.get("state")):
            raise SelectionError("源列表身份不完整或重复，暂缓交接")
        index[tid] = row
    return index


class Handoff:
    """一次扫描的上下文。重载后从 TR 标签和两端实时快照恢复。"""

    def __init__(self, plugin, source, target, preview):
        self.p = plugin
        self.source = source
        self.target = target
        self.qb = source.instance
        self.tr = target.instance
        self.preview = preview
        self.budget = plugin._batch_size
        self.history = plugin._historical_hashes
        if plugin._scope:
            self.history = self.history.intersection(plugin._scope)
        # 删除 RPC 回执不明时，后续轮询不能继续重复发出同一请求。
        if not hasattr(plugin, "_unconfirmed_removals"):
            plugin._unconfirmed_removals = set()
        if not hasattr(plugin, "_path_repairs"):
            plugin._path_repairs = {}

    def assess(self, item):
        tags = _tag(item.get("tags"))
        if self.p._require_hr:
            try:
                result = _hr("assessment", self.source.name, item["hash"], item["added_on"])
            except Exception:
                result = None
            if not isinstance(result, dict) or result.get("can_transfer") is not True:
                raise SelectionError("等待考核或有效站点结论")
        elif tags & {"H&R", "H&R待核验"} or not tags & _tag(self.p._exempt_tags):
            raise SelectionError("缺少明确免考标签或仍然受保护")

    def copied_labels(self, item):
        """只核实本次新建时来自源端的标签。归属由 H&R 助手按源端记录判断。"""
        labels = set(self.p.source_labels(item, "qbittorrent"))
        labels.difference_update(self.p._torrent_tags)
        labels.difference_update(PHASES | {PAUSED, REVIEW, literal.LABEL})
        if self.p._remainoldcat:
            labels.discard("分类/" + (item.get("category") or "").strip())
        return sorted(s for s in labels if not s.startswith((MARK, TRIAL)))

    def inherit(self, source, row):
        key, _, _, proof = _marker(row.get("labels"))
        copied = self.copied_labels(source)
        # 交接中途可能重载并修改了保留标签的配置。不能用新配置推断旧目标的归属。
        evidence = {}
        if proof and proof == _fingerprint(key, copied):
            confirmed = set(copied).intersection(row.get("labels"))
            if confirmed:
                evidence["copied_labels"] = sorted(confirmed)
        self.live()
        if _hr("inherit_assessment", self.source.name, self.target.name, source["hash"],
               source["added_on"], row.get("addedDate"), **evidence) is not True:
            raise SelectionError("目标考核继承待确认，保留源任务")

    def historical(self, item):
        return (item["hash"] in self.history and self.p._added_after > 0
                and 0 < item["added_on"] <= self.p._added_after)

    def check_source(self, item):
        tags = _tag(item.get("tags"))
        if tags & (PROTECT | {REVIEW} | _tag(self.p._nolabels)):
            raise SelectionError("源任务有保护或排除标签")
        if not self.historical(item) and not _tag(self.p._includelabels).issubset(tags):
            raise SelectionError("缺少转移标签 " + self.p._includelabels)
        if not tags and not self.p._transferemptylabel:
            raise SelectionError("源任务没有标签")
        if self.p._includecategory and item.get("category") not in _tag(self.p._includecategory):
            raise SelectionError("源分类不在范围内")
        if any(Path(item.get("save_path") or "").is_relative_to(root.strip())
               for root in (self.p._nopaths or "").splitlines() if root.strip()):
            raise SelectionError("源目录在排除范围内")
        if (item.get("progress") != 1 or item.get("amount_left") != 0
                or not item.get("added_on") or not item.get("save_path")):
            raise SelectionError("源任务未完成或缺少身份信息")
        if item.get("state") not in RUNNING | STOPPED:
            raise SelectionError("源端没有处于做种状态")
        trials = [tag for tag in tags if tag.startswith(TRIAL)]
        if trials and (len(trials) != 1 or PAUSED in tags or not self.historical(item)):
            raise SelectionError("历史交接标签或名单已变化，保留源任务")
        if (PAUSED in tags or bool(trials)) != (item.get("state") in STOPPED):
            raise SelectionError("源端手动暂停或临时标签与状态冲突")

    def source_rows(self, ids):
        rows, error = self.qb.get_torrents(ids=ids)
        if error is not False:
            raise SelectionError("无法读取源任务，稍后重试")
        index = _source_index(rows)
        if ids is not None and index.keys() - set(ids):
            raise SelectionError("源端返回了未请求的任务，暂缓交接")
        return index

    def read_source(self, tid):
        rows = self.source_rows([tid])
        if tid not in rows:
            raise SelectionError("来源消失或暂时不可用，等待复查")
        return rows[tid]

    def snapshot(self, item):
        self.check_source(item)
        tid = item["hash"]
        directory, local = _paths(self.p, item["save_path"])
        selection = _source_selection(self.qb, tid)
        trackers = _urls(self.qb.qbc.torrents_trackers(torrent_hash=tid), "url")
        key = _fingerprint(self.source.name, self.target.name, tid, item["added_on"],
                           item["save_path"], str(directory), item.get("category"),
                           sorted(s for s in _tag(item.get("tags")) if s != PAUSED and not s.startswith(TRIAL)), selection,
                           _files(local, selection), trackers)
        return key, str(directory), selection, trackers

    def refresh(self, tid, expected, *, paused, assess=True):
        item = self.read_source(tid)
        if (item.get("state") in STOPPED) != paused or self.snapshot(item) != expected:
            raise SelectionError("源任务状态、标签、选集、文件或身份变化")
        if assess:
            self.assess(item)
        return item

    def target_row(self, tid):
        row = self.tr.trc.get_torrent(tid, arguments=TARGET_FIELDS)
        if (row.get("hashString") != tid or not row.get("addedDate")
                or not isinstance(row.get("labels"), list)):
            raise SelectionError("目标任务身份或标签不完整")
        if set(row.get("labels")) & (PROTECT | {REVIEW}):
            raise SelectionError("目标任务受保护或等待人工核对")
        return row

    @staticmethod
    def verified(row, expected, statuses):
        _, directory, selection, trackers = expected
        if _urls(row.get("trackerStats"), "announce") != trackers:
            raise SelectionError("目标 Tracker 与源任务不一致")
        return _selection_verified(row, row.get("hashString"), directory, selection, statuses)

    def live(self):
        if self.preview or self.p._event.is_set():
            raise SelectionError("只读预览或插件已停用")

    def label_target(self, row, additions):
        """紧贴写操作重读，保留其他插件及手动添加的普通标签。"""
        tid = row.get("hashString")
        before = self.target_row(tid)
        if (before.get("addedDate") != row.get("addedDate")
                or before.get("status") != row.get("status")
                or _marker(before.get("labels")) != _marker(row.get("labels"))):
            raise SelectionError("目标身份或状态已变化，取消写入")
        labels = {s for s in before.get("labels") if not s.startswith(MARK)
                  and s not in PHASES and s != literal.LABEL}
        labels.update(additions)
        self.live()
        self.tr.trc.change_torrent(ids=[tid], labels=sorted(labels))
        actual = self.tr.trc.get_torrent(tid, arguments=["hashString", "labels", "addedDate"])
        if (actual.get("hashString") != tid or actual.get("addedDate") != row.get("addedDate")
                or set(actual.get("labels") or []) != labels):
            raise SelectionError("未能确认目标标签写入")

    def mark_pause(self, tid, remove=False):
        self.live()
        method = self.qb.qbc.torrents_remove_tags if remove else self.qb.qbc.torrents_add_tags
        method(torrent_hashes=tid, tags=PAUSED)
        if (PAUSED in _tag(self.read_source(tid).get("tags"))) == remove:
            raise SelectionError("未能确认源端暂停标记")

    def rollback(self, row, expected):
        """只停本次启动的目标。停机回读和源端身份核实缺一不可。"""
        tid = row.get("hashString")
        marker = _marker(row.get("labels"))
        if not marker or marker[0] != expected[0]:
            raise SelectionError("目标归属不清，暂缓恢复")
        self.refresh(tid, expected, paused=True, assess=False)
        before = self.target_row(tid)
        if (_marker(before.get("labels")) != marker or before.get("addedDate") != row.get("addedDate")
                or before.get("status") != row.get("status")):
            raise SelectionError("目标状态变化，暂缓恢复")
        if row.get("status") != 0:
            self.live()
            self.tr.stop_torrents(ids=[tid])
            stopped = self.target_row(tid)
            if (stopped.get("status") != 0 or _marker(stopped.get("labels")) != marker
                    or stopped.get("addedDate") != row.get("addedDate")):
                raise SelectionError("目标停止尚未确认，禁止双端启动")
            row = stopped
        self.refresh(tid, expected, paused=True, assess=False)
        self.live()
        self.qb.start_torrents(ids=[tid])
        current = self.read_source(tid)
        if current.get("state") not in RUNNING | {"queuedUP"}:
            raise SelectionError("未确认源端恢复，等待人工核对")
        self.mark_pause(tid, remove=True)
        self.label_target(row, {REVIEW})
        self.p._pending.discard(tid)
        return "目标启动或上报失败，已停止目标并恢复源端，等待人工核对"

    def remove_source(self, tid, added):
        key = self.source.name, self.target.name, tid, added
        self.p._unconfirmed_removals.add(key)
        if self.qb.delete_torrents(delete_file=False, ids=[tid]) is True:
            # qB 确认收到指令和任务从列表消失之间可能有短暂延迟。只读回，不重发。
            for attempt in range(6):
                if attempt and self.p._event.wait(0.2):
                    break
                indexed = self.source_rows([tid])
                if not indexed:
                    indexed = self.source_rows(None)
                    if tid not in indexed:
                        self.p._unconfirmed_removals.discard(key)
                        return
                if indexed[tid]["added_on"] != added:
                    break
        raise SelectionError("源任务移除未确认，保留现场等待人工核对")

    def complete(self, row, expected, started, baseline, *, duplicate=False, observed_site=None, trial=None):
        tid = row.get("hashString")
        if duplicate and not trial and self.budget <= 0:
            return "达到本批上限，等待下一轮"
        if not duplicate:
            source = self.refresh(tid, expected, paused=True)
            if self.p._require_hr:
                self.inherit(source, row)
        # 上报通过后，在移除前重新确认身份、最新状态、标签和完整性。
        current = self.target_row(tid)
        if (current.get("addedDate") != row.get("addedDate")
                or _marker(current.get("labels")) != _marker(row.get("labels"))
                or not self.verified(current, expected, (6,))
                or not _accepted(current, started, baseline)
                or (trial and not _trial_receipt(current, started, baseline, self.p._announce_timeout))):
            raise SelectionError("移除源任务前目标状态改变，保留源任务")
        if self.p._deletesource:
            source = self.refresh(tid, expected, paused=bool(trial) or not duplicate, assess=not duplicate)
            if duplicate:
                if self.historical(source) and not _archive_accepted(current):
                    raise SelectionError("归档端上报状态变化，暂缓历史交接")
                if trial and trial not in _tag(source.get("tags")):
                    raise SelectionError("历史交接标记已变化，暂缓去重")
                if self.check_duplicate(source, current, expected[3], stopped=bool(trial)) != observed_site:
                    raise SelectionError("站点归属已变化，暂缓去重")
                # 与新建共用本轮名额。请求超时也可能已执行，不能退还名额。
                if not trial:
                    self.budget -= 1
            self.live()
            self.remove_source(tid, source["added_on"])
        elif not duplicate:
            self.mark_pause(tid, remove=True)
        if not duplicate:
            self.label_target(current, {"转移做种"})
        self.p._pending.discard(tid)
        if trial:
            self.p._history_pending.discard(tid)
        self.p._duplicates.pop(tid, None)
        self.p.record_handoff(self.source, self.target, tid, tid, created_target=not duplicate,
                              source_added_at=source["added_on"], target_added_at=current.get("addedDate"))
        return "上报成功，已移除源任务，保留数据" if self.p._deletesource else "上报成功，源端保留暂停任务"

    def report(self, expected, row):
        tid = row.get("hashString")
        key, started, old, _ = _marker(row.get("labels"))
        if key != expected[0] or not started:
            raise SelectionError("交接标签与当前来源不一致")
        if (row.get("status") not in (5, 6) or row.get("error") != 0
                or row.get("leftUntilDone") != 0):
            return self.rollback(row, expected)
        if not self.verified(row, expected, (5, 6)):
            raise SelectionError("目标仍在校验")
        if _accepted(row, started, old):
            return self.complete(row, expected, started, old)
        rejected = any(int(r.get("lastAnnounceTime") or 0) >= max(started, old + 1)
                       and (r.get("lastAnnounceSucceeded") is False or _duplicate_rejection(r) or _invalid_ack(r))
                       for r in row.get("trackerStats") or [])
        if rejected or time() - started >= self.p._announce_timeout:
            return self.rollback(row, expected)
        return "等待本次做种上报成功"

    def restore_literal(self, row, expected):
        """临时授权只存在于本次插件实例。未确认的改名不能重发，也不能复用改名前的校验。"""
        tid = row.get("hashString")
        key, directory, selection, trackers = expected
        state = self.p._path_repairs.get(tid)
        if (not state or literal.LABEL not in row.get("labels") or state[:3] !=
                (key, row.get("addedDate"), frozenset(row.get("labels")))):
            raise SelectionError("原名核验缺少本次新建凭据，保留两端等待核对")
        if row.get("status") in (1, 2):
            return "等待 Transmission 完成原名路径校验"
        paths = literal.plan(selection)
        if not paths or self.preview:
            raise SelectionError("等待原名路径核验")

        def confirm():
            source = self.refresh(tid, expected, paused=False)
            _, local = _paths(self.p, source["save_path"])
            literal.check_disk(self.tr.trc, self.p._incomplete_mapping, local, selection, paths)
            current = self.target_row(tid)
            if (current.get("addedDate") != state[1] or frozenset(current.get("labels")) != state[2]
                    or current.get("downloadDir") != directory
                    or _urls(current.get("trackerStats"), "announce") != trackers):
                raise SelectionError("原名核验期间目标身份或目录变化，保留源任务")
            return current, literal.needs_restore(current, selection, paths)

        current, repair = confirm()
        if repair:
            if state[3] != "new":
                raise SelectionError("原名恢复尚未确认，不重复改名")
            self.live()
            self.p._path_repairs[tid] = (*state[:3], "sent")
            literal.restore(self.tr.trc, tid, paths)
            restored, repair = confirm()
            if repair or restored.get("haveValid") != 0:
                raise SelectionError("目标原名映射未通过回读，保留源任务")
            self.live()
            self.tr.trc.verify_torrent(ids=[tid])
            self.p._path_repairs[tid] = (*state[:3], "checking")
            return "已恢复原名，等待 Transmission 重新校验"
        if (state[3] == "sent" or not self.verified(current, expected, (0,))
                or current.get("haveValid") != sum(size for size, _ in selection.values())):
            raise SelectionError("原名文件尚未完整校验，保留源任务")
        self.label_target(current, {VERIFY, _phase_label(key, _marker(current.get("labels"))[3])})
        self.p._path_repairs.pop(tid, None)
        return self.handover(self.target_row(tid), expected)

    def handover(self, row, expected):
        tid = row.get("hashString")
        key, started, _, proof = _marker(row.get("labels"))
        if key != expected[0]:
            raise SelectionError("来源、文件或选集变化，等待人工核对")
        if literal.LABEL in row.get("labels") or tid in self.p._path_repairs:
            return self.restore_literal(row, expected)
        if started:
            self.refresh(tid, expected, paused=True, assess=False)
            if self.preview:
                return "等待本次做种上报成功"
            return self.report(expected, row)
        if row.get("error") != 0:
            raise SelectionError("目标报告异常，保留源任务")
        if not self.verified(row, expected, (0,)):
            return "等待 Transmission 校验"
        item = self.read_source(tid)
        try:
            self.assess(item)
        except SelectionError:
            if PAUSED in _tag(item.get("tags")) and not self.preview:
                return self.rollback(row, expected)
            raise
        if not self.p._autostart:
            self.p._pending.discard(tid)
            return "目标校验通过，自动启动已关闭，保留源端做种"
        if self.preview:
            return "校验通过，拟暂停源端后交接"
        if PAUSED not in _tag(item.get("tags")):
            self.refresh(tid, expected, paused=False)
            self.live()
            self.qb.stop_torrents(ids=[tid])
            stopped = self.read_source(tid)
            for _ in range(5):
                if stopped.get("state") in STOPPED or self.p._event.wait(0.2):
                    break
                stopped = self.read_source(tid)
            if stopped.get("state") not in STOPPED or stopped["added_on"] != item["added_on"]:
                raise SelectionError("未确认源端停止，不启动目标")
            self.mark_pause(tid)
        paused = self.refresh(tid, expected, paused=True, assess=False)
        row = self.target_row(tid)
        try:
            self.assess(paused)
        except SelectionError:
            return self.rollback(row, expected)
        if (_marker(row.get("labels")) != (key, 0, 0, proof) or row.get("error") != 0
                or not self.verified(row, expected, (0,))):
            raise SelectionError("暂停源端后目标状态变化，暂缓交接")
        # 先落下本次上报时间界线，再启动。最窄的崩溃窗口会走停机回读及安全恢复。
        marker = _phase_label(key, proof, int(time()), _tracker_time(row))
        self.label_target(row, {ANNOUNCE, marker})
        self.live()
        try:
            self.tr.start_torrents(ids=[tid])
        except Exception:
            # RPC 超时不代表请求没有执行，依据回读判断是否需要停机。
            pass
        actual = self.target_row(tid)
        if (actual.get("addedDate") != row.get("addedDate") or marker not in actual.get("labels")):
            raise SelectionError("启动后目标身份改变")
        return self.report(expected, actual)

    def check_duplicate(self, item, row, trackers, *, stopped=False):
        """既有目标没有继承关系，双方各自取得本次任务的转移许可。"""
        if (item.get("state") not in (STOPPED if stopped else {"stalledUP"}) or item.get("force_start") is not False
                or any(item.get(k) != 0 for k in ("upspeed", "dlspeed", "num_leechs"))):
            raise SelectionError("源端仍有活动、强制做种或状态不明，暂缓去重")
        historical = self.historical(item)
        if historical and (not self.p._require_hr or type(item.get("downloaded")) is not int
                           or item["downloaded"] != 0):
            raise SelectionError("历史退源需要零下载记录和考核核验")
        source_tags, target_tags = _tag(item.get("tags")), set(row.get("labels"))
        protected = PROTECT | PHASES | {PAUSED, REVIEW, "H&R", "H&R待核验", "待恢复", "待校验", "待核验"}
        if self.p._require_hr:
            names = _hr("protection_tags")
            if not isinstance(names, list) or not names or not all(isinstance(n, str) and n for n in names):
                raise SelectionError("未取得考核保护标签，暂缓去重")
            protected.update(names)
        allowed_on_archive = {"H&R"} if historical else set()
        if historical and (target_tags & set(names)) - {"H&R", "H&R待核验"}:
            confirmed = _hr("confirmed_protection_tag")
            if confirmed in names and confirmed not in PROTECT | PHASES | {PAUSED, REVIEW, "H&R待核验", "待恢复", "待校验", "待核验"}:
                allowed_on_archive.add(confirmed)
        target_protected = protected - allowed_on_archive
        if (source_tags & protected or target_tags & target_protected
                or any(tag.startswith(MARK) for tag in source_tags)
                or any(tag.startswith((MARK, TRIAL)) for tag in target_tags)):
            raise SelectionError("源端或已有目标受保护，暂缓去重")
        if not self.p._require_hr:
            self.assess(item)
            return
        # verified 已逐一比对两端完整 Tracker，按同一组域名核验两端站点。
        sid = _hr("tracker_site", [urlsplit(url).hostname for url in trackers])
        if type(sid) is not int or sid <= 0:
            raise SelectionError("无法确认同一启用站点，暂缓去重")
        if not (allowed_on_archive & target_tags) and self.both_permitted(item, row, sid):
            return sid
        # 仅允许退出指定历史来源。归档端的 H&R 保留，不把该结论用作任何一端的清理许可。
        if historical:
            result = _hr("duplicate_exit", self.source.name, self.target.name, item["hash"],
                         item["added_on"], row.get("addedDate"), sid)
            if (isinstance(result, dict) and result.get("allowed") is True and result.get("owned") == []
                    and type(result.get("valid_until")) in (int, float)
                    and time() < result["valid_until"] < float("inf")):
                return sid
        raise SelectionError("考核许可缺失或失效，暂缓去重")

    def both_permitted(self, item, row, sid):
        valid_until = float("inf")
        for name, added in ((self.source.name, item["added_on"]), (self.target.name, row.get("addedDate"))):
            result = _hr("assessment", name, item["hash"], added, [sid])
            if (not isinstance(result, dict) or result.get("fresh") is not True
                    or result.get("can_transfer") is not True or result.get("state") not in ("clear", "released")
                    or type(result.get("valid_until")) not in (int, float)
                    or not 0 < result["valid_until"] < float("inf")):
                return False
            valid_until = min(valid_until, result["valid_until"])
        return valid_until > time()

    @staticmethod
    def conflict(row):
        """仅接受明确的单站多客户端拒绝。超时、鉴权失败和本地文件错误不授权停源。"""
        trackers = row.get("trackerStats") or []
        if len(trackers) != 1 or row.get("error") not in (0, 1, 2):
            return False
        stat = trackers[0]
        return stat.get("lastAnnounceTimedOut") is False and _duplicate_rejection(stat)

    def begin_trial(self, item, row, expected):
        """只让出明确冲突的空闲源。既有 TR 保持运行，等它按站点间隔自然上报。"""
        tid = item["hash"]
        sid = self.check_duplicate(item, row, expected[3])
        if self.preview:
            return "历史重复，拟短暂停空闲源，等待归档端自然上报"
        if self.budget <= 0:
            return "达到本批上限，等待下一轮"
        live = self.refresh(tid, expected, paused=False, assess=False)
        current = self.target_row(tid)
        if (current.get("addedDate") != row.get("addedDate") or not self.conflict(current)
                or not self.verified(current, expected, (6,))
                or self.check_duplicate(live, current, expected[3]) != sid):
            raise SelectionError("目标或站点状态变化，暂缓历史交接")
        upcoming = current.get("trackerStats")[0].get("nextAnnounceTime") or 0
        now = int(time())
        if not 5 <= upcoming - now <= self.p._announce_timeout - 10:
            return "归档端下次上报时间不明或超出等待窗口，保持源做种"
        baseline = _tracker_time(current)
        # 先写身份标记，再停源。重启只认名单中本次任务的标记，永不认领普通暂停。
        tag = f"{TRIAL}{expected[0]}/{current.get('addedDate')}/{sid}/{now}/{baseline}"
        self.live()
        self.budget -= 1
        self.p._history_pending.add(tid)
        try:
            self.qb.qbc.torrents_add_tags(torrent_hashes=tid, tags=tag)
            tagged = self.read_source(tid)
            tags = _tag(tagged.get("tags"))
            clean = dict(tagged, tags=", ".join(tags - {tag}))
            current = self.target_row(tid)
            if (tag not in tags or self.snapshot(clean) != expected
                    or current.get("addedDate") != row.get("addedDate") or not self.conflict(current)
                    or _tracker_time(current) != baseline or not self.verified(current, expected, (6,))
                    or current.get("trackerStats")[0].get("nextAnnounceTime") != upcoming or upcoming <= time()
                    or self.check_duplicate(clean, current, expected[3]) != sid):
                raise SelectionError("未确认历史交接标记或身份已变化，不暂停")
        except Exception:
            # 未发出停源指令，尤其不能接管此刻恰好被手动暂停的任务。
            self.live()
            self.qb.qbc.torrents_remove_tags(torrent_hashes=tid, tags=tag)
            self.p._history_pending.discard(tid)
            raise
        self.live()
        self.qb.stop_torrents(ids=[tid])
        for _ in range(6):
            stopped = self.read_source(tid)
            if stopped["state"] in STOPPED and self.snapshot(stopped) == expected:
                return "历史重复，已暂停空闲源，等待归档端自然上报"
            if self.p._event.wait(0.2):
                break
        return "源端停止尚未确认，等待复核"

    def restore_trial(self, tid, tag, key):
        """只恢复自己暂停且身份、选集、源文件未变的任务，留待核对标签防止反复停源。"""
        source = self.read_source(tid)
        if tag not in _tag(source.get("tags")):
            raise SelectionError("历史交接标记缺失，请人工核对")
        if source["state"] in STOPPED:
            if self.snapshot(source)[0] != key:
                raise SelectionError("源任务身份已变化，请人工核对")
            self.live()
            self.qb.start_torrents(ids=[tid])
            source = self.read_source(tid)
        if (source["state"] not in RUNNING | {"queuedUP"} or tag not in _tag(source.get("tags"))):
            raise SelectionError("未能确认源端恢复，稍后复查")
        self.live()
        self.qb.qbc.torrents_add_tags(torrent_hashes=tid, tags=REVIEW)
        if not {REVIEW, tag}.issubset(_tag(self.read_source(tid).get("tags"))):
            raise SelectionError("未确认源端待核对标签，保留现场")
        self.live()
        self.qb.qbc.torrents_remove_tags(torrent_hashes=tid, tags=tag)
        self.p._history_pending.discard(tid)
        return "历史交接未完成，源端已运行，等待人工核对"

    def poll_trial(self, source, tag):
        tid = source["hash"]
        _, key, added, site, started, baseline = tag.split("/")
        added, site, started, baseline = map(int, (added, site, started, baseline))
        removal = self.source.name, self.target.name, tid, source["added_on"]
        if removal in self.p._unconfirmed_removals:
            raise SelectionError("移除结果不明，保留现场等待人工核对")
        if source["state"] in RUNNING | {"queuedUP"}:
            return self.restore_trial(tid, tag, key)
        expected = self.snapshot(source)
        if (not self.historical(source) or key != expected[0] or source["state"] not in STOPPED
                or min(added, site, started) <= 0 or baseline < 0 or started > time()):
            raise SelectionError("历史交接标记或来源变化，请人工核对")
        try:
            row = self.target_row(tid)
            if (self.p._deletesource and self.p._require_hr and row.get("addedDate") == added
                    and self.verified(row, expected, (6,)) and not _marker(row.get("labels"))
                    and self.check_duplicate(source, row, expected[3], stopped=True) == site):
                if _trial_receipt(row, started, baseline, self.p._announce_timeout):
                    return self.complete(row, expected, started, baseline, duplicate=True,
                                         observed_site=site, trial=tag)
                if (_tracker_time(row) == baseline and self.conflict(row)
                        and time() - started < self.p._announce_timeout):
                    return "历史重复，等待归档端自然上报"
        except Exception:
            # 删除回执丢失时绝不再操作源端。其余核验失败退回原有做种状态。
            if removal in self.p._unconfirmed_removals:
                raise
        return self.restore_trial(tid, tag, key)

    def poll_trials(self):
        p = self.p
        ids = self.history if p._discover else p._history_pending
        if not ids or self.preview:
            return set()
        sources = self.source_rows(sorted(ids))
        handled = set()
        p._history_pending = set()
        for tid, item in sources.items():
            tags = [s for s in _tag(item.get("tags")) if s.startswith(TRIAL)]
            if not tags or tid not in self.history:
                continue
            handled.add(tid)
            self.budget -= 1
            p._history_pending.add(tid)
            try:
                if len(tags) != 1:
                    raise SelectionError("存在多个历史交接标记，请人工核对")
                outcome = self.poll_trial(item, tags[0])
            except SelectionError as err:
                outcome = str(err)
            except Exception as err:
                outcome = f"历史交接待复核（{type(err).__name__}）"
            p.note(tid, item.get("name") or "", outcome)
        return handled

    def existing(self, row, expected, item):
        """既有 TR 不加临时标签、不暂停、不修改。新上报前不移除源。"""
        tid = row.get("hashString")
        if not self.verified(row, expected, (0, 5, 6)) or row.get("status") != 6:
            return "已有同哈希目标，校验、排队或手动暂停中，保持不动"
        historical = self.historical(item)
        if historical and not self.p._require_hr:
            return "历史交接需要 H&R 助手核对两端"
        if not self.p._deletesource or (not historical and not self.p._deleteduplicate):
            return "已存在同选集目标，移除重复源任务未授权"
        if historical and self.conflict(row):
            return self.begin_trial(item, row, expected)
        if row.get("error") != 0 or (historical and not _archive_accepted(row)):
            raise SelectionError("已有目标上报异常，保留源任务")
        sid = self.check_duplicate(item, row, expected[3])
        if self.preview:
            return "同哈希和选集，仍需等下一次成功上报"
        # 重启后重新观察，历史上报及用户替换过的任务不能授权去重。
        observation = self.p._duplicates.get(tid)
        identity = expected[0], row.get("addedDate"), sid
        if not observation or observation[0] != identity:
            self.p._duplicates[tid] = identity, int(time()), _tracker_time(row)
        elif _accepted(row, observation[1], observation[2]):
            return self.complete(row, expected, observation[1], observation[2], duplicate=True, observed_site=sid)
        return "已有目标，等待下一次成功上报"

    def process(self, item, target):
        tid = item["hash"]
        if len(tid) != 40 or any(c not in "0123456789abcdef" for c in tid):
            raise SelectionError("需要完整的 v1 种子哈希")
        if (self.source.name, self.target.name, tid, item.get("added_on")) in self.p._unconfirmed_removals:
            raise SelectionError("源任务移除未确认，保留现场等待人工核对")
        self.check_source(item)
        if target is not None and REVIEW in target.get("labels", []):
            raise SelectionError("目标等待人工核对")
        marker = _marker(target.get("labels")) if target is not None else None
        if not marker:
            cutoff = getattr(self.p, "_added_after", 0)
            if tid in self.history:
                if not self.historical(item) or target is None:
                    raise SelectionError("名单仅限起点及以前且归档端已有的任务，不自动添加")
                if any(s.startswith(TRIAL) for s in _tag(item.get("tags"))):
                    raise SelectionError("已有历史交接标签，等待复核")
            elif cutoff and (cutoff < 0 or (item.get("added_on") or 0) <= cutoff):
                raise SelectionError("上线前已有任务，仅保留观察")
            if PAUSED in _tag(item.get("tags")):
                raise SelectionError("缺少对应的目标交接标记")
            if target is None:
                self.assess(item)
        if marker and not marker[1] and target.get("status") in (1, 2):
            return "等待 Transmission 校验"
        expected = self.snapshot(item)
        if target is not None:
            row = self.target_row(tid)
            if _marker(row.get("labels")) != marker or row.get("addedDate") != target.get("addedDate"):
                raise SelectionError("目标标签或身份已变化")
            if not marker:
                return self.existing(row, expected, item)
            return self.handover(row, expected)
        key, directory, selection, trackers = expected
        content, unwanted = _metainfo(self.p._fromtorrentpath, tid, selection, trackers)
        paths = literal.plan(selection)
        if self.preview:
            return f"拟暂停添加至 {directory}，勾选 {len(selection)-len(unwanted)}/{len(selection)} 个文件"
        if self.budget <= 0:
            return "达到本批上限，等待下一轮"
        self.p._duplicates.pop(tid, None)
        source = self.refresh(tid, expected, paused=False)
        # 在写入前再次确认空结果，并要求回读本次写入的标签，防止接管并发添加的同哈希任务。
        rows, error = self.tr.get_torrents(ids=[tid])
        if error or rows is None or rows:
            raise SelectionError("目标已存在或查询异常，取消添加")
        if paths:
            _, local = _paths(self.p, source["save_path"])
            literal.check_disk(self.tr.trc, self.p._incomplete_mapping, local, selection, paths)
        self.live()
        self.budget -= 1
        self.p._pending.add(tid)
        copied = self.copied_labels(source) if self.p._require_hr else []
        proof = _fingerprint(key, copied) if copied else ""
        marker = _phase_label(key, proof)
        markers = [VERIFY, marker] + ([literal.LABEL] if paths else [])
        added = self.p.add_paused(self.target, content, directory, source, unwanted, markers)
        if added != tid:
            raise SelectionError("添加结果不确定，待回读核对")
        target = self.target_row(tid)
        if (_marker(target.get("labels")) != (key, 0, 0, proof)
                or not set(copied).issubset(target.get("labels"))):
            raise SelectionError("未确认本次新建，禁止接管")
        if paths:
            if literal.LABEL not in target.get("labels"):
                raise SelectionError("缺少原名核验标记，保留源任务")
            self.p._path_repairs[tid] = (key, target.get("addedDate"), frozenset(target.get("labels")), "new")
        return self.handover(target, expected)

    def orphaned(self, pending, sources, resume):
        """已完成列表会漏掉校验、下载和异常的源任务，只有两次查询一致才确认孤立。"""
        missing = pending - sources.keys()
        if not missing:
            return set()
        # 恢复轮询本身就是按哈希、不限状态的查询。
        targeted = {} if resume else self.source_rows(sorted(missing))
        all_sources = self.source_rows(None)
        if (targeted.keys() != missing.intersection(all_sources)
                or any(h not in all_sources or all_sources[h]["added_on"] != row["added_on"]
                       for h, row in (sources | targeted).items())):
            raise SelectionError("源任务清单不一致，暂缓交接")
        return missing - all_sources.keys()

    def scan(self, resume=False):
        p = self.p
        if not resume and not self.preview:
            p._history_pending = set(self.history)
        handled = self.poll_trials()
        # 正常轮询只拉取待校验的轻量字段。重启后和每次定时扫描均按标签重建。
        ids = sorted(p._pending) if resume and not p._discover else None
        if ids == []:
            return
        targets = self.tr.trc.get_torrents(
            ids=ids, arguments=["hashString", "status", "addedDate", "labels"])
        if targets is None or any(not row.get("hashString") or not isinstance(row.get("labels"), list)
                                  for row in targets):
            raise SelectionError("目标任务列表无法确认，暂缓交接")
        targets = {row.get("hashString"): row for row in targets}
        pending = {tid for tid, row in targets.items() if PHASES.intersection(row.get("labels"))}
        if p._scope:
            pending.intersection_update(p._scope)
        if resume and not pending:
            p._pending.clear()
            p._discover = False
            return
        sources = self.source_rows(sorted(pending)) if resume else _source_index(self.qb.get_completed_torrents())
        orphaned = self.orphaned(pending, sources, resume)
        if p._scope:
            sources = {h: row for h, row in sources.items() if h in p._scope}
        for tid in handled:
            sources.pop(tid, None)
        p._pending = pending - orphaned
        self.budget -= sum(targets[tid].get("status") in (1, 2)
                           or ANNOUNCE in targets[tid].get("labels") for tid in p._pending)
        p._discover = False
        if not resume:
            p._results = {k: v for k, v in p._results.items() if k in handled}
            p._duplicates = {k: v for k, v in p._duplicates.items() if k in sources and k in targets}
        for tid in sorted(orphaned):
            p.note(tid, "", "已确认源任务不存在，目标交接标签保留待核对，不占用批次名额")
        for tid in sorted(p._pending - sources.keys()):
            p.note(tid, "", "源端不在完成列表，保留交接名额等待复查")
        # 先处理在途交接，避免因其它候选较多拖延源端恢复。
        order = sorted(sources, key=lambda key: key not in pending)
        for tid in order:
            if p._event.is_set():
                break
            item = sources[tid]
            try:
                outcome = self.process(item, targets.get(tid))
            except (SelectionError, literal.LiteralError) as err:
                # 已确认的选集冲突、缺块等不必每 30 秒读盘，下次定时全量检查再核实。
                if tid in pending and VERIFY in targets[tid].get("labels", []):
                    p._pending.discard(tid)
                outcome = str(err)
            except Exception as err:
                # RPC 错误原文可能包含密钥，不对外显示。
                outcome = f"读取或交接异常，保留源任务并重试（{type(err).__name__}）"
            p.note(tid, item.get("name") or "", outcome)
