"""双重证据的离线样本，无真实账号、站点凭证或任务。"""

import pytest

from app.plugins.torrentcleanup.tombstone import deleted_detail, unregistered

HOSTS = ["first.example", "second.example"]
FIRST = dict(host=HOSTS[0], success=False, failed=True, message="torrent not registered with this tracker")
SECOND = dict(FIRST, host=HOSTS[1], message="Unregistered torrent")
SITE = "https://audiences.me/"
USER = '<span class="site-userbar__name" data-uploader-actions="[]"><a href="userdetails.php?id=17">测试</a></span>'
OTHER_USER = '<a href="/logout.php">退出</a><a href="/userdetails.php?id=17">账号</a>'
REMOVED = "该种子可能已被删除、移出列表，或链接中的种子编号无效。"
NOTICE = f'<section class="details-notfound"><p class="details-notfound__desc">{REMOVED}</p></section>'
PAGE = (f'<body class="page-details"><header>{USER}</header><table class="mainouter site-mainouter">'
        f'<tr><td id="outer" class="outer">{NOTICE}</td></tr></table></body>')


@pytest.mark.parametrize("message", [
    "Torrent not registered", "unregistered torrent.", "\nTorrent  Not Registered with this Tracker! ",
    "该种子未注册", "種子未註冊", "种子未在本站注册。",
])
def test_all_hosts_required(message):
    assert unregistered([FIRST, SECOND, dict(FIRST, host="FIRST.EXAMPLE.", message=message)], HOSTS)


@pytest.mark.parametrize("rows, required", [
    ([], []), ([FIRST], []), ([], HOSTS), ([FIRST], HOSTS), ([FIRST, FIRST], HOSTS),
    ([FIRST, SECOND], [HOSTS[1]]), ([FIRST, SECOND], ["", *HOSTS]), ([FIRST, None], HOSTS),
    ([FIRST, SECOND, dict(SECOND, message="")], HOSTS), ([FIRST, SECOND, dict(SECOND, host="unknown")], HOSTS),
])
def test_incomplete_or_mixed_hosts_never_retire(rows, required):
    assert not unregistered(rows, required)


@pytest.mark.parametrize("change", [
    dict(success=True), dict(failed=False), dict(success=None), dict(failed=None), dict(failed=1),
    dict(host=""), dict(host=None), dict(host="https://second.example/"), dict(message=None),
    dict(message="Tracker did not respond"), dict(message="Unregistered torrent: retry later"),
    dict(message="Unregistered torrent (passkey invalid)"), dict(message="Not an unregistered torrent"),
    dict(message="Torrent not registered with this tracker\nI/O timeout"), dict(message="种子未注册，认证错误"),
    dict(message="Invalid account"), dict(message="种子不存在"), dict(message="Torrent not found"),
])
def test_tracker_error_must_be_unambiguous(change):
    assert not unregistered([FIRST, dict(SECOND, **change)], HOSTS)


def test_exact_audiences_message_and_identity():
    assert deleted_detail(PAGE, SITE, "17")
    assert deleted_detail(PAGE, SITE)
    assert not deleted_detail(PAGE, SITE, "18")
    assert not deleted_detail(PAGE.replace(USER, OTHER_USER), SITE, "17")
    assert not deleted_detail(PAGE.replace(USER, OTHER_USER), "https://site.example/", "17")
    assert not deleted_detail(PAGE.replace(USER, OTHER_USER), "https://audiences.me.example/", "17")


@pytest.mark.parametrize("href", [
    "https://other.example/userdetails.php?id=17", "//audiences.me:444/userdetails.php?id=17",
    "https://user@audiences.me/userdetails.php?id=17", "http://audiences.me/userdetails.php?id=17",
    "userdetails.php?id=17&id=", "userdetails.php?id=17&id=17", "userdetails.php?id=bad",
    "userdetails.php?id=0", "/login.php?id=17", "https://[",
])
def test_bogus_account_link(href):
    assert not deleted_detail(PAGE.replace("userdetails.php?id=17", href), SITE)


@pytest.mark.parametrize("other", [
    '<input type="PASSWORD">', '<form action="takelogin.php"></form>', '<meta http-equiv="refresh">',
    '请先登录', '没有权限查看此页面', '安全验证', '访问过于频繁', '系统维护', '404 Not Found',
    '502 Bad Gateway', '<title>403 Forbidden</title>', '<div id="challenge-form"></div>',
    '<title>Just a moment...</title>', '<input id="torrent_hash">', '<a data-hash="bad"></a>',
    '<a href="/download.php?id=7">下载</a>', '<a href="magnet:?xt=urn:btih:example">下载</a>',
    "Info Hash " + "F" * 40, '<h1 id="top">标题</h1>', '<div class="detail-tag-list">普通</div>',
    '<div id="kdescr">详情</div>', USER.replace("17", "41"),
])
def test_active_or_conflicting_evidence(other):
    assert not deleted_detail(PAGE + other, SITE, "17")


@pytest.mark.parametrize("location", [
    '<script>{}</script>', '<template><p>{}</p></template>', '<header>{}</header>',
    '<span class="site-userbar__name" data-uploader-actions="[]">{}</span>', '<aside>{}</aside>', '<title>{}</title>',
    '<blockquote>{}</blockquote>', '<div id="comments">{}</div>', '<footer>{}</footer>',
    '<div class="description">{}</div>', '<p hidden>{}</p>', '<!--{}-->',
    '<p style="display: none">{}</p>', '<a href="/other">{}</a>',
])
def test_non_notice_regions_ignored(location):
    assert not deleted_detail(PAGE.replace(NOTICE, location.format(NOTICE)), SITE, "17")


@pytest.mark.parametrize("site", ["http://audiences.me/", "https://[", "https://audiences.me:bad",
                                 "https://user@audiences.me", "", None])
def test_invalid_site_url(site):
    assert not deleted_detail(PAGE, site)


def test_other_nexusphp_requires_login_and_explicit_removal():
    site = "https://site.example/"
    panel = '<td id="outer"><h2>错误</h2><table class="main"><tr><td class="text">{}</td></tr></table></td>'
    for msg in ("该种子已被删除", "种子不存在。", "Torrent has been deleted."):
        body = panel.format(msg)
        assert deleted_detail(OTHER_USER + body, site, "17")
        assert not deleted_detail(OTHER_USER + body, site, "18")
        assert not deleted_detail(OTHER_USER + msg, site)
        assert not deleted_detail(OTHER_USER + body.replace("错误", "公告"), site)
        assert not deleted_detail(body, site)
        assert not deleted_detail(OTHER_USER.replace("/logout.php", "//other.example/logout.php") + body, site)
        assert not deleted_detail(USER + OTHER_USER + body, SITE)
    for msg in ("编号无效", "可能已删除", REMOVED):
        assert not deleted_detail(OTHER_USER + panel.format(msg), site)


@pytest.mark.parametrize("before,after", [
    ("page-details", "page-other"), ('id="outer"', 'id="elsewhere"'), ("details-notfound__", "new__"),
    ("data-uploader-actions", "data-other"), (NOTICE, NOTICE + NOTICE), (NOTICE, REMOVED),
    (REMOVED, REMOVED + '<a href="/info">这条提示不适用</a>'),
    (REMOVED, REMOVED + '<span hidden>请登录</span>'), (REMOVED, "种子不存在"), (REMOVED, REMOVED + " 请尝试登录"), (REMOVED, "失效提示 " + REMOVED),
])
def test_unknown_layout_does_not_fall_back_to_text(before, after):
    assert not deleted_detail(PAGE.replace(before, after), SITE)


def test_site_specific_registration(monkeypatch):
    from app.plugins.torrentcleanup.tombstone import DETAIL_TEMPLATES, DetailTemplate
    import re
    body = OTHER_USER + '<div class="notice">该条目已移除</div>'
    site = "https://new.example"
    assert not deleted_detail(body, site)
    monkeypatch.setitem(DETAIL_TEMPLATES, 'new.example', DetailTemplate("div.notice", re.compile("该条目已移除")))
    assert deleted_detail(body, site, "17")
    assert not deleted_detail(body, site, "18")
    assert not deleted_detail(body, "https://new.example.other/")
