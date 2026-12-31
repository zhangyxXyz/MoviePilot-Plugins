"""退种专用的两项证据。调用方另行核实站点、种子身份、HTTP 状态和任务保护。"""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup, ParserRejectedMarkup

# 只收完整的未注册回执。超时、找不到地址、混合错误和引用旧报错均不生效。
_UNREGISTERED = re.compile(
    r"(?:unregistered torrent|torrent (?:is )?not registered(?: with this tracker)?|"
    r"(?:该|本)?种子未(?:在本站)?注册|(?:該|本)?種子未(?:在本站)?註冊)[.!。！]?", re.I
)


@dataclass(frozen=True)
class DetailTemplate:
    """每个模板约束用户身份、错误面板及其唯一文案。"""

    notice: str
    message: re.Pattern
    account_links: str = 'a[href]'
    require_logout: bool = True
    error_heading: str = ""


# 新站点可按精确域名注册不同的结构和提示，未知布局不依靠全文搜索。
NEXUSPHP = DetailTemplate(
    notice="td#outer table.main td.text",
    message=re.compile(r"(?:(?:该)?种子(?:已被删除|已删除|不存在)|没有该种子|不存在该种子|"
                       r"torrent (?:does not exist|has been deleted))[.!。！]?", re.I),
    error_heading="td#outer h2",
)
DETAIL_TEMPLATES = {
    "audiences.me": DetailTemplate(
        notice="body.page-details td#outer section.details-notfound > p.details-notfound__desc",
        message=re.compile(r"该种子可能已被删除、移出列表，或链接中的种子编号无效。"),
        account_links=".site-userbar__name[data-uploader-actions] a[href]",
        require_logout=False,
    ),
}
_INTERSTITIAL = re.compile(
    r"权限不足|没有权限|无权访问|拒绝访问|禁止访问|访问受限|无权查看|请先登[录入]|登录失效|"
    r"验证码|安全验证|人机验证|访问过于频繁|系统维护|请稍后再试|"
    r"access denied|forbidden|not authori[sz]ed|permission denied|too many requests|"
    r"just a moment|captcha|cloudflare challenge|sign in to continue|"
    r"\b(?:401|403|404|429|500|502|503|504)\b|\b[0-9a-f]{40}(?:[0-9a-f]{24})?\b", re.I
)


def _host(value):
    if isinstance(value, str) and re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.?", value, re.I | re.ASCII):
        return value.lower().removesuffix(".")
    return ""


def unregistered(trackers: list[dict], required_hosts: list[str]) -> bool:
    """全体已配置主机必须都在，每个端点均明确上报失败且只报未注册。"""
    if (not isinstance(trackers, (list, tuple)) or not trackers
            or not isinstance(required_hosts, (list, tuple, frozenset, set)) or not required_hosts):
        return False
    required = {_host(host) for host in required_hosts}
    if "" in required:
        return False
    seen = set()
    for item in trackers:
        if not isinstance(item, dict) or item.get("success") is not False or item.get("failed") is not True:
            return False
        message = item.get("message")
        if not isinstance(message, str) or not _UNREGISTERED.fullmatch(" ".join(message.split())):
            return False
        seen.add(_host(item.get("host")))
    return seen == required


def _account_matches(page, site_url, template, expected):
    """仅采信同源用户栏。无专用用户栏的 NexusPHP 模板还需明确的退出入口。"""
    users = set()
    logout = False
    root = urlsplit(site_url)
    for node in page.select(template.account_links):
        link = urlsplit(urljoin(site_url, node["href"]))
        if link.path not in ("/userdetails.php", "/logout.php"):
            continue
        if (link.scheme != "https" or link.hostname != root.hostname or link.username is not None
                or link.port == 0 or (link.port or 443) != (root.port or 443)):
            return False
        if link.path == "/logout.php":
            logout = True
            continue
        ids = parse_qs(link.query, keep_blank_values=True).get("id", [])
        if len(ids) != 1 or not re.fullmatch(r"[1-9][0-9]{0,18}", ids[0]):
            return False
        users.add(ids[0])
    return (not template.require_logout or logout) and len(users) == 1 and (
        expected == "" or users == {str(expected)}
    )


def deleted_detail(html: str, site_url: str, expected_account: str = "") -> bool:
    """只认已登录的详情错误页。网关须已验证 HTTP 200、无跳转和本站详情编号。"""
    if not isinstance(html, str) or not html or not isinstance(site_url, str):
        return False
    try:
        root = urlsplit(site_url)
        if root.scheme != "https" or not root.hostname or root.username is not None or root.port == 0:
            return False
        host = root.hostname.removesuffix(".").removeprefix("www.")
        page = BeautifulSoup(html, "html.parser")
        template = DETAIL_TEMPLATES.get(host, NEXUSPHP)
        notices = page.select(template.notice)
        # 提示须是唯一的独立文字，不能先删掉链接或其他节点后再拼出证据。
        if len(notices) != 1 or notices[0].find(True) or not template.message.fullmatch(notices[0].get_text(strip=True)):
            return False
        if page.select_one(
            'input[type="password" i], form[action*="login" i], meta[http-equiv="refresh" i], '
            'base[href], #challenge-form, .cf-turnstile, #torrent_hash, #copyTorrentHashLink, '
            '[data-hash], a[href*="download.php" i], a[href^="magnet:" i], h1#top, .detail-tag-list, #kdescr'
        ):
            return False
        for node in page.select(
            'script, style, template, noscript, textarea, blockquote, [hidden], [aria-hidden="true"], '
            '[class*="comment" i], [id*="comment" i], [class*="description" i], [id*="description" i]'
        ):
            node.decompose()
        for node in page.find_all(style=re.compile(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)", re.I)):
            node.decompose()
        if not _account_matches(page, site_url, template, expected_account):
            return False
    except (TypeError, ValueError, ParserRejectedMarkup):
        return False
    if _INTERSTITIAL.search(page.get_text(" ", strip=True)):
        return False
    for node in page.select("head, title, header, footer, nav, aside, .site-userbar, .site-userbar__name, a"):
        node.decompose()
    if template.error_heading:
        headings = page.select(template.error_heading)
        if len(headings) != 1 or headings[0].get_text(strip=True).casefold() not in {"错误", "錯誤", "error"}:
            return False
    # 隐藏、导航、评论等区域剔除后，原提示仍需存在于正文中。
    return page.select_one(template.notice) is notices[0]
