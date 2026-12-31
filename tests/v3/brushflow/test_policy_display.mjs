import test from 'node:test'
import assert from 'node:assert/strict'
import { settingsIssue, settingsFromStatus, torrentStateLabel, globalDeleteSections, globalDeleteRules, normalizeSettings, normalizeTask, effectiveDeleteSettings } from '../../../plugins.v3/brushflow/src/utils.js'

test('status contains only lifecycle state, never policy or deletion reason', () => {
  assert.equal(torrentStateLabel({ size: 100, downloaded: 100, hit_and_run: true }), '做种中')
  assert.equal(torrentStateLabel({ size: 100, downloaded: 30 }), '下载中 30%')
  assert.equal(torrentStateLabel({ deleted: true, delete_reason: 'long reason' }), '已删除')
})
test('full explanation covers all enabled global conditions', () => {
  const settings = {global_min_seed_hours:168,global_inactive_hours:48,global_seed_ratio:2,
    global_seed_size:10,global_download_time:24,global_seed_avgspeed:5,global_hr_seed_time:240,global_del_no_free:true}
  const text = globalDeleteRules(settings)
  for (const expected of ['168 小时','48 小时','分享率达到 2','上传量达到 10 GiB','下载超过 24 小时','低于 5 KiB/s','H&R','促销过期']) assert.ok(text.includes(expected), expected)
})
test('saving preserves all restored conditions and disabled blanks', () => {
  const settings = normalizeSettings({global_proxy_delete:true,global_delete_size_range:'450-550',
    global_seed_ratio:'2',global_seed_size:'',global_download_time:'24',global_seed_avgspeed:'5',
    global_hr_seed_time:'240',global_del_no_free:true,global_delete_except_tags:'MOVIEPILOT,H&R'})
  assert.equal(settings.global_seed_ratio, 2)
  assert.equal(settings.global_seed_size, null)
  assert.equal(settings.global_download_time, 24)
  assert.equal(settings.global_seed_avgspeed, 5)
  assert.equal(settings.global_hr_seed_time, 240)
  assert.equal(settings.global_del_no_free, true)
  assert.equal(settings.global_delete_except_tags, 'MOVIEPILOT,H&R')
})

test('task overrides are reflected in actual policy text and false remains explicit', () => {
  const settings = { global_min_seed_hours: 168, global_inactive_hours: 48, global_seed_ratio: 2, global_del_no_free: true }
  const task = normalizeTask({ min_seed_hours: 72, seed_inactivetime: 60, seed_ratio: 4, del_no_free: false })
  const text = globalDeleteRules(settings, task)
  for (const value of ['72 小时', '1 小时', '分享率达到 4']) assert.ok(text.includes(value), value)
  for (const value of ['168 小时', '48 小时', '分享率达到 2', '促销过期']) assert.ok(!text.includes(value), value)
  const inherited = effectiveDeleteSettings(settings, normalizeTask({ seed_ratio: '', del_no_free: null }))
  assert.equal(inherited.global_seed_ratio, 2)
  assert.equal(inherited.global_del_no_free, true)
})

test('HR policy is owned by helper; consumer describes labels and shared AND', () => {
  const text = globalDeleteRules({global_min_seed_hours:168,global_inactive_hours:48,global_hr_seed_time:336})
  for (const value of ['168 小时','48 小时','H&R 标签由助手维护','且关系']) assert.ok(text.includes(value),value)
  assert.ok(!text.includes('336'))
  assert.ok(!text.includes('实时 H&R 联动'))
})

test('settings preserve site-specific criteria and report invalid fields on their own tab', () => {
  const draft = settingsFromStatus({global_proxy_delete: true, global_delete_size_range: '450-550'})
  assert.equal(settingsIssue(draft, 450, 550), null)
  assert.equal(settingsIssue({...draft, global_disksize: -1}, 450, 550).tab, 'general')
  assert.equal(settingsIssue({...draft, global_maxdlcount: 1.5}, 450, 550).tab, 'general')
  assert.equal(settingsIssue(draft, 550, 450).tab, 'capacity')
  assert.equal(settingsIssue({...draft, global_cleanup_mode: 'reclaim'}, 450, 550).tab, 'capacity')
  assert.equal(settingsIssue({...draft, global_stall_after: '2026-12-30T08:00:00'}, 450, 550).tab, 'stall')
  assert.equal(settingsIssue({...draft, global_retry_limit: 21}, 450, 550).tab, 'stall')
  assert.equal(settingsIssue({...draft, global_proxy_delete: false}, null, null), null)
})

test('策略分组从站点和全局配置生成，排队与 Tracker 观察独立', () => {
  const cfg = { global_proxy_delete:true, global_cleanup_mode:'reclaim', global_min_seed_hours:0,
    global_delete_size_range:'410-605', global_inactive_hours:48, global_queued_retention_hours:240,
    global_stale_demand_hours:52, global_tracker_grace_hours:2, global_iyuu_reclaim:true, global_iyuu_grace_hours:6 }
  const sections = task => Object.fromEntries(globalDeleteSections(cfg, task).map(s=>[s.title, s.lines.join(' ')]))
  const rules = sections({seed_inactivetime:90})
  assert.match(rules['容量清理'], /605 GiB.*410 GiB/)
  assert.match(rules['保留条件'], /1.5 小时/)
  assert.match(rules['排队保护'], /240 小时/)
  assert.match(rules.Tracker, /52 小时.*168 小时/)
  assert.match(rules.Tracker, /原有进度最多保留 2 小时/)
  assert.doesNotMatch(rules.Tracker, /240 小时/)
  assert.match(rules['IYUU 辅种'], /6 小时/)
  assert.equal(sections({min_seed_hours:24})['排队保护'], undefined)
})
