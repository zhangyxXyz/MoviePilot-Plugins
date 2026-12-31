"""失效退种。只接受独立实时证据，不调用文件删除、暂停、校验或补下载。"""

import hashlib
import json
import math
import re
import time
from urllib.parse import parse_qs, urlsplit

from .retire_hr import eligibility
from .tombstone import deleted_detail, unregistered


class Hold(Exception):
    """本次不足以退出任务。"""


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def target(gateway, row, sid, binding, now=None):
    """只使用本次任务的原生详情链接或曾以完整 Hash 核对的绑定。拒绝标题搜索及冲突。"""
    profile = gateway.policies[sid]
    root = gateway.sites[sid]
    if (profile.verification != 'nexusphp' or not root.get('is_active', True)
            or not root.get('cookie') or urlsplit(root['url']).scheme != 'https'):
        raise Hold('本站未启用或缺少可验证的详情适配')
    comment = gateway.native_detail(row).strip()
    matches = re.findall(r'https?://[^\s<>"\x27]+', comment, re.I)
    if len(matches) > 1 or (comment and not matches and not binding):
        raise Hold('种子备注缺少唯一的本站链接')
    candidates = []
    if binding is not None:
        # 旧版从详情页完整 Hash 建立的绑定仅含 verified_at。
        # 此类记录只能用来对照本次的原生链接，不能独立提供删除依据。
        verified = binding.get('hash_verified_at')
        if now is None:
            now = time.time()
        if verified is None and matches:
            verified = binding.get('verified_at')
        if (binding.get('site_id') != sid or binding.get('hash') != row.torrent.hash
                or not matches and 'identity_hash' not in binding
                or binding.get('identity_hash', row.torrent.hash) != row.torrent.hash
                or type(verified) not in (float, int) or not 0 < verified <= now):
            raise Hold('详情绑定未经完整哈希确认')
        candidates.append(binding['url'])
    if matches:
        candidates += matches
    urls = set()
    for link in candidates:
        parsed = urlsplit(link)
        ids = parse_qs(parsed.query, keep_blank_values=True).get(profile.detail_id_param, [])
        if len(ids) != 1 or not re.fullmatch('[1-9][0-9]{0,18}', ids[0]) or parsed.fragment:
            raise Hold('站内种子编号不唯一')
        urls.add(gateway.canonical_detail(sid, link))
    if len(urls) != 1:
        raise Hold('缺少可信详情或站内编号冲突')
    url, = urls
    return url, parse_qs(urlsplit(url).query)[profile.detail_id_param][0]


def inactive(row, now):
    """客户端仍做种且无活动连接。TR 的错误 2 可为站点拒绝，本地文件错误不得放行。"""
    t = row.torrent
    if not (row.client_state in {'stalledUP', 'queuedUP', '5', '6'}
            and t.completed and t.healthy and row.progress == 1 and row.idle_peers
            and row.download_speed == row.upload_speed == 0 and row.total_size and row.total_size > 0
            and all(type(v) in (int, float) and math.isfinite(v) and v >= 0
                    for v in (row.uploaded, row.downloaded))
            and row.added_at and 0 < row.added_at <= now and row.path
            and re.fullmatch('[0-9a-f]{40}(?:[0-9a-f]{24})?', t.hash)):
        raise Hold('状态、选集或连接不满足空闲做种条件')
    if row.client_state in {'5', '6'}:
        for group in row.trackers.values():
            for tracker in group:
                at = tracker.get('time')
                if not at or not row.added_at <= at <= now or now - at > 6 * 3600:
                    raise Hold('缺少本次任务近期的 Tracker 回执')


class Retirement:
    def __init__(self, gateway, cfg, read, save, stopped, clock=time.time, sleep=time.sleep):
        self.g, self.cfg, self.read, self.save = gateway, cfg, read, save
        self.stopped, self.clock = stopped, clock
        # 单次使用的网关继续共享总配额。站点声明的间隔优先，并限制短时连发。
        for sid in cfg.unregistered_sites:
            policy = gateway.policies.get(sid)
            site = gateway.sites.get(sid, {})
            if policy:
                gap = max(5, policy.request_gap_seconds, float(site.get('limit_seconds') or 0),
                          float(site.get('limit_interval') or 0) / max(1, int(site.get('limit_count') or 0)))
                gateway.policies[sid] = policy.model_copy(update={'request_gap_seconds': gap})
        gateway.configure_verification(read, save, stopped)
        self.attempts = 0
        self.sleep = sleep

    def _wait_until(self, due):
        """定时与间隔相同时容纳少量请求耗时。全轮共用等待预算，绝不提前操作。"""
        now = self.clock()
        while 0 < due - now <= self.wait_left:
            if self.stopped():
                raise InterruptedError()
            delay = min(due - now, 0.25)
            self.sleep(delay)
            self.wait_left -= delay
            previous, now = now, self.clock()
            if now <= previous:
                break
        if self.stopped():
            raise InterruptedError()
        return now

    def candidate(self, row):
        t = row.torrent
        if not t.sites_complete or len(t.site_ids) != 1 or set(row.trackers) != set(t.site_ids):
            return None
        sid, = t.site_ids
        if (sid not in self.cfg.unregistered_sites or sid not in self.g.sites
                or not self.cfg.all_sites and sid not in self.cfg.site_ids):
            return None
        policy = self.g.policies.get(sid)
        if policy and policy.verification == 'nexusphp' and unregistered(row.trackers[sid], policy.tracker_hosts):
            return sid
        return None

    def identity(self, row, sid, entry):
        """两轮和执行前对照同一身份、文件、账号、策略。持久化摘要不包含原文。"""
        t = row.torrent
        if self.candidate(row) != sid:
            raise Hold('Tracker 或站点归属发生变化')
        inactive(row, self.clock())
        binding = (self.read('bindings') or {}).get(f'{sid}:{t.hash}')
        url, tid = target(self.g, row, sid, binding, self.clock())
        allowed, reason, account = eligibility(row, self.g.sites[sid], sid, tid,
                                               self.cfg.use_hr, self.clock())
        entry['hr'] = reason
        if not allowed:
            raise Hold(reason)
        files = self.g.inspect(row, blocks=False)
        if not (files.mapped and files.selected_complete and files.wanted
                and not files.temporary and files.wanted <= files.files.keys()):
            raise Hold('选中文件、临时文件或目录映射需核对')
        # 两轮之间发生过传输，即使采样时恰好空闲，也需要重新观察。
        key = digest([t.downloader, t.hash, row.added_at, row.task_id, row.total_size, t.name,
                      row.client_state, row.uploaded, row.downloaded, row.temporary,
                      row.path, row.content_path, row.category, sorted(t.tags), sid, url, account,
                      self.g.verifier.fingerprint(sid), self.cfg.model_dump(),
                      sorted((p, files.files[p]) for p in files.wanted)])
        return key, url, account

    def commit(self, row, sid, entry, stamp, receipt_id, receipts):
        """持久化请求再复查单个任务。结果不确定时留存回执，不会静默重试。"""
        t = row.torrent
        latest, = self.g.snapshot(t.downloader, hashes=[t.hash])
        if self.identity(latest, sid, entry)[0] != stamp or self.clock() < entry['due']:
            raise Hold('任务身份、标签、文件或考核发生变化')
        if self.stopped():
            raise InterruptedError()
        if (self.read('retirement_receipts') or {}) != receipts:
            raise Hold('执行记录已变化')
        receipt = {'at': self.clock(), 'status': 'requested', 'hash': t.hash, 'downloader': t.downloader}
        receipts[receipt_id] = receipt
        self.save('retirement_receipts', receipts)
        if (self.read('retirement_receipts') or {}).get(receipt_id) != receipt:
            raise Hold('无法确认操作记录，已取消')
        # 保存意图、回读数据库期间也可能有用户操作。在发出请求前最后核对一次。
        try:
            if self.stopped():
                raise InterruptedError()
            latest, = self.g.snapshot(t.downloader, hashes=[t.hash])
            if self.identity(latest, sid, entry)[0] != stamp or self.clock() < entry['due']:
                raise Hold('即将执行时发现任务或时钟变化，重新观察')
            if self.stopped():
                raise InterruptedError()
        except Exception:
            # 仅在尚未调用下载器、且没有其他写入时撤回本轮意图。
            if self.read('retirement_receipts') == receipts:
                receipts.pop(receipt_id)
                self.save('retirement_receipts', receipts)
            raise
        self.attempts += 1
        confirmed = False
        try:
            if self.g.apply(latest.torrent, 'delete') is True:
                confirmed = self.g.confirm(latest.torrent, 'delete', []) is True
        except Exception:
            pass
        receipt['status'] = 'confirmed' if confirmed else 'unconfirmed'
        self.save('retirement_receipts', receipts)
        if not confirmed:
            raise Hold('退种结果待核验，禁止自动重试')
        entry.update(kind='已退种', reason='下载器确认任务已移除，保留数据文件')

    def scan(self, scheduled=False):
        """手动预览不累计观察次数。只有明确授权的定时任务能退出种子。"""
        cfg = self.cfg
        automatic = bool(scheduled and cfg.unregistered_enabled and cfg.unregistered_auto)
        self.wait_left = 15.0
        observations = self.read('retirement_observations') or {}
        receipts = self.read('retirement_receipts') or {}
        errors, items, candidates, updated = [], [], [], {}
        total = 0
        for name in cfg.downloaders:
            if self.stopped():
                raise InterruptedError()
            try:
                rows = self.g.snapshot(name)
                hashes = {r.torrent.hash for r in rows}
                if len(hashes) != len(rows) or any(r.torrent.downloader != name for r in rows):
                    raise ValueError()
                total += len(rows)
                for row in rows:
                    sid = self.candidate(row)
                    if sid:
                        key = f'{name}:{row.torrent.hash}'
                        candidates.append((key, row, sid))
            except Exception:
                errors.append(f'{name} 读取失败，本轮不退出任务')
        # 先处理已到期的记录。单站配额不足时按上次查询时间轮换。
        attempts = self.read('retirement_checked') or {}
        checked = {}
        candidates.sort(key=lambda c: (c[0] not in observations, attempts.get(c[0], 0), c[0]))
        for key, row, sid in candidates:
            if self.stopped():
                raise InterruptedError()
            t = row.torrent
            entry = dict(key=key, name=t.name, downloader=t.downloader, hash=t.hash, site_ids=[sid],
                         kind='保留', reason='', tracker='本站全部明确未注册', hr='待核验', detail='未访问')
            items.append(entry)
            old = observations.get(key) or {}
            if key in attempts:
                checked[key] = attempts[key]
            try:
                rid = digest([key, row.added_at])
                if rid in receipts:
                    raise Hold('本次任务已有操作记录，禁止自动重试')
                stamp, url, account = self.identity(row, sid, entry)
                now = self.clock()
                first = old.get('first_at', 0)
                gap = cfg.unregistered_hours * 3600
                if old.get('stamp') != stamp or not 0 < first <= now or now-first > max(2*gap, 86400):
                    first = 0
                if (first and now < first + gap and automatic and not errors
                        and self.attempts < cfg.unregistered_limit):
                    now = self._wait_until(first + gap)
                if first and now < first + gap:
                    updated[key] = old
                    entry.update(kind='观察中', reason='等待复核间隔', detail='首轮已核实失效',
                                 first_at=first, due=first+gap, count=1)
                    continue
                if automatic and self.attempts >= cfg.unregistered_limit:
                    if first:
                        updated[key] = old
                    raise Hold('已到本轮退种上限，下轮复核')
                # 不采用搜索结果、旧网页缓存或单独的 HTTP 状态码。
                page = self.g.verifier.fetch(sid, url, category='detail')
                checked[key] = self.clock()
                if not page or not deleted_detail(page, self.g.sites[sid]['url'], account):
                    entry['detail'] = '未确认失效'
                    raise Hold('详情仍可用或缺少本站已登录的失效提示')
                entry['detail'] = '已登录，详情明确失效'
                if first and checked[key] < first + gap:
                    raise Hold('时钟变化，重新观察')
                if not first:
                    first = checked[key]
                    updated[key] = dict(stamp=stamp, first_at=first)
                    entry.update(kind='观察中' if scheduled else '预览', first_at=first, due=first+gap, count=1,
                                 reason='等待下一轮独立核实' if scheduled else '首次核对符合，预览不累计')
                    continue
                entry.update(first_at=first, due=first+gap, count=2)
                if not automatic or errors:
                    entry.update(kind='保留', reason='当前只预览或有下载器离线')
                    updated[key] = old
                    continue
                self.commit(row, sid, entry, stamp, rid, receipts)
            except Hold as exc:
                entry['reason'] = str(exc)
            except InterruptedError:
                raise
            except Exception as exc:
                entry['reason'] = f'复核中断（{type(exc).__name__}），保持保护'
        if not self.stopped():
            if not scheduled:
                # 预览不新增或延长观察。恢复、证据冲突或任务身份改变时撤销旧依据。
                updated = {k: v for k, v in observations.items() if updated.get(k) == v}
            if observations != updated:
                self.save('retirement_observations', updated)
            if scheduled and checked != attempts:
                self.save('retirement_checked', checked)
        return dict(total=total, items=items, errors=errors, automatic=automatic)
