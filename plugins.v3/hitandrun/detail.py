"""站点级种子属性核对。个人考核另行查询，详情从不签发个人达标结论。"""
import re
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, parse_qs

from lxml import html

from .online import CheckError, fingerprint, trusted_host


def cls(name):
    return f'contains(concat(" ",normalize-space(@class)," "), " {name} ")'


def parse_audiences(text, rule, tid, torrent_hash):
    """只认本人页眉和同一条种子信息表。标题、简介及个人页眉内的 H&R 字样不是标签。"""
    if not re.fullmatch(r'[1-9]\d{0,18}', tid) or not re.fullmatch('[a-f0-9]{40}(?:[a-f0-9]{24})?', torrent_hash):
        raise CheckError("种子身份无效")
    doc = html.fromstring(text, parser=html.HTMLParser(no_network=True))
    def ids(links, path):
        result = set()
        for link in links:
            target = urlsplit(link)
            if ((target.scheme or target.netloc) and not trusted_host(link, rule.adapter)
                    or target.path.lstrip("/") != path):
                raise CheckError("链接归属不符")
            values = parse_qs(target.query, keep_blank_values=True).get("id", [])
            if len(values) != 1:
                raise CheckError("站内 ID 不唯一")
            result.update(values)
        return result

    users = doc.xpath(f'//*[{cls("site-userbar__name")}]//a[contains(@href,"userdetails.php")]/@href')
    if doc.xpath('//input[@type="password"]') or ids(users, 'userdetails.php') != {rule.account_id}:
        raise CheckError("详情页登录失效或账号不符", login=True)
    titles = doc.xpath('//h1[@id="top"]')
    downloads = doc.xpath('//tr[td[1][normalize-space(.)="下载"]]/td[2]')
    if not downloads and any(msg in doc.text_content() for msg in ("该种子可能已被删除", "种子不存在")):
        raise CheckError("本站详情不可用，可能已删除、移出列表或编号无效")
    if len(titles) != 1 or len(downloads) != 1:
        raise CheckError("详情页结构变化，需核实")
    links = downloads[0].xpath('.//a[contains(@href,"download.php?")]/@href')
    if ids(links, "download.php") != {tid}:
        raise CheckError("详情页种子 ID 不匹配")
    hashes = doc.xpath('//tr[td[1][normalize-space(.)="种子文件"]]/td[2]//*[@data-hash]/@data-hash')
    if [v.strip().lower() for v in hashes] != [torrent_hash]:
        raise CheckError("站内种子与下载任务哈希不匹配")
    def cell(name):
        cells = doc.xpath(f'//tr[td[1][normalize-space(.)="{name}"]]/td[2]')
        if len(cells) != 1:
            raise CheckError("未找到唯一的种子属性栏")
        return cells[0]

    labels, basic = cell("标签"), cell("基本信息")
    groups = labels.xpath(f'.//*[{cls("detail-tag-list")}]')
    if len(groups) != 1:
        raise CheckError("标签栏未完整加载")
    entries = groups[0].xpath(f'.//*[{cls("tags")}]')
    mark = re.compile(r'^(?:H\s*&\s*R|HIT[ -]?AND[ -]?RUN|下载考核)$', re.I)
    for node in entries:
        if any(mark.fullmatch(v.strip()) for v in (node.text_content(),node.get("title",""),node.get("alt",""))):
            return True
    if not entries or not all(t.text_content().strip() for t in entries):
        raise CheckError("标签栏为空")
    # 识别不到的新样式宁可待核验，也不能按缺少标记处理。
    for zone in (titles[0], downloads[0], labels, basic):
        attrs = zone.xpath('.//@title | .//@class | .//@alt | .//@src | .//@aria-label')
        if re.search(r'H\s*&\s*R|(?:^|[ _.-])HR(?:$|[ _.-])|hit[ _-]?(?:and)?[ _-]?run|下载考核|做种考核',
                     ' '.join([zone.text_content(), *attrs]), re.I):
            raise CheckError("存在未识别的考核提示")
    return False


# 新站用自己的页面结构、账号和种子身份检查，接入时与个人页适配器同名注册。
PARSERS = {"audiences": parse_audiences}


def request_marker(rule, site, tid, key):
    from app.sdk.config import settings
    from app.sdk.network import RequestUtils
    url = site.get("url") or ""
    if (not site.get("is_active", True) or not trusted_host(url, rule.adapter)
            or not site.get("cookie") or not rule.account_id or rule.adapter not in PARSERS):
        raise CheckError("站点未启用或登录信息不完整", login=True)
    client = RequestUtils(cookies=site["cookie"], ua=site.get("ua"), verify=True,
                          timeout=min(30, max(1, int(site.get("timeout") or 15))),
                          proxies=settings.PROXY if site.get("proxy") else None)
    response = client.get_res(f"https://{urlsplit(url).hostname}/details.php", params={"id": tid},
                              allow_redirects=False)
    if response is None:
        raise CheckError("详情请求失败")
    if response.status_code in (429, 503):
        value = response.headers.get('Retry-After', '')
        try:
            seconds = int(value) if value.isdigit() else parsedate_to_datetime(value).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            seconds = 0
        raise CheckError("详情页限流", retry_after=max(seconds, 0))
    if response.status_code != 200:
        raise CheckError(f"详情响应 HTTP {response.status_code}", login=response.status_code in (301,302,303,307,308,401,403))
    return PARSERS[rule.adapter](response.content.decode('utf-8-sig'), rule, tid, key)


def valid(entry, rule, now):
    return bool(entry and type(entry.get("marker")) is bool
                and 0 <= now - entry["at"] < rule.detail_ttl_hours * 3600)


def collect(rule, cfg, gateway, cache, tasks, records, events, stop, *, request=None, clock=time.time, budget=None, explicit=False):
    """每个站点一次批量预算，共用个人页的最后请求时间。仅持久化判定和身份。"""
    site = gateway.sites.get(rule.site_id, {})
    if (rule.detection != "detail" or cache.get("binding") != fingerprint(rule,site)
            or cache.get("login") or cache.get("error") or clock() < cache.get("detail_next_at",0)):
        return
    opts = rule.options(cfg.defaults)
    gap = max(opts.gap_seconds, int(site.get("limit_seconds") or 0),
              int(site.get("limit_interval") or 0)/max(int(site.get("limit_count") or 0),1))
    request = request or request_marker
    entries = cache.setdefault("details", {})
    sid = str(rule.site_id)
    pending = []
    for task, rows in tasks:
        for row in rows:
            if not row["sites_complete"] or row["site_ids"] != [rule.site_id] or not row["added_at"]:
                continue
            key = row["hash"]
            ref = f"{task.downloader}:{key}"
            record = records.get(ref, {})
            if record.get("absent") or record.get("added_at") != row["added_at"]:
                record = {}
            event = events.get(ref, {})
            labels = set(row["tags"]) & cfg.protection
            if not explicit and not labels and not event and row["added_at"] < cfg.started_at and not record:
                continue
            if valid(entries.get(key), rule, clock()) and entries[key]["at"] >= row["added_at"]:
                continue
            if entries.get(key, {}).get("retry_at", 0) > clock():
                continue
            # 已明确处理过的历史普通任务不因更新插件全面重查。
            if not explicit and not labels and not event and record.get("history_exempt"):
                continue
            pending.append((task, row, record, event, bool(labels)))
    pending.sort(key=lambda x:(not x[3], not x[4], -x[1]["added_at"]))
    seen = set()
    for task, row, record, event, _ in pending:
        key = row['hash']
        if key in seen:
            continue
        if (stop.is_set() or len(seen) >= rule.detail_batch
                or budget is not None and budget.get(rule.site_id, 0) <= 0):
            break
        seen.add(key)
        if budget is not None:
            budget[rule.site_id] -= 1
        try:
            candidates = {v for v in (row.get("detail_id"), record.get("torrent_ids",{}).get(sid),
                                      event.get("torrent_ids",{}).get(sid)) if v}
            if not candidates:
                candidates = {gateway.detail_id(task.downloader, key, rule)} - {None}
            if len(candidates)!=1 or not re.fullmatch('[1-9][0-9]{0,18}', str(next(iter(candidates)))):
                raise CheckError("没有唯一的本站详情链接")
            tid = str(candidates.pop())
            wait = cache.get("last_request",0) + gap - clock()
            if wait>10 or stop.is_set() or (wait>0 and stop.wait(wait)):
                break
            cache['last_request'] = clock()
            marker = request(rule, site, tid, key)
            if type(marker) is not bool:
                raise CheckError("无法核实详情标记")
            entries[key] = dict(tid=tid, marker=marker, at=clock())
            cache["detail_error"] = ""
            cache["detail_next_at"] = 0
        except Exception as exc:
            err = exc if isinstance(exc, CheckError) else CheckError("无法核实详情页")
            retry = clock() + max(opts.backoff_minutes*60, err.retry_after)
            if "本站详情不可用" in str(err):
                retry = max(retry, clock() + min(rule.detail_ttl_hours,24)*3600)
            entries[key] = dict(error=str(err), retry_at=retry, at=clock())
            cache["detail_error"] = str(err)
            if err.login or err.retry_after or "限流" in str(err) or "请求失败" in str(err):
                cache["detail_next_at"] = retry
                cache["next_at"] = max(cache.get("next_at",0), retry)
                if err.login:
                    cache.update(login=True,error=str(err))
                break
    if len(entries)>2048:
        cache["details"] = dict(sorted(entries.items(),key=lambda item:item[1]["at"])[-2048:])
