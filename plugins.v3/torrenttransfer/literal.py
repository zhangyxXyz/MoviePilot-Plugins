"""仅给本次新建、暂停且未写数据的 TR 任务恢复一个被裁掉普通空格的路径段。"""

from pathlib import Path

from transmission_rpc.constants import RpcMethod

LABEL = "转移原名核验"


class LiteralError(ValueError):
    """不能证明仅改任务映射时，保持两端不动。"""


def plan(selection):
    """只接受一段、全选、整组一致的变化，不用裁剪后的名称反查文件。"""
    changes = set()
    for name in selection:
        parts = name.split("/")
        for i, part in enumerate(parts):
            clean = part.strip(" ")
            if part == clean:
                continue
            if (not clean or clean in (".", "..") or clean != clean.strip()
                    or any(not p or p in (".", "..") or "\\" in p or "\x00" in p for p in parts)):
                raise LiteralError("含空格的路径段不明确，保留源任务")
            changes.add(Path(*parts[:i+1]))
    if not changes:
        return None
    if len(changes) != 1:
        raise LiteralError("多处空格路径需人工核对，保留源任务")
    raw, = changes
    if any(not wanted or not length or "/" not in name or not Path(name).is_relative_to(raw)
           for name, (length, wanted) in selection.items()):
        raise LiteralError("空格路径仅支持同一路径段下的完整多文件任务")
    return raw, raw.with_name(raw.name.strip(" "))


def _absent(path):
    if path.parent.resolve() != path.parent:
        raise LiteralError("待核对路径含链接，保留源任务")
    try:
        path.lstat()
    except FileNotFoundError:
        return
    raise LiteralError("去空格路径或临时目录已有文件、目录或链接，保留源任务")


def check_disk(client, mapping, local, selection, paths):
    """RPC 可能真的移动文件。最终目录和启用的临时目录必须均可核实。"""
    raw, clean = paths
    if not local.is_absolute() or local.resolve(strict=True) != local:
        raise LiteralError("原名目录映射无效，保留源任务")
    for name in selection:
        f = local / name
        if not f.is_file() or f.resolve(strict=True) != f:
            raise LiteralError("原名文件不存在或含链接，保留源任务")
    bases = {local}
    session = client.get_session()
    if session.incomplete_dir_enabled is True:
        remote, sep, directory = mapping.partition("=")
        other = Path(directory)
        if (not sep or not Path(remote).is_absolute() or ".." in Path(remote).parts
                or Path(remote) != Path(session.incomplete_dir) or not other.is_absolute()
                or not other.is_dir() or other.resolve(strict=True) != other):
            raise LiteralError("请核对 TR 临时目录映射（TR 绝对路径=MP 绝对路径）")
        bases.add(other)
    elif session.incomplete_dir_enabled is not False:
        raise LiteralError("无法确认 TR 临时目录设置")
    for base in bases:
        _absent(base / clean)
        _absent(base / (str(clean) + ".part"))
        if base != local:
            _absent(base / raw)
        _absent(base / (str(raw) + ".part"))


def needs_restore(row, selection, paths):
    """先核对所有原名、大小和选择。只允许未下载任何数据且完整匹配 TR 裁剪行为的任务。"""
    if (row.get("status") != 0 or row.get("error") != 0 or row.get("startDate") != 0
            or row.get("downloadedEver") != 0 or row.get("haveUnchecked") != 0):
        raise LiteralError("目标仍在运行、已启动过或状态异常，保留源任务")
    files, stats = row.get("files"), row.get("fileStats")
    if (not files or not stats or len(files) != len(stats) or len(files) != len(selection)
            or any(s.get("wanted") is not True for s in stats)):
        raise LiteralError("目标文件选集不符，保留源任务")
    actual = {f.get("name"): (f.get("length"), True) for f in files}
    if actual == selection:
        return False
    raw, clean = paths
    wanted = {str(clean / Path(name).relative_to(raw)): value for name, value in selection.items()}
    if (actual != wanted or row.get("haveValid") != 0 or row.get("percentDone") != 0
            or any(f.get("bytesCompleted") != 0 for f in files)
            or row.get("leftUntilDone") != sum(size for size, _ in selection.values())):
        raise LiteralError("目标不是空白的去空格路径，保留源任务")
    return True


def restore(client, tid, paths):
    raw, clean = paths
    # transmission-rpc 7.0.13 的 rename_torrent_path 会对 name 再做 strip()。
    # 沿用同一客户端与单任务限制，直接传递未经裁剪的名称。
    result = client._request(RpcMethod.TorrentRenamePath, {"path": str(clean), "name": raw.name},
                             ids=[tid], require_ids=True)
    if result.get("path") != str(clean) or result.get("name") != raw.name:
        raise LiteralError("目标未确认原名，保留源任务")
