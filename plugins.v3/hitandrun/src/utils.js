export const tags = value => [...new Set((Array.isArray(value) ? value : [value]).flatMap(v => String(v || '').split(/[,，\n]/)).map(v => v.trim()).filter(Boolean))]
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

// 只有本站本人资料与上次验证一致，才允许编辑器沿用该次测试。
// 详情策略可在读完空表后配置。能读取空表不代表账号已达标。
export function hasAccountCheck(draft, saved, check) {
  if (!check || !saved || !draft.adapter || !draft.account_id || draft.site_id !== saved.site_id ||
      draft.account_id !== saved.account_id || draft.adapter !== saved.adapter ||
      (check.adapter && check.adapter !== draft.adapter) ||
      (check.account_id && String(check.account_id) !== draft.account_id)) return false
  if (check.tested === true) return true
  return draft.detection === 'detail' && Number(check.completed_round) > 0 && !check.login && !check.error
}

export const detailDefaults = { detail_ttl_hours:168, detail_batch:3 }

export function markerLabel(marker) {
  if (marker === true) return '识别到 H&R 标记'
  if (marker === false) return '未见 H&R 标记'
  return '标记待核验'
}

export function personalLabel(detail) {
  const labels = {pending:'考察中',failed:'未达标',exempt:'本次免考',pardoned:'已免罪',passed:'已达标'}
  return labels[detail.online] || detail.online_reason || '暂无个人结论'
}

export function detailRange(value, min, max) {
  return Number.isInteger(Number(value)) && Number(value)>=min && Number(value)<=max ||
    '请填 '+min+' 至 '+max+' 的整数'
}

// 用同一套分类生成站点卡片和对应明细。只统计当前任务，旧记录仍可在全部记录中查找。
export const siteBuckets = {
  waiting: { title: '待本地达标' },
  verify: { title: '待核验' },
  urgent: { title: '临期', color: 'warning' },
  failed: { title: '失败', color: 'error' },
  exempt: { title: '已免考', color: 'success' },
}

export function recordBucket(row, siteId) {
  if (row.absent || row.history_exempt) return ''
  const details = (row.details || []).filter(d => siteId == null || d.site_id === siteId)
  if (row.error || details.some(d => d.error || d.online === 'failed')) return 'failed'
  if (row.identity_conflict) return 'verify'
  // 旧版会给已解除、无考核的记录保留 urgent，不能直接计入临期。
  const active = details.filter(d => d.state === 'protected' || d.state === 'unknown')
  if (active.some(d => d.urgent && (!d.deadline || d.deadline > Date.now()/1000))) return 'urgent'
  if (active.some(d => d.local_wait ?? (d.reason === '等待完成及本地达标'))) return 'waiting'
  // 有保护标签、没有个人记录的在线任务仍需核对；本人正在考察的则沿用“保护中”。
  if (active.some(d => d.state === 'unknown' || (d.mode && d.mode !== 'local' && !d.online))
      || (!details.length && row.state === 'unknown')) return 'verify'
  if (!active.length && details.some(d => d.exempt || d.online === 'exempt')) return 'exempt'
  return ''
}

export function exemptSites(sites, rules, scope) {
  const ids = new Set(rules.map(rule => rule.site_id))
  return sites.filter(site => ids.has(site.value) && (scope == null || scope.includes(site.value)))
}

// 站点编辑只反向更新相符的下载器任务，不给站点规则存第二份名单。
export const coversSite = (task, id) => id != null && (task.site_ids == null || task.site_ids.includes(id))
export const hasExemption = (task, id) => coversSite(task, id) && !!task.exempt_site_ids?.includes(id)
export const activeSiteTasks = (tasks, id) => tasks.filter(t => t.enabled && coversSite(t, id))

export function setExemptSites(task, ids) {
  task.exempt_site_ids = [...new Set(ids)].filter(id => coversSite(task, id))
  if (!task.exempt_site_ids.length) task.reclaim_exempt = false
}

export function updateSiteTasks(tasks, siteId, selected) {
  for (const t of activeSiteTasks(tasks, siteId)) {
    const checked = selected.includes(t.id)
    if (checked === hasExemption(t, siteId)) continue
    const ids = t.exempt_site_ids || []
    setExemptSites(t, checked ? [...ids, siteId] : ids.filter(id => id !== siteId))
  }
}
