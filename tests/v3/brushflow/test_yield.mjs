import test from 'node:test'
import assert from 'node:assert/strict'
import {
  cloneTask, globalDeleteRules, globalDeleteSummary, lowYieldReclaimActive, normalizeSettings,
  normalizeTask, settingsFromStatus, settingsIssue,
} from '../../../plugins.v3/brushflow/src/utils.js'
import {
  sampleBytes, sampleDuration, sortYieldGroups, yieldRate,
} from '../../../plugins.v3/brushflow/src/yield.js'

test('旧配置保持发布时间优先，归零不保留，低上传量默认预览 1 MiB', () => {
  assert.equal(cloneTask().demand_priority, false)
  assert.equal(normalizeTask({ demand_priority: 'false' }).demand_priority, false)
  assert.equal(normalizeTask({ demand_priority: true }).demand_priority, true)
  const draft = settingsFromStatus()
  const saved = normalizeSettings(draft)
  assert.equal(saved.global_tracker_grace_hours, 0)
  assert.equal(saved.global_low_yield_mib, 1)
  assert.equal(saved.global_low_yield_reclaim, false)
  for (const [key, max, tab] of [
    ['global_tracker_grace_hours', 2, 'capacity'],
    ['global_low_yield_mib', 1024, 'general'],
  ]) {
    for (const bad of [true, false, null, '', ' ', -1, 0.1, max + 1, NaN]) {
      const invalid = { ...draft, [key]: bad }
      assert.equal(settingsIssue(invalid)?.tab, tab)
      assert.throws(() => normalizeSettings(invalid))
    }
    for (const value of ['0', 1, String(max)]) {
      const status = settingsFromStatus({ [key]: value })
      assert.equal(normalizeSettings(status)[key], Number(value))
    }
  }
})

test('小额上传回收必须明确开启，关闭容量回收或阈值后不会隐式复开', () => {
  const enabled = { global_proxy_delete: true, global_cleanup_mode: 'reclaim', global_inactive_hours: 24,
    global_min_seed_hours: 0, global_cleanup_roots: ['/data/Flow'], global_low_yield_reclaim: true, global_low_yield_mib: 1 }
  assert.equal(normalizeSettings(settingsFromStatus(enabled)).global_low_yield_reclaim, true)
  for (const patch of [
    { global_proxy_delete: false }, { global_cleanup_mode: 'preview' }, { global_cleanup_mode: 'retire' },
    { global_inactive_hours: 6 }, { global_inactive_hours: null }, { global_low_yield_mib: 0 },
    ...[1, 'true', 'false', undefined, null, false].map(global_low_yield_reclaim => ({ global_low_yield_reclaim })),
  ]) {
    const invalid = { ...enabled, ...patch }
    assert.equal(settingsFromStatus(invalid).global_low_yield_reclaim, false)
    const saved = normalizeSettings(invalid)
    assert.equal(saved.global_low_yield_reclaim, false)
    assert.equal(lowYieldReclaimActive({ ...enabled, global_low_yield_reclaim: saved.global_low_yield_reclaim }), false)
  }
  assert.match(globalDeleteSummary(enabled), /小额上传例外/)
  assert.match(globalDeleteRules(enabled), /近 24 小时有上传但不足 1 MiB.*闲置满 6 小时/)
  assert.doesNotMatch(globalDeleteRules(enabled, { seed_inactivetime: 24 * 60 }), /闲置满 6 小时/)
  assert.doesNotMatch(globalDeleteSummary(enabled, { seed_inactivetime: 24 * 60 }), /小额上传例外/)
})

test('区分零流量、空数据和样本不足，避免把不足 1 字节的比率显示为 0', () => {
  assert.equal(sampleBytes(null), '—')
  assert.equal(sampleBytes(0), '0 B')
  assert.equal(sampleBytes(0.01), '< 1 B')
  assert.equal(sampleBytes(1536 * 1024 ** 2), '1.5 GiB')
  assert.equal(sampleDuration({ hours: 0 }), '等待下一次采样')
  assert.equal(sampleDuration({ hours: 0.5 }), '30 分钟')
  assert.equal(yieldRate({ complete: false, hours: 1, per_gib: 0 }), null)
  assert.equal(yieldRate({ complete: true, hours: 24, per_gib: 0 }), 0)
})

test('日周独立排序，优先完整样本，预览仅依赖服务端判定，查询匹配辅种哈希', () => {
  const measured = per_gib => ({ hours: 24, complete: true, per_gib })
  const groups = [
    { hash: 'x', name: '新加入', day: { hours: 1, complete: false, per_gib: 0 } },
    { hash: 'y', site: '观众', day: measured(0), week: measured(11) },
    { hash: 'z', hashes: ['z','aBC'], day: measured(1), week: measured(10), low_candidate: true },
  ]
  const list = (period, order, query = '') => sortYieldGroups(groups, period, order, query).map(g => g.hash)
  assert.deepEqual(list('day','low'), ['y','z','x'])
  assert.deepEqual(list('day','high'), ['z','y','x'])
  assert.deepEqual(list('week','low'), ['z','y','x'])
  assert.deepEqual(list('day','preview'), ['z'])
  assert.deepEqual(list('day','low',' abc '), ['z'])
  assert.deepEqual(list('day','low','观众'), ['y'])
  assert.deepEqual(list('day','low','新'), ['x'])
  assert.deepEqual(groups.map(g => g.hash), ['x','y','z'])
})
