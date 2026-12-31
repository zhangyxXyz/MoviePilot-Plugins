"""跨插件文件核对。只有 remove_one 写盘，调用方须先验证受管路径与引用。"""

import os
import stat
from collections.abc import Sequence
from pathlib import Path, PurePosixPath


def mapped_path(save_dir, name, mappings):
    """映射必须唯一，拒绝相对下载根、目录穿越和目录中的软链接。"""
    base, rel = PurePosixPath(save_dir), PurePosixPath(name)
    if (not base.is_absolute() or not rel.parts or rel.is_absolute() or
            '..' in base.parts or '..' in rel.parts or '\\' in name or '\x00' in name):
        raise ValueError('文件路径无效')
    remote = base / rel
    matches = {}
    for local, client in mappings:
        source, target = PurePosixPath(client), Path(local)
        if (not source.is_absolute() or not target.is_absolute() or
                '..' in source.parts or '..' in target.parts):
            raise ValueError('路径映射无效')
        if remote.is_relative_to(source):
            matches.setdefault(len(source.parts), set()).add(target / remote.relative_to(source))
    if not matches or len(matches[max(matches)]) != 1:
        raise ValueError('缺少明确的目录映射')
    path, = matches[max(matches)]
    if path.resolve(strict=False) != path:
        raise ValueError('路径存在软链接')
    return str(path)


def identify(path, roots):
    """返回不可作为大小估算替代的现场文件身份。读取失败、路径不明都抛出异常。"""
    item = Path(path)
    if (not item.is_absolute() or '..' in item.parts or item.resolve(strict=True) != item
            or not any(Path(root) in item.parents and len(Path(root).parts) > 1 for root in roots)):
        raise ValueError('文件超出管理范围或存在软链接')
    info = item.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size <= 0 or not os.access(item, os.R_OK):
        raise ValueError('文件不可用')
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink


def references_for(path, identity):
    return {'path:' + str(path), f'inode:{identity[0]}:{identity[1]}'}


def loss_reason(path, roots, expected, references, complete, *, links=1):
    """重查路径改变、硬链接、其他使用者及常见临时文件，空字符串才允许继续。"""
    if not complete:
        return '无法核对全部下载器引用'
    try:
        current = identify(path, roots)
        if tuple(expected) != current:
            return '文件身份或链接数已变化'
        if current[4] != links:
            return '仍有硬链接引用'
        if references_for(path, current).intersection(references):
            return '其他任务仍在使用此文件'
        for suffix in ('.!qB', '.part'):
            try:
                Path(str(path) + suffix).lstat()
            except FileNotFoundError:
                continue
            return '仍有临时文件，保留数据'
    except (TypeError, OSError, ValueError, RuntimeError):
        return '文件或挂载无法核实'
    return ''


def download_references(helper, stopped, expected_names, overrides=(), skip_name=None, skip_hash=None, owners=None):
    """核对宿主全部下载器，未挂载、匿名文件、失联时停止数据回收。"""
    def needs_temp(row, qb, use_temp):
        if not use_temp:
            return False
        left = row.get('amount_left' if qb else 'leftUntilDone')
        if type(left) is not int or left < 0:
            raise ValueError('剩余下载量不明')
        return left > 0

    def signature(rows, qb, use_temp):
        # 仅在剩余量跨过零点时目录范围可能变化，不依赖精确的下载进度。
        if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes, bytearray)):
            raise ValueError('下载器返回的任务清单无效')
        result = {}
        for row in rows:
            h = row.get('hash' if qb else 'hashString')
            added = row.get('added_on' if qb else 'addedDate')
            save = row.get('save_path' if qb else 'downloadDir')
            if not h or h in result or type(added) is not int or added <= 0 or not save:
                raise ValueError('任务身份不完整或重复')
            paths = ((row.get('download_path'), row.get('content_path'), row.get('root_path'))
                     if qb else tuple(f['name'] for f in row.get('files')))
            result[h] = (added, save, paths, needs_temp(row, qb, use_temp))
        return result

    def source(name):
        service = helper.get_service(name=name)
        if (not service or not service.instance or service.instance.is_inactive()
                or service.type not in {'qbittorrent', 'transmission'}):
            raise ValueError('下载器不可用')
        rules = [m for m in overrides if m.downloader == name]
        mappings = ([(m.target, m.source) for m in rules] or service.config.path_mapping)
        temp = frozenset(m.temporary for m in rules if m.temporary)
        qb = service.type == 'qbittorrent'
        if qb:
            client = service.instance.qbc
            prefs = client.app_preferences()
            use_temp, temp_path = prefs.get('temp_path_enabled'), prefs.get('temp_path')
        else:
            client = service.instance.trc
            prefs = client.get_session()
            use_temp, temp_path = prefs.get('incomplete-dir-enabled'), prefs.get('incomplete-dir')
        if not mappings or not isinstance(use_temp, bool):
            raise ValueError('目录映射不明')
        return client, (qb, tuple((a, b) for a, b in mappings), temp, use_temp, temp_path)

    def inventory(client, qb):
        if qb:
            return client.torrents_info()
        return client.get_torrents(arguments=['hashString', 'downloadDir', 'addedDate', 'files', 'leftUntilDone'])

    refs = set()
    try:
        names = {c.name for c in helper.get_configs(include_disabled=True).values()}
        if not expected_names or not set(expected_names).issubset(names):
            return refs, False
        clients, manifests = [], []
        for name in sorted(names):
            if stopped():
                return refs, False
            client, config = source(name)
            qb, mappings, temp, use_temp, temp_path = config
            rows = inventory(client, qb)
            clients.append((name, client, config, signature(rows, qb, use_temp)))
            for raw in rows:
                if stopped():
                    return refs, False
                h = raw.get('hash' if qb else 'hashString')
                if skip_hash and skip_name == name and h == skip_hash:
                    continue
                save = raw.get('save_path' if qb else 'downloadDir')
                roots = {save, *temp}
                # 手工临时目录只补充引用。qB 分类可覆盖全局路径，TR 使用会话路径。
                if needs_temp(raw, qb, use_temp):
                    actual = raw.get('download_path') if qb else temp_path
                    if not isinstance(actual, str) or not actual.strip():
                        return refs, False
                    roots.add(actual)
                elif qb and raw.get('download_path'):
                    roots.add(raw.get('download_path'))
                files = client.torrents_files(torrent_hash=h) if qb else raw.get('files')
                if not files:
                    return refs, False
                # 旧版 qB 的列表不含包内名称。单文件已由 content_path 覆盖，
                # 合集和临时路径需额外查一次，避免单独改名未改变顶层路径。
                if qb and (len(files) != 1 or str(PurePosixPath(save) / files[0]['name']) != raw.get('content_path')):
                    manifests.append((client, h, tuple(f['name'] for f in files)))
                for root in roots:
                    directory = Path(mapped_path(root, '.mount-check', mappings)).parent
                    if not directory.is_dir():
                        return refs, False
                    for f in files:
                        for suffix in ('', '.!qB' if qb else '.part'):
                            path = mapped_path(root, f['name'] + suffix, mappings)
                            refs.add('path:' + path)
                            if owners is not None:
                                owners.setdefault('path:' + path, set()).add((name, h))
                            try:
                                info = Path(path).lstat()
                            except FileNotFoundError:
                                continue
                            inode = f'inode:{info.st_dev}:{info.st_ino}'
                            refs.add(inode)
                            if owners is not None:
                                owners.setdefault(inode, set()).add((name, h))
        # 全部下载器遍历结束才复读，避免后扫的客户端掩盖先扫客户端的变化。
        for client, h, previous in manifests:
            if stopped() or tuple(f['name'] for f in client.torrents_files(torrent_hash=h)) != previous:
                return refs, False
        for name, client, config, previous in clients:
            if stopped():
                return refs, False
            current, latest = source(name)
            if current is not client or latest != config:
                return refs, False
            qb, _, _, use_temp, _ = config
            if signature(inventory(client, qb), qb, use_temp) != previous:
                return refs, False
        if stopped() or names != {c.name for c in helper.get_configs(include_disabled=True).values()}:
            return refs, False
        return refs, True
    except Exception:
        # 少一个下载器或文件清单就没有“不被引用”的证据。
        return refs, False


def remove_one(path, expected, *, links=1):
    """以目录描述符缩小路径竞态，删除前最后一次比较 inode、长度和链接数。"""
    item = Path(path)
    directory = os.open(item.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        current = os.stat(item.name, dir_fd=directory, follow_symlinks=False)
        if not (stat.S_ISREG(current.st_mode) and current.st_nlink == links and tuple(expected) ==
                (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns, current.st_nlink)):
            raise ValueError('删除前文件身份已变化')
        os.unlink(item.name, dir_fd=directory)
        try:
            os.stat(item.name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return
        raise ValueError('回收后路径重新出现，停止操作')
    finally:
        os.close(directory)
