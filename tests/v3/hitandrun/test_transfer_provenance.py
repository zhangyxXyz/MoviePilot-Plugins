"""用两端快照与个人回执测试转移和旧版补核，不联网。"""
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
import app.plugins.hitandrun as hr
from app.plugins.hitandrun.policy import ScanTask
from . import test_online as personal
from .test_manager import FakeGateway, setup

H = personal.ROW["hash"]
NOW = personal.NOW


def handoff(monkeypatch):
    p, db = setup(monkeypatch)
    p._config.tasks.append(ScanTask(id="b", name="b", downloader="tr"))
    src = FakeGateway.rows[0]
    src.update(tags=["PT"], seed_seconds=168 * 3600)
    dst = dict(src, tags=["转移做种", "PT"], added_at=300, seed_seconds=0)
    monkeypatch.setattr(FakeGateway, "sites", {1: personal.SITE}, raising=False)
    monkeypatch.setattr(FakeGateway, "snapshot", lambda _, name, h=None: [deepcopy(dst if name == "tr" else src)])
    p.run(task_id="a")
    orig = db["records"]["qb:" + H]
    orig.update(torrent_ids={"1": "123"})
    return p, db, src, dst, orig


def test_id_saved_even_if_both_exempt(monkeypatch):
    p, db, src, dst, orig = handoff(monkeypatch)
    for task in p._config.tasks:
        task.exempt_site_ids = [1]
    p.run(task_id="a")
    assert p.inherit_assessment("qb", "tr", H, 200, 300, copied_labels=["PT"])
    rec = db["records"]["tr:" + H]
    assert rec["torrent_ids"] == {"1": "123"} and not rec["owned"]
    assert not rec.get("inherited") and not rec["reclaim_until"]


@pytest.mark.parametrize("case", ["copied", "manual", "unknown", "conflict", "new_event", "keep"])
def test_only_proven_copies_can_follow_a_released_owner(monkeypatch, case):
    p, db, src, dst, orig = handoff(monkeypatch)
    for r in [src, dst]:
        r["tags"].append("H&R")
    orig.update(tags=list(src["tags"]), owned=["H&R"])
    if case == "manual":
        orig["owned"] = []
    if case == "conflict":
        dst["detail_id"] = "456"
    if case == "new_event":
        db["events"] = {"tr:" + H: dict(at=300)}
    if case == "keep":
        dst["tags"].append("勿转移")
    before = deepcopy(db)
    ok = p.inherit_assessment("qb", "tr", H, 200, 300, copied_labels=["PT"] if case == "unknown" else ["H&R", "PT"])
    if case != "copied":
        assert not ok and before == db
        return
    rec = db["records"]["tr:" + H]
    assert ok and rec["owned"] == ["H&R"] and rec["torrent_ids"] == {"1": "123"}
    assert rec["origin_added_at"] == 200 and not rec["can_transfer"] and not rec["reclaim_until"]
    assert "H&R" in dst["tags"]


@pytest.fixture
def old(monkeypatch, tmp_path):
    p, db = setup(monkeypatch)
    p._config.sites = [personal.RULE.model_copy(deep=True)]
    p._config.tasks.append(ScanTask(id="tr", name="tr", downloader="tr"))
    p._config.sites[0].rule_seed_hours = 24
    site = dict(personal.SITE, is_active=True)
    target = dict(personal.ROW, added_at=NOW-2500, completed_at=NOW-2400,
                  name="episode", tags=["H&R", "PT", "转移做种"])
    src = dict(downloader="qb", hash=H, added_at=NOW-4000, checked_at=NOW-2900,
               site_ids=[1], absent=True, state="protected", owned=["H&R"], signals={"1":True})
    dst = dict(downloader="tr", hash=H, added_at=target["added_at"], site_ids=[1],
               owned=[], signals={}, tags=list(target["tags"]))
    cache = personal.cache("passed", cursor=["pending", 0], adapter="carpt", account_id="777",
                           categories=list(hr.online.CATEGORIES["carpt"][1]))
    db.update(records={"qb:"+H:src, "tr:"+H:dst}, site_checks=cache)
    proof = dict(to_download="tr", to_download_id=H, delete_source=True)
    reader = p.get_data
    p.get_data = lambda key, plugin_id=None: (proof if plugin_id=="TorrentTransfer" and key=="qb-"+H else reader(key))
    monkeypatch.setattr(hr, "time", SimpleNamespace(time=lambda:NOW))
    monkeypatch.setattr(FakeGateway, "sites", {1:site}, raising=False)
    monkeypatch.setattr(FakeGateway, "service", lambda _, name:SimpleNamespace(
        type="qbittorrent" if name == "qb" else "transmission"), raising=False)
    monkeypatch.setattr(FakeGateway, "snapshot", lambda _, name, key: [] if name=="qb" else [deepcopy(target)])
    FakeGateway.rows = [target]
    item = dict(hash=H, detail_hash=H, source_added=src["added_at"], archive_added=dst["added_at"],
                site_id=1, torrent_id="123", account_id="777")
    item.update(labels=list(target["tags"]), download_at=src["added_at"])
    def directory():
        info = dict(source="qb", archive="tr", verified_at=NOW-10, items={H:item})
        (tmp_path/"verified-transfers.json").write_text(json.dumps(info))
        return tmp_path
    p.get_data_path = directory
    payload = dict(hashes=[H])
    return SimpleNamespace(**locals())


def test_admin_preview_then_apply_and_no_reclaim(old):
    c = old
    saved = deepcopy(c.db)
    assert c.p.verify_transfers(c.payload)["data"][0]["eligible"]
    assert c.db == saved and "H&R" in c.target["tags"]
    c.p._fresh["tr:"+H] = {"until": NOW+10}
    result = c.p.verify_transfers(dict(c.payload, apply=True))["data"][0]
    assert result["removed"] == ["H&R"] and set(c.target["tags"]) == {"PT","转移做种"}
    rec = c.db["records"]["tr:"+H]
    assert rec["torrent_ids"] == {"1":"123"} and not rec["owned"] and not rec["reclaim_until"]
    assert "tr:"+H not in c.p._fresh and c.src["owned"] == ["H&R"]
    c.target["tags"].append("H&R")
    assert not c.p.verify_transfers(dict(c.payload, apply=True))["data"][0]["eligible"]


@pytest.mark.parametrize("case", ["pending","failed","unowned","kept","changed","stale","new","readded",
                                  "wrong","early","late","archived","missing","account","expired","active"])
def test_no_label_edit_on_insufficient_evidence(old, case):
    c = old
    cache = c.cache["1"]
    ticket = cache["rows"]["123"]["321"]
    c.target["seed_seconds"] = 999*3600
    if case in ("pending", "failed"): ticket.update(status=case)
    if case == "unowned": c.src["owned"] = []
    if case == "kept":
        for r in [c.dst,c.target]: r["tags"].append("勿删")
    if case == "changed": c.target["tags"].append("自定义")
    if case == "stale": cache["negative_checked"].clear()
    if case == "new": c.proof["created_target"] = False
    if case == "readded": c.target["added_at"] += 1
    if case == "wrong": c.item["detail_hash"] = "b"*40
    if case == "early": ticket["completed_at"] = c.src["added_at"] - 1
    if case == "late": ticket["completed_at"] = c.target["added_at"] + 1
    if case == "archived": c.dst["origin_added_at"] = 1
    if case == "missing": cache["rows"] = {}
    if case == "account": c.item["account_id"] = "001"
    if case == "expired": ticket["checked_at"] = 1
    if case == "active": c.src["absent"] = False
    saved = deepcopy(c.db)
    assert not c.p.verify_transfers(dict(c.payload, apply=True))["data"][0]["eligible"]
    assert c.db == saved and "H&R" in c.target["tags"]


def test_old_event_and_verified_site_duration_do_not_replace_local_fallback(old):
    c = old
    c.src.pop("added_at")
    c.db["events"] = {"qb:"+H:dict(at=c.item["source_added"], signals={"1":True})}
    assert c.p.verify_transfers(c.payload)["data"][0]["eligible"]
    c.cache["1"]["rows"] = {}
    c.db["events"]["qb:"+H]["at"] = c.item["source_added"] = NOW-500*3600
    c.item["download_at"] = c.item["source_added"]
    c.item["site_seed_seconds"] = 300*3600
    assert not c.p.verify_transfers(c.payload)["data"][0]["eligible"]
    c.target["seed_seconds"] = 180*3600
    assert c.p.verify_transfers(c.payload)["data"][0]["eligible"]
    c.item["site_seed_seconds"] = 280*3600
    assert not c.p.verify_transfers(c.payload)["data"][0]["eligible"]


def test_busy_or_duplicate_batch_denied(old):
    c = old
    with pytest.raises(HTTPException):
        c.p.verify_transfers(dict(c.payload, hashes=[H]*2))
    with c.p._running, pytest.raises(HTTPException):
        c.p.verify_transfers(c.payload)

def test_api_does_not_trust_user_supplied_pass_or_wrong_manifest(old):
    c = old
    original = c.p.get_data_path()
    c.p.get_data_path = lambda: original
    path = original / "verified-transfers.json"
    data = json.loads(path.read_text())
    for wrong in (dict(data, verified_at=NOW-3601), dict(data, items={}), dict(data, verified_at=NOW+1)):
        path.write_text(json.dumps(wrong))
        with pytest.raises(HTTPException):
            c.p.verify_transfers(dict(c.payload, items=[c.item], apply=True))
    assert "H&R" in c.target["tags"]


def test_old_transfer_is_not_repeatable_after_rescan_of_readded_task(old):
    c = old
    c.dst["added_at"] = c.target["added_at"] = NOW-2000
    assert not c.p.verify_transfers(dict(c.payload, apply=True))["data"][0]["eligible"]


def test_only_fresh_fully_checked_negatives_allow_refreshing_old_passes(old):
    c = old
    cache = c.cache["1"]
    cache.update(cursor=["passed",2], single_negative=True, completed_round=NOW-100,
                 negative_started={"pending":NOW-16,"failed":NOW-11})
    assert not hr.reseed.valid_round(personal.RULE,c.site,cache,1800,NOW)
    assert c.p.verify_transfers(c.payload)["data"][0]["eligible"]
    for patch in (dict(negative_started={}), dict(cursor=["failed",1]), dict(resolutions={"321":{}}),
                  dict(completed_round=NOW-99999), dict(single_negative=False)):
        prev = deepcopy(cache)
        cache.update(patch)
        assert not c.p.verify_transfers(c.payload)["data"][0]["eligible"]
        cache.clear()
        cache.update(prev)


def test_verified_pending_binding_preserves_label_until_actual_pass(old, monkeypatch):
    c = old
    c.cache["1"]["rows"] = {}
    c.item["site_seed_seconds"] = 1000
    args = dict(c.payload, bind_pending=True)
    before = deepcopy(c.db)
    plan = c.p.verify_transfers(args)["data"][0]
    assert plan["bind_only"] and not plan["eligible"] and c.db == before
    c.p.verify_transfers(dict(c.payload, apply=True))
    assert c.db == before
    monkeypatch.setattr(FakeGateway, "hr_tags", lambda *a, **k:pytest.fail("只补录不应调用写标签"))
    result = c.p.verify_transfers(dict(args,apply=True))["data"][0]
    record = c.db["records"]["tr:"+H]
    assert result["recorded"] and not result["removed"]
    assert record["torrent_ids"] == {"1":"123"} and record["owned"] == ["H&R"]
    assert not record["can_transfer"] and not record["reclaim_until"] and record["state"] == "protected"
    assert "H&R" in c.target["tags"]
    gateway = FakeGateway(c.p._config.sites)
    for status in ("pending", "failed", "passed"):
        outcome = hr.engine.plan(c.target, c.p._config.tasks[1], c.p._config,
                                 deepcopy(record), gateway, personal.cache(status), NOW)
        assert bool(outcome["would_remove"]) == (status == "passed")
        assert not outcome["reclaim_until"]


def readded(c):
    c.src.update(added_at=NOW-1000, checked_at=NOW-200, state="released", owned=[])
    c.item.update(review_readded=True, readded_at=NOW-1000, release_label="H&R", library_at=NOW-2980)


@pytest.mark.parametrize("bad", ["missing","readded","library","label","negative","event","late","manual"])
def test_readded_source_requires_separate_authorization_and_original_receipt(old,bad):
    c = old
    readded(c)
    if bad == "missing": c.item.pop("review_readded")
    if bad == "readded": c.item["readded_at"] -= 1
    if bad == "library": c.item["library_at"] = NOW-2500
    if bad == "label": c.item["release_label"] = "保留"
    if bad == "negative": c.cache["1"]["rows"]["123"]["321"]["status"] = "failed"
    if bad == "event": c.db["events"] = {"qb:"+H:dict(at=NOW-1000, signals={"1":True})}
    if bad == "late": c.item["library_at"] = NOW-2700
    if bad == "manual":
        c.target["tags"].append("保留")
        c.dst["tags"].append("保留")
        c.item["labels"].append("保留")
    assert not c.p.verify_transfers(dict(c.payload,apply=True))["data"][0]["eligible"]
    assert "H&R" in c.target["tags"]


def test_explicit_review_of_readded_source_never_grants_ownership_again(old):
    c = old
    readded(c)
    assert c.p.verify_transfers(dict(c.payload,apply=True))["data"][0]["removed"] == ["H&R"]
    rec = c.db["records"]["tr:"+H]
    assert not rec["owned"] and rec["transfer_source"]["manual_release"] and not rec["transfer_source"]["copied"]
    assert rec["origin_added_at"] == NOW-4000
    c.target["tags"].append("H&R")
    again = hr.engine.plan(c.target, c.p._config.tasks[1], c.p._config, rec, FakeGateway(c.p._config.sites),
                           c.cache, NOW)
    assert not again["would_remove"] and not again["can_transfer"]


def test_cross_checked_duration_applies_only_to_same_archive_and_yields_to_pending(old):
    c = old
    readded(c)
    c.p._config.sites[0].rule_seed_hours = 24
    c.cache["1"]["rows"] = {}
    c.item.update(source_added=NOW-501*3600,download_at=NOW-501*3600,library_at=NOW-500*3600,
                  site_seed_seconds=300*3600,personal_seconds=299*3600)
    assert not c.p.verify_transfers(c.payload)["data"][0]["eligible"]
    c.item["personal_seconds"] = 301*3600
    assert c.p.verify_transfers(dict(c.payload,apply=True))["data"][0]["removed"] == ["H&R"]
    record = c.db["records"]["tr:"+H]
    gateway = FakeGateway(c.p._config.sites)
    def plan(row,cache):
        return hr.engine.plan(row,c.p._config.tasks[1],c.p._config,deepcopy(record),gateway,cache,NOW)
    assert not plan(c.target,c.cache)["would_add"]
    assert plan(c.target,personal.cache("pending"))["would_add"] == ["H&R"]
    assert plan(dict(c.target,added_at=NOW-200),c.cache)["would_add"] == ["H&R"]
    gateway.sites={1:dict(c.site,cookie="changed")}
    assert plan(c.target,c.cache)["would_add"] == ["H&R待核验"]
