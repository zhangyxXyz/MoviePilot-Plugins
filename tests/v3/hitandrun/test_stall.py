"""用真实助手扫描和刷流接口回放未形成整片的停滞主种，所有外部依赖均离线。"""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.plugins import hitandrun
from app.plugins.hitandrun import HitAndRun, stall
from app.plugins.hitandrun.gateway import Gateway
from app.plugins.hitandrun.policy import Config, SiteRule
from .test_online import NOW, RULE, SITE, TASK, cache

H = 'a' * 40
KEY = 'QB:' + H
PAGE = 'https://carpt.net/details.php?id=123'
TAGS = sorted(['已整理', '刷流', '刷流-Test', '刷流异常', 'H&R'])
ADDED = NOW - 3 * 86400
STOP = NOW - 600


@pytest.fixture
def case(monkeypatch):
    clock = SimpleNamespace(time=lambda: NOW)
    monkeypatch.setattr(hitandrun, 'time', clock)
    monkeypatch.setattr(stall, 'time', clock)
    monkeypatch.setattr(Gateway, 'read_sites', staticmethod(lambda: [dict(SITE)]))
    rule = RULE.model_copy(update={'stall_reclaim_mib': 1})
    helper = HitAndRun()
    cfg = helper._config = Config(tasks=[TASK], sites=[rule])
    gateway = helper._resolver = Gateway([rule])
    qb = Mock()
    gateway.service = lambda name: SimpleNamespace(type='qbittorrent', instance=SimpleNamespace(qbc=qb))
    qb.torrents_trackers.return_value = [dict(url='https://carpt.net/announce')]
    row = dict(hash=H, added_on=ADDED, uploaded=0, downloaded=142919, completed=98304, total_size=5951543674,
               completion_on=-1, state='stoppedDL', progress=0.0000165, amount_left=5951445370,
               comment=PAGE, tags=','.join(TAGS), seeding_time=0)
    qb.torrents_info.return_value = [row]
    checks = cache(None, account_id=rule.account_id, adapter=rule.adapter,
                   negative_started={'pending': NOW - 20, 'failed': NOW - 12},
                   categories=['failed', 'pending', 'passed', 'pardoned'], cursor=['pending', 0])
    store = dict(site_checks=checks, records={KEY: dict(hash=H, downloader='QB', added_at=ADDED, owned=['H&R'])},
                 events={KEY: dict(at=ADDED, signals={'1': True}, torrent_ids={'1': '123'})})
    helper.get_data = store.get
    helper.save_data = store.__setitem__

    def scan():
        result = dict(checked=0, changed=0, failed=0, details=[])
        helper._process(cfg, TASK, gateway.snapshot('QB'), gateway, checks, result, [], False)

    def verify(**overrides):
        params = dict(downloader='QB', torrent_hash=H, added_at=ADDED, site_id=1, page_url=PAGE,
                      tags=TAGS, stopped_at=STOP, downloaded=row['downloaded'], completed=row['completed'],
                      total_size=row['total_size'])
        return helper.stall_assessment(**{**params, **overrides})

    scan()
    return SimpleNamespace(helper=helper, rule=rule, record=store['records'][KEY], store=store, row=row,
                           check=checks['1'], scan=scan, verify=verify, qb=qb)


def test_only_exhausted_brushflow_can_use_receipt(case):
    before = case.helper.assessment('QB', H, ADDED, [1])
    assert before['can_pause'] and not before['can_reclaim'] and not before['can_transfer']
    response = case.verify()
    assert response['can_reclaim_stall'] and response['valid_until'] > NOW and response['owned_tag'] == 'H&R'
    assert case.helper.assessment('QB', H, ADDED, [1]) == before
    assert case.record['owned'] == ['H&R'] and case.record['state'] == 'protected'
    case.qb.torrents_add_tags.assert_not_called()
    case.qb.torrents_remove_tags.assert_not_called()


@pytest.mark.parametrize('change', [
    dict(downloaded=1), dict(completed=0), dict(total_size=100000000), dict(downloader='TR'),
    dict(torrent_hash='b' * 40), dict(added_at=ADDED+1), dict(site_id=2), dict(page_url=PAGE+'1'),
    dict(tags=TAGS+['保留']), dict(page_url='https://invalid.local/details.php?id=123'),
    dict(stopped_at=NOW-17), dict(stopped_at=NOW+1), dict(downloaded=True),
])
def test_no_reuse_for_a_different_task_or_before_last_pause(case, change):
    assert not case.verify(**change)['can_reclaim_stall']


@pytest.mark.parametrize('field,value', [
    ('can_pause', False), ('from_start', False), ('ever_completed', True), ('identity_conflict', True),
    ('restrictions', {'1': {}}), ('absent', True), ('owned', []), ('transfer_source', {'legacy': True}),
    ('inherited', {'1': {}}), ('torrent_ids', {}), ('site_ids', [1, 2]), ('error', 'busy'),
])
def test_unknown_history_or_manual_tag_blocks(case, field, value):
    case.record[field] = value
    assert not case.verify()['can_reclaim_stall']


@pytest.mark.parametrize('bad', [
    dict(rows={'123': {'1': {'status': 'pending'}}}), dict(rows={'123': {'1': {'status': 'passed'}}}),
    dict(rows={'123': {'1': {'status': 'failed'}}}), dict(login=True), dict(failures=1), dict(binding='old'),
    dict(cursor=['passed', 1]), dict(categories=['pending']), dict(negative_started={}),
    dict(completed_round=NOW-3000), dict(account_id='999'), dict(error='timeout'), dict(resolutions={'a': {}}),
])
def test_personal_data_rechecked_on_each_call(case, bad):
    assert case.verify()['can_reclaim_stall']
    case.check.update(bad)
    assert not case.verify()['can_reclaim_stall']


@pytest.mark.parametrize('rule', [
    dict(stall_reclaim_mib=0), dict(mode='local'), dict(detection='detail'), dict(trigger='added'),
    dict(trigger='unknown'), dict(allow_pause=False), dict(apply_tags=False),
])
def test_explicit_permission_required(case, rule):
    for key, value in rule.items():
        setattr(case.rule, key, value)
    assert not case.verify()['can_reclaim_stall']


@pytest.mark.parametrize('bad', [True, -1, 1025, '1', 0.1])
def test_threshold_defaults_off_and_rejects_invalid_values(bad):
    assert SiteRule(site_id=1).stall_reclaim_mib == 0
    with pytest.raises(ValidationError):
        SiteRule(site_id=1, stall_reclaim_mib=bad)


@pytest.mark.parametrize('fields,allowed', [
    (dict(completed=0, downloaded=0), True), (dict(downloaded=2**20), True),
    (dict(downloaded=2**20+1), False), (dict(completed=2**20+1), False),
    (dict(total_size=14291900), False), (dict(total_size=14291901), True),
    (dict(state='stalledDL'), False), (dict(comment=PAGE+'0'), False),
    (dict(uploaded=1), False), (dict(seeding_time=1), False), (dict(completion_on=ADDED+5), False),
])
def test_live_qb_snapshot_limits(case, fields, allowed):
    case.row.update(fields)
    case.scan()
    assert case.verify()['can_reclaim_stall'] is allowed


def test_fresh_scan_required_after_change_or_restart(case):
    case.store['events'][KEY] = {'at': NOW}
    assert not case.verify()['can_reclaim_stall']
    case.store['events'].clear()
    case.helper._fresh.clear()
    assert not case.verify()['can_reclaim_stall']


def test_qb_comment_only_available_in_properties(case):
    case.row.pop('comment')
    case.qb.torrents_properties.return_value = dict(comment=PAGE)
    case.scan()
    assert case.verify()['can_reclaim_stall']
    case.qb.torrents_properties.return_value = dict(comment=PAGE+'0')
    case.scan()
    assert not case.verify()['can_reclaim_stall']
    case.qb.torrents_properties.side_effect = TimeoutError()
    case.scan()
    assert not case.verify()['can_reclaim_stall']


@pytest.mark.parametrize('old_limit', [None, 0, 1])
def test_changing_stall_limit_does_not_invalidate_archive(old_limit):
    from app.plugins.hitandrun import engine, online
    from .test_online import ROW

    rule = RULE.model_copy(update={'mode': 'local', 'stall_reclaim_mib': 2})
    old = rule.model_dump(exclude={'stall_reclaim_mib'})
    if old_limit is not None:
        old['stall_reclaim_mib'] = old_limit
    prior = {'1': dict(policy=old, binding=online.fingerprint(rule, SITE))}
    gateway = SimpleNamespace(policies={1: rule}, sites={1: SITE})
    config = Config(sites=[rule], tasks=[TASK])
    assert engine.plan(ROW, TASK, config, dict(inherited=prior), gateway, {}, NOW)['can_transfer']
    old['seed_hours'] += 1
    assert not engine.plan(ROW, TASK, config, dict(inherited=prior), gateway, {}, NOW)['can_transfer']
