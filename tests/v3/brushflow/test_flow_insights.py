"""只在内存中回放 qB、站点列表和插件记录。"""
from types import SimpleNamespace as NS

import pytest

from app.plugins.brushflow import flow_insights as ui, yield_stats as stats
from app.plugins.brushflow.admission import SpaceRequest
from app.plugins.brushflow.guarded_cleanup import shared_rows
from app.plugins.brushflow.selection import coverage, ordered
from app.plugins.brushflow.yield_stats import DAY, HOUR, GIB

START = 1800000000
M, A = 'b' * 40, 'a' * 40


def test_priority_keeps_time_order_for_missing_ties_and_every_fifth_add():
    items = [NS(peers=0, seeders=3), NS(peers=True, seeders=1), NS(peers='6', seeders=2),
             NS(peers=10, seeders=4), NS(peers=3, seeders=10), NS(peers=-1)]
    assert coverage(items) == dict(total=6, peers_positive=3, seeders_positive=5, usable=3)
    assert list(ordered(items, False, lambda: 2)) == items
    assert list(ordered(items, True, lambda: 2)) == [items[i] for i in (2, 3, 4, 0, 1, 5)]
    count = 3
    gen = ordered(items, True, lambda: count)
    assert next(gen) is items[2]
    count += 1
    assert next(gen) is items[0]
    assert next(gen) is items[1]  # 上一颗未通过筛选，没有消耗一次新增
    count += 1
    assert list(gen) == [items[i] for i in (3, 4, 5)]
    assert list(ordered(items[:2], True, lambda: 0)) == items[:2]


@pytest.fixture
def flow():
    task = NS(id='a', name='站点', enabled=True, downloader='Flow', site_id=1, brush_tag='刷流-站点',
              demand_priority=False)
    store = {'torrents': {M: dict(time=START-3*DAY, task_id='a', site=1)},
             'runs': [dict(started_at='t', demand_counts=coverage([]))]}
    plugin = NS(_global_min_retention_hours=48, _global_inactive_hours=24, _global_iyuu_grace_hours=6,
                _global_stale_demand_hours=48, _task_configs={'a': task}, get_data=store.get,
                save_data=store.__setitem__, _get_task_data=lambda t, k: store[k])
    r = dict(name='film', total_size=GIB, added_on=START-3*DAY, completion_on=START-2*DAY, progress=1,
             state='stalledUP', last_activity=START-36*HOUR, amount_left=0, uploaded=0, downloaded=0,
             upspeed=0, dlspeed=0, num_incomplete=0, num_seeds=0, num_leechs=0)
    rows = {M: dict(r, tags='刷流, 刷流-站点'), A: dict(r, tags='辅种')}
    files = {k: [dict(path='file', size=GIB)] for k in rows}
    return plugin, rows, files, store


def grouped(p, rows, files):
    return ui.groups_for(p, 'Flow', rows, files, shared_rows(rows, files))


def test_dual_clock_and_new_zero_traffic_aux_do_not_reset_main(flow):
    p, rows, files, _ = flow
    rows[A].update(added_on=START-HOUR, completion_on=START-HOUR, last_activity=START-HOUR)
    g, = grouped(p, rows, files)
    assert g['eta'] == START + 5*HOUR == g['hold_until']
    rows[M]['last_activity'] = START-5*HOUR
    assert grouped(p, rows, files)[0]['eta'] == START+19*HOUR
    p._task_configs['a'].seed_inactivetime = 8*60
    assert grouped(p, rows, files)[0]['eta'] == START+5*HOUR
    rows[A]['uploaded'] = 1
    assert grouped(p, rows, files)[0]['eta'] == START+47*HOUR


def test_identity_exclusion_and_partially_shared_files(flow):
    p, rows, files, store = flow
    assert not ui.groups_for(p, 'Archive', rows, files, [])
    store['torrents'][M]['time'] -= 181
    assert not grouped(p, rows, files)
    store['torrents'][M]['time'] += 181
    rows[A]['tags'] = '刷流'
    assert not grouped(p, rows, files)
    rows[A]['tags'] = '辅种'
    files[A].append(dict(path='other', size=1))
    assert not grouped(p, rows, files)


def test_sampling_no_write_from_api_and_only_rank_identical_full_groups(flow, monkeypatch):
    p, rows, files, db = flow
    end = START + DAY
    monkeypatch.setattr(stats.time, 'time', lambda: end)
    ready = [dict(hashes=[A, M], main=M, bytes=GIB)]
    for hour in range(25):
        rows[A]['uploaded'] = min(hour, 12)*100
        ui.record(p, 'Flow', rows, files, shared_rows(rows, files), START+hour*HOUR)
        if hour == 2:
            assert stats.recent_uploads(p, 'Flow', ready, rows, START+2*HOUR) == {}
    db[ui.DEMAND_KEY] = dict(downloader='Flow', entries={h: dict(signal='ok', peak=0, paused=False, last=end)
                                                      for h in (M, A)})
    p.save_data = lambda *_: pytest.fail('读操作不应改写采样、清理或复核状态')
    ui.record(p, 'Flow', rows, files, [], end+1)
    report = ui.overview(p)
    assert report['candidates'][0]['usable'] == 0
    g, = report['groups']
    assert g['low_candidate'] and g['eta'] == START and g['day']['aux_uploaded'] == 1200
    db[ui.DEMAND_KEY]['entries'][A]['peak'] = 2
    assert not ui.overview(p)['groups'][0]['low_candidate']
    assert stats.recent_uploads(p, 'Flow', ready, rows) == {M: 1200}
    assert stats.recent_uploads(p, 'Flow', [dict(ready[0], hashes=[M])], rows) == {}
    assert stats.recent_uploads(p, 'Flow', ready, rows, end+2*HOUR+1) == {}
    rows[A]['uploaded'] += 1
    assert stats.recent_uploads(p, 'Flow', ready, rows) == {}


def test_admission_uses_loss_only_after_space_and_count():
    req = SpaceRequest(100, 5, 100, lambda: True, lambda: 10)
    rows = {k: dict(last_activity=i, uploaded=1) for i, k in enumerate('abc')}
    ready = [dict(hashes=[k], bytes=n) for k, n in zip(rows, (5, 5, 6))]
    assert req.select(ready, 100, rows) == ready[:1]
    assert req.select(ready, 100, rows, {'a': 20, 'b': 10, 'c': 0}) == ready[1:2]
    assert req.select(ready, 100, rows, {'a': 20, 'c': 0}) == ready[:1]
