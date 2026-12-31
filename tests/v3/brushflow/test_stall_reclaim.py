"""用实际检查入口走完停滞、三次启动、两轮复核和退出。下载器和站点均为本地模拟。"""
from copy import deepcopy
from collections import UserList
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from pydantic import ValidationError

from app.plugins import brushflow
from app.plugins.brushflow import BrushFlow, stall_reclaim as cleanup
from app.plugins.brushflow.models import BrushFlowSettingsPayload
from app.plugins.brushflow.stall import Watch
from .test_stall import NOW, HASH, flow, trial


@pytest.fixture
def cycle(flow, trial, monkeypatch):
    now = [NOW]
    clock = SimpleNamespace(time=lambda: now[0], sleep=lambda _: None)
    monkeypatch.setattr(brushflow, "time", clock)
    monkeypatch.setattr(cleanup, "time", clock)
    qb = trial.qb
    qb.qbc = qb
    qb.torrents_info = lambda: UserList(deepcopy(list(qb.rows.values())))
    def remove(*, delete_files, torrent_hashes):
        assert not delete_files and torrent_hashes == [HASH]
        qb.calls.append(("remove", HASH))
        del qb.rows[HASH]
    qb.torrents_delete = remove
    trial.row.update(category="", downloaded=40, uploaded=0, upspeed=0, dlspeed=0, num_seeds=0,
                     num_leechs=0, force_start=False, seeding_time=0)
    trial.rec["deleted"] = False
    flow.service_info.name = trial.task.downloader
    # 旧用例独立覆盖退出和文件复核。默认保留期另有完整周期测试。
    flow._global_min_retention_hours = 0
    flow._global_stall_reclaim = True
    flow._global_delete_except_tags = "保留,H&R"
    flow._global_cleanup_roots = ["/flow"]
    flow._global_hr_tags = ""
    store = {}
    flow.get_data = store.get
    flow.save_data = lambda k, v: store.update({k: deepcopy(v)})
    monkeypatch.setattr(flow, "_BrushFlow__evaluate_pre_conditions_for_brush", lambda: (True, ""))
    monkeypatch.setattr(flow, "_BrushFlow__evaluate_size_condition_for_brush", lambda *a, **k: (True, ""))
    monkeypatch.setattr(flow, "_calculate_global_seeding_size", lambda *a: 0)
    monkeypatch.setattr(flow, "_BrushFlow__calculate_seeding_torrents_size", lambda *a: 0)
    proof = {"files": {"test": [0, 1, 40]}}
    monkeypatch.setattr(cleanup, "prove_files", Mock(return_value=proof))
    monkeypatch.setattr(cleanup, "purge_files", Mock(return_value=1))
    verdict = dict(state="clear", can_pause=True, can_reclaim=True, fresh=True, valid_until=NOW + 90000)
    monkeypatch.setattr("app.sdk.plugin.PluginManager", lambda: SimpleNamespace(
        run_plugin_method=lambda plugin, method, *args: [] if method == 'protection_tags' else verdict))
    site = SimpleNamespace(page_url=trial.rec["page_url"], freedate="later",
                           downloadvolumefactor=0, uploadvolumefactor=2)
    monkeypatch.setattr(brushflow, "TorrentsChain", lambda: SimpleNamespace(browse=lambda **_: [site]))
    records = {HASH: trial.rec}
    def check(dt=0, preview=False):
        now[0] += dt
        report = dict(preview=preview)
        flow._check_stalls(trial.task, qb.torrents_info(), records, report)
        assert "状态待核验" not in str(report), report
        return report
    def exhaust():
        check()
        check(1800)
        for i in range(3):
            check(7200)
            assert trial.rec["flow_hold"]["reason"] == "重试中"
            check(30)
            check(1800)
        assert trial.rec["flow_hold"]["exhausted"]
        assert qb.calls.count(("start", HASH)) == 3
        assert not flow._watch.review
    return SimpleNamespace(check=check, store=store, exhaust=exhaust, answer=verdict, proof=proof)


def test_three_retries_proof_survives_checks_but_preview_and_restart_cannot_delete(flow, trial, cycle):
    cycle.exhaust()
    cycle.check(300, preview=True)
    assert not flow._watch.review
    cycle.check(300)
    cycle.check(20)
    assert flow._watch.review and HASH in trial.qb.rows
    flow._watch = Watch()
    cycle.check(300)
    assert len(flow._watch.review) == 1
    assert cycle.check(300)["deleted_count"] == 1
    assert not trial.qb.rows and trial.rec["deleted"] and cycle.store["stall_last"]["files"] == 1
    assert not cycle.store["stall_pending"]
    cleanup.purge_files.assert_called_once()


@pytest.mark.parametrize("update", [
    dict(state="unknown"),dict(state="protected"),dict(fresh=False),dict(valid_until=NOW),
    dict(can_pause=False),dict(can_reclaim=False)])
def test_cannot_use_pause_or_local_status_as_personal_clearance(flow, trial, cycle, update):
    cycle.exhaust()
    cycle.check(300)
    cycle.answer.update(update)
    cycle.check(300)
    assert not flow._watch.review and trial.qb.rows
    cleanup.purge_files.assert_not_called()


@pytest.mark.parametrize("update", [
    dict(tags="刷流,已整理,站点一,辅种,刷流异常"),dict(tags="刷流,已整理,站点一,H&R,刷流异常"),
    dict(tags="刷流,已整理,站点一,刷流异常,手动保留"),dict(state="downloading"),
    dict(state="stoppedUP", progress=1),dict(seeding_time=1),dict(force_start=True),
    dict(category="other"),dict(added_on=NOW),dict(completed=45),dict(downloaded=41),
    dict(upspeed=300),dict(num_leechs=1),dict(num_seeds=1),dict(completion_on=NOW)])
def test_revalidation_protects_changes(flow, trial, cycle, update):
    cycle.exhaust()
    cycle.check(300)
    trial.row.update(update)
    cycle.check(300)
    assert trial.qb.rows and not flow._watch.review
    cleanup.purge_files.assert_not_called()


def test_shared_conflict_cancels_observation(flow, trial, cycle):
    cycle.exhaust()
    cycle.check(300)
    cleanup.prove_files.side_effect = ValueError("shared")
    cycle.check(300)
    assert not flow._watch.review and trial.qb.rows


def test_progress_after_retry_restarts_observation(trial, cycle):
    cycle.check()
    cycle.check(1800)
    cycle.check(7200)
    trial.row["downloaded"] += 1
    cycle.check(50)
    assert not trial.rec.get("flow_hold")
    cycle.check(1800)
    assert trial.rec["flow_hold"]["attempts"] == 0


def test_no_new_request_after_ambiguous_reply(trial, cycle):
    cycle.exhaust()
    cycle.check(300)
    trial.qb.torrents_delete = Mock(side_effect=TimeoutError())
    cycle.check(300)
    cycle.check(300)
    assert cycle.store["stall_pending"]
    trial.qb.torrents_delete.assert_called_once()
    cleanup.purge_files.assert_not_called()


def test_racing_new_owner_protects_files(trial, cycle):
    cycle.exhaust()
    cycle.check(300)
    cleanup.purge_files.side_effect = ValueError("shared")
    cycle.check(300)
    assert cycle.store["stall_last"]["state"] == "files_held"
    assert trial.rec["deleted"]


def test_reclaim_disabled_by_default():
    assert BrushFlowSettingsPayload().global_stall_reclaim is False
    base=dict(global_stall_pause=True, global_stall_resume=True, global_stall_reclaim=True,
              global_cleanup_roots=["/flow"])
    assert BrushFlowSettingsPayload(**base).global_cleanup_mode == "preview"
    for override in (dict(global_retry_limit=0),dict(global_stall_resume=False),
                     dict(global_cleanup_roots=[]),dict(global_cleanup_roots=["/"]),dict(global_stall_reclaim="true")):
        with pytest.raises(ValidationError):
            BrushFlowSettingsPayload(**{**base,**override})


def test_cutoff_can_protect_a_previously_exhausted_task(flow, trial, cycle):
    cycle.exhaust()
    cycle.check(300)
    flow._global_stall_after = "2029-01-01T00:00:00+08:00"
    cycle.check(300)
    assert not flow._watch.review and trial.qb.rows


def test_new_download_bytes_before_stop_cancel_it(trial, cycle):
    cycle.check()
    trial.qb.before_read = lambda q: trial.row.update(downloaded=41)
    cycle.check(1800)
    assert not trial.qb.calls


def test_retry_when_newer_torrents_pushed_it_off_first_page(trial, cycle, monkeypatch):
    trial.rec["title"] = "Test Movie"
    cycle.check()
    cycle.check(1800)
    source = SimpleNamespace(page_url=trial.rec["page_url"], freedate="later",
                            downloadvolumefactor=0, uploadvolumefactor=2)
    browse = Mock(side_effect=[[], [source]])
    monkeypatch.setattr(brushflow, "TorrentsChain", lambda: SimpleNamespace(browse=browse))
    cycle.check(7200)
    assert browse.call_count == 2 and browse.call_args.kwargs["keyword"] == "Test Movie"
    assert trial.qb.calls.count(("start", HASH)) == 1


def test_missing_source_id_can_use_active_unique_owner(flow, trial, monkeypatch):
    r = trial.rec
    r.update(flow_added_at=trial.row['added_on'],deleted=False)
    monkeypatch.setattr(flow, "_get_task_data", lambda task_id,*_: {HASH:r} if task_id=="site1" else {})
    assert flow.source_pages("qb",[HASH])[HASH]["url"]==r["page_url"]
    assert not flow.source_pages("other",[HASH])
    r["deleted"] = True
    assert not flow.source_pages("qb",[HASH])
    r.update(deleted=False,flow_added_at=NOW)
    assert not flow.source_pages("qb",[HASH])


@pytest.mark.parametrize("invalid", [-1, True, "0", 0.5, 87601, None])
def test_minimum_retention_is_strict(invalid):
    with pytest.raises(ValidationError):
        BrushFlowSettingsPayload(global_min_retention_hours=invalid)


def test_stalled_download_held_two_days_before_independent_reviews(flow, trial, cycle):
    flow._global_min_retention_hours = BrushFlowSettingsPayload().global_min_retention_hours
    assert flow._global_min_retention_hours == 48
    cycle.exhaust()
    assert "最低保留期" in cycle.check(300)["stall_alerts"][HASH]
    assert trial.qb.rows and not flow._watch.review
    cleanup.prove_files.assert_not_called()
    cycle.answer.update(valid_until=NOW + 400000)
    cycle.check(48*3600)
    assert flow._watch.review and trial.qb.rows
    flow._global_min_retention_hours = 72
    assert "最低保留期" in cycle.check(120)["stall_alerts"][HASH]
    assert not flow._watch.review
    cycle.check(24*3600)
    assert flow._watch.review and trial.qb.rows
    assert cycle.check(120)["deleted_count"] == 1
    cleanup.purge_files.assert_called_once()
