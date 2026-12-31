"""模拟 qB 文件清单、两轮复核和候选提交，完全离线。"""
from types import SimpleNamespace
import threading
from unittest.mock import MagicMock, Mock, patch

import pytest

from app.plugins import brushflow
from app.plugins.brushflow import guarded_cleanup as guard, BrushFlow
from app.plugins.brushflow.admission import SpaceRequest, try_admission
from app.plugins.brushflow.dedupe import content_hashes, IdentityUnavailable
from .test_guarded_cleanup import run_cleanup, FakeQB, torrent, GIB
from .test_tags import _make_plugin, _make_task


def make_request(reserved=540, size=70, validate=lambda: True, available=1000):
    return SpaceRequest(reserved*1024, size*1024, 600*1024, validate, lambda: available*1024)


def test_on_demand_recovers_shortfall_and_only_after_two_checks(run_cleanup):
    f = run_cleanup
    f.plugin._global_on_demand_cleanup = True
    qb = FakeQB([torrent(name, size=n * GIB) for name, n in zip('abcd', (4, 6, 70, 460))])
    first = make_request()
    assert not f.run(qb, prepare=True, mode='reclaim', request=first)
    assert first.status == 'insufficient_verified_space'
    assert not f.run(qb, mode='reclaim', elapsed=25)
    assert f.data['guard_last_run']['status'] == 'below_threshold'
    assert not f.run(qb, mode='reclaim', request=make_request(), elapsed=34)
    req = make_request()
    assert f.run(qb, mode='reclaim', request=req, elapsed=1) == 2
    assert req.reclaimed == 10*1024 and req.status == 'target_reached'
    assert sorted(x.name for x in f.root.iterdir()) == ['c','d']
    assert f.data['guard_admission']['after_gb'] == 530


@pytest.mark.parametrize("event", ["disabled","dry","retire","short","no_disk","hr","active","pending","expiry","duplicate","no_space","limit"])
def test_no_partial_cleanup_for_ineligible_admission(run_cleanup, event):
    f = run_cleanup
    f.plugin._global_on_demand_cleanup = True
    qb = FakeQB([torrent('a', size=4*GIB), torrent('b', size=6*GIB), torrent('c', size=530*GIB)])
    f.run(qb, prepare=True, mode='reclaim', request=make_request())
    req = make_request()
    qb.rows[-1]['upspeed'] = 100
    if event == "disabled":
        f.plugin._global_on_demand_cleanup = False
    if event == "short":
        req.size += 1
    if event == "no_disk":
        req.available = lambda: 0
    if event == "hr":
        f.verdict.return_value = {'can_transfer': True, 'can_reclaim': False}
    if event == "active":
        qb.rows[0]['num_leechs'] = 1
    if event == "pending":
        f.data['guard_pending'] = {'hash': 'x'}
    if event == "expiry":
        req.validate = Mock(side_effect=[True, False])
    if event == "duplicate":
        req.validate = lambda: False
    if event == "no_space":
        def changed():
            req.size += 10
            return True
        req.validate = changed
    if event == "limit":
        req.size = req.limit + 1
    assert not f.run(qb, mode='retire' if event == 'retire' else 'reclaim', request=req, dry_run=event=='dry')
    assert not qb.deletions and len(list(f.root.iterdir())) == 3


def test_ledger_rounding_uses_larger_estimate():
    req = make_request()
    groups = [dict(hashes=['a'], bytes=11*1024)]
    rows = {'a':dict(uploaded=0,last_activity=1)}
    assert req.select(groups, 540*1024+3, rows) == groups
    assert req.shortfall == 10*1024+3
    assert req.select(groups, 540*1024-3, rows) == groups
    assert req.shortfall == 10*1024
    assert req.select(groups, 541*1024+1, rows) == []


@pytest.mark.parametrize("state,age,target,queue,ok", [
    ('stalledUP',48,0,168,True),('stalledUP',47,0,168,False),('stalledUP',80,None,168,False),
    ('stalledUP',480,168,168,False),('queuedUP',167,0,168,False),('queuedUP',168,0,168,True),
    ('queuedUP',500,0,0,False),('queuedUP',900,168,168,False),('stoppedUP',900,0,168,False),
])
def test_elapsed_queue_time_does_not_change_explicit_targets(run_cleanup,state,age,target,queue,ok):
    f = run_cleanup
    f.plugin._global_min_seed_hours = target
    f.plugin._global_queued_retention_hours = queue
    qb = FakeQB([torrent('a',hours=1,size=600*GIB)])
    f.run(qb,prepare=True,mode='reclaim',dry_run=True,elapsed=0)
    qb.rows[0].update(state=state,completion_on=2_000_000_000-age*3600)
    assert not f.run(qb,mode='reclaim',elapsed=0)
    assert bool(f.run(qb,mode='reclaim',elapsed=61)) == ok


def test_trylock_cannot_invert_site_and_global_lock():
    task = _make_task()
    p = _make_plugin(task)
    p._config_lock = threading.RLock()
    p._global_delete_lock = threading.Lock()
    p._task_configs['other'] = _make_task()
    p._task_locks['other'] = threading.Lock()
    with p._task_locks['other']:
        with try_admission(p, task) as acquired:
            assert not acquired
    with try_admission(p, task) as acquired:
        assert acquired
    assert not p._global_delete_lock.locked() and not p._task_locks['other'].locked()


def test_only_global_shortfall_triggers():
    task = _make_task(dict(disksize=600,proxy_delete=True))
    p = _make_plugin(task)
    p._global_disksize = 600
    p._global_cleanup_mode = 'reclaim'
    p._global_proxy_delete = p._global_on_demand_cleanup = True
    p._global_delete_size_range = '450-550'
    p._global_cleanup_roots = ['/mock']
    assert p._may_request_space(task,30*GIB,540*GIB,70*GIB)
    assert not p._may_request_space(task,30*GIB,540*GIB,60*GIB)
    assert not p._may_request_space(task,540*GIB,540*GIB,70*GIB)
    assert not p._may_request_space(task,0,540*GIB,700*GIB)
    p._global_cleanup_mode = "retire"
    assert not p._may_request_space(task,30*GIB,540*GIB,70*GIB)


def raw(length):
    return b'd4:infod'+length+b'4:name1:x12:piece lengthi999e6:pieces20:abcdefghijklmnopqrstee'


def test_real_size_and_unsupported_candidate():
    assert content_hashes(raw(b'6:lengthi30e'), with_size=True)[1] == 30
    assert content_hashes(raw(b'5:filesld6:lengthi8eed6:lengthi9eee'), with_size=True)[1] == 17
    for data in [raw(b'6:lengthi-3e'),raw(b'6:lengthi5000e'),raw(b''),'magnet:?xt=urn:btih:'+'a'*40]:
        with pytest.raises(IdentityUnavailable):
            content_hashes(data, with_size=True)


@pytest.mark.parametrize('event', ['ok','duplicate','peer_duplicate','peer_offline','expired','invalid','slot','smaller','blocked','hr','busy'])
def test_brush_filters_before_cleanup_and_reloads_retired_ledger(monkeypatch, event):
    from collections import Counter
    from unittest.mock import Mock
    task = _make_task(dict(disksize=650,tag='刷流任务',proxy_delete=True,except_subscribe=False,
                           maxupspeed=10000,hr='yes'))
    p = _make_plugin(task)
    p._enabled = p._global_proxy_delete = p._global_on_demand_cleanup = True
    p._global_cleanup_mode = 'reclaim'
    p._global_disksize, p._global_maxdlcount = 600, 5
    p._global_cleanup_roots = ['/mock']
    p._global_delete_size_range = '450-550'
    p._global_delete_lock, p._config_lock = threading.Lock(), threading.RLock()
    if event == 'busy':
        p._global_delete_lock.acquire()
    seen = {}
    p.eventmanager = Mock()
    initial = dict(old={'deleted':False,'size':20*GIB}, other={'size':520*GIB})
    import copy
    p._current_task_data = lambda *args: copy.deepcopy(initial)
    p._get_task_data = lambda *args: copy.deepcopy(initial)
    p._save_current_task_data = lambda key, rows: initial.update(copy.deepcopy(rows))
    p._is_current_time_in_range = lambda t: True
    p._promotion_expiry_at = lambda *args: SimpleNamespace(timestamp=lambda:0 if event=='expired' else 4_000_000_000)
    p._BrushFlow__get_average_bandwidth = lambda sample_count=5: (0,0)
    p._BrushFlow__get_global_downloading_count = lambda: 5 if event=='slot' else 2
    p._BrushFlow__send_add_message = Mock()
    p._torrent_to_task_record = lambda t,*args: dict(size=t.size)
    p._watch = None
    svc = SimpleNamespace(type='qbittorrent',name='qb',instance=Mock())
    svc.instance.add_torrent.return_value = (True, [])
    svc.instance.get_torrent_id_by_tag.return_value = 'new'
    monkeypatch.setattr(BrushFlow, 'service_info', property(lambda self: svc))
    helper = Mock()
    monkeypatch.setattr(brushflow, 'DownloaderHelper', lambda: helper)
    if event in ('peer_duplicate', 'peer_offline'):
        task.dedupe_downloaders = ['TR']
        other = SimpleNamespace(name="TR", type="transmission", instance=Mock())
        other.instance.trc.get_torrents.return_value = [{'hashString': '9'*40}]
        helper.get_service.return_value = other if event == 'peer_duplicate' else None
    monkeypatch.setattr(brushflow.shutil,'disk_usage',lambda root:SimpleNamespace(free=800*GIB))
    monkeypatch.setattr(brushflow,'inventory',lambda *args,**kw: ({'new'} if event=='duplicate' else {'old'},set()))
    s = 70*GIB
    data = b'd4:infod6:lengthi'+str(s).encode()+b'e4:name1:x12:piece lengthi'+str(s).encode()+b'e6:pieces20:abcdefghijklmnopqrstee'
    t = SimpleNamespace(size=s,title='new',page_url='https://pt.test/details.php?id=15',
                        description='',downloadvolumefactor=0,hit_and_run=event=='hr',site_name='a',
                        pubdate='',freedate='ok',enclosure='content')
    chain = Mock()
    chain.browse.return_value=[t]
    if event=='smaller':
        small=copy.copy(t)
        small.size,small.title=2*GIB,'small'
        chain.browse.return_value.append(small)
    monkeypatch.setattr(brushflow,'TorrentsChain',lambda:chain)
    candidates = {'9'*40} if event.startswith('peer_') else {'new'}
    p._BrushFlow__prepare_download = Mock(return_value=(b'bad' if event=='invalid' else data,None,candidates))
    def execute(plugin,request):
        seen['scanned']=True
        if event in ('smaller','blocked') or not request.validate():
            return 0
        assert request.shortfall == 10*GIB
        initial['old']['deleted']=True
        request.status='target_reached'
        request.reclaimed=20*GIB
        return 1
    monkeypatch.setattr(guard,'execute',execute)
    report = p._new_run_report('brush')
    rows = copy.deepcopy(initial)
    p._BrushFlow__brush_site_torrents(SimpleNamespace(domain='pt.test',name='a'),rows,
                                     copy.deepcopy(initial),set(),report,540*GIB)
    assert bool(seen) == (event not in ('hr','busy','slot','expired'))
    assert rows['old']['deleted'] == (event=='ok')
    assert report['added_count'] == int(event in ('ok','smaller'))
    assert svc.instance.add_torrent.call_count == report['added_count']
    if event.startswith('peer_'):
        assert any('TR' in reason for reason in report['reason_counts'])
        assert report['deleted_count'] == 0
    if event=='ok':
        assert report['deleted_count']==1
        assert p._BrushFlow__prepare_download.call_count==1
