import test from 'node:test'
import assert from 'node:assert/strict'
import {
  settingsFromStatus, normalizeSettings, canReclaimStalls, validCleanupRoots, capacityModeLabel,
  stallReportText, globalDeleteSummary, globalDeleteRules,
} from '../../../plugins.v3/brushflow/src/utils.js'

const enabled = {
  global_stall_enabled: true,
  global_stall_pause: true,
  global_stall_resume: true,
  global_retry_limit: 3,
  global_stall_reclaim: true,
  global_cleanup_roots: ['/media/Flow'],
}

test('old status and invalid switch data never enable destructive cleanup', () => {
  for (const value of [undefined, 'false', 'true', 1, null]) {
    const draft = settingsFromStatus({ ...enabled, global_stall_reclaim: value })
    assert.equal(normalizeSettings(draft).global_stall_reclaim, false)
    assert.equal(draft.global_cleanup_mode, 'preview')
  }
  const draft = settingsFromStatus({ ...enabled, global_stall_reclaim: false, global_cleanup_mode: 'reclaim' })
  assert.equal(normalizeSettings(draft).global_stall_reclaim, false)
})

test('roundtrip preserves unrelated global options, isolates paths and omits runtime data', () => {
  const draft = settingsFromStatus({
    ...enabled, global_future_field: 'keep', global_proxy_delete: false,
    global_cleanup_mode: 'preview', tasks: [1], stall_reclaim: { pending: true }, capacity_preview: {},
  })
  draft.global_cleanup_roots.push('/media/Flow2')
  assert.deepEqual(enabled.global_cleanup_roots, ['/media/Flow'])
  const saved = normalizeSettings(draft)
  assert.equal(saved.global_stall_reclaim, true)
  assert.equal(saved.global_cleanup_mode, 'preview')
  assert.equal(saved.global_future_field, 'keep')
  assert.equal(capacityModeLabel(saved), '关闭')
  for (const key of ['tasks', 'stall_reclaim', 'capacity_preview']) assert.ok(!(key in saved))
})

test('stall cleanup requires enabled checks, pause, resume and a positive retry count', () => {
  for (const key of ['global_stall_enabled', 'global_stall_pause', 'global_stall_resume']) {
    assert.equal(normalizeSettings({ ...enabled, [key]: false }).global_stall_reclaim, false)
  }
  for (const value of [0, '0', null, '', -1, 2.5, 21]) {
    assert.equal(canReclaimStalls({ ...enabled, global_retry_limit: value }), false)
  }
  assert.equal(canReclaimStalls(enabled), true)
})

test('either file cleanup mode needs valid roots; preview and retirement alone do not', () => {
  for (const roots of [[], ['/'], ['//'], ['/./'], ['relative'], ['/media/../flow'], ['/media/Flow', ''], {}]) {
    assert.equal(validCleanupRoots(roots), false)
    assert.throws(() => normalizeSettings({ ...enabled, global_cleanup_roots: roots }), /独立刷流目录/)
    assert.throws(() => normalizeSettings({
      global_proxy_delete: true, global_cleanup_mode: 'reclaim', global_cleanup_roots: roots,
    }), /独立刷流目录/)
  }
  assert.equal(validCleanupRoots(['/downloads/Flow', '/媒体/下载目录']), true)
  for (const mode of ['retire', 'preview']) {
    assert.equal(normalizeSettings({ global_proxy_delete: true, global_cleanup_mode: mode }).global_cleanup_mode, mode)
  }
})

test('capacity reclaim describes both targets and excludes unfinished downloads', () => {
  const settings = {
    global_proxy_delete: true, global_cleanup_mode: 'reclaim', global_min_seed_hours: 168, global_inactive_hours: 48,
    global_download_time: 24, global_del_no_free: true, global_seed_ratio: 2,
  }
  assert.match(globalDeleteRules(settings), /168 小时且连续未活动至少 48 小时/)
  assert.doesNotMatch(globalDeleteRules(settings), /下载超过|促销过期/)
  assert.match(globalDeleteSummary(settings, { min_seed_hours: 30, seed_inactivetime: 60 }), /30小时且闲置≥1小时/)
  assert.match(globalDeleteSummary({ ...settings, global_inactive_hours: null }), /保留/)
  assert.match(globalDeleteSummary({ ...settings, global_cleanup_mode: 'preview' }), /或/)
  assert.equal(capacityModeLabel(settings), '移除任务并回收文件')
})

test('report handles no history, retained files, possible failure and zero-file retirement', () => {
  assert.equal(stallReportText({}), '')
  const last = { at: 1798568555, hash: 'abcd0123456789', files: 0 }
  assert.match(stallReportText({ ...last, state: 'reclaimed' }), /abcd012345 · 已退任务，删除 0 个文件/)
  assert.match(stallReportText({ ...last, state: 'files_held' }), /保留/)
  assert.match(stallReportText({ ...last, state: 'unconfirmed' }), /待核实/)
  assert.doesNotMatch(stallReportText({ ...last, state: 'other' }), /删除/)
})
