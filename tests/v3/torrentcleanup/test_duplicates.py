"""用实际网关和临时文件回放同站重复、反向辅种及归档上报冲突。"""
import time
from copy import deepcopy
from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from app.plugins.torrentcleanup.duplicates import Duplicates
from app.plugins.torrentcleanup.gateway import Gateway
from app.plugins.torrentcleanup.models import ReviewSettings
from app.plugins.torrentcleanup.patrol import patrol

H = 'a' * 40
MAIN = 'b' * 40
CONFIG = dict(downloaders=['Flow', 'TR'], all_sites=True, use_hr=True, patrol_enabled=True,
              duplicate_auto=True, duplicate_downloader='Flow', archive_target='TR')


@pytest.mark.parametrize('delta', [
    dict(duplicate_auto=1), dict(duplicate_limit=21), dict(duplicate_max_age_minutes=0),
    dict(duplicate_downloader='TR'), dict(archive_target='Other'), dict(use_hr=False),
    dict(duplicate_downloader=''), dict(patrol_enabled=False), dict(all_sites=False),
])
def test_config(delta):
    assert not ReviewSettings().duplicate_auto
    with pytest.raises(ValidationError):
        ReviewSettings(**{**CONFIG, **delta})


@pytest.fixture
def scene(tmp_path, monkeypatch):
    import app.sdk.plugin as sdk
    now = int(time.time())
    cfg = ReviewSettings(**CONFIG)
    roots = [tmp_path / name for name in cfg.downloaders]
    for root in roots:
        root.mkdir()
        (root / 'test').write_bytes(b'data')
    source = dict(hash=H, state='stalledUP', tags='辅种, 已整理', save_path='/q', progress=1, size=4,
                  tracker='https://tr.test.local/announce', name='seed', force_start=False,
                  num_leechs=0, num_seeds=0, upspeed=0, dlspeed=0, downloaded=0, amount_left=0,
                  uploaded=100, added_on=now-25000, last_activity=now-20000, completion_on=now-24000,
                  total_size=4, completed=4, category='', content_path='/q/test', download_path='')
    trk = dict(announce=source['tracker'], hasAnnounced=True, lastAnnounceSucceeded=True,
               lastAnnounceResult='Success', lastAnnounceTime=now-100, lastAnnounceTimedOut=False)
    archive = dict(hashString=H, id=4, name='seed', status=6, error=0, errorString='', totalSize=4,
                   percentDone=1, leftUntilDone=0, downloadDir='/tr', addedDate=now-20000,
                   startDate=now-19500, doneDate=now-19000, labels=['辅种','已整理'], rateUpload=20,
                   rateDownload=0, peersConnected=1, trackerStats=[trk], haveUnchecked=0, haveValid=4,
                   files=[dict(name='test', length=4, bytesCompleted=4)], wanted=[1],
                   pieces='gA==', pieceCount=1)
    qbtrk = dict(tier=0, url=source['tracker'], status=2, msg='')
    history = [NS(key=MAIN, value=[dict(downloader='Flow', torrents=[H])])]
    actions, db, active = [], {}, [source]
    qbc = NS(torrents_info=lambda **kw:active, torrents_trackers=lambda **kw:[qbtrk],
             torrents_files=lambda **kw:[dict(name='test', size=4, priority=1, progress=1)],
             torrents_piece_states=lambda **kw:[2])
    def remove(ids, delete_file):
        assert ids == [H] and delete_file is False and db['duplicate_last']['status'] == 'checking'
        actions.append(ids[0])
        active.clear()
        return True
    trc = NS(get_torrents=lambda arguments,**kw:[{k:v for k,v in archive.items() if k in arguments}])
    services = {
        'Flow':NS(type='qbittorrent',instance=NS(qbc=qbc,delete_torrents=remove,is_inactive=lambda:False),
                  config=NS(path_mapping=[(str(roots[0]),'/q')])),
        'TR':NS(type='transmission', instance=NS(trc=trc,is_inactive=lambda:False),
                config=NS(path_mapping=[(str(roots[1]),'/tr')]))
    }
    gateway = Gateway.__new__(Gateway)
    gateway.helper = NS(get_service=services.get)
    gateway.sites = {2:dict(id=2,url='https://test.local',is_active=True)}
    gateway.policies, gateway.review = {}, cfg
    verdict = {n:dict(fresh=True, state='clear', can_transfer=True, valid_until=now+60, can_reclaim=False)
               for n in services}
    labels = ['自定义保护', 'H&R', 'H&R待核验']
    permits, requests = [], []
    def call(plugin, method, *args):
        assert plugin == 'HitAndRun'
        if method == 'tracker_site':
            return 2
        if method == 'protection_tags':
            return labels
        if method == 'duplicate_exit':
            requests.append(args)
            assert args == ('Flow', 'TR', H, source['added_on'], archive['addedDate'], 2)
            return permits.pop(0) if permits else None
        assert method == 'assessment'
        name,h,added,sites = args
        assert sites == [2] and h == H and added == (source['added_on'] if name=='Flow' else archive['addedDate'])
        return verdict[name]
    monkeypatch.setattr(sdk,'PluginManager',lambda:NS(run_plugin_method=call))
    def read(key=None, plugin_id=None):
        return deepcopy(history if plugin_id == 'IYUUAutoSeed' else db.get(key))
    def save(k,v):
        db[k]=deepcopy(v)
    engine=Duplicates(gateway,cfg,read,save,lambda:False)
    def run(scheduled=True):
        result=patrol(gateway,cfg,now,lambda:False)
        engine.run(result,scheduled)
        return result['items']
    return NS(**locals())


def test_source_only_exit_retains_all_data_and_does_not_repeat(scene):
    s=scene
    assert '仅预览' in s.run(False)[0]['reason']
    assert not s.db and not s.actions
    s.cfg.duplicate_auto=False
    assert '仅预览' in s.run()[0]['reason']
    s.cfg.duplicate_auto=True
    item=s.run()[0]
    assert item['kind']=='已交接辅种',item
    assert s.actions==[H] and all((root/'test').read_bytes()==b'data' for root in s.roots)
    assert s.db['duplicate_last']['status']=='confirmed'
    assert not s.run() and s.archive['status']==6
    assert not s.requests


@pytest.fixture
def shared(scene):
    s = scene
    s.source['tags'] += ', H&R'
    s.archive['labels'] = ['转移做种', 'H&R', '已整理']
    s.verdict['Flow'].update(state='protected', can_transfer=False)
    s.permit = dict(allowed=True, valid_until=s.now+3600, owned=['H&R'])
    return s


@pytest.mark.parametrize('tag', ['H&R', '自定义保护', None])
def test_passed_account_exits_only_duplicate(shared, tag):
    s = shared
    s.source['tags'] = '辅种, 已整理' + (', ' + tag if tag else '')
    s.permit['owned'] = [tag] if tag else []
    s.permits.extend([s.permit] * 3)
    original = deepcopy(s.archive)
    assert '仅预览' in s.run(False)[0]['reason']
    assert not s.actions and not s.db
    item = s.run()[0]
    assert item['kind'] == '已交接辅种'
    assert len(s.requests) == 3 and not s.permits
    assert s.actions == [H] and s.archive == original
    assert all((root/'test').read_bytes() == b'data' for root in s.roots)
    assert '仅退出重复辅种' in next(e['hr'] for e in item['ends'] if e['downloader']=='Flow')


@pytest.mark.parametrize('change', [
    dict(allowed=False), dict(allowed=1), dict(valid_until=float('nan')), dict(valid_until=float('inf')),
    dict(valid_until=1), dict(valid_until=None), dict(owned=[]), dict(owned='H&R'), dict(owned=[1]),
    dict(owned=['H&R', '自定义保护']), dict(owned=['自定义保护']), None,
])
def test_missing_or_changed_permit_never_grants_exit(shared, change):
    s = shared
    s.permits.extend([s.permit, dict(s.permit, **change) if change is not None else None])
    s.run()
    assert len(s.requests) == 2 and not s.actions


@pytest.mark.parametrize('end', ['archive', 'source'])
@pytest.mark.parametrize('tag', ['保留', '勿删', '勿暂停', '待校验', '转移待上报', 'MP转移1/abc'])
def test_manual_and_transfer_guards_override_even_misconfigured_alias(shared, end, tag):
    s = shared
    s.labels.append(tag)
    if end == 'archive':
        s.archive['labels'].append(tag)
    else:
        s.source['tags'] += ', ' + tag
        s.permit['owned'].append(tag)
    s.permits.extend([s.permit] * 2)
    s.run()
    assert not s.requests and not s.actions


def test_duplicate_exit_requires_identical_fresh_proof(shared):
    s = shared
    s.permits.extend([s.permit, dict(s.permit, valid_until=s.now+4000)])
    s.run()
    assert len(s.requests) == 2 and not s.actions


@pytest.mark.parametrize('delta',[
    {'state':'uploading'},{'state':'stoppedUP'}, {'state':'pausedUP'}, {'state':'forcedUP'},
    {'force_start':True},{'num_leechs':1},{'upspeed':10},{'downloaded':1},{'tags':'刷流, 辅种'},
    {'tags':'已整理'},{'tags':'辅种, 保留'},{'progress':.9},{'total_size':5}
])
def test_do_not_touch_other_seeds(scene,delta):
    scene.source.update(delta)
    scene.run()
    assert not scene.actions


@pytest.mark.parametrize('issue',[
    'history','reversed','site','mixed','partial','unavailable','forced','paused','queued','error','missing',
    'old','restart','future','not_started','timeout','invalid_result','qb_conflict','hr_expired','hr_missing',
    'hr_protected','manual','blocks','unchecked','offline','readded','no_history','stopped','file_change',
    'hr_revoked','changed_source','source_removed','bad_save','wrong_site','newer_source'
])
def test_decline_if_conflict_or_uncertain(scene,issue):
    s=scene
    if issue=='history': s.history.clear()
    if issue=='reversed': s.history[0].value[0]['downloader']='TR'
    if issue=='site': s.gateway.sites[2]['is_active']=False
    if issue=='mixed':
        s.archive['trackerStats'].append(dict(s.trk,lastAnnounceTime=s.now-150,
                lastAnnounceResult='You cannot seed the same torrent',lastAnnounceSucceeded=False))
    if issue=='partial': s.archive['wanted']=[0]
    if issue=='unavailable': s.archive['rateDownload']=1
    if issue=='forced': s.source['force_start']=True
    if issue=='paused': s.archive['status']=0
    if issue=='queued': s.archive['status']=5
    if issue=='error': s.archive['error']=1
    if issue=='missing': (s.roots[1]/'test').unlink()
    if issue=='old': s.trk['lastAnnounceTime']=s.now-7201
    if issue=='restart': s.archive['startDate']=s.now-20
    if issue=='future': s.trk['lastAnnounceTime']=s.now+60
    if issue=='not_started': s.trk['hasAnnounced']=False
    if issue=='timeout': s.trk['lastAnnounceTimedOut']=True
    if issue=='invalid_result': s.trk['lastAnnounceResult']='Duplicate'
    if issue=='qb_conflict': s.qbtrk['msg']='Duplicate'
    if issue=='hr_expired': s.verdict['Flow']['valid_until']=s.now-5
    if issue=='hr_missing': s.verdict['TR'].clear()
    if issue=='hr_protected': s.verdict['TR']['state']='protected'
    if issue=='manual': s.archive['labels']=['自定义保护']
    if issue=='blocks': s.archive['pieces']='AA=='
    if issue=='unchecked': s.archive['haveUnchecked']=3
    if issue=='offline': s.cfg.downloaders.append('offline')
    if issue=='no_history': s.engine.history=lambda:None
    if issue=='bad_save': s.engine.save=lambda *a:None
    if issue=='wrong_site': s.qbtrk['url']='https://other.invalid/announce'
    if issue=='newer_source': s.source['completion_on']=s.now-10
    def mutate(k,v):
        s.save(k,v)
        if issue=='readded': s.source['added_on']+=1
        if issue=='stopped': s.engine.stopped=lambda:True
        if issue=='file_change': (s.roots[1]/'test').write_bytes(b'bad')
        if issue=='hr_revoked': s.verdict['TR']['can_transfer']=False
        if issue=='changed_source': s.history.clear()
        if issue=='source_removed': s.active.clear()
    if issue!='bad_save': s.engine.save=mutate
    items=s.run()
    if issue=='mixed': assert '部分未成功' in [e['announce'] for e in items[0]['ends']]
    assert not scene.actions


@pytest.mark.parametrize('enabled,scheduled,action', [(False,True,False),(True,False,False),(True,True,True)])
def test_scheduler_gate(scene, enabled, scheduled, action):
    from app.plugins.torrentcleanup import TorrentCleanup
    plugin=TorrentCleanup()
    plugin.init_plugin(dict(enabled=enabled, review=scene.cfg.model_dump()))
    plugin._gateway=lambda:scene.gateway
    plugin.get_data, plugin.save_data = scene.read, scene.save
    plugin.run_review('patrol',scheduled)
    assert bool(scene.actions)==action
    assert plugin._runtime['review_patrol']['status']==('idle' if enabled else 'stopped')
    if action:
        assert scene.db['review_patrol']['items'][0]['kind']=='已交接辅种'


@pytest.mark.parametrize('code,message,category', [
    (1, 'You cannot seed the same torrent in more than one client', '重复做种'),
    (2, 'Tracker HTTP response 0 (No Response)', '无响应'),
    (2, 'Tracker did not respond', '无响应'),
    (2, 'Request timed out', '上报超时'),
    (2, 'Tracker HTTP response 503 (Service Unavailable)', 'HTTP 错误'),
    (2, 'Inactive for over 15 days; please re-download the torrent.', '长期未活动'),
    (2, 'New unknown error', '站点提示'),
    (3, 'No space left on device', '磁盘已满'),
    (3, 'Permission denied', '目录权限'),
])
def test_patrol_keeps_task_warning_separate_from_success(scene, code, message, category):
    s = scene
    private = ' https://secret.test/abc?passkey=hidden Cookie=token /private/file 192.0.2.1'
    s.archive.update(error=code, errorString=message + private)
    rows = s.run(False)
    item, = [r for r in rows if r['kind'] == '下载器异常']
    end, = item['ends']
    assert category == end['issue']['category']
    assert end['issue']['tracker'] == (code != 3)
    assert end['issue']['reason'] in item['reason'] and 'TR ·' in item['reason']
    assert end['announce'] == '成功' and 'announce_issues' not in end
    assert end in next(r for r in rows if r['kind'] == '重复持有')['ends']
    assert all(text not in str(rows) for text in ('secret.test', 'passkey', 'Cookie', '/private', '192.0.2.1'))
    assert not s.actions and not s.db


def test_empty_tr_warning_uses_explicit_report_even_with_success_flag(scene):
    s = scene
    s.archive.update(error=1, errorString='')
    s.trk.update(lastAnnounceResult='You cannot seed the same torrent in two clients. token=private')
    rows = s.run(False)
    item, = [r for r in rows if r['kind'] == '下载器异常']
    end, = item['ends']
    assert end['issue']['category'] == '重复做种' and end['announce'] == '成功'
    assert end['announce_issues'] == ['重复做种'] and 'private' not in str(rows)


def test_qb_missing_files_is_independent_of_tracker(scene):
    s = scene
    s.source.update(state='missingFiles')
    s.qbtrk.update(status=4, msg='Tracker did not respond. token=private')
    rows = s.run(False)
    item, = [r for r in rows if r['kind'] == '下载器异常']
    end, = item['ends']
    assert end['issue']['category'] == '文件缺失'
    assert end['announce_issues'] == ['无响应'] and 'private' not in str(rows)
    assert end['announce'] == '未确认成功'
