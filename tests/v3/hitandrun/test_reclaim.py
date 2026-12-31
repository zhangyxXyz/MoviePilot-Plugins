import pytest
from app.plugins.hitandrun import engine
from . import test_detail as detail, test_online as personal


def test_clear_site_requires_current_account_and_explicit_negative_marker():
    row = dict(detail.ROW, completed=False, never_completed=True, tags=["刷流"])
    check = detail.plan(detail.cache(), row, from_start=True)
    assert check["can_pause"] and check["reclaim_until"] > detail.NOW
    for changes in (dict(login=True),dict(negative_checked={}),dict(details={}),dict(error="x")):
        assert not detail.plan({**detail.cache(),**changes},row,from_start=True)["reclaim_until"]
    assert not detail.plan(detail.cache(True), row, from_start=True)["reclaim_until"]
    assert not detail.plan(detail.cache(), row, from_start=False)["reclaim_until"]
    assert not detail.plan(detail.cache(), row, from_start=True, detail_positive={"1":True})["reclaim_until"]


@pytest.mark.parametrize("status", ["passed", "pardoned", "exempt", "pending", "failed", None])
def test_personal_release_or_local_fallback(status):
    row = dict(personal.ROW,seed_seconds=3600*20000,ratio=999,uploaded=10**12,total_size=100)
    res=engine.plan(row, personal.TASK, personal.CFG, dict(personal.RECORD), personal.GATEWAY,
                    personal.cache(status), personal.NOW)
    assert bool(res["reclaim_until"]) == (status in ("passed","exempt","pardoned"))


def test_can_pause_is_not_permission_to_delete_hr_torrent():
    res=engine.plan(dict(personal.ROW,completed=False,never_completed=True), personal.TASK, personal.CFG,
                    dict(personal.RECORD,from_start=True),personal.GATEWAY,personal.cache(None),personal.NOW)
    assert res["can_pause"] and not res["reclaim_until"]


@pytest.mark.parametrize("done", [None, personal.NOW - 2800, personal.NOW - 3600])
def test_older_receipt_does_not_release_this_download(done):
    row = dict(personal.ROW,completed_at=done)
    res=engine.plan(row, personal.TASK, personal.CFG, dict(personal.RECORD), personal.GATEWAY,
                    personal.cache("passed"), personal.NOW)
    assert res["can_transfer"] and not res["reclaim_until"]


@pytest.mark.parametrize("override", [
    dict(), dict(site=2), dict(added=personal.NOW), dict(url="https://other.test/details.php?id=123"),
    dict(url="https://carpt.net/details.php?id=123&id=124"), dict(label="wrong"),
])
def test_source_page_is_only_an_identity_hint(override):
    row = dict(personal.ROW,tags=["刷流","刷流-测试"])
    record = dict(hash=row["hash"],added_at=row["added_at"])
    page=dict(site=1,added=row["added_at"],url="https://carpt.net/details.php?id=123",label="刷流-测试")
    engine.bind_source_page(row,record,personal.GATEWAY.policies,{**page,**override})
    assert record.get("torrent_ids") == (None if override else {"1":"123"})
    assert not record.get("from_start") and not record.get("can_reclaim")
    for changed in [dict(tags=row["tags"]+["辅种"]),dict(completed=False),dict(detail_id="100"),
                    dict(sites_complete=False)]:
        clean = dict(hash=row["hash"])
        engine.bind_source_page({**row,**changed},clean,personal.GATEWAY.policies,page)
        assert not clean.get("torrent_ids")
