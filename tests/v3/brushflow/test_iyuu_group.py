"""离线 IYUU 联动回收，只读下载器、站点、H&R 及插件数据替身。"""

import json
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from app.plugins.brushflow.iyuu_group import group_evidence

MAIN, ONE, TWO = 'a'*40, 'b'*40, 'c'*64
NOW, NAME, SITE = 10**6, '仅刷流', 73


@pytest.fixture
def case(monkeypatch):
    row = dict(
        name='episode', state='queuedUP', progress=1, uploaded=0, downloaded=0, total_size=30, completed=30,
        completion_on=NOW-49*3600, added_on=NOW-50*3600, amount_left=0, category='',
        last_activity=NOW-48*3600, seeding_time=209, upspeed=0, dlspeed=0, force_start=False,
        num_leechs=0, num_seeds=0, num_incomplete=0, save_path='/done', download_path='/temp',
        content_path='/done/episode',
    )
    rows = {MAIN: dict(row, hash=MAIN, tags='刷流,刷流-主站,已整理', seeding_time=700000),
            ONE: dict(row, hash=ONE, tags='已整理'),
            TWO: dict(row, hash=TWO, tags='辅种, 已整理')}
    files = {h: [dict(path=f'/done/episode/{i}', size=i, valid=True, wanted=True)
                 for i in (10,20)] for h in rows}
    files[TWO].reverse()
    site = NS(id=SITE, url='https://kp.example.org/', domain='example.org', is_active=True)
    sites = [site]
    monkeypatch.setattr('app.db.oper.site.SiteOper', lambda: NS(list=lambda: sites))
    assessment = Mock(return_value=dict(
        state='released', can_reclaim=True, fresh=True, valid_until=NOW+10))
    allowed_hosts = {'tracker.example.org', 'backup.example.net'}
    resolve = Mock(side_effect=lambda hosts: SITE if set(hosts) <= allowed_hosts else None)
    def call(plugin_id, method, *args):
        assert plugin_id == 'HitAndRun'
        return {'assessment': assessment, 'tracker_site': resolve}[method](*args)
    manager = NS(run_plugin_method=call)
    monkeypatch.setattr('app.sdk.plugin.PluginManager', lambda: manager)
    trackers = {h:[dict(url='** [DHT] **', tier=-1),
                   dict(url='https://tracker.example.org/SECRET/announce', tier=0)] for h in rows}
    service = NS(instance=NS(qbc=NS(torrents_trackers=lambda torrent_hash: trackers[torrent_hash])))
    monkeypatch.setattr('app.sdk.services.DownloaderHelper', lambda: NS(get_service=lambda name:service))
    history = [dict(downloader=NAME, torrents=[TWO,ONE])]
    db = {('IYUUAutoSeed', MAIN):history}
    plugin = NS(_global_cleanup_mode='reclaim', _global_inactive_hours=48, _global_iyuu_reclaim=True,
                get_data=lambda key, plugin_id: db[plugin_id,key])

    def check(hashes=None, explicit=True):
        return group_evidence(plugin, NAME, rows, files, list(rows) if hashes is None else hashes,
                              NOW, trackers if explicit else None)

    def exempt():
        assessment.return_value.update(state='clear', exempt=True)

    return NS(**locals())


def test_sorted_identity_stable_while_seeding(case):
    evidence=case.check()
    assert evidence['main']==MAIN and evidence['members']==[ONE,TWO]
    assert 'SECRET' not in json.dumps(evidence)
    assert case.assessment.call_count==2
    case.assessment.assert_any_call(
        NAME,ONE,case.rows[ONE]['added_on'],[SITE])
    case.rows[ONE]['seeding_time'] += 60
    case.assessment.return_value['valid_until'] += 60
    assert case.check([TWO,MAIN,ONE], explicit=False)==evidence
    case.rows[ONE]['uploaded']+=1
    assert case.check()!=evidence


@pytest.mark.parametrize('field,value', [
    ('_global_cleanup_mode','preview'),('_global_cleanup_mode','retire'),('_global_iyuu_reclaim',False),
    ('_global_inactive_hours',0),('_global_inactive_hours',49)])
def test_opt_in_and_idle_threshold(case,field,value):
    setattr(case.plugin,field,value)
    with pytest.raises(ValueError):case.check()


@pytest.mark.parametrize('patch', [
    dict(state='stoppedUP'),dict(state='uploading'),dict(force_start=True),
    dict(num_incomplete=1),dict(num_leechs=1),dict(num_seeds=1),dict(dlspeed=1),dict(upspeed=1),
    dict(last_activity=NOW-48*3600+1),dict(completion_on=NOW-3600),dict(last_activity=-1),
    dict(completed=29),dict(amount_left=1),dict(progress=0.9),dict(downloaded=None),
    dict(category='外部分组'),dict(save_path='/different'),dict(total_size=40,completed=40),
    dict(tags='辅种,保留'),dict(tags='辅种,勿删'),dict(tags='MOVIEPILOT'),dict(tags='刷流'),dict(tags=''),
    dict(tags='MP转移1/'),dict(hash=MAIN)])
def test_member_change_blocks_entire_group(case,patch):
    case.rows[TWO].update(patch)
    with pytest.raises(ValueError):case.check()


@pytest.mark.parametrize('patch', [
    dict(path='/done/episode/partial'),dict(size=18),dict(valid=False),dict(wanted=False)])
def test_source_and_auxiliary_have_same_entire_manifest(case,patch):
    case.files[TWO][0].update(patch)
    with pytest.raises(ValueError):case.check()


def test_just_one_episode_of_season_is_never_enough(case):
    case.files[ONE].pop()
    with pytest.raises(ValueError):case.check()


@pytest.mark.parametrize('hashes',[[MAIN],[ONE,TWO],[MAIN,ONE,ONE],[MAIN,'x']])
def test_ambiguous_group(case,hashes):
    with pytest.raises(ValueError):case.check(hashes)


@pytest.mark.parametrize('patch',[
    dict(downloader='归档'),dict(torrents=[ONE]),dict(torrents=TWO+ONE),dict(torrents=None)])
def test_iyuu_must_prove_each_member_here(case,patch):
    case.history[0].update(patch)
    case.history.append(dict(downloader='归档', torrents=[ONE,TWO]))
    with pytest.raises(ValueError):case.check()


@pytest.mark.parametrize('patch',[
    dict(can_reclaim=False),dict(state='protected'),dict(state='unknown'),dict(fresh=False),
    dict(valid_until=NOW),dict(valid_until=None)])
def test_individual_hr_not_replaced_by_transfer_or_pause(case,patch):
    case.assessment.return_value.update(can_pause=True,can_transfer=True,**patch)
    with pytest.raises(ValueError):case.check()


def test_exemption_only_from_fresh_helper_decision(case):
    case.exempt()
    case.trackers[TWO].append(dict(tier=1,url='https://backup.example.net/secret'))
    assert all(i['assessment']=='exempt' for i in case.check()['evidence'])
    case.resolve.assert_any_call(['backup.example.net','tracker.example.org'])
    assert case.assessment.call_count==2
    case.assessment.return_value.update(exempt=False)
    assert all(i['assessment']=='clear' for i in case.check()['evidence'])


@pytest.mark.parametrize('patch', [
    None, {}, dict(fresh=False), dict(can_reclaim=False), dict(valid_until=NOW),
    dict(state='protected'), dict(state='unknown'), dict(valid_until=float('nan'))])
def test_legacy_setting_and_exemption_flag_alone_never_authorize_reclaim(case,patch):
    case.plugin._global_iyuu_exempt_sites=[SITE]
    case.exempt()
    if not patch:
        case.assessment.return_value=patch
    else:
        case.assessment.return_value.update(patch)
    with pytest.raises(ValueError):case.check()


@pytest.mark.parametrize('label', ['保留','勿删','H&R','H&R待核验','待核验','自定义保护'])
def test_exemption_never_removes_manual_or_remaining_protection_labels(case,label):
    case.exempt()
    case.rows[ONE]['tags']='已整理,'+label
    with pytest.raises(ValueError):case.check()


def test_legacy_setting_is_not_exposed_or_saved():
    from app.plugins.brushflow import STALL_DEFAULTS
    from app.plugins.brushflow.models import BrushFlowSettingsPayload
    assert 'global_iyuu_exempt_sites' not in STALL_DEFAULTS
    assert 'global_iyuu_exempt_sites' not in BrushFlowSettingsPayload(global_iyuu_exempt_sites=[SITE]).model_dump()


def test_public_protection_labels(monkeypatch):
    from app.plugins.brushflow.hr_labels import protection_tags
    call=Mock(return_value=['我的保护','我的待确认'])
    monkeypatch.setattr('app.sdk.plugin.PluginManager', lambda: NS(run_plugin_method=call))
    assert protection_tags()=={'H&R','H&R待核验','我的保护','我的待确认'}
    call.assert_called_once_with('HitAndRun','protection_tags')
    call.return_value=None
    assert protection_tags()=={'H&R','H&R待核验'}


@pytest.mark.parametrize('host', ['example.org.evil','notexample.org','example.org@evil.test','unverified.test'])
def test_tracker_suffix_not_substring(case,host):
    case.exempt()
    case.trackers[ONE].append(dict(url=f'https://{host}/example.org/announce',tier=2))
    with pytest.raises(ValueError):case.check()


@pytest.mark.parametrize('change', ['disabled','missing','multiple','conflicting','pseudo_only'])
def test_disabled_or_ambiguous_tracker_mapping(case,change):
    case.exempt()
    if change=='disabled':case.sites[0].is_active=False
    if change=='missing':case.sites.clear()
    if change=='multiple':
        case.sites.append(NS(id=SITE+1,domain='second.org',is_active=True))
        case.trackers[ONE].append(dict(url='https://second.org/announce',tier=1))
    if change=='conflicting':
        case.sites.append(NS(id=SITE+1,domain='tracker.example.org',is_active=True))
    if change=='pseudo_only':case.trackers[ONE].pop()
    with pytest.raises(ValueError):case.check()


@pytest.mark.parametrize('sid', [None, False, '73', 74])
def test_unclear_site_mapping_blocks_reclaim(case,sid):
    case.resolve.side_effect=None
    case.resolve.return_value=sid
    with pytest.raises(ValueError):case.check()


def test_helper_to_iyuu_real_assessment_expires_and_never_crosses_downloaders(case):
    """完整走一轮助手扫描，下载器和站点均为内存替身。"""
    from app.plugins.hitandrun import HitAndRun
    from app.plugins.hitandrun.gateway import Gateway
    from app.plugins.hitandrun.policy import Config, ScanTask, SiteRule

    rule = SiteRule(site_id=SITE, detection='none', apply_tags=True, seed_hours=24)
    flow = ScanTask(id='flow', name='Flow', downloader=NAME, extra_tags=['辅种'], exempt_site_ids=[SITE], reclaim_exempt=True)
    archive = ScanTask(id='archive', name='归档', downloader='归档', extra_tags=['辅种'])
    assistant = HitAndRun()
    assistant._config = Config(tasks=[flow,archive], sites=[rule])
    stored = {}
    assistant.get_data = stored.get
    assistant.save_data = stored.__setitem__
    gateway = object.__new__(Gateway)
    gateway.policies = {SITE:rule}
    gateway.sites = {SITE:dict(id=SITE, url='https://example.org/', is_active=True)}
    gateway.hr_tags = Mock()
    assistant._resolver = gateway
    case.manager.run_plugin_method = lambda pid, method, *args: getattr(assistant, method)(*args)

    def scan(task):
        rows = [dict(name='episode', hash=h, added_at=t['added_on'], completed=True, completed_at=t['completion_on'],
                     site_ids=[SITE], sites_complete=True, tags=t['tags'].split(','), seed_seconds=t['seeding_time'],
                     ratio=0, uploaded=0, total_size=30) for h,t in case.rows.items() if h!=MAIN]
        report = dict(details=[], checked=0, failed=0, changed=0)
        assistant._process(assistant._config, task, rows, gateway, {}, report, [], False)
        assert report['failed']==0

    with pytest.raises(ValueError):
        case.check()
    scan(flow)
    scan(archive)
    assert all(item['assessment']=='exempt' for item in case.check()['evidence'])
    assert not assistant.assessment('归档', TWO, case.rows[TWO]['added_on'], [SITE])['can_reclaim']
    case.rows[TWO]['added_on'] += 1
    with pytest.raises(ValueError):
        case.check()
    case.rows[TWO]['added_on'] -= 1
    flow.exempt_site_ids = []
    scan(flow)
    with pytest.raises(ValueError):
        case.check()


@pytest.mark.parametrize('patch', [dict(source_hash=ONE), dict(added_at=2), dict(zero_verified=False),
                                   dict(downloader='另一个'), dict(hash=MAIN)])
def test_recreated_task_cannot_use_prior_generation_grace(case, patch):
    c = case
    c.plugin._global_iyuu_grace_hours = 6
    record = dict(hash=TWO, source_hash=MAIN, added_at=c.rows[TWO]['added_on'],
                  downloader=NAME, zero_verified=True)
    c.db['IYUUAutoSeed', 'reseed_origins'] = {f'{NAME}:{TWO}': record}
    assert c.check()['grace_hours'] == 6
    record.update(patch)
    with pytest.raises(ValueError, match='添加身份'):
        c.check()
