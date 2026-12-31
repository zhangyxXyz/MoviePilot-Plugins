"""IYUU 跨下载器查重。只在本轮内缓存，不改已有任务或成功历史。"""
import re
import socket
import sys
from collections.abc import Sequence
from contextlib import contextmanager, ExitStack


class CheckFailed(Exception):
    """查重不完整，保留候选供下一轮重试。"""


def normalize(value):
    value = str(value or "").strip().lower()
    if not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", value):
        raise CheckFailed("没有有效的完整种子哈希")
    return value


def _hashes(service, ids=None):
    try:
        # Transmission RPC 只接受 40 位 ID。混合种同时核对 v1 和 v2 的短 ID。
        if ids and service.type == "transmission":
            ids = sorted({h[:40] for h in ids})
        result = service.instance.get_torrents(**({"ids": ids} if ids else {}))
        rows, error = result if isinstance(result, tuple) else (result, False)
        if error or isinstance(rows, (str, bytes)) or not isinstance(rows, Sequence):
            raise CheckFailed("下载器没有返回完整列表")
        return {normalize(row.get("hash") if service.type == "qbittorrent" else getattr(row, "hash_string", None) or row.hashString)
                for row in rows}
    except Exception as exc:
        raise CheckFailed(f"{service.name} 查重失败") from exc


@contextmanager
def reserve(hashes):
    # Linux 抽象套接字随进程退出释放。与站点刷流按完整哈希互斥，不落盘。
    with ExitStack() as stack:
        if sys.platform.startswith("linux"):
            try:
                for key in sorted(hashes):
                    sock = stack.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM))
                    sock.bind("\0mp-torrent-add-" + key)
            except OSError as exc:
                raise CheckFailed("同哈希正在提交或无法取得添加锁") from exc
        yield


class Inventory:
    """所有辅种端、主辅分离目标和额外只查重端共用一次快照。"""

    def __init__(self, helper, sources, target=None, extra=None, *, checking=None, exclude=None):
        if not isinstance(sources, list) or (extra is not None and not isinstance(extra, list)):
            raise CheckFailed("下载器范围配置无效")
        names = list(dict.fromkeys(sources + (extra or []) + ([target] if target else [])))
        if not names or any(not isinstance(name, str) or not name for name in names):
            raise CheckFailed("未指定查重下载器")
        try:
            chosen = helper.get_services(name_filters=names)
            self.services = {svc.name: svc for svc in chosen.values() if svc.name in names}
            if set(names) != self.services.keys():
                raise CheckFailed("无法获取查重下载器，请检查下载器名称和启用状态")
            self.held = set()
            self.holders = {}
            for svc in self.services.values():
                if svc.name == exclude:
                    continue
                if svc.instance.is_inactive():
                    raise CheckFailed(f"{svc.name} 未连接")
                for key in _hashes(svc, checking):
                    self.held.add(key)
                    self.holders.setdefault(key, set()).add(svc.name)
        except CheckFailed:
            raise
        except Exception as exc:
            raise CheckFailed("下载器列表读取失败") from exc

    @contextmanager
    def admission(self, target, hashes):
        keys = {normalize(v) for v in hashes}
        keys.update({k[:40] for k in keys if len(k) == 64})
        if target not in self.services or not keys:
            raise CheckFailed("辅种目标不在查重范围内")
        with reserve(keys):
            if self.held.isdisjoint(keys):
                for svc in self.services.values():
                    found = _hashes(svc, sorted(keys))
                    if not found.issubset(keys):
                        raise CheckFailed(f"{svc.name} 查询结果与指定哈希不符")
                    self.held.update(found)
                    if found:
                        break
            yield self.held.isdisjoint(keys)
