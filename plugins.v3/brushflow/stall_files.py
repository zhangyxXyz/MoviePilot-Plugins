"""停滞任务只回收已确认独占的普通文件，不让 qB 删除整个下载目录。"""

import stat
from pathlib import Path, PurePosixPath

from app.sdk.services import DownloaderHelper

from .file_guard import download_references, mapped_path, remove_one
from .stall import STOPPED, incomplete, number


def _manifest(qb, row):
    files = []
    for item in qb.torrents_files(torrent_hash=row['hash']):
        name, size, progress = item['name'], item['size'], item['progress']
        if (not name or str(PurePosixPath(name)) != name or name.endswith(('.!qB', '.part'))
                or item.get('priority') not in (1, 4, 6, 7)
                or type(size) is not int or size < 0 or not number(progress) or not 0 <= progress <= 1):
            raise ValueError('文件清单不完整或存在未选文件')
        files.append([name, size, progress])
    if not files or sum(f[1] for f in files) != row['total_size']:
        raise ValueError('文件总量与任务不一致')
    return sorted(files)


def _stamp(path):
    try:
        st = Path(path).lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
            or str(Path(path).resolve(strict=True)) != path):
        raise ValueError('文件并非独占普通文件')
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_nlink, st.st_ctime_ns]


def _inspect(service, row, roots, manifest):
    """只认可 content_path 对应位置。其他位置和 .part 仅作冲突检测。"""
    qb = service.instance.qbc
    prefs = qb.app_preferences()
    save, temp = row['save_path'], row.get('download_path')
    if not isinstance(prefs.get('temp_path_enabled'), bool) or (prefs['temp_path_enabled'] and not temp):
        raise ValueError('未核实任务实际临时目录')
    if not roots or isinstance(roots, (str, bytes)):
        raise ValueError('未配置刷流回收目录')
    allowed = sorted(str(Path(root)) for root in roots)
    for root in allowed:
        if len(Path(root).parts) < 2 or not Path(root).is_dir() or str(Path(root).resolve(strict=True)) != root:
            raise ValueError('刷流回收目录不可用')
    paths = set()
    local = {}
    mappings = service.config.path_mapping
    dirs = sorted({save, temp or save})
    for directory in dirs:
        base = Path(mapped_path(directory, '.mount-check', mappings)).parent
        if not base.is_dir() or not any(base.is_relative_to(root) for root in allowed):
            raise ValueError('下载目录未挂载或超出受管范围')
    content = PurePosixPath(row['content_path'])
    for name, size, progress in manifest:
        active = [d for d in dirs if content == PurePosixPath(d) / name
                  or content == PurePosixPath(d) / PurePosixPath(name).parts[0]]
        if len(active) != 1 or (prefs['temp_path_enabled'] and active[0] != temp):
            raise ValueError('无法定位实际写入目录')
        if row.get('root_path') and PurePosixPath(row['root_path']) != PurePosixPath(active[0]) / PurePosixPath(name).parts[0]:
            raise ValueError('任务根目录不一致')
        found = False
        for directory in dirs:
            for suffix in ('', '.!qB', '.part'):
                path = mapped_path(directory, name + suffix, mappings)
                if path in paths or not any(Path(root) in Path(path).parents for root in allowed):
                    raise ValueError('路径重叠或超出受管范围')
                paths.add(path)
                identity = _stamp(path)
                if identity is None:
                    continue
                if directory != active[0] or found or suffix == '.part':
                    raise ValueError('保存目录或临时目录存在同名文件')
                if (identity[2] > size or (progress > 0 and not identity[2])
                        or (identity[2] and identity[3] // 1_000_000_000 < row['added_on'])
                        or (identity[2] and not row['completed'] and not suffix)
                        or (progress == 1 and identity[2] != size)
                        or (not suffix and progress < 1 and prefs.get('incomplete_files_ext') is not False)):
                    raise ValueError('文件与下载进度或临时命名配置不符')
                local[path] = identity
                found = True
        if not found and progress > 0:
            raise ValueError('已有进度但文件缺失')
    if row['completed'] > sum(v[2] for v in local.values()):
        raise ValueError('文件小于已完成的数据量')
    return dict(client=service.name, hash=row['hash'], added=row['added_on'], roots=allowed,
                manifest=manifest, paths=sorted(paths), files=local)


def _current(helper, service, row, proof, retired, owners):
    live = helper.get_service(name=service.name)
    qb = service.instance.qbc
    if (not live or live.type != 'qbittorrent' or live.instance.qbc is not qb
            or live.config.path_mapping != service.config.path_mapping):
        raise ValueError('下载器或目录映射已变化')
    rows = list(qb.torrents_info())
    indexed = {h for holders in owners.values() for name, h in holders if name == service.name}
    if len(indexed) != len(rows) or indexed != {t['hash'] for t in rows}:
        raise ValueError('引用检查后任务集合发生变化')
    matches = [t for t in rows if t['hash'] == row['hash']]
    if retired:
        if matches:
            raise ValueError('任务未退出或已经重新添加')
        return
    fields = ('added_on', 'save_path', 'download_path', 'root_path', 'content_path', 'total_size',
              'state', 'tags', 'category', 'completed', 'amount_left', 'progress', 'completion_on')
    if (len(matches) != 1 or any(matches[0].get(k) != row.get(k) for k in fields)
            or _manifest(qb, row) != proof['manifest']):
        raise ValueError('任务或文件清单发生变化')


def _verify(plugin, service, row, roots, proof=None):
    try:
        if (not plugin._enabled or row.get('state') not in STOPPED or not incomplete(row)
                or type(row.get('added_on')) is not int or row['added_on'] <= 0):
            raise ValueError('仅允许处理已暂停的未完成任务')
        helper = DownloaderHelper()
        retired = proof is not None
        manifest = proof['manifest'] if retired else _manifest(service.instance.qbc, row)
        first = _inspect(service, row, roots, manifest)
        if retired and first != proof:
            raise ValueError('任务退出后文件身份或路径已变化')
        owners = {}
        _, complete = download_references(helper, lambda: not plugin._enabled, [service.name], owners=owners)
        if not complete:
            raise ValueError('无法核对全部下载器的引用')
        allowed = set() if retired else {(service.name, row['hash'])}
        if any(h == row['hash'] and (name, h) not in allowed
               for holders in owners.values() for name, h in holders):
            raise ValueError('其他下载器持有相同的种子')
        keys = ['path:' + p for p in first['paths']]
        # 仅仅没有第二位使用者还不够。退出前，实体文件必须在本任务全端索引中。
        inodes = [f'inode:{st[0]}:{st[1]}' for st in first['files'].values()]
        if (any(owners.get(key, set()) != allowed for key in inodes)
                or any(owners.get(key, set()) - allowed for key in keys)):
            raise ValueError('存在其他下载或辅种引用')
        _current(helper, service, row, first, retired, owners)
        if not plugin._enabled or _inspect(service, row, roots, manifest) != first:
            raise ValueError('核对期间文件或目录发生变化')
        return first
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('文件或下载器无法核实，保留数据') from exc


def prove_files(plugin, service, row, roots):
    """在退出任务前获取可持久化的文件身份和清单。"""
    return _verify(plugin, service, row, roots)


def purge_files(plugin, service, row, roots, proof):
    """仅在确认原任务退出并重新核对全端后，按目录描述符逐个回收。"""
    if not proof:
        raise ValueError('缺少退出前的文件证明')
    checked = _verify(plugin, service, row, roots, proof)
    try:
        for path, identity in checked['files'].items():
            if not plugin._enabled or _stamp(path) != identity:
                raise ValueError('删除前文件已变化或清理已停止')
            remove_one(path, identity[:5])
    except (OSError, RuntimeError) as exc:
        raise ValueError('文件回收中断，请核实剩余文件') from exc
    return len(checked['files'])
