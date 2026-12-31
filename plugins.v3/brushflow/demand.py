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


def _identity(row, *, with_traffic=True):
    # 连接和上报会改变人数、活动时间。是否发生过实际传输按同一代任务的字节计数判断。
    return _signature([row.get(k) for k in (
        'hash', 'added_on', 'completion_on', 'uploaded', 'downloaded', 'total_size',
        'category', 'save_path', 'content_path', 'download_path', 'root_path',
    ) if with_traffic or k not in ('uploaded', 'downloaded')])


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


def _valid(entry, identity, now, grace=0):
    if not isinstance(entry, dict) or entry.get('id') != identity:
        return False
    if any(type(entry.get(k)) is not int for k in ('first', 'last', 'count', 'elapsed', 'peak')):
        return False
    first, last, n = entry['first'], entry['last'], entry['count']
    if 'zero_since' in entry and (entry.get('paused') is not True or not entry['peak'] or not grace
                                  or type(entry['zero_since']) is not int or not first <= entry['zero_since'] <= now):
        return False
    if 'resumed_at' in entry and (not grace or 'zero_since' in entry
                                  or type(entry['resumed_at']) is not int or not first <= entry['resumed_at'] <= last
                                  or type(entry.get('grace_used')) is not int or not 0 < entry['grace_used'] <= grace):
        return False
    return (n > 0 and 0 < first <= last <= now and now - last <= MAX_GAP
            and (n - 1) * INTERVAL <= last - first <= (n - 1) * MAX_GAP
            and 0 <= entry['elapsed'] <= last - first and entry['peak'] >= 0
            and type(entry.get('paused')) is bool)


def _diagnose(entry, prev, reason, now):
    """只存最近一次状态变化的固定原因，不记录原始 URL、异常或逐轮日志。"""
    if isinstance(prev, dict) and prev.get('last_reason') and (not reason or prev['last_reason'] == reason):
        entry.update(last_reason=prev['last_reason'], reason_at=prev.get('reason_at'))
    elif reason:
        entry.update(last_reason=reason, reason_at=now)
    return entry


class DemandWindow:
    """每小时合并一次采样。仅两端均健康且无连接的间隔计时，预览只读。"""

    def __init__(self, plugin, downloader_name, hours=0, *, read_only=False):
        self.plugin = plugin
        self.name = downloader_name
        self.read_only = read_only
        self.hours = max(48, hours) if type(hours) in (int, float) and math.isfinite(hours) and hours > 0 else 0
        grace = getattr(plugin, '_global_tracker_grace_hours', 0)
        self.grace = grace * INTERVAL if type(grace) is int and 0 < grace <= 2 else 0
        self.entries = {}
        if self.hours:
            data = plugin.get_data(KEY)
            if (isinstance(data, dict) and data.get('downloader') == self.name
                    and data.get('hours') == self.hours and isinstance(data.get('entries'), dict)):
                self.entries = data['entries'].copy()

    def _save(self):
        self.plugin.save_data(KEY, {'downloader': self.name, 'hours': self.hours, 'entries': self.entries.copy()})

    def proof(self, hashes):
        """归零与恢复不能沿用变化前已通过的退种复核。"""
        changes = []
        for h in sorted(hashes):
            entry = self.entries.get(h)
            if isinstance(entry, dict) and ('zero_since' in entry or 'resumed_at' in entry):
                changes.append((h, entry.get('zero_since'), entry.get('resumed_at'), self.grace))
        return changes

    def _continuity(self, prev, row, report, now, valid, paused):
        """定时采样和临退复核共用。返回能否接续、首次归零时刻、上次中断原因。"""
        if report.error:
            return False, None, report.error
        if not isinstance(prev, dict) or not prev.get('peak'):
            return False, None, ''
        if not valid or prev['first'] < row['completion_on']:
            if prev.get('id') != _identity(row):
                if not prev.get('subject'):
                    return False, None, '任务或流量变化'
                same = prev['subject'] == _identity(row, with_traffic=False)
                return False, None, '传输计数变化' if same else '任务身份变化'
            return False, None, '采样间隔过长或记录无效'
        if prev.get('signal') != report.signal:
            return False, None, 'Tracker 变化'
        zero = prev.get('zero_since')
        if zero is not None and (not self.grace or now - zero > self.grace):
            return False, None, '人数归零超出宽限期'
        if paused:
            return True, zero, 'Tracker 更新中，暂停累计' if report.updating else '有连接，暂停累计'
        if not report.count:
            if not self.grace:
                return False, None, 'Tracker 人数归零'
            return True, zero or now, '人数暂时归零，暂停累计'
        return True, zero, ''

    def observe(self, rows, qbc, now=None):
        """从任务完成后开始观察，按观察期内的下载人数峰值确定所需时长。"""
        if not self.hours or self.read_only:
            return
        now = int(time.time() if now is None else now)
        sampled = {}
        for h, row in rows.items():
            if not h or row.get('hash') != h:
                continue
            prev = self.entries.get(h)
            if not _observable(row, now):
                if isinstance(prev, dict):
                    sampled[h] = _diagnose({}, prev, activity_reason(row) or '任务状态或传输统计不完整', now)
                continue
            identity = _identity(row)
            valid = _valid(prev, identity, now, self.grace)
            connected = bool(activity_reason(row))
            if valid and now - prev['last'] < INTERVAL:
                # 即使两次整点采样间有过连接，该段时间也不能计入闲置。
                entry = dict(prev, paused=prev['paused'] or connected,
                             peak=max(prev['peak'], row['num_incomplete']) if prev['peak'] else 0)
                sampled[h] = _diagnose(entry, prev, '有连接，暂停累计' if connected else '', now)
                continue
            try:
                report = tracker_report(qbc.torrents_trackers(torrent_hash=h), row['num_incomplete'])
            except Exception:
                report = TrackerReport(error='Tracker 查询失败')
            paused = connected or report.updating
            keep, zero, reason = self._continuity(prev, row, report, now, valid, paused)
            # 普通无人或异常记录只用于限频。宽限内的人数波动保留本轮峰值。
            entry = dict(id=identity, subject=_identity(row, with_traffic=False), signal=report.signal,
                         first=now, last=now, count=1,
                         paused=paused, elapsed=0, peak=report.count)
            if keep:
                if zero is not None:
                    if report.count and not paused:
                        # 只有新一轮健康采样可以恢复，归零区间不补计。
                        entry.update(resumed_at=now, grace_used=self.grace)
                        reason = '人数恢复，接续观察'
                    else:
                        entry.update(zero_since=zero, paused=True)
                elif 'resumed_at' in prev:
                    entry.update(resumed_at=prev['resumed_at'], grace_used=prev['grace_used'])
                delta = 0 if entry['paused'] or prev['paused'] else now - prev['last']
                entry.update(first=prev['first'], count=prev['count'] + 1,
                             elapsed=prev['elapsed'] + delta, peak=max(prev['peak'], report.count))
            sampled[h] = _diagnose(entry, prev, reason, now)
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
        continuous, zero, interruption = self._continuity(
            prev, row, report, now, _valid(prev, _identity(row), now, self.grace), paused)
        if continuous:
            entry = dict(prev, paused=prev['paused'] or paused, peak=max(prev['peak'], report.count))
            if zero is not None:
                entry.pop('resumed_at', None)
                entry.pop('grace_used', None)
                entry.update(zero_since=zero, paused=True)
            prev = _diagnose(entry, prev, interruption, now)
        elif isinstance(prev, dict) and prev.get('peak'):
            prev = _diagnose({}, prev, interruption, now)
        if not self.read_only and self.entries.get(h) != prev:
            self.entries[h] = prev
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
        if zero is not None:
            return f'{label}，人数回升，等待下一次健康采样'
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
