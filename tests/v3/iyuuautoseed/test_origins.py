"""辅种来源与管理员补录。只使用离线替身。"""
from copy import deepcopy
from hashlib import sha1
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.plugins import iyuuautoseed as plugin
from app.plugins.iyuuautoseed.dedupe import Inventory
from app.plugins.iyuuautoseed.origins import Origin, complete_zero, save_origin, OriginConflict


INFO = b"d4:name4:teste"
TARGET = sha1(INFO).hexdigest()
SOURCE = "b" * 40
KEY = f"Flow:{TARGET}"
NOW = 1799999999
PAYLOAD = dict(hash=TARGET, source_hash=SOURCE, downloader="Flow", site_id=7,
               torrent_id="12345", added_at=NOW)
HISTORY = [{"downloader": "Flow", "torrents": [TARGET]}]
ORIGINS = "reseed_origins"


def ready(**changes):
    return dict(dict(hash=TARGET, state="stoppedUP", progress=1.0, amount_left=0,
                     pieces_num=3, pieces_have=3, tags="已整理, 辅种, H&R", added_on=NOW,
                     downloaded=0, total_size=123, completed=123, save_path="/data"), **changes)


@pytest.fixture
def local(monkeypatch):
    p = plugin.IYUUAutoSeed()
    p._event = Event()
    p._labelsafterseed = "已整理,辅种"
    p._recheck_torrents = {}
    p._auto_rechecked = set()
    p._downloaders = ["Flow"]
    p._dedupe_downloaders = []
    p._auto_downloader = None
    p._reuse_save_path = False
    p._request_rules = {}
    p._error_caches, p._permanent_error_caches, p._success_caches = {}, {}, {}
    p._site_round_counts = {}
    p._sites = [7]
    p._IYUUAutoSeed__persist_cache = Mock()
    p._IYUUAutoSeed__precheck_sites = Mock()
    p._IYUUAutoSeed__log_fallback_candidate_stats = Mock()
    p._IYUUAutoSeed__get_download_url = Mock(return_value=("https://example.net/get", False))
    p.iyuu_helper = Mock()
    p.iyuu_helper.get_torrent_url.return_value = "https://example.net", "/get"
    p.iyuu_helper.get_seed_info.return_value = (
        {SOURCE: {"torrent": {"sid": 1001, "info_hash": "a" * 40, "torrent_id": 12345}}}, "", 0)
    records = {}
    p.get_data = Mock(side_effect=lambda key: deepcopy(records.get(key)))
    p.save_data = Mock(side_effect=lambda key, value: records.update({key: deepcopy(value)}))

    sites = Mock()
    sites.check.return_value = False, ""
    sites.get_indexer.side_effect = lambda domain: (
        {"id": 7, "url": "https://example.net", "name": "Example"} if domain == "example.net" else None)
    helper = Mock()
    helper.download_torrent.return_value = None, b"d4:info" + INFO + b"e", None, None, ""
    monkeypatch.setattr(plugin, "SitesHelper", lambda: sites)
    monkeypatch.setattr(plugin, "TorrentHelper", lambda: helper)
    monkeypatch.setattr(plugin, "time", SimpleNamespace(time=lambda: NOW))
    client = Mock()
    client.is_inactive.return_value = False
    client.get_torrents.return_value = [], False
    client.add_torrent.return_value = True, [TARGET]
    client.recheck_torrents.return_value = True
    client.start_torrents.return_value = True
    client.qbc.torrents_trackers.return_value = [
        {"tier": -1}, {"tier": 0, "url": "https://tracker.example.net/announce?secret=hidden"}]
    svc = SimpleNamespace(instance=client, name="Flow", type="qbittorrent")
    dl = Mock()
    dl.get_services.return_value = {"Flow": svc}
    dl.get_service.return_value = svc
    monkeypatch.setattr(plugin, "DownloaderHelper", lambda: dl)
    p._inventory = Inventory(dl, ["Flow"])
    client.get_torrents.return_value = [ready()], False
    return p, svc, records


def submit(p, svc, row):
    # 站点重打包。先后查 IYUU 候选、实际哈希、提交前查重，最后按回执核实。
    svc.instance.get_torrents.side_effect = [([], False)] * 3 + [([row], False)]
    p._IYUUAutoSeed__seed_torrents([{"hash": SOURCE, "save_path": "/data"}], svc, {SOURCE})
    svc.instance.get_torrents.side_effect = None


@pytest.mark.parametrize("status", ["stoppedUP", "uploading", "stalledUP"])
def test_add_then_verify_after_queue_reload(local, status):
    p, svc, records = local
    submit(p, svc, ready(state="checkingUP"))
    assert records[SOURCE] == HISTORY
    assert records[ORIGINS] == {KEY: dict(PAYLOAD, zero_verified=False)}
    p._recheck_torrents = deepcopy(records["pending_verification"])
    p.save_data.reset_mock()
    svc.instance.get_torrents.return_value = [ready(state="checkingUP")], False
    p.check_recheck_service(svc)
    p.save_data.assert_not_called()
    svc.instance.get_torrents.return_value = [ready(state=status)], False
    p.check_recheck_service(svc)
    assert records[ORIGINS] == {KEY: dict(PAYLOAD, zero_verified=True)}
    assert not records["pending_verification"]["Flow"]
    p.save_data.reset_mock()
    p.check_recheck_service(svc)
    p.save_data.assert_not_called()


@pytest.mark.parametrize("bad", [dict(added_on=NOW-1), dict(hash=SOURCE), dict(tags="已整理")])
def test_no_binding_to_old_or_unconfirmed_task(local, bad):
    p, svc, records = local
    submit(p, svc, ready(**bad))
    assert not records


@pytest.mark.parametrize("bad", [dict(downloaded=4), dict(downloaded=None), dict(added_on=NOW+1),
                                 dict(save_path="/other"), dict(state="missingFiles")])
def test_recheck_never_upgrades_if_identity_or_data_change(local, bad):
    p, svc, records = local
    submit(p, svc, ready())
    svc.instance.get_torrents.side_effect = [([ready()], False), ([ready(**bad)], False)]
    p.check_recheck_service(svc)
    assert records[ORIGINS][KEY]["zero_verified"] is False


@pytest.mark.parametrize("skip,accepted", [(True, True), (False, False)])
def test_skipping_check_or_failed_check_submission_keeps_only_origin(local, skip, accepted):
    p, svc, records = local
    p._skipverify = skip
    p._auto_start = True
    svc.instance.recheck_torrents.return_value = accepted
    submit(p, svc, ready())
    p.check_recheck_service(svc)
    assert records[ORIGINS] == {KEY: dict(PAYLOAD, zero_verified=False)}


@pytest.mark.parametrize("changes", [
    dict(downloaded=None), dict(downloaded=False), dict(downloaded="0"), dict(downloaded=100),
    dict(progress=.5), dict(progress=True), dict(amount_left=1), dict(completed=100),
    dict(total_size=0, completed=0), dict(pieces_have=2), dict(pieces_num=None),
    dict(state="missingFiles"), dict(state="downloading"), dict(state="checkingUP"), dict(state="error"),
])
def test_zero_requires_explicit_complete_evidence(changes):
    assert not complete_zero(ready(**changes))


@pytest.mark.parametrize("changes", [
    dict(hash="a" * 39), dict(source_hash=TARGET.upper()), dict(source_hash="url"),
    dict(torrent_id="01234"), dict(torrent_id="1&key=value"), dict(torrent_id=1), dict(site_id=True),
    dict(site_id=0), dict(added_at="1"), dict(downloader=" "), dict(zero_verified=True),
])
def test_invalid_payload(changes):
    with pytest.raises(ValidationError):
        Origin.model_validate(dict(PAYLOAD, **changes))


def test_authenticated_post_and_idempotency(local):
    p, svc, records = local
    route, = p.get_api()
    assert route["auth"] == "bear" and route["methods"] == ["POST"] and route["path"] == "/origins"
    app = FastAPI()
    app.add_api_route(route["path"], route["endpoint"], methods=route["methods"])

    def deny():
        raise HTTPException(status_code=403)

    records[SOURCE] = HISTORY
    with TestClient(app) as client:
        app.dependency_overrides[plugin.get_current_active_manage_user] = deny
        assert client.post("/origins", json=PAYLOAD).status_code == 403
        p.save_data.assert_not_called()
        app.dependency_overrides[plugin.get_current_active_manage_user] = lambda: object()
        assert client.post("/origins", json=dict(PAYLOAD, zero_verified=True)).status_code == 422
        for saved in (True, False):
            result = client.post("/origins", json=dict(PAYLOAD, hash=TARGET.upper())).json()
            assert result == {"success": True, "data": {"saved": saved}}
        assert not client.post("/origins", json=dict(PAYLOAD, torrent_id="1")).json()["success"]
    assert records == {SOURCE: HISTORY, ORIGINS: {KEY: dict(PAYLOAD, zero_verified=True)}}
    p.save_data.assert_called_once()


@pytest.mark.parametrize("field", ["history", "downloader", "tracker", "added", "hash", "labels",
                                  "downloaded", "damaged", "exception", "existing"])
def test_refuse_backfill_with_conflicts_or_missing_proof(local, field):
    p, svc, records = local
    records[SOURCE] = HISTORY
    client = svc.instance
    if field == "history":
        records[SOURCE] = [{"downloader": "other", "torrents": [TARGET]}]
    elif field == "downloader":
        svc.name = "other"
    elif field == "tracker":
        client.qbc.torrents_trackers.return_value.append({"url": "https://tracker.other.net/"})
    elif field == "damaged":
        records[ORIGINS] = []
    elif field == "exception":
        client.qbc.torrents_trackers.side_effect = RuntimeError("secret=hidden")
    elif field == "existing":
        records[ORIGINS] = {KEY: dict(PAYLOAD, added_at=NOW-1, zero_verified=True)}
    else:
        changes = {"added": dict(added_on=NOW-1), "hash": dict(hash=SOURCE),
                   "labels": dict(tags="已整理"), "downloaded": dict(downloaded=None)}
        client.get_torrents.return_value = [ready(**changes[field])], False
    response = p.backfill_origin(Origin(**PAYLOAD))
    assert not response["success"] and "hidden" not in str(response)
    p.save_data.assert_not_called()


def test_new_add_can_replace_older_origin_but_old_queue_cannot_approve_it(local):
    p, svc, records = local
    stale = Origin(**dict(PAYLOAD, added_at=NOW-1))
    save_origin(p, stale, new=True)
    submit(p, svc, ready())
    with pytest.raises(OriginConflict):
        save_origin(p, stale)
    assert records[ORIGINS] == {KEY: dict(PAYLOAD, zero_verified=False)}
