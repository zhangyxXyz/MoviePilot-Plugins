"""服务拒绝与刚核实的待确认任务必须能通过结构化字段区分。"""
import threading
import time

import pytest

from app.plugins.hitandrun import HitAndRun

H = 'a' * 40


@pytest.mark.parametrize('state', ['clear', 'released', 'protected', 'unknown'])
def test_live_assessment_and_denial(state):
    helper = HitAndRun()
    helper._stop = threading.Event()
    until = time.time() + 120
    helper._fresh = {'TR:' + H: dict(state=state, can_transfer=state in ('clear', 'released'),
                                    can_pause=False, added_at=100, site_ids=[2],
                                    until=until, reason='任意文本')}

    def check(added=100, sites=(2,)):
        return helper.assessment('TR', H, added, sites)

    current = check()
    assert current['fresh'] is True and current['valid_until'] == until
    assert current['can_transfer'] == (state in ('clear', 'released'))
    assert current['state'] == state
    for denied in (check(added=101), check(sites=(3,))):
        assert denied['fresh'] is False and denied['valid_until'] == 0
        assert not denied['can_transfer'] and not denied['can_pause']
    helper._stop.set()
    assert not check()['fresh']
    helper._stop.clear()
    helper._fresh['TR:' + H]['until'] = time.time() - 1
    assert not check()['fresh']
    helper._fresh.clear()
    assert not check()['fresh']


def test_reclamation_can_expire_while_transfer_is_still_available():
    helper = HitAndRun()
    helper._stop = threading.Event()
    row = dict(state="released", can_transfer=True, can_pause=False, added_at=100, site_ids=[2],
               until=time.time()+300, reason="fixture", reclaim_until=time.time()+60)
    helper._fresh = {"QB:"+H: row}
    assert helper.assessment("QB", H, 100, [2])["can_reclaim"]
    assert not helper.assessment("QB", H, 100)["can_reclaim"]
    row["reclaim_until"] = time.time() - 1
    assert not helper.assessment("QB", H, 100, [2])["can_reclaim"]
    assert helper.assessment("QB", H, 100, [2])["can_transfer"]
