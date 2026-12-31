"""Bounded v1 metainfo and qBittorrent path planning. No network writes."""
import hashlib
import os
import time
import unicodedata
from pathlib import Path
from threading import RLock

from bencode import bdecode, bencode
from app.sdk.media import MetaInfo
from .safety import mapped


def component(raw, *, directory=False):
    """保留 qB 实际使用的名称。仅用去普通空格的名称检查 TR 可能使用的路径。"""
    if not isinstance(raw, bytes):
        raise ValueError("种子路径段格式异常")
    try:
        text = raw.decode("utf-8", "strict")
    except UnicodeDecodeError:
        raise ValueError("种子文件名不是有效的 UTF-8") from None
    plain = text.strip(" ")
    if not plain or plain in (".", ".."):
        raise ValueError("去掉首尾空格后路径段为空或指向当前、上级目录")
    if "/" in text or "\\" in text:
        raise ValueError("单个文件名或目录名中包含路径分隔符")
    if plain != plain.strip() or any(unicodedata.category(c) in {"Cc", "Cs"} for c in text):
        raise ValueError("路径含控制字符或首尾有非常规空白")
    if len(raw) > 245:
        raise ValueError(f"单段路径过长（{len(raw)} 字节，上限 245 字节）")
    if not directory and text.endswith(" ") and Path(plain).suffix:
        raise ValueError("文件扩展名后有空格，下载器保留空格会导致自动整理漏识别")
    return text


def manifest(content, episodes):
    if isinstance(content, Path) and content.is_file() and content.stat().st_size <= 32*1024**2:
        content = content.read_bytes()
    if not isinstance(content, bytes) or not 0 < len(content) <= 32*1024**2 or not content.startswith(b"d"):
        raise ValueError("未取得可核验的种子文件")
    meta = bdecode(content, decode=0)
    if bencode(meta) != content:
        raise ValueError("非规范编码，无法确定原始哈希")
    info = meta[b"info"]
    if b"pieces" not in info or b"meta version" in info or b"symlink path" in info:
        raise ValueError("只支持结构明确的 v1 种子")
    multi = b"files" in info
    root = component(info[b"name"], directory=multi)
    if b"name.utf-8" in info and info[b"name.utf-8"] != info[b"name"]:
        raise ValueError("文件名编码不一致")
    result, selected, covered = {}, {}, set()
    # 两个不同目录也不能在 Transmission 去空格后合并为同一个目录。
    normalized = {}
    rows = info[b"files"] if multi else [info]
    if not rows or len(rows) > 12000:
        raise ValueError("文件数量异常")
    for item in rows:
        if b"symlink path" in item or b"l" in item.get(b"attr", b""):
            raise ValueError("不支持链接文件")
        parts = item[b"path"] if multi else []
        if (multi and not parts) or item.get(b"path.utf-8", parts) != parts:
            raise ValueError("种子路径不明确")
        segments = [root] + [component(p, directory=i < len(parts)-1) for i, p in enumerate(parts)]
        parent = ""
        for i, segment in enumerate(segments):
            alias = segment.strip(" ")
            role = (segment, i == len(segments)-1)
            if normalized.setdefault((parent, alias), role) != role:
                raise ValueError("种子内的文件或目录去掉首尾空格后重名")
            parent = f"{parent}/{alias}"
        name = "/".join(segments)
        length = item[b"length"]
        if length < 0 or name in result:
            raise ValueError("重复文件名或异常长度")
        result[name] = length
        if episodes:
            episode_set = set(MetaInfo(name).episode_list or [])
            if not episode_set or not episode_set.issubset(episodes):
                continue
            covered.update(episode_set)
        selected[name] = length
    if episodes and (not selected or set(episodes) != covered):
        raise ValueError("选集无法完全匹配，防止客户端回退全选")
    key = hashlib.sha1(bencode(info)).hexdigest()
    return key, result, selected


def locations(service, directory, category):
    """Mirror normalize_path and the per-add automatic category flag, not qB's global default."""
    qb = service.instance
    mapping = service.config.path_mapping
    prefs = qb.qbc.application.preferences
    if prefs.get("torrent_content_layout", "Original") != "Original":
        raise ValueError("无法确定非原始布局")
    local = Path(directory)
    remote = None
    for src, dst in mapping or ():
        if local.is_relative_to(src):
            remote = Path(dst) / local.relative_to(src)
            break
    if not remote or mapped(remote, mapping) != local:
        raise ValueError("保存路径与下载器映射不一致")
    roots = {local}
    temp = prefs.get("temp_path") if prefs.get("temp_path_enabled") else None
    if prefs.get("temp_path_enabled") and not temp:
        raise ValueError("无法确认临时目录")
    if temp:
        roots.add(mapped(temp, mapping))
    if category and getattr(qb, "_category", False):
        cats = qb.qbc.torrents_categories()
        if category not in cats or ".." in Path(category).parts or category.startswith("/"):
            raise ValueError("自动分类尚未配置，先核对真实目录")
        cat = cats[category]
        chosen = Path(cat.get("savePath") or category)
        base = Path(prefs["save_path"])
        final = chosen if chosen.is_absolute() else base / chosen
        roots.add(mapped(final, mapping))
        alternate = cat.get("downloadPath")
        if alternate and alternate.get("enabled"):
            alt = Path(alternate.get("path") or temp or "")
            if not alt.is_absolute():
                raise ValueError("分类临时路径不明确")
            roots.add(mapped(alt, mapping))
        if temp:
            roots.add(mapped(Path(temp) / category, mapping))
    return roots


def path_variants(relative):
    """按原名和逐层恢复目录名时可能出现的路径检查，避免生成指数种组合。"""
    parts = relative.split("/")
    cleaned = [part.strip(" ") for part in parts]
    if any(part in ("", ".", "..") for part in cleaned):
        raise ValueError("文件相对路径不明确")
    yield "/".join(cleaned)
    for i, part in enumerate(parts):
        if cleaned[i] != part:
            cleaned[i] = part
            yield "/".join(cleaned)


def conflicts(roots, files):
    """Check unselected neighbors too. BitTorrent can write cross-file boundary pieces."""
    paths = set()
    for folder in roots:
        for relative in (v for name in files for v in path_variants(name)):
            path = folder / relative
            if path.resolve() != path:
                raise ValueError(f"目录或目标是链接 {path}")
            for variant in (path, Path(str(path)+".!qB"), Path(str(path)+".part"),
                            path.parent/".unwanted"/path.name, path.parent/".unwanted"/(path.name+".!qB")):
                try:
                    variant.lstat()
                except FileNotFoundError:
                    continue
                raise ValueError(f"已有文件或临时文件 {variant}")
            paths.add(str(path))
    return paths


class Claims:
    """Serialize in-process submission through qB's eventual visibility window."""
    def __init__(self):
        self.lock = RLock()
        self.active = {}

    def reserve(self, key, paths, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            self.active = {h:v for h,v in self.active.items() if v[0] > now}
            if key in self.active or any(paths.intersection(v[1]) for v in self.active.values()):
                raise ValueError("相同任务或路径正在提交")
            self.active[key] = now + 180, paths
