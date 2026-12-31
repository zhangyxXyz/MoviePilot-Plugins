export const actions = [
  { title: '仅预览', value: 'preview' }, { title: '标记清理候选', value: 'mark' },
  { title: '暂停做种', value: 'pause' }, { title: '仅删除任务', value: 'delete' },
]
export const modes = [{ title: '保种条件清理', value: 'retention' }, { title: '站点失效清理', value: 'invalid' }, { title: '下载错误清理（qBittorrent）', value: 'download_error' }]
export const actionName = value => value === 'deletefile' ? '整种删除已锁定' : actions.find(a => a.value === value)?.title || value
export const modeName = value => value === 'conditions' ? '按勾选条件筛选' : modes.find(a => a.value === value)?.title || value
export const qbStates = Object.entries({downloading:'正在下载，传输数据',stalledDL:'正在下载，未建立连接',uploading:'正在上传，传输数据',stalledUP:'正在上传，未建立连接',error:'发生错误',pausedDL:'暂停，下载未完成',pausedUP:'暂停，下载完成',stoppedDL:'停止，下载未完成（QB 5）',stoppedUP:'停止，下载完成（QB 5）',missingFiles:'文件丢失',checkingDL:'检查中，下载未完成',checkingUP:'检查中，下载完成',checkingResumeData:'启动时恢复数据',forcedDL:'强制下载，忽略队列',queuedDL:'下载排队',forcedUP:'强制上传，忽略队列',queuedUP:'上传排队',allocating:'分配磁盘空间',metaDL:'获取元数据',forcedMetaDL:'强制获取元数据',moving:'移动文件',unknown:'未知状态'}).map(([value,title])=>({value,title:`${title}（${value}）`}))
export const trStates = Object.entries({'0':'停止 stopped','1':'校验队列 check_pending','2':'校验中 checking','3':'下载队列 download_pending','4':'下载中 downloading','5':'做种队列 seed_pending','6':'做种 seeding','error':'发生错误，error 非 0'}).map(([value,title])=>({value,title:`${title}（${value}）`}))
export const stateName = (value, downloaderType) => (downloaderType === 'transmission' ? trStates : qbStates).find(s=>s.value.toLowerCase()===String(value).toLowerCase())?.title || value || '未知'

export function conditionDraft(task = {}) {
  const draft = taskDraft(task)
  if (task.mode === 'conditions') return draft
  const old = !!task.id, error = task.mode === 'download_error'
  return { ...draft, mode: 'conditions', states: error ? [...draft.error_states] : [], error_keywords: [],
    completion: old ? error ? 'incomplete' : 'completed' : 'all', require_healthy: old && !error,
    filter_seed: old && !error, filter_ratio: old && !error, verify_invalid: task.mode === 'invalid',
    observe_state: error, require_idle_download: error, filter_age: error, filter_progress: error }
}
export const tags = value => [...new Set((Array.isArray(value) ? value : [value]).flatMap(v => String(v || '').split(/[,，\n]/)).map(v => v.trim()).filter(Boolean))]
export const formatBytes = value => Number(value || 0) < 1024 ** 3 ? `${(Number(value || 0) / 1024 ** 2).toFixed(1)} MB` : `${(Number(value || 0) / 1024 ** 3).toFixed(2)} GB`
export const dateTime = value => value ? new Date(value * 1000).toLocaleString('zh-CN', { hour12: false }) : '—'

export function unwrap(response) {
  const value = response?.data?.success !== undefined ? response.data : response
  if (value?.success === false) throw new Error(value.message || '操作未完成')
  return value?.data ?? value
}

export function errorText(error) {
  const body = error?.response?.data
  if (Array.isArray(body?.data)) return body.data.map(v => v.message || v.msg).filter(Boolean).join('，') || body.message
  const detail = body?.detail
  return typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(v => v.msg).join('，') : body?.message || error?.message || '操作失败'
}

export function taskDraft(task = {}) {
  return JSON.parse(JSON.stringify({ id: '', name: '', enabled: false, downloader: '', site_ids: [],
    mode: 'retention', action: 'preview', cron: '0 */6 * * *', min_seed_hours: 168, min_ratio: 0,
    all_sites: false, categories: [], only_moviepilot: false, max_upload_speed_kib: null,
    error_states: ['error', 'missingFiles'], error_min_age_hours: 24, error_observation_hours: 6,
    error_min_observations: 3, error_gap_minutes: 15, error_max_progress: 99.9, error_protect_unknown_hr: true,
    hr_local_conditions: false, hr_tags: [], hr_seed_hours: 168, hr_upload_gb: 0,
    states: [], error_keywords: [], completion: 'completed', require_healthy: true, filter_seed: true, filter_ratio: true,
    verify_invalid: false, observe_state: false, require_idle_download: false, filter_age: false, filter_progress: false,
    min_size_gb: 0, max_size_gb: null, path_prefix: '', include_tags: [],
    protect_tags: ['H&R', '保留', '勿删'], observation_hours: 48, min_observations: 3,
    observation_gap_hours: 6, max_count: 10, max_gb: 100, notify: false, ...task }))
}

export function normalizeTask(draft) {
  const result = taskDraft(draft)
  for (const key of ['include_tags', 'protect_tags', 'hr_tags', 'categories', 'error_keywords']) result[key] = tags(result[key])
  for (const key of ['hr_seed_hours', 'hr_upload_gb', 'min_seed_hours', 'min_ratio', 'min_size_gb', 'observation_hours', 'min_observations', 'observation_gap_hours', 'max_count', 'max_gb']) result[key] = Number(result[key])
  result.max_size_gb = result.max_size_gb === '' || result.max_size_gb == null ? null : Number(result.max_size_gb)
  result.max_upload_speed_kib = result.max_upload_speed_kib === '' || result.max_upload_speed_kib == null ? null : Number(result.max_upload_speed_kib)
  for (const key of ['error_min_age_hours', 'error_observation_hours', 'error_min_observations', 'error_gap_minutes', 'error_max_progress']) result[key] = Number(result[key])
  if (!['download_error', 'conditions'].includes(result.mode)) result.all_sites = false
  return result
}

export function canExecute(config, task, plan, busy, now = Date.now() / 1000) {
  return !!(config?.enabled && task?.enabled && !busy && plan?.candidate_count > 0 &&
    !['preview','deletefile'].includes(task.action) && plan.action === task.action && plan.revision === config.revision &&
    now >= plan.created_at && now - plan.created_at <= 900)
}

/** 拖动插入目标位置；筛选时仅重排可见任务，隐藏任务保持原位。 */
export function orderedIds(tasks, from, to, visible = tasks) {
  const ids = visible.map(t => t.id), a = ids.indexOf(from), b = ids.indexOf(to)
  if (a < 0 || b < 0 || a === b) return tasks.map(t => t.id)
  ids.splice(b, 0, ids.splice(a, 1)[0])
  const selected = new Set(ids)
  let index = 0
  return tasks.map(t => selected.has(t.id) ? ids[index++] : t.id)
}

// 旧配置默认不启用遗留辅种回收，失效检查站点仍须逐一选择。
export function reviewDraft(review = {}) {
  return JSON.parse(JSON.stringify({
    unregistered_enabled: false, unregistered_cron: '45 */6 * * *', unregistered_sites: [],
    unregistered_auto: false, unregistered_hours: 6, unregistered_limit: 3, unregistered_notify: true,
    duplicate_downloader: '', duplicate_auto: false, duplicate_limit: 5, duplicate_max_age_minutes: 120,
    orphan_downloader: '', orphan_roots: [], orphan_min_retention_hours: 48, orphan_hours: 48,
    orphan_auto: false, orphan_limit: 5, orphan_legacy: false, orphan_legacy_hashes: [], orphan_verified_sites: [],
    ...review,
  }))
}

export function reviewSites(review, options) {
  return options.filter(s => review.all_sites || review.site_ids?.includes(s.value))
}

export function retirementSites(review, policies, options) {
  const supported = new Set(policies.filter(s => s.verification === 'nexusphp').map(s => s.site_id))
  return reviewSites(review, options).filter(s => supported.has(s.value))
}

export function retirementError(review, sites) {
  if (review.unregistered_enabled && !review.downloaders?.length) return '请选择检查的下载器。'
  if (review.unregistered_enabled && !review.unregistered_sites?.length) return '请明确选择至少一个失效核验站点。'
  if (review.unregistered_sites?.some(id => !sites.some(s => s.value === id))) return '失效核验站点超出范围或详情未适配，请重新选择。'
  if (!(review.unregistered_hours >= 1 && review.unregistered_hours <= 720)) return '复核间隔须在 1 到 720 小时之间。'
  if (!Number.isInteger(review.unregistered_limit) || review.unregistered_limit < 1 || review.unregistered_limit > 20) return '每轮上限须为 1 到 20 的整数。'
  if (review.unregistered_enabled && !review.unregistered_cron?.trim()) return '请填写失效检查 Cron。'
  return ''
}


export function orphanDownloaders(review, options) {
  return options.filter(d => d.type === 'qbittorrent' && review.downloaders?.includes(d.value) &&
    d.value !== review.archive_target)
}

export function setOrphanDownloader(review, name) {
  if (review.orphan_downloader === (name || '')) return
  Object.assign(review, { orphan_downloader: name || '', orphan_auto: false, orphan_roots: [],
    orphan_legacy: false, orphan_legacy_hashes: [], orphan_verified_sites: [] })
}

// 保留无效项交给校验提示，避免粘贴多条时只保存其中一部分。
export function orphanHashes(text) {
  return [...new Set((text || '').toLowerCase().split(/[\s,，;；、]+/).filter(Boolean))]
}

export function duplicateError(review, sources, targets) {
  if (!review.duplicate_downloader && !review.duplicate_auto) return ''
  if (!review.use_hr) return '交接重复辅种需要启用 H&R 助手。'
  if (!sources.some(d => d.value === review.duplicate_downloader)) return '请选择共用范围内的 qBittorrent 作为辅种来源。'
  if (!targets.some(d => d.value === review.archive_target)) return '请选择共用范围内的 Transmission 作为归档端。'
  if (!Number.isInteger(review.duplicate_limit) || review.duplicate_limit < 1 || review.duplicate_limit > 20) return '每轮交接上限须为 1 到 20 的整数。'
  const maxAge = review.duplicate_max_age_minutes
  if (!Number.isInteger(maxAge) || maxAge < 5 || maxAge > 360) return '归档上报有效期须为 5 到 360 分钟的整数。'
  if (review.duplicate_auto && !review.patrol_enabled) return '自动交接需要启用定时巡检。'
  return ''
}

export function orphanError(review, downloaders, sites = []) {
  const roots = review.orphan_roots || []
  const verified = review.orphan_verified_sites || []
  const retention = review.orphan_min_retention_hours
  if (!Number.isInteger(retention) || retention < 0 || retention > 87600) return '遗留辅种的最短保留时长须为 0 到 87600 小时的整数。'
  if (!Number.isInteger(review.orphan_hours) || review.orphan_hours < 1 || review.orphan_hours > 8760) return '遗留辅种的闲置时长须为 1 到 8760 小时的整数。'
  if (!Number.isInteger(review.orphan_limit) || review.orphan_limit < 1 || review.orphan_limit > 20) return '每轮回收上限须为 1 到 20 的整数。'
  if (!review.orphan_downloader && !roots.length && !review.orphan_auto && !review.orphan_legacy && !verified.length) return ''
  if (!downloaders.some(d => d.value === review.orphan_downloader)) return '请为遗留辅种选择共用范围内的非归档 qBittorrent。'
  if (!review.use_hr) return '检查遗留辅种需要启用 H&R 助手。清空遗留辅种下载器即可关闭这项检查。'
  if (!review.all_sites && !review.site_ids?.length) return '请在共用范围中选择站点。'
  if (verified.length > 100) return '按考核结果回收的站点最多选 100 个。'
  if (verified.some(id => !Number.isInteger(id) || id <= 0 || !sites.some(s => s.value === id) ||
    (!review.all_sites && !review.site_ids?.includes(id)))) return '请重新选择共用范围内的回收核验站点。'
  if (review.orphan_legacy) {
    const hashes = review.orphan_legacy_hashes
    if (!hashes?.length) return '请填写允许核验的历史辅种哈希。'
    if (hashes.length > 200) return '历史辅种哈希最多填写 200 个。'
    if (hashes.some(h => !/^[a-f0-9]{40}(?:[a-f0-9]{24})?$/i.test(h))) return '历史辅种须填写完整的 40 或 64 位十六进制哈希。'
  }
  if (!roots.length) return '请限定遗留辅种所在的 MoviePilot 下载目录。'
  if (roots.some(p => typeof p !== 'string' || p !== p.trim() || !p.startsWith('/') ||
    p.startsWith('//') || /[\\\0]/.test(p) || p.split('/').includes('..') ||
    !p.split('/').some(s => s && s !== '.'))) return '遗留辅种目录需要填写 MoviePilot 绝对路径，不允许根目录或上级路径。'
  const normalize = p => p.split('/').filter(s => s && s !== '.').join('/') + '/'
  const protectedRoots = [...(review.archive_roots || []), ...(review.library_roots || [])].map(normalize)
  if (roots.map(normalize).some(p => protectedRoots.some(q => p.startsWith(q) || q.startsWith(p)))) {
    return '遗留辅种目录与归档下载目录、媒体库目录不能相同或互相包含。'
  }
  if (review.orphan_auto && !review.patrol_enabled) return '自动回收遗留辅种需要启用定时巡检。'
  return ''
}

export function archiveError(review) {
  if (review.archive_enabled && !review.downloaders?.includes(review.archive_target)) return '请在共用范围中选择归档端，并在旧版回收中指定该下载器。'
  if (review.retire_task && (review.reclaim_files || review.retire_library) && !review.archive_roots?.length) return '请限定旧版下载文件的回收目录。'
  if (review.retire_library && !review.library_roots?.length) return '请限定旧媒体库入口目录。'
  return ''
}

export function reviewPreviewError(kind, review, sites) {
  if (!review.downloaders?.length || (!review.all_sites && !review.site_ids?.length)) return '选择共用下载器和站点。'
  if (kind === 'archive' && !review.downloaders.includes(review.archive_target)) return '指定归档端。'
  if (kind === 'unregistered' && (!review.unregistered_sites?.length || retirementError(review, sites))) return '选择支持详情核验的失效退种站点。'
  return ''
}

export function reviewSchedule(kind, review, enabled) {
  const configured = !!review[kind + '_enabled']
  const active = enabled && configured
  const label = active ? '定时 · ' + review[kind + '_cron'] : configured ? '总开关关闭' : '仅手动'
  let action = active ? '定时只检查，不删除' : '定时检查未运行'
  let writes = false
  if (active && kind === 'patrol' && review.orphan_auto) {
    action = '定时永久删除遗留辅种和独占文件'
    writes = true
  }
  if (active && kind === 'patrol' && review.duplicate_auto) {
    action = review.orphan_auto ? '定时交接重复辅种，永久回收符合条件的遗留辅种和独占文件' : '定时交接重复辅种，保留文件'
    writes = true
  }
  if (active && kind === 'unregistered' && review.unregistered_auto) {
    action = '定时退出失效任务，保留文件'
    writes = true
  }
  if (active && kind === 'archive' && review.retire_task) {
    action = '定时退出旧任务'
    if (review.retire_library) action += '，移除旧库入口'
    action += review.reclaim_files ? '，删除独占文件' : '，保留下载文件'
    writes = true
  }
  return { active, writes, action, label }
}

// 颜色只提示巡检结果类别，不代表通过了文件回收或 H&R 检查。
export function reviewKindColor(kind) {
  switch (kind) {
    case '重复持有': return 'primary'
    case '来源待核实': case '归属待核验': case '观察中': case '宽限期': return 'info'
    case '下载器异常': return 'error'
    case '上报待核验': case '共享文件待核验':
    case '缺块或选集': case '分块待核验': case '归档文件待核验': case '文件待核验': return 'warning'
    case 'IYUU 共享': case 'MoviePilot 共享': case '完整但暂停': return 'blue-grey'
    case '遗留辅种': return 'secondary'
    case '已交接辅种': case '已回收遗留辅种': case '已退种': return 'success'
    default: return undefined
  }
}

export function announceColor(status) {
  if (status === '成功') return 'success'
  if (status === '未成功') return 'error'
  if (status === '部分未成功' || status === '未确认成功') return 'warning'
  if (status === '工作中，时间未知') return 'info'
  return undefined
}

// Transmission 的成功位可能与站点附带的警告同时出现，不能显示为无条件通过。
export function reportedSuccessWithWarning(end) {
  return end.announce === '成功' && (!!end.announce_issues?.length || end.issue?.tracker === true)
}

export function sharedReviewHash(ends) {
  const hash = ends?.[0]?.hash
  return hash && ends.length > 1 && ends.every(end => end.hash === hash) ? hash : ''
}
