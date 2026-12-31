"""只读个人 H&R。请求路径与分类固定，不跟随站点提供的下载、兑换或跳转链接。"""

import hashlib
import re
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, parse_qs
from zoneinfo import ZoneInfo

from lxml import html

from .policy import NEGATIVE, POSITIVE, finite

HOSTS = {"carpt": "carpt.net", "audiences": "audiences.me"}
CATEGORIES = {
    "carpt": ("status", {"pending": "1", "failed": "3", "pardoned": "4", "passed": "2"}),
    "audiences": ("hrtype", {"pending": "1", "failed": "2", "pardoned": "3", "passed": "4"}),
}
TITLES = {
    "pending": ("考察中", "下载考察"),
    "failed": ("未达标",),
    "passed": ("已达标",),
    "pardoned": ("已免罪",),
}
TZ = ZoneInfo("Asia/Shanghai")


class CheckError(Exception):
    def __init__(self, reason, *, login=False, retry_after=0):
        super().__init__(reason)
        self.login = login
        self.retry_after = retry_after


def fingerprint(rule, site):
    # 不存 Cookie、认证链接或页面，凭据变更必须复查账号。仅限内存和插件私有记录。
    values = (rule.site_id, rule.adapter, rule.account_id, site.get("url"), site.get("cookie"))
    return hashlib.sha256(repr(values).encode()).hexdigest()


def trusted_host(url, adapter):
    try:
        u = urlsplit(url)
        return bool(
            adapter in HOSTS
            and u.scheme == "https"
            and u.hostname in (HOSTS[adapter], "www." + HOSTS[adapter])
            and u.port in (None, 443)
            and u.username is None
            and u.password is None
        )
    except (ValueError, TypeError):
        return False


def detail_id(url, adapter=None):
    try:
        if not isinstance(url, str) or len(url) > 4096 or re.search(r"[\x00-\x20\x7f]", url):
            return None
        u = urlsplit(url)
        if u.path not in ("details.php", "/details.php"):
            return None
        if (u.scheme or u.netloc) and not trusted_host(url, adapter):
            return None
        ids = parse_qs(u.query, keep_blank_values=True).get("id", [])
        if len(ids) == 1 and re.fullmatch("[1-9][0-9]{0,18}", ids[0]):
            return ids[0]
    except ValueError:
        return None


def carpt_download_id(url, adapter):
    """仅在本地解析 CARPT 直链，不跟随跳转，也不返回或保存下载凭据。"""
    if (adapter != "carpt" or not isinstance(url, str) or len(url) > 4096
            or re.search(r"[\\#\x00-\x20\x7f]", url) or not trusted_host(url, adapter)):
        return None
    link = urlsplit(url)
    if link.path != "/download.php" or link.netloc.endswith(":"):
        return None
    params = {}
    for field in link.query.split("&"):
        name, sep, value = field.partition("=")
        if (name not in ("id", "passkey") or name in params or not sep
                or not re.fullmatch(r"[a-zA-Z0-9_-]+", value)):
            return None
        params[name] = value
    tid = params.get("id", "")
    return tid if re.fullmatch("[1-9][0-9]{0,18}", tid) else None


def _date(value):
    try:
        match = re.search(r"\d{4}-\d\d-\d\d\s+\d\d:\d\d(?::\d\d)?", value)
        if match:
            return datetime.fromisoformat(match.group()).replace(tzinfo=TZ).timestamp()
    except ValueError:
        pass


def _text(node):
    return " ".join(node.text_content().split())


def _validate_tabs(doc, rule, category, page):
    key, codes = CATEGORIES[rule.adapter]
    active = set()
    found = set()
    owners = set()
    pages = {0}
    for link in doc.xpath("//a[@href]"):
        href = link.get("href")
        u = urlsplit(href)
        if u.netloc and not trusted_host(href, rule.adapter):
            continue
        params = parse_qs(u.query)
        path = u.path.lstrip("/")
        if path == "userdetails.php" and params.get("id"):
            owners.update(params["id"])
        if path not in ("", "myhr.php"):
            continue
        kind = next((k for k, v in codes.items() if params.get(key) == [v]), None)
        if kind is None:
            continue
        if "page" in params:
            if kind == category:
                idx = params["page"][0]
                if not re.fullmatch(r"[0-9]{1,5}", idx):
                    raise CheckError("分页参数异常")
                pages.add(int(idx))
            continue
        if not _text(link).startswith(TITLES[kind]):
            continue
        classes = link.get("class", "").split()
        found.add(kind)
        marker = "faqlink" if rule.adapter == "carpt" else "is-active"
        if marker in classes:
            active.add(kind)
    if not owners or doc.xpath('//input[@type="password"]'):
        raise CheckError("登录失效，请更新 MoviePilot 站点登录信息并重新测试", login=True)
    if owners != {rule.account_id}:
        raise CheckError("账号不一致或无法唯一确认，请重新绑定", login=True)
    if found != set(codes) or active != {category}:
        raise CheckError("个人考核页面分类变化，停止解析")
    if page and page not in pages and page - 1 not in pages:
        raise CheckError("分页身份不明")
    return page + 1 if max(pages) > page else None


def _rows(doc, rule, category):
    """按表头确定字段。缺列、未知非空行、发布考核均不得被归为空列表。"""
    headers = doc.xpath('//tr[./td[normalize-space(.)="H&R ID"] or ./th[normalize-space(.)="H&R ID"]]')
    if len(headers) != 1:
        if rule.adapter == "audiences" and not headers:
            label = TITLES[category][-1]
            active = doc.xpath('//a[contains(@class,"is-active")]//*[contains(@class,"hr-tab__count")]')
            if len(active) == 1 and _text(active[0]) == "0" and ("暂无" + label) in _text(doc):
                return []
        raise CheckError("考核表格发生变化或未能确认空列表")
    header = headers[0]
    keys = [_text(x) for x in header.xpath("./th|./td")]
    required = {"种子名称", "下载完成时间", "H&R ID"}
    if not required.issubset(keys) or len(keys) != len(set(keys)):
        raise CheckError("无法确认考核表头")
    rows = []
    table = header.xpath("ancestor::table[1]")
    if len(table) != 1:
        raise CheckError("考核表格结构异常")
    for tr in table[0].xpath("./tr|./tbody/tr"):
        if tr is header:
            continue
        cells = tr.xpath("./td")
        if not cells:
            continue
        if len(cells) != len(keys):
            if re.fullmatch(
                r"(?:暂无|没有)(?:任何|相关|考察中|已达标|未达标|已免罪|H&R|考核)*记录[！。!]?", _text(tr)
            ):
                continue
            raise CheckError("存在无法识别的个人考核行")
        data = dict(zip(keys, cells))
        # 观众合并列表必须有明确的下载类型，发布记录不可复用。
        if rule.adapter == "audiences":
            typ = next((_text(data[k]) for k in ("类型", "考核类型") if k in data), "")
            if typ.startswith(("发布", "发种")):
                continue
            if category != "pending" and not typ.startswith("下载"):
                raise CheckError("无法确认观众记录属于下载考核")
        ids = {detail_id(link, rule.adapter) for link in data["种子名称"].xpath(".//a/@href")}
        ids.discard(None)
        hrid = _text(data["H&R ID"])
        completed_at = _date(_text(data["下载完成时间"]))
        if len(ids) != 1 or not re.fullmatch("[1-9][0-9]{0,19}", hrid) or not completed_at:
            raise CheckError("个人记录缺少种子 ID、考核 ID 或完成时间")
        value = dict(torrent_id=ids.pop(), id=hrid, completed_at=completed_at, status=category)
        for key, field in [("还需做种时间", "remaining"), ("剩余考察时间", "window")]:
            if key in data and re.fullmatch(r"(?:\d+天)?\d+:\d\d:\d\d", _text(data[key])):
                value[field] = _text(data[key])
        rows.append(value)
    return rows


def parse_page(text, rule, category, page):
    try:
        doc = html.fromstring(text, parser=html.HTMLParser(no_network=True))
        after = _validate_tabs(doc, rule, category, page)
        rows = _rows(doc, rule, category)
        if (after is not None or page) and not rows:
            raise CheckError("分页不完整，禁止解释为空列表")
        return rows, after
    except CheckError:
        raise
    except Exception:
        raise CheckError("无法解析个人考核页面") from None


def request_page(rule, site, category, page):
    key, codes = CATEGORIES[rule.adapter]
    params = {key: codes[category]}
    if page:
        params["page"] = page
    return parse_page(request_html(rule, site, "myhr.php", params), rule, category, page)


def request_html(rule, site, endpoint, params):
    if endpoint not in ("myhr.php", "details.php", "getusertorrentlistajax.php"):
        raise CheckError("站点页面不支持")
    from app.sdk.config import settings
    from app.sdk.network import RequestUtils

    url = site.get("url") or ""
    if not site.get("is_active", True) or not trusted_host(url, rule.adapter):
        raise CheckError("站点未启用或与支持的 HTTPS 域名不符", login=True)
    if not site.get("cookie") or not rule.account_id:
        raise CheckError("请检查站点登录信息及绑定账号", login=True)
    client = RequestUtils(
        cookies=site["cookie"],
        ua=site.get("ua"),
        verify=True,
        timeout=min(30, max(1, int(site.get("timeout") or 15))),
        proxies=settings.PROXY if site.get("proxy") else None,
    )
    response = client.get_res(
        f"https://{urlsplit(url).hostname}/{endpoint}", params=params, allow_redirects=False
    )
    if response is None:
        raise CheckError("请求超时或连接失败")
    if response.status_code in (429, 503):
        wait = response.headers.get("Retry-After", "")
        try:
            retry = int(wait) if wait.isdigit() else parsedate_to_datetime(wait).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            retry = 0
        raise CheckError("站点限流，已暂停请求", retry_after=max(0, retry))
    if response.status_code in (301, 302, 303, 307, 308, 401, 403):
        raise CheckError("登录失效或站点需要验证，请重新测试连接", login=True)
    if response.status_code != 200:
        raise CheckError(f"个人记录响应异常 HTTP {response.status_code}")
    return response.content.decode("utf-8-sig")


def _order(rule):
    return list(CATEGORIES[rule.adapter][1])


def personal_ready(rule, cache):
    """详情策略容许本人空表轮询，不把空表当作已达标。调用方另核站点凭据指纹。"""
    return bool(
        rule.detection == "detail"
        and rule.adapter in CATEGORIES
        and rule.account_id
        and cache.get("account_id") == rule.account_id
        and cache.get("adapter", rule.adapter) == rule.adapter
        and not cache.get("login")
        and not cache.get("error")
        and finite(cache.get("completed_round"))
        and set(cache.get("categories") or ()) == set(_order(rule))
        and cache.get("cursor") == [_order(rule)[0], 0]
    )


def _put_row(cache, item, owners):
    """本轮先看到限制再看到通过时保留限制。后轮解除必须等整轮完成。"""
    tid, hrid = item["torrent_id"], item["id"]
    if owners.setdefault(hrid, tid) != tid:
        raise CheckError("考核 ID 对应多个种子，停止核验")
    group = cache["rows"].setdefault(tid, {})
    prev = group.get(hrid)
    if prev and prev["completed_at"] != item["completed_at"]:
        raise CheckError("考核 ID 对应多个完成时间")
    if item["status"] in NEGATIVE:
        item["cycle"] = cache["cycle"]
        group[hrid] = item
        cache.get("resolutions", {}).pop(hrid, None)
    elif prev and prev["status"] in NEGATIVE:
        if prev.get("cycle") != cache["cycle"]:
            cache.setdefault("resolutions", {})[hrid] = item
    else:
        group[hrid] = item
    cache["has_sample"] = True


def refresh(rule, options, site, cache, stop, *, test=False, request=None, clock=time.time):
    """每站合并请求。分类进度跨轮保留；限制性记录只能由同一 H&R ID 的正向记录解除。"""
    now = clock()
    token = fingerprint(rule, site)
    if not rule.adapter or not rule.account_id:
        return "仅本地，未绑定站点账号"
    if cache.get("binding") != token or cache.get("account_id") != rule.account_id or cache.get(
        "adapter", rule.adapter
    ) != rule.adapter:
        # 账号间不移植可放行证据，仍遵守本站退避时间。
        next_at = cache.get("next_at", 0)
        cache.clear()
        cache.update(binding=token, account_id=rule.account_id, next_at=next_at)
    cache["adapter"] = rule.adapter
    if now < cache.get("next_at", 0):
        return "尚在查询间隔或退避期，沿用上次结果"
    if personal_ready(rule, cache):
        cache["personal_verified"] = True
    allow_poll = rule.detection == "detail" and cache.get("personal_verified")
    if not test and (cache.get("login") or not (cache.get("tested") or allow_poll)):
        return "请先测试连接并验证本人考核页面"
    gap = max(options.gap_seconds, int(site.get("limit_seconds") or 0))
    interval, count = int(site.get("limit_interval") or 0), int(site.get("limit_count") or 0)
    if interval and count:
        gap = max(gap, interval / count)
    request = request or request_page
    data = cache.setdefault("rows", {})
    order = _order(rule)
    # 旧版的半轮数据没有轮次标识，必须从限制类首页重新读取。
    cursor = cache.get("cursor") if "cycle" in cache else None
    cursor = cursor or [order[0], 0]
    tested = set(cache.get("categories", []))
    owners = {hrid: tid for tid, group in data.items() for hrid in group}
    if cursor == [order[0], 0]:
        cache["cycle"] = cache.get("cycle", 0) + 1
        cache.pop("resolutions", None)
    # 跨轮补较早的已达标页时，先复查两类未解除义务，不允许用旧首页放行。
    resume = (
        cursor
        if cursor[0] in POSITIVE and options.page_limit >= 3 and cache.get("single_negative", False)
        else None
    )
    if resume:
        cursor = [order[0], 0]
    try:
        for _ in range(options.page_limit):
            wait = cache.get("last_request", 0) + gap - clock()
            if wait > 10 or stop.is_set() or (wait > 0 and stop.wait(wait)):
                break
            category, page = cursor
            cache["last_request"] = clock()
            rows, after = request(rule, site, category, page)
            now = clock()
            tested.add(category)
            cache.update(categories=sorted(tested), success_at=now, login=False, failures=0, error="")
            for item in rows:
                item = dict(item, checked_at=now)
                _put_row(cache, item, owners)
            if category in NEGATIVE:
                if not page:
                    cache.setdefault("negative_started", {})[category] = now
                if category == "pending" and not page:
                    cache["single_negative"] = True
                if page or after is not None:
                    cache["single_negative"] = False
            if category in NEGATIVE and after is None:
                cache.setdefault("negative_checked", {})[category] = now
            # 无样本时只允许完成完整轮次的详情策略继续读取，不能确认真实个人记录。
            cache["tested"] = bool(cache.get("has_sample") and set(order) <= tested)
            if after is not None:
                cursor = [category, after]
            elif resume and category == "failed":
                cursor = resume
                resume = None
            elif category == order[-1]:
                for hrid, item in cache.pop("resolutions", {}).items():
                    data[item["torrent_id"]][hrid] = item
                cache["completed_round"] = now
                cursor = [order[0], 0]
                cache["cursor"] = cursor
                if personal_ready(rule, cache):
                    cache["personal_verified"] = True
                break
            else:
                cursor = [order[order.index(category) + 1], 0]
            cache["cursor"] = cursor
        cache["next_at"] = clock() + options.interval_minutes * 60
        if cache.get("tested"):
            return "已核验账号、分类和个人记录"
        if personal_ready(rule, cache):
            return "本人分类已读完，未发现下载考核记录，继续按站点策略核验"
        return "已连接，尚缺真实记录或分类未读完，仅可预览"
    except Exception as exc:
        error = exc if isinstance(exc, CheckError) else CheckError("个人记录请求失败")
        n = min(cache.get("failures", 0) + 1, 3)
        cache.update(
            error=str(error),
            failures=n,
            login=error.login,
            next_at=clock()
            + max(
                options.interval_minutes * 60,
                options.backoff_minutes * 60 * 2 ** (n - 1),
                error.retry_after,
            ),
        )
        return str(error)


def lookup(rule, options, site, cache, record, row, now):
    """以受信任的下载事件关联站内 ID 与完整 Hash，不按显示名称推断。"""
    if rule.mode == "local":
        return {}
    sid = str(rule.site_id)
    detail = rule.detection == "detail"
    if (
        cache.get("binding") != fingerprint(rule, site)
        or not rule.account_id
        or cache.get("account_id", rule.account_id) != rule.account_id
        or cache.get("adapter", rule.adapter) != rule.adapter
    ):
        return dict(reason="账号或站点登录信息变更，需重新测试", identity_error=True)
    if cache.get("login"):
        return dict(reason=cache.get("error") or "登录失效，请重新测试", identity_error=True)
    tid = record.get("torrent_ids", {}).get(sid)
    if (
        not isinstance(tid, str)
        or not re.fullmatch("[1-9][0-9]{0,18}", tid)
        or not finite(row.get("added_at"))
        or record.get("added_at") != row["added_at"]
        or record.get("hash") != row["hash"]
        or not re.fullmatch("[a-fA-F0-9]{40}(?:[a-fA-F0-9]{24})?", row["hash"] or "")
        or record.get("identity_conflict")
        or not row.get("sites_complete")
        or rule.site_id not in row.get("site_ids", [])
    ):
        return dict(reason="未找到可信的本站种子 ID 与本次下载对应关系")
    values = list(cache.get("rows", {}).get(tid, {}).values())
    negatives = [r for r in values if r["status"] in NEGATIVE]
    if cache.get("error"):
        return dict(reason=cache["error"], identity_error=bool(negatives))
    if negatives:
        return max(negatives, key=lambda r: r["completed_at"])
    ttl = options.ttl_minutes * 60
    if detail and (not personal_ready(rule, cache) or not 0 <= now - cache["completed_round"] <= ttl):
        return dict(reason="本人考核分类尚未完整核验或已过期")
    if not cache.get("tested") and (not detail or any(cache.get("rows", {}).values())):
        return dict(reason="个人考核页尚未通过测试")
    negs = cache.get("negative_checked", {})
    if not all(k in negs and 0 <= now - negs[k] <= ttl for k in NEGATIVE):
        return dict(reason="考察和未达标分页尚未读完或已过期")
    prior = record.get("restrictions", {}).get(sid)
    # CARPT 页面仅精确到分钟，向上取整会错误认领重加前的考核，故宁可拒绝。
    added = record.get("origin_added_at") or row["added_at"]
    candidates = [
        r
        for r in values
        if r["status"] in POSITIVE
        and added <= r["completed_at"] <= now
        and 0 <= now - r["checked_at"] <= ttl
    ]
    if len(candidates) == 1:
        item = candidates[0]
        if prior and (prior.get("id") != item["id"] or prior.get("account_id") != rule.account_id):
            return dict(reason="上次限制与本次记录身份不同", identity_error=True)
        if not row["completed"]:
            return dict(reason="本次仍未完成，个人考核时间不一致", identity_error=True)
        return item
    if candidates:
        return dict(reason="同一站点有多个可能的考核记录", identity_error=True)
    if values:
        return dict(reason="站内记录早于本次下载或结果已过期", can_recheck_pass=not prior)
    if prior:
        return dict(reason="上次考核限制尚未核实")
    if not 0 <= now - cache.get("completed_round", 0) <= ttl:
        return dict(reason="尚有分页未读完", can_recheck_pass=True)
    if detail:
        added = max(added, row["added_at"])
        if rule.trigger == "completed" and row["completed"]:
            added = max(added, finite(row.get("completed_at")) or added)
    return dict(reason="查不到本次记录", can_recheck_pass=True, confirmed_no_prior=all(negs.get(k, 0) >= added for k in NEGATIVE))


def summary(cache):
    fields = {
        k: cache[k]
        for k in (
            "account_id",
            "adapter",
            "detail_error",
            "detail_next_at",
            "next_at",
            "success_at",
            "error",
            "tested",
            "cursor",
            "categories",
            "login",
            "completed_round",
        )
        if k in cache
    }
    fields["detail_count"] = len(cache.get("details") or {})
    return fields
