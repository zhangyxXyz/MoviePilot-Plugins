"""失效退种的个人考核保护。全部使用内存记录，不访问插件服务或站点。"""

import hashlib
from dataclasses import replace
from types import SimpleNamespace

import pytest
import app.sdk.plugin as sdk
from app.plugins.hitandrun import HitAndRun, retirement as hr_retirement
from app.plugins.torrentcleanup.gateway import Snapshot
from app.plugins.torrentcleanup.policy import Torrent
from app.plugins.torrentcleanup.retire_hr import eligibility

H = 'a' * 40
REF = 'Flow:' + H
NOW = 1_800_000_000
ADDED = NOW - 300 * 3600
TAG = 'H&R待核验'


@pytest.fixture
def case(monkeypatch):
    tags = {'辅种', '已整理', TAG}
    torrent = Torrent('Flow', H, '示例', frozenset({2}), True, True, True,
                      99999, 1, 123, frozenset(tags), False)
    row = Snapshot(torrent, '/files', {}, [], added_at=ADDED)
    site = dict(id=2, url='https://example.invalid/', cookie='test')
    cfg = dict(enabled=True, confirmed_tag='H&R', pending_tag=TAG, tag_aliases=[],
               sites=[dict(site_id=2, account_id='36', detection='detail', mode='prefer',
                          adapter='sample', apply_tags=True, ttl_minutes=60)],
               started_at=NOW-2000, tasks=[dict(downloader='Flow', enabled=True)])
    data = dict(records={REF: dict(
        hash=H, downloader='Flow', site_ids=[2], added_at=ADDED, tags=sorted(tags),
        state='unknown', can_transfer=False, owned=[TAG], absent=False, history_exempt=False,
        details=[dict(site_id=2, account_id='36', state='unknown', apply=True, marker=None, online=None)])},
        events={}, site_checks={'2': dict(
            adapter='sample', account_id='36', personal_verified=True, tested=False, rows={},
            binding=hashlib.sha256(repr((2, 'sample', '36', site['url'], site['cookie'])).encode()).hexdigest(),
            categories=['pending', 'failed', 'passed', 'pardoned'], cursor=['pending', 0],
            negative_checked=dict(pending=NOW-120, failed=NOW-110),
            completed_round=NOW-100,
            details={H: dict(at=NOW-90, error='本站详情不可用，可能已删除、移出列表或编号无效')})})
    verdict = dict(state='unknown', can_transfer=False, fresh=True, valid_until=NOW+1800)
    # 走真实的插件公开方法。清理端只拿结果，无法读取助手的记录和站点缓存。
    monkeypatch.setattr(hr_retirement, 'time', SimpleNamespace(time=lambda: NOW))
    helper = HitAndRun()
    helper._config = SimpleNamespace(model_dump=lambda: cfg)
    helper.get_data = data.get
    helper.assessment = lambda *a: verdict

    def dispatch(plugin, name, *args):
        assert plugin == 'HitAndRun'
        if name == 'protection_tags':
            return [cfg['confirmed_tag'], cfg['pending_tag'], *cfg['tag_aliases']]
        assert name == 'retirement_assessment'
        return helper.retirement_assessment(*args)

    manager = SimpleNamespace(get_plugin_state=lambda _: True, run_plugin_method=dispatch)
    monkeypatch.setattr(sdk, 'PluginManager', lambda: manager)
    def change(tags, owned):
        row.torrent = replace(row.torrent, tags=frozenset(tags))
        data['records'][REF].update(tags=sorted(tags), owned=owned)
    return SimpleNamespace(row=row, site=site, cfg=cfg, manager=manager, verdict=verdict, data=data, helper=helper,
                           r=data['records'][REF], c=data['site_checks']['2'], change=change,
                           check=lambda use=True: eligibility(row, site, 2, '568', use, NOW))


def test_helper_pending_only(case):
    assert case.check() == (True, '本人分类已查全，无本次考核，仅允许核对失效退种', '36')
    assert not case.check(False)[0]
    case.r['owned'] = []
    assert not case.check()[0]


def test_flow_no_marker_and_empty_personal(case):
    case.change(['刷流', '刷流-本站', '已整理'], [])
    case.r.update(signals={'2': False}, awaiting_refresh=True)
    case.c['details'] = {}
    assert case.check()[0]
    case.c['rows']['568'] = {'345': {'status': 'pending'}}
    assert not case.check()[0]


def test_unmanaged_history_has_no_fresh_assessment(case):
    case.change(['转移做种'], [])
    case.data['records'].clear()
    assert not case.check()[0]
    case.cfg['started_at'] = ADDED - 20
    assert not case.check()[0]


@pytest.fixture
def released(case):
    case.change(['辅种'], [])
    case.r.update(state='released', can_transfer=True, signals={'2': True}, torrent_ids={'2': '568'})
    case.r['details'][0].update(state='released', online='passed', checked_at=NOW-105)
    case.verdict.update(state='released', can_transfer=True)
    case.c.update(tested=True, rows={'568': {'44': dict(status='passed', torrent_id='568',
                                                         id='44', completed_at=ADDED+20, checked_at=NOW-105)}})
    return case


def test_transfer_clear(released):
    case = released
    assert case.check()[0]
    case.c['rows']['568']['45'] = dict(status='failed')
    assert not case.check()[0]


@pytest.mark.parametrize('tag', ['勿删','保留','勿暂停','勿转移','H&R','转移待上报','MP转移1/demo','旧有保护'])
def test_protected(case, tag):
    case.cfg['tag_aliases'] = ['旧有保护']
    case.change([tag], [])
    assert not case.check()[0]
    assert not case.check(False)[0]


@pytest.mark.parametrize('delta', [
    {'absent': True}, {'owned': []}, {'restrictions': {'2': {'status': 'pending'}}},
    {'identity_conflict': True}, {'legacy_review': True}, {'signals': {'2': True}},
    {'detail_positive': {'2': True}}, {'tags': [TAG]}, {'downloader': 'TR'},
    {'hash': 'b'*40}, {'site_ids': [2, 3]}, {'added_at': ADDED-1}, {'torrent_ids': {'2': '12'}},
    {'state': 'protected'}, {'would_add': ['H&R']}, {'error': 'write failed'},
    {'details': [{'site_id': 2, 'account_id': '44'}]},
    {'details': [{'site_id': 2, 'account_id': '36', 'marker': True}]},
])
def test_identity_ownership_and_prior_obligations(case, delta):
    case.r.update(delta)
    assert case.check()[0::2] == (False, '')


@pytest.mark.parametrize('delta', [
    {'personal_verified': False}, {'completed_round': NOW+1}, {'completed_round': NOW-3600},
    {'cursor': ['passed', 1]}, {'categories': ['passed']}, {'adapter': 'other'},
    {'account_id': '2'}, {'binding': 'wrong'}, {'login': True}, {'error': '429'},
    {'negative_checked': {'failed': NOW-12}}, {'negative_checked': {'failed': NOW-3600, 'pending': NOW-1}},
    {'rows': {'568': {'78': {'status': 'passed'}}}}, {'rows': {'999': {'19': {'status': 'failed'}}}},
    {'details': {H: {'marker': True, 'at': NOW-999999}}}, {'details': {H: {'error': '登录失败'}}},
    {'details': {H: {'marker': False, 'at': NOW-30}}},
    {'details': {H: {'marker': False, 'tid': '569', 'at': NOW-999999}}},
])
def test_incomplete_stale_or_conflicted_cache(case, delta):
    case.c.update(delta)
    assert not case.check()[0]


def test_expired_unmarked_is_not_positive(case):
    case.c['details'][H] = dict(marker=False, tid='568', at=NOW-169*3600)
    assert case.check()[0]


def test_block_new_event(case):
    case.data['events'][REF] = {'signals': {'2': True}}
    assert not case.check()[0]


def test_helper_offline_or_unlinked(case):
    case.manager.get_plugin_state = lambda _: False
    assert not case.check()[0]
    case.change(['辅种'], [])
    assert case.check(False)[0]
    case.row.torrent = replace(case.row.torrent, hr=None)
    assert not case.check(False)[0]


def test_account_rotate(case):
    case.site['cookie'] = 'rotated'
    assert not case.check()[0]


def test_changed_custom_tag(case):
    case.cfg.update(pending_tag='核实中', tag_aliases=[TAG])
    assert not case.check()[0]
    case.change(['核实中'], ['核实中'])
    assert case.check()[0]


def test_broken_store(case):
    case.data.clear()
    assert not case.check()[0]


@pytest.mark.parametrize('change', [
    {'personal_verified': False}, {'cursor': ['passed', 1]}, {'categories': ['pending', 'failed']},
    {'completed_round': NOW-3600}, {'completed_round': NOW-121}, {'completed_round': NOW+1},
    {'tested': False}, {'resolutions': {'44': {}}}, {'rows': {}},
    {'details': {H: {'marker': True, 'tid': '568', 'at': NOW-10}}},
    {'details': {H: {'marker': False, 'tid': '568', 'at': NOW-60}}},
    {'details': {H: {'error': '登录失效', 'at': NOW-20}}},
    {'details': {H: {'tid': '100', 'marker': False, 'at': NOW-169*3600}}},
])
def test_released_must_still_pass_every_check(released, change):
    released.c.update(change)
    assert not released.check()[0]


@pytest.mark.parametrize('change', [
    dict(id='55'), dict(torrent_id='2'), dict(completed_at=ADDED-1), dict(completed_at=NOW+3),
    dict(checked_at=NOW-3600), dict(checked_at=NOW+1), dict(checked_at=NOW-104),
    dict(status='failed'), dict(status='pending'), dict(status='pardoned'),
])
def test_release_needs_current_matching_personal_proof(released, change):
    released.c['rows']['568']['44'].update(change)
    assert not released.check()[0]


@pytest.mark.parametrize('status', ['passed', 'exempt', 'pardoned'])
def test_known_resolved_obligation_uses_personal_proof(released, status):
    released.c['rows']['568']['44']['status'] = status
    released.r['details'][0]['online'] = status
    released.r['detail_positive'] = {'2': True}
    assert released.check()[0]
    released.r['restrictions'] = {'2': {'status': 'failed'}}
    assert not released.check()[0]


def test_local_release_is_not_personal_proof(released):
    released.r['details'][0].update(online=None, local_met=True)
    released.c['rows'].clear()
    assert not released.check()[0]


def test_other_adapter_needs_tested_complete_round(released):
    released.cfg['sites'][0].update(detection='all')
    released.c.pop('personal_verified')
    assert released.check()[0]
    released.c['cursor'] = ['passed', 2]
    assert not released.check()[0]


def test_clear_does_not_bypass_detail_conflict(case):
    case.change(['辅种'], [])
    case.r.update(state='clear', can_transfer=True)
    case.r['details'][0].update(state='clear')
    case.verdict.update(state='clear', can_transfer=True)
    assert case.check()[0]
    case.c['details'][H] = dict(marker=True, tid='568', at=NOW-100)
    assert not case.check()[0]


@pytest.mark.parametrize('delta', [
    dict(fresh=False), dict(fresh=1), dict(valid_until=NOW), dict(valid_until=False),
    dict(valid_until=float('nan')), dict(valid_until=float('inf')), dict(state='released'),
    dict(can_transfer=True),
])
def test_unknown_needs_real_time_assessment(case, delta):
    case.verdict.update(delta)
    assert not case.check()[0]


def test_old_assistant_without_freshness_never_retires(case):
    del case.verdict['fresh']
    assert not case.check()[0]


def test_live_lock_denial_never_consumes_pending(case, monkeypatch):
    import app.plugins.hitandrun as hr
    import time
    p = case.helper
    del p.assessment
    current = dict(state='unknown', can_transfer=False, can_pause=False, added_at=ADDED, site_ids=[2],
                   until=max(NOW, time.time())+200, reason='任意展示文字')
    p._fresh = {REF: current}
    case.manager.run_plugin_method = lambda plugin, name, *args: getattr(p, name)(*args)
    assert case.check()[0]
    with monkeypatch.context() as ctx:
        ctx.setattr(hr, '_LOCK', SimpleNamespace(acquire=lambda **kw: False))
        assert not case.check()[0]
    p._fresh = {}
    assert not case.check()[0]
    p._fresh = {REF: dict(current, until=time.time()-1)}
    assert not case.check()[0]


@pytest.mark.parametrize('result', [
    None, {'can_transfer': True, 'can_reclaim': True, 'account_id': '36'},
    {'can_retire': 1, 'account_id': '36'}, {'can_retire': True, 'account_id': ''},
    {'can_retire': True, 'account_id': '0'},
])
def test_retirement_requires_public_personal_permission(case, result):
    case.manager.run_plugin_method = lambda *a: result
    assert case.check()[0::2] == (False, '')


def test_configured_exemption_is_not_personal_proof(case):
    case.verdict.update(exempt=True)
    assert not case.check()[0]
    case.verdict.update(exempt=False)
    case.r['details'][0]['exempt'] = True
    assert not case.check()[0]


@pytest.mark.parametrize('flag', ['stop', 'disabled', 'site_filter'])
def test_retirement_stopped_or_scope_changed(case, flag):
    if flag == 'stop':
        case.helper._stop.set()
    elif flag == 'disabled':
        case.cfg['enabled'] = False
    else:
        case.cfg['tasks'][0]['site_ids'] = [9]
    assert not case.check()[0]
