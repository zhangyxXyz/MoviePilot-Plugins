"""定时退种的双重核实、回读和保留文件边界。"""
import copy
from dataclasses import replace
from types import SimpleNamespace
from collections import UserList

import pytest
from pydantic import ValidationError
from app.plugins.torrentcleanup import TorrentCleanup, retirement
from app.plugins.torrentcleanup.gateway import Gateway, Snapshot
from app.plugins.torrentcleanup.manifests import Manifest
from app.plugins.torrentcleanup.models import ReviewSettings, SettingsPayload, SitePolicy
from app.plugins.torrentcleanup.policy import Torrent


class Fake:
    def __init__(self):
        self.cfg = ReviewSettings(downloaders=['Flow'], all_sites=True, unregistered_enabled=True,
                                  unregistered_auto=True, unregistered_sites=[5])
        self.now = 100000
        self.data = {}
        self.policies = {5: SitePolicy(site_id=5, tracker_hosts=['t.test'], verification='nexusphp')}
        self.sites = {5: dict(url='https://s.test/', cookie='private')}
        self.confirmed, self.applied, self.page = True, True, 'deleted'
        self.log, self.fetches, self.stop = [], 0, False
        self.verifier = self
        self.row = Snapshot(Torrent('Flow', '1'*40, '片', frozenset({5}), True, True, True,
                                    1000, 0, 10, frozenset({'辅种'}), False), '/data',
                            {5: [dict(success=False, failed=True, host='t.test', message='unregistered torrent')]},
                            [], comment='来自站点https://s.test/details.php?id=42', client_state='stalledUP',
                            progress=1, added_at=2, total_size=10, upload_speed=0, download_speed=0,
                            uploaded=100, downloaded=10, idle_peers=True)
        self.rows = [self.row]
        self.current = None
        self.manifest = Manifest(files={'f': (1,2,10)}, wanted={'f'}, mapped=True, selected_complete=True)
        self.token = 'same'
        self.offline = False
        self.sleep = lambda seconds: None

    def configure_verification(self, *args): pass
    def read(self,k): return copy.deepcopy(self.data.get(k))
    def save(self,k,v): self.data[k]=copy.deepcopy(v)
    def fingerprint(self,sid): return self.token
    def native_detail(self,row): return row.comment
    def canonical_detail(self,*args): return Gateway.canonical_detail(self,*args)
    def inspect(self,*args,**kwargs): return self.manifest
    def fetch(self,site,url,category):
        assert url=='https://s.test/details.php?id=42' and category=='detail'
        self.fetches+=1
        return self.page
    def snapshot(self,name,hashes=None):
        if self.offline or name=='Other': raise ConnectionError()
        if hashes and self.current is not None:return self.current
        return [r for r in self.rows if not hashes or r.torrent.hash in hashes]
    def apply(self,t,action):
        assert action=='delete' and next(reversed(self.data['retirement_receipts'].values()))['status']=='requested'
        self.log.append(t.hash)
        return self.applied
    def confirm(self,t,action,paths):
        assert not paths and action=='delete'
        return self.confirmed
    def scan(self,scheduled=True):
        return retirement.Retirement(self,self.cfg,self.read,self.save,lambda:self.stop,lambda:self.now,
                                     sleep=self.sleep).scan(scheduled)


@pytest.fixture
def world(monkeypatch):
    monkeypatch.setattr(retirement, 'eligibility', lambda *args: (True,'通过','123'))
    monkeypatch.setattr(retirement, 'deleted_detail', lambda html,site,account: html=='deleted' and account=='123')
    return Fake()


def test_clock_and_single_target(world):
    assert world.scan(False)['items'][0]['kind']=='预览'
    assert not world.data
    assert world.scan()['items'][0]['kind']=='观察中'
    world.now+=21599
    assert world.scan()['items'][0]['count']==1 and world.fetches==2
    world.now+=1
    assert not world.scan(False)['automatic'] and not world.log
    assert world.scan()['items'][0]['kind']=='已退种'
    world.now+=21600
    world.scan()
    assert world.log==['1'*40] and world.fetches==4
    assert 'private' not in str(world.data)


@pytest.mark.parametrize('flag',['scheduled','unregistered_enabled','unregistered_auto','offline','other'])
def test_no_automatic(world,flag):
    world.scan()
    world.now+=21600
    if flag.startswith('unregistered'): setattr(world.cfg,flag,False)
    if flag=='offline': world.offline=True
    if flag=='other':world.cfg.downloaders.append('Other')
    world.scan(flag!='scheduled')
    assert not world.log


@pytest.mark.parametrize('change', [
    {'added_at':5}, {'client_state':'stoppedUP'}, {'client_state':'missingFiles'}, {'client_state':'checkingUP'},
    {'client_state':'uploading'}, {'progress':.9}, {'download_speed':1}, {'upload_speed':1}, {'idle_peers':False},
    {'client_state':'queuedUP'}, {'uploaded':101}, {'downloaded':11}, {'temporary':'/tmp/changed'},
    {'uploaded':None}, {'downloaded':-1}, {'uploaded':float('nan')}, {'downloaded':False},
    {'path':'/other'}, {'task_id':42}, {'category':'other'}, {'total_size':None},
    {'comment':'https://else.test/details.php?id=42'}, {'comment':'https://s.test/details.php?id=42&id='},
    {'comment':'https://s.test/details.php?id=42 https://s.test/details.php?id=43'}, {'comment':''}])
def test_recheck_before_apply(world,change):
    world.scan()
    world.now+=21600
    world.current=[replace(world.row,**change)]
    world.scan()
    assert not world.log


@pytest.mark.parametrize('change', [dict(healthy=False),dict(tags=frozenset({'保留'})),dict(completed=False),
    dict(sites_complete=False),dict(site_ids=frozenset({5,6})),dict(hash='2'*40),dict(downloader='Other')])
def test_same_identity(world,change):
    world.scan()
    world.now+=21600
    world.current=[replace(world.row,torrent=replace(world.row.torrent,**change))]
    world.scan()
    assert not world.log


@pytest.mark.parametrize('what', ['notfound','active','login','recovered','absent','empty','partial','temporary',
                                  'filechange','offline','expired','credential','hr','stale_binding','rollback'])
def test_reset(world,what,monkeypatch):
    world.scan()
    world.now+=21600
    if what in ('notfound','active','login'):world.page=what
    if what=='recovered': world.row.trackers[5][0]['success']=True
    if what=='absent':world.current=[]
    if what=='empty':world.manifest.wanted=set()
    if what=='partial':world.manifest.selected_complete=False
    if what=='temporary':world.manifest.temporary=True
    if what=='filechange':world.manifest.files['f']=(2,3,10)
    if what=='offline':world.offline=True
    if what=='expired':world.now+=86400
    if what=='credential':world.token='changed'
    if what=='hr':monkeypatch.setattr(retirement,'eligibility',lambda *a:(False,'deny',''))
    if what=='stale_binding':world.data['bindings']={'5:'+'1'*40:dict(hash='1'*40,site_id=5,hash_verified_at=1,url='https://s.test/details.php?id=55')}
    if what=='rollback':world.now=89000
    world.scan()
    assert not world.log


def test_limit_and_unconfirmed(world):
    world.cfg.unregistered_limit=1
    world.rows.append(replace(world.row,torrent=replace(world.row.torrent,hash='2'*40)))
    world.scan()
    world.confirmed=False
    world.now+=21600
    assert '禁止自动重试' in world.scan()['items'][0]['reason']
    assert len(world.log)==1
    world.now+=21600
    world.scan()
    assert world.log==['1'*40,'2'*40]


@pytest.mark.parametrize('rows,ok',[(None,False),('',False),({},False),([],True),(UserList(),True)])
def test_no_false_confirmation(world,rows,ok):
    gw=SimpleNamespace(service=lambda name:SimpleNamespace(type='qbittorrent',
        instance=SimpleNamespace(qbc=SimpleNamespace(torrents_info=lambda **kw:rows))))
    assert Gateway.confirm(gw,world.row.torrent,'delete',[]) is ok


@pytest.mark.parametrize('args',[{'unregistered_limit':0},{'unregistered_hours':0.1},{'unregistered_sites':[]},
                                   {'unregistered_cron':'bad'},{'all_sites':False},{'downloaders':[]}])
def test_configuration(world,args):
    with pytest.raises(ValidationError):
        ReviewSettings.model_validate({**world.cfg.model_dump(),**args})


def test_scheduled(world):
    p=TorrentCleanup()
    with pytest.raises(ValidationError):
        SettingsPayload(review=world.cfg)
    p.init_plugin({'enabled':True,'review':world.cfg.model_dump(),'sites':[world.policies[5].model_dump()]})
    job,=p.get_service()
    assert job['func_kwargs']==dict(kind='unregistered', scheduled=True)
    assert ReviewSettings().unregistered_auto is False


@pytest.mark.parametrize('field,value', [('uploaded', 102), ('downloaded', 1), ('client_state', 'queuedUP')])
def test_activity_between_observations_starts_again(world, field, value):
    world.scan()
    setattr(world.row, field, value)
    world.now += 21600
    item, = world.scan()['items']
    assert item['count'] == 1 and item['first_at'] == world.now and not world.log
    world.now += 21600
    assert world.scan()['items'][0]['kind'] == '已退种'


@pytest.mark.parametrize('case', ['tracker', 'absent', 'file', 'activity', 'active_page', 'manual_tag'])
def test_preview_conflict_only_revokes_previous_observation(world, case):
    world.scan()
    world.now += 21600 if case == 'active_page' else 30
    row = copy.deepcopy(world.row)
    if case == 'tracker':
        row.trackers[5][0]['success'] = True
    if case == 'activity':
        row.uploaded += 1
    if case == 'manual_tag':
        row.torrent = replace(row.torrent, tags=frozenset({'保留'}))
    if case == 'active_page':
        world.page = 'active'
    if case == 'file':
        world.manifest.temporary = True
    world.rows = [] if case == 'absent' else [row]
    world.scan(False)
    assert not world.log and not world.data['retirement_observations']
    world.page = 'deleted'
    world.manifest.temporary = False
    world.rows = [world.row]
    world.now += 21600
    assert world.scan()['items'][0]['count'] == 1 and not world.log


def test_near_due_cron_waits_until_detail_response_plus_interval(world):
    visits = []
    def fetch(*args, **kwargs):
        visits.append(world.now)
        world.now += 3
        return 'deleted'
    world.fetch = fetch
    world.sleep = lambda seconds: setattr(world, 'now', world.now + seconds)
    start = world.now
    due = world.scan()['items'][0]['due']
    assert due == start + 21603
    world.now = start + 21600
    assert world.scan()['items'][0]['kind'] == '已退种'
    assert visits == [start, due]


def test_near_due_without_blocking_long_or_manual_scan(world):
    due = world.scan()['items'][0]['due']
    world.sleep = lambda _: pytest.fail('不应阻塞其他任务')
    world.now = due - 16
    assert world.scan()['items'][0]['count'] == 1
    world.now = due - 2
    assert world.scan(False)['items'][0]['count'] == 1
    assert not world.log


def test_wait_cancel(world):
    world.now = world.scan()['items'][0]['due'] - 0.1
    world.sleep = lambda _: setattr(world, 'stop', True)
    with pytest.raises(InterruptedError):
        world.scan()
    assert not world.log and world.fetches == 1


def test_clock_rollback_during_recheck(world):
    world.now = world.scan()['items'][0]['due']
    def fetch(*args, **kwargs):
        world.now -= 1
        return 'deleted'
    world.fetch = fetch
    world.scan()
    assert not world.log and not world.data['retirement_observations']


def test_identity_changes_while_persisting_intent(world):
    world.scan()
    world.now += 21600
    original = world.save
    def save(k, value):
        original(k, value)
        if k == 'retirement_receipts' and value:
            world.current = [replace(world.row, upload_speed=8192, idle_peers=False)]
    world.save = save
    world.scan()
    assert not world.log and not world.data['retirement_receipts']
    assert not world.data['retirement_observations']
    world.current = None
    world.now += 21600
    assert world.scan()['items'][0]['count'] == 1 and not world.log


@pytest.mark.parametrize('comment,change,valid', [
    ('https://s.test/details.php?id=42', {}, True),
    ('https://s.test/details.php?id=43', {}, False),
    ('https://s.test/details.php?id=42', {'verified_at': True}, False),
    ('https://s.test/details.php?id=42', {'verified_at': 200000}, False),
    ('https://s.test/details.php?id=42', {'identity_hash': '2'*40}, False),
    ('', {}, False),
    ('', {'hash_verified_at': 1000}, False),
    ('', {'hash_verified_at': 1000, 'identity_hash': '1'*40}, True),
])
def test_legacy_binding_only_corroborates_native_details(world, comment, change, valid):
    key = '5:' + world.row.torrent.hash
    world.row.comment = comment
    binding = dict(site_id=5, hash=world.row.torrent.hash, verified_at=1000,
                   url='https://s.test/details.php?id=42')
    world.data['bindings'] = {key: {**binding, **change}}
    world.scan()
    world.now += 21600
    world.scan()
    assert bool(world.log) is valid
