"""相邻 qB 快照模拟，无下载器、站点请求或文件操作。"""
import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from app.plugins.brushflow.yield_stats import DAY, GIB, HOUR, KEY, WEEK, due, low_uploads, report, sample, settings

START = int(datetime(2026, 12, 31, 8, tzinfo=ZoneInfo(settings.TZ)).timestamp())
M, A, N = '1' * 40, '2' * 40, '3' * 40
FLOW = 'Flow'


def group(h=M, aux=(), size=2*GIB, site='观众'):
    return dict(hash=h, hashes=[h, *aux], name='A', size=size, site=site,
                hold_until=START, signals_ok=True, quiet_from=START - DAY)


def row(up=0, down=0, added=START-10*DAY):
    return dict(added_on=added, uploaded=up, downloaded=down, total_size=2*GIB, tracker='SECRET', save_path='/SECRET')


@pytest.fixture
def app():
    db = {}
    # 数据库会 JSON 序列化并在插件重载后读回。
    return SimpleNamespace(db=db, get_data=lambda key: db.get(key),
                           save_data=Mock(side_effect=lambda key, val: db.update({key: json.loads(json.dumps(val))})))


def test_baseline_no_network_data_or_live_replay_and_hourly_write(app):
    assert report(app, FLOW, now=START)['sampled_at'] == 0
    assert due(app, FLOW, START)
    assert sample(app, FLOW, {M: row(100), N: row(42)}, [dict(group(), secret='SECRET')], START)
    assert not due(app, FLOW, START + HOUR - 1)
    assert not sample(app, FLOW, {M: row(222)}, [group()], START + 100)
    assert not sample(app, FLOW, {M: row(222)}, [group()], START - HOUR)
    assert due(app, FLOW, START + HOUR)
    raw = json.dumps(app.db[KEY])
    assert 'SECRET' not in raw and N not in raw
    assert app.db[KEY]['first_at'] == START
    first = report(app, FLOW, now=START)
    assert first['groups'][0]['signals_ok'] and first['groups'][0]['hold_until'] == START
    assert not first['day']['complete'] and first['day']['per_gib'] is None
    assert first['day']['uploaded'] == 0
    assert not report(app, 'Else', now=START)['groups']
    assert sample(app, FLOW, {M: row(223, 5)}, [group()], START+HOUR)
    got = report(app, FLOW, now=START + HOUR)
    assert got['day']['uploaded'] == 123 and got['day']['downloaded'] == 5
    assert got['day']['hours'] == 1 and not got['day']['complete']
    assert got['groups'][0]['day']['per_gib'] is None
    assert app.save_data.call_count == 2


def test_aux_joins_without_reset_and_size_counted_once(app):
    for i in range(25):
        rows, groups = {M: row(100 + i*2, i)}, [group()]
        if i >= 20:
            rows[A] = row(3*(i-19), added=START+20*HOUR-1)
            groups = [group(aux=[A, A])]
        sample(app, FLOW, rows, groups, START+i*HOUR)
    result = report(app, FLOW, now=START+DAY)
    day = result['groups'][0]['day']
    assert day == result['day'] == result['sites'][0]['day']
    assert day == dict(uploaded=63, downloaded=24, main_uploaded=48, aux_uploaded=15,
                       hours=24, complete=True, per_gib=31.5)
    assert not result['week']['complete'] and result['week']['per_gib'] is None
    assert report(app, FLOW, now=START+DAY+2*HOUR)['day']['complete']
    assert not report(app, FLOW, now=START+DAY+2*HOUR+1)['day']['complete']
    assert not report(app, FLOW, now=START+DAY-10)['day']['complete']
    # 实时组成员已改变时，不能把上次的局部数据充作整组收益。
    assert not report(app, FLOW, [group()], START+DAY)['groups'][0]['day']['complete']


def test_new_aux_already_present_before_discovery_has_no_old_credit(app):
    sample(app, FLOW, {M: row()}, [group()], START)
    sample(app, FLOW, {M: row(5), A: row(10*GIB)}, [group(aux=[A])], START+HOUR)
    day = report(app, FLOW, now=START+HOUR)['day']
    assert not day['complete'] and day['main_uploaded'] == 5 and day['aux_uploaded'] == 0


@pytest.mark.parametrize('broken', [None, row(0, 6), row(60, 0), row(60, 6, START+DAY),
                                    row(-1), row(True), row('60'), row(3, 1, 0)])
def test_missing_or_replaced_or_invalid_counter_cannot_grant_zero_yield(app, broken):
    for i in range(24):
        sample(app, FLOW, {M: row(50, 5)}, [group()], START+i*HOUR)
    sample(app, FLOW, {M: broken}, [group()], START+DAY)
    result = report(app, FLOW, now=START+DAY)
    for entry in [result['day'], result['groups'][0]['day']]:
        assert not entry['complete'] and entry['per_gib'] is None
        assert entry['uploaded'] == 0


def test_gap_restart_discard_partial_interval_keep_old_observations(app):
    for i in [0, 1, *range(4, 26)]:
        sample(app, FLOW, {M: row(i)}, [group()], START+i*HOUR)
    result = report(app, FLOW, now=START+25*HOUR)
    assert result['day']['hours'] == result['day']['uploaded'] == 21
    assert not result['day']['complete'] and result['week']['uploaded'] == 22
    assert sample(app, FLOW, {M: row(27)}, [group()], START + 27*HOUR)
    assert sample(app, FLOW, {M: row(28)}, [group()], START + 28*HOUR)
    assert report(app, FLOW, now=START + 28*HOUR)['day']['complete']


def test_week_daily_and_site_totals_preserve_retired_group(app):
    for i in range(169):
        rows, groups = {M: row(i)}, [group()]
        if i <= 10:
            rows[N] = row(i*2)
            groups.append(group(h=N, site='CARPT'))
        sample(app, FLOW, rows, groups, START+i*HOUR)
    result = report(app, FLOW, now=START+WEEK)
    assert len(result['groups']) == 1 and len(result['sites']) == 2
    assert result['week']['uploaded'] == 188
    assert result['groups'][0]['week']['per_gib'] == 84
    assert result['day']['uploaded'] == 24
    assert len(result['days']) == 7 and result['days'][-1]['uploaded'] == 8
    assert result['days'][-2]['complete'] and not result['days'][-1]['complete']
    assert sum(site['week']['uploaded'] for site in result['sites']) == 188
    for i in range(169, 181):
        sample(app, FLOW, {M: row(i)}, [group()], START+i*HOUR)
    later = report(app, FLOW, now=START+180*HOUR)
    assert len(later['sites']) == 1 and later['week']['uploaded'] == 168


def test_zero_intervals_compress_and_count_coverage(app):
    for i in range(180):
        sample(app, FLOW, {M: row()}, [group()], START+i*HOUR)
    assert len(next(iter(app.db[KEY]['history'].values()))['points']) == 1
    result = report(app, FLOW, now=START+179*HOUR)
    assert result['week']['per_gib'] == result['day']['per_gib'] == 0
    assert result['week']['hours'] == 168 and result['day']['hours'] == 24


def test_duplicate_member_not_counted_twice(app):
    with pytest.raises(ValueError):
        sample(app, FLOW, {M: row(), N: row(), A: row()}, [group(aux=[A]), group(N, [A])], START)
    app.save_data.assert_not_called()


def test_missing_group_or_replaced_main_cannot_be_hidden_by_healthy_site(app):
    for i in range(25):
        sample(app, FLOW, {M: row(), N: row(), A: row(i)}, [group(aux=[A]), group(N)], START+i*HOUR)
    assert report(app, FLOW, now=START+DAY)['day']['complete']
    sample(app, FLOW, {N: row(), A: row(28)}, [group(aux=[A]), group(N)], START+25*HOUR)
    missing = report(app, FLOW, now=START+25*HOUR)
    assert not missing['day']['complete'] and not missing['sites'][0]['day']['complete']
    assert missing['groups'][1]['day']['complete']
    sample(app, FLOW, {M: row(added=START+25*HOUR), N: row(), A: row(45)},
           [group(aux=[A]), group(N)], START+26*HOUR)
    assert report(app, FLOW, now=START+26*HOUR)['groups'][0]['day']['uploaded'] == 0


def test_first_interval_cannot_age_new_main_before_add(app):
    sample(app, FLOW, {}, [], START)
    for i in range(1, 25):
        sample(app, FLOW, {M: row(i, added=START + HOUR // 2)}, [group()], START+i*HOUR)
    day = report(app, FLOW, now=START+DAY)['groups'][0]['day']
    assert day['hours'] == 23.5 and not day['complete'] and day['uploaded'] == 24


def low_series(app, *, main=1, aux=2, down=0, hour=12, omit=()):
    for i in range(25):
        if i in omit:
            continue
        rows = {A: row(main if i >= hour else 0),
                M: row(aux if i >= hour else 0, down if i >= hour else 0)}
        sample(app, FLOW, rows, [group(A, aux=[M])], START+i*HOUR)
    return rows


def test_low_uploads_uses_whole_group_including_aux_and_never_writes(app):
    rows = low_series(app, main=0, aux=1024**2-1)
    db = json.dumps(app.db)
    app.save_data.reset_mock()
    assert low_uploads(app, FLOW, rows, 1, START+DAY) == {A: (M, A)}
    assert low_uploads(app, FLOW, rows, 1, START+DAY+2*HOUR) == {A: (M, A)}
    assert low_uploads(app, FLOW, rows, 1, START+DAY+2*HOUR+1) == {}
    assert low_uploads(app, FLOW, rows, 1, START+DAY-1) == {}
    assert low_uploads(app, 'Archive', rows, 1, START+DAY) == {}
    for invalid in (0, -1, 1025, True, 1.0, '1', None):
        assert low_uploads(app, FLOW, rows, invalid, START+DAY) == {}
    assert json.dumps(app.db) == db
    app.save_data.assert_not_called()


@pytest.mark.parametrize('params', [dict(main=0, aux=0), dict(main=1, aux=1024**2-1),
                                    dict(down=1), dict(hour=19), dict(omit=[0]),
                                    dict(omit=[3, 4]), dict(omit=[22, 23])])
def test_low_uploads_blocks_zero_threshold_download_recent_traffic_or_gap(app, params):
    rows = low_series(app, **params)
    assert low_uploads(app, FLOW, rows, 1, START+DAY) == {}


def test_low_uploads_conservative_interval_boundaries(app):
    # 第 0 到 2 小时合并采样，完整计入跨越回看起点的上传。
    rows = low_series(app, hour=2, aux=1024**2-1, omit=[1])
    assert low_uploads(app, FLOW, rows, 1, START+DAY+HOUR) == {}
    assert low_uploads(app, FLOW, rows, 2, START+DAY+HOUR) == {A: (M, A)}
    assert low_uploads(app, FLOW, rows, 2, START+DAY+2*HOUR) == {}


def test_low_uploads_rolling_window_live_tail_and_six_hour_cutoff(app):
    rows = low_series(app, hour=18, omit=[24])
    assert low_uploads(app, FLOW, rows, 1, START+DAY-1) == {}
    assert low_uploads(app, FLOW, rows, 1, START+DAY) == {A: (M, A)}
    for member in (M, A):
        for change in (dict(uploaded=5), dict(downloaded=1), dict(added_on=START-HOUR), dict(uploaded=True)):
            modified = {**rows, member: dict(rows[member], **change)}
            assert low_uploads(app, FLOW, modified, 1, START+DAY) == {}
        assert low_uploads(app, FLOW, {member: rows[member]}, 1, START+DAY) == {}


@pytest.mark.parametrize('size', [GIB, 2.0*GIB, '2147483648', None, True])
def test_low_uploads_member_size_must_equal_original_as_int(app, size):
    rows = low_series(app)
    for member in (M, A):
        changed = {**rows, member: dict(rows[member], total_size=size)}
        assert low_uploads(app, FLOW, changed, 1, START+DAY) == {}


@pytest.mark.parametrize('change', ['readded', 'counter_reset', 'missed', 'missing_member'])
def test_low_uploads_bad_aux_history_never_reuses_main_evidence(app, change):
    for i in range(25):
        rows = {M: row(int(i > 2)), A: row(1)}
        group_now = group(aux=[A])
        if i == 6:
            if change == 'readded':
                rows[A] = row(1, added=START+5*HOUR)
            elif change == 'counter_reset':
                rows[A] = row(0)
            elif change == 'missed':
                rows.pop(A)
            else:
                group_now = group()
        sample(app, FLOW, rows, [group_now], START+i*HOUR)
    assert low_uploads(app, FLOW, rows, 1, START+DAY) == {}


def test_low_uploads_new_known_aux_does_not_lose_main_history(app):
    for i in range(25):
        rows = {M: row(int(i > 2))}
        if i >= 10:
            rows[A] = row(1, added=START+10*HOUR-2)
        sample(app, FLOW, rows, [group(aux=[A] if A in rows else [])], START+i*HOUR)
    assert low_uploads(app, FLOW, rows, 1, START+DAY) == {M: (M, A)}


def test_low_uploads_bad_or_inconsistent_evidence(app):
    rows = low_series(app)
    data = app.db[KEY]
    series = data['history'][data['current'][A]]
    series['points'][1][2] = -1
    assert low_uploads(app, FLOW, rows, 1, START+DAY) == {}
    series['points'][1][2] = 1
    data['current'][A] = 'different'
    assert low_uploads(app, FLOW, rows, 1, START+DAY) == {}
    data.pop('history')
    assert low_uploads(app, FLOW, rows, 1, START+DAY) == {}
