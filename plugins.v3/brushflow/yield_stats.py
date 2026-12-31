"""刷流收益只读分析。只用本地累计计数，不触发上报，不决定是否回收。"""
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.sdk.config import settings

KEY = 'flow_yield_v1'
HOUR = 3600
DAY = 24 * HOUR
WEEK = 7 * DAY
MAX_GAP = 2 * HOUR
GIB = 1024 ** 3


def _read(plugin, downloader):
    data = plugin.get_data(KEY)
    if (isinstance(data, dict) and data.get('downloader') == downloader
            and type(data.get('sampled_at')) is int and data['sampled_at'] > 0
            and isinstance(data.get('groups'), list) and isinstance(data.get('history'), dict)):
        return data
    return {}


def due(plugin, downloader, now=None):
    """在构造文件分组前调用，小时内的定时检查无需重复取样。"""
    now = int(time.time() if now is None else now)
    data = _read(plugin, downloader)
    return not data or now >= data['sampled_at'] + HOUR


def _groups(groups):
    # 不保存 qB 原始响应、路径、Tracker 地址或站点凭据。共享可能有多份文件，成员只计一次。
    result, seen = [], set()
    for g in groups:
        h = g['hash']
        members = sorted(set(g['hashes']) | {h})
        if not h or seen.intersection(members) or type(g['size']) is not int or g['size'] <= 0:
            raise ValueError('收益采样的共享组重复或体积无效')
        seen.update(members)
        item = {k: g[k] for k in ('hash', 'size', 'site', 'name', 'quiet_from', 'hold_until', 'signals_ok', 'eta')
                if k in g}
        result.append(dict(item, hashes=members))
    return result


def _counter(row, now):
    values = [row.get(k) for k in ('added_on', 'uploaded', 'downloaded')]
    if all(type(x) is int and x >= 0 for x in values) and 0 < values[0] <= now:
        return values
    return None


def _delta(g, old, before, after, last):
    """成员在两次采样间新加入时，只累计它自加入后产生的流量。"""
    members = set(old['hashes']) if old else set()
    main_hash = g['hash']
    prev_main = before.get(main_hash)
    if not after[main_hash] or (old and (not prev_main or prev_main[0] != after[main_hash][0])):
        return [0, 0, 0, False]
    ok = members.issubset(g['hashes'])
    main = aux = down = 0
    for h in g['hashes']:
        cur = after.get(h)
        prev = before.get(h)
        if cur and not prev and h not in members and cur[0] > last:
            prev = [cur[0], 0, 0]
        elif h not in members:
            prev = None
        if not cur or not prev or cur[0] != prev[0] or cur[1] < prev[1] or cur[2] < prev[2]:
            ok = False
            continue
        if h == g['hash']:
            main += cur[1] - prev[1]
        else:
            aux += cur[1] - prev[1]
        down += cur[2] - prev[2]
    return [main, aux, down, ok]


def sample(plugin, downloader, rows, groups, now=None, *, main_count=None):
    """每个受管下载器每小时批量提交一次。断档后重建基线，不跨越断档作差。"""
    now = int(time.time() if now is None else now)
    data = _read(plugin, downloader)
    last = data.get('sampled_at', 0)
    if last and now - last < HOUR:
        return False
    groups = _groups(groups)
    old = {g['hash']: g for g in data.get('groups', [])}
    before = data.get('counters', {})
    counters = {h: _counter(rows.get(h) or {}, now) for g in groups for h in g['hashes']}
    # 序列按主种添加身份分开存放。退种后保留已采到的增量，过期后自然淘汰。
    history = {}
    for key, series in data.get('history', {}).items():
        points = [p for p in series['points'] if p[1] > now - WEEK]
        if points:
            history[key] = dict(series, points=points)
    current = {}
    valid_span = last and now - last <= MAX_GAP
    for g in groups:
        h = g['hash']
        # 任一主种计数缺失时也留下缺测标记，不能因同站其它组正常而把汇总判为完整。
        added = counters[h][0] if counters[h] else 0
        key = f'{h}:{added}'
        current[h] = key
        series = history.setdefault(key, dict(site=g['site'], size=g['size'], points=[]))
        if not valid_span:
            continue
        delta = _delta(g, old.get(h), before, counters, last)
        points = series['points']
        # 合并连续的静默时段，避免为每个长期无上传任务保存 168 个相同值。
        if (delta == [0, 0, 0, True] and points and points[-1][1] == last and points[-1][2:] == delta):
            points[-1] = [max(now - WEEK, points[-1][0]), now, *delta]
        else:
            left = max(last, added) if delta[-1] else last
            points.append([left, now, *delta])
    plugin.save_data(KEY, dict(downloader=downloader, sampled_at=now, first_at=data.get('first_at', now),
                               groups=groups, main_count=main_count, counters=counters, current=current, history=history))
    return True


def _total(series, start, end, fresh):
    """区间按采样结束时刻记账。覆盖时长按并集，容量按各主种的占用字节秒求和。"""
    main = aux = down = seconds = byte_seconds = 0
    covered = []
    complete = fresh
    for item in series:
        for left, right, up, other, downloaded, valid in item['points']:
            a, b = max(left, start), min(right, end)
            if b <= a:
                continue
            if start < right <= end:
                main += up
                aux += other
                down += downloaded
            if not valid:
                complete = False
                continue
            covered.append((a, b))
            byte_seconds += (b - a) * item['size']
    prev = start
    for a, b in sorted(covered):
        seconds += max(0, b - max(a, prev))
        prev = max(prev, b)
    complete = bool(complete and seconds == end - start and seconds > 0)
    return dict(uploaded=main + aux, downloaded=down, main_uploaded=main, aux_uploaded=aux,
                hours=round(seconds / HOUR, 2), complete=complete,
                per_gib=round((main + aux) * GIB * seconds / byte_seconds, 2)
                if complete and byte_seconds else None)


def recent_uploads(plugin, downloader, ready, rows, now=None):
    """只比较身份、成员和流量计数仍与快照一致的已合格组。"""
    now = int(time.time() if now is None else now)
    data = _read(plugin, downloader)
    end = data.get('sampled_at', 0)
    if not end or not 0 <= now - end <= MAX_GAP:
        return {}
    known = {g['hash']: g for g in data['groups']}
    result = {}
    for group in ready:
        h = group.get('main', group['hashes'][0])
        g = known.get(h)
        if not g or g['hashes'] != sorted(group['hashes']) or g['size'] != group['bytes']:
            continue
        if any(not data['counters'].get(k) or data['counters'][k] != _counter(rows[k], now) for k in g['hashes']):
            continue
        series = data['history'].get(data['current'].get(h))
        if series:
            day = _total([series], end - DAY, end, True)
            if day['complete']:
                result[h] = day['uploaded']
    return result


def _low_window(points, now, end, limit):
    """以本轮为截止点。跨日界的增量整笔计入，跨 6 小时界的传输也会阻止缩短闲置。"""
    start = now - DAY
    uploaded, edge = 0, None
    for left, right, main, aux, down, valid in points:
        if type(left) is not int or type(right) is not int:
            return False
        if right <= start:
            continue
        if valid is not True or not 0 < left < right <= end:
            return False
        if (edge is None and left > start) or (edge is not None and left != edge):
            return False
        if any(type(n) is not int or n < 0 for n in (main, aux, down)) or down:
            return False
        # 连续零流量样本会被合并，只有静默区间可以长于最大采样间隔。
        if main + aux and (right - left > MAX_GAP or right > now - 6 * HOUR):
            return False
        uploaded += main + aux
        edge = right
    return edge == end and 0 < uploaded < limit


def _same_sample(row, prior, end, size):
    if not row or type(row.get('total_size')) is not int or row['total_size'] != size:
        return False
    return (isinstance(prior, list) and all(type(n) is int for n in prior)
            and prior == _counter(row, end))


def low_uploads(plugin, downloader, rows, threshold_mib, now=None) -> dict[str, tuple[str, ...]]:
    """只读整组小额上传证据。调用方另行核对实际文件组、保留期、Tracker 和考核。"""
    if type(threshold_mib) is not int or not 1 <= threshold_mib <= 1024:
        return {}
    try:
        now = int(time.time() if now is None else now)
        data = _read(plugin, downloader)
        end = data.get('sampled_at', 0)
        if not end or not 0 <= now - end <= MAX_GAP:
            return {}
        result = {}
        for g, raw in zip(_groups(data['groups']), data['groups']):
            h, members = g['hash'], g['hashes']
            # 本次实时计数与末次快照逐项相等，才能把末尾未采样的时间视作静默。
            if raw['hashes'] != members or not all(
                    _same_sample(rows.get(k), data['counters'].get(k), end, g['size']) for k in members):
                continue
            key = f"{h}:{data['counters'][h][0]}"
            if data['current'].get(h) != key:
                continue
            series = data['history'].get(key)
            if (series and type(series['size']) is int and series['size'] == g['size'] and series['site'] == g['site']
                    and _low_window(series['points'], now, end, threshold_mib * 1024**2)):
                result[h] = tuple(members)
        return result
    except (KeyError, AttributeError, TypeError, ValueError, RuntimeError, OverflowError):
        return {}


def report(plugin, downloader, groups=None, now=None):
    """按末次采样时刻给出近 24 小时、近 7 天、自然日和当前组明细。不会采样或写库。"""
    now = int(time.time() if now is None else now)
    data = _read(plugin, downloader)
    last = data.get('sampled_at', 0)
    end = last or now
    fresh = bool(last and 0 <= now - last <= MAX_GAP)
    history = data.get('history', {})
    records = list(history.values())
    active = data.get('groups', [])
    current = data.get('current', {})
    groups = active if groups is None else _groups(groups)
    known = {g['hash']: g for g in active}

    def periods(rows):
        return dict(day=_total(rows, end - DAY, end, fresh), week=_total(rows, end - WEEK, end, fresh))

    sites = sorted({item['site'] for item in records + groups})
    by_site = [dict(site=site, **periods([item for item in records if item['site'] == site])) for site in sites]
    details = []
    for g in groups:
        h = g['hash']
        entry = history.get(current.get(h))
        same = entry and known[h]['hashes'] == g['hashes'] and entry['size'] == g['size']
        details.append(dict(g, **periods([entry] if same else [])))

    today = datetime.fromtimestamp(end, ZoneInfo(settings.TZ)).replace(hour=0, minute=0, second=0, microsecond=0)
    days = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        start = int(day.timestamp())
        until = int((day + timedelta(days=1)).timestamp())
        days.append(dict(date=day.date().isoformat(), **_total(records, start, until, fresh)))
    return dict(sampled_at=last, first_at=data.get('first_at', 0), days=days, groups=details,
                main_count=data.get('main_count'), sites=by_site, **periods(records))
