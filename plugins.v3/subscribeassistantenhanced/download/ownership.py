"""在监控认定手删前核实下载器归属。只读，不改任何下载器或其他插件的配置。"""
from pathlib import Path
import re

from ..cleanup.subscription import SubscriptionCleanup


_TRANSFERRING = {"转移校验中", "转移待上报", "转移待核对", "转移已暂停"}
_PROTECTED = _TRANSFERRING | {"H&R", "H&R待核验", "保留", "勿删", "勿转移", "辅种", "刷流", "转移做种"}


def _field(row, key, default=None):
    return row.get(key, default) if isinstance(row, dict) else getattr(row, key, default)


def _selected(row, *, complete):
    files = row.get("files")
    if not files:
        return {}
    selected = {}
    for item in files:
        if item.get("selected") is False:
            continue
        name, size, path = item.get("name"), item.get("size"), item.get("path")
        if (item.get("selected") is not True or not name or name in selected
                or type(size) is not int or size < 0 or not path or not Path(path).is_absolute()):
            return {}
        if complete:
            actual = Path(path)
            if (item.get("complete") is not True or not actual.is_file()
                    or actual.is_symlink() or actual.stat().st_size != size):
                return {}
        selected[name] = [size, str(path)]
    return selected


def _checked_library(rows, task, tid):
    """成功记录必须仍指向本地成品，剧集逐集匹配。旧下载与当前选集不明时仅保留。"""
    selected = task.get("source_selection") or {}
    targets = {int(i) for i in task.get("episodes") or []}
    covered = set()
    sources = set()
    for record in rows:
        if (_field(record, "status") is not True or _field(record, "download_hash") != tid
                or (_field(record, "dest_storage") or "local") != "local"):
            continue
        fileitem = _field(record, "dest_fileitem") or {}
        dest = _field(record, "dest") or _field(fileitem, "path")
        if not dest or not Path(dest).is_absolute() or not Path(dest).is_file():
            continue
        size = Path(dest).stat().st_size
        if size <= 0 or _field(fileitem, "size") not in (None, 0, size):
            continue
        src = _field(record, "src") or _field(_field(record, "src_fileitem"), "path")
        if src:
            sources.add(str(src))
        covered.update(SubscriptionCleanup._history_episode_numbers(record))
    if targets:
        return targets.issubset(covered)
    return bool(selected) and all(path in sources for _, path in selected.values())


class Ownership:
    """同一轮允许跨下载器核实，任何不确定性均不授权手删善后。"""

    def __init__(self, downloaders, archive, lookup, history, review_only=True):
        self.downloaders = tuple(dict.fromkeys(downloaders or []))
        self.archive = archive
        self.lookup = lookup
        self.history = history
        self.review_only = review_only is not False
        self.results = {}

    def note(self, tid, reason):
        # 仅在运行期显示最近的处理依据，避免每轮把相同状态写回数据库。
        if len(self.results) >= 500 and tid not in self.results:
            self.results.pop(next(iter(self.results)))
        self.results[tid] = reason

    def selection(self, downloader, tid):
        """原端仍可见时记录实际选集。后续不能只按哈希将不同选集算成同一任务。"""
        if downloader not in self.downloaders:
            return {}
        try:
            row = self.lookup(downloader, tid)
            if row and row.get("hash") == tid:
                return _selected(row, complete=False)
        except Exception:
            pass
        return {}

    def missing(self, tid, task):
        """返回 close（归档接管）、manual（允许原策略）、wait（无副作用）。"""
        try:
            action, reason = self._decide(tid, task)
        except Exception:
            action, reason = "wait", "归属、文件或整理记录查询失败，等待下轮核验"
        self.note(tid, reason)
        return action

    def _decide(self, tid, task):
        source = task.get("downloader")
        if (not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", tid)
                or source not in self.downloaders or self.archive not in self.downloaders):
            return "wait", "源端、归档端或完整哈希未确认"
        snapshots = {}
        for name in self.downloaders:
            row = self.lookup(name, tid)
            if row is None or not isinstance(row, dict) or (row and row.get("hash") != tid):
                return "wait", f"{name} 不可用或任务身份不明"
            if row:
                snapshots[name] = row
        if source in snapshots:
            return "wait", "源任务已重新出现"
        records = self.history(tid)
        if not isinstance(records, (list, tuple)):
            return "wait", "无法确认入库记录"
        if any(_TRANSFERRING.intersection(row.get("tags") or []) for row in snapshots.values()):
            return "wait", "仍在交接，等待目标校验和上报"
        target = snapshots.get(self.archive)
        if target:
            state = str(target.get("state")).strip().lower()
            if state not in {"6", "seeding", "seed", "uploading", "stalledup", "forcedup"}:
                return "wait", "归档端校验、排队、暂停或状态未确认"
            archived = _selected(target, complete=True)
            source_files = task.get("source_selection")
            if (not archived or target.get("progress") != 1 or not source_files
                    or not all(archived.get(name) == expected for name, expected in source_files.items())):
                return "wait", "同哈希归档的原选集、路径或完整性尚未确认"
            return "close", "归档端已接管原选集，保留分数并结束监控"
        if _checked_library(records, task, tid):
            return "close", "原选集已入库且成品仍在，结束监控"
        if snapshots:
            return "wait", "只有其他下载器副本，无法确认已归档"
        if records:
            return "wait", "存在整理历史，实际入库范围待核验"
        if self.review_only:
            return "wait", "多个下载器及入库记录均未找到，疑似手删，仅提醒"
        return "manual", "原端连续缺失，已排除交接和入库，按手删策略处理"

    def timeout(self, tid, tags):
        if set(tags or []) & _PROTECTED:
            self.note(tid, "任务带有保护或来源标签，保留任务和文件")
        else:
            self.note(tid, "超时或 Tracker 异常，需人工核实共享和考核，不自动清除")
