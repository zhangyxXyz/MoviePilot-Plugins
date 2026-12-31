"""真实目录与下载器网关，伪造外部接口。不会触碰网络或生产文件。"""
from copy import deepcopy
from types import SimpleNamespace as NS
from pathlib import Path
import time
import pytest
from app.plugins.torrentcleanup import orphans as o
from app.plugins.torrentcleanup.models import ReviewSettings
from app.plugins.torrentcleanup.gateway import Gateway

H = 'a' * 40
SOURCE = 'b' * 40


@pytest.fixture
def case(tmp_path, monkeypatch):
    root = tmp_path / 'flow'
    root.mkdir()
    data = root / 'file'
    data.write_bytes(b'data')
    now = int(time.time())
    cfg = ReviewSettings(downloaders=['Flow'], all_sites=True, use_hr=True, patrol_enabled=True,
                         orphan_downloader='Flow', orphan_auto=True, orphan_roots=[str(root)])
    t = dict(hash=H, state='queuedUP', tags='辅种, 已整理', save_path='/q', progress=1,
             name='seed', force_start=False, num_leechs=0, num_seeds=0, num_incomplete=0,
             upspeed=0, dlspeed=0, downloaded=0, amount_left=0, uploaded=100, added_on=now-250000,
             last_activity=now-240000, completion_on=now-245000, total_size=4, completed=4,
             category='', content_path='/q/file', download_path='', seeding_time=600)
    history = [NS(key=SOURCE, value=[{'downloader':'Flow','torrents':[H]}])]
    tracker = dict(tier=0, url='https://tracker.test.local/announce', status=2, num_leeches=0)
    active, db, ops = {H:t}, {}, []
    file = dict(name='file', priority=1, progress=1, size=4)
    q = NS(app_preferences=lambda:dict(temp_path_enabled=False, temp_path=''),
           torrents_info=lambda torrent_hashes=None: [v.copy() for k,v in active.items()
                                                       if not torrent_hashes or k==torrent_hashes],
           torrents_trackers=lambda **kw: [tracker], torrents_files=lambda **kw: [file])
    def delete(ids, delete_file):
        assert ids == [H] and not delete_file
        ops.append(H)
        active.pop(H)
        return True
    service=NS(type='qbittorrent',instance=NS(qbc=q,delete_torrents=delete,is_inactive=lambda:False),
               config=NS(path_mapping=[(str(root),'/q')]))
    g = Gateway.__new__(Gateway)
    g.helper = NS(get_service=lambda name:service,get_configs=lambda **kw:{'Flow':NS(name='Flow')})
    g.policies, g.review = {},cfg
    g.sites={2:{'id':2, 'url':'https://test.local','is_active':True}}
    monkeypatch.setattr(o,'protection_tags',lambda:set())
    monkeypatch.setattr(o,'verified_site',lambda trackers:2)
    auth={'allowed':True}
    def allow(row,use_hr,tags,*,require_exempt,require_verified=False):
        assert use_hr and require_exempt and row.torrent.site_ids=={2}
        return '' if auth['allowed'] else '已撤销'
    monkeypatch.setattr(o,'protection',allow)
    def read(key=None,plugin_id=None):
        return deepcopy(history if plugin_id=='IYUUAutoSeed' else db.get(key))
    def save(key,value):
        db[key]=deepcopy(value)
    engine = o.Orphans(g,cfg,read,save,lambda:False)
    def run(scheduled=True):
        result = {'items':[], 'errors':[]}
        engine.run(result,scheduled)
        return result
    def first():
        r=run()
        assert H in db.get('orphan_review',{}),r
        db['orphan_review'][H]['at']-=65
    return NS(**locals())


def test_two_rounds_and_read_only_preview(case):
    c=case
    assert '预览通过' in c.run(False)['items'][0]['reason']
    assert not c.db
    c.first()
    c.run(False)
    assert not c.ops and c.data.exists()
    result=c.run()
    assert result['items'][0]['kind']=='已回收遗留辅种'
    assert c.ops==[H] and not c.data.exists() and not c.db['orphan_review']


@pytest.mark.parametrize('recent', ['added_on', 'completion_on'])
def test_retention_protects_recent_orphan_even_if_idle(case, recent):
    case.cfg.orphan_hours = 1
    case.t[recent] = case.now - 2 * 3600
    assert '最短保留时长 48 小时' in case.run(False)['items'][0]['reason']
    assert not case.db
    case.run()
    case.run()
    assert not case.db.get('orphan_review') and not case.ops and case.data.exists()


def test_retention_and_idle_can_overlap_but_need_two_checks_after_boundary(case, monkeypatch):
    now = case.now
    monkeypatch.setattr(o, 'time', NS(time=lambda: now))
    case.t['completion_on'] = now - 48 * 3600 + 1
    assert '最短保留时长' in case.run()['items'][0]['reason']
    assert not case.db.get('orphan_review')
    now += 1
    assert '等待下轮复核' in case.run()['items'][0]['reason']
    assert case.data.exists() and not case.ops
    now += o.MIN_GAP
    assert case.run()['items'][0]['kind'] == '已回收遗留辅种'
    assert not case.data.exists()


def test_zero_retention_keeps_idle_and_reclaim_checks(case):
    case.cfg.orphan_min_retention_hours = 0
    case.t['completion_on'] = case.now - 2 * 3600
    assert '连续闲置' in case.run()['items'][0]['reason']
    case.cfg.orphan_hours = 1
    case.first()
    case.auth['allowed'] = False
    assert '已撤销' in case.run()['items'][0]['reason']
    assert not case.ops and case.data.exists()


def test_changed_retention_invalidates_prior_confirmation(case):
    case.first()
    case.cfg.orphan_min_retention_hours = 60
    assert '等待下轮复核' in case.run()['items'][0]['reason']
    assert not case.ops and case.data.exists()
    case.cfg.orphan_min_retention_hours = 72
    assert '最短保留时长 72 小时' in case.run()['items'][0]['reason']
    assert not case.db['orphan_review'] and not case.ops and case.data.exists()


def test_retention_config():
    assert ReviewSettings().orphan_min_retention_hours == 48
    for hours in (0, 87600):
        assert ReviewSettings(orphan_min_retention_hours=hours).orphan_min_retention_hours == hours
    for hours in (-1, 87601, 0.5, False, None, '', '0'):
        with pytest.raises(ValueError):
            ReviewSettings(orphan_min_retention_hours=hours)


@pytest.mark.parametrize('field,value',[
    ('state','stoppedUP'),('state','uploading'),('state','checkingUP'),('force_start',True),
    ('num_incomplete',1),('num_seeds',1),('num_leechs',1),('upspeed',10),('dlspeed',1),
    ('amount_left',5),('progress',.9),('downloaded',1),('uploaded',300),('tags','辅种, 保留'),
    ('tags','已整理'),('tags','辅种, H&R'),('tags','辅种, 刷流'),('last_activity',0),
    ('added_on',1),('added_on',0),('completion_on',None),('completion_on',0),('completed',3)])
def test_activity_or_identity_change(case,field,value):
    case.first()
    case.t[field]=value
    case.run()
    assert not case.ops and case.data.exists()


@pytest.mark.parametrize('variant',['none','demand','negative','timeout','offline','reused','other',
                                    'source','link','temporary','changed','unwanted','revoke','duplicate','missing'])
def test_keep_on_ambiguity(case,variant):
    c=case
    c.first()
    if variant=='none': c.tracker.pop('num_leeches')
    if variant=='negative': c.tracker.update(num_leeches=-1)
    if variant=='demand': c.tracker.update(num_leeches=1)
    if variant=='timeout': c.tracker.update(status=4)
    if variant=='offline': c.service.instance.is_inactive=lambda:True
    if variant=='reused': c.active['c'*40]=dict(c.t,hash='c'*40)
    if variant=='other': c.history[0].value[0]['downloader']='Other'
    if variant=='source': c.active[SOURCE]=dict(c.t,hash=SOURCE)
    if variant=='link': (c.root/'duplicate').hardlink_to(c.data)
    if variant=='temporary': (c.root/'file.!qB').touch()
    if variant=='changed':
        c.data.rename(c.root/'old')
        c.data.write_bytes(b'data')
    if variant=='unwanted': c.file.update(priority=0)
    if variant=='revoke': c.auth.update(allowed=False)
    if variant=='duplicate': c.history.append(NS(key='d'*40,value=c.history[0].value))
    if variant=='missing': c.history.clear()
    c.run()
    assert not c.ops and c.data.exists()


def test_reappearing_reference_after_exit_blocks_file_delete(case):
    c=case
    c.first()
    def remove(**kw):
        c.delete(**kw)
        c.active['d'*40]=dict(c.t,hash='d'*40)
        return True
    c.service.instance.delete_torrents=remove
    c.run()
    assert c.ops==[H] and c.data.exists()


@pytest.mark.parametrize('overrides',[dict(use_hr=False),dict(patrol_enabled=False),dict(archive_target='Flow'),
    dict(orphan_roots=['/']),dict(orphan_roots=[]),dict(archive_roots=['/foo']),dict(library_roots=['/foo/flow']),
    dict(orphan_downloader='other'),dict(orphan_hours=0),dict(orphan_limit=0)])
def test_scope(overrides):
    data=dict(downloaders=['Flow'],all_sites=True,use_hr=True,patrol_enabled=True,
              orphan_downloader='Flow',orphan_roots=['/foo/flow'],orphan_auto=True)
    with pytest.raises(ValueError):
        ReviewSettings(**{**data,**overrides})


def test_conflicting_site_does_not_reclaim(case, monkeypatch):
    case.first()
    monkeypatch.setattr(o,'verified_site',lambda checks:3)
    case.run()
    assert not case.ops and case.data.exists()


def test_unavailable_history_cancels_confirmation(case):
    case.first()
    case.history.clear()
    assert case.run()['errors']
    assert not case.db['orphan_review'] and not case.ops


@pytest.fixture
def legacy(case, monkeypatch):
    """真实消费助手接口，只模拟对应下载器同次任务的许可。"""
    from app.plugins.torrentcleanup import hr_labels
    import app.sdk.plugin as sdk

    c = case
    c.cfg.orphan_legacy = True
    c.cfg.orphan_legacy_hashes = [H]
    c.cfg.orphan_verified_sites = [2]
    c.t.update(tags='已整理')
    c.verdict = dict(state='released', exempt=False, fresh=True, can_transfer=True,
                     can_reclaim=True, valid_until=c.now+300, reclaim_until=c.now+240)
    c.assessments = []

    def assess(*args):
        c.assessments.append(args)
        return c.verdict

    monkeypatch.setattr(sdk, 'PluginManager', lambda: NS(run_plugin_method=assess))
    monkeypatch.setattr(o, 'protection', hr_labels.protection)
    return c


def test_legacy_requires_explicit_activation_and_independent_allowlists(legacy):
    c = legacy
    c.cfg.orphan_legacy = False
    assert not c.run()['items'] and not c.db
    c.cfg.orphan_legacy = True
    c.cfg.orphan_legacy_hashes = ['e'*40]
    assert not c.run(False)['items'] and not c.db
    c.cfg.orphan_legacy_hashes = [H]
    c.cfg.orphan_verified_sites = [3]
    assert '未确认' in c.run(False)['items'][0]['reason']
    assert not c.db
    c.verdict['exempt'] = True
    assert '预览通过' in c.run(False)['items'][0]['reason']
    assert not c.db


@pytest.mark.parametrize('state', ['clear', 'released'])
def test_legacy_reclaims_confirmed_non_exempt_only_after_two_checks(legacy, state):
    c = legacy
    c.verdict['state'] = state
    assert '预览通过' in c.run(False)['items'][0]['reason']
    assert not c.db and c.data.exists()
    c.first()
    binding = c.db[o.LEGACY_KEY]['Flow'][H]
    assert binding == [SOURCE, c.t['added_on'], c.t['completion_on']]
    assert not c.ops and c.data.exists()
    assert c.run()['items'][0]['kind'] == '已回收遗留辅种'
    assert c.ops == [H] and not c.data.exists()
    assert all(args == ('HitAndRun', 'assessment', 'Flow', H, c.t['added_on'], [2])
               for args in c.assessments)
    assert c.t['tags'] == '已整理' and len(c.assessments) >= 4


def test_verified_sites_also_support_tagged_iyuu(legacy):
    c = legacy
    c.cfg.orphan_legacy = False
    c.cfg.orphan_legacy_hashes = []
    c.t['tags'] = '已整理, 辅种'
    c.first()
    assert o.LEGACY_KEY not in c.db
    assert c.run()['items'][0]['kind'] == '已回收遗留辅种'


@pytest.mark.parametrize('update', [
    {'state':'unknown'}, {'state':'protected'}, {'state':'failed'}, {'state':None},
    {'can_transfer':1}, {'can_transfer':False}, {'can_reclaim':False}, {'can_reclaim':1},
    {'fresh':False}, {'fresh':1}, {'valid_until':0}, {'valid_until':float('inf')},
    {'reclaim_until':0}, {'reclaim_until':float('nan')}, {'reclaim_until':'forever'},
])
def test_legacy_local_pass_or_revoked_permission_never_suffices(legacy, update):
    c = legacy
    c.first()
    c.verdict.update(update)
    c.run()
    assert not c.db['orphan_review'] and not c.ops and c.data.exists()


@pytest.mark.parametrize('change', ['tag','empty','downloaded','demand','active','moved','link',
                                    'main','shared','readd','retime','reparent','duplicate',
                                    'switch_site','withdraw','off'])
def test_legacy_scope_and_conflicts_protect_files(legacy, change):
    c = legacy
    c.first()
    if change == 'tag':
        c.t['tags'] = '已整理, 勿删'
    elif change == 'empty':
        c.t['tags'] = ''
    elif change == 'downloaded':
        c.t['downloaded'] = 1
    elif change == 'demand':
        c.tracker['num_leeches'] = 1
    elif change == 'active':
        c.t['num_leechs'] = 1
    elif change == 'moved':
        c.t['save_path'] = '/other'
    elif change == 'link':
        (c.root/'other').hardlink_to(c.data)
    elif change == 'main':
        c.active[SOURCE] = dict(c.t, hash=SOURCE)
    elif change == 'shared':
        h = 'e'*40
        c.active[h] = dict(c.t, hash=h)
    elif change == 'readd':
        c.t['added_on'] += 1
    elif change == 'retime':
        c.t['completion_on'] += 1
    elif change == 'reparent':
        c.history[0].key = 'e'*40
    elif change == 'duplicate':
        c.history.append(deepcopy(c.history[0]))
    elif change == 'switch_site':
        c.cfg.orphan_verified_sites = [3]
    elif change == 'withdraw':
        c.cfg.orphan_legacy_hashes = []
    elif change == 'off':
        c.cfg.orphan_legacy = False
    c.run()
    c.run()
    assert not c.db['orphan_review'] and not c.ops and c.data.exists()


def test_legacy_binding_survives_restart_and_prevents_new_instance(legacy):
    c = legacy
    c.first()
    c.t['added_on'] += 1
    fresh = o.Orphans(c.g, c.cfg, c.read, c.save, lambda:False)
    result = {'items':[], 'errors':[]}
    fresh.run(result, True)
    assert '身份不符' in result['items'][0]['reason']
    assert not c.db['orphan_review'] and not c.ops and c.data.exists()


def test_legacy_missing_from_initial_inventory_cannot_be_claimed_later(legacy):
    c = legacy
    c.active.pop(H)
    c.run()
    c.active[H] = c.t
    assert '身份不符' in c.run()['items'][0]['reason']
    assert not c.db.get('orphan_review') and c.data.exists()


def test_legacy_binding_must_be_saved_before_confirmation(legacy):
    c = legacy
    c.engine.save = lambda *args:None
    assert '身份未能保存' in c.run()['errors'][0]
    assert not c.db and not c.ops and c.data.exists()


def test_legacy_last_moment_hr_revocation(legacy, monkeypatch):
    import app.sdk.plugin as sdk

    c = legacy
    c.first()
    calls = []

    def assess(*args):
        calls.append(args)
        return dict(c.verdict, can_reclaim=len(calls)<3)

    monkeypatch.setattr(sdk, 'PluginManager', lambda: NS(run_plugin_method=assess))
    assert '尚未取得回收许可' in c.run()['items'][0]['reason']
    assert len(calls) == 3
    assert not c.ops and c.data.exists()
