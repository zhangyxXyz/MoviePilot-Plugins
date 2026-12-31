"""离线验证同一个种子在三个下载器中的不同策略和授权生命周期。"""

from copy import deepcopy
from types import SimpleNamespace

import pytest
import app.plugins.hitandrun as hr
from app.plugins.hitandrun import engine
from app.plugins.hitandrun.policy import Config, ScanTask, SiteRule
from . import test_online as personal


HASH = "a" * 40
NOW = personal.NOW
ADDED = NOW - 5000
KEY = "Flow:" + HASH


def config():
    return Config(
        started_at=ADDED - 1,
        sites=[SiteRule(site_id=s, detection="none", seed_hours=24, trigger="completed",
                        deadline_hours=24, remind_hours=24, apply_tags=True) for s in (1, 2)],
        tasks=[ScanTask(id=name, name=name, downloader=name, extra_tags=["辅种"],
                        exempt_site_ids=[2] if name == "Flow" else [], reclaim_exempt=name == "Flow")
               for name in ("Flow", "BitX", "TransmissionX")],
    )


@pytest.fixture
def system(monkeypatch):
    cfg = config()
    rows = {t.downloader: dict(personal.ROW, added_at=ADDED, name="test", site_ids=[2],
                               tags=["辅种", "已整理"]) for t in cfg.tasks}
    db = {}

    class Gateway:
        sites = {1: {"is_active": True}, 2: {"is_active": True}}

        def __init__(self, sites):
            self.policies = {s.site_id: s for s in sites}

        def snapshot(self, name, h=None):
            return [deepcopy(rows[name])]

        def hr_tags(self, name, h, add=(), remove=(), added_at=None, expected_tags=None):
            row = rows[name]
            assert h == row["hash"] and added_at == row["added_at"]
            assert set(row["tags"]) == expected_tags
            row["tags"] = sorted((expected_tags | set(add)) - set(remove))

    monkeypatch.setattr(hr, "Gateway", Gateway)
    monkeypatch.setattr(hr, "time", SimpleNamespace(time=lambda: NOW))
    plugin = hr.HitAndRun()
    plugin._config = cfg
    plugin.get_data = lambda k: deepcopy(db.get(k))
    plugin.save_data = lambda k, value: db.update({k: deepcopy(value)})
    return plugin, rows, db


def test_exemption_is_scoped_and_not_inherited(system):
    p, rows, db = system
    p.run()
    assert not p._last["failed"]
    flow = p.assessment("Flow", HASH, ADDED, [2])
    assert flow["exempt"] and flow["can_reclaim"] and flow["can_transfer"]
    assert not flow["can_pause"]
    assert not p.assessment("Flow", HASH, ADDED)["can_reclaim"]
    assert not p.inherit_assessment("Flow", "TransmissionX", HASH, ADDED, ADDED)
    for client in ["BitX", "TransmissionX"]:
        other = p.assessment(client, HASH, ADDED, [2])
        assert other["fresh"] and not other["exempt"]
        assert not other["can_transfer"] and not other["can_reclaim"]
        assert db["records"][client + ":" + HASH]["details"][0]["local_wait"]
        assert "H&R待核验" in rows[client]["tags"]
    assert not db["records"]["TransmissionX:" + HASH].get("inherited")


@pytest.mark.parametrize("old_tag", ["H&R", "H&R待核验"])
def test_preview_preserves_labels_and_apply_removes_only_assistant_labels(system, old_tag):
    p, rows, db = system
    rows["Flow"]["tags"].append(old_tag)
    db["records"] = {KEY: dict(downloader="Flow", hash=HASH, added_at=ADDED, owned=[old_tag],
                               state="unknown", site_ids=[2])}
    p.run(task_id="Flow", preview=True)
    assert old_tag in rows["Flow"]["tags"]
    assert not p.assessment("Flow", HASH, ADDED, [2])["can_reclaim"]
    p.run(task_id="Flow")
    assert set(rows["Flow"]["tags"]) == {"已整理", "辅种"}
    assert db["records"][KEY]["owned"] == []
    assert db["records"][KEY]["details"][0]["exempt"]
    assert p.assessment("Flow", HASH, ADDED, [2])["can_reclaim"]
    p.run(task_id="Flow")
    assert p._last["changed"] == p._last["failed"] == 0


@pytest.mark.parametrize("tag", ["保留", "勿删", "勿转移", "勿暂停", "H&R", "H&R待核验"])
def test_manual_protection_stays_in_force(system, tag):
    p, rows, db = system
    rows["Flow"]["tags"].append(tag)
    p.run(task_id="Flow")
    result = p.assessment("Flow", HASH, ADDED, [2])
    assert result["fresh"] and not result["exempt"] and not result["can_reclaim"]
    assert tag in rows["Flow"]["tags"] and tag not in db["records"][KEY]["owned"]


@pytest.mark.parametrize("changes", [dict(site_ids=[1, 2]), dict(site_ids=[1]),
                                     dict(sites_complete=False), dict(site_ids=[])])
def test_only_the_unambiguous_selected_site_qualifies(system, changes):
    p, rows, db = system
    rows["Flow"].update(changes)
    p.run(task_id="Flow")
    result = p.assessment("Flow", HASH, ADDED, rows["Flow"]["site_ids"])
    assert not db["records"][KEY]["exempt"] and not result["can_reclaim"]


@pytest.mark.parametrize("status", ["pending", "failed"])
def test_prior_restriction_and_live_personal_record_take_priority(system, status):
    p, rows, db = system
    db["records"] = {KEY: dict(downloader="Flow", hash=HASH, added_at=ADDED,
                               restrictions={"2": {"status": status, "id": "321"}})}
    p.run(task_id="Flow")
    check = p.assessment("Flow", HASH, ADDED, [2])
    assert check["state"] == "protected" and not check["exempt"] and not check["can_reclaim"]

    task = personal.TASK.model_copy(update={"exempt_site_ids": [1]})
    record = dict(personal.RECORD, downloader=task.downloader)
    result = engine.plan(personal.ROW, task, personal.CFG, record, personal.GATEWAY,
                         personal.cache(status), NOW)
    assert result["state"] == "protected" and not result["exempt"] and not result["reclaim_until"]


def test_readd_cannot_remove_old_tag_or_use_old_grant(system):
    p, rows, db = system
    p.run(task_id="Flow")
    assert p.assessment("Flow", HASH, ADDED, [2])["can_reclaim"]
    for h, when, sites in [(HASH, ADDED + 200, [2]), ("b" * 40, ADDED, [2]), (HASH, ADDED, [1])]:
        assert not p.assessment("Flow", h, when, sites)["can_reclaim"]
    db["records"][KEY]["owned"] = ["H&R"]
    rows["Flow"].update(added_at=ADDED + 200, tags=["辅种", "H&R"])
    p.run(task_id="Flow")
    assert "H&R" in rows["Flow"]["tags"]
    assert not p.assessment("Flow", HASH, ADDED, [2])["can_reclaim"]
    assert not p.assessment("Flow", HASH, ADDED + 200, [2])["exempt"]


def test_expiry_and_config_revocation_invalidate_grant(system, monkeypatch):
    p, rows, db = system
    p.run(task_id="Flow")
    assert p.assessment("Flow", HASH, ADDED, [2])["can_reclaim"]
    p._fresh[KEY]["until"] = NOW
    assert not p.assessment("Flow", HASH, ADDED, [2])["exempt"]
    p.run(task_id="Flow")
    updated = config()
    updated.tasks[0].exempt_site_ids.clear()
    monkeypatch.setattr("app.sdk.scheduler.update_plugin_job", lambda *_: None)
    monkeypatch.setattr(p, "update_config", lambda *_: None)
    p.save_settings(updated)
    assert not p.assessment("Flow", HASH, ADDED, [2])["can_reclaim"]
    p.run(task_id="Flow")
    assert not db["records"][KEY]["exempt"]
    assert "H&R待核验" in rows["Flow"]["tags"]


def test_only_active_future_deadlines_are_urgent(system):
    p, rows, db = system
    rows["BitX"]["seed_seconds"] = 24 * 3600
    p.run()
    for key, state in [(KEY, "clear"), ("BitX:" + HASH, "released")]:
        detail = db["records"][key]["details"][0]
        assert detail["state"] == state and not detail.get("urgent")
    assert db["records"]["TransmissionX:" + HASH]["details"][0]["urgent"]
    rows["TransmissionX"].update(added_at=NOW - 100000, completed_at=NOW - 90000)
    p.run(task_id="TransmissionX")
    assert not db["records"]["TransmissionX:" + HASH]["details"][0].get("urgent")


@pytest.mark.parametrize("ids", [[3], [1], [True], ["2"], [0]])
def test_only_configured_and_scoped_site_ids_are_accepted(ids):
    cfg = config().model_dump()
    cfg["tasks"][0].update(site_ids=[2], exempt_site_ids=ids)
    with pytest.raises(ValueError):
        Config.model_validate(cfg)


def test_failed_tag_removal_cannot_grant_reclamation(system, monkeypatch):
    p, rows, db = system
    rows["Flow"]["tags"].append("H&R")
    db["records"] = {KEY: dict(downloader="Flow", hash=HASH, added_at=ADDED, owned=["H&R"])}

    def failed_write(*args, **kwargs):
        raise RuntimeError("unconfirmed")

    monkeypatch.setattr(hr.Gateway, "hr_tags", failed_write)
    p.run(task_id="Flow")
    assert db["records"][KEY]["error"]
    assert "H&R" in rows["Flow"]["tags"]
    check = p.assessment("Flow", HASH, ADDED, [2])
    assert not check["can_reclaim"] and not check["can_transfer"]


def test_incomplete_seed_does_not_gain_destructive_permissions(system):
    p, rows, _ = system
    rows["Flow"].update(completed=False, completed_at=None, never_completed=True)
    p.run(task_id="Flow")
    check = p.assessment("Flow", HASH, ADDED, [2])
    assert check["fresh"]
    assert not check["can_transfer"] and not check["can_pause"] and not check["can_reclaim"]


def test_no_write_mode_or_stopped_task_cannot_reclaim(system):
    p, rows, db = system
    p._config.sites[1].apply_tags = False
    p.run(task_id="Flow")
    assert not p.assessment("Flow", HASH, ADDED, [2])["can_reclaim"]
    p._config.sites[1].apply_tags = True
    p.run(task_id="Flow")
    assert p.assessment("Flow", HASH, ADDED, [2])["can_reclaim"]
    p._stop.set()
    assert not p.assessment("Flow", HASH, ADDED, [2])["can_reclaim"]


@pytest.mark.parametrize("failure", [dict(login=True), dict(negative_checked={}),
                                     dict(error="超时"), dict(binding="different")])
def test_online_exemption_requires_current_personal_evidence(failure):
    task = personal.TASK.model_copy(update={"exempt_site_ids": [1]})
    record = dict(personal.RECORD, downloader=task.downloader)
    result = engine.plan(personal.ROW, task, personal.CFG, record, personal.GATEWAY,
                         personal.cache(None, **failure), NOW)
    assert not result["exempt"] and not result["reclaim_until"]


def test_exemption_does_not_extend_online_observations():
    task = personal.TASK.model_copy(update={"exempt_site_ids": [1]})
    entry = dict(personal.RECORD, downloader=task.downloader)
    checks = personal.cache(None, negative_checked={"pending": NOW - 1780, "failed": NOW - 10})
    result = engine.plan(personal.ROW, task, personal.CFG, entry, personal.GATEWAY, checks, NOW)
    assert result["exempt"] and engine.fresh(result, personal.CFG, NOW) == NOW + 20
    later = dict(personal.ROW, completed_at=NOW - 5)
    assert not engine.plan(later, task, personal.CFG, entry, personal.GATEWAY, checks, NOW)["exempt"]


def test_exemption_on_all_clients_does_not_grant_archive_cleanup(system):
    p, rows, db = system
    for task in p._config.tasks:
        task.exempt_site_ids = [2]
    p.run()
    for client in rows:
        result = p.assessment(client, HASH, ADDED, [2])
        assert result["exempt"] and result["can_transfer"] and not result["can_pause"]
        assert result["can_reclaim"] is (client == "Flow")
        assert not db["records"][client + ":" + HASH]["reclaim_until"]
    # 目标刚添加还未扫描时也能交接，目标无需继承源的任何授权。
    db["records"].pop("TransmissionX:" + HASH)
    p._fresh.pop("TransmissionX:" + HASH)
    rows["TransmissionX"]["added_at"] += 1
    before = deepcopy(db)
    assert p.inherit_assessment("BitX", "TransmissionX", HASH, ADDED, ADDED + 1)
    assert db == before
    assert not p.assessment("TransmissionX", HASH, ADDED + 1, [2])["can_reclaim"]


@pytest.mark.parametrize("failure", ["site", "manual", "pending", "disabled", "stale", "incomplete"])
def test_exempt_handoff_rechecks_target(system, failure):
    p, rows, db = system
    target = p._config.tasks[2]
    target.exempt_site_ids = [2]
    p.run()
    row = rows["TransmissionX"]
    if failure == "site":
        row["site_ids"] = [1]
    if failure == "manual":
        row["tags"].append("勿转移")
    if failure == "pending":
        db["records"]["TransmissionX:" + HASH]["restrictions"] = {"2": {"status": "pending"}}
    if failure == "disabled":
        target.enabled = False
    if failure == "stale":
        row["added_at"] += 1
    if failure == "incomplete":
        row["completed"] = False
    assert not p.inherit_assessment("Flow", "TransmissionX", HASH, ADDED, ADDED)


def test_reclaim_permission_is_an_explicit_opt_in():
    cfg = config().model_dump()
    cfg["tasks"][0].pop("reclaim_exempt")
    assert not Config.model_validate(cfg).tasks[0].reclaim_exempt
    cfg["tasks"][0].update(reclaim_exempt=True, exempt_site_ids=[])
    assert not Config.model_validate(cfg).tasks[0].reclaim_exempt
    cfg["tasks"][0].update(reclaim_exempt="false", exempt_site_ids=[2])
    with pytest.raises(ValueError):
        Config.model_validate(cfg)
