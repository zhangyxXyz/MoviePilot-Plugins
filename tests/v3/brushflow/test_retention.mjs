import test from 'node:test'
import assert from 'node:assert/strict'
import {
  globalDeleteRules, normalizeSettings, retentionLabel, settingsFromStatus, settingsIssue,
} from '../../../plugins.v3/brushflow/src/utils.js'

test('旧设置使用 48 小时，明确填 0 可关闭，保留期独立于做种和闲置要求', () => {
  const draft = settingsFromStatus({ global_min_seed_hours: 168, global_inactive_hours: 24 })
  assert.equal(draft.global_min_retention_hours, 48)
  assert.equal(retentionLabel(draft.global_min_retention_hours), '48 小时')
  for (const hours of [0, '0', 1, 48, '72', 87600]) {
    const updated = { ...draft, global_min_retention_hours: hours }
    assert.equal(settingsIssue(updated), null)
    const saved = normalizeSettings(updated)
    assert.equal(saved.global_min_retention_hours, Number(hours))
    assert.equal(settingsFromStatus(saved).global_min_retention_hours, Number(hours))
    assert.equal(saved.global_min_seed_hours, 168)
    assert.equal(saved.global_inactive_hours, 24)
  }
  assert.equal(retentionLabel(0), '已关闭')
})

test('清空、越界、非整数和错误类型不能关闭保护或提交到服务端', () => {
  for (const invalid of ['', ' ', -1, 87601, '1.5', 0.01, null, true, false, [], NaN, Infinity]) {
    const draft = { ...settingsFromStatus(), global_min_retention_hours: invalid }
    assert.equal(settingsIssue(draft).tab, 'general')
    assert.throws(() => normalizeSettings(draft), /最低保留期/)
    assert.equal(retentionLabel(invalid), '待修正')
  }
})

test('站点覆盖做种和闲置时长时仍显示全局保留期', () => {
  const policy = { global_proxy_delete: true, global_cleanup_mode: 'reclaim', global_min_retention_hours: 72 }
  const text = globalDeleteRules(policy, { min_seed_hours: 24, seed_inactivetime: 60 })
  assert.match(text, /最低保留期 72 小时/)
  assert.match(text, /累计做种至少 24 小时且连续未活动至少 1 小时/)
  assert.match(globalDeleteRules({ ...policy, global_min_retention_hours: 0 }), /最低保留期 已关闭/)
})

test('联动时只给零流量的 IYUU 副本设置独立观察期', () => {
  const draft = settingsFromStatus({ global_proxy_delete: true, global_cleanup_mode: 'reclaim',
    global_cleanup_roots: ['/data/Flow'], global_min_seed_hours: 0, global_inactive_hours: 48,
    global_iyuu_reclaim: true })
  assert.equal(draft.global_iyuu_grace_hours, 0)
  const saved = normalizeSettings({ ...draft, global_iyuu_grace_hours: '6' })
  assert.equal(saved.global_iyuu_grace_hours, 6)
  assert.equal(saved.global_min_retention_hours, 48)
  assert.match(globalDeleteRules(saved), /零流量辅种独立观察 6 小时/)
  for (const invalid of ['', null, false, -1, 0.5, 87601]) {
    assert.throws(() => normalizeSettings({ ...draft, global_iyuu_grace_hours: invalid }), /辅种观察期/)
  }
})
