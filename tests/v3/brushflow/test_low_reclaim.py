"""完整回放容量清理，只操作临时目录和本地下载器替身。"""
from unittest.mock import patch

import pytest

from app.plugins.brushflow import yield_stats
from app.plugins.brushflow.admission import SpaceRequest
from app.plugins.brushflow.demand import DemandWindow
from tests.v3.brushflow.test_guarded_cleanup import FakeQB, GIB, iyuu_fixture, run_cleanup, torrent

NOW = 2_000_000_000
HOUR = 3600


def fixture(f, monkeypatch, count=0, uploader=0):
    if count:
        qb, _ = iyuu_fixture(f, monkeypatch, count)
    else:
        qb = FakeQB([torrent('d', size=600 * GIB)])
        qb.trackers[-1]['url'] = 'https://tracker.example/PRIVATE'
    assert f.run(qb, prepare=True, mode='reclaim', elapsed=0, dry_run=True) == 0
    p = f.plugin
    p._global_low_yield_reclaim = True
    p._global_low_yield_mib = 1
    p._global_inactive_hours = 24
    p._global_min_seed_hours = 0
    p._global_min_retention_hours = 48
    for r in qb.rows:
        r.update(state='stalledUP', last_activity=NOW-40*HOUR)
    rows = {r['hash']:r for r in qb.rows}
    groups = [dict(hash='d'*40, hashes=list(rows), site='site', size=qb.rows[0]['total_size'])]
    for hour in range(-24, 1):
        if hour == -8:
            qb.rows[uploader]['uploaded'] += 3000
            qb.rows[uploader]['last_activity'] = NOW - 8*HOUR
        assert yield_stats.sample(p, 'qb', rows, groups, NOW+hour*HOUR)
    return qb


@pytest.mark.parametrize('count,uploader', [(0, 0), (1, 0), (2, 1)])
def test_small_only_after_two_stable_rounds(run_cleanup, monkeypatch, count, uploader):
    f = run_cleanup
    qb = fixture(f, monkeypatch, count, uploader)
    assert not f.run(qb, mode='reclaim', dry_run=True)
    assert 'guard_last_run' not in f.data
    assert not f.run(qb, mode='reclaim')
    report = f.data['guard_last_run']
    assert report['groups'][0]['low_yield'] is True
    assert not f.run(qb, mode='reclaim', elapsed=59)
    assert not qb.deletions
    assert f.run(qb, mode='reclaim', elapsed=1) == 1
    assert qb.deletions == [[k*40] for k in 'ab'[:count]+'d']
    assert '小额上传' in f.records['d'*40]['delete_reason']
    assert not (f.root/'d').exists()


@pytest.mark.parametrize('case', ['disabled','zero','override','young','hr','hr_aux','queued','threshold',
                                    'no_data','members','traffic','connection','recent','tracker','link','counter'])
def test_small_never_bypasses_protection(run_cleanup, monkeypatch, case):
    f = run_cleanup
    qb = fixture(f, monkeypatch, 1, 1)
    p = f.plugin
    assert not f.run(qb, mode='reclaim')
    assert f.data['guard_last_run']['reviewed']
    if case == 'disabled':
        p._global_low_yield_reclaim = False
    elif case == 'zero':
        p._global_low_yield_mib = 0
    elif case == 'override':
        f.task.seed_inactivetime = 24*60
    elif case == 'young':
        qb.rows[0]['completion_on'] = NOW-47*HOUR
    elif case == 'hr':
        f.verdict.return_value['can_reclaim'] = False
    elif case == 'hr_aux':
        qb.rows[1]['tags'] += ',H&R'
    elif case == 'queued':
        qb.rows[0]['state'] = 'queuedUP'
    elif case == 'threshold':
        p._global_low_yield_mib = 2
    elif case == 'no_data':
        f.data.pop(yield_stats.KEY)
    elif case == 'members':
        f.data[yield_stats.KEY]['groups'][0]['hashes'] = ['d'*40]
    elif case == 'traffic':
        qb.rows[1]['uploaded'] += 1
    elif case == 'connection':
        qb.rows[0]['num_seeds'] = 1
    elif case == 'recent':
        qb.rows[1]['last_activity'] = NOW-5*HOUR
    elif case == 'tracker':
        qb.trackers[-1]['status'] = 4
    elif case == 'link':
        (f.root/'second-ref').hardlink_to(f.root/'d')
    elif case == 'counter':
        qb.rows[0]['downloaded'] += 1
    assert not f.run(qb, mode='reclaim')
    assert not qb.deletions and (f.root/'d').exists()


@pytest.mark.parametrize('when', ['planning','exit'])
def test_even_expired_demand_cannot_use_short_idle(run_cleanup, monkeypatch, when):
    f = run_cleanup
    qb = fixture(f, monkeypatch, 1)
    assert not f.run(qb, mode='reclaim')
    save = f.plugin.save_data
    def change(key, value):
        save(key, value)
        if key == 'guard_pending' and value:
            qb.trackers[-1]['num_leeches'] = 1
    if when == 'exit':
        f.plugin.save_data = change
    else:
        qb.trackers[-1]['num_leeches'] = 1
    with patch.object(DemandWindow, 'reason', return_value=''):
        assert not f.run(qb, mode='reclaim')
    assert not qb.deletions and (f.root/'d').exists()


def test_low_reclaim_only_when_capacity_needed(run_cleanup, monkeypatch):
    f = run_cleanup
    qb = fixture(f, monkeypatch)
    f.plugin._global_delete_size_range = '700-800'
    f.plugin._global_on_demand_cleanup = True
    assert not f.run(qb, mode='reclaim')
    assert f.data['guard_last_run']['status'] == 'below_threshold'
    req = SpaceRequest(600*1024, 20*1024, 610*1024, lambda: True, lambda: 10*1024)
    assert not f.run(qb, mode='reclaim', request=req)
    assert not qb.deletions
    assert f.run(qb, mode='reclaim', request=req) == 1
    assert req.reclaimed == 600*1024
