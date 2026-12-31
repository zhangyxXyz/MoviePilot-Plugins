"""Read-only downloader inventory. Packaged identically with both independent plugins."""
from __future__ import annotations

import re
from pathlib import Path
from app.sdk.services import DownloaderHelper


def names(value):
    parts = value if isinstance(value, (tuple, list)) else re.split(r"[,，\n]", str(value or ""))
    return list(dict.fromkeys(x.strip() for x in parts if x and x.strip()))


def info_hash(value):
    raw = str(value or "").strip().lower()
    return raw if re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", raw) else ""


def mapped(path, mappings):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("下载路径不安全")
    for local, remote in sorted(mappings or [], key=lambda t: -len(t[1])):
        if path.is_relative_to(remote):
            root = Path(local)
            if not root.is_absolute() or root.is_symlink() or not root.is_dir():
                raise ValueError("映射目录未挂载")
            result = root / path.relative_to(remote)
            if result.resolve() != result or not result.resolve().is_relative_to(root.resolve()):
                raise ValueError("路径包含链接，需核实")
            return result
    raise ValueError("未配置目录映射")


def lookup(name, key):
    """None = offline/ambiguous. Empty dict = an authoritative negative response."""
    if not info_hash(key) or not name:
        return None
    try:
        service = DownloaderHelper().get_service(name=name)
        if not service or service.name != name or not service.instance:
            return None
        api = service.instance
        items, error = api.get_torrents(ids=[key])
        if error or items is None:
            return None
        if not items:
            return {}
        if len(items) != 1:
            return None
        row = items[0]
        qb = bool(getattr(api, "qbc", None))
        if qb:
            actual, folder, status = row["hash"], row["save_path"], row["state"]
            progress, labels = row["progress"], names(row.get("tags"))
        else:
            actual, folder, status = row.hash_string, row.download_dir, str(row.status)
            progress, labels = row.percent_done, list(row.labels or [])
        if str(actual).lower() != key.lower():
            return None
        raw = api.get_files(key)
        files = []
        for f in raw or ():
            if qb:
                filename, size = f["name"], int(f["size"])
                selected = f["priority"] > 0
                done = f["progress"] >= 1
            else:
                filename, size = f.name, int(f.size)
                selected, done = bool(f.selected), f.completed == size
            try:
                if Path(filename).is_absolute() or ".." in Path(filename).parts:
                    raise ValueError()
                local = mapped(Path(folder) / filename, service.config.path_mapping)
                available = local.is_file() and local.stat().st_size == size
            except (OSError, ValueError):
                local, available = "", False
            files.append(dict(name=filename, size=size, selected=selected, path=str(local),
                              complete=bool(done and available)))
        return dict(hash=key, progress=progress, state=status, tags=labels, files=files)
    except Exception:
        return None


def duplicate(downloaders, key, expected=None, archive="", fetch=lookup):
    """A match blocks resubmission. Only library reconciliation may close a subscription."""
    if not info_hash(key):
        return ""
    for name in downloaders:
        item = fetch(name, key)
        if item is None:
            return f"{name} 暂时无法核实，等待复查"
        if not item:
            continue
        if {"转移校验中","转移待上报","转移待核对"}.intersection(item["tags"]):
            return f"{name} 正在交接，等待核实"
        existing = {f["name"]: f for f in item["files"] if f["selected"]}
        if expected and any(n not in existing or existing[n]["size"] != size for n, size in expected):
            return f"{name} 同哈希选集不同，请增选或另选资源"
        if (item["progress"] >= 1 and existing and all(f["complete"] for f in existing.values())
                and not any(x in str(item["state"]).lower() for x in ("check","error","missing","moving"))):
            where = "归档已持有，核对入库" if name == archive else "已有完整选集，核对接管与整理"
            return f"{name} {where}"
        return f"{name} 同哈希任务已存在，等待下载、校验或核对文件"
    return ""
