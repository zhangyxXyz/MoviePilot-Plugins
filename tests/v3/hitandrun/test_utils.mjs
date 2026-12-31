import test from 'node:test'
import assert from 'node:assert/strict'
import { tags, errorText, unwrap } from '../../../plugins.v3/hitandrun/src/utils.js'

test('识别整条 H&R 标签及来源标签', () => {
  assert.deepEqual(tags(['H&R，保留,辅种','H&R','H&R待核验']),['H&R','保留','辅种','H&R待核验'])
})
test('宿主插件响应和校验失败的处理', () => {
  assert.equal(unwrap({data:{success:true,data:{fresh:true}}}).fresh,true)
  assert.throws(()=>unwrap({success:false,message:'请先绑定'}),/请先绑定/)
  assert.equal(errorText({response:{data:{detail:[{msg:'站点冲突'}]}}}),'站点冲突')
})

import {hasAccountCheck, detailRange, detailDefaults, markerLabel, personalLabel, stallLimit, stallSummary} from '../../../plugins.v3/hitandrun/src/utils.js'

const binding = {site_id:2, adapter:'audiences', account_id:'123'}
const empty = {...binding, completed_round:1700000000, tested:false, categories:['pending','failed','pardoned','passed']}
const strategy = {...binding, detection:'detail', mode:'prefer'}

test('停滞回收默认关闭，只接受 0 至 1024 的整数', () => {
  for (const value of [0,1,1024]) assert.equal(stallLimit(value),true)
  for (const value of [-1,0.1,1025,NaN,Infinity,null,undefined,true,'','1'])
    assert.equal(typeof stallLimit(value),'string')
  assert.equal(stallSummary({}),'关闭')
  assert.equal(stallSummary({stall_reclaim_mib:0}),'关闭')
  assert.match(stallSummary({...strategy,stall_reclaim_mib:1025}),/未生效/)
})
test('停滞回收按站点覆盖和默认权限展示，详情优先维持原保护', () => {
  const rule = {...strategy,detection:'all',trigger:'completed',stall_reclaim_mib:1,allow_pause:null}
  const defaults = {allow_pause:true,apply_tags:true}
  const active = stallSummary(rule,defaults)
  assert.match(active,/允许暂停且重试耗尽/)
  assert.match(active,/≤ 1 MiB.*1%.*无完整分块.*查全本人记录/)
  assert.match(stallSummary({...rule,detection:'detail'},defaults),/未生效.*详情优先沿用原有考核保护/)
  assert.match(stallSummary(strategy,defaults),/关闭.*不适用低下载量回收/)
  assert.match(active,/共享文件和手动保护/)
  assert.doesNotMatch(stallSummary({...rule,...defaults,detection:'all',mode:'only'}),/未生效|详情有考核标记/)
  assert.match(stallSummary(rule),/未生效/)
  for (const change of [{mode:'local'},{adapter:null},{account_id:''},{trigger:'added'},{trigger:'unknown'},
                        {allow_pause:false},{apply_tags:false}])
    assert.match(stallSummary({...rule,...change},defaults),/未生效/)
})

test('同一账号的空表只允许保存详情优先策略，其他策略仍需真实样本', () => {
  assert.equal(hasAccountCheck(strategy, binding, empty), true)
  assert.equal(hasAccountCheck({...strategy,mode:'only'}, binding, empty), true)
  assert.equal(hasAccountCheck({...strategy,detection:'all'}, binding, empty), false)
  assert.equal(hasAccountCheck({...strategy,detection:'marked'}, binding, {...empty,tested:true}), true)
})
test('不复用未绑定、跨站、跨账号、失败和不完整的空表测试', () => {
  for (const change of [{adapter:'carpt'},{account_id:'321'},{site_id:3},{account_id:''}])
    assert.equal(hasAccountCheck({...strategy,...change}, binding, empty),false)
  for (const change of [{account_id:'432'},{adapter:'carpt'},{login:true},{error:'读取失败'},{completed_round:null}])
    assert.equal(hasAccountCheck(strategy, binding, {...empty,...change}),false)
  assert.equal(hasAccountCheck(strategy,binding,undefined),false)
})
test('详情缓存和批量上限分别校验边界和整型',()=>{
  for (const [key,max] of [['detail_ttl_hours',720], ['detail_batch',10]]) {
    for (const v of [1,max,detailDefaults[key]]) assert.equal(detailRange(v,1,max),true)
    for (const v of [0,-1,max+1,0.5,'',null,undefined,'oops']) assert.equal(typeof detailRange(v,1,max),'string')
  }
})
test('标签、详情标记和个人考核分别展示',()=>{
  assert.equal(markerLabel(true),'识别到 H&R 标记')
  assert.equal(markerLabel(false),'未见 H&R 标记')
  assert.equal(markerLabel(null),'标记待核验')
  assert.equal(markerLabel('false'),'标记待核验')
  assert.equal(personalLabel({marker:false,online:'pending'}),'考察中')
  assert.equal(personalLabel({marker:true}),'暂无个人结论')
  assert.equal(personalLabel({online:'passed'}),'已达标')
})

import {recordBucket, exemptSites} from '../../../plugins.v3/hitandrun/src/utils.js'

test('只提供已有规则且在当前下载器范围内的免考站点', () => {
  const sites = [{value:1}, {value:2}, {value:3}]
  const rules = [{site_id:1}, {site_id:3}]
  assert.deepEqual(exemptSites(sites,rules,null),[sites[0],sites[2]])
  assert.deepEqual(exemptSites(sites,rules,[2,3]),[sites[2]])
  assert.deepEqual(exemptSites(sites,rules,[]),[])
})

test('本地等待、待核验、实际失败、临期和免考分别计数', () => {
  const bucket = d=>recordBucket({details:[{site_id:2,state:'unknown',...d}]},2)
  assert.equal(bucket({local_wait:true}), 'waiting')
  assert.equal(bucket({reason:'等待完成及本地达标'}), 'waiting')
  assert.equal(bucket({}), 'verify')
  assert.equal(bucket({state:'protected',mode:'prefer',online:null}), 'verify')
  assert.equal(bucket({state:'protected',mode:'prefer',online:'pending'}), '')
  assert.equal(bucket({urgent:true}), 'urgent')
  assert.equal(bucket({urgent:true,state:'protected',online:'failed'}), 'failed')
  assert.equal(bucket({error:'详情请求失败'}), 'failed')
  assert.equal(bucket({state:'clear',exempt:true}), 'exempt')
  assert.equal(bucket({state:'released',online:'exempt'}), 'exempt')
  assert.equal(recordBucket({error:'更新失败'}), 'failed')
})

test('历史、已解除、已过期和其他站点的临期标记不会误报', () => {
  const row = {details:[{site_id:1,state:'released',urgent:true},{site_id:2,state:'protected',urgent:true}]}
  assert.equal(recordBucket(row,1),'')
  assert.equal(recordBucket(row,2),'urgent')
  assert.equal(recordBucket({...row,absent:true,error:'已删除'},2),'')
  assert.equal(recordBucket({...row,history_exempt:true},2),'')
  assert.equal(recordBucket({details:[{state:'clear',urgent:true}]}),'')
  assert.equal(recordBucket({details:[{state:'protected',urgent:true,deadline:100}]}),'')
})

import {activeSiteTasks, setExemptSites, updateSiteTasks} from '../../../plugins.v3/hitandrun/src/utils.js'

test('从站点反向更新只改动当前生效范围内的下载器，保留停用任务和其他站点', () => {
  const tasks=[
    {id:'main',enabled:true,exempt_site_ids:[2],reclaim_exempt:true,extra_tags:['辅种']},
    {id:'disabled',enabled:false,exempt_site_ids:[1]},
    {id:'other',enabled:true,site_ids:[2],exempt_site_ids:[2]},
    {id:'legacy',enabled:true,site_ids:null},
  ]
  assert.deepEqual(activeSiteTasks(tasks,1).map(t=>t.id),['main','legacy'])
  updateSiteTasks(tasks,1,['main','other','legacy'])
  assert.deepEqual(tasks[0],{id:'main',enabled:true,exempt_site_ids:[2,1],reclaim_exempt:true,extra_tags:['辅种']})
  assert.deepEqual(tasks[1].exempt_site_ids,[1])
  assert.deepEqual(tasks[2].exempt_site_ids,[2])
  assert.deepEqual(tasks[3].exempt_site_ids,[1])
  assert.ok(!tasks[3].reclaim_exempt)
  updateSiteTasks(tasks,1,[])
  assert.deepEqual(tasks[0].exempt_site_ids,[2])
  assert.ok(tasks[0].reclaim_exempt)
  updateSiteTasks(tasks,2,[])
  assert.equal(tasks[0].reclaim_exempt,false)
})
test('缩小生效范围和删除最后一个免考站点会关闭回收免考', () => {
  const task={site_ids:[3],exempt_site_ids:[1],reclaim_exempt:true}
  setExemptSites(task,task.exempt_site_ids)
  assert.deepEqual(task.exempt_site_ids,[])
  assert.equal(task.reclaim_exempt,false)
  setExemptSites(task,[3])
  assert.equal(task.reclaim_exempt,false)
})
