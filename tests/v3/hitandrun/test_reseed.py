from types import SimpleNamespace
from unittest.mock import Mock
from copy import deepcopy
import pytest
from app.plugins.hitandrun import reseed, online, engine
from .test_online import SITE, RULE, TASK, CFG, NOW, ROW

K = 'a'*40
ROW_OK = dict(ROW, added_at=NOW-1300000,completed_at=NOW-1299999,downloaded=0,
              seed_seconds=1100000,total_size=1024,tags=['已整理'],name='test')
SITE_OK = dict(SITE,is_active=True)
DETAIL = f"""<a href="https://carpt.net/userdetails.php?id=777">本人</a>
<a href="download.php?id=111">种子</a>
<table><tr><td>种子文件</td><td><table><tr><td>Hash码:&nbsp;{K}</td></tr></table></td></tr></table>"""
LIST = """<table><tr><td>标题</td><td>下载</td><td>做种时间</td></tr><tr>
<td><a href="details.php?id=111">x</a></td><td>0.00 KB</td><td>13天01:00:13</td></tr></table>"""


@pytest.fixture
def case(monkeypatch):
    monkeypatch.setattr(reseed.time,'time',lambda:NOW)
    cache=dict(binding=online.fingerprint(RULE,SITE_OK), account_id='777', adapter='carpt',
               tested=True, categories=['pending','failed','passed','pardoned'], cursor=['pending',0],
               completed_round=NOW-50, negative_checked={'pending':NOW-61,'failed':NOW-60},rows={})
    gw=SimpleNamespace(policies={1:RULE}, sites={1:SITE_OK.copy()},snapshot=lambda *a:[ROW_OK],
                       service=lambda name:SimpleNamespace(type='qbittorrent'))
    req=Mock(side_effect=[LIST,DETAIL])
    monkeypatch.setattr(online,'request_html',req)
    stop=SimpleNamespace(is_set=lambda:False,wait=lambda t:False)
    proof=reseed.collect(RULE,TASK,CFG,gw,cache,{K:'111'},stop)['QB:'+K]
    assert [c.args[2] for c in req.call_args_list]==['getusertorrentlistajax.php','details.php']
    record=dict(downloader='QB',hash=K,added_at=ROW_OK['added_at'],signals={})
    result=engine.plan(ROW_OK,TASK,CFG,record,gw,{'1':cache},NOW)
    assert result['can_transfer'] and not result['reclaim_until']
    return proof,record,deepcopy(ROW_OK),gw,cache,result


def check(case):
    proof,record,row,gw,cache,result=case
    reseed.apply(proof,record,row,TASK,CFG,gw,{'1':cache},result,NOW)
    return result['reclaim_until']


def test_bound_supplement(case):
    assert NOW < check(case) <= NOW-61+RULE.options(CFG.defaults).ttl_minutes*60


@pytest.mark.parametrize('event', ['failed','pending','expired','switched','old','readd','tag','traffic',
                                    'progress','label','binding','identity','login','partial','conflict',
                                    'late','hash','lost','local','notreleased','source','time','mismatch','offline'])
def test_supplement_fail_closed(case,event):
    proof,record,row,gw,cache,result=case
    if event in ('failed','pending'): cache['rows']['111']={'42':{'status':event}}
    if event=='expired': cache['negative_checked']['failed']-=100000
    if event=='switched': cache['account_id']='42'
    if event=='old': proof['at']-=100000
    if event=='readd': row['added_at']+=1
    if event=='traffic': row['downloaded']=1
    if event=='tag': row['tags'].append('H&R')
    if event=='progress': row['completed']=False
    if event=='label': record['signals']={'1':True}
    if event=='binding': gw.sites[1]['cookie']='changed'
    if event=='identity': record['identity_conflict']=True
    if event=='login': cache['login']=True
    if event=='partial': cache['cursor']=['passed',1]
    if event=='conflict': record['restrictions']={'1':{'status':'failed'}}
    if event=='late': proof['at']=NOW+40
    if event=='hash': row['hash']='b'*40
    if event=='lost': row['sites_complete']=False
    if event=='local': row['seed_seconds']=10
    if event=='notreleased': result['can_transfer']=False
    if event=='source': record['torrent_ids']={'1':'222'}
    if event=='time': proof['seconds']=1
    if event=='mismatch': row['detail_id']='999'
    if event=='offline': cache['error']='超时'
    assert check(case)==0


@pytest.mark.parametrize('before,after',[('777','888'),('id=111','id=222'),(K,'b'*40),('种子文件','介绍')])
def test_detail_identity(before,after):
    assert not reseed.detail_matches(DETAIL.replace(before,after),RULE,'111',K)


@pytest.mark.parametrize('change',['0.01 KB','0.00 MB','','unknown','0.00 KB 1 GB'])
def test_no_nonzero_or_indeterminate_download(change):
    assert reseed.listing(LIST.replace('0.00 KB',change),'carpt')['111']==0


def test_unknown_header():
    with pytest.raises(online.CheckError):
        reseed.listing(LIST.replace('下载','大小'),'carpt')
