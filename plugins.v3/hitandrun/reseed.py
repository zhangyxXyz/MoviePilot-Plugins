"""手动补核历史零下载辅种。仅依据站内详情和本人做种表，绝不从片名推断。"""
import re
import time
from urllib.parse import parse_qs, urlsplit

from lxml import html

from . import online
from .policy import finite


def detail_matches(body, rule, tid, key):
    doc = html.fromstring(body)
    if doc.xpath('//input[@type="password"]'):
        return False
    account, entry = False, False
    for href in doc.xpath('//a/@href'):
        link = urlsplit(href)
        if (link.scheme or link.netloc) and not online.trusted_host(href, rule.adapter):
            continue
        ids = parse_qs(link.query).get("id")
        account |= link.path.lstrip('/') == 'userdetails.php' and ids == [rule.account_id]
        entry |= link.path.lstrip('/') == 'download.php' and ids == [tid]
    hashes = []
    for cell in doc.xpath('//tr[./td[normalize-space(.)="种子文件"]]/td//td'):
        match = re.fullmatch(r'Hash码\s*[:：]\s*([a-fA-F0-9]{40})', online._text(cell))
        if match:
            hashes.append(match[1].lower())
    return account and entry and hashes == [key]


def listing(body, adapter):
    """核对列名、个人累计下载和站内做种时间，每个 ID 只接受唯一行。"""
    doc = html.fromstring(body)
    headers = doc.xpath('//tr[./td[normalize-space(.)="做种时间"] or ./th[normalize-space(.)="做种时间"]]')
    if len(headers) != 1 or doc.xpath('//input[@type="password"]'):
        raise online.CheckError("未识别本人做种表")
    columns = [online._text(t) for t in headers[0].xpath('./td|./th')]
    if any(columns.count(k) != 1 for k in ('标题','下载','做种时间')):
        raise online.CheckError("做种表列名不匹配")
    result = {}
    for tr in headers[0].xpath('ancestor::table[1]')[0].xpath('./tr|./tbody/tr'):
        if tr == headers[0]:
            continue
        cells = tr.xpath('./td')
        if len(cells) != len(columns):
            raise online.CheckError("做种表行不完整")
        links = cells[columns.index('标题')].xpath('.//a/@href')
        ids = {online.detail_id(href, adapter) for href in links} - {None}
        if len(ids) != 1 or ids & result.keys():
            raise online.CheckError("站内种子编号不唯一")
        downloaded = online._text(cells[columns.index('下载')])
        duration = online._text(cells[columns.index('做种时间')])
        m = re.fullmatch(r'(?:(\d+)天\s*)?([01]?\d|2[0-3]):([0-5]\d):([0-5]\d)', duration)
        seconds = 0
        if m and re.fullmatch(r'0(?:\.0+)?\s*(?:K?B|KiB)', downloaded):
            seconds = int(m[1] or 0)*86400 + int(m[2])*3600 + int(m[3])*60 + int(m[4])
        result[ids.pop()] = seconds
    return result


def valid_round(rule, site, cache, ttl, now, *, allow_refreshing_passes=False):
    cursor = cache.get("cursor")
    # 历史转移核对可用仍在有效期内的上一完整轮。只允许本轮两类限制均已查完、仅余已达标页。
    refreshing = False
    if (allow_refreshing_passes and isinstance(cursor, list) and len(cursor) == 2
            and cursor[0] == "passed" and type(cursor[1]) is int and cursor[1] > 0
            and cache.get("single_negative") is True):
        stamps = [finite(cache.get("completed_round"))]
        for k in ("pending", "failed"):
            stamps.extend(finite(cache.get(field, {}).get(k)) for field in ("negative_started", "negative_checked"))
        refreshing = all(stamps) and stamps[0] < stamps[1] and stamps == sorted(stamps)
    if (not rule or rule.adapter != 'carpt' or rule.mode != 'prefer' or rule.detection != 'all'
            or not rule.account_id or not site.get('is_active') or not cache.get('tested')
            or cache.get('binding') != online.fingerprint(rule, site)
            or cache.get('adapter') != rule.adapter or cache.get('account_id') != rule.account_id
            or cache.get('error') or cache.get('login') or cache.get('resolutions')
            or (cursor != ['pending', 0] and not refreshing) or not isinstance(cache.get('rows'), dict)
            or set(cache.get('categories', [])) != set(online.CATEGORIES[rule.adapter][1])):
        return 0
    times = [finite(cache.get('completed_round'))] + [
        finite(cache.get('negative_checked', {}).get(k)) for k in ('pending','failed')]
    return min(times) if all(times) and max(times) <= now and min(times) + ttl > now else 0


def identity(row, task, rule, site):
    return dict(binding=online.fingerprint(rule, site), site_id=rule.site_id, downloader=task.downloader,
                hash=row['hash'], added=row['added_at'], done=row['completed_at'], size=row['total_size'])


def eligible(row, rule, now):
    added, done = finite(row.get('added_at')), finite(row.get('completed_at'))
    return bool(rule.trigger == 'completed' and rule.deadline_hours and rule.seed_hours > 0
                and row.get('sites_complete') and row['site_ids'] == [rule.site_id]
                and row['completed'] and added and done and 0 < added <= done <= now
                and done + rule.deadline_hours * 3600 <= now and row.get('downloaded') == 0
                and (finite(row.get('total_size')) or 0) > 0
                and (finite(row.get('seed_seconds')) or 0) >= rule.seed_hours * 3600
                and set(row['tags']) in ({'已整理'}, {'辅种'}, {'已整理','辅种'}))


def collect(rule, task, cfg, gateway, cache, selections, stop):
    """只按指定站点编号请求。每批最多十个，读取有上限，复用已有的站点最小请求间隔。"""
    site = gateway.sites.get(rule.site_id, {})
    opts = rule.options(cfg.defaults)
    ttl = opts.ttl_minutes * 60
    now = time.time()
    if not valid_round(rule, site, cache, ttl, now) or not opts.apply_tags:
        raise online.CheckError("需先查全有效的本人四类考核记录并开启结果共享")
    if (not isinstance(selections, dict) or not 1 <= len(selections) <= 10
            or not all(isinstance(k, str) and re.fullmatch('[a-f0-9]{40}', k)
                       and isinstance(v, str) and re.fullmatch('[1-9][0-9]{0,18}', v)
                       for k,v in selections.items()) or len(set(selections.values())) != len(selections)):
        raise online.CheckError("请提供完整哈希及唯一的站内种子编号")
    if gateway.service(task.downloader).type != 'qbittorrent':
        raise online.CheckError("只核验 qBittorrent 的历史辅种")
    chosen = {}
    for key, tid in selections.items():
        rows = gateway.snapshot(task.downloader, key)
        if (len(rows) != 1 or rows[0]['hash'] != key or not eligible(rows[0], rule, now)
                or tid in cache['rows']):
            raise online.CheckError("本次下载身份、做种时长、考核或零下载条件不符合")
        chosen[key] = rows[0]

    def get(path, **params):
        spacing = max(1, opts.gap_seconds, int(site.get('limit_seconds') or 0),
                      int(site.get('limit_interval') or 0) / max(1, int(site.get('limit_count') or 0)))
        wait = cache.get('last_request', 0) + spacing - time.time()
        if wait > 30 or stop.is_set() or (wait > 0 and stop.wait(wait)):
            raise online.CheckError("站点请求间隔未到或任务已中断")
        cache['last_request'] = time.time()
        return online.request_html(rule, site, path, params)

    account_rows = {}
    for page in range(opts.page_limit):
        params = dict(userid=rule.account_id, type='seeding', page=page)
        chunk = listing(get('getusertorrentlistajax.php', **params), rule.adapter)
        if account_rows.keys() & chunk.keys():
            raise online.CheckError("做种列表翻页期间有变化，请稍后再试")
        account_rows.update(chunk)
        if all(tid in account_rows for tid in selections.values()):
            break
    result = {}
    for key, tid in selections.items():
        if account_rows.get(tid, 0) < max(rule.seed_hours, rule.rule_seed_hours) * 3600:
            raise online.CheckError("未找到本人零下载且做种时间充足的记录")
        if not detail_matches(get('details.php', id=tid), rule, tid, key):
            raise online.CheckError("站点登录、详情编号或完整哈希不匹配")
        result[f"{task.downloader}:{key}"] = dict(
            identity=identity(chosen[key], task, rule, site), tid=tid, at=now, seconds=account_rows[tid])
    return result


def apply(proof, record, row, task, cfg, gateway, caches, result, now):
    """补核只授予短期回收许可。永不替代已有的待考、失败或资料冲突。"""
    if (not isinstance(proof, dict) or len(row.get("site_ids", [])) != 1
            or not result.get("can_transfer") or result.get('state') != 'released'
            or result.get('reclaim_until') or record.get('restrictions') or record.get('identity_conflict')
            or record.get('legacy_review') or record.get('inherited') or record.get('origin_added_at')
            or record.get('history_exempt') or any(record.get('signals', {}).values())):
        return
    sid = row['site_ids'][0]
    rule = gateway.policies.get(sid)
    site = gateway.sites.get(sid, {})
    if not rule or not eligible(row, rule, now) or proof.get('identity') != identity(row, task, rule, site):
        return
    cache = caches.get(str(sid), {})
    ttl = rule.options(cfg.defaults).ttl_minutes * 60
    at, tid = finite(proof.get('at')), proof.get('tid')
    checked = valid_round(rule, site, cache, ttl, now)
    if (not at or not checked or not 0 <= now-at < ttl or not tid or tid in cache['rows']
            or min(at,checked) < row['completed_at'] + rule.deadline_hours * 3600
            or record.get('torrent_ids', {}).get(str(sid)) not in (None, tid)
            or row.get('detail_id') not in (None, tid)
            or (finite(proof.get('seconds')) or 0) < max(rule.seed_hours, rule.rule_seed_hours) * 3600):
        return
    result['reclaim_until'] = min(at, checked) + ttl
    result['reason'] += ' · 本人零下载辅种与详情哈希已核验，考核期已过'
    result['details'][0]['reseed_checked'] = True
