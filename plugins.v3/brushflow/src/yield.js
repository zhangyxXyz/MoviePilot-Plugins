/** 缺少跨度时不能把起始快照解读为零上传。 */
export function sampleBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return '—'
  if (bytes === 0) return '0 B'
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB', 'PiB']
  const index = Math.min(units.length - 1, Math.max(0, Math.floor(Math.log2(bytes) / 10)))
  const value = bytes / 1024 ** index
  if (value < 1) return '< 1 B'
  return Number(value.toFixed(index && value < 100 ? 2 : 0)) + ' ' + units[index]
}

export function sampleDuration(data) {
  const hours = data?.hours
  if (!Number.isFinite(hours) || hours <= 0) return '等待下一次采样'
  if (hours < 1) return Math.max(1, Math.round(hours * 60)) + ' 分钟'
  return Number(hours.toFixed(1)) + ' 小时'
}

export function yieldRate(data) {
  return data?.complete && data.hours > 0 && Number.isFinite(data.per_gib) ? data.per_gib : null
}

/** 高低排名只比较完整样本。未采满的组仍可展开查看原始上传量。 */
export function sortYieldGroups(groups, period, order, search) {
  const query = search.trim().toLowerCase()
  const visible = groups.filter(group =>
    (order !== 'preview' || group.low_candidate === true) &&
    (!query || [group.site, group.name, group.hash, ...(group.hashes || [])]
      .some(text => String(text || '').toLowerCase().includes(query))))
  return visible.sort((left, right) => {
    const a = yieldRate(left[period])
    const b = yieldRate(right[period])
    if (a == null || b == null) return Number(a == null) - Number(b == null)
    return order === 'high' ? b - a : a - b
  })
}
