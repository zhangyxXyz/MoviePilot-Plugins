"""保种清理回归测试：使用下载器替身，不连接真实服务或执行真实删除。
"""
import copy
import pytest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from app.plugins.brushflow import guarded_cleanup as guard
GIB = guard.GIB

def torrent(h, hours=200, tags='刷流', size=100 * GIB):
    return dict(hash=h, name=h, seeding_time=hours * 3600, progress=1, amount_left=0, completion_on=1, state='stalledUP', tags=tags, save_path=str(Path('/downloads').absolute()), content_path=str(Path('/downloads').absolute() / h), size=size)

def file(path, size=100 * GIB, valid=True):
    return dict(path=path, size=size, valid=valid)

def _plan(ts, files, **kwargs):
    return guard.build_plan(ts, files, 168, **kwargs)




def test_manual_keep_tag_cannot_be_ignored_by_hr_bridge():
    rows = [torrent('a', tags='刷流,H&R,勿删')]
    decisions = {'a': {'managed': True, 'allow': True, 'owned_tags': ['H&R', '勿删']}}
    assert not _plan(rows, {'a': [file('/a')]}, protected_tags={'H&R', '勿删'}, hr_decisions=decisions)['groups']

def test_each_shared_seed_must_meet_its_own_target():
    ts = [torrent('a', 250), torrent('b', 300, '辅种')]
    fs = {'a': [file('/shared')], 'b': [file('/shared')]}
    targets = {'a': 240, 'b': 336}
    assert not _plan(ts, fs, min_hours_by_hash=targets)['groups']
    ts[1]['seeding_time'] = 336 * 3600
    group = _plan(ts, fs, min_hours_by_hash=targets)['groups'][0]
    assert group['required_hours'] == targets

def test_task_target_overrides_global_even_when_lower():
    assert _plan([torrent('a', 100)], {'a': [file('/a')]}, min_hours_by_hash={'a': 72})['groups']

def test_standalone_task_target_and_unassigned_affiliate():
    rows = [torrent('a', 100)]
    files = {'a': [file('/a')]}
    assert guard.build_plan(rows, files, 0, min_hours_by_hash={'a': 72})['groups']
    rows.append(torrent('b', 1000, '辅种'))
    files['b'] = [file('/a')]
    assert not guard.build_plan(rows, files, 0, min_hours_by_hash={'a': 72})['groups']

def test_multiple_task_owners_take_strictest_requirement():
    tasks = {'a': SimpleNamespace(id='a', downloader='qb', min_seed_hours=240), 'b': SimpleNamespace(id='b', downloader='qb', min_seed_hours=336), 'c': SimpleNamespace(id='c', downloader='other', min_seed_hours=999)}
    plugin = SimpleNamespace(_task_configs=tasks, _get_task_data=lambda *args: {'hash': {}})
    assert guard.minimum_hours_by_hash(plugin, 'qb') == {'hash': 336}

def test_effective_policy_inherits_and_overrides_every_field():
    plugin = SimpleNamespace(_global_min_seed_hours=168, _global_inactive_hours=48, _global_seed_ratio=2, _global_seed_size=10, _global_download_time=24, _global_seed_avgspeed=5, _global_hr_seed_time=240, _global_del_no_free=True, _global_delete_except_tags='MOVIEPILOT,H&R')
    inherited = guard.resolve_task_policy(plugin, SimpleNamespace())
    assert inherited['min_seed_hours'] == 168
    assert inherited['inactive_hours'] == 48
    assert inherited['del_no_free']
    task = SimpleNamespace(min_seed_hours=72, seed_inactivetime=60, seed_ratio=3, seed_size=20, download_time=12, seed_avgspeed=8, hr_seed_time=120, del_no_free=False, delete_except_tags='KEEP')
    actual = guard.resolve_task_policy(plugin, task)
    for key, value in dict(min_seed_hours=72, inactive_hours=1, seed_ratio=3, seed_size=20, download_time=12, seed_avgspeed=8, hr_seed_time=120, del_no_free=False, protected_tags={'KEEP'}).items():
        assert actual[key] == value
    assert guard.resolve_task_policy(plugin, SimpleNamespace(seed_time=36))['min_seed_hours'] == 36

def test_task_ratio_replaces_global_and_other_fields_still_inherit():
    plugin = SimpleNamespace(_global_min_seed_hours=168, _global_seed_ratio=2)
    policy = guard.resolve_task_policy(plugin, SimpleNamespace(seed_ratio=4))
    row = torrent('a', 1)
    row['ratio'] = 3
    args = dict(task_policies={'a': [policy]}, policy={'seed_ratio': 2})
    assert not _plan([row], {'a': [file('/a')]}, **args)['groups']
    row['ratio'] = 4
    assert _plan([row], {'a': [file('/a')]}, **args)['groups']
    row.update(ratio=0, seeding_time=168 * 3600)
    assert _plan([row], {'a': [file('/a')]}, **args)['groups']

def test_overlapping_owners_must_each_match_one_of_their_own_conditions():
    plugin = SimpleNamespace(_global_min_seed_hours=168)
    policies = [guard.resolve_task_policy(plugin, SimpleNamespace(min_seed_hours=72)), guard.resolve_task_policy(plugin, SimpleNamespace(seed_ratio=4))]
    row = torrent('a', 100)
    row['ratio'] = 3
    args = dict(task_policies={'a': policies})
    assert not _plan([row], {'a': [file('/a')]}, **args)['groups']
    row['ratio'] = 4
    assert _plan([row], {'a': [file('/a')]}, **args)['groups']

def test_task_tags_override_global_without_leaking_into_other_tasks():
    plugin = SimpleNamespace(_global_min_seed_hours=168, _global_delete_except_tags='KEEP')
    own = guard.resolve_task_policy(plugin, SimpleNamespace(delete_except_tags='PRIVATE'))
    default = guard.resolve_task_policy(plugin, SimpleNamespace())
    rows = [torrent('a', tags='刷流,KEEP'), torrent('b', tags='刷流,PRIVATE')]
    fs = {'a': [file('/a')], 'b': [file('/b')]}
    result = _plan(rows, fs, protected_tags={'KEEP'}, task_policies={'a': [own], 'b': [default]})
    assert len(result['groups']) == 2
    rows[0]['tags'] = '刷流,PRIVATE'
    assert len(_plan(rows, fs, task_policies={'a': [own], 'b': [default]})['groups']) == 1

def test_idle_48_hours_allows_seed_younger_than_seven_days():
    t = torrent('a', 2)
    t.update(last_activity=2000000000 - 48 * 3600, upspeed=0, dlspeed=0)
    p = _plan([t], {'a': [file('/a')]}, inactive_hours=48, now=2000000000)
    assert p['groups']
    assert p['groups'][0]['matched_rules']['a'] == ['连续未活动达到 48 小时']

def test_active_old_seed_satisfies_cumulative_branch():
    t = torrent('a', 168)
    t.update(last_activity=2000000000, upspeed=500, dlspeed=0)
    assert _plan([t], {'a': [file('/a')]}, inactive_hours=48, now=2000000000)['groups']

def test_shared_group_can_match_different_branches():
    a, b = (torrent('a', 168), torrent('b', 2, '辅种'))
    b.update(last_activity=2000000000 - 49 * 3600, upspeed=0, dlspeed=0)
    files = {'a': [file('/shared')], 'b': [file('/shared')]}
    assert _plan([a, b], files, inactive_hours=48, now=2000000000)['groups']
    b['last_activity'] = 2000000000 - 47 * 3600
    assert not _plan([a, b], files, inactive_hours=48, now=2000000000)['groups']

def test_unknown_or_future_activity_does_not_match_idle():
    for value in [None, 0, -1, float('nan'), 2000000001]:
        t = torrent('a', 2)
        t.update(last_activity=value, upspeed=0, dlspeed=0)
        assert not _plan([t], {'a': [file('/a')]}, inactive_hours=48, now=2000000000)['groups']

def test_current_transfer_prevents_idle_match():
    for speed in [None, 1]:
        t = torrent('a', 2)
        t.update(last_activity=1, upspeed=speed, dlspeed=0)
        assert not _plan([t], {'a': [file('/a')]}, inactive_hours=48, now=2000000000)['groups']

def test_recent_completion_bounds_idle_window():
    t = torrent('a', 2)
    t.update(last_activity=1, upspeed=0, dlspeed=0, completion_on=2000000000 - 3600)
    assert not _plan([t], {'a': [file('/a')]}, inactive_hours=48, now=2000000000)['groups']

def test_idle_rule_still_respects_protected_affiliate():
    t = torrent('a', 2, '刷流,H&R')
    t.update(last_activity=1, upspeed=0, dlspeed=0)
    assert not _plan([t], {'a': [file('/a')]}, inactive_hours=48, now=2000000000, protected_tags=['H&R'])['groups']

def test_idle_only_policy_does_not_require_cumulative_metadata():
    t = torrent('a', 2)
    t.update(seeding_time=None, last_activity=1, upspeed=0, dlspeed=0)
    assert guard.build_plan([t], {'a': [file('/a')]}, 0, inactive_hours=48, now=2000000000)['groups']

def test_ratio_and_upload_amount_are_independent_alternatives():
    for policy, metadata, reason in [({'seed_ratio': 2}, {'ratio': 2}, '分享率'), ({'seed_size': 10}, {'uploaded': 10 * GIB}, '上传量')]:
        t = torrent('a', 1)
        t.update(metadata)
        plan = guard.build_plan([t], {'a': [file('/a')]}, 0, policy=policy)
        assert reason in plan['groups'][0]['matched_rules']['a'][0]

def test_average_speed_requires_valid_age_and_thirty_minutes_seeding():
    t = torrent('a', 1)
    t.update(added_on=1000, uploaded=1024)
    fs = {'a': [file('/a')]}
    assert guard.build_plan([t], fs, 0, policy={'seed_avgspeed': 1}, now=10000)['groups']
    for field, value in [('seeding_time', 1799), ('added_on', None), ('uploaded', None)]:
        changed = dict(t)
        changed[field] = value
        assert not guard.build_plan([changed], fs, 0, policy={'seed_avgspeed': 1}, now=10000)['groups']

def test_download_timeout_is_only_for_incomplete_downloads():
    t = torrent('a', 0)
    t.update(progress=0.5, amount_left=100, completion_on=0, state='downloading', added_on=1000)
    f = file('/a', valid=False)
    f['path_safe'] = True
    assert guard.build_plan([t], {'a': [f]}, 0, policy={'download_time': 2}, now=8200)['groups']
    assert not guard.build_plan([torrent('a')], {'a': [file('/a')]}, 0, policy={'download_time': 2}, now=8200)['groups']

def test_old_incomplete_download_does_not_match_seed_or_idle():
    t = torrent('a', 500)
    t.update(progress=0.5, amount_left=100, completion_on=0, state='stalledDL', added_on=1, last_activity=1, upspeed=0, dlspeed=0)
    f = file('/a', valid=False)
    f['path_safe'] = True
    assert not _plan([t], {'a': [f]}, inactive_hours=48, now=2000000000)['groups']

def test_expired_promotion_needs_enabled_rule_known_expiry_and_incomplete_download():
    t = torrent('a', 0)
    t.update(progress=0.5, amount_left=100, completion_on=0, state='pausedDL')
    f = file('/a', valid=False)
    f['path_safe'] = True
    for expiry, expected in [(None, False), (0, False), (10001, False), (9000, True)]:
        plan = guard.build_plan([t], {'a': [f]}, 0, policy={'del_no_free': True}, promotion_expiries={'a': expiry}, now=10000)
        assert bool(plan['groups']) == expected
    assert not _plan([t], {'a': [f]}, promotion_expiries={'a': 9000}, now=10000)['groups']


def test_new_conditions_do_not_bypass_shared_group_eligibility():
    a, b = (torrent('a', 1), torrent('b', 1, '辅种'))
    a['ratio'] = 3
    b['ratio'] = 0
    fs = {'a': [file('/x')], 'b': [file('/x')]}
    assert not _plan([a, b], fs, policy={'seed_ratio': 2})['groups']
    b['ratio'] = 2
    assert _plan([a, b], fs, policy={'seed_ratio': 2})['groups']

def test_promotion_metadata_uses_latest_owner_and_hr_flags():
    task = lambda id: SimpleNamespace(id=id, downloader='qb', timezone_offset=0, site_hr_active=False)
    records = {'one': {'hash': {'freedate': 100, 'hit_and_run': True}}, 'two': {'hash': {'freedate': 200}}}
    plugin = SimpleNamespace(_task_configs={'one': task('one'), 'two': task('two')}, _global_del_no_free=True, _get_task_data=lambda id, key: records[id], _promotion_expiry_at=lambda value, offset: SimpleNamespace(timestamp=lambda: value) if value else None)
    hr, expiry = guard.policy_metadata(plugin, 'qb')
    assert hr == {'hash'}
    assert expiry == {'hash': 200}
    records['two']['hash']['freedate'] = None
    assert guard.policy_metadata(plugin, 'qb')[1] == {}

def test_under_minimum_never_eligible():
    p = _plan([torrent('a', 167.99)], {'a': [file('/a')]})
    assert p['groups'] == []

def test_exact_minimum_is_eligible():
    assert len(_plan([torrent('a', 168)], {'a': [file('/a')]})['groups']) == 1

def test_elapsed_age_does_not_replace_cumulative_time():
    t = torrent('a', 2)
    t['completion_on'] = 1
    assert not _plan([t], {'a': [file('/a')]})['groups']

def test_young_untagged_reseed_protects_old_brush():
    ts = [torrent('a', 400), torrent('b', 2, '辅种')]
    p = _plan(ts, {'a': [file('/shared')], 'b': [file('/shared')]})
    assert not p['groups']
    assert p['total_bytes'] == 100 * GIB

def test_shared_files_deleted_as_one_group():
    ts = [torrent('a', 400), torrent('b', 200, '辅种')]
    p = _plan(ts, {'a': [file('/shared')], 'b': [file('/shared')]})
    assert p['groups'][0]['hashes'] == ['a', 'b']
    assert p['groups'][0]['seed_seconds'] == 200 * 3600

def test_transitive_partial_overlap_is_one_group():
    ts = [torrent('a'), torrent('b', tags='辅种'), torrent('c', 1, '辅种')]
    fs = {'a': [file('/x')], 'b': [file('/x'), file('/y')], 'c': [file('/y')]}
    assert not _plan(ts, fs)['groups']

def test_same_name_different_path_is_not_grouped():
    ts = [torrent('a'), torrent('b', 1, '辅种')]
    ts[1]['name'] = 'a'
    p = _plan(ts, {'a': [file('/one/a')], 'b': [file('/two/a')]})
    assert p['groups'][0]['hashes'] == ['a']

def test_protected_tag_on_affiliate_protects_group():
    ts = [torrent('a'), torrent('b', tags='H&R')]
    assert not _plan(ts, {'a': [file('/x')], 'b': [file('/x')]}, protected_tags=['H&R'])['groups']

def test_persisted_hr_flag_protects_group():
    assert not _plan([torrent('a')], {'a': [file('/a')]}, protected_hashes=['a'])['groups']

def test_incomplete_reseed_protects_group():
    ts = [torrent('a'), torrent('b', tags='辅种')]
    ts[1]['progress'] = 0.9
    assert not _plan(ts, {'a': [file('/x')], 'b': [file('/x')]})['groups']

def test_missing_unknown_invalid_values_fail_closed():
    for field, value in [('seeding_time', None), ('seeding_time', float('nan')), ('seeding_time', -1), ('progress', None), ('completion_on', 0), ('amount_left', None), ('state', 'missingFiles'), ('state', None), ('state', ''), ('state', 'futureUnknownState')]:
        t = torrent('a')
        t[field] = value
        assert not _plan([t], {'a': [file('/a')]})['groups']

def test_invalid_file_blocks_group():
    assert not _plan([torrent('a')], {'a': [file('/a', valid=False)]})['groups']

def test_manifest_failure_aborts_even_for_nonbrush():
    with pytest.raises(ValueError):
        _plan([torrent('a'), torrent('b', tags='other')], {'a': [file('/a')]})

def test_conflicting_shared_sizes_abort():
    with pytest.raises(ValueError):
        _plan([torrent('a'), torrent('b')], {'a': [file('/x', 1)], 'b': [file('/x', 2)]})

def test_shared_capacity_counted_once():
    p = _plan([torrent('a'), torrent('b')], {'a': [file('/x')], 'b': [file('/x')]})
    assert p['total_bytes'] == 100 * GIB

def test_unmanaged_unrelated_tasks_not_selected():
    p = _plan([torrent('a', tags='辅种')], {'a': [file('/a')]})
    assert p['total_bytes'] == 0
    assert not p['groups']

class FakeQB:

    def __init__(self, rows):
        self.rows = copy.deepcopy(rows)
        self.files = {t['hash']: [dict(name=t['name'], size=t['size'], progress=1)] for t in rows}
        self.deletions = []
        self.on_reannounce = None
        self.trackers = [dict(tier=-1), dict(tier=0, status=2, num_leeches=0)]

    def torrents_trackers(self, torrent_hash):
        return copy.deepcopy(self.trackers)

    def torrents_info(self):
        return copy.deepcopy(self.rows)

    def torrents_files(self, torrent_hash):
        return copy.deepcopy(self.files[torrent_hash])

    def app_preferences(self):
        return {'temp_path_enabled': False}

    def torrents_delete(self, delete_files, torrent_hashes):
        assert delete_files is False
        assert len(torrent_hashes) == 1
        self.deletions.append(list(torrent_hashes))
        self.rows = [t for t in self.rows if t['hash'] not in torrent_hashes]


@pytest.fixture
def run_cleanup(tmp_path, monkeypatch):
    # 1 KiB 表示虚拟容量中的 1 GiB，不分配大文件。
    monkeypatch.setattr(guard, 'GIB', 1024)
    task = SimpleNamespace(id='task', enabled=True, proxy_delete=True, downloader='qb', site_id=2, brush_tag='刷流任务',
                           site_hr_active=False, delete_except_tags='MOVIEPILOT,H&R', min_seed_hours=None)
    data, records = {}, {}
    root = tmp_path.resolve()
    config = SimpleNamespace(name='qb', path_mapping=[(str(root), '/downloads')])
    plugin = SimpleNamespace(_global_inactive_hours=None, _global_min_seed_hours=168,
        _global_proxy_delete=True,
        _global_delete_size_range='450-550', _enabled=True, _task_configs={'task':task},
        _global_cleanup_roots=[str(root)], _get_task_data=lambda *args: records,
        _save_task_data=MagicMock(), _recalculate_statistics=MagicMock(),
        get_data=lambda key: copy.deepcopy(data.get(key)), save_data=lambda key,value: data.update({key:copy.deepcopy(value)}))
    verdict = MagicMock(return_value=dict(state='clear', fresh=True, valid_until=4_000_000_000,
                                           can_transfer=True, can_reclaim=True))
    clock = SimpleNamespace(now=2_000_000_000)

    def run(qb, *, prepare=False, mode='retire', elapsed=300, dry_run=False, request=None):
        clock.now += elapsed
        if prepare:
            if mode == 'reclaim':
                plugin._global_inactive_hours = 48
            for t in qb.rows:
                previous = t['hash']
                h = previous*40
                t.update(hash=h, added_on=1000, dlspeed=0, upspeed=0)
                if mode == 'reclaim':
                    size = t['size']//GIB*1024
                    t.update(force_start=False, num_leechs=0, num_seeds=0, num_incomplete=0,
                             uploaded=10, downloaded=size, completion_on=1001, last_activity=1001,
                             category='', total_size=size, completed=size)
                qb.files[h] = qb.files.pop(previous)
                for f in qb.files[h]:
                    f.update(priority=1, size=f['size']//GIB*1024)
                    (root/f['name']).write_bytes(b'x'*f['size'])
                if '刷流' in t['tags']:
                    t['tags'] += ',刷流任务,已整理'
                    records[h] = dict(time=1000, site=2, task_id='task', hit_and_run=False, hr_verified=True,
                                      flow_added_at=1000, page_url='https://pt.example/1', deleted=False)
        plugin._global_cleanup_mode = mode
        service = SimpleNamespace(type='qbittorrent', instance=SimpleNamespace(qbc=qb, is_inactive=lambda:False), config=config)
        helper = SimpleNamespace(get_service=lambda **kwargs: service, get_configs=lambda **kwargs:{'qb':config})
        def invoke(plugin_id, method, *args):
            assert plugin_id == 'HitAndRun'
            if method == 'tracker_site':
                return 7
            assert method == 'assessment'
            return verdict(plugin_id, method, *args)
        manager = SimpleNamespace(run_plugin_method=invoke)
        with patch('app.sdk.services.DownloaderHelper', return_value=helper), patch('app.sdk.plugin.PluginManager', return_value=manager), patch.object(guard.time, 'sleep'), patch.object(guard, 'configured_hr_tags', return_value={'H&R','H&R待核验'}):
            with patch.object(guard.time, 'time', return_value=clock.now):
                return guard.execute(plugin, dry_run=dry_run, request=request)
    return SimpleNamespace(run=run, data=data, plugin=plugin, records=records, root=root, task=task, verdict=verdict)


def test_executor_obeys_persisted_task_target(run_cleanup):
    f = run_cleanup
    f.task.min_seed_hours = 336
    qb = FakeQB([torrent('a', hours=250, size=600 * GIB)])
    assert f.run(qb, prepare=True) == 0 and f.run(qb) == 0
    qb.rows[0]['seeding_time'] = 336 * 3600
    assert f.run(qb) == 0 and f.run(qb) == 1
    assert qb.deletions == [['a'*40]] and (f.root/'a').exists()


def test_executor_uses_idle_condition_and_records_actual_reason(run_cleanup):
    f = run_cleanup
    f.plugin._global_inactive_hours = 48
    qb = FakeQB([dict(torrent('a', hours=2, size=600 * GIB), last_activity=1)])
    assert f.run(qb, prepare=True) == 0 and f.run(qb) == 1
    assert '连续未活动达到 48 小时' in f.records['a'*40]['delete_reason']


def test_below_high_watermark_never_deletes(run_cleanup):
    f = run_cleanup
    qb = FakeQB([torrent('a', size=549 * GIB)])
    assert f.run(qb, prepare=True) == 0 and f.run(qb) == 0
    assert not qb.deletions and f.data['guard_last_run']['status'] == 'below_threshold'


def test_capacity_cycle_stops_at_low_watermark(run_cleanup):
    f = run_cleanup
    qb = FakeQB([torrent(str(i), hours=200 + i) for i in range(6)])
    assert not f.run(qb, prepare=True, mode='reclaim') and not qb.deletions
    assert f.run(qb, mode='reclaim') == 2
    assert len(qb.rows) == 4 and len(list(f.root.iterdir())) == 4
    assert f.data['guard_last_run']['status'] == 'target_reached'


def test_high_capacity_does_not_override_minimum(run_cleanup):
    f = run_cleanup
    qb = FakeQB([torrent('a', hours=1, size=600 * GIB)])
    assert f.run(qb, prepare=True) == 0 and f.run(qb) == 0
    assert not qb.deletions and f.data['guard_last_run']['status'] == 'no_eligible_group'


@pytest.mark.parametrize('change', ['missing','readded','unknown','active','paused','hold','unselected','shared','hr','off','identity','temp'])
def test_final_guards(run_cleanup, change):
    f = run_cleanup
    qb = FakeQB([torrent('a', size=600 * GIB)])
    assert f.run(qb, prepare=True, mode='reclaim') == 0
    row = qb.rows[0]
    if change == 'missing':
        f.records.clear()
    elif change == 'readded':
        row.update(added_on=5000)
    elif change == 'unknown':
        f.records['a'*40].pop('hr_verified')
    elif change == 'active':
        row.update(upspeed=444)
    elif change == 'paused':
        row.update(state='stoppedUP')
    elif change == 'hold':
        row['tags'] += ',勿删'
    elif change == 'unselected':
        qb.files['a'*40][0]['priority'] = 0
    elif change == 'shared':
        (f.root/'another').hardlink_to(f.root/'a')
    elif change == 'hr':
        f.verdict.return_value = {'can_transfer':False}
    elif change == 'off':
        f.plugin._enabled = False
    elif change == 'identity':
        (f.root/'a').unlink()
        (f.root/'a').write_bytes(b'z'*600*1024)
    elif change == 'temp':
        (f.root/'a.!qB').write_bytes(b'partial')
    assert f.run(qb, mode='reclaim') == 0 and not qb.deletions and (f.root/'a').exists()


def test_new_young_reseed_before_delete_aborts(run_cleanup):
    f = run_cleanup
    qb = FakeQB([torrent('a', size=600 * GIB)])
    f.run(qb, prepare=True)
    qb.rows.append(torrent('b'*40, 1, '辅种', size=600 * GIB))
    qb.files['b'*40] = copy.deepcopy(qb.files['a'*40])
    assert not f.run(qb) and not qb.deletions


def test_failed_delete_stops_further_groups(run_cleanup):
    f = run_cleanup
    qb = FakeQB([torrent(str(i), hours=200+i) for i in range(6)])
    f.run(qb, prepare=True)
    qb.torrents_delete = MagicMock()
    with pytest.raises(RuntimeError):
        f.run(qb)
    assert f.data['guard_pending'] and not f.run(qb)
    assert qb.torrents_delete.call_count == 1


def test_shared_old_group_reported_but_never_removed_as_group(run_cleanup):
    f = run_cleanup
    qb = FakeQB([torrent('a', size=600*GIB), torrent('b', 300, '辅种', size=600*GIB)])
    qb.files['b'] = copy.deepcopy(qb.files['a'])
    assert not f.run(qb, prepare=True) and not f.run(qb)
    assert not qb.deletions and len(f.data['guard_last_run']['shared']) == 1


def test_preview_never_writes_downloader(run_cleanup):
    f = run_cleanup
    qb = FakeQB([torrent('a', size=600*GIB)])
    assert not f.run(qb, prepare=True, mode='preview') and not f.run(qb, mode='preview')
    assert not qb.deletions and (f.root/'a').exists()
    assert f.data['guard_last_run']['status'] == 'preview'


def test_snapshot_rejects_path_traversal():
    qb = FakeQB([torrent('a')])
    qb.files['a'][0]['name'] = '../a'
    with pytest.raises(ValueError):
        guard.snapshot(qb)






def test_configured_affiliate_tag_protects_entire_shared_group():
    rows = [torrent('a'), torrent('b', tags='我的辅种')]
    files = {'a': [file('/shared')], 'b': [file('/shared')]}
    assert not _plan(rows, files, protected_tags={'我的辅种'})['groups']
    assert _plan(rows, files, protected_tags=set())['groups']





def test_hr_affiliate_uses_global_and_each_shared_owner_passes_separately():
    rows=[torrent('a',hours=200),torrent('b',hours=100,tags='辅种')]
    fs={'a':[file('/shared')], 'b':[file('/shared')]}
    kwargs=dict(hr_tags={'辅种'},policy={'hr_seed_time':168},task_policies={'a':[{'min_seed_hours':168,'inactive_hours':0,'protected_tags':set()}]})
    assert not _plan(rows,fs,**kwargs)['groups']
    rows[1]['seeding_time']=168*3600
    assert _plan(rows,fs,**kwargs)['groups']
    rows[1]['tags']='辅种,勿删'
    assert not _plan(rows,fs,protected_tags={'勿删'},**kwargs)['groups']





@pytest.mark.parametrize('label',['H&R','H&R待核验','我的HR'])
def test_helper_labels_block_even_with_task_override(label):
    row=torrent('a',hours=999,tags='刷流,'+label)
    kwargs=dict(always_protected_tags={label},task_policies={'a':[{'min_seed_hours':1,'inactive_hours':0,'protected_tags':set()}]})
    assert not _plan([row],{'a':[file('/a')]},**kwargs)['groups']
    row['tags']='刷流,辅种'
    assert _plan([row],{'a':[file('/a')]},**kwargs)['groups']

def test_legacy_hr_decision_cannot_strip_present_protection():
    row=torrent('a',hours=999,tags='刷流,H&R')
    assert not _plan([row],{'a':[file('/a')]},always_protected_tags={'H&R'},hr_decisions={'a':{'allow':True,'managed':True,'owned_tags':['H&R']}})['groups']


def reclaim_fixture(f):
    qb = FakeQB([torrent('a', size=600 * GIB)])
    assert f.run(qb, prepare=True, mode='reclaim') == 0
    assert 'a' * 40 in f.data['guard_last_run']['reviewed']
    return qb


@pytest.mark.parametrize('change', [
    {'seeding_time': 168 * 3600 - 1}, {'last_activity': 2_000_000_000}, {'last_activity': 0},
    {'completion_on': 2_000_000_000}, {'completion_on': 0}, {'completion_on': 999},
    {'state': 'uploading'}, {'state': 'forcedUP'}, {'state': 'pausedUP'}, {'state': 'stoppedDL'},
    {'state': 'stalledDL', 'amount_left': 100, 'progress': 0.8, 'completion_on': -1},
    {'num_leechs': 1}, {'num_seeds': 1}, {'num_incomplete': 1}, {'num_incomplete': -1},
    {'upspeed': None}, {'num_leechs': False}, {'dlspeed': 1}, {'force_start': True}, {'force_start': None},
    {'uploaded': None}, {'completed': 12}, {'progress': True}, {'total_size': 0},
    {'category': 'changed'}, {'tags': '刷流,刷流任务,已整理,临时人工标签'},
])
def test_permanent_capacity_requires_full_quiet_seed(run_cleanup, change):
    f = run_cleanup
    qb = reclaim_fixture(f)
    qb.rows[0].update(change)
    f.task.seed_ratio = 0.1
    qb.rows[0]['ratio'] = 5
    for _ in range(2):
        assert not f.run(qb, mode='reclaim')
    assert not qb.deletions and not f.data['guard_last_run']['reviewed']
    assert (f.root / 'a').exists()


@pytest.mark.parametrize('change', [
    {}, {'fresh': False}, {'valid_until': 2_000_000_000}, {'state': 'unknown'},
    {'can_transfer': False}, {'can_reclaim': False}, {'can_reclaim': 1}, {'valid_until': float('nan')},
])
def test_permanent_capacity_requires_fresh_personal_release(run_cleanup, change):
    f = run_cleanup
    qb = reclaim_fixture(f)
    if change:
        f.verdict.return_value.update(change)
    else:
        # 即便刷流记录标注无考核，缺少助手的有效个人结论也不能回收。
        f.verdict.return_value = None
    assert not f.run(qb, mode='reclaim')
    assert not qb.deletions and not f.data['guard_last_run']['reviewed']


@pytest.mark.parametrize('trackers', [
    [], [dict(tier=-1)], [dict(tier=0, status=4, num_leeches=0)],
    [dict(tier=0, status=2, num_leeches=-1)], [dict(tier=0, status=2)],
    [dict(tier=0, status=2, num_leeches=0), dict(tier=1, status=2, num_leeches=1)],
])
def test_permanent_capacity_holds_unknown_or_live_tracker(run_cleanup, trackers):
    f = run_cleanup
    qb = reclaim_fixture(f)
    qb.trackers = trackers
    assert not f.run(qb, mode='reclaim')
    assert not qb.deletions and not f.data['guard_last_run']['reviewed']


def test_permanent_capacity_requires_distinct_review_and_stable_counters(run_cleanup):
    f = run_cleanup
    qb = reclaim_fixture(f)
    f.verdict.return_value['state'] = 'released'
    qb.rows[0]['uploaded'] += 1
    assert not f.run(qb, mode='reclaim')
    assert not f.run(qb, mode='reclaim', elapsed=guard.REVIEW_GAP_SECONDS - 1)
    assert not qb.deletions
    assert f.run(qb, mode='reclaim', elapsed=1) == 1
    assert not (f.root / 'a').exists()


def test_permanent_capacity_holds_missing_inactivity_and_reconsiders_override(run_cleanup):
    f = run_cleanup
    qb = reclaim_fixture(f)
    f.plugin._global_inactive_hours = None
    assert not f.run(qb, mode='reclaim') and not f.data['guard_last_run']['reviewed']
    f.task.seed_inactivetime = 60
    assert not f.run(qb, mode='reclaim')
    assert f.run(qb, mode='reclaim') == 1


@pytest.mark.parametrize('field,value', [
    ('flow_added_at', None), ('flow_hold', {'reason': '人工接管'}), ('deleted', True),
])
def test_permanent_capacity_holds_changed_ownership(run_cleanup, field, value):
    f = run_cleanup
    qb = reclaim_fixture(f)
    f.records['a' * 40][field] = value
    assert not f.run(qb, mode='reclaim') and not f.data['guard_last_run']['reviewed']


def test_permanent_capacity_does_not_apply_previous_preview(run_cleanup):
    f = run_cleanup
    qb = reclaim_fixture(f)
    assert not f.run(qb, mode='preview')
    assert not f.run(qb, mode='reclaim') and not qb.deletions
    assert f.run(qb, mode='reclaim') == 1


@pytest.mark.parametrize('change', ['off', 'hash', 'upload', 'peer', 'tracker', 'revoke'])
def test_permanent_capacity_rechecks_after_slow_cross_client_scan(run_cleanup, change):
    from app.plugins.brushflow import file_guard
    f = run_cleanup
    qb = reclaim_fixture(f)
    original = file_guard.download_references
    scans = []

    def scan(*args, **kwargs):
        refs, complete = original(*args, **kwargs)
        scans.append(True)
        if len(scans) == 2:
            if change == 'off':
                f.plugin._global_proxy_delete = False
            elif change == 'hash':
                kwargs['owners']['path:/new'] = {('other_client', 'a' * 40)}
            elif change == 'upload':
                qb.rows[0]['uploaded'] += 1
            elif change == 'peer':
                qb.rows[0]['num_leechs'] = 1
            elif change == 'tracker':
                qb.trackers[-1]['num_leeches'] = 1
            elif change == 'revoke':
                f.verdict.return_value['can_reclaim'] = False
        return refs, complete

    with patch.object(file_guard, 'download_references', side_effect=scan):
        assert not f.run(qb, mode='reclaim')
    assert len(scans) == 2 and not qb.deletions and (f.root / 'a').exists()


@pytest.mark.parametrize('event', ['new_owner', 'same_hash', 'hardlink', 'mode_change'])
def test_permanent_capacity_rechecks_ownership_after_retirement(run_cleanup, event):
    f = run_cleanup
    qb = reclaim_fixture(f)
    delete = qb.torrents_delete
    row = copy.deepcopy(qb.rows[0])

    def retire(**kwargs):
        delete(**kwargs)
        if event == 'new_owner':
            qb.rows.append(dict(row, hash='b' * 40, tags='辅种'))
            qb.files['b' * 40] = qb.files['a' * 40]
        elif event == 'same_hash':
            qb.rows.append(dict(row, added_on=654321))
        elif event == 'hardlink':
            (f.root / 'shared').hardlink_to(f.root / 'a')
        else:
            f.plugin._global_cleanup_mode = 'preview'

    qb.torrents_delete = retire
    if event == 'same_hash':
        with pytest.raises(RuntimeError, match='无法确认'):
            f.run(qb, mode='reclaim')
        assert f.data['guard_pending']
    else:
        assert f.run(qb, mode='reclaim') == 1
        assert f.data['guard_last_run']['status'] == 'files_held'
    assert (f.root / 'a').exists()


@pytest.mark.parametrize('change', ['selection', 'category', 'connection', 'switch', 'renamed'])
def test_permanent_capacity_rechecks_after_persisting_intent(run_cleanup, change):
    f = run_cleanup
    qb = reclaim_fixture(f)
    save = f.plugin.save_data

    def save_and_change(key, value):
        save(key, value)
        if key != 'guard_pending' or not value:
            return
        if change == 'selection':
            qb.files['a' * 40][0]['priority'] = 0
        elif change == 'category':
            qb.rows[0]['category'] = '私人'
        elif change == 'connection':
            qb.rows[0]['num_seeds'] = 1
        elif change == 'switch':
            f.plugin._global_cleanup_mode = 'preview'
        elif change == 'renamed':
            qb.files['a' * 40][0]['name'] = 'another'

    f.plugin.save_data = save_and_change
    assert not f.run(qb, mode='reclaim') and not qb.deletions
    assert f.data['guard_pending'] == {} and (f.root / 'a').exists()


def iyuu_fixture(f, monkeypatch, count=1):
    from app.db.oper import site as dbsite
    task = SimpleNamespace(id=7, domain="aff.example", is_active=True)
    monkeypatch.setattr(dbsite, 'SiteOper', lambda: SimpleNamespace(list=lambda: [task]))
    f.plugin._global_iyuu_reclaim = True
    f.plugin._global_delete_except_tags = '保留,辅种,勿删,H&R'
    main = torrent('d', size=600 * GIB)
    rows = [main]
    members = list('abc')[:count]
    for key in members:
        rows.append(dict(main, hash=key, tags='已整理,辅种', seeding_time=14, state='queuedUP'))
    qb = FakeQB(rows)
    qb.trackers[-1]['url'] = 'https://tracker.aff.example/SECRET'
    cache = {('IYUUAutoSeed','d'*40):[dict(downloader='qb',torrents=[k*40 for k in members])]}
    original_read = f.plugin.get_data
    f.plugin.get_data = lambda key, plugin_id=None: cache.get((plugin_id,key)) if plugin_id else original_read(key)
    return qb, cache


@pytest.mark.parametrize('count', [1,2,3])
def test_group_retires_secondaries_then_main_once(run_cleanup,monkeypatch,count):
    f=run_cleanup
    qb,_=iyuu_fixture(f,monkeypatch,count)
    assert not f.run(qb,prepare=True,mode='reclaim')
    assert (f.root/'d').exists() and not qb.deletions
    assert not f.run(qb,mode='reclaim',elapsed=45)
    assert f.run(qb,mode='reclaim',elapsed=16)==1
    assert not (f.root/'d').exists()
    assert qb.deletions==[[k*40]for k in 'abc'[:count]+'d']
    assert f.records['d'*40]['deleted'] is True
    report=f.data['guard_last_run']
    assert report['deleted'][0]['reclaimed_bytes']==600*1024
    assert report['after_gb']==0 and 'SECRET' not in str(report)


@pytest.mark.parametrize('change', ['pause','upload','unknown','labels','identity','protected','switch','tracker',
                                     'link','selection','changed_counter','added_member','removed_site'])
def test_group_changed_review_never_retires(run_cleanup,monkeypatch,change):
    f=run_cleanup
    qb,cache=iyuu_fixture(f,monkeypatch)
    assert not f.run(qb,prepare=True,mode='reclaim')
    assert f.data['guard_last_run']['reviewed']
    child=qb.rows[1]
    if change=='pause':child['state']='stoppedUP'
    if change=='upload':child['upspeed']=5
    if change=='labels':child['tags']+=',保留'
    if change=='unknown':cache.clear()
    if change=='identity':child['added_on']-=100
    if change=='protected':child['tags']+=',H&R'
    if change=='switch':f.plugin._global_iyuu_reclaim=False
    if change=='tracker':qb.trackers[-1]['num_leeches']=2
    if change=='link':(f.root/'other').hardlink_to(f.root/'d')
    if change=='selection':qb.files['a'*40][0]['priority']=0
    if change=='changed_counter':child['uploaded']+=100
    if change=='removed_site':
        f.verdict.side_effect=lambda *args:dict(f.verdict.return_value, can_reclaim=args[-1]!=[7])
    if change=='added_member':
        qb.rows.append(dict(child,hash='c'*40))
        qb.files['c'*40]=qb.files['a'*40]
    assert not f.run(qb,mode='reclaim')
    assert not qb.deletions and (f.root/'d').exists()


@pytest.mark.parametrize('change', ['hold','new_task','traffic','disable','partial','readded','revoked'])
def test_group_interrupted_preserves_files(run_cleanup,monkeypatch,change):
    f=run_cleanup
    qb,cache=iyuu_fixture(f,monkeypatch,2)
    assert not f.run(qb,prepare=True,mode='reclaim')
    delete=qb.torrents_delete
    def replace(**kwargs):
        primary=qb.rows[0]
        if change=='partial':
            return
        delete(**kwargs)
        if change=='hold':primary['tags']+=',保留'
        if change=='traffic':qb.rows[-1]['num_leechs']=1
        if change=='disable':f.plugin._global_iyuu_reclaim=False
        if change=='revoked':cache.clear()
        if change=='new_task':qb.rows.append(dict(primary,hash='e'*40))
        if change=='readded':qb.rows.append(dict(primary,hash='a'*40))
    qb.torrents_delete=replace
    if change in ('partial','readded'):
        with pytest.raises(RuntimeError,match='无法确认'):
            f.run(qb,mode='reclaim')
        assert f.data['guard_pending']
        assert not f.run(qb,mode='reclaim')
    else:
        assert not f.run(qb,mode='reclaim')
        assert f.data['guard_last_run']['partial']['retired']==['a'*40]
    assert not f.records['d'*40]['deleted'] and (f.root/'d').exists()


def test_real_policy_preview_is_non_qualifying(run_cleanup,monkeypatch):
    f=run_cleanup
    qb,_=iyuu_fixture(f,monkeypatch)
    assert not f.run(qb,prepare=True,mode='reclaim',dry_run=True)
    assert f.plugin._manual_capacity['groups'][0]['members']==['a'*40]
    assert not f.data and not qb.deletions
    assert not f.run(qb,mode='reclaim')
    saved=copy.deepcopy(f.data)
    assert not f.run(qb,mode='reclaim',dry_run=True)
    assert saved==f.data and not qb.deletions
    assert f.run(qb,mode='reclaim')==1


@pytest.mark.parametrize('change',['host','earlier','downloaded'])
def test_changed_iyuu_owner_at_final_check(run_cleanup,monkeypatch,change):
    f=run_cleanup
    qb,_=iyuu_fixture(f,monkeypatch)
    assert not f.run(qb,prepare=True,mode='reclaim')
    if change=='host':
        save=f.plugin.save_data
        def switch(key,value):
            save(key,value)
            if key=='guard_pending' and value:
                qb.trackers[-1]['url']='https://second.aff.example/announce'
        f.plugin.save_data=switch
    if change=='earlier':qb.rows[1]['added_on']=999
    if change=='downloaded':qb.rows[1]['tags']='已整理'
    assert not f.run(qb,mode='reclaim')
    assert not qb.deletions and (f.root/'d').exists()
    if change!='host':
        assert not f.run(qb,mode='reclaim') and not qb.deletions


def test_group_exemption_revoked_after_preflight_before_first_exit(run_cleanup, monkeypatch):
    f = run_cleanup
    qb, _ = iyuu_fixture(f, monkeypatch)
    granted = True
    def answer(*args):
        if args[-1] == [7]:
            return dict(f.verdict.return_value, exempt=granted, can_reclaim=granted)
        return f.verdict.return_value
    f.verdict.side_effect = answer
    assert not f.run(qb, prepare=True, mode='reclaim')
    assert f.data['guard_last_run']['reviewed']
    save = f.plugin.save_data
    def revoke(key, value):
        nonlocal granted
        save(key, value)
        if key == 'guard_pending' and value:
            granted = False
    f.plugin.save_data = revoke
    assert not f.run(qb, mode='reclaim')
    assert not granted and not qb.deletions and (f.root/'d').exists()
    assert f.data['guard_pending'] == {} and f.data['guard_last_run']['status'] == 'changed'


def test_minimum_retention_covers_newest_affiliate_even_if_main_is_old():
    now = 2_000_000_000
    cutoff = now - 48 * 3600
    primary = dict(torrent("a"), added_on=1, completion_on=100, ratio=100)
    affiliate = dict(torrent("b", tags="辅种"), added_on=cutoff, completion_on=cutoff + 1)
    rows = [primary, affiliate]
    files = {h: [file("/shared")] for h in ("a", "b")}
    def run(hours=48):
        return _plan(rows, files, min_retention_hours=hours, now=now, iyuu_owners={"a"},
                     policy={"seed_ratio": 1}, protected_tags={"辅种"})
    assert run()["skipped"] == {"辅种最低保留期未满 48 小时": 1}
    assert run()["skip_details"] == [dict(name="a", hash="a", member_name="b", member_hash="b",
                                          reason="辅种最低保留期未满 48 小时", progress="已保留 47/48 小时")]
    assert run(0)["groups"]
    affiliate["completion_on"] = cutoff
    assert run()["groups"]
    affiliate["added_on"] = cutoff + 1
    assert not run()["groups"]


@pytest.mark.parametrize("patch", [dict(added_on=None), dict(completion_on=-1), dict(completion_on=True),
                                     dict(completion_on=2_000_000_001), dict(added_on=0), dict(progress=0.4)])
def test_retention_holds_when_complete_times_uncertain(patch):
    row = dict(torrent("a"), added_on=1, completion_on=2)
    row.update(patch)
    assert guard.retention_reason(row, 48, 2_000_000_000) == "加入或完成时间待核验"


@pytest.mark.parametrize("mode", ["retire", "reclaim"])
def test_retention_cannot_be_bypassed_by_capacity_or_earlier_pass(mode, run_cleanup):
    f = run_cleanup
    qb = FakeQB([torrent("a", size=560 * GIB)])
    f.plugin._global_min_retention_hours = 0
    f.run(qb, prepare=True, mode=mode)
    assert f.data["guard_last_run"]["reviewed"]
    f.plugin._global_min_retention_hours = 72
    qb.rows[0]["completion_on"] = 2_000_000_000 - 48 * 3600
    f.run(qb, mode=mode)
    report = f.data["guard_last_run"]
    assert report["min_retention_hours"] == 72
    assert report["skipped"] == {"主种最低保留期未满 72 小时": 1}
    assert report["skip_details"][0]["progress"] == "已保留 48/72 小时"
    assert not report["reviewed"] and not qb.deletions
    f.run(qb, mode=mode, elapsed=24 * 3600)
    assert not qb.deletions
    f.run(qb, mode=mode)
    assert qb.deletions == [["a" * 40]]


def test_retention_is_not_a_cleanup_trigger():
    old = dict(torrent("a", hours=3), added_on=1, completion_on=100)
    assert not _plan([old], {"a": [file("/a")]}, min_retention_hours=48, now=300000)["groups"]


@pytest.mark.parametrize('block', [None, 'upload', 'download', 'missing', 'main', 'manual',
                                   'changed', 'no_history', 'recent', 'hr', 'off', 'pending'])
def test_zero_iyuu_age_is_independent_only_for_verified_inactive_members(run_cleanup, monkeypatch, block):
    f = run_cleanup
    qb, cache = iyuu_fixture(f, monkeypatch)
    f.plugin._global_min_retention_hours = 48
    f.plugin._global_iyuu_grace_hours = 6
    assert not f.run(qb, prepare=True, mode='reclaim', elapsed=0)
    primary, affiliate = qb.rows
    added = 2_000_000_000 - 6 * 3600
    affiliate.update(added_on=added - 10, completion_on=added, last_activity=added, downloaded=0, uploaded=0)
    if block == 'main':
        primary['completion_on'] = added
    if block == 'upload':
        affiliate['uploaded'] = 1
    if block == 'download':
        affiliate['downloaded'] = 1
    if block == 'missing':
        affiliate['downloaded'] = False
    if block == 'manual':
        affiliate['tags'] = '已整理'
    if block == 'no_history':
        cache.clear()
    if block == 'recent':
        affiliate['completion_on'] += 120
    if block == 'hr':
        affiliate['tags'] += ', H&R'
    if block == 'off':
        f.plugin._global_iyuu_grace_hours = 0
    if block == 'pending':
        f.verdict.return_value['can_reclaim'] = False
    assert not f.run(qb, mode='reclaim', elapsed=0)
    if block == 'changed':
        f.plugin._global_iyuu_grace_hours = 48
    assert f.run(qb, mode='reclaim', elapsed=61) == int(block is None)
    assert qb.deletions == ([['a'*40], ['d'*40]] if block is None else [])


@pytest.mark.parametrize('case,expected', [
    ('primary_idle', '主种连续闲置 2/48 小时'),
    ('affiliate_idle', '辅种连续闲置 3/48 小时'),
    ('activity_missing', '主种连续闲置时间待核验'),
    ('queue', '排队主种自完成起已保留 80/168 小时'),
    ('queue_keep', '排队主种按设置始终保留'),
    ('seeding', '主种累计做种 100/168 小时'),
    ('stale_hr', '主种个人考核结果缺失或已过期'),
    ('hold_hr', '主种个人考核尚未放行回收'),
    ('tag', '主种有手动保护标签'),
    ('affiliate_tag', '辅种存在保护标签'),
])
def test_group_reports_the_blocking_task_and_timer(case, expected, run_cleanup, monkeypatch):
    f = run_cleanup
    qb, _ = iyuu_fixture(f, monkeypatch)
    f.plugin._global_min_retention_hours = 48
    f.plugin._global_min_seed_hours = 0
    assert not f.run(qb, mode='reclaim', prepare=True, dry_run=True, elapsed=0)
    main, member = qb.rows
    now = 2_000_000_000
    if case == 'primary_idle':
        main['last_activity'] = now - 2*3600 - 599
    if case == 'affiliate_idle':
        member['last_activity'] = now - 3*3600
    if case == 'activity_missing':
        main['last_activity'] = 0
    if case.startswith('queue'):
        main.update(state='queuedUP', completion_on=now-80*3600)
        f.plugin._global_queued_retention_hours = 0 if case == 'queue_keep' else 168
    if case == 'seeding':
        f.plugin._global_min_seed_hours = 168
        main['seeding_time'] = 100*3600
    if case == 'stale_hr':
        f.verdict.return_value.update(fresh=False)
    if case == 'hold_hr':
        f.verdict.return_value.update(can_reclaim=False, state='protected')
    if case == 'tag':
        main['tags'] += ',勿删'
    if case == 'affiliate_tag':
        member['tags'] += ',H&R'
    assert not f.run(qb, mode='reclaim', elapsed=0)
    report = f.data['guard_last_run']
    assert report['skipped'] == {expected: 1}
    detail, = report['skip_details']
    assert detail['reason'] == expected and detail['hash'] == main['hash']
    assert detail.get('member_hash') == (member['hash'] if case.startswith('affiliate') else None)
    assert not report['reviewed'] and not qb.deletions


def test_skip_details_do_not_save_urls_paths_or_unbounded_rows():
    rows = [dict(torrent(str(i)), name='https://example.org/SECRET', added_on=10, completion_on=10)
            for i in range(270)]
    plan = _plan(rows, {r['hash']: [file('/data/SECRET/'+r['hash'])] for r in rows},
                 min_retention_hours=48, now=12)
    assert plan['skipped'] == {'主种最低保留期未满 48 小时': 270}
    assert len(plan['skip_details']) == 256
    assert 'SECRET' not in str(plan)
