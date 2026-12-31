"""Read-only downloader identity checks; titles never establish torrent identity."""
import base64
import errno
import hashlib
import re
import socket
import sys
from collections.abc import Sequence
from contextlib import ExitStack, contextmanager
from urllib.parse import parse_qs, urlsplit


class DuplicateTorrent(Exception):
    pass


class IdentityUnavailable(Exception):
    pass


@contextmanager
def adding(hashes):
    """与同一 Linux 网络命名空间内的 IYUU 同步最终查询和提交，退出自动释放。"""
    with ExitStack() as stack:
        if sys.platform.startswith('linux'):
            for key in sorted(hashes):
                try:
                    guard = stack.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM))
                    guard.bind('\x00mp-torrent-add-' + key.lower())
                except OSError as err:
                    if err.errno == errno.EADDRINUSE:
                        raise DuplicateTorrent('其他任务正在添加同一 Hash') from None
                    raise IdentityUnavailable('暂时无法锁定种子，本轮暂缓新增') from None
        yield


def detail_keys(text):
    """Only explicit detail URLs establish a site + torrent ID pair."""
    result = set()
    for url in re.findall(r'https?://[^\s<>"\']+', str(text or '')):
        parsed = urlsplit(url.rstrip(').,;'))
        host = (parsed.hostname or '').lower()
        path = parsed.path.rstrip('/')
        tid = None
        if path.endswith('/details.php'):
            tid = parse_qs(parsed.query).get('id', [None])[0]
        else:
            match = re.fullmatch(r'/(?:browse/)?(?:detail|details|torrent)/(\d+)', path)
            if match:
                tid = match.group(1)
        if host and tid and str(tid).isdigit():
            result.add((host, str(int(tid))))
    return result


def content_hashes(content, *, with_size=False):
    """Hash the original info bytes, including BEP 52 v2 identity when present."""
    if isinstance(content, str):
        if with_size or not content.startswith('magnet:?'):
            raise IdentityUnavailable('无法读取种子内容，暂缓新增')
        hashes = set()
        for xt in parse_qs(urlsplit(content).query).get('xt', []):
            if xt.lower().startswith('urn:btih:'):
                value = xt[9:]
                if len(value) == 32:
                    try:
                        value = base64.b32decode(value.upper()).hex()
                    except ValueError:
                        continue
                if re.fullmatch(r'[a-fA-F0-9]{40}', value):
                    hashes.add(value.lower())
            elif re.fullmatch(r'urn:btmh:1220[a-fA-F0-9]{64}', xt):
                digest = xt[13:].lower()
                hashes.update((digest, digest[:40]))
        if not hashes:
            raise IdentityUnavailable('磁力链接缺少有效 Hash，暂缓新增')
        return hashes
    if not isinstance(content, bytes) or len(content) > 32 * 1024 * 1024:
        raise IdentityUnavailable('种子内容无法核实，暂缓新增')
    def read(pos, depth=0):
        if depth > 100:
            raise ValueError('nesting')
        start = pos
        ch = content[pos:pos+1]
        if ch == b'i':
            end = content.index(b'e', pos)
            return int(content[pos+1:end]), end + 1
        if ch in (b'd', b'l'):
            pos += 1
            values = []
            while content[pos:pos+1] != b'e':
                value, pos = read(pos, depth+1)
                values.append(value)
            if ch == b'd':
                if len(values) % 2:
                    raise ValueError('dict')
                return dict(zip(values[::2], values[1::2])), pos+1
            return values, pos+1
        colon = content.index(b':', pos)
        size = int(content[pos:colon])
        if size < 0 or colon + 1 + size > len(content):
            raise ValueError('length')
        return content[colon+1:colon+1+size], colon+1+size
    try:
        if content[:1] != b'd':
            raise ValueError('root')
        pos, info_bytes, info = 1, None, None
        while content[pos:pos+1] != b'e':
            key, pos = read(pos)
            start = pos
            value, pos = read(pos)
            if key == b'info':
                if info_bytes is not None:
                    raise ValueError('duplicate info')
                info_bytes, info = content[start:pos], value
        if pos+1 != len(content) or not isinstance(info, dict) or not info:
            raise ValueError('info')
        hashes = set()
        if b'pieces' in info:
            hashes.add(hashlib.sha1(info_bytes).hexdigest())
        if info.get(b'meta version') == 2:
            digest = hashlib.sha256(info_bytes).hexdigest()
            hashes.update((digest, digest[:40]))
        if not hashes:
            raise ValueError('unsupported')
        if with_size:
            # 需要先回收文件时只接受能核实精确长度的种子。普通添加仍支持磁力和纯 v2。
            if b'files' in info and b'length' not in info:
                sizes = [item[b'length'] for item in info[b'files']]
            elif b'files' not in info and b'length' in info:
                sizes = [info[b'length']]
            else:
                raise ValueError('ambiguous length')
            if not sizes or any(type(n) is not int or n < 0 for n in sizes) or not sum(sizes):
                raise ValueError('invalid lengths')
            total = sum(sizes)
            piece = info.get(b'piece length')
            if (type(piece) is not int or piece <= 0 or not isinstance(info.get(b'pieces'), bytes)
                    or len(info[b'pieces']) != 20 * ((total + piece - 1) // piece)):
                raise ValueError('invalid piece count')
            return hashes, total
        return hashes
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        raise IdentityUnavailable('种子 Hash 解析失败，暂缓新增') from None


def inventory(service, include_details=False, *, candidates=None):
    """Read every task, including IYUU/unmanaged tasks, without changing tags."""
    hashes, details = set(), set()
    try:
        # Transmission RPC accepts 40-char IDs only. content_hashes also returns this alias for v2.
        ids = sorted(h for h in candidates if len(h) == 40) if candidates else None
        if service.type == 'qbittorrent':
            client = service.instance.qbc
            rows = client.torrents_info(torrent_hashes=ids) if ids else client.torrents_info()
            # qbittorrent-api returns TorrentInfoList, a collections.UserList.
            if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
                raise ValueError('missing inventory')
            for row in rows:
                value = row.get('hash')
                if not isinstance(value, str) or not re.fullmatch(r'[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?', value):
                    raise ValueError('missing hash')
                hashes.add(value.lower())
                if include_details:
                    props = client.torrents_properties(torrent_hash=value)
                    if props is None or 'comment' not in props:
                        raise ValueError('missing properties')
                    details.update(detail_keys(props['comment']))
        elif service.type == 'transmission':
            fields = ['hashString', 'comment'] if include_details else ['hashString']
            rows = service.instance.trc.get_torrents(arguments=fields, **({'ids': ids} if ids else {}))
            if not isinstance(rows, (list, tuple)):
                raise ValueError('missing inventory')
            for row in rows:
                value = row.get('hashString') if isinstance(row, dict) else getattr(row, 'hash_string', None) or row.hashString
                if not isinstance(value, str) or not re.fullmatch(r'[0-9a-fA-F]{40}', value):
                    raise ValueError('missing hash')
                hashes.add(value.lower())
                if include_details:
                    comment = row.get('comment') if isinstance(row, dict) else row.comment
                    details.update(detail_keys(comment))
        else:
            raise ValueError('unsupported downloader')
        return hashes, details
    except Exception:
        raise IdentityUnavailable('下载器判重查询失败，本轮暂缓新增') from None


def check_other_downloaders(task, candidates, helper):
    """Each configured peer is queried once by hash regardless of status or ownership."""
    scope = getattr(task, 'dedupe_downloaders', [])
    if not isinstance(scope, list) or any(not isinstance(n, str) or not n.strip() for n in scope):
        raise IdentityUnavailable('判重范围无效，请检查任务设置')
    for name in dict.fromkeys(n.strip() for n in scope):
        if name == task.downloader:
            continue
        try:
            service = helper.get_service(name=name)
            if not service or service.name != name:
                raise ValueError('missing service')
            hashes, _ = inventory(service, candidates=candidates)
        except Exception:
            raise IdentityUnavailable(f'无法核实 {name} 的任务，本轮暂缓新增') from None
        if candidates & hashes:
            raise DuplicateTorrent(f'{name} 已有相同 Hash（含暂停、辅种任务）')
