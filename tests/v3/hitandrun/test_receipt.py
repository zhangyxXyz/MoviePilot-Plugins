"""离线复现个人已达标列表缩短、重启、跨轮分页和重新添加。"""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from app.plugins.hitandrun import engine, online
from . import test_online as sample


RULE = sample.RULE.model_copy(update={"ttl_minutes": 90})
TASK = sample.TASK
SITE = sample.SITE
NOW = sample.NOW
TTL = 90 * 60
LATER = NOW + 3 * TTL
CFG = sample.CFG.model_copy(update={"sites": [RULE]})
ROW = dict(sample.ROW, name="sample", seed_seconds=200 * 3600)


def cache(now, status=None, **changes):
    values = sample.cache(status)["1"]
    if status:
        values["rows"]["123"]["321"]["checked_at"] = now - 2
    values.update(account_id=RULE.account_id, adapter=RULE.adapter,
                  negative_started={"pending": now - 32, "failed": now - 21},
                  negative_checked={"pending": now - 30, "failed": now - 19},
                  completed_round=now - 1)
    return {"1": dict(values, **changes)}


def check(record, values, now=LATER, row=ROW, task=TASK, site=SITE, rule=RULE):
    gateway = SimpleNamespace(policies={1: rule}, sites={1: site})
    return engine.plan(row, task, CFG, record, gateway, values, now)


def authorize(status="passed"):
    record = dict(sample.RECORD, downloader=TASK.downloader)
    outcome = check(record, cache(NOW, status), NOW)
    assert outcome["reclaim_until"] > NOW
    # 真实引擎在插件 records 中保存业务状态和有限的私有凭证，重启后需重新核验。
    record.update(outcome)
    assert record["verified_pass"]["status"] == status
    assert "test=a" not in str(record["verified_pass"])
    return json.loads(json.dumps(record))


@pytest.mark.parametrize("status", ["passed", "pardoned"])
@pytest.mark.parametrize("stale", [True, False])
def test_rechecks_personal_negative_pages_only_after_a_previous_direct_release(status, stale):
    record = authorize(status)
    original = deepcopy(record["verified_pass"])
    values = cache(LATER)
    if stale:
        values["1"]["rows"] = cache(NOW, status)["1"]["rows"]
    outcome = check(record, values)
    assert outcome["reclaim_until"] == LATER - 32 + TTL
    assert outcome["details"][0]["receipt_used"]
    assert outcome["details"][0]["online"] is None
    assert outcome["can_transfer"] and not outcome["can_pause"]
    assert not outcome["would_add"] and not outcome["would_remove"]
    assert record["verified_pass"] == original
    # 新鲜回执反复读取也不刷新初次确认时间。
    check(record, cache(LATER, status))
    assert record["verified_pass"] == original
    assert not check(record, values, LATER - 32 + TTL)["reclaim_until"]


@pytest.mark.parametrize("change", [
    {"login": True}, {"error": "读取超时"}, {"adapter":"other"}, {"tested":False},
    {"account_id": "123"}, {"binding":"other"}, {"negative_started":{}}, {"negative_checked":{}},
    {"negative_started":{"pending":LATER-TTL,"failed":LATER-20}},
    {"negative_started":{"pending":LATER-10,"failed":LATER-20}},
    {"negative_started":{"pending":LATER-35,"failed":LATER-1}},
    {"negative_checked":{"pending":LATER-25,"failed":LATER+1}},
    {"negative_checked":{"pending":LATER-25}},
])
def test_old_pass_never_substitutes_for_current_complete_negative_pages(change):
    assert not check(authorize(), cache(LATER, **change))["reclaim_until"]


@pytest.mark.parametrize("status", ["pending","failed"])
def test_reappearing_personal_obligation_revokes_saved_result(status):
    record = authorize()
    outcome = check(record, cache(LATER, status))
    assert outcome["state"] == "protected" and not outcome["reclaim_until"]
    assert "verified_pass" not in record
    assert not check(record, cache(LATER+1), LATER+1)["reclaim_until"]


@pytest.mark.parametrize("change", [
    dict(added_at=ROW["added_at"]+1),dict(completed_at=ROW["completed_at"]+1),
    dict(hash="b"*40),dict(site_ids=[1,2]),dict(site_ids=[]),dict(sites_complete=False),
    dict(detail_id="999"),dict(completed=False),
])
def test_old_task_identity_cannot_be_reused(change):
    record = authorize()
    outcome = check(record, cache(LATER), row=dict(ROW, **change))
    assert not outcome["reclaim_until"] and "verified_pass" not in record


@pytest.mark.parametrize("changes", [
    dict(torrent_ids={"1":"65"}),dict(identity_conflict=True),dict(origin_added_at=1),
    dict(downloader="Other"),dict(absent=True),dict(legacy_review=True),dict(history_exempt=True),
    dict(restrictions={"1":{"account_id":"777","id":"321","status":"pending"}})
])
def test_conflicting_evidence_clears_receipt(changes):
    record = dict(authorize(), **changes)
    assert not check(record, cache(LATER))["reclaim_until"]
    assert "verified_pass" not in record


@pytest.mark.parametrize("change", ["another_task","cookie","account","inactive","site_moved","manual","not_met","only"])
def test_no_expansion_of_transfer_or_pause_rights(change):
    record = authorize()
    options = {
        "another_task": dict(task=TASK.model_copy(update={"downloader":"New"})),
        "cookie": dict(site=dict(SITE,cookie="changed")),
        "account": dict(rule=RULE.model_copy(update={"account_id":"999"})),
        "inactive": dict(site=dict(SITE,is_active=False)),
        "site_moved": dict(site=dict(SITE,url="https://www.carpt.net/")),
        "manual": dict(row=dict(ROW,tags=["保留"])),
        "not_met": dict(row=dict(ROW,seed_seconds=1)),
        "only": dict(rule=RULE.model_copy(update={"mode":"only"})),
    }[change]
    without_receipt = deepcopy(record)
    without_receipt.pop("verified_pass")
    old = check(without_receipt, cache(LATER), **options)
    result = check(record, cache(LATER), **options)
    assert not result["reclaim_until"]
    for key in ("can_transfer","can_pause","would_add","would_remove","state"):
        assert result[key] == old[key]


@pytest.mark.parametrize("change", ["empty","mismatch","local","exempt","manual","legacy","unconfirmed"])
def test_no_pass_is_issued_without_a_real_personal_receipt(change):
    row = dict(ROW)
    status = None if change in {"empty","local"} else "exempt" if change=="exempt" else "passed"
    record = dict(sample.RECORD, downloader=TASK.downloader)
    if change == "mismatch":
        row["completed_at"] += 61
    if change == "manual":
        row["tags"]=["勿删"]
    if change == "legacy":
        record["legacy_review"]=True
    if change == "unconfirmed":
        record["torrent_ids"]={}
    check(record,cache(NOW,status),NOW,row=row)
    assert "verified_pass" not in record
    assert not check(record,cache(LATER))["reclaim_until"]


@pytest.mark.parametrize("what", ["changed_id","reused_id","changed_completion","changed_status","ambiguous"])
def test_stale_contradictory_rows_are_not_ignored(what):
    record = authorize()
    values = cache(LATER)
    rows = values["1"]["rows"] = cache(NOW,"passed")["1"]["rows"]
    previous = rows["123"]["321"]
    if what=="changed_id":
        rows["123"]={"322":dict(previous,id="322")}
    elif what=="reused_id":
        rows["124"]={"321":dict(previous,torrent_id="124")}
    elif what=="changed_completion":
        previous["completed_at"] += 1
    elif what=="changed_status":
        previous["status"]="pardoned"
    else:
        rows["123"]["99"]=dict(previous,id="99")
    assert not check(record,values)["reclaim_until"]


def test_complete_negative_pagination_only():
    record=authorize()
    clock=sample.Clock()
    clock.now=LATER
    values=cache(NOW,"passed")
    c=values["1"]
    c.update(categories=list(online.CATEGORIES["carpt"][1]),has_sample=True)
    options=sample.Defaults(page_limit=1,interval_minutes=5)
    def fetch(rule,site,category,page):
        return [], (1 if category=="pending" and page==0 else None)
    for i in range(3):
        online.refresh(RULE,options,SITE,c,clock,request=fetch,clock=clock)
        outcome=check(record,values,clock.now)
        assert bool(outcome["reclaim_until"]) == (i==2)
        clock.now+=301


def test_inactive_site_cannot_issue_direct_receipt():
    record = dict(sample.RECORD, downloader=TASK.downloader)
    outcome = check(record, cache(NOW,"passed"), NOW, site=dict(SITE,is_active=False))
    assert not outcome["reclaim_until"] and "verified_pass" not in record


@pytest.mark.parametrize("cursor", [["pending",1], ["failed",0], ["failed",1]])
def test_new_partial_cycle_cannot_reuse_old_negative_times(cursor):
    result = check(authorize(), cache(LATER,cursor=cursor))
    assert not result["reclaim_until"]


def test_old_positive_competing_with_new_positive_requires_manual_review():
    verified = authorize()
    values = cache(LATER,"passed")
    group = values["1"]["rows"]["123"]
    group["993"] = dict(group["321"], id="993", checked_at=NOW)
    assert not check(verified, values)["reclaim_until"]
    assert "verified_pass" not in verified


@pytest.mark.parametrize("bad", [{"id":[]}, {"status":{}}, {"remote_at":None}, {"verified_at":LATER+1}])
def test_corrupt_old_receipt_does_not_abort_other_torrents(bad):
    record = authorize()
    record["verified_pass"].update(bad)
    values = cache(LATER, rows=cache(NOW, "passed")["1"]["rows"])
    assert not check(record,values)["reclaim_until"]
    assert "verified_pass" not in record
