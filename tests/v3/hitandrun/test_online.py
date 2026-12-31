"""个人记录离线样本。没有网络、不下载、不执行站内操作。"""

from types import SimpleNamespace

import pytest
from app.plugins.hitandrun import online
from app.plugins.hitandrun.policy import Config, SiteRule, ScanTask, Defaults, evaluate
from app.plugins.hitandrun.engine import plan

SITE = {"url": "https://carpt.net/", "cookie": "test=a", "id": 1}
RULE = SiteRule(
    site_id=1,
    mode="prefer",
    account_id="777",
    adapter="carpt",
    detection="all",
    trigger="completed",
    deadline_hours=240,
    allow_pause=True,
    apply_tags=True,
)
OTHER = SiteRule(site_id=2, detection="all", apply_tags=True)
TASK = ScanTask(id="a", downloader="QB", name="test")
CFG = Config(sites=[RULE, OTHER], tasks=[TASK])
NOW = 1_790_000_000
ROW = dict(
    hash="a" * 40,
    site_ids=[1],
    sites_complete=True,
    completed=True,
    added_at=NOW - 4000,
    completed_at=NOW - 3000,
    seed_seconds=0,
    ratio=0,
    tags=[],
)
RECORD = dict(hash=ROW["hash"], added_at=ROW["added_at"], torrent_ids={"1": "123"})
GATEWAY = SimpleNamespace(policies={1: RULE, 2: OTHER}, sites={1: SITE})


def sample(code="2", empty=False):
    tabs = "".join(
        f'<a class="{"faqlink" if i == code else ""}" href="?status={i}"><b>{text}</b></a>'
        for i, text in zip("1234", ["考察中", "已达标", "未达标", "已免罪"])
    )
    header = (
        "<tr>"
        + "".join(
            f'<td class="colhead">{k}</td>'
            for k in [
                "H&amp;R ID",
                "种子名称",
                "上传量",
                "下载量",
                "分享率",
                "还需做种时间",
                "下载完成时间",
                "剩余考察时间",
                "备注",
                "操作",
            ]
        )
        + "</tr>"
    )
    row = (
        "<tr>"
        + "".join(
            f'<td class="rowfollow">{k}</td>'
            for k in [
                "321",
                '<a href="details.php?id=123">Demo</a>',
                "1 GB",
                "1 GB",
                "1.0",
                "7:41:44",
                "2026-12-29 04:09",
                "9天04:08:47",
                "",
                '<input type="button" class="remove-hr" value="消除">',
            ]
        )
        + "</tr>"
    )
    return f'<a href="https://carpt.net/userdetails.php?id=777">Test</a>{tabs}<table>{header}{"" if empty else row}</table>'


@pytest.mark.parametrize("kind,code", online.CATEGORIES["carpt"][1].items())
def test_carpt_parse_only_active_tab(kind, code):
    result, after = online.parse_page(sample(code), RULE, kind, 0)
    assert not after and result[0]["status"] == kind and result[0]["torrent_id"] == "123"
    assert result[0]["remaining"] == "7:41:44"
    assert online.parse_page(sample(code, True), RULE, kind, 0) == ([], None)


def test_no_login_wrong_account_and_unrecognised_data_do_not_count_as_empty():
    for text in [
        sample().replace("777", "888"),
        "<html>登录</html>",
        sample("3"),
        sample().replace("下载完成时间", "完成时间"),
        sample().replace("details.php", "download.php"),
    ]:
        with pytest.raises(online.CheckError):
            online.parse_page(text, RULE, "passed", 0)
    rows, after = online.parse_page(
        sample() + '<a href="?status=2&amp;page=2">下一页</a>', RULE, "passed", 0
    )
    assert after == 1 and rows


def test_audiences_skip_upload_tab_and_check_active_label():
    rule = RULE.model_copy(update={"adapter": "audiences"})
    page = '<a href="userdetails.php?id=777">test</a>'
    for i, name in enumerate(("下载考察", "未达标", "已免罪", "已达标", "发种考察"), 1):
        page += f'<a class="hr-tab {"is-active" if i == 1 else ""}" href="?hrtype={i}"><span>{name}</span><span class="hr-tab__count">0</span></a>'
    page += "暂无下载考察记录"
    assert online.parse_page(page, rule, "pending", 0) == ([], None)
    with pytest.raises(online.CheckError):
        online.parse_page(page.replace("hrtype=1", "hrtype=5"), rule, "pending", 0)


def cache(status="passed", **extra):
    rows = {}
    if status:
        rows = {
            "123": {
                "321": dict(
                    id="321", torrent_id="123", completed_at=NOW - 3000, status=status, checked_at=NOW - 5
                )
            }
        }
    values = dict(
        binding=online.fingerprint(RULE, SITE),
        tested=True,
        rows=rows,
        negative_checked={"pending": NOW - 15, "failed": NOW - 10},
        completed_round=NOW - 5,
    )
    return {"1": {**values, **extra}}


def test_positive_needs_account_hash_date_and_task():
    calc = lambda record, checks: plan(ROW, TASK, CFG, record, GATEWAY, checks, NOW)
    assert calc(dict(RECORD), cache())["can_transfer"]
    for rec in [dict(RECORD, torrent_ids={}), dict(RECORD, hash="b" * 40), dict(RECORD, added_at=NOW)]:
        assert not calc(rec, cache())["can_transfer"]
    old = cache()
    old["1"]["rows"]["123"]["321"]["completed_at"] = ROW["added_at"] - 120
    assert not calc(dict(RECORD), old)["can_transfer"]
    for params in [
        dict(binding="wrong"),
        dict(negative_checked={}),
        dict(tested=False),
        dict(error="登录失效"),
    ]:
        assert not calc(dict(RECORD), cache(**params))["can_transfer"]


def test_incomplete_page_does_not_prove_no_prior_and_disabled_pause_stays_off():
    row = dict(ROW, completed=False, never_completed=True)
    rec = dict(RECORD, from_start=True)
    assert not plan(row, TASK, CFG, rec, GATEWAY, cache(None, completed_round=0), NOW)["can_pause"]
    approved = plan(row, TASK, CFG, rec, GATEWAY, cache(None), NOW)
    assert approved["can_pause"] and not approved["can_transfer"]
    assert not plan(row, TASK, CFG, dict(rec, ever_completed=True), GATEWAY, cache(None), NOW)["can_pause"]
    disabled = RULE.model_copy(update={"allow_pause": False})
    assert not evaluate(row, {1: disabled}, rec, TASK, CFG, {1: dict(confirmed_no_prior=True)}, NOW)[
        "can_pause"
    ]


@pytest.mark.parametrize("state", ["pending", "failed"])
def test_prior_obligation_survives_missing_page_logout_and_fallback(state):
    row = dict(ROW, seed_seconds=999 * 3600)
    rec = dict(RECORD)
    for checks in (cache(state), cache(None), cache(None, error="登录失效"), cache(None, binding="other")):
        assert not plan(row, TASK, CFG, rec, GATEWAY, checks, NOW)["can_transfer"]
    assert plan(row, TASK, CFG, rec, GATEWAY, cache("pardoned"), NOW)["can_transfer"]
    assert not rec["restrictions"]


def test_only_mode_no_local_release_and_explicit_false_overrides():
    row = dict(ROW, seed_seconds=200 * 3600)
    only = RULE.model_copy(update={"mode": "only"})
    assert not evaluate(row, {1: only}, RECORD, TASK, CFG)["can_transfer"]
    rule = RULE.model_copy(update={"notify": False, "apply_tags": False})
    assert not rule.options(Defaults(notify=True)).notify
    assert not evaluate(row, {1: rule}, RECORD, TASK, CFG)["can_transfer"]
    assert evaluate(row, {1: RULE}, RECORD, TASK, CFG)["can_transfer"]
    assert not evaluate(dict(row, tags=["保留"]), {1: RULE}, RECORD, TASK, CFG)["can_transfer"]
    assert not evaluate(dict(row, tags=["H&R"]), {1: RULE}, RECORD, TASK, CFG)["can_transfer"]


def test_all_sites_required_and_unknown_host_never_releases():
    row = dict(ROW, site_ids=[1, 2])
    assert not plan(row, TASK, CFG, dict(RECORD), GATEWAY, cache(), NOW)["can_transfer"]
    assert plan(dict(row, seed_seconds=168 * 3600), TASK, CFG, dict(RECORD), GATEWAY, cache(), NOW)[
        "can_transfer"
    ]
    assert not plan(
        dict(row, seed_seconds=168 * 3600, sites_complete=False),
        TASK,
        CFG,
        dict(RECORD),
        GATEWAY,
        cache(),
        NOW,
    )["can_transfer"]


class Clock:
    now = NOW

    def __call__(self):
        return self.now

    def wait(self, delay):
        self.now += delay

    def is_set(self):
        return False


def test_pages_cooldown_and_login_backoff():
    clock = Clock()
    calls = []
    storage = {}

    def request(rule, site, category, page):
        calls.append((category, page, clock()))
        return [
            dict(id=str(len(calls)), completed_at=NOW - 3000, torrent_id="123", status=category)
        ], page + 1 if category == "passed" and page < 3 else None

    def run(test=False, reader=request):
        return online.refresh(
            RULE, CFG.defaults, SITE, storage, clock, test=test, request=reader, clock=clock
        )

    run()
    assert not calls
    run(True)
    assert len(calls) == 5 and storage["tested"] and storage["cursor"] == ["passed", 2]
    assert all(b[2] - a[2] >= 5 for a, b in zip(calls, calls[1:]))
    run(True)
    assert len(calls) == 5
    clock.now += 1800
    run()
    assert ("passed", 2) in [c[:2] for c in calls]
    assert storage["completed_round"]

    def limited(*a):
        raise online.CheckError("限流", retry_after=7000)

    clock.now += 1800
    run(reader=limited)
    assert storage["next_at"] >= clock.now + 7000
    clock.now += 7200

    def logged_out(*a):
        raise online.CheckError("登录失效", login=True)

    run(reader=logged_out)
    clock.now += 9000
    assert "请先测试" in run() and storage["login"]


def test_no_redirect_or_untrusted_cookie_destination(monkeypatch):
    from app.sdk.network import RequestUtils

    sent = []

    def fake(self, url, **kwargs):
        sent.append((url, kwargs))
        return SimpleNamespace(status_code=302)

    monkeypatch.setattr(RequestUtils, "get_res", fake)
    for url in (
        "http://carpt.net",
        "https://carpt.net.invalid",
        "https://example.com@carpt.net",
        "https://carpt.net:9999",
    ):
        with pytest.raises(online.CheckError):
            online.request_page(RULE, {"url": url, "cookie": "foo=bar"}, "passed", 0)
    assert not sent
    with pytest.raises(online.CheckError):
        online.request_page(RULE, SITE, "passed", 0)
    assert sent == [("https://carpt.net/myhr.php", dict(params={"status": "2"}, allow_redirects=False))]


def test_conflicting_tracker_domains_refused():
    with pytest.raises(ValueError):
        Config(
            sites=[
                dict(site_id=1, tracker_hosts=["tracker.com"]),
                dict(site_id=2, tracker_hosts=["Tracker.com."]),
            ]
        )


DETAIL_RULE = RULE.model_copy(update={"adapter": "audiences", "detection": "detail"})
DETAIL_SITE = {**SITE, "url": "https://audiences.me/"}


def empty_round(**changes):
    return dict(
        account_id=DETAIL_RULE.account_id,
        binding=online.fingerprint(DETAIL_RULE, DETAIL_SITE),
        cursor=["pending", 0],
        completed_round=NOW - 3,
        negative_checked={"failed": NOW - 10, "pending": NOW - 15},
        categories=["pending", "failed", "passed", "pardoned"],
        rows={},
        tested=False,
    ) | changes


def detail_lookup(storage, row=ROW, record=RECORD, now=NOW):
    return online.lookup(DETAIL_RULE, CFG.defaults, DETAIL_SITE, storage, record, row, now)


def test_empty_tab_cycle_never_promises_a_personal_pass():
    storage = empty_round()
    assert online.personal_ready(DETAIL_RULE, storage)
    assert not online.personal_ready(RULE, storage)
    answer = detail_lookup(storage)
    assert answer["confirmed_no_prior"] and "status" not in answer
    assert not detail_lookup(storage, record=dict(RECORD, restrictions={"1": {"id": "123"}})).get("confirmed_no_prior")
    # 无样本的连通状态不得误放到其他模式。
    other = DETAIL_RULE.model_copy(update={"detection": "marked"})
    assert not online.lookup(other, CFG.defaults, DETAIL_SITE, storage, RECORD, ROW, NOW).get("confirmed_no_prior")


@pytest.mark.parametrize(
    "changes",
    [
        {"login": True},
        {"error": "页面异常"},
        {"adapter": "carpt"},
        {"account_id": "999"},
        {"categories": ["pending", "failed", "passed"]},
        {"cursor": ["passed", 1]},
        {"cursor": ["failed", 0]},
        {"cursor": None},
        {"completed_round": 0},
    ],
)
def test_empty_personal_cycle_requires_identity_and_all_tabs(changes):
    storage = empty_round(**changes)
    assert not online.personal_ready(DETAIL_RULE, storage)
    assert not detail_lookup(storage).get("confirmed_no_prior")


@pytest.mark.parametrize(
    "changes",
    [
        {"completed_round": NOW - 1900},
        {"completed_round": NOW + 1},
        {"binding": "credentials changed"},
        {"negative_checked": {"pending": NOW}},
        {"negative_checked": {"pending": NOW - 1900, "failed": NOW - 10}},
        {"negative_checked": {"pending": NOW, "failed": NOW + 1}},
        {"rows": {"987": {"123": {}}}},
    ],
)
def test_old_or_nonempty_untested_round_not_used_for_absence(changes):
    assert not detail_lookup(empty_round(**changes)).get("confirmed_no_prior")


@pytest.mark.parametrize(
    "changes",
    [
        {"torrent_ids": {}},
        {"torrent_ids": {"1": "invalid"}},
        {"added_at": NOW - 4010},
        {"hash": "e" * 40},
        {"identity_conflict": True},
    ],
)
def test_no_prior_requires_trusted_event_and_current_identity(changes):
    assert not detail_lookup(empty_round(), record=dict(RECORD, **changes)).get("confirmed_no_prior")


def test_empty_personal_page_keeps_polling_with_backoff_and_partial_rounds():
    clock, calls, storage = Clock(), [], {}
    options = Defaults(page_limit=2)
    limited = False

    def reader(rule, site, category, page):
        calls.append(category)
        if limited:
            raise online.CheckError("限流", retry_after=2200)
        return [], None

    def run(test=False):
        online.refresh(DETAIL_RULE, options, DETAIL_SITE, storage, clock, test=test, request=reader, clock=clock)

    run()
    assert not calls
    run(test=True)
    assert len(calls) == 2 and not online.personal_ready(DETAIL_RULE, storage)
    clock.now = storage["next_at"]
    run(test=True)
    assert len(calls) == 4 and online.personal_ready(DETAIL_RULE, storage) and not storage["tested"]
    clock.now = storage["next_at"]
    limited = True
    run()
    assert len(calls) == 5 and not online.personal_ready(DETAIL_RULE, storage)
    assert storage["next_at"] == clock.now + 2200
    run()
    assert len(calls) == 5
    limited = False
    for _ in range(2):
        clock.now = storage["next_at"]
        run()
    assert len(calls) == 9 and online.personal_ready(DETAIL_RULE, storage)
    assert not storage["tested"] and storage["adapter"] == "audiences"
    # 换账号不继承旧的验证标志、详情缓存和个人记录，退避不重置。
    storage.update(details={"123": {"marker": True}}, detail_error="test", detail_next_at=NOW)
    summary = online.summary(storage)
    assert summary["detail_count"] == 1 and "details" not in summary and "binding" not in summary
    assert summary["detail_next_at"] == NOW and summary["detail_error"] == "test"
    retry = storage["next_at"]
    online.refresh(DETAIL_RULE, options, dict(DETAIL_SITE, cookie="changed"), storage, clock,
                   request=reader, clock=clock)
    assert not storage.get("personal_verified") and "details" not in storage
    assert storage["next_at"] == retry and not online.personal_ready(DETAIL_RULE, storage)


@pytest.mark.parametrize("negative", ["pending", "failed"])
@pytest.mark.parametrize("positive", ["passed", "pardoned"])
def test_contradictory_personal_status_keeps_protection_until_next_complete_round(negative, positive):
    clock, storage = Clock(), {}
    conflict = True

    def reader(rule, site, category, page):
        hit = category == positive or conflict and category == negative
        item = dict(id="321", completed_at=NOW - 3000, torrent_id="123", status=category)
        return ([item] if hit else []), None

    def run(test=False, pages=4):
        clock.now = storage.get("next_at", clock.now)
        online.refresh(DETAIL_RULE, Defaults(page_limit=pages, interval_minutes=5), DETAIL_SITE,
                       storage, clock, test=test, request=reader, clock=clock)
        return detail_lookup(storage, now=clock.now)

    assert run(test=True)["status"] == negative
    conflict = False
    # 本轮刚读到免罪时最后一个分类还没看完，保留原有保护。
    assert run(pages=3)["status"] == negative
    assert run()["status"] == positive


def test_torrent_identity_conflict_stops_personal_release():
    clock, storage = Clock(), {}

    def reader(rule, site, category, page):
        tid = "123" if category == "pending" else "456"
        return [dict(id="321", completed_at=NOW - 3000, torrent_id=tid, status=category)], None

    online.refresh(DETAIL_RULE, CFG.defaults, DETAIL_SITE, storage, clock, test=True, request=reader, clock=clock)
    assert storage["error"] and not online.personal_ready(DETAIL_RULE, storage)
    assert "status" not in detail_lookup(storage, now=clock.now)


@pytest.mark.parametrize(
    "url",
    [
        "javascript:details.php?id=123",
        "https://audiences.me/details.php?id=123",
        "https://carpt.net/details.php?id=&id=123",
        "/details.php?id=12\n3",
    ],
)
def test_event_id_cannot_use_foreign_or_ambiguous_links(url):
    assert not online.detail_id(url, "carpt")
    assert online.detail_id("/details.php?id=123", "carpt") == "123"


def test_account_link_cannot_supply_two_different_accounts():
    page = sample().replace("userdetails.php?id=777", "userdetails.php?id=777&amp;id=888")
    with pytest.raises(online.CheckError, match="账号"):
        online.parse_page(page, RULE, "passed", 0)


def test_unknown_legacy_cycle_rechecks_restrictions_before_resuming():
    clock = Clock()
    storage = empty_round(cursor=["passed", 2], tested=True)
    calls = []

    def read(rule, site, kind, page):
        calls.append((kind, page))
        return [], None

    online.refresh(DETAIL_RULE, CFG.defaults, DETAIL_SITE, storage, clock, request=read, clock=clock)
    assert calls[0] == ("pending", 0)
    assert online.personal_ready(DETAIL_RULE, storage)
