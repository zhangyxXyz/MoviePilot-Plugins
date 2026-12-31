"""遗留辅种报告应保留已确认的站点，拒绝时不得消费任务或文件。"""

import pytest

from app.plugins.torrentcleanup import orphans
from .test_orphans import H, case


@pytest.mark.parametrize('change, expected', [
    ({'status': 4, 'msg': 'private-value'}, '未确认所有 Tracker 上报成功'),
    ({'num_leeches': None}, '下载人数未知'),
    ({'num_leeches': -1}, '下载人数未知'),
    ({'num_leeches': False}, '下载人数未知'),
    ({'num_leeches': 2}, '2 名下载者'),
])
def test_tracker_reasons_do_not_release_existing_confirmation(case, change, expected):
    case.first()
    case.tracker.update(change)
    item = case.run()['items'][0]
    assert item['site_ids'] == [2] and expected in item['reason']
    assert 'private-value' not in item['reason']
    assert H not in case.db['orphan_review'] and not case.ops and case.data.exists()


@pytest.mark.parametrize('answer, expected', [
    (None, '助手尚未确认站点'),
    (True, '助手尚未确认站点'),
    (3, '站点识别不一致'),
    (RuntimeError('private-value'), '读取 H&R 助手的站点识别结果失败'),
])
def test_assistant_unavailable_is_distinct_from_conflicting_site(case, monkeypatch, answer, expected):
    def resolve(checks):
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(orphans, 'verified_site', resolve)
    item = case.run(False)['items'][0]
    assert item['site_ids'] == [2] and expected in item['reason']
    assert 'private-value' not in item['reason']
    if answer == 3:
        assert '#2' in item['reason'] and '#3' in item['reason']
    assert not case.db and not case.ops and case.data.exists()


@pytest.mark.parametrize('state', ['stoppedUP', 'pausedUP'])
def test_paused_task_is_not_reported_as_tracker_error(case, state):
    case.t.update(state=state)
    case.tracker.update(status=0, num_leeches=-1)
    item = case.run(False)['items'][0]
    assert '暂停' in item['reason'] and 'Tracker' not in item['reason']
    assert item['site_ids'] == [2] and not case.db and not case.ops and case.data.exists()


def test_unresolved_site_is_not_guessed(case):
    case.tracker['url'] = 'https://unknown.invalid/announce'
    item = case.run(False)['items'][0]
    assert item['site_ids'] == [] and '站点' in item['reason']
    assert not case.db and not case.ops and case.data.exists()


def test_multiple_tracker_counts_are_not_added(case):
    case.q.torrents_trackers = lambda **kw: [dict(case.tracker, num_leeches=n) for n in (0, 2, 2)]
    item = case.run(False)['items'][0]
    assert '2 名下载者' in item['reason'] and item['site_ids'] == [2]
    assert not case.db and not case.ops and case.data.exists()


def test_site_is_reported_when_later_checks_hold_without_changing_proof(case):
    case.first()
    proof = case.db['orphan_review'][H]['proof']
    assert proof['site'] == 2 and 'site_ids' not in proof
    case.auth['allowed'] = False
    item = case.run(False)['items'][0]
    assert item['reason'] == '已撤销' and item['site_ids'] == [2]
    assert case.db['orphan_review'][H]['proof'] == proof and not case.ops and case.data.exists()
