import test from 'node:test'
import assert from 'node:assert/strict'
import {
  admissionText, capacitySkipGroups, effectiveDeleteSettings, globalDeleteRules, globalDeleteSummary, normalizeSettings, normalizeTask,
  onDemandActive, settingsFromStatus, settingsIssue,
} from '../../../plugins.v3/brushflow/src/utils.js'

const active = {
  global_proxy_delete: true, global_cleanup_mode: 'reclaim', global_disksize: 600,
  global_cleanup_roots: ['/media/Flow'], global_delete_size_range: '450-550',
  global_min_seed_hours: 168, global_inactive_hours: 48,
}

test('按需清理单独显示缺口与回收量，空记录和异常结果不会误报成功', () => {
  assert.equal(admissionText(null), '')
  assert.equal(admissionText({ status: 'not_ready', needed: 10 * 1024 ** 3, reclaimed: 0 }),
    '按需清理 · 缺口 10.00 GiB · 回收 0.00 GiB · 待复核')
  assert.match(admissionText({ status: 'files_held' }), /保留/)
  assert.match(admissionText({ status: 'verification_failed' }), /待核实/)
  assert.match(admissionText({ status: 'insufficient_verified_space' }), /空间不足/)
  assert.doesNotMatch(admissionText({ status: 'unknown' }), /已腾出/)
})

test('按原始原因匹配跳过明细，保留旧报告和缺少名称的汇总', () => {
  const idle = '主种连续闲置 2/48 小时'
  const held = '辅种最低保留期未满 48 小时'
  const skipped = { [idle]: 1, [held]: 3 }
  const legacy = [{ reason: held, count: 3, items: [] }, { reason: idle, count: 1, items: [] }]
  assert.deepEqual(capacitySkipGroups(), [])
  assert.deepEqual(capacitySkipGroups({ skipped }), legacy)
  assert.deepEqual(capacitySkipGroups({ skipped, skip_details: null }), legacy)
  const groups = capacitySkipGroups({ skipped, skip_details: [
    null, { reason: held }, { reason: '主种连续闲置 3/48 小时', name: '无对应汇总' },
    { reason: held, name: '同名', hash: 'a12345678', member_name: '副本', member_hash: 'c12345678', progress: '已保留 12/48 小时' },
    { reason: idle, hash: 'd12345678' },
    { reason: held, name: '同名', hash: 'b12345678', progress: '已保留 17/48 小时' },
  ] })
  assert.equal(groups[0].count, 3)
  assert.deepEqual(groups[0].items, [
    { main: '同名 · a1234567', member: '副本 · c1234567', progress: '已保留 12/48 小时' },
    { main: '同名 · b1234567', member: '', progress: '已保留 17/48 小时' },
  ])
  assert.deepEqual(groups[1].items, [{ main: 'd1234567', member: '', progress: '' }])
})

test('旧设置继续要求累计做种，只有明确填写 0 才取消', () => {
  const draft = settingsFromStatus(active)
  assert.equal(draft.global_queued_retention_hours, 168)
  assert.equal(draft.global_stale_demand_hours, 0)
  assert.equal(draft.global_on_demand_cleanup, false)
  assert.equal(normalizeSettings(draft).global_min_seed_hours, 168)
  assert.match(globalDeleteRules(draft), /累计做种至少 168 小时/)
  for (const input of [null, '', undefined]) {
    const site = normalizeTask({ min_seed_hours: input })
    assert.equal(site.min_seed_hours, null)
    assert.equal(effectiveDeleteSettings(draft, site).global_min_seed_hours, 168)
    assert.match(globalDeleteSummary({ ...draft, global_min_seed_hours: input }), /保留任务/)
  }
  for (const value of ['0', 0]) {
    const site = normalizeTask({ min_seed_hours: value, seed_time: 72 })
    assert.equal(effectiveDeleteSettings(draft, site).global_min_seed_hours, 0)
    assert.match(globalDeleteRules(draft, site), /不要求累计做种，连续未活动至少 48 小时。排队主种还须完成满 168 小时/)
    const saved = normalizeSettings({ ...draft, global_min_seed_hours: value })
    assert.equal(settingsFromStatus(saved).global_min_seed_hours, 0)
    assert.match(globalDeleteSummary(saved), /闲置≥2天.*7天/)
    assert.match(globalDeleteRules({ ...saved, global_queued_retention_hours: 0 }), /排队主种始终保留/)
    assert.match(globalDeleteRules({ ...saved, global_inactive_hours: null }), /保留任务/)
    assert.match(globalDeleteSummary(saved, { min_seed_hours: 24 }), /做种≥1天且闲置≥2天/)
  }
})

test('排队保护、Tracker 观察、按需清理设置可保存、读取和预览', () => {
  const input = { ...active, global_on_demand_cleanup: true, global_min_seed_hours: 0,
    global_queued_retention_hours: '240', global_stale_demand_hours: '48' }
  const saved = normalizeSettings(input)
  assert.equal(saved.global_queued_retention_hours, 240)
  assert.equal(saved.global_stale_demand_hours, 48)
  assert.equal(saved.global_on_demand_cleanup, true)
  const draft = settingsFromStatus(saved)
  assert.equal(settingsIssue(draft, 450, 550), null)
  assert.match(globalDeleteRules(draft), /240 小时.*单人观察 48 小时无活动.*多人观察 168 小时无活动.*按缺口提前清理/)
  assert.doesNotMatch(globalDeleteRules(draft), /完成满\s*(7\s*天|168\s*小时)/)
  assert.match(globalDeleteRules({ ...draft, global_stale_demand_hours: 192 }), /单人观察 192 小时无活动.*多人观察 192 小时无活动/)
  for (const override of [
    { global_on_demand_cleanup: 'true' }, { global_on_demand_cleanup: 1 }, { global_disksize: 0 },
    { global_proxy_delete: false }, { global_cleanup_mode: 'retire' }, { global_cleanup_mode: 'preview' },
  ]) {
    const off = { ...input, ...override }
    assert.equal(onDemandActive(off), false)
    assert.equal(normalizeSettings(off).global_on_demand_cleanup, false)
    assert.doesNotMatch(globalDeleteRules(off), /按缺口提前清理/)
  }
})

test('禁用与无效输入有区分，清空或输入过短的观察期会提示', () => {
  for (const key of ['global_queued_retention_hours', 'global_stale_demand_hours']) {
    for (const value of [null, false, true, '', ' ', '24.5', -1, 87601, NaN, Infinity,
      ...(key === 'global_stale_demand_hours' ? [1, '47'] : [])]) {
      const draft = { ...settingsFromStatus(active), [key]: value }
      assert.equal(settingsIssue(draft, 450, 550)?.tab, 'capacity')
      assert.throws(() => normalizeSettings(draft), /Tracker|排队/)
    }
    for (const value of [0, '0', 48, '87600']) {
      const draft = { ...settingsFromStatus(active), [key]: value }
      assert.equal(settingsIssue(draft, 450, 550), null)
      assert.equal(normalizeSettings(draft)[key], Number(value))
    }
  }
  for (const v of [false, true, ' ', -1, Infinity, NaN]) {
    assert.throws(() => normalizeSettings({ ...active, global_min_seed_hours: v }), /累计做种/)
  }
})
