import test from 'node:test'
import assert from 'node:assert/strict'
import {
  settingsFromStatus, normalizeSettings, globalDeleteRules, iyuuReclaimActive,
} from '../../../plugins.v3/brushflow/src/utils.js'

const configured = {
  global_cleanup_mode: 'reclaim',
  global_cleanup_roots: ['/media/flow'],
  global_proxy_delete: true,
  global_iyuu_reclaim: true,
  global_iyuu_exempt_sites: [7],
  global_min_seed_hours: 168,
  global_inactive_hours: 48,
}

test('IYUU 联动要求明确开启且容量策略允许回收文件', () => {
  for (const override of [
    { global_iyuu_reclaim: undefined }, { global_iyuu_reclaim: 'true' }, { global_iyuu_reclaim: 1 },
    { global_iyuu_reclaim: false }, { global_proxy_delete: false }, { global_cleanup_mode: 'preview' },
    { global_cleanup_mode: 'retire' }, { global_cleanup_mode: null },
  ]) {
    const status = { ...configured, ...override }
    const draft = settingsFromStatus(status)
    assert.equal(iyuuReclaimActive(draft), false)
    assert.equal(normalizeSettings(status).global_iyuu_reclaim, false)
    assert.equal('global_iyuu_exempt_sites' in normalizeSettings(status), false)
    assert.doesNotMatch(globalDeleteRules(status), /允许联动/)
  }
})

test('忽略旧免考名单，不写回助手策略，保留联动开关', () => {
  const draft = settingsFromStatus(configured)
  assert.equal('global_iyuu_exempt_sites' in draft, false)
  assert.deepEqual(configured.global_iyuu_exempt_sites, [7])
  assert.equal('global_iyuu_exempt_sites' in normalizeSettings(configured), false)
  const saved = normalizeSettings(draft)
  assert.equal(saved.global_iyuu_reclaim, true)
  assert.equal(saved.global_inactive_hours, 48)
  assert.equal(saved.global_stall_reclaim, false)
  assert.match(globalDeleteRules(draft), /做种时长只看主种/)
})

test('联动回收依然使用已有的目录校验、闲置时长和主种做种目标', () => {
  assert.throws(() => normalizeSettings({ ...configured, global_cleanup_roots: [] }), /独立刷流目录/)
  assert.match(globalDeleteRules(configured), /168 小时且连续未活动至少 48 小时/)
  assert.match(globalDeleteRules({ ...configured, global_iyuu_reclaim: false }), /独占任务/)
})
