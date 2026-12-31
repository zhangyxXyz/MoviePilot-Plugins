"""只读选集、分块与引用核验，不启动任务或触发重验。"""

import base64
from dataclasses import dataclass, field
from pathlib import Path

from .file_guard import identify, mapped_path, references_for


@dataclass
class Manifest:
    files: dict[str, tuple] = field(default_factory=dict)
    wanted: set[str] = field(default_factory=set)
    references: set[str] = field(default_factory=set)
    mapped: bool = False
    selected_complete: bool = False
    pieces: bool | None = None
    temporary: bool = False
    reason: str = '无法核实文件或挂载'
    count: int = 0

    @property
    def full(self):
        return (self.mapped and self.selected_complete and self.pieces is True
                and len(self.wanted) == self.count and self.count > 0)

    def describe(self):
        selection = f'已选 {len(self.wanted)}/{self.count} 个文件'
        blocks = {True: '分块齐全', False: '存在缺块', None: '分块待核验'}[self.pieces]
        return f'{selection} · {blocks} · {self.reason}'


def tr_blocks(raw):
    """Transmission 的分块位图末尾允许补位。"""
    try:
        count = int(raw.get('pieceCount', 0))
        bits = base64.b64decode(raw.get('pieces') or '', validate=True)
        if count <= 0 or len(bits) != (count + 7) // 8:
            return None
        full, rest = divmod(count, 8)
        return bits[:full].count(255) == full and (not rest or bits[-1] >> (8 - rest) == (1 << rest) - 1)
    except (ValueError, TypeError):
        return None


def inspect_files(entries, base, mappings, temporary=(), pieces=None):
    """未选文件也加入引用索引。找不到、文件不完整、路径不可读分别记录。"""
    result = Manifest(pieces=pieces, count=len(entries))
    if not entries or not mappings:
        return result
    roots = [root for root, _ in mappings]
    seen = set()
    try:
        # 确认实际保存目录可访问，不能把掉挂载当成空目录。
        directory = Path(mapped_path(base, '.mount-check', mappings)).parent
        if not directory.is_dir():
            return result
        for entry in entries:
            name, size = entry['name'], entry['size']
            if (not isinstance(name, str) or not isinstance(size, int) or size < 0
                    or type(entry['wanted']) is not bool or type(entry['complete']) is not bool):
                return result
            final = mapped_path(base, name, mappings)
            if final in seen:
                return result
            seen.add(final)
            if entry['wanted']:
                result.wanted.add(final)
            # 目录必须由下载器或配置提供，不推测同名临时目录。
            for root in dict.fromkeys([base, *temporary]):
                for ext in ('', '.!qB', '.part'):
                    path = mapped_path(root, name + ext, mappings)
                    result.references.add('path:' + path)
                    try:
                        Path(path).lstat()
                    except FileNotFoundError:
                        continue
                    identity = identify(path, roots)
                    result.references.update(references_for(path, identity))
                    if path != final:
                        result.temporary = True
                    elif identity[2] == size and entry['complete']:
                        result.files[path] = identity
    except (KeyError, ValueError, RuntimeError, TypeError, OSError):
        return result
    result.mapped = True
    result.selected_complete = bool(result.wanted) and result.wanted.issubset(result.files)
    if result.temporary:
        result.reason = '仍有临时文件，保留待核验'
    elif not result.selected_complete:
        result.reason = '选中文件缺失或未完成'
    elif len(result.wanted) < result.count:
        result.reason = '仅选集完整'
    else:
        result.reason = '文件齐全'
    return result


def archive_mismatch(item, base, mappings):
    """归档端一次批量读取文件清单，只看已选文件的路径和长度。异常交由二次核验。"""
    files, wanted = item.get('files') or [], item.get('wanted') or []
    if not files or len(files) != len(wanted) or not any(wanted):
        return True
    try:
        for f, chosen in zip(files, wanted):
            if chosen not in (0, 1):
                return True
            if chosen:
                path = Path(mapped_path(base, f['name'], mappings))
                if path.lstat().st_size != f['length'] or f['bytesCompleted'] != f['length']:
                    return True
    except (KeyError, ValueError, TypeError, RuntimeError, OSError):
        return True
    return False


def inspect_snapshot(service, row, review, *, blocks=True):
    """按需补读候选清单，避免全库分块轮询。"""
    qb = service.type == 'qbittorrent'
    h = row.torrent.hash
    overrides = [m for m in review.mappings if m.downloader == row.torrent.downloader]
    mappings = [(m.target, m.source) for m in overrides] or getattr(service.config, 'path_mapping', [])
    temp = {m.temporary for m in overrides if m.temporary}
    pieces = None
    if qb:
        client = service.instance.qbc
        files = client.torrents_files(torrent_hash=h)
        entries = [{'name': f['name'], 'size': f['size'],
                    'wanted': f['priority'] > 0 if f['priority'] in (0, 1, 4, 6, 7) else None,
                    'complete': f['progress'] == 1} for f in files]
        if row.temporary:
            temp.add(row.temporary)
        if blocks:
            try:
                state = client.torrents_piece_states(torrent_hash=h)
                if state:
                    pieces = all(value == 2 for value in state)
            except Exception:
                # 部分 WebAPI 版本没有分块接口，不能用整体进度冒充。
                pass
    else:
        client = service.instance.trc
        fields = ['hashString', 'downloadDir', 'files', 'wanted']
        if blocks:
            fields += ['pieces', 'pieceCount']
        found = client.get_torrents(ids=[h], arguments=fields)
        if len(found) != 1 or found[0].get('hashString') != h or found[0].get('downloadDir') != row.path:
            return Manifest()
        files, wanted = found[0].get('files', []), found[0].get('wanted', [])
        if len(files) != len(wanted) or not all(w in (0, 1) for w in wanted):
            return Manifest()
        entries = [{'name': f['name'], 'size': f['length'], 'wanted': bool(w),
                    'complete': f['bytesCompleted'] == f['length']} for f, w in zip(files, wanted)]
        pieces = tr_blocks(found[0]) if blocks else None
    return inspect_files(entries, row.path, mappings, sorted(temp), pieces)
