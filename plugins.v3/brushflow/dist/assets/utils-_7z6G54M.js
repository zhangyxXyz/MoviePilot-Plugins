const _export_sfc = (sfc, props) => {
  const target = sfc.__vccOpts || sfc;
  for (const [key, val] of props) {
    target[key] = val;
  }
  return target;
};

const taskDefaults = {
  id: '',
  name: '',
  enabled: true,
  notify: true,
  site_id: null,
  downloader: '',
  brush_interval: 10,
  check_interval: 5,
  cron: null,
  active_time_range: null,
  site_ratio_control: false,
  site_ratio_target: null,
  disksize: null,
  maxupspeed: null,
  maxdlspeed: null,
  maxdlcount: null,
  freeleech: 'free',
  hr: 'yes',
  include: null,
  exclude: null,
  size: null,
  seeder: null,
  demand_priority: false,
  timezone_offset: 0,
  pubtime: null,
  min_seed_hours: null,
  seed_time: null,
  hr_seed_time: null,
  hr_seed_ratio: null,
  hr_ratio_basis: 'client',
  seed_ratio: null,
  seed_size: null,
  download_time: null,
  seed_avgspeed: null,
  seed_inactivetime: null,
  delete_size_range: null,
  up_speed: null,
  dl_speed: null,
  auto_archive_days: null,
  save_path: null,
  delete_except_tags: null,
  dedupe_hash: true,
  dedupe_downloaders: [],
  dedupe_site_id: true,
  allow_stall_pause: false,
  except_subscribe: true,
  proxy_delete: false,
  del_no_free: null,
  qb_category: null,
  site_hr_active: false,
  site_skip_tips: false,
  rss_support: false,
};

/** 统一提取宿主 API 客户端与标准响应模型中的业务数据。 */
function unwrapResponse(response) {
  if (response && Object.prototype.hasOwnProperty.call(response, 'success')) {
    if (response.success === false) throw new Error(response.message || '操作失败')
    return response.data
  }
  return response?.data ?? response
}

/** 基于完整默认值创建可安全编辑的任务深拷贝。 */
function cloneTask(task = {}) {
  return JSON.parse(JSON.stringify({ ...taskDefaults, ...(task || {}) }))
}

/** 把表单空值和数字字段标准化为后端请求模型需要的类型。 */
function normalizeTask(task) {
  const result = cloneTask(task);
  const nullableNumbers = [
    'disksize',
    'maxupspeed',
    'maxdlspeed',
    'maxdlcount',
    'site_ratio_target',
    'seed_time',
    'hr_seed_time',
    'hr_seed_ratio',
    'seed_ratio',
    'seed_size',
    'download_time',
    'seed_avgspeed',
    'seed_inactivetime',
    'up_speed',
    'dl_speed',
    'auto_archive_days',
  ];
  const optionalText = [
    'cron',
    'active_time_range',
    'include',
    'exclude',
    'size',
    'seeder',
    'pubtime',
    'delete_size_range',
    'save_path',
    'delete_except_tags',
    'qb_category',
  ];
  nullableNumbers.forEach(key => {
    const value = result[key] === '' || result[key] === null ? null : Number(result[key]);
    result[key] = value === 0 && key !== 'hr_seed_ratio' ? null : value;
  });
  result.min_seed_hours = seedHours(result.min_seed_hours);
  optionalText.forEach(key => {
    result[key] = String(result[key] || '').trim() || null;
  });
  result.site_id = Number(result.site_id);
  result.brush_interval = Number(result.brush_interval || 10);
  result.check_interval = Number(result.check_interval || 5);
  result.timezone_offset = Number(result.timezone_offset || 0);
  result.demand_priority = result.demand_priority === true;
  return result
}

const defaultRetention = 48;
const defaultQueuedHours = 168;
const retentionError = '最低保留期须为 0 至 87600 的整数，填 0 关闭。';
const queueError = '排队主种的保留时长须为 0 至 87600 的整数，填 0 始终保留。';
const demandError = 'Tracker 观察期须为 48 至 87600 的整数，填 0 关闭。';

// 只有用户明确填写 0 才取消累计做种要求，空白保留继承语义。
function seedHours(value) {
  if (value == null || value === '') return null
  if (typeof value !== 'number' && !(typeof value === 'string' && value.trim())) return NaN
  return Number(value)
}

function reclaimPeriods(settings) {
  const queued = retentionHours(settings.global_queued_retention_hours === undefined
    ? defaultQueuedHours : settings.global_queued_retention_hours);
  const stale = retentionHours(settings.global_stale_demand_hours === undefined ? 0 : settings.global_stale_demand_hours);
  const grace = retentionHours(settings.global_iyuu_grace_hours === undefined ? 0 : settings.global_iyuu_grace_hours);
  const error = grace == null && iyuuReclaimActive(settings) ? '辅种观察期须为 0 至 87600 的整数' : queued == null ? queueError : stale == null || (stale > 0 && stale < 48) ? demandError : null;
  return { queued, stale, grace, error }
}

// 只有明确填写 0 才能关闭保留期，避免把清空输入框当作关闭。
function retentionHours(value = defaultRetention) {
  if (typeof value !== 'number' && !(typeof value === 'string' && /^\d+$/.test(value))) return null
  const hours = Number(value);
  return Number.isInteger(hours) && hours >= 0 && hours <= 87600 ? hours : null
}

function analysisSettings({ global_tracker_grace_hours = 0, global_low_yield_mib = 1 }) {
  const trackerGrace = retentionHours(global_tracker_grace_hours);
  const lowYield = retentionHours(global_low_yield_mib);
  if (lowYield == null || lowYield > 1024) {
    return { issue: { tab: 'general', message: '小额上传阈值须为 0 至 1024 的整数。' } }
  }
  if (trackerGrace == null || trackerGrace > 2) {
    return { issue: { tab: 'capacity', message: 'Tracker 人数归零后可保留 0 至 2 个整小时的观察记录。' } }
  }
  return { trackerGrace, lowYield }
}

function retentionLabel(value) {
  const hours = retentionHours(value);
  if (hours == null) return '待修正'
  return hours === 0 ? '已关闭' : `${hours} 小时`
}

/** 计数以本轮汇总为准。旧报告、部分核验失败的组可能没有任务明细。 */
function capacitySkipGroups({ skipped, skip_details: details } = {}) {
  const groups = new Map();
  for (const [reason, value] of Object.entries(skipped || {})) {
    const count = Number(value);
    if (Number.isInteger(count) && count > 0) groups.set(reason, { reason, count, items: [] });
  }
  const label = (name, hash) => [name, typeof hash === 'string' && hash.slice(0, 8)].filter(Boolean).join(' · ');
  for (const detail of Array.isArray(details) ? details : []) {
    const group = groups.get(detail?.reason);
    if (!group || group.items.length >= group.count) continue
    const main = label(detail.name, detail.hash);
    const member = label(detail.member_name, detail.member_hash);
    if (main || member) group.items.push({ main, member, progress: detail.progress || '' });
  }
  return [...groups.values()].sort((a, b) => b.count - a.count)
}

/** 只复制设置项，避免提交运行报告或把表单改动写回实时状态。 */
function settingsFromStatus(status = {}) {
  const globals = Object.fromEntries(Object.entries(status).filter(([key]) => key.startsWith('global_') && key !== 'global_iyuu_exempt_sites'));
  return {
    ...globals,
    global_cleanup_roots: Array.isArray(status.global_cleanup_roots) ? [...status.global_cleanup_roots] : [],
    global_stall_reclaim: status.global_stall_reclaim === true,
    global_iyuu_reclaim: iyuuReclaimActive(status),
    global_iyuu_grace_hours: status.global_iyuu_grace_hours ?? 0,
    global_on_demand_cleanup: onDemandActive(status),
    global_queued_retention_hours: status.global_queued_retention_hours ?? defaultQueuedHours,
    global_stale_demand_hours: status.global_stale_demand_hours ?? 0,
    global_tracker_grace_hours: status.global_tracker_grace_hours ?? 0,
    global_low_yield_mib: status.global_low_yield_mib ?? 1,
    global_low_yield_reclaim: lowYieldReclaimActive(status),
    global_cleanup_mode: status.global_cleanup_mode || 'preview',
    global_stall_after: status.global_stall_after || '',
    global_stall_enabled: status.global_stall_enabled ?? true,
    global_stall_pause: status.global_stall_pause ?? false,
    global_pause_expired: status.global_pause_expired ?? true,
    global_stall_resume: status.global_stall_resume ?? false,
    global_stall_minutes: status.global_stall_minutes ?? 30,
    global_retry_minutes: status.global_retry_minutes ?? 120,
    global_retry_limit: status.global_retry_limit ?? 3,
    global_stall_notify: status.global_stall_notify ?? false,
    enabled: Boolean(status.enabled),
    show_sidebar_nav: status.show_sidebar_nav !== false,
    global_min_retention_hours: status.global_min_retention_hours ?? defaultRetention,
    global_min_seed_hours: status.global_min_seed_hours ?? null,
    global_inactive_hours: status.global_inactive_hours ?? null,
    global_seed_ratio: status.global_seed_ratio ?? null,
    global_seed_size: status.global_seed_size ?? null,
    global_download_time: status.global_download_time ?? null,
    global_seed_avgspeed: status.global_seed_avgspeed ?? null,
    global_hr_seed_time: status.global_hr_seed_time ?? null,
    global_del_no_free: Boolean(status.global_del_no_free),
    global_delete_except_tags: status.global_delete_except_tags ?? "MOVIEPILOT,H&R",
    global_hr_guard_enabled: status.global_hr_guard_enabled ?? false,
    global_hr_tags: status.global_hr_tags ?? "",
    global_disksize: status.global_disksize ?? null,
    global_maxdlcount: status.global_maxdlcount ?? null,
    global_maxupspeed: status.global_maxupspeed ?? null,
    global_maxdlspeed: status.global_maxdlspeed ?? null,
    global_proxy_delete: Boolean(status.global_proxy_delete),
    global_delete_size_range: status.global_delete_size_range ?? null,
  }
}

function canReclaimStalls(settings) {
  const limit = Number(settings.global_retry_limit);
  return settings.global_stall_enabled === true && settings.global_stall_pause === true
    && settings.global_stall_resume === true && Number.isInteger(limit) && limit > 0 && limit <= 20
}

function validCleanupRoots(roots) {
  return Array.isArray(roots) && roots.length > 0 && roots.every(path =>
    typeof path === 'string' && path.startsWith('/') && !path.startsWith('//') && !path.includes('\0')
    && !path.split('/').includes('..') && path.split('/').some(part => part.trim() && part !== '.'))
}

function strictCapacityMode(settings) {
  return settings.global_cleanup_mode === 'reclaim'
}

function iyuuReclaimActive(settings) {
  return settings.global_proxy_delete === true && strictCapacityMode(settings) && settings.global_iyuu_reclaim === true
}

function canReclaimLowYield(settings) {
  const limit = retentionHours(settings.global_low_yield_mib ?? 0);
  const hours = seedHours(settings.global_inactive_hours);
  return settings.global_proxy_delete === true && strictCapacityMode(settings)
    && limit > 0 && limit <= 1024 && Number.isFinite(hours) && hours > 6
}

function lowYieldReclaimActive(settings, task = {}) {
  const inherited = task.seed_inactivetime == null || task.seed_inactivetime === '';
  return inherited && settings.global_low_yield_reclaim === true && canReclaimLowYield(settings)
}

function onDemandActive(settings) {
  const cap = Number(settings.global_disksize);
  return settings.global_proxy_delete === true && strictCapacityMode(settings)
    && Number.isFinite(cap) && cap > 0 && settings.global_on_demand_cleanup === true
}

const capacityModes = [
  { title: '仅预览', value: 'preview' },
  { title: '仅移除任务，保留文件', value: 'retire' },
  { title: '移除任务并回收文件', value: 'reclaim' },
];

function capacityModeLabel(settings) {
  if (!settings.global_proxy_delete) return '关闭'
  return capacityModes.find(mode => mode.value === settings.global_cleanup_mode)?.title || '仅预览'
}

function stallReportText(last = {}) {
  if (!last?.at || !last.state) return ''
  const result = {
    reclaimed: `已退任务，删除 ${last.files ?? 0} 个文件`,
    files_held: '已退任务，部分或全部文件保留，请核对',
    unconfirmed: '退种结果待核实，保留文件',
  }[last.state] || '请核对处理结果';
  return [formatDateTime(last.at * 1000), last.hash?.slice(0, 10), result].filter(Boolean).join(' · ')
}

function admissionText(admission) {
  if (!admission?.status) return ''
  const result = {
    not_ready: '待复核',
    insufficient_verified_space: '可安全回收的空间不足',
    candidate_changed: '新种子或下载条件已变化',
    target_reached: '已腾出所需空间',
    changed: '任务或引用变化，已停止',
    files_held: '部分或全部文件保留，请核对',
    verification_failed: '退种结果待核实',
    cycle_complete: '本轮检查结束',
  }[admission.status] || '请核对处理结果';
  const sizes = [['缺口', admission.needed], ['回收', admission.reclaimed]]
    .filter(([, bytes]) => Number.isFinite(bytes) && bytes >= 0)
    .map(([label, bytes]) => `${label} ${(bytes / 1024 ** 3).toFixed(2)} GiB`);
  return ['按需清理', ...sizes, result].join(' · ')
}

/** 把全局设置中的空值、零值和正数标准化为后端请求类型。 */
function normalizeSettings(settings = {}) {
  const result = { ...(settings || {}) };
  result.global_min_retention_hours = retentionHours(result.global_min_retention_hours);
  if (result.global_min_retention_hours == null) throw new Error(retentionError)
  const { queued, stale, grace, error } = reclaimPeriods(result);
  if (error && result.global_proxy_delete && strictCapacityMode(result)) throw new Error(error)
  result.global_queued_retention_hours = queued ?? defaultQueuedHours;
  result.global_stale_demand_hours = stale >= 48 ? stale : 0;
  const { trackerGrace, lowYield, issue } = analysisSettings(result);
  if (issue) throw new Error(issue.message)
  result.global_tracker_grace_hours = trackerGrace;
  result.global_low_yield_mib = lowYield;
  result.global_iyuu_grace_hours = grace ?? 0;
  result.global_min_seed_hours = seedHours(result.global_min_seed_hours);
  if (result.global_min_seed_hours != null && (!Number.isFinite(result.global_min_seed_hours) || result.global_min_seed_hours < 0)) {
    throw new Error('累计做种时长须为非负数。')
  }
  const limitFields = ['global_inactive_hours', 'global_seed_ratio', 'global_seed_size', 'global_download_time', 'global_seed_avgspeed', 'global_hr_seed_time', 'global_disksize', 'global_maxdlcount', 'global_maxupspeed', 'global_maxdlspeed'];
  limitFields.forEach(key => {
    const value = Number(result[key] || 0);
    result[key] = value > 0 ? value : null;
  });
  result.global_stall_reclaim = result.global_stall_reclaim === true && canReclaimStalls(result);
  result.global_iyuu_reclaim = iyuuReclaimActive(result);
  result.global_low_yield_reclaim = lowYieldReclaimActive(result);
  result.global_on_demand_cleanup = onDemandActive(result);
  delete result.global_iyuu_exempt_sites;
  result.global_proxy_delete = Boolean(result.global_proxy_delete);
  if ((result.global_stall_reclaim || (result.global_proxy_delete && result.global_cleanup_mode === 'reclaim'))
      && !validCleanupRoots(result.global_cleanup_roots)) {
    throw new Error('请在全局设置中指定允许回收的独立刷流目录。')
  }
  result.global_delete_size_range = result.global_proxy_delete
    ? String(result.global_delete_size_range || '').trim() || null
    : null;
  return result
}

/** 将字节数格式化为适合紧凑界面展示的容量文本。 */
function formatBytes(value) {
  const bytes = Number(value || 0);
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const number = bytes / 1024 ** index;
  return `${number >= 100 ? number.toFixed(0) : number.toFixed(1)} ${units[index]}`
}

/** 将时间值格式化为当前界面使用的月日与时分。 */
function formatDateTime(value) {
  if (!value) return '暂无'
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value)
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

/** 计算一次运行记录的秒级耗时。 */
function formatDuration(startedAt, finishedAt) {
  if (!startedAt || !finishedAt) return '-'
  const seconds = Math.max(Math.round((new Date(finishedAt) - new Date(startedAt)) / 1000), 0);
  return `${seconds} 秒`
}

/** 返回任务状态对应的中文文本、主题色和图标。 */
function taskStateMeta(state) {
  const states = {
    running: { text: '运行中', color: 'success', icon: 'mdi-check-circle-outline' },
    brush: { text: '正在刷新', color: 'primary', icon: 'mdi-sync' },
    check: { text: '正在检查', color: 'info', icon: 'mdi-progress-check' },
    paused: { text: '已暂停', color: 'secondary', icon: 'mdi-pause-circle-outline' },
    waiting: { text: '等待时段', color: 'warning', icon: 'mdi-clock-outline' },
    waiting_ratio: { text: '待刷流', color: 'warning', icon: 'mdi-target' },
    ratio_unavailable: { text: '等待数据', color: 'info', icon: 'mdi-database-clock-outline' },
    disabled: { text: '插件停用', color: 'secondary', icon: 'mdi-stop-circle-outline' },
    error: { text: '运行异常', color: 'error', icon: 'mdi-alert-circle-outline' },
  };
  return states[state] || states.running
}

/** 优先显示下载器完成度，旧记录才根据传输量估算。 */
function torrentProgress(item) {
  const size = Number(item?.size || 0);
  const progress = Object.hasOwn(item ?? {}, 'progress')
    ? Number(item.progress)
    : size > 0 ? Number(item?.downloaded || 0) / size : 0;
  if (!Number.isFinite(progress) || progress <= 0) return 0
  if (progress >= 1) return 100
  return Math.min(Math.round(progress * 100), 99)
}

/** Keep torrent status independent from deletion policy. */
function torrentStateLabel(item) {
  if (item.deleted) return '已删除'
  const progress = torrentProgress(item);
  return progress >= 100 ? '做种中' : `下载中 ${progress}%`
}

/** Task values replace corresponding global fields; blanks inherit. */
function effectiveDeleteSettings(settings = {}, task = {}) {
  const result = { ...settings };
  for (const key of ['seed_ratio', 'seed_size', 'download_time', 'seed_avgspeed', 'hr_seed_time', 'hr_seed_ratio', 'hr_ratio_basis', 'del_no_free', 'delete_except_tags']) {
    if (task[key] !== null && task[key] !== undefined && task[key] !== '') result[`global_${key}`] = task[key];
  }
  result.global_min_seed_hours = seedHours(task.min_seed_hours) ?? task.seed_time ?? seedHours(settings.global_min_seed_hours);
  if (task.seed_inactivetime != null && task.seed_inactivetime !== '') result.global_inactive_hours = Number(task.seed_inactivetime) / 60;
  return result
}

function hasRequiredDurations(settings) {
  const hours = settings.global_min_seed_hours;
  return Number.isFinite(hours) && hours >= 0 && Number(settings.global_inactive_hours) > 0
}

// 工作台、种子列表和编辑预览共用同一套生效条件。每行都是纯文本。
function globalDeleteSections(settings = {}, task = {}) {
  settings = effectiveDeleteSettings(settings, task);
  const sections = [];
  const hours = Number(settings.global_min_seed_hours || 0);
  const retention = [];
  if (settings.global_proxy_delete) {
    const [low, high] = String(settings.global_delete_size_range || '').split('-');
    const range = low && high ? `${high} GiB 开始 · ${low} GiB 停止` : '容量阈值未设全';
    sections.push({ title: '容量清理', lines: [capacityModeLabel(settings), range] });
    retention.push(`最低保留期 ${retentionLabel(settings.global_min_retention_hours)}`);
  }
  if (strictCapacityMode(settings)) {
    const { queued, stale, grace } = reclaimPeriods(settings);
    if (!hasRequiredDurations(settings)) {
      sections.push({ title: '保留条件', lines: [...retention, '缺少做种或闲置时长，保留任务'] });
      return sections
    }
    const idle = `连续未活动至少 ${settings.global_inactive_hours} 小时`;
    retention.push(hours > 0 ? `累计做种至少 ${hours} 小时且${idle}` : `不要求累计做种，${idle}`);
    sections.push({ title: '保留条件', lines: retention });
    if (lowYieldReclaimActive(settings, task)) {
      sections.push({ title: '小额上传例外', lines: [
        `整组近 24 小时有上传但不足 ${settings.global_low_yield_mib} MiB，且无下载`,
        '上报正常且无人下载时，闲置满 6 小时可提前回收。保留期及复核条件不变',
      ] });
    }
    if (!hours) {
      sections.push({ title: '排队保护', lines: [queued > 0 ? `排队主种还须完成满 ${queued} 小时` : '排队主种始终保留'] });
    }
    if (iyuuReclaimActive(settings)) {
      const lines = ['仅联动已完成的辅种，做种时长只看主种', '每个任务单独检查闲置时间和 H&R'];
      if (grace) lines.push(`零流量辅种独立观察 ${grace} 小时`);
      sections.push({ title: 'IYUU 辅种', lines });
    } else {
      sections.push({ title: '适用范围', lines: ['仅处理已完成的独占任务'] });
    }
    const trackerLines = stale >= 48
      ? ['上报正常，无人下载或满足观察期（按峰值）', `单人观察 ${stale} 小时无活动 · 多人观察 ${Math.max(168, stale)} 小时无活动`]
      : ['须上报正常且无人下载'];
    if (stale >= 48 && settings.global_tracker_grace_hours > 0) {
      trackerLines.push(`人数归零后暂停计时，原有进度最多保留 ${settings.global_tracker_grace_hours} 小时`);
    }
    sections.push({ title: 'Tracker', lines: trackerLines });
    sections.push({ title: '清理前复核', lines: ['两轮无连接、无传输，H&R 已放行'] });
    if (onDemandActive(settings)) {
      sections.push({ title: '提前清理', lines: ['新任务只差空间时，按缺口提前清理'] });
    }
    return sections
  }
  const rules = [];
  if (hours > 0) rules.push(`累计做种 ${hours} 小时`);
  if (Number(settings.global_inactive_hours) > 0) rules.push(`未活动 ${settings.global_inactive_hours} 小时`);
  if (Number(settings.global_seed_ratio) > 0) rules.push(`分享率达到 ${settings.global_seed_ratio}`);
  if (Number(settings.global_seed_size) > 0) rules.push(`上传量达到 ${settings.global_seed_size} GiB`);
  if (Number(settings.global_download_time) > 0) rules.push(`未完成下载超过 ${settings.global_download_time} 小时`);
  if (Number(settings.global_seed_avgspeed) > 0) rules.push(`平均上传速度低于 ${settings.global_seed_avgspeed} KiB/s`);
  if (settings.global_del_no_free) rules.push('促销过期且下载未完成');
  if (retention.length) sections.push({ title: '保留条件', lines: retention });
  sections.push({ title: '满足任一项', lines: rules.length ? rules : ['未配置普通种子条件'] });
  sections.push({ title: '同时满足', lines: [
    '保护标签、容量和共享文件检查须同时通过',
    'H&R 标签由助手维护，关联任务分别核验（且关系）',
    '保留共享文件，不合并做种时间或上传量',
  ] });
  return sections
}

/** Compact summary follows the configured criteria, without rounding durations. */
function globalDeleteSummary(settings = {}, task = {}) {
  settings = effectiveDeleteSettings(settings, task);
  const duration = value => Number(value) % 24 === 0 ? `${Number(value) / 24}天` : `${Number(value)}小时`;
  const rules = [];
  const hours = Number(settings.global_min_seed_hours || 0);
  if (strictCapacityMode(settings)) {
    if (!hasRequiredDurations(settings)) return '时长未设全，保留任务'
    const exception = lowYieldReclaimActive(settings, task) ? ' · 小额上传例外 6小时' : '';
    if (hours === 0) {
      const { queued } = reclaimPeriods(settings);
      return `闲置≥${duration(settings.global_inactive_hours)} · ${queued ? '排队主种完成满' + duration(queued) : '排队保留'}${exception}`
    }
    return `做种≥${duration(hours)}且闲置≥${duration(settings.global_inactive_hours)}${exception}`
  }
  if (hours > 0) rules.push(duration(hours));
  if (Number(settings.global_inactive_hours) > 0) rules.push(`闲置${duration(settings.global_inactive_hours)}`);
  if (Number(settings.global_seed_ratio) > 0) rules.push(`分享率≥${settings.global_seed_ratio}`);
  if (Number(settings.global_seed_size) > 0) rules.push(`上传≥${settings.global_seed_size}GiB`);
  if (Number(settings.global_download_time) > 0) rules.push(`下载超时${duration(settings.global_download_time)}`);
  if (Number(settings.global_seed_avgspeed) > 0) rules.push(`均速≤${settings.global_seed_avgspeed}KiB/s`);
  if (settings.global_del_no_free) rules.push('促销过期');
  let summary = rules.slice(0, 2).join('或');
  if (rules.length > 2) summary += `等${rules.length}项`;
  if (!summary) summary = '按容量清理';
  return `全局托管 · ${summary}`
}

/** 拖动插入目标位置；筛选时仅重排可见任务，隐藏任务保持原位。 */
function orderedIds(tasks, from, to, visible = tasks) {
  const ids = visible.map(t => t.id), a = ids.indexOf(from), b = ids.indexOf(to);
  if (a < 0 || b < 0 || a === b) return tasks.map(t => t.id)
  ids.splice(b, 0, ids.splice(a, 1)[0]);
  const selected = new Set(ids);
  let index = 0;
  return tasks.map(t => selected.has(t.id) ? ids[index++] : t.id)
}

/** 全局设置共用一个草稿。校验失败时定位到对应页，并保留其他页的输入。 */
function settingsIssue(draft, low, high) {
  const optional = v => v == null || v === '' || (Number.isFinite(Number(v)) && Number(v) >= 0);
  const integer = (v, min, max) => v !== '' && v != null && Number.isInteger(Number(v))
    && Number(v) >= min && Number(v) <= max;
  if (retentionHours(draft.global_min_retention_hours) == null) return { tab: 'general', message: retentionError }
  const { issue } = analysisSettings(draft);
  if (issue) return issue
  if (!optional(draft.global_maxdlcount) || !Number.isInteger(Number(draft.global_maxdlcount || 0))) {
    return { tab: 'general', message: '同时下载任务数须为非负整数，留空表示不限。' }
  }
  if (![draft.global_maxupspeed, draft.global_maxdlspeed].every(optional)) {
    return { tab: 'general', message: '带宽上限不能为负数，留空表示不限。' }
  }
  if (!optional(draft.global_disksize)) {
    return { tab: 'general', message: '刷流容量上限不能为负数，留空表示不限。' }
  }
  if (![draft.global_min_seed_hours, draft.global_inactive_hours,
    draft.global_seed_ratio, draft.global_seed_size, draft.global_download_time,
    draft.global_seed_avgspeed].every(optional)) {
    return { tab: 'capacity', message: '时长及其他清理条件不能为负数。' }
  }
  if (draft.global_proxy_delete) {
    if (!(Number(low) > 0 && Number(high) > Number(low) && Number.isFinite(Number(high)))) {
      return { tab: 'capacity', message: '开始清理容量必须大于停止清理容量，且两者均大于零。' }
    }
    if (iyuuReclaimActive(draft) && !(Number(draft.global_inactive_hours) > 0)) {
      return { tab: 'capacity', message: '请为联动回收设置连续闲置时间。' }
    }
    const { error } = reclaimPeriods(draft);
    if (strictCapacityMode(draft) && error) return { tab: 'capacity', message: error }
  }
  if (!integer(draft.global_stall_minutes, 1, 43200) || !integer(draft.global_retry_minutes, 1, 43200)) {
    return { tab: 'stall', message: '无进度时长和重试间隔须为 1 至 43200 分钟的整数。' }
  }
  if (!integer(draft.global_retry_limit, 0, 20)) {
    return { tab: 'stall', message: '最多重试次数须为 0 至 20 的整数。' }
  }
  const since = String(draft.global_stall_after || '').trim();
  if (since && (!/(?:Z|[+-]\d{2}:?\d{2})$/.test(since) || !Number.isFinite(Date.parse(since)))) {
    return { tab: 'stall', message: '请填写带时区的起始时间，如 2026-12-30T08:00:00+08:00，或留空。' }
  }
  const capacity = draft.global_proxy_delete && strictCapacityMode(draft);
  if ((capacity || (draft.global_stall_reclaim && canReclaimStalls(draft))) &&
      !validCleanupRoots(draft.global_cleanup_roots)) {
    return { tab: capacity ? 'capacity' : 'stall', message: '请填写独立刷流目录的绝对路径，按回车确认。' }
  }
  return null
}

export { orderedIds as A, normalizeSettings as B, _export_sfc as _, capacityModeLabel as a, canReclaimStalls as b, cloneTask as c, settingsIssue as d, settingsFromStatus as e, formatBytes as f, globalDeleteSections as g, capacityModes as h, canReclaimLowYield as i, iyuuReclaimActive as j, formatDateTime as k, lowYieldReclaimActive as l, stallReportText as m, normalizeTask as n, onDemandActive as o, capacitySkipGroups as p, globalDeleteSummary as q, retentionLabel as r, strictCapacityMode as s, taskStateMeta as t, unwrapResponse as u, validCleanupRoots as v, formatDuration as w, torrentProgress as x, torrentStateLabel as y, admissionText as z };
