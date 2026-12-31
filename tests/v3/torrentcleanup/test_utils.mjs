import test from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
const { reactive } = createRequire(new URL('../../../plugins.v3/torrentcleanup/package.json', import.meta.url))('vue')
import { reviewKindColor, announceColor, reportedSuccessWithWarning, sharedReviewHash, duplicateError, reviewDraft, reviewSites, archiveError, reviewPreviewError, reviewSchedule, orphanDownloaders, setOrphanDownloader,
  orphanHashes, orphanError, retirementSites, retirementError, taskDraft, conditionDraft, normalizeTask, canExecute, unwrap, errorText, tags } from '../../../plugins.v3/torrentcleanup/src/utils.js'

test('标签支持组合分隔并保留全部匹配语义，旧任务转为相同约束', () => {
  assert.deepEqual(tags(['刷流,已整理', '保留，H&R\n已整理']), ['刷流','已整理','保留','H&R'])
  const retained = conditionDraft({id:'a',mode:'retention'})
  assert.equal(retained.completion, 'completed')
  assert.equal(retained.filter_seed, true)
  assert.equal(retained.require_healthy, true)
  const error = conditionDraft({id:'b',mode:'download_error'})
  assert.equal(error.completion, 'incomplete')
  assert.equal(error.observe_state, true)
  assert.equal(error.require_idle_download, true)
  assert.deepEqual(error.states, ['error','missingFiles'])
})

test('显示宿主返回的具体参数错误', () => {
  assert.equal(errorText({ response: { data: { message: '请求参数不正确', data: [{ message: '请输入本站相对路径' }] } } }), '请输入本站相对路径')
})

test('编辑 Vue 响应式任务时复制数组，不改变原配置', () => {
  const original = reactive({ name: 'CarPT', site_ids: [3], protect_tags: ['保留'] })
  const draft = taskDraft(original)
  draft.site_ids.push(4)
  assert.deepEqual([...original.site_ids], [3])
  assert.equal(normalizeTask(reactive(draft)).name, 'CarPT')
})
test('失效预览、停用开关、仅预览动作均不能执行', () => {
  const config = { enabled: true, revision: 'r' }, task = { enabled: true, action: 'delete' }
  const plan = { candidate_count: 1, action: 'delete', revision: 'r', created_at: 1000 }
  assert.ok(canExecute(config, task, plan, false, 1100))
  assert.ok(!canExecute(config, task, plan, false, 1901))
  assert.ok(!canExecute({ ...config, enabled: false }, task, plan, false, 1100))
  assert.ok(!canExecute(config, { ...task, enabled: false }, plan, false, 1100))
  assert.ok(!canExecute(config, task, { ...plan, revision: 'old' }, false, 1100))
  assert.ok(!canExecute(config, task, plan, true, 1100))
})
test('接口错误保留为错误，不误报成功', () => {
  assert.throws(() => unwrap({ data: { success: false, message: '保存失败' } }), /保存失败/)
  assert.deepEqual(unwrap({ success: true, data: { id: '1' } }), { id: '1' })
})


test('失效退种兼容旧配置且独立授权，不会将全部站点自动加入', () => {
  const original = reactive({ all_sites:true, downloaders:['TR'], retire_task:true, reclaim_files:true })
  const draft = reviewDraft(original)
  assert.equal(draft.unregistered_enabled, false)
  assert.equal(draft.unregistered_auto, false)
  assert.deepEqual(draft.unregistered_sites, [])
  assert.equal(retirementError(draft, []), '')
  assert.equal(draft.unregistered_limit, 3)
  assert.equal(draft.unregistered_hours, 6)
  assert.equal(draft.unregistered_cron, '45 */6 * * *')
  draft.unregistered_sites.push(1)
  assert.equal(original.unregistered_sites, undefined)
  assert.ok(draft.retire_task && draft.reclaim_files)
})

test('失效退种仅允许明确授权、在核对范围内且支持详情的站点', () => {
  const policies = [{site_id:1,verification:'nexusphp'}, {site_id:2,verification:'mteam'}, {site_id:3,verification:'nexusphp'}]
  const options = [1,2,3,4].map(value => ({value}))
  const draft = reviewDraft({all_sites:false,site_ids:[1,2],downloaders:['TR'],unregistered_enabled:true})
  const eligible = retirementSites(draft,policies,options)
  assert.deepEqual(eligible,[{value:1}])
  assert.deepEqual(retirementSites({...draft,all_sites:true},policies,options),[{value:1},{value:3}])
  assert.match(retirementError(draft,eligible),/至少/)
  draft.unregistered_sites=[1,3]
  assert.match(retirementError(draft,eligible),/超出/)
  draft.unregistered_sites=[1]
  assert.equal(retirementError(draft,eligible),'')
  assert.ok(retirementError({...draft,downloaders:[]},eligible))
})

test('失效退种校验观察间隔和单轮上限，不能用小数或空值绕过数量上限', () => {
  for (const hours of [1,1.5,720]) assert.equal(retirementError(reviewDraft({unregistered_hours:hours}),[]),'')
  for (const hours of ['',0,721,'abc']) assert.ok(retirementError(reviewDraft({unregistered_hours:hours}),[]))
  for (const limit of [1,20]) assert.equal(retirementError(reviewDraft({unregistered_limit:limit}),[]),'')
  for (const limit of ['',0,1.5,21,'x']) assert.ok(retirementError(reviewDraft({unregistered_limit:limit}),[]))
})


test('遗留辅种需单独授权，仅列出共用范围内非归档的 qBittorrent', () => {
  const original = reactive({ downloaders:['TR','Flow','QB'], all_sites:true, archive_target:'QB',
    retire_task:true, reclaim_files:true, unregistered_auto:true, patrol_enabled:true })
  const draft = reviewDraft(original)
  assert.equal(draft.orphan_auto, false)
  assert.equal(draft.orphan_legacy, false)
  assert.deepEqual(draft.orphan_legacy_hashes, [])
  assert.deepEqual(draft.orphan_verified_sites, [])
  assert.equal(draft.orphan_downloader, '')
  assert.deepEqual(draft.orphan_roots, [])
  assert.equal(draft.orphan_hours, 48)
  assert.equal(draft.orphan_min_retention_hours, 48)
  assert.equal(draft.orphan_limit, 5)
  assert.equal(orphanError(draft, []), '')
  const options = ['TR','QB','Flow','Outside'].map(value => ({ value, type:value === 'TR' ? 'transmission' : 'qbittorrent' }))
  const eligible = orphanDownloaders(draft, options)
  assert.deepEqual(eligible, [options[2]])
  draft.orphan_downloader = 'Flow'
  assert.match(orphanError(draft, eligible), /H&R/)
  draft.use_hr = true
  assert.match(orphanError(draft, eligible), /目录/)
  draft.orphan_roots.push('/downloads/Flow')
  assert.equal(orphanError(draft, eligible), '')
  assert.equal(original.orphan_roots, undefined)
  draft.orphan_auto = true
  assert.equal(orphanError(draft, eligible), '')
  assert.match(orphanError({...draft, patrol_enabled:false}, eligible), /定时/)
  assert.match(orphanError({...draft, all_sites:false}, eligible), /共用范围/)
  for (const orphan_downloader of ['TR','Outside','QB','']) assert.ok(orphanError({...draft, orphan_downloader}, eligible))
})

test('遗留辅种目录不能越界、嵌套归档和媒体库，限额仅支持正整数', () => {
  const draft = reviewDraft({ orphan_downloader:'Flow', use_hr:true, all_sites:true, downloaders:['Flow'],
    archive_roots:['/media/downloads/archive'], library_roots:['/media/library'], orphan_roots:['/media/downloads/Flow'] })
  const check = delta => orphanError({...draft,...delta}, [{value:'Flow'}])
  for (const p of ['/media/downloads/Flow','/media/library-old']) assert.equal(check({orphan_roots:[p]}), '')
  for (const p of ['/', '///bad', '/.', 'relative', '/media/../Flow', '/media', '/media/library', '/media/library/a',
    '/media//downloads/./archive/season', '/media/downloads/', '/media/downloads/archive/']) assert.ok(check({orphan_roots:[p]}), p)
  for (const orphan_hours of [1,8760]) assert.equal(check({orphan_hours}), '')
  for (const orphan_hours of ['',0,1.25,8761]) assert.ok(check({orphan_hours}))
  for (const orphan_min_retention_hours of [0,1,87600]) assert.equal(check({orphan_min_retention_hours}), '')
  for (const orphan_min_retention_hours of ['',false,'0',null,-1,0.5,87601]) {
    assert.match(check({orphan_min_retention_hours}), /最短保留时长/)
  }
  for (const orphan_limit of [1,20]) assert.equal(check({orphan_limit}), '')
  for (const orphan_limit of ['',0,0.5,21]) assert.ok(check({orphan_limit}))
})

test('仅开启历史辅种后要求完整哈希，支持批量粘贴去重，错误不能静默丢弃', () => {
  const a = 'a'.repeat(40), b = 'b'.repeat(64)
  const pasted = orphanHashes(' ' + a + '\r\n' + b.toUpperCase() + '，' + a.toUpperCase() + ', \t；' + b)
  assert.deepEqual(pasted, [a,b])
  const draft = reviewDraft({ orphan_downloader:'Flow', use_hr:true, all_sites:true, orphan_roots:['/downloads/flow'] })
  const check = hashes => orphanError({...draft, orphan_legacy:true, orphan_legacy_hashes:hashes}, [{value:'Flow'}])
  assert.equal(orphanError(draft, [{value:'Flow'}]), '')
  assert.match(check(orphanHashes('  ,\n')), /请填写/)
  assert.equal(check(pasted), '')
  for (const invalid of [a.slice(1), a+'0', b+'d', 'z'.repeat(40), 'magnet:?xt=urn:btih:'+a])
    assert.match(check(orphanHashes(a+' '+invalid)), /完整/)
  const many = Array.from({length:201}, (_,i) => i.toString(16).padStart(40,'0'))
  assert.equal(check(many.slice(0,200)), '')
  assert.match(check(many), /200/)
  assert.match(orphanError(reviewDraft({orphan_legacy:true}), []), /下载器|qBittorrent/)
})

test('回收核验站点须在共用范围内，且当前已选下载器并使用助手', () => {
  const sites = [{value:3},{value:4}]
  const draft = reviewDraft({ orphan_downloader:'Flow', use_hr:true, all_sites:false, site_ids:[3],
    orphan_roots:['/downloads/flow'], orphan_verified_sites:[3] })
  const check = delta => orphanError({...draft,...delta}, [{value:'Flow'}], sites)
  assert.deepEqual(reviewSites(draft, sites), [{value:3}])
  assert.deepEqual(reviewSites({...draft, all_sites:true}, sites), sites)
  assert.equal(check({}), '')
  assert.match(check({use_hr:false}), /H&R/)
  assert.match(check({orphan_downloader:'',orphan_roots:[]}), /下载器|qBittorrent/)
  assert.match(check({site_ids:[4]}), /共用范围/)
  assert.equal(check({all_sites:true, orphan_verified_sites:[4]}), '')
  assert.match(check({all_sites:true, orphan_verified_sites:[5]}), /核验站点/)
  assert.match(check({orphan_verified_sites:Array.from({length:101}, (_,i) => i+1)}), /100/)
})

test('切换或清空下载器时撤销回收授权和名单，仅修改草稿，保留时长', () => {
  const original = reactive({orphan_downloader:'Flow', orphan_auto:true, orphan_legacy:true,
    orphan_legacy_hashes:['a'.repeat(40)], orphan_verified_sites:[3], orphan_hours:72, orphan_roots:['/downloads/flow']})
  for (const value of ['BitX', null]) {
    const draft = reactive(reviewDraft(original))
    setOrphanDownloader(draft, 'Flow')
    assert.deepEqual(draft, reviewDraft(original))
    setOrphanDownloader(draft, value)
    assert.equal(draft.orphan_downloader, value || '')
    assert.equal(draft.orphan_auto, false)
    assert.equal(draft.orphan_legacy, false)
    assert.equal(draft.orphan_hours, 72)
    for (const key of ['orphan_roots','orphan_legacy_hashes','orphan_verified_sites']) {
      assert.deepEqual(draft[key], [])
      assert.equal(original[key].length, 1)
    }
  }
})


test('总开关、定时开关和每个动作的独立授权决定页面文案', () => {
  const review = reviewDraft({ archive_enabled:true, archive_cron:'0 3 * * *', retire_task:true, retire_library:true,
    reclaim_files:true, patrol_enabled:true, patrol_cron:'0 * * * *', orphan_auto:true, unregistered_enabled:true })
  for (const kind of ['patrol','archive','unregistered']) {
    const paused = reviewSchedule(kind, review, false)
    assert.equal(paused.writes, false)
    assert.equal(paused.active, false)
    assert.match(paused.label,/总开关关闭/)
    const manual = reviewSchedule(kind, {...review,[kind+'_enabled']:false}, true)
    assert.equal(manual.writes, false)
    assert.equal(manual.label, '仅手动')
  }
  assert.match(reviewSchedule('archive', review, true).action, /退出.*旧库.*独占文件/)
  assert.match(reviewSchedule('patrol', review, true).action, /永久删除/)
  assert.equal(reviewSchedule('unregistered', review, true).writes, false)
  assert.match(reviewSchedule('unregistered', {...review,unregistered_auto:true}, true).action, /保留文件/)
  assert.equal(reviewSchedule('patrol', {...review,orphan_auto:false}, true).writes, false)
})

test('手动只读预览也需明确站点与下载器范围，归档和失效退种要求互相独立', () => {
  const draft = reviewDraft({downloaders:['TR'],all_sites:true})
  assert.equal(reviewPreviewError('patrol',draft,[]),'')
  assert.match(reviewPreviewError('archive',draft,[]), /归档/)
  assert.match(reviewPreviewError('unregistered',draft,[]), /失效退种/)
  draft.archive_target = 'TR'
  draft.unregistered_sites = [1]
  assert.equal(reviewPreviewError('archive',draft,[]),'')
  assert.equal(reviewPreviewError('unregistered',draft,[{value:1}]),'')
  for (const kind of ['patrol','archive','unregistered']) {
    assert.match(reviewPreviewError(kind,{...draft,all_sites:false},[]), /共用/)
    assert.match(reviewPreviewError(kind,{...draft,downloaders:[]},[]), /共用/)
  }
  assert.match(archiveError({...draft,archive_enabled:true,archive_target:'Other'}), /归档/)
  assert.match(archiveError({...draft,retire_task:true,reclaim_files:true}), /下载文件/)
  assert.match(archiveError({...draft,retire_task:true,retire_library:true,archive_roots:['/media/archive']}), /媒体库/)
})

test('重复交接独立授权并限制范围，遗留辅种自动回收保持独立', () => {
  const draft = reviewDraft({downloaders:['TR','Flow'], all_sites:true, patrol_enabled:true, archive_target:'TR'})
  const check = delta => duplicateError({...draft,...delta}, [{value:'Flow'}], [{value:'TR'}])
  assert.equal(draft.duplicate_downloader,'')
  assert.equal(draft.duplicate_auto,false)
  assert.equal(check({}), '')
  draft.duplicate_downloader='Flow'
  assert.match(check({}), /H&R/)
  draft.use_hr=true
  assert.equal(check({}), '')
  for (const v of [{duplicate_limit:21}, {duplicate_max_age_minutes:0}, {duplicate_max_age_minutes:361},
      {duplicate_downloader:'TR'}, {archive_target:'Flow'}, {duplicate_auto:true,patrol_enabled:false}]) {
    assert.ok(check(v))
  }
  draft.duplicate_auto=true
  assert.match(reviewSchedule('patrol',draft,true).action, /保留文件/)
  assert.match(reviewSchedule('patrol',{...draft,orphan_auto:true},true).action, /独占文件/)
  assert.equal(reviewSchedule('patrol',draft,false).writes,false)
})

test('巡检把实际异常、尚未确认和成功分开显示，未知状态不会被标成通过', () => {
  assert.equal(reviewKindColor('下载器异常'), 'error')
  assert.equal(reviewKindColor('缺块或选集'), 'warning')
  assert.notEqual(reviewKindColor('遗留辅种'), reviewKindColor('已回收遗留辅种'))
  assert.equal(reviewKindColor('新策略'), undefined)
  assert.equal(announceColor('成功'), 'success')
  assert.equal(announceColor('未成功'), 'error')
  for (const v of ['未确认成功', '部分未成功', '工作中，时间未知', '待核验', null])
    assert.ok(!['success','error'].includes(announceColor(v)))
})

test('哈希仅在多端均有值且完全相同时合并展示', () => {
  const a = { hash: 'a'.repeat(40) }
  assert.equal(sharedReviewHash([a, { ...a }]), a.hash)
  for (const ends of [[], [a], [a, {}], [a, { hash: a.hash + 'b' }], [{}, {}]])
    assert.equal(sharedReviewHash(ends), '')
})

test('成功位与任务警告或站点提示并存时保留两条证据', () => {
  assert.ok(reportedSuccessWithWarning({announce:'成功', issue:{tracker:true}}))
  assert.ok(reportedSuccessWithWarning({announce:'成功', announce_issues:['重复做种']}))
  assert.equal(reportedSuccessWithWarning({announce:'成功', issue:{tracker:false}}), false)
  assert.equal(reportedSuccessWithWarning({announce:'未确认成功', issue:{tracker:true}}), false)
  assert.equal(reportedSuccessWithWarning({announce:'成功'}), false)
})
