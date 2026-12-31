"""只连内存 qB，覆盖进度、跨站名额及写入前后的变化。"""

import ast
from copy import deepcopy
from datetime import datetime, timezone
import inspect
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.plugins import brushflow
from app.plugins.brushflow import BrushFlow, STALL_DEFAULTS, guarded_cleanup
from app.plugins.brushflow.stall import Watch, tags
from app.plugins.brushflow.models import BrushFlowSettingsPayload
from .test_tags import _make_plugin, _make_task

NOW = 1_800_000_000
HASH = "a" * 40


def seed(h=HASH, label="站点一", **overrides):
    fields = dict(
        hash=h,
        added_on=NOW - 20_000,
        state="stalledDL",
        completed=40,
        progress=0.4,
        amount_left=60,
        completion_on=-1,
        tags=f"已整理, 刷流, {label}",
    )
    return {**fields, **overrides}


def owned(**overrides):
    fields = dict(
        task_id="site1",
        site=1,
        time=NOW - 20_000,
        page_url="https://example.test/details.php?id=3",
        downloadvolumefactor=0,
        size=100,
        freedate="later",
        hr_verified=True,
        hit_and_run=False,
    )
    return {**fields, **overrides}


class QB:
    def __init__(self, *rows):
        self.rows = {row["hash"]: row for row in rows}
        self.calls = []
        self.pause_effect = True
        self.mark_effect = True
        self.before_read = None
        self.available = True

    def get_torrents(self, ids=None):
        if self.before_read:
            callback, self.before_read = self.before_read, None
            callback(self)
        if not self.available:
            return [], True
        return [deepcopy(r) for h, r in self.rows.items() if ids is None or h in ids], False

    def stop_torrents(self, ids):
        (h,) = ids
        self.calls.append(("pause", h))
        if self.pause_effect:
            self.rows[h]["state"] = "stoppedDL"
        return True

    def start_torrents(self, ids):
        (h,) = ids
        self.calls.append(("start", h))
        self.rows[h]["state"] = "downloading"
        return True

    def set_torrents_tag(self, ids, tags):
        (h,) = ids
        self.calls.append(("mark", h))
        if self.mark_effect:
            self.rows[h]["tags"] += "," + tags[0]
        return True

    def remove_torrents_tag(self, ids, tag):
        (h,) = ids
        self.calls.append(("clear", h))
        self.rows[h]["tags"] = ",".join(sorted(tags(self.rows[h]) - {tag}))
        return True


@pytest.fixture
def trial():
    row = seed()
    qb = QB(row)
    task = _make_task({"id": "site1", "site_id": 1, "allow_stall_pause": True, "tag": "站点一"})
    cfg = BrushFlowSettingsPayload(global_stall_pause=True, global_stall_resume=True)
    state = SimpleNamespace(row=row, qb=qb, task=task, cfg=cfg, rec=owned(), watch=Watch())

    def run(elapsed=0, allowed=True, space=True, free=True, expiry=NOW + 50000):
        return state.watch.evaluate(
            deepcopy(row),
            state.rec,
            task,
            cfg,
            NOW + elapsed,
            expiry,
            qb,
            lambda _: allowed,
            lambda: space,
            lambda _: free,
        )

    state.run = run
    return state


@pytest.mark.parametrize(
    "status",
    ["queuedDL", "checkingDL", "moving", "pausedDL", "stoppedDL", "stalledUP", "uploading", "forcedDL"],
)
def test_queue_verification_manual_pause_and_seeding_untouched(trial, status):
    trial.row.update(state=status)
    trial.run(expiry=NOW - 1)
    trial.run(4000)
    assert not trial.qb.calls


@pytest.mark.parametrize(
    "fields",
    [
        {"amount_left": 0},
        {"completion_on": NOW},
        {"completed": None},
        {"progress": float("nan")},
        {"progress": 1},
        {"added_on": NOW},
        {"tags": "站点一"},
        {"tags": "刷流, 站点一, 勿删"},
        {"tags": "刷流, 站点一, 辅种"},
        {"tags": "刷流, 站点一, MP转移1/abc"},
    ],
)
def test_incomplete_data_or_held_tasks_cannot_be_stopped(trial, fields):
    trial.row.update(fields)
    trial.run(expiry=NOW - 1)
    assert not trial.qb.calls


@pytest.mark.parametrize(
    "fields", [{"site": 3}, {"task_id": None}, {"page_url": None}, {"deleted": True}, {"time": None}]
)
def test_no_takeover_from_new_or_foreign_tasks(trial, fields):
    trial.rec.update(fields)
    trial.run(expiry=NOW - 1)
    assert not trial.qb.calls


def test_progress_resets_observation_and_restart_clears_timer(trial):
    trial.run()
    trial.row.update(completed=41)
    trial.run(1799)
    trial.run(1801)
    trial.watch = Watch()
    trial.run(3800)
    trial.run(5599)
    assert not trial.qb.calls
    assert "已确认暂停" in trial.run(5600)
    assert "刷流停滞" in tags(trial.row)


def test_expired_is_urgent_but_never_implicitly_allowed(trial):
    trial.cfg.global_stall_pause = False
    assert "仅提醒" in trial.run(expiry=NOW)
    trial.cfg.global_stall_pause = True
    assert "考核" in trial.run(expiry=NOW, allowed=False)
    assert not trial.qb.calls
    assert "已确认暂停" in trial.run(expiry=NOW)
    assert "刷流过期" in tags(trial.row)
    trial.run(9000)
    assert ("start", HASH) not in trial.qb.calls


def test_no_pause_ownership_without_confirmed_stop_and_mark(trial):
    trial.qb.pause_effect = False
    assert "待核实" in trial.run(expiry=NOW)
    assert "flow_hold" not in trial.rec
    trial.run(300, expiry=NOW)
    assert trial.qb.calls == [("pause", HASH)]
    assert "flow_pause_pending" not in trial.rec


def test_missing_tag_does_not_grant_ownership(trial):
    trial.qb.mark_effect = False
    assert "标记未确认" in trial.run(expiry=NOW)
    trial.run(300, expiry=NOW)
    assert "flow_hold" not in trial.rec
    assert trial.qb.calls == [("pause", HASH), ("mark", HASH)]


def test_raced_progress_or_task_identity_change_prevents_pause(trial):
    trial.qb.before_read = lambda qb: qb.rows[HASH].update(completed=41)
    assert "状态变化" in trial.run(expiry=NOW)
    assert not trial.qb.calls


def test_retry_after_reboot_waits_two_hours_and_checks_all_gates(trial):
    trial.run()
    trial.run(1800)
    trial.watch = Watch()
    trial.run(8999)
    trial.run(9000, space=False)
    trial.run(9001, free=False)
    trial.run(9002, allowed=False)
    trial.run(9003, expiry=None)
    assert trial.rec["flow_hold"]["attempts"] == 0
    assert "启动重试" in trial.run(9004)
    assert trial.rec["flow_hold"]["attempts"] == 1
    assert "刷流停滞" not in tags(trial.row)
    assert trial.qb.calls.count(("start", HASH)) == 1


def test_removing_marker_permanently_revokes_retries(trial):
    trial.run()
    trial.run(1800)
    trial.row["tags"] = "刷流,站点一"
    trial.run(9000)
    trial.row["tags"] += ",刷流停滞"
    trial.run(11000)
    assert trial.rec["flow_hold"]["reason"] == "人工接管"
    assert ("start", HASH) not in trial.qb.calls


def test_retry_cap_and_expiry_while_stopped(trial):
    trial.cfg.global_retry_limit = 1
    trial.run()
    trial.run(1800)
    trial.run(9000)
    trial.run(9001)
    trial.run(10801)
    assert "刷流异常" in tags(trial.row)
    trial.run(21000)
    assert trial.qb.calls.count(("start", HASH)) == 1


def test_free_window_ends_while_stopped(trial):
    trial.run()
    trial.run(1800)
    trial.run(9000, expiry=NOW + 8500)
    assert "刷流过期" in tags(trial.row)
    assert "刷流停滞" not in tags(trial.row)
    assert ("start", HASH) not in trial.qb.calls


@pytest.fixture
def flow(monkeypatch, trial):
    other = _make_task({"id": "site2", "site_id": 2, "allow_stall_pause": True, "tag": "站点二"})
    p = _make_plugin(trial.task)
    p._task_configs[other.id] = other
    p._watch = trial.watch
    p._enabled = True
    p._global_maxdlcount = 3
    p._global_hr_guard_enabled = False
    for key in STALL_DEFAULTS:
        setattr(p, "_" + key, getattr(trial.cfg, key))
    service = SimpleNamespace(type="qbittorrent", instance=trial.qb)
    helper = SimpleNamespace(get_service=lambda **_: service, is_downloader=lambda *a, **k: True)
    monkeypatch.setattr(brushflow, "DownloaderHelper", lambda: helper)
    monkeypatch.setattr(BrushFlow, "service_info", property(lambda self: service))
    monkeypatch.setattr(p, "_get_task_data", lambda *args: {})
    monkeypatch.setattr(
        p,
        "_promotion_expiry_at",
        lambda date, offset: datetime.fromtimestamp(
            NOW + 50000 if date == "later" else NOW - 1, timezone.utc
        ),
    )
    monkeypatch.setattr(brushflow, "time", SimpleNamespace(time=lambda: NOW))
    monkeypatch.setattr(
        brushflow, "SiteOper", lambda: SimpleNamespace(get=lambda _: SimpleNamespace(domain="example.test"))
    )
    monkeypatch.setattr(p, "_evaluate_site_ratio_control", lambda *args, **kwargs: (True, None, {}))
    monkeypatch.setattr(
        "app.sdk.plugin.PluginManager",
        lambda: SimpleNamespace(run_plugin_method=lambda *args: dict(can_pause=True)),
    )
    return p


def test_two_sites_share_three_slots_released_only_after_stop_readback(flow, trial):
    count = flow._BrushFlow__get_global_downloading_count
    qb = trial.qb
    qb.rows["b"] = seed("b", state="queuedDL")
    qb.rows["c"] = seed("c", "站点二")
    qb.rows["d"] = seed("d", state="stoppedDL")
    assert count() == 3
    qb.pause_effect = False
    trial.run(expiry=NOW)
    assert count() == 3
    qb.pause_effect = True
    # 下载器本轮才显示任务已经暂停。复核时不重复发出暂停。
    trial.row.update(state="stoppedDL")
    trial.run(300, expiry=NOW)
    assert qb.calls.count(("pause", HASH)) == 1
    assert count() == 2
    flow._watch.reserve("qb", "e", "站点二", NOW)
    assert count() == 3
    assert not flow._BrushFlow__evaluate_pre_conditions_for_brush()[0]
    qb.rows["e"] = seed("e", "站点二")
    assert count() == 3
    qb.available = False
    assert count() > 3


def test_multiple_owners_and_preview_do_not_intervene(flow, trial, monkeypatch):
    trial.rec["freedate"] = "expired"
    records = {HASH: trial.rec}
    flow._check_stalls(trial.task, [trial.row], records, dict(preview=True))
    assert not trial.qb.calls
    monkeypatch.setattr(flow, "_get_task_data", lambda *args: {HASH: owned(task_id="site2", site=2)})
    flow._check_stalls(trial.task, [trial.row], records, {})
    assert not trial.qb.calls


def test_retry_and_new_download_share_last_slot(flow, trial, monkeypatch):
    qb = trial.qb
    qb.rows["b"] = seed("b", state="queuedDL")
    qb.rows["c"] = seed("c", "站点二")
    trial.row.update(state="stoppedDL", tags="刷流, 站点一, 刷流停滞")
    trial.rec["flow_hold"] = dict(
        added=trial.row["added_on"], reason="刷流停滞", time=NOW - 7201, attempts=0
    )
    records = {HASH: trial.rec}
    latest = SimpleNamespace(page_url=trial.rec["page_url"], downloadvolumefactor=0, freedate="later")
    monkeypatch.setattr(brushflow, "TorrentsChain", lambda: SimpleNamespace(browse=lambda **kw: [latest]))
    flow._check_stalls(trial.task, [trial.row], records, {})
    assert trial.rec["flow_hold"]["attempts"] == 1
    assert flow._BrushFlow__get_global_downloading_count() == 3
    assert not flow._BrushFlow__evaluate_pre_conditions_for_brush()[0]


def test_global_cleanup_always_routes_through_guard_and_manual_is_preview(flow, monkeypatch):
    flow._global_proxy_delete = True
    flow._global_delete_size_range = "450-550"
    flow._global_cleanup_mode = "reclaim"
    execute = Mock(return_value=0)
    monkeypatch.setattr(guarded_cleanup, "execute", execute)
    flow._run_global_dynamic_delete(preview=True)
    execute.assert_called_once_with(flow, dry_run=True)
    assert flow._global_cleanup_mode == "reclaim"
    flow._run_global_dynamic_delete()
    assert execute.call_args.args[0] is flow
    calls = [
        n.func.attr
        for n in ast.walk(ast.parse(inspect.getsource(brushflow)))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
    ]
    assert "delete_torrents" not in calls and "torrents_delete" not in calls


@pytest.mark.parametrize("roots", [[], ["/"], ["../../flow"], ["/flow/../library"], ["//server"], [""]])
def test_file_reclaim_requires_explicit_roots(roots):
    with pytest.raises(ValueError):
        BrushFlowSettingsPayload(
            global_proxy_delete=True,
            global_cleanup_mode="reclaim",
            global_cleanup_roots=roots,
            global_delete_size_range="450-550",
        )


def test_cleanup_needs_two_limits_even_without_policies():
    with pytest.raises(ValueError):
        BrushFlowSettingsPayload(global_proxy_delete=True, global_delete_size_range="550")


def test_retry_rechecks_free_after_waiting_for_a_slot(trial):
    trial.run()
    trial.run(1800)
    free = Mock(side_effect=[True, False])
    result = trial.watch.evaluate(
        deepcopy(trial.row),
        trial.rec,
        trial.task,
        trial.cfg,
        NOW + 9000,
        NOW + 10000,
        trial.qb,
        lambda _: True,
        lambda: True,
        free,
    )
    assert "免费状态变化" in result
    assert trial.rec["flow_hold"]["attempts"] == 0
    assert not any(c[0] == "start" for c in trial.qb.calls)


def test_preview_does_not_change_automatic_progress_or_own_alerts(flow, trial):
    watch = trial.watch
    watch.progress[trial.task.id, HASH] = (trial.row["added_on"], 1, NOW - 500)
    watch.alerts[trial.task.id] = {HASH: "上次自动检查"}
    trial.rec["flow_hold"] = dict(added=trial.row["added_on"], reason="刷流停滞", attempts=1)
    before = deepcopy((watch, trial.rec))
    report = dict(preview=True)
    flow._check_stalls(trial.task, [trial.row], {HASH: trial.rec}, report)
    assert report["stall_alerts"][HASH]
    assert before == (watch, trial.rec)
    assert not trial.qb.calls


@pytest.mark.parametrize("added,why", [(NOW - 12, "接管前"), (NOW, "接管前"), (None, "添加时间未知")])
def test_historical_occupied_slot_has_reason_and_no_mutation(trial, added, why):
    trial.cfg.global_stall_after = datetime.fromtimestamp(NOW, timezone.utc).isoformat()
    trial.row.update(added_on=added, tags="刷流, 站点一, H&R")
    result = trial.run(expiry=NOW)
    assert all(x in result for x in (why, "免费期已过", "考核标签", "占用下载位"))
    trial.row.update(state="stoppedDL")
    assert trial.run(expiry=NOW) is None
    assert not trial.qb.calls


def test_global_slot_snapshot_uses_admission_read_and_handles_offline(flow, trial):
    trial.qb.rows["b"] = seed("b", state="queuedDL")
    trial.qb.rows["c"] = seed("c", state="stoppedDL")
    trial.qb.rows["d"] = seed("d", tags="其他")
    flow._watch.reserve("qb", "e", "站点二", NOW)
    check = flow._BrushFlow__evaluate_pre_conditions_for_brush
    allowed, reason = check()
    assert not allowed and "1 个等待下载数据" in reason
    assert flow._watch.slots == dict(at=NOW, used=3, limit=3, stalled=1, reserved=1)
    trial.qb.available = False
    allowed, reason = check()
    assert not allowed and "不可用" in reason
    assert flow._watch.slots == dict(at=NOW, unavailable=True)


@pytest.fixture
def delayed_stop(trial, monkeypatch):
    """模拟暂停成功但任务列表跨轮才更新。"""
    from app.plugins.brushflow import stall

    monkeypatch.setattr(stall.time, "sleep", lambda delay: None)
    original = trial.qb.get_torrents
    old = deepcopy(trial.row)

    def late(ids=None):
        if ("pause", HASH) in trial.qb.calls:
            return [deepcopy(old)], False
        return original(ids)

    trial.run()
    monkeypatch.setattr(trial.qb, "get_torrents", late)
    assert "暂停待核实" in trial.run(1800)
    assert trial.qb.calls == [("pause", HASH)]
    assert "flow_hold" not in trial.rec
    monkeypatch.setattr(trial.qb, "get_torrents", original)
    trial.watch = Watch()
    return trial


def test_delayed_stop_confirm_once_after_reload_and_retry_from_original_time(delayed_stop):
    trial = delayed_stop
    assert "已确认暂停" in trial.run(2100)
    assert trial.rec["flow_hold"]["time"] == NOW + 1800
    assert "flow_pause_pending" not in trial.rec
    assert "等待" in trial.run(8999)
    assert "启动重试" in trial.run(9000)
    assert trial.qb.calls == [("pause", HASH), ("mark", HASH), ("start", HASH), ("clear", HASH)]


@pytest.mark.parametrize("change", [
    dict(added_on=NOW), dict(completed=41), dict(downloaded=15), dict(amount_left=59),
    dict(tags="刷流,站点一,已整理,勿暂停"), dict(state="checkingDL"), dict(state="stoppedUP"),
])
def test_pause_confirmation_never_claims_a_changed_task(delayed_stop, change):
    trial = delayed_stop
    trial.row.update(change)
    trial.run(2100)
    trial.run(9200)
    assert "flow_hold" not in trial.rec and "flow_pause_pending" not in trial.rec
    assert trial.qb.calls == [("pause", HASH)]


@pytest.mark.parametrize("elapsed,allowed", [(2100, False), (9000, True)])
def test_late_confirmation_requires_timely_authorization(delayed_stop, elapsed, allowed):
    trial = delayed_stop
    trial.run(elapsed, allowed=allowed)
    trial.run(9700)
    assert trial.qb.calls == [("pause", HASH)]
    assert "flow_hold" not in trial.rec and "flow_pause_pending" not in trial.rec


def test_stop_without_ack_even_if_now_stopped_is_not_owned(trial, monkeypatch):
    def pause(ids):
        trial.row.update(state="stoppedDL")
        return False

    monkeypatch.setattr(trial.qb, "stop_torrents", pause)
    trial.run()
    assert "未获确认" in trial.run(1800)
    trial.run(2100)
    assert "flow_hold" not in trial.rec and "flow_pause_pending" not in trial.rec
    assert not trial.qb.calls


@pytest.mark.parametrize("remove", [False, True])
def test_late_tag_must_still_exist_and_is_never_reapplied(trial, monkeypatch, remove):
    from app.plugins.brushflow import stall

    monkeypatch.setattr(stall.time, "sleep", lambda delay: None)
    original = trial.qb.get_torrents
    initial_tags = trial.row["tags"]

    def cached(ids=None):
        if ("mark", HASH) in trial.qb.calls:
            return [dict(trial.row, tags=initial_tags)], False
        return original(ids)

    trial.run()
    monkeypatch.setattr(trial.qb, "get_torrents", cached)
    assert "标记未确认" in trial.run(1800)
    assert "flow_hold" not in trial.rec
    monkeypatch.setattr(trial.qb, "get_torrents", original)
    if remove:
        trial.row["tags"] = initial_tags
    trial.run(2100)
    assert trial.qb.calls == [("pause", HASH), ("mark", HASH)]
    assert ("flow_hold" in trial.rec) is not remove
    assert "flow_pause_pending" not in trial.rec


def test_brief_empty_read_and_slow_client_do_not_repeat_write(trial, monkeypatch):
    from app.plugins.brushflow import stall

    monkeypatch.setattr(stall.time, "sleep", lambda delay: None)
    old = deepcopy(trial.row)
    original = trial.qb.get_torrents
    results = iter([([], True), ([], False), ([old], False), ([old], False)])

    def late(ids=None):
        if ("pause", HASH) in trial.qb.calls:
            return next(results, original(ids))
        return original(ids)

    trial.run()
    monkeypatch.setattr(trial.qb, "get_torrents", late)
    assert "已确认暂停" in trial.run(1800)
    assert trial.qb.calls == [("pause", HASH), ("mark", HASH)]
    assert "flow_pause_pending" not in trial.rec


def test_stop_and_tag_visible_on_separate_checks(delayed_stop):
    trial = delayed_stop
    trial.qb.mark_effect = False
    assert "标记未确认" in trial.run(2100)
    assert "flow_hold" not in trial.rec
    trial.row["tags"] += ",刷流停滞"
    assert "已确认暂停" in trial.run(2400)
    assert trial.rec["flow_hold"]["time"] == NOW + 1800
    assert "flow_pause_pending" not in trial.rec
    assert trial.qb.calls == [("pause", HASH), ("mark", HASH)]


def test_former_owner_cannot_reacquire_manually_paused_task(delayed_stop):
    trial = delayed_stop
    trial.rec["flow_hold"] = dict(reason="人工接管", added=trial.row["added_on"])
    trial.run(2100)
    assert trial.rec["flow_hold"]["reason"] == "人工接管"
    assert "flow_pause_pending" not in trial.rec
    assert trial.qb.calls == [("pause", HASH)]
