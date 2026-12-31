"""同账号已通过与单任务的暂停、回收、转移是不同权限。"""
from types import SimpleNamespace
import pytest
import app.plugins.hitandrun as hr
from .test_online import RULE, SITE, TASK, NOW, ROW
from .test_reseed import DETAIL, K


@pytest.fixture
def pair(monkeypatch):
    monkeypatch.setattr(hr.duplicate.time, "time", lambda: NOW)
    plugin = hr.HitAndRun()
    plugin._config = hr.Config(sites=[RULE], tasks=[TASK, TASK.model_copy(update=dict(downloader="TR", id="b"))])
    site = dict(SITE, is_active=True)
    src = dict(ROW, downloaded=0, tags=["辅种", "H&R"], announce_identity="passkey1", total_size=10)
    dst = dict(src, added_at=NOW-90000, completed_at=NOW-80000, tags=["H&R"])
    gw = SimpleNamespace(policies={1: RULE}, sites={1: site},
                         service=lambda name: SimpleNamespace(type="transmission" if name=="TR" else "qbittorrent"),
                         snapshot=lambda name, key: [src if name=="QB" else dst])
    monkeypatch.setattr(hr, "Gateway", lambda rules: gw)
    item = dict(id="123", torrent_id="111", completed_at=NOW-90500, checked_at=NOW-80, status="passed")
    cache = dict(binding=hr.online.fingerprint(RULE,site), account_id="777", adapter="carpt",
                 tested=True, categories=["pending","failed","passed","pardoned"], cursor=["pending",0],
                 completed_round=NOW-50, negative_checked={"pending":NOW-61,"failed":NOW-60},
                 rows={"111":{"123":item}})
    records = {n+":"+K: dict(downloader=n, hash=K, site_ids=[1], added_at=r["added_at"], owned=o)
               for n,r,o in (("QB",src,["H&R"]),("TR",dst,[]))}
    data = dict(site_checks={"1":cache}, records=records)
    monkeypatch.setattr(plugin,"get_data",data.get)
    monkeypatch.setattr(plugin,"save_data",data.__setitem__)
    params = dict(source="QB",archive="TR",hash=K,site_id=1,source_added=src["added_at"],
                  archive_added=dst["added_at"],torrent_id="111",detail=DETAIL,bind=True)
    def ask():
        return plugin.duplicate_exit("QB","TR",K,params["source_added"],params["archive_added"],1)
    return SimpleNamespace(**locals())


def test_scope_no_ownership_change(pair):
    p=pair
    assert not p.ask()["allowed"]
    verdict=p.plugin.verify_duplicate(p.params)["data"]
    assert verdict["allowed"] and verdict["owned"]==["H&R"] and p.ask()==verdict
    assert verdict["valid_until"]>NOW and "can_transfer" not in verdict
    assert not p.plugin._fresh and p.dst["tags"]==["H&R"] and p.src["tags"]==["辅种","H&R"]
    assert p.records["TR:"+K]["owned"]==[] and DETAIL not in str(p.data)
    assert not p.plugin.assessment("QB",K,p.src["added_at"],[1])["can_transfer"]


def test_known_event_id_and_historical_transfer(pair):
    p=pair
    p.records["TR:"+K]["torrent_ids"]={"1":"111"}
    p.records["QB:"+K]["owned"]=[]
    p.src["tags"]=["PT","MP退源1/123"]
    assert p.ask()["allowed"] and p.ask()["owned"]==[]


@pytest.mark.parametrize("fault",["pending","failed","absent","multiple","expired","stale_negative","newer",
    "account","cookie","login","partial","mismatch","wrong_key","fresh_event","restriction","readded","keep",
    "manual","downloaded","missing","incomplete","other_site","tracker","size","stopped","new_id","label_change","pending_archive","late_copy"])
def test_refuse_when_proof_or_tasks_change(pair,fault):
    p=pair
    assert p.plugin.verify_duplicate(p.params)["data"]["allowed"]
    if fault in ("pending","failed"):p.item["status"]=fault
    if fault=="absent":p.cache["rows"].clear()
    if fault=="multiple":p.cache["rows"]["111"]["124"]=dict(p.item,id="124",status="pending")
    if fault=="expired":p.item["checked_at"]=NOW-90000
    if fault=="stale_negative":p.cache["negative_checked"]["pending"]=NOW-90000
    if fault=="newer":p.item["checked_at"]=NOW+60
    if fault=="account":p.cache["account_id"]="1122"
    if fault=="cookie":p.site["cookie"]="other"
    if fault=="login":p.cache["login"]=True
    if fault=="partial":p.cache["cursor"]=["passed",1]
    if fault=="mismatch":p.records["TR:"+K]["torrent_ids"]={"1":"222"}
    if fault=="wrong_key":p.src["hash"]="b"*40
    if fault=="fresh_event":p.data["events"]={"QB:"+K:{"at":NOW}}
    if fault=="restriction":p.records["TR:"+K]["restrictions"]={"1":1}
    if fault=="readded":p.src["added_at"]+=2
    if fault=="keep":p.dst["tags"].append("保留")
    if fault=="manual":p.records["QB:"+K]["owned"]=[]
    if fault=="downloaded":p.src["downloaded"]=1
    if fault=="missing":p.src["downloaded"]=None
    if fault=="incomplete":p.dst["completed"]=False
    if fault=="other_site":p.dst["site_ids"]=[2]
    if fault=="tracker":p.dst["announce_identity"]="passkey2"
    if fault=="size":p.src["total_size"]+=1
    if fault=="stopped":p.plugin._stop.set()
    if fault=="pending_archive":p.dst["tags"].append("H&R待核验")
    if fault=="late_copy":p.src["completed_at"]=NOW-5
    if fault=="new_id":p.item["id"]="555"
    if fault=="label_change":p.src["tags"].append("H&R待核验")
    assert not p.ask()["allowed"]


@pytest.mark.parametrize("before,after",[(K,"b"*40),("777","223"),("111","345")])
def test_refuse_wrong_site_evidence(pair,before,after):
    p=pair
    p.params["detail"]=DETAIL.replace(before,after)
    assert not p.plugin.verify_duplicate(p.params)["data"]["allowed"]
    assert "duplicate_bindings" not in p.data
