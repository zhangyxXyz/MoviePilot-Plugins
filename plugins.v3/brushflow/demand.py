"""仅观察 qB 本地连接、流量及 Tracker 缓存，不主动上报，也不授权退种。"""

import hashlib
import json
import math
import time
from dataclasses import dataclass


KEY = 'guard_demand_window'
INTERVAL = 3600
MAX_GAP = 2 * INTERVAL
MULTI_HOURS = 7 * 24


def _signature(values):
    # Tracker URL 可能含 passkey，持久化时只留摘要。
    return hashlib.sha256(json.dumps(values, separators=(',', ':')).encode()).hexdigest()


def activity_reason(row):
    """这里只返回固定文案，不使用下载器回传的状态字符串或消息。"""
    def positive(field):
        return type(row.get(field)) is int and row[field] > 0

    if positive('dlspeed') or row.get('state') == 'downloading':
        return '正在下载'
    if positive('upspeed') or row.get('state') == 'uploading':
        return '正在上传'
    if positive('num_leechs'):
        return '当前有下载者连接'
    if positive('num_seeds'):
        return '当前有做种者连接'
    return ''


def _observable(row, now):
    """允许单纯连接进入暂停状态，传输、强制任务或统计不全时作废历史。"""
    return (
        row.get('state') in ('queuedUP', 'stalledUP') and row.get('force_start') is False
        and all(type(row.get(k)) is int and row[k] == 0 for k in
                ('upspeed', 'dlspeed', 'amount_left'))
        and all(type(row.get(k)) is int and row[k] >= 0 for k in
                ('added_on', 'completion_on', 'last_activity', 'uploaded', 'downloaded',
                 'num_leechs', 'num_seeds', 'num_incomplete', 'completed', 'total_size'))
        and type(row.get('progress')) in (int, float) and row['progress'] == 1
        and row['completed'] == row['total_size'] > 0
        and 0 < row['added_on'] <= row['completion_on'] <= now
        and 0 < row['last_activity'] <= now
    )


def quiet_row(row, now):
    return _observable(row, now) and not activity_reason(row)


def _identity(row):
    # 连接和上报会改变人数、活动时间。是否发生过实际传输按同一代任务的字节计数判断。
    return _signature([row.get(k) for k in (
        'hash', 'added_on', 'completion_on', 'uploaded', 'downloaded', 'total_size',
        'category', 'save_path', 'content_path', 'download_path', 'root_path',
    )])


@dataclass(frozen=True)
class TrackerReport:
    count: int = 0
    signal: str = ''
    updating: bool = False
    error: str = ''


def tracker_report(trackers, incomplete=0):
    """同一群体可能在多个层级重复上报。取 qB 与各真实 Tracker 的最大值。"""
    if trackers is None:
        return TrackerReport(error='Tracker 查询失败')
    real = set()
    updating = False
    count = incomplete
    for t in trackers:
        tier = t.get('tier')
        if type(tier) is not int or tier < -1:
            return TrackerReport(error='Tracker 层级不明')
        if tier == -1:
            continue
        status = t.get('status')
        if type(status) is not int or status not in (2, 3):
            errors = {0: 'Tracker 已停用', 1: 'Tracker 尚未上报', 4: 'Tracker 上报失败'}
            reason = errors.get(status) if type(status) is int else None
            return TrackerReport(error=reason or 'Tracker 状态不明')
        if status == 3:
            # 更新中的人数可能暂缺。仍检查其他层级，不能掩盖真实失败。
            updating = True
        else:
            n = t.get('num_leeches')
            if type(n) is not int or n < 0:
                return TrackerReport(error='Tracker 下载人数不明')
            count = max(count, n)
        url = t.get('url')
        real.add((tier, url.strip() if isinstance(url, str) else ''))
    if not real:
        return TrackerReport(error='缺少真实 Tracker')
    if (count or updating) and not all(url for _, url in real):
        return TrackerReport(error='Tracker 地址不明')
    return TrackerReport(count, _signature(sorted(real)), updating)


def _valid(entry, identity, now):
    if not isinstance(entry, dict) or entry.get('id') != identity:
        return False
    if any(type(entry.get(k)) is not int for k in ('first', 'last', 'count', 'elapsed', 'peak')):
        return False
    first, last, n = entry['first'], entry['last'], entry['count']
    return (n > 0 and 0 < first <= last <= now and now - last <= MAX_GAP
            and (n - 1) * INTERVAL <= last - first <= (n - 1) * MAX_GAP
            and 0 <= entry['elapsed'] <= last - first and entry['peak'] >= 0
            and type(entry.get('paused')) is bool)


class DemandWindow:
    """每小时合并一次采样。仅两端均健康且无连接的间隔计时，预览只读。"""

    def __init__(self, plugin, downloader_name, hours=0, *, read_only=False):
        self.plugin = plugin
        self.name = downloader_name
        self.read_only = read_only
        self.hours = max(48, hours) if type(hours) in (int, float) and math.isfinite(hours) and hours > 0 else 0
        self.entries = {}
        if self.hours:
            data = plugin.get_data(KEY)
            if (isinstance(data, dict) and data.get('downloader') == self.name
                    and data.get('hours') == self.hours and isinstance(data.get('entries'), dict)):
                self.entries = data['entries'].copy()

    def _save(self):
        self.plugin.save_data(KEY, {'downloader': self.name, 'hours': self.hours, 'entries': self.entries.copy()})

    def observe(self, rows, qbc, now=None):
        """从任务完成后开始观察，按观察期内的下载人数峰值确定所需时长。"""
        if not self.hours or self.read_only:
            return
        now = int(time.time() if now is None else now)
        sampled = {}
        for h, row in rows.items():
            if not h or row.get('hash') != h or not _observable(row, now):
                continue
            identity = _identity(row)
            prev = self.entries.get(h)
            valid = _valid(prev, identity, now)
            connected = bool(activity_reason(row))
            if valid and now - prev['last'] < INTERVAL:
                # 即使两次整点采样间有过连接，该段时间也不能计入闲置。
                sampled[h] = dict(prev, paused=prev['paused'] or connected,
                                  peak=max(prev['peak'], row['num_incomplete']) if prev['peak'] else 0)
                continue
            try:
                report = tracker_report(qbc.torrents_trackers(torrent_hash=h), row['num_incomplete'])
            except Exception:
                report = TrackerReport(error='Tracker 查询失败')
            paused = connected or report.updating
            # 异常和无人记录只用于限频。两次健康采样之间人数波动时取更严格的观察期。
            entry = dict(id=identity, signal=report.signal, first=now, last=now, count=1,
                         paused=paused, elapsed=0, peak=report.count)
            if (valid and prev['peak'] and prev.get('signal') == report.signal
                    and not report.error and (report.count or paused)):
                delta = 0 if paused or prev['paused'] else now - prev['last']
                entry.update(first=prev['first'], count=prev['count'] + 1,
                             elapsed=prev['elapsed'] + delta, peak=max(prev['peak'], report.count))
            sampled[h] = entry
        if sampled != self.entries:
            self.entries = sampled
            self._save()

    def reason(self, row, trackers, now=None):
        """临退复核只允许否决、暂停或提高门槛，不增加观察时长。返回空串表示本项通过。"""
        now = int(time.time() if now is None else now)
        h = row.get('hash')
        prev = self.entries.get(h)
        active = activity_reason(row)
        if not _observable(row, now):
            report = TrackerReport(error=active or '任务状态或传输统计不完整')
        else:
            try:
                report = tracker_report(trackers, row['num_incomplete'])
            except (KeyError, TypeError, AttributeError):
                report = TrackerReport(error='Tracker 数据不完整')
        paused = bool(active) or report.updating
        continuous = (not report.error and (report.count or paused) and _valid(prev, _identity(row), now)
                      and prev['peak'] and prev.get('signal') == report.signal
                      and prev['first'] >= row['completion_on'])
        if continuous:
            prev = dict(prev, paused=prev['paused'] or paused, peak=max(prev['peak'], report.count))
            if not self.read_only and self.entries[h] != prev:
                self.entries[h] = prev
                self._save()
        elif not self.read_only and isinstance(prev, dict) and prev.get('peak'):
            del self.entries[h]
            self._save()
        if active or report.error:
            return active or report.error
        if report.updating:
            return 'Tracker 正在更新'
        if not report.count:
            return ''
        label = f'Tracker 显示 {report.count} 人下载'
        if not self.hours:
            return f'{label}，未启用闲置观察'
        peak = prev['peak'] if continuous else report.count
        if peak > 1 and report.count == 1:
            label += f'，本轮峰值 {peak} 人'
        required = max(self.hours, MULTI_HOURS) if peak > 1 else self.hours
        elapsed = prev['elapsed'] if continuous else 0
        if elapsed < required * INTERVAL:
            return f'{label}，已观察 {elapsed // INTERVAL}/{required:g} 小时'
        if prev['paused']:
            return f'{label}，等待下一次无连接且上报正常的采样'
        return ''

    def idle(self, row, trackers, now=None):
        return not self.reason(row, trackers, now)
