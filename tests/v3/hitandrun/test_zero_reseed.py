"""IYUU 已校验的零下载辅种。使用真实扫描、qB 适配器和回收许可，所有外部接口均为内存替身。"""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock
import time

import pytest

import app.plugins.hitandrun as hr
from app.plugins.hitandrun.policy import Config, SiteRule

NOW = int(time.time())
H, OTHER = "a" * 40, "b" * 40
KEY = "qB:" + H
ADDED, DONE = NOW - 1000, NOW - 950
SID, TID = 3, "123"


@pytest.fixture
def case(monkeypatch):
    cfg = Config(
        started_at=NOW - 2000,
        tasks=[dict(id="flow", name="flow", downloader="qB", extra_tags=["辅种"])],
        sites=[dict(site_id=SID, adapter="carpt", account_id="777", mode="prefer", detection="all",
                    apply_tags=True, ttl_minutes=90, zero_reseed=True)],
    )
    rule = cfg.sites[0]
    site = dict(id=SID, is_active=True, url="https://carpt.net/", cookie="fake")
    cache = dict(adapter="carpt", account_id="777", binding=hr.online.fingerprint(rule, site), tested=True,
                 rows={}, categories=["pending", "failed", "pardoned", "passed"], cursor=["pending", 0],
                 negative_started={"pending": NOW - 100, "failed": NOW - 80},
                 negative_checked={"pending": NOW - 90, "failed": NOW - 70},
                 completed_round=NOW - 50, next_at=NOW + 120)
    row = dict(hash=H, state="stoppedUP", added_on=ADDED, completion_on=DONE, amount_left=0, progress=1,
               completed=100, total_size=100, downloaded=0, tags="已整理, 辅种, H&R", seeding_time=10)
    origin = dict(downloader="qB", hash=H, source_hash=OTHER, added_at=ADDED, site_id=SID,
                  torrent_id=TID, zero_verified=True)
    record = dict(downloader="qB", hash=H, added_at=ADDED, state="protected", owned=["H&R"])
    db = dict(records={KEY: record}, site_checks={"3": cache})
    iyuu = {KEY: origin}
    qb = Mock()
    qb.torrents_info.side_effect = lambda **kw: [deepcopy(row)]
    qb.torrents_trackers.return_value = [dict(url="https://tracker.carpt.net/announce")]

    def write(tags, torrent_hashes, remove=False):
        assert torrent_hashes == H
        current = set(row["tags"].split(", "))
        changed = set(tags.split(","))
        row["tags"] = ", ".join(sorted(current - changed if remove else current | changed))

    qb.torrents_add_tags.side_effect = write
    qb.torrents_remove_tags.side_effect = lambda **kw: write(**kw, remove=True)
    monkeypatch.setattr(hr.Gateway, "read_sites", staticmethod(lambda: [site]))
    service = SimpleNamespace(type="qbittorrent", instance=SimpleNamespace(qbc=qb))
    monkeypatch.setattr(hr.Gateway, "service", lambda self, name: service)
    monkeypatch.setattr(hr, "time", SimpleNamespace(time=lambda: NOW))
    monkeypatch.setattr(hr.online, "request_page", Mock(side_effect=AssertionError("不要请求外网")))
    plugin = hr.HitAndRun()
    plugin._config = cfg

    def read(key, plugin_id=None):
        if plugin_id is not None:
            assert plugin_id == "IYUUAutoSeed" and key == "reseed_origins"
            return deepcopy(iyuu)
        return deepcopy(db.get(key))

    plugin.get_data = read
    plugin.save_data = lambda key, value: db.update({key: deepcopy(value)})

    def scan(preview=False):
        plugin.run(preview=preview)
        assert not plugin._last["failed"], plugin._last
        return assess()

    def assess():
        return plugin.assessment("qB", H, ADDED, [SID])

    return SimpleNamespace(**locals())


@pytest.mark.parametrize("mode", ["prefer", "only"])
def test_real_grant_removes_only_owned_labels_without_restarting_or_inheriting(case, mode):
    c = case
    c.rule.mode = mode
    c.cfg.tag_aliases = ["旧保护"]
    c.row["tags"] += ", 旧保护, H&R待核验"
    c.record["owned"] += ["旧保护", "H&R待核验", "已整理", "辅种"]
    before = deepcopy(c.record)
    assert not c.scan(preview=True)["can_reclaim"]
    assert c.db["records"][KEY] == before and not c.qb.torrents_remove_tags.called
    decision = c.scan()
    assert decision["state"] == "clear" and decision["can_transfer"] and decision["can_reclaim"]
    assert not decision["can_pause"] and not decision["exempt"] and decision["zero_reseed"]
    assert decision["reclaim_until"] == decision["valid_until"] == NOW - 100 + 90 * 60
    assert set(c.row["tags"].split(", ")) == {"已整理", "辅种"}
    record = c.db["records"][KEY]
    assert not record["owned"] and not record.get("torrent_ids") and not record.get("verified_pass")
    assert record["details"][0]["torrent_id"] == TID and not record["details"][0]["local_met"]
    assert not c.plugin.assessment("qB", H, ADDED)["can_reclaim"]
    assert not c.plugin.assessment("qB", H, ADDED + 1, [SID])["can_reclaim"]
    assert not c.plugin.assessment("qB", H, ADDED, [4])["can_reclaim"]
    assert not c.plugin.inherit_assessment("qB", "archive", H, ADDED, ADDED + 1)
    assert c.scan()["can_reclaim"] and c.plugin._last["changed"] == 0
    assert c.qb.torrents_remove_tags.call_count == 1 and c.row["state"] == "stoppedUP"
    assert {call[0] for call in c.qb.mock_calls} == {"torrents_info", "torrents_trackers", "torrents_remove_tags"}


def test_history_requires_verified_origin(case):
    c = case
    c.db["records"].clear()
    c.row.update(tags="已整理")
    c.cfg.started_at = NOW
    c.origin.update(zero_verified=False)
    assert not c.scan()["can_reclaim"] and not c.db["records"]
    c.origin["zero_verified"] = True
    assert c.scan()["can_reclaim"]


def test_old_tag_is_preserved_if_optional_ledger_unavailable(case):
    c = case

    def missing(key, plugin_id=None):
        if plugin_id:
            raise RuntimeError()
        return c.read(key)

    c.plugin.get_data = missing
    assert not c.scan()["can_reclaim"] and not c.qb.torrents_remove_tags.called
    c.plugin.get_data = c.read
    c.iyuu["other:" + OTHER] = dict(c.origin, hash=OTHER, downloader="other", source_hash=H)
    assert not c.scan()["can_reclaim"] and not c.qb.torrents_remove_tags.called


def test_changed_torrent_id_cannot_erase_the_previous_conflict(case):
    assert case.scan()["can_reclaim"]
    case.origin["torrent_id"] = "555"
    for _ in range(2):
        assert not case.scan()["can_reclaim"]
        assert case.db["records"][KEY]["identity_conflict"]


def test_retirement_cannot_reuse_grant_for_a_different_torrent_id(case):
    assert case.scan()["can_reclaim"]
    verdict = case.plugin.retirement_assessment(
        "qB", H, ADDED, case.site, "987", case.db["records"][KEY]["tags"]
    )
    assert not verdict["can_retire"]


def test_opt_in_is_site_scoped_and_strict():
    assert not SiteRule(site_id=1).zero_reseed
    with pytest.raises(ValueError):
        SiteRule(site_id=1, zero_reseed="false")


@pytest.mark.parametrize("field,value", [
    ("zero_reseed", False), ("apply_tags", False), ("mode", "local"),
    ("detection", "marked"), ("adapter", "audiences"), ("account_id", "888"),
])
def test_no_implicit_eligibility(case, field, value):
    setattr(case.rule, field, value)
    assert not case.scan()["can_reclaim"]
    assert "H&R" in case.row["tags"]


@pytest.mark.parametrize("changes", [
    dict(downloader="archive"), dict(hash=OTHER), dict(added_at=ADDED + 1), dict(added_at=float(ADDED)),
    dict(site_id="3"), dict(site_id=4), dict(source_hash=H), dict(source_hash="invalid"),
    dict(zero_verified=1), dict(zero_verified=False), dict(torrent_id=123), dict(torrent_id="00"),
])
def test_source_identity_required(case, changes):
    case.origin.update(changes)
    assert not case.scan()["can_reclaim"] and not case.qb.torrents_remove_tags.called


@pytest.mark.parametrize("changes", [
    dict(downloaded=1), dict(downloaded=False), dict(downloaded=None), dict(amount_left=1), dict(completed=99),
    dict(completed=None), dict(progress=.9), dict(state="checkingUP"), dict(state="missingFiles"),
    dict(pieces_num=2, pieces_have=1), dict(pieces_have=1), dict(completion_on=ADDED - 1),
    dict(completion_on=NOW + 1), dict(added_on=ADDED + 1), dict(comment="https://carpt.net/details.php?id=555"),
    dict(comment="https://carpt.net/details.php?id=555\nhttps://carpt.net/details.php?id=123"),
])
def test_live_full_torrent_not_selected_files_only(case, changes):
    case.row.update(changes)
    assert not case.scan()["can_reclaim"] and not case.qb.torrents_remove_tags.called


@pytest.mark.parametrize("changes", [
    dict(identity_conflict=True), dict(torrent_ids={"3": "555"}), dict(signals={"3": True}),
    dict(signals={"4": None}), dict(legacy_review=True), dict(origin_added_at=ADDED - 1),
    dict(inherited={"3": {}}), dict(detail_positive={"3": True}),
    dict(restrictions={"3": {"id": "11", "account_id": "777", "status": "failed"}}),
])
def test_existing_identity_or_positive_hr_veto(case, changes):
    case.record.update(changes)
    assert not case.scan()["can_reclaim"] and not case.qb.torrents_remove_tags.called


@pytest.mark.parametrize("tag", ["保留", "勿删", "勿暂停", "勿转移", "H&R待核验"])
def test_manual_or_unowned_tags_block(case, tag):
    case.row["tags"] += ", " + tag
    case.row["seeding_time"] = 900000
    assert not case.scan()["can_reclaim"] and not case.qb.torrents_remove_tags.called


@pytest.mark.parametrize("changes", [
    dict(error="限流"), dict(login=True), dict(binding="old"), dict(adapter="audiences"), dict(tested=False),
    dict(failures=1), dict(has_sample=False), dict(negative_started=None),
    dict(categories=["pending", "failed"]), dict(negative_started={}), dict(negative_checked={}),
    dict(negative_started={"pending": DONE - 1, "failed": NOW - 80}),
    dict(negative_checked={"pending": NOW - 70, "failed": NOW - 80}),
    dict(completed_round=NOW + 1), dict(completed_round=DONE - 1), dict(cursor=["pending", 2]),
    dict(cursor=["failed", 0]), dict(cursor=None), dict(resolutions={"11": {"torrent_id": TID, "status": "passed"}}),
    dict(resolutions={"11": {}}),
])
def test_missing_personal_evidence_revokes_without_churn(case, changes):
    c = case
    assert c.scan()["can_reclaim"]
    c.cache.update(changes)
    for _ in range(2):
        verdict = c.scan()
        assert not verdict["can_reclaim"] and not verdict["can_transfer"]
        assert not c.qb.torrents_add_tags.called and c.plugin._last["changed"] == 0


def test_previous_round_with_new_restriction_checks_and_unrelated_resolution(case):
    case.cache.update(cursor=["passed", 4], completed_round=NOW - 700,
                      resolutions={"11": {"torrent_id": "456", "status": "passed"}})
    verdict = case.scan()
    assert verdict["can_reclaim"] and verdict["reclaim_until"] == NOW - 700 + 90 * 60
    case.cache.update(completed_round=DONE - 1)
    assert not case.scan()["can_reclaim"]


@pytest.mark.parametrize("status", ["pending", "failed", "passed", "pardoned"])
def test_no_discharge_via_zero_reseed_when_personal_rows_exist(case, status):
    c = case
    assert c.scan()["can_reclaim"]
    c.cache["rows"][TID] = {"11": dict(id="11", torrent_id=TID, status=status,
                                       checked_at=NOW - 50, completed_at=DONE)}
    if status in ("pending", "failed"):
        c.row["seeding_time"] = 900000
    verdict = c.scan()
    assert not verdict["can_reclaim"] and "H&R" in c.row["tags"]
    if status in ("pending", "failed"):
        c.cache["rows"].clear()
        assert c.scan()["state"] == "protected"
        assert c.db["records"][KEY]["restrictions"]["3"]["status"] == status


@pytest.mark.parametrize("failure", ["origin", "traffic", "completed", "tag", "site", "offline", "expiry"])
def test_live_recheck_before_reclaim(case, failure):
    c = case
    assert c.scan()["can_reclaim"]
    if failure == "origin":
        c.iyuu.clear()
    elif failure == "traffic":
        c.row.update(downloaded=1)
    elif failure == "completed":
        c.row.update(completion_on=DONE + 1)
    elif failure == "tag":
        c.row.update(tags="保留")
    elif failure == "site":
        c.qb.torrents_trackers.return_value.append({"url": "https://elsewhere.test/announce"})
    elif failure == "offline":
        c.qb.torrents_info.side_effect = RuntimeError()
    else:
        c.plugin._fresh[KEY]["until"] = NOW
    assert not c.assess()["fresh"] and not c.assess()["can_reclaim"]


@pytest.mark.parametrize("changes", [dict(downloaded=1), dict(completion_on=DONE + 1), dict(tags="保留, H&R")])
def test_race_between_snapshot_and_tag_update(case, changes):
    case.qb.torrents_info.side_effect = [[deepcopy(case.row)], [dict(case.row, **changes)]]
    case.plugin.run()
    assert case.plugin._last["failed"] == 1 and not case.qb.torrents_remove_tags.called
    assert not case.assess()["can_reclaim"] and "H&R" in case.row["tags"]


def test_iyuu_reuses_foreign_source_comment_but_never_its_id(case):
    case.row["comment"] = "ReleaseGroup\nhttps://audiences.me/details.php?id=747211"
    assert case.scan()["can_reclaim"]
    detail = case.db["records"][KEY]["details"][0]
    assert detail["torrent_id"] == TID and detail["zero_reseed"]


@pytest.mark.parametrize("comment", [
    "https://audiences.me/details.php?id=5\nhttps://carpt.net/details.php?id=123",
    "https://audiences.me/details.php?id=5\nhttps://audiences.me/details.php?id=6",
    "https://audiences.me.evil.invalid/details.php?id=5",
    "https://audiences.me/details.php?id=1&id=2",
    "https://carpt.net/details.php?id=6",
    "https://audiences.me/details.php?id=3\n/details.php?id=4",
])
def test_untrusted_and_ambiguous_origin_comments_still_held(case, comment):
    case.row["comment"] = comment
    assert not case.scan()["can_reclaim"]
    assert not case.qb.torrents_remove_tags.called
