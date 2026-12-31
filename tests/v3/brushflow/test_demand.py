"""本地模拟 qB，不联络站点、不写用户数据。"""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.plugins.brushflow.demand import DemandWindow, KEY
from tests.v3.brushflow.test_guarded_cleanup import iyuu_fixture, run_cleanup

START = 2_000_000_000
HOUR = 3600
H = 'a' * 40
TRACKER = dict(tier=0, status=2, num_leeches=1, url='https://tracker.example/SECRET')
NONE = [dict(tier=-1), dict(tier=0, status=2, num_leeches=0)]
ZERO = [dict(TRACKER, num_leeches=0)]


def torrent(**changes):
    row = dict(hash=H, state='queuedUP', force_start=False, amount_left=0, progress=1, total_size=20,
               completed=20, added_on=START-8*86400, completion_on=START-7*86400,
               uploaded=10, downloaded=20, last_activity=START-200, num_incomplete=1,
               num_leechs=0, num_seeds=0, upspeed=0, dlspeed=0, save_path='/data')
    return {**row, **changes}


@pytest.fixture
def env():
    db = {}
    plugin = SimpleNamespace(get_data=db.get, save_data=MagicMock(side_effect=db.__setitem__))
    qb = SimpleNamespace(torrents_trackers=MagicMock(return_value=[TRACKER]))
    return SimpleNamespace(plugin=plugin, db=db, qb=qb)


def sample(env, end=48, *, start=0, row=None, hours=48):
    # 每轮重新读取持久化记录，模拟重启。
    for i in range(start, end+1):
        window = DemandWindow(env.plugin, 'Flow', hours)
        window.observe({H: row or torrent()}, env.qb, now=START+i*HOUR)
    return window


def test_default_requires_confirmed_zero(env):
    window = DemandWindow(env.plugin, 'Flow')
    window.observe({H: torrent()}, env.qb)
    assert window.idle(torrent(num_incomplete=0), NONE, START)
    assert not window.idle(torrent(), NONE, START)
    assert not window.idle(torrent(num_incomplete=0), [TRACKER], START)
    env.qb.torrents_trackers.assert_not_called()
    env.plugin.save_data.assert_not_called()


def test_needs_time_span_not_just_waiting_or_repeated_calls(env):
    window = sample(env, end=47, hours=1)
    now = START + 48*HOUR
    assert not window.idle(torrent(), [TRACKER], now)
    for _ in range(4):
        window.observe({H: torrent()}, env.qb, now-1)
    assert env.qb.torrents_trackers.call_count == env.plugin.save_data.call_count == 48
    window.observe({H: torrent()}, env.qb, now)
    assert window.idle(torrent(), [TRACKER], now)
    assert 'SECRET' not in json.dumps(env.db)
    assert not DemandWindow(env.plugin, 'BitX', 48).idle(torrent(), [TRACKER], now)
    assert not DemandWindow(env.plugin, 'Flow', 0).idle(torrent(), [TRACKER], now)
    assert not DemandWindow(env.plugin, 'Flow', 72).idle(torrent(), [TRACKER], now)


@pytest.mark.parametrize('hours', [48, 72])
def test_single_demand_can_pass_before_seven_days_after_full_observation(env, hours):
    row = torrent(completion_on=START, last_activity=START)
    window = sample(env, end=hours-1, hours=hours, row=row)
    now = START + hours*HOUR
    assert f'{hours-1}/{hours}' in window.reason(row, [TRACKER], now-1)
    window.observe({H: row}, env.qb, now)
    assert DemandWindow(env.plugin, 'Flow', hours).idle(row, [TRACKER], now)


def test_sampling_gap_resets_and_preview_does_not_advance_or_reset(env):
    window = sample(env)
    now = START+48*HOUR
    preview = DemandWindow(env.plugin, 'Flow', hours=48, read_only=True)
    preview.observe({}, env.qb, now+HOUR)
    assert preview.idle(torrent(), [TRACKER], now)
    assert not preview.idle(torrent(), [], now)
    assert env.plugin.save_data.call_count == 49
    assert not window.idle(torrent(), [TRACKER], now+2*HOUR+1)
    assert not sample(env, end=52, start=51).idle(torrent(), [TRACKER], now+4*HOUR)


@pytest.mark.parametrize('change', [
    dict(added_on=START-8*86400+1), dict(save_path='/new'), dict(completion_on=START-7*86400+1),
    dict(last_activity=-1), dict(downloaded=21), dict(uploaded=11), dict(root_path='/new'),
    dict(upspeed=1), dict(dlspeed=1), dict(force_start=True), dict(state='uploading'),
    dict(num_incomplete=-1), dict(num_incomplete=None), dict(num_incomplete=True),
    dict(progress=0.99), dict(amount_left=1), dict(completed=19), dict(upspeed=False)
])
def test_activity_or_replacement_resets_even_between_samples(env, change):
    window = sample(env)
    now = START+48*HOUR
    assert not window.idle(torrent(**change), [TRACKER], now+10)
    assert not DemandWindow(env.plugin, 'Flow', 48).idle(torrent(), [TRACKER], now+20)


@pytest.mark.parametrize('trackers', [
    [], None, [dict(tier=-1)], [dict(tier=0)], [dict(TRACKER, status=4)], [dict(TRACKER, num_leeches=-1)],
    [dict(TRACKER, num_leeches=2)], [dict(TRACKER, num_leeches=False)], [dict(TRACKER, url='')],
    [dict(TRACKER, url='https://new.example/')], [TRACKER, dict(TRACKER, tier=2, status=0)]
])
def test_tracker_unknown_error_changed_or_higher_demand_blocks(env, trackers):
    window = sample(env)
    now = START+48*HOUR
    assert not window.idle(torrent(), trackers, now)
    assert not window.idle(torrent(), [TRACKER], now)


def test_sampling_failure_and_task_removal_do_not_reuse_old_evidence(env):
    sample(env)
    env.qb.torrents_trackers.side_effect = TimeoutError()
    sample(env, end=49, start=49)
    env.qb.torrents_trackers.side_effect = None
    window = sample(env, end=50, start=50)
    assert not window.idle(torrent(), [TRACKER], START+50*HOUR)
    window.observe({}, env.qb, START+50*HOUR+60)
    assert env.db[KEY]['entries'] == {}


def test_corrupt_history_does_not_hold_a_permit(env):
    now = START + 48*HOUR
    sample(env)
    env.db[KEY]['entries'][H]['count'] = 2
    assert not DemandWindow(env.plugin, 'Flow', 48).idle(torrent(), [TRACKER], now)
    env.db[KEY]['entries'][H] = 'damaged'
    assert not DemandWindow(env.plugin, 'Flow', 48).idle(torrent(), [TRACKER], now)


def test_redundant_tracker_tiers_use_maximum_not_sum(env):
    env.qb.torrents_trackers.return_value = [TRACKER, dict(TRACKER, tier=1, url='https://other.example/')]
    window = sample(env)
    assert window.idle(torrent(), env.qb.torrents_trackers.return_value[::-1], START+48*HOUR)
    env.qb.torrents_trackers.return_value[1]['num_leeches'] = 4
    reason = window.reason(torrent(), env.qb.torrents_trackers.return_value, START+48*HOUR)
    assert reason == 'Tracker 显示 4 人下载，已观察 48/168 小时'


@pytest.mark.parametrize('hours,required', [(48, 168), (200, 200)])
def test_multi_demand_requires_full_window_even_when_counts_fluctuate(env, hours, required):
    row = torrent(num_incomplete=3, completion_on=START)
    window = sample(env, end=47, row=row, hours=hours)
    assert f'47/{required}' in window.reason(row, [TRACKER], START+47*HOUR)
    row.update(num_incomplete=1, last_activity=START+47*HOUR)
    window = sample(env, start=48, end=required-1, row=row, hours=hours)
    reason = window.reason(row, [TRACKER], START+required*HOUR)
    assert '本轮峰值 3 人' in reason and f'{required-1}/{required}' in reason
    window.observe({H: row}, env.qb, START+required*HOUR)
    assert window.idle(row, [TRACKER], START+required*HOUR)
    assert not window.idle(dict(row, uploaded=11), [TRACKER], START+required*HOUR)
    assert not window.idle(row, [TRACKER], START+required*HOUR)


@pytest.mark.parametrize('event', ['updating', 'leecher', 'seed'])
@pytest.mark.parametrize('between_samples', [True, False])
def test_transient_connections_or_update_pause_without_erasing_elapsed(env, event, between_samples):
    window = sample(env, end=47)
    row = torrent(last_activity=START+47*HOUR,
                  num_leechs=int(event == 'leecher'), num_seeds=int(event == 'seed'))
    if event == 'updating':
        env.qb.torrents_trackers.return_value = [dict(TRACKER, status=3, num_leeches=-1)]
    if between_samples:
        assert not window.idle(row, env.qb.torrents_trackers.return_value, START+47*HOUR+60)
    else:
        window.observe({H: row}, env.qb, START+48*HOUR)
    assert env.db[KEY]['entries'][H]['elapsed'] == 47*HOUR
    env.qb.torrents_trackers.return_value = [TRACKER]
    row.update(num_leechs=0, num_seeds=0)
    resumed = 48 if between_samples else 49
    window = sample(env, start=resumed, end=resumed, row=row)
    assert '47/48' in window.reason(row, [TRACKER], START+resumed*HOUR)
    window.observe({H: row}, env.qb, START+(resumed+1)*HOUR)
    assert window.idle(row, [TRACKER], START+(resumed+1)*HOUR)


def test_tracker_failure_cannot_hide_behind_updating_or_a_peer(env):
    window = sample(env)
    bad = [dict(TRACKER, status=3), dict(TRACKER, tier=1, status=4)]
    assert window.reason(torrent(), bad, START+48*HOUR) == 'Tracker 上报失败'
    assert not window.idle(torrent(), [TRACKER], START+48*HOUR)
    window = sample(env)
    assert not window.idle(torrent(num_leechs=1), bad, START+48*HOUR)
    window = sample(env, start=49, end=50)
    assert '1/48' in window.reason(torrent(), [TRACKER], START+50*HOUR)


@pytest.mark.parametrize('between_samples', [True, False])
@pytest.mark.parametrize('peak', [1, 3])
def test_transient_zero_is_paused_until_new_healthy_sample(env, between_samples, peak):
    window = sample(env, row=torrent(num_incomplete=peak))
    # 老数据没有新字段。开启宽限后第一次采样应继续沿用旧证据。
    env.db[KEY]['entries'][H].pop('subject')
    env.plugin._global_tracker_grace_hours = 2
    window = DemandWindow(env.plugin, 'Flow', 48)
    assert not window.proof([H])
    now = START + 48*HOUR
    zero_at = now + (60 if between_samples else HOUR)
    row = torrent(num_incomplete=0)
    if not between_samples:
        env.qb.torrents_trackers.return_value = ZERO
        window.observe({H: row}, env.qb, zero_at)
    assert window.idle(row, ZERO, zero_at)
    saved = window.proof([H])
    assert saved and window.entries[H]['zero_since'] == zero_at
    writes = env.plugin.save_data.call_count
    assert window.idle(row, ZERO, zero_at+10)
    assert '等待下一次健康采样' in window.reason(torrent(), [TRACKER], zero_at+20)
    assert env.plugin.save_data.call_count == writes
    env.qb.torrents_trackers.return_value = [TRACKER]
    window = sample(env, start=50, end=50)
    entry = window.entries[H]
    assert entry['elapsed'] == 48*HOUR and entry['peak'] == peak
    assert entry['last_reason'] == '人数恢复，接续观察'
    assert entry['reason_at'] == START + 50*HOUR
    assert window.proof([H]) and saved != window.proof([H])
    assert window.idle(torrent(), [TRACKER], START+50*HOUR) == (peak == 1)
    next_sample = sample(env, start=51, end=51)
    assert next_sample.entries[H]['elapsed'] == 49*HOUR
    assert window.proof([H]) == next_sample.proof([H])
    assert 'SECRET' not in json.dumps(env.db)


@pytest.mark.parametrize('grace', [0, None, True, -1, 3, '2'])
def test_disabled_or_invalid_grace_does_not_retain_old_demand(env, grace):
    env.plugin._global_tracker_grace_hours = grace
    window = sample(env)
    now = START+48*HOUR
    assert window.idle(torrent(num_incomplete=0), ZERO, now)
    assert '0/48' in window.reason(torrent(), [TRACKER], now+2)
    assert not window.proof([H])


def test_expiry_from_first_zero_not_extended_by_repeated_zero_or_update(env):
    env.plugin._global_tracker_grace_hours = 2
    window = sample(env)
    now = START + 48*HOUR
    row = torrent(num_incomplete=0)
    assert window.idle(row, ZERO, now)
    env.qb.torrents_trackers.return_value = ZERO
    window = sample(env, start=49, end=50, row=row)
    assert window.entries[H]['zero_since'] == now
    assert '更新' in window.reason(row, [dict(TRACKER, status=3)], now+2*HOUR)
    assert '0/48' in window.reason(torrent(), [TRACKER], now+2*HOUR+1)
    assert '超出宽限期' in window.entries[H]['last_reason']
    assert not window.proof([H])


@pytest.mark.parametrize('row,trackers,diagnosis', [
    (dict(uploaded=11), [TRACKER], '传输计数变化'),
    (dict(save_path='/new'), [TRACKER], '任务身份变化'),
    (dict(upspeed=100), [TRACKER], '正在上传'),
    ({}, [dict(TRACKER, status=4)], 'Tracker 上报失败'),
    ({}, [dict(TRACKER, url='https://tracker.other/SECRET')], 'Tracker 变化'),
])
@pytest.mark.parametrize('check_only', [False, True])
def test_unsafe_during_grace_erases_history_but_keeps_diagnosis(env, row, trackers, diagnosis, check_only):
    env.plugin._global_tracker_grace_hours = 2
    window = sample(env)
    now = START + 48*HOUR
    assert window.idle(torrent(num_incomplete=0), ZERO, now)
    if check_only:
        assert not window.idle(torrent(**row), trackers, now+HOUR)
    else:
        env.qb.torrents_trackers.return_value = trackers
        window.observe({H: torrent(**row)}, env.qb, now+HOUR)
    entry = env.db[KEY]['entries'][H]
    assert entry['last_reason'] == diagnosis and not entry.get('elapsed')
    assert not DemandWindow(env.plugin, 'Flow', 48).idle(torrent(), [TRACKER], now+HOUR)
    assert 'SECRET' not in json.dumps(env.db)


def test_zero_preview_does_not_change_window_or_proof(env):
    env.plugin._global_tracker_grace_hours = 2
    window = sample(env)
    preview = DemandWindow(env.plugin, 'Flow', 48, read_only=True)
    now = START + 48*HOUR
    assert preview.idle(torrent(num_incomplete=0), ZERO, now)
    assert not preview.proof([H])
    assert window.idle(torrent(), [TRACKER], now+30)
    assert env.plugin.save_data.call_count == 49


@pytest.mark.parametrize('bad', [False, -1, 1.0, '2', START+52*HOUR, None])
@pytest.mark.parametrize('stage', ['zero_since', 'resumed_at'])
def test_corrupt_transition_does_not_renew_elapsed(env, bad, stage):
    env.plugin._global_tracker_grace_hours = 2
    window = sample(env)
    assert window.idle(torrent(num_incomplete=0), ZERO, START+48*HOUR)
    if stage == 'resumed_at':
        window = sample(env, start=49, end=49)
        assert window.idle(torrent(), [TRACKER], START+49*HOUR)
    env.db[KEY]['entries'][H][stage] = bad
    window = sample(env, start=50, end=50)
    assert '0/48' in window.reason(torrent(), [TRACKER], START+50*HOUR)


@pytest.mark.parametrize('reduced', [0, 1])
def test_reducing_grace_cannot_reuse_looser_window(env, reduced):
    env.plugin._global_tracker_grace_hours = 2
    window = sample(env)
    assert window.idle(torrent(num_incomplete=0), ZERO, START+48*HOUR)
    window = sample(env, start=50, end=50)
    assert window.idle(torrent(), [TRACKER], START+50*HOUR)
    env.plugin._global_tracker_grace_hours = reduced
    window = DemandWindow(env.plugin, 'Flow', 48)
    assert '0/48' in window.reason(torrent(), [TRACKER], START+50*HOUR+60)
    assert not window.proof([H])


def test_two_zero_cycles_preserve_peak_without_counting_gaps(env):
    env.plugin._global_tracker_grace_hours = 2
    window = sample(env, row=torrent(num_incomplete=3))
    for i in (48, 49):
        assert window.idle(torrent(num_incomplete=0), ZERO, START+i*HOUR+1)
        assert not window.idle(torrent(), [TRACKER], START+i*HOUR+2)
        window = sample(env, start=i+1, end=i+1)
    assert '48/168' in window.reason(torrent(), [TRACKER], START+50*HOUR)


def test_group_rebound_invalidates_prior_zero_review(run_cleanup, monkeypatch):
    f = run_cleanup
    qb, _ = iyuu_fixture(f, monkeypatch)
    f.plugin._global_stale_demand_hours = 48
    f.plugin._global_tracker_grace_hours = 2
    f.plugin._global_delete_size_range = '610-650'
    qb.trackers[-1]['num_leeches'] = 1
    assert not f.run(qb, mode='reclaim', prepare=True)
    for _ in range(24):
        assert not f.run(qb, mode='reclaim', elapsed=2*HOUR)
    f.plugin._global_delete_size_range = '450-550'
    qb.trackers[-1]['num_leeches'] = 0
    assert not f.run(qb, mode='reclaim', elapsed=HOUR)
    prior = f.data['guard_last_run']['reviewed']['d'*40]
    qb.trackers[-1]['num_leeches'] = 1
    # 即使此前已观察满 48 小时，回升后的首次健康采样也不能沿用无人时的放行。
    assert not f.run(qb, mode='reclaim', elapsed=HOUR)
    assert not qb.deletions and f.data['guard_last_run']['reviewed']['d'*40] != prior
    assert f.run(qb, mode='reclaim', elapsed=61) == 1
    assert qb.deletions == [['a'*40], ['d'*40]]


def test_no_writes_for_repeated_uploading_samples(env):
    window = sample(env)
    now = START + 48*HOUR
    for i in range(1, 11):
        window.observe({H: torrent(state='uploading', upspeed=i, uploaded=10+i)}, env.qb, now+i*60)
    assert window.entries[H]['last_reason'] == '正在上传'
    assert env.plugin.save_data.call_count == 50
    assert env.qb.torrents_trackers.call_count == 49
    assert not window.idle(torrent(), [TRACKER], now+HOUR)


@pytest.mark.parametrize('field,bad', [
    ('elapsed', -1), ('elapsed', 49*HOUR), ('elapsed', None), ('paused', 'no'), ('peak', False)
])
def test_invalid_paused_window_never_releases(env, field, bad):
    sample(env)
    env.db[KEY]['entries'][H][field] = bad
    assert not DemandWindow(env.plugin, 'Flow', 48).idle(torrent(), [TRACKER], START+48*HOUR)


@pytest.mark.parametrize('field', ['first', 'last', 'count'])
@pytest.mark.parametrize('bad', [-1, 0, 2.5, True, None, '48', 10**12])
def test_invalid_window_fields_never_release(env, field, bad):
    sample(env)
    env.db[KEY]['entries'][H][field] = bad
    assert not DemandWindow(env.plugin, 'Flow', 48).idle(torrent(), [TRACKER], START+48*HOUR)


@pytest.mark.parametrize('temporary_change', ['none', 'hr_revoked', 'new_peer', 'upload', 'error', 'timeout', 'affiliate_timeout'])
def test_group_needs_observation_and_two_passes_with_no_change(run_cleanup, monkeypatch, temporary_change):
    f = run_cleanup
    qb, _ = iyuu_fixture(f, monkeypatch)
    f.plugin._global_min_seed_hours = 0
    f.plugin._global_stale_demand_hours = 48
    # 先在没触发容量清理时采集，模拟日常状态。
    f.plugin._global_delete_size_range = '610-650'
    assert not f.run(qb, mode='reclaim', prepare=True, dry_run=True)
    assert KEY not in f.data
    for row in qb.rows:
        row.update(num_incomplete=1, state='queuedUP', seeding_time=3600)
    qb.trackers[-1]['num_leeches'] = 1
    for _ in range(24):
        assert not f.run(qb, mode='reclaim', elapsed=2*HOUR)
    f.plugin._global_delete_size_range = '450-550'
    assert not f.run(qb, mode='reclaim', elapsed=HOUR)
    assert not f.data['guard_last_run']['reviewed']
    assert not f.run(qb, mode='reclaim', elapsed=HOUR)
    assert 'd'*40 in f.data['guard_last_run']['reviewed']
    assert not f.run(qb, mode='reclaim', elapsed=45)
    assert not qb.deletions and (f.root/'d').exists()
    # 主种和辅种的长期低需求，均不允许覆盖 H&R 或一瞬间的复核失败。
    if temporary_change == 'none':
        assert f.run(qb, mode='reclaim', elapsed=16) == 1
        assert qb.deletions == [['a'*40], ['d'*40]]
        assert not (f.root/'d').exists()
        return
    if temporary_change == 'hr_revoked':
        f.verdict.side_effect = lambda *args: dict(f.verdict.return_value, can_reclaim=args[-1] != [7])
    if temporary_change == 'new_peer':
        qb.rows[1]['num_leechs'] = 1
    if temporary_change == 'upload':
        qb.rows[1]['uploaded'] += 1
    if temporary_change == 'error':
        qb.trackers[-1]['status'] = 4
    if temporary_change in ('timeout', 'affiliate_timeout'):
        key = ('d' if temporary_change == 'timeout' else 'a') * 40
        original = qb.torrents_trackers

        def query(torrent_hash):
            if torrent_hash == key:
                raise TimeoutError()
            return original(torrent_hash)

        qb.torrents_trackers = query
    assert not f.run(qb, mode='reclaim', elapsed=16)
    assert not qb.deletions and (f.root/'d').exists()
    if temporary_change in ('error', 'timeout', 'affiliate_timeout'):
        key = ('a' if temporary_change == 'affiliate_timeout' else 'd') * 40
        assert not f.data[KEY]['entries'].get(key, {}).get('signal')


@pytest.mark.parametrize('member,role', [(0, '主种'), (1, '辅种')])
@pytest.mark.parametrize('row,tracker,reason', [
    ({'upspeed': 1}, {}, '正在上传'),
    ({'dlspeed': 1}, {}, '正在下载'),
    ({'num_leechs': 1}, {}, '当前有下载者连接'),
    ({'num_seeds': 1}, {}, '当前有做种者连接'),
    ({}, {'status': 3}, ' Tracker 正在更新'),
    ({}, {'status': 4}, ' Tracker 上报失败'),
    ({}, {'status': 1}, ' Tracker 尚未上报'),
    ({}, {'status': 5}, ' Tracker 状态不明'),
    ({}, {'num_leeches': -1}, ' Tracker 下载人数不明'),
    ({}, {'num_leeches': 1}, ' Tracker 显示 1 人下载，已观察 0/48 小时'),
    ({'num_incomplete': 2}, {}, ' Tracker 显示 2 人下载，已观察 0/168 小时'),
    ({}, None, ' Tracker 查询失败'),
])
def test_capacity_report_shows_specific_role_and_no_credentials(run_cleanup, monkeypatch, member, role,
                                                               row, tracker, reason):
    f = run_cleanup
    qb, _ = iyuu_fixture(f, monkeypatch)
    f.plugin._global_stale_demand_hours = 48
    assert not f.run(qb, mode='reclaim', prepare=True, dry_run=True)
    target = qb.rows[member]
    target.update(row)
    original = qb.torrents_trackers

    def read(torrent_hash):
        result = original(torrent_hash)
        if target['hash'] == torrent_hash:
            if tracker is None:
                raise TimeoutError('https://tracker.example/SECRET')
            result[-1].update(tracker, msg='https://tracker.example/SECRET')
        return result

    qb.torrents_trackers = read
    assert not f.run(qb, mode='reclaim')
    assert f.data['guard_last_run']['skipped'] == {role+reason: 1}
    detail, = f.data['guard_last_run']['skip_details']
    assert detail['hash'] == 'd'*40 and detail['reason'] == role+reason
    assert detail.get('member_hash') == ('a'*40 if member else None)
    assert 'SECRET' not in str(f.data) and not qb.deletions


@pytest.mark.parametrize('change', ['peer', 'update', 'transfer', 'failure', 'none'])
def test_multi_demand_group_rechecks_after_intent(run_cleanup, monkeypatch, change):
    f = run_cleanup
    qb, _ = iyuu_fixture(f, monkeypatch)
    f.plugin._global_stale_demand_hours = 48
    f.plugin._global_delete_size_range = '610-650'
    qb.trackers[-1]['num_leeches'] = 3
    assert not f.run(qb, mode='reclaim', prepare=True)
    for _ in range(83):
        assert not f.run(qb, mode='reclaim', elapsed=2*HOUR)
    f.plugin._global_delete_size_range = '450-550'
    assert not f.run(qb, mode='reclaim', elapsed=HOUR)
    assert f.data['guard_last_run']['skipped'] == {'主种 Tracker 显示 3 人下载，已观察 167/168 小时': 1}
    assert not f.run(qb, mode='reclaim', elapsed=HOUR)
    assert f.data['guard_last_run']['reviewed']
    save = f.plugin.save_data

    def late_change(key, value):
        save(key, value)
        if key != 'guard_pending' or not value:
            return
        if change == 'peer':
            qb.rows[1]['num_leechs'] = 1
        if change == 'update':
            qb.trackers[-1]['status'] = 3
        if change == 'transfer':
            qb.rows[0]['upspeed'] = 1
        if change == 'failure':
            qb.trackers[-1]['status'] = 4

    f.plugin.save_data = late_change
    result = f.run(qb, mode='reclaim', elapsed=60)
    if change == 'none':
        assert result == 1 and qb.deletions == [['a'*40], ['d'*40]]
        return
    expected = {'peer': '辅种当前有下载者连接', 'update': '主种 Tracker 正在更新',
                'transfer': '主种正在上传', 'failure': '主种 Tracker 上报失败'}
    assert result == 0 and not qb.deletions and (f.root/'d').exists()
    assert f.data['guard_last_run']['skipped'] == {expected[change]: 1}
    assert not f.data['guard_pending'] and not f.data['guard_last_run']['reviewed']


@pytest.mark.parametrize('change', [
    {'upspeed': 1}, {'dlspeed': 1}, {'num_leechs': 1}, {'num_seeds': 1},
    {'downloaded': 20}, {'uploaded': 11}, {'state': 'uploading'},
])
def test_late_traffic_during_final_hr_check_stops_group(run_cleanup, monkeypatch, change):
    f = run_cleanup
    qb, _ = iyuu_fixture(f, monkeypatch)
    assert not f.run(qb, mode='reclaim', prepare=True)

    def late_change(*args):
        if f.data.get('guard_pending'):
            qb.rows[1].update(change)
        return f.verdict.return_value

    f.verdict.side_effect = late_change
    assert not f.run(qb, mode='reclaim')
    assert not qb.deletions and (f.root/'d').exists()
    assert not f.data['guard_pending'] and not f.data['guard_last_run']['reviewed']
