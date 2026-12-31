"""独立站点页面样本，只使用虚拟账号和任务。"""
import copy
import threading
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from app.plugins.hitandrun import detail, online, engine
from app.plugins.hitandrun.policy import Config, ScanTask, SiteRule

HASH = 'a' * 40
NOW = 1_800_000_000
SITE = dict(id=1, url="https://audiences.me/", cookie="fixture")
RULE = SiteRule(site_id=1, detection='detail', adapter='audiences', account_id='17',
                mode='prefer', apply_tags=True, allow_pause=True, trigger="completed")
TASK = ScanTask(id='a', name='a', downloader='TR', extra_tags=['辅种'])
CFG = Config(sites=[RULE], tasks=[TASK], started_at=1)
GW = SimpleNamespace(sites={1:SITE}, policies={1:RULE})
ROW = dict(tags=['辅种'], site_ids=[1], hash=HASH, name="demo", sites_complete=True, detail_id='28',
           completed=True, seed_seconds=0, ratio=0, uploaded=0, total_size=100, added_at=NOW-3600)
HTML = f"""
<span class="site-userbar__name"><a href="userdetails.php?id=17">test</a></span>
<a class="site-userbar__compact-metric--hr" title="H&amp;R 0/0/0">H&amp;R</a>
<h1 id="top">Demo</h1>
<table>
<tr><td>下载</td><td><a href="download.php?id=28">Demo.torrent</a></td></tr>
<tr><td>基本信息</td><td>4K</td></tr>
<tr><td>标签</td><td><span class="detail-tag-list"><span class="tags tg">官方</span></span></td></tr>
<tr><td>种子文件</td><td><a data-hash="{HASH}"></a></td></tr>
</table>
<p>别的种子 H&amp;R</p>
"""


def cache(marker=False):
    return dict(binding=online.fingerprint(RULE, SITE), account_id='17', adapter='audiences',
                categories=list(online.CATEGORIES['audiences'][1]), cursor=['pending',0],
                completed_round=NOW-20, negative_checked=dict(pending=NOW-40, failed=NOW-30),
                details={HASH:dict(tid="28", at=NOW-60, marker=marker)}, rows={})


def plan(c, row=ROW, **fields):
    record = engine.prepare(row, TASK, CFG, {}, None)
    record.update(fields)
    return engine.plan(row, TASK, CFG, record, GW, {'1':c}, NOW)


@pytest.mark.parametrize('what,other', [
    ('?id=17','?id=7'), ('?id=28','?id=22'), ('id="top"','id="new"'), (HASH,'b'*40),
    ('官方',''), ('detail-tag-list','changed'), ('userdetails.php','https://example.org/userdetails.php'),
    ('4K','H&amp;R'),('官方','未知 H&amp;R'), ('下载</td>', '失效</td>'),
    ('Demo.torrent', '<input type="password">')])
def test_page_change_is_never_negative(what, other):
    with pytest.raises(online.CheckError):
        detail.parse_audiences(HTML.replace(what,other),RULE,'28',HASH)


def test_only_badge_counts():
    assert detail.parse_audiences(HTML,RULE,'28',HASH) is False
    assert detail.parse_audiences(HTML.replace("官方","H&amp;R"),RULE,'28',HASH) is True


@pytest.mark.parametrize('item', [dict(detail_ttl_hours=0),dict(detail_batch=11),
                                  dict(mode='local'),dict(adapter='carpt'),dict(account_id='')])
def test_options(item):
    with pytest.raises(ValidationError):
        SiteRule.model_validate({**RULE.model_dump(),**item})


def test_ordinary_empty_personal_is_not_enough():
    row = dict(ROW,tags=['辅种','H&R'])
    result = plan(cache(),row,owned=['H&R'])
    assert result['state']=='clear' and result['would_remove']==['H&R']
    assert result['details'][0]['online'] is None and result['details'][0]['marker'] is False
    assert not plan(cache(),dict(row,tags=['H&R待核验','辅种']))['would_remove']
    assert not plan(cache(),dict(row,tags=['H&R待核验','辅种']))['can_transfer']
    assert plan(cache(True))['state']=='protected'
    assert plan(cache(), signals={'1':True})['state']=='protected'
    assert plan(cache(), restrictions={'1':{'id':'33','account_id':'17'}})['state']=='protected'


@pytest.mark.parametrize('override', [
    dict(error='error'),dict(login=True),dict(adapter='other'),dict(account_id='99'),dict(binding='x'),
    dict(negative_checked={}),dict(completed_round=NOW-2000),dict(cursor=['failed',1]),dict(details={}),
    dict(details={HASH:dict(at=NOW-169*3600,tid='28',marker=False)}),
    dict(details={HASH:dict(at=NOW-5,tid='29',marker=False)})])
def test_unavailable_personal_never_releases_legacy_protection(override):
    result = plan({**cache(), **override},dict(ROW,tags=['辅种','H&R'],seed_seconds=1000*3600),owned=['H&R'],detail_positive={"1":True})
    assert not result['can_transfer'] and not result['would_remove']


def test_personal_wins_over_detail_and_old_receipt():
    c = cache()
    r = dict(id="7",status="pending",completed_at=NOW-90,checked_at=NOW-5,torrent_id="28")
    c.update(tested=True,rows={'28':{'7':r}})
    prior={'1':dict(policy=RULE.model_dump(),binding=c['binding'])}
    assert plan(c,inherited=prior)['state']=='protected'
    c['details'][HASH]['marker']=True
    r['status']='passed'
    assert plan(c,inherited=prior)['state']=='released'
    r['completed_at']=NOW-7200
    assert not plan(c,inherited=prior)['can_transfer']


def test_rate_cache_and_backoff():
    c=cache()
    c['details'].clear()
    calls=[]
    def request(*args):
        calls.append(args[-1])
        return False
    args=(RULE, CFG, GW, c, [(TASK,[ROW])], {}, {}, threading.Event())
    budget={1:1}
    detail.collect(*args, request=request, clock=lambda:NOW,budget=budget)
    assert budget=={1:0} and calls==[HASH]
    detail.collect(*args, request=request, clock=lambda:NOW+10)
    assert calls==[HASH]
    def limited(*args):
        raise online.CheckError("详情页限流",retry_after=9000)
    c["details"].clear()
    detail.collect(*args,request=limited,clock=lambda:NOW+20)
    assert c["detail_next_at"]>=NOW+9020
    detail.collect(*args,request=request,clock=lambda:NOW+30)
    assert calls==[HASH]


def test_offsite_never_gets_cookie():
    with pytest.raises(online.CheckError):
        detail.request_marker(RULE,dict(SITE,url='https://audiences.me.example.org/'),'28',HASH)


def test_foreign_pending_and_auxiliary_tag_are_not_positive():
    rule = SiteRule(site_id=1)
    for tags in (['辅种'],['H&R待核验'],['转移做种','H&R待核验']):
        result = engine.evaluate(dict(ROW,tags=tags),{1:rule},{},TASK,CFG)
        assert result['state']=='unknown' and result['desired']=={'H&R待核验'}


def test_readded_hash_does_not_inherit_permission_and_ttl_is_capped():
    old = engine.prepare(ROW,TASK,CFG,{},None)
    old.update(owned=['H&R'],signals={'1':False})
    new = engine.prepare(dict(ROW,added_at=NOW-1),TASK,CFG,old,None)
    assert not new['owned'] and not new['signals']
    assert not plan(cache(),dict(ROW,added_at=NOW-1))['can_transfer']
    assert engine.fresh(plan(cache()), CFG, NOW)==NOW-40+30*60


def test_completed_after_sample_does_not_bypass_new_obligation():
    assert not plan(cache(),dict(ROW,completed_at=NOW-5))['can_transfer']
    older=cache()
    older['details'][HASH]['at']=ROW['added_at']-1
    assert not plan(older)['can_transfer']


def test_ttl_lapse_does_not_relabel_or_release():
    result=plan(dict(cache(),error="站点维护"),state="clear",detail_tracked=True)
    assert not result['would_add'] and not result['would_remove'] and not result['can_transfer']


def test_removed_seed_is_not_a_negative():
    page=HTML.replace('下载</td>', '该种子可能已被删除</td>')
    with pytest.raises(online.CheckError,match='本站详情不可用'):
        detail.parse_audiences(page,RULE,'28',HASH)


def test_only_legacy_unsubstantiated_source_protection_can_downgrade():
    row=dict(ROW,tags=['辅种','H&R'])
    c=dict(cache(),details={HASH:dict(error="详情不可用")})
    res=plan(c,row,owned=['H&R'])
    assert res['would_add']==['H&R待核验'] and res['would_remove']==['H&R']
    assert not res['can_transfer'] and not res['can_pause']
    for extra in [dict(signals={'1':True}),dict(restrictions={'1':{'id':'7'}}),
                  dict(detail_positive={'1':True}),dict(identity_conflict=True)]:
        assert not plan(c,row,owned=['H&R'],**extra)['would_remove']
    assert not plan(c,row,owned=[])['would_remove']
    assert not plan(c,dict(row,tags=['辅种','H&R','勿删']),owned=['H&R'])['would_remove']


def test_legacy_downgrade_first_adds_pending_and_never_exposes_task():
    row=dict(ROW,tags=['辅种','H&R'])
    record=dict(added_at=row['added_at'],hash=HASH,downloader='TR')
    def job():
        return plan(dict(cache(),details={}),row,owned=['H&R'])
    calls=[]
    def write(name,h,add=(),remove=(),**kw):
        calls.append((set(add),set(remove),kw["expected_tags"]))
        if add: raise RuntimeError("offline")
    gateway=SimpleNamespace(hr_tags=write)
    assert engine.write_labels(gateway,record,job(),threading.Event(),row["tags"])==([],[])
    assert calls==[({'H&R待核验'},set(),set(row["tags"]))]
    gateway.hr_tags=lambda *a,**kw:calls.append(kw['expected_tags'])
    assert engine.write_labels(gateway,record,job(),threading.Event(),row['tags'])==(['H&R待核验'],['H&R'])
    assert calls[-1]=={'辅种','H&R','H&R待核验'}


def test_pending_added_but_confirmed_removal_failed_resumes_safely():
    row=dict(ROW,tags=['辅种','H&R','H&R待核验'])
    res=plan(dict(cache(),details={}),row,owned=['H&R','H&R待核验'])
    assert res['would_add']==[] and res['would_remove']==['H&R']
    assert not plan(dict(cache(),details={}),row,owned=['H&R'])['would_remove']
