import test from 'node:test'
import assert from 'node:assert/strict'
import {orderedIds,draft,lines} from '../../../plugins.v3/autosubscribe/src/utils.js'
test('drag task without changing task identity',()=>{const tasks=[{id:'a'},{id:'b'},{id:'c'}];assert.deepEqual(orderedIds(tasks,'c','a'),['c','a','b']);assert.deepEqual(tasks.map(t=>t.id),['a','b','c'])})
test('editing clones nested arrays and keeps id',()=>{const old={id:'a',actors:['成龙']};const d=draft(old);d.actors.push('其他');assert.equal(d.id,'a');assert.deepEqual(old.actors,['成龙'])})
test('parse actor lines and names',()=>assert.deepEqual(lines('成龙，成龙\n123'),['成龙','123']))

import {taskOperations, matchesMedia} from '../../../plugins.v3/autosubscribe/src/utils.js'

test('预览不覆盖正式扫描结论，重启后仍能区分两种记录', () => {
  const scan = {task_id:'t',preview:false,status:'failed',finished_at:10,error:'失败'}
  const preview = {task_id:'t',preview:true,status:'done',started_at:11,finished_at:13}
  const state = {runs:[scan,preview,{...scan,task_id:'other'}],plans:{t:{task_id:'t',time:12,would_add:3}}}
  for (const runtime of [{}, {t:preview}]) {
    const ops=taskOperations({...state,runtime}, 't')
    assert.deepEqual(ops.scan,scan)
    assert.equal(ops.preview.status,'done')
    assert.equal(ops.plan.would_add,3)
  }
})

test('失败、排队中、已停止或早于当前预览的计划不展示', () => {
  const plans={t:{task_id:'t',time:10,items:[{}]}}
  for(const status of ['failed','stopped','queued','running','done']) {
    const ops=taskOperations({plans,runtime:{t:{preview:true,status,started_at:12}}},'t')
    assert.equal(ops.plan,undefined)
  }
  assert.equal(taskOperations({plans,runtime:{t:{status:'running'}}},'t').plan.time,10)
  assert.equal(taskOperations({plans},'other').plan,undefined)
})

test('预览和历史筛选兼容清空值、大小写和类型', () => {
  const row={title:'After Hours',media_type:'movie'}
  assert.equal(matchesMedia(row,' after ','movie'),true)
  assert.equal(matchesMedia(row,'after','tv'),false)
  assert.equal(matchesMedia(row,null,null),true)
  assert.equal(matchesMedia({},'title',''),false)
})

test('仅在后续预览读到实时榜单时显示恢复，不改写正式扫描',()=>{
  const scan={task_id:'t',status:'failed',finished_at:10,error:'连接失败'}
  const preview={task_id:'t',status:'done',started_at:20,finished_at:25,scanned:10,preview:true,rank_live:true}
  const ops=(change={},time=22)=>taskOperations({runs:[scan,{...preview,...change}],plans:{t:{time}}},'t')
  assert.equal(ops().rankRecovered,true)
  assert.equal(ops().scan,scan)
  for(const patch of [{rank_live:false},{scanned:0},{status:'failed'},{started_at:9}])
    assert.ok(!ops(patch).rankRecovered)
  assert.ok(!ops({},2).rankRecovered)
})
