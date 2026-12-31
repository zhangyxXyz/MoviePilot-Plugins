<script setup>
import { computed, ref } from 'vue'
import ReviewEnds from './ReviewEnds.vue'
import { dateTime, formatBytes, reviewKindColor, reviewDraft, reviewSites, retirementSites, retirementError,
  orphanDownloaders, setOrphanDownloader, orphanHashes, orphanError, duplicateError, archiveError, reviewPreviewError, reviewSchedule } from './utils'

const props = defineProps({ state: Object, kind: String, saving: Boolean })
const emit = defineEmits(['preview', 'save'])
const editing = ref(false)
const draft = ref({})
const section = ref('scope')
const saveError = ref('')
const sectionNames = { scope: '共用范围', patrol: '辅种巡检', archive: '旧版回收', unregistered: '失效退种' }
const filter = ref('')
const exactKind = ref('')
const issueFilter = ref('')
const rowKey = row => row.key || [row.kind, row.downloader, row.hash].join(':')
const issueCategory = row => row.ends?.[0]?.issue?.category || '旧记录'
const issueCounts = computed(() => {
  const counts = {}
  for (const row of result.value.items || []) {
    if (row.kind !== '下载器异常') continue
    const category = issueCategory(row)
    counts[category] = (counts[category] || 0) + 1
  }
  return counts
})
function selectKind(name) {
  issueFilter.value = ''
  exactKind.value = exactKind.value === name ? '' : name
  filter.value = exactKind.value
}
const labels = { patrol: '立即巡检', archive: '预览回收', unregistered: '预览退种' }
const isRetirement = computed(() => props.kind === 'unregistered')
const localRetirement = settings => settings.unregistered_enabled && settings.unregistered_auto && !settings.use_hr
const retirementWarning = '自动退种未联动 H&R 助手。考核只按本地策略和保护标签判断，不核对站点个人记录。需要核验时，请在「共用范围」启用助手。'
const choices = settings => retirementSites(settings, props.state.config.sites || [], props.state.options.sites || [])
const eligibleSites = computed(() => choices(draft.value))
const availableOrphans = computed(() => orphanDownloaders(draft.value, props.state.options.downloaders || []))
const availableSites = computed(() => reviewSites(draft.value, props.state.options.sites || []))
const hashInput = ref('')
const valuesToSave = computed(() => ({ ...draft.value,
  orphan_legacy_hashes: draft.value.orphan_legacy ? orphanHashes(hashInput.value) : [] }))
const orphanValidation = computed(() => orphanError(valuesToSave.value, availableOrphans.value, availableSites.value))
const archiveOptions = computed(() => (props.state.options.downloaders || []).filter(
  d => d.type === 'transmission' && draft.value.downloaders?.includes(d.value)))
const duplicateValidation = computed(() => duplicateError(draft.value, availableOrphans.value, archiveOptions.value))
function selectSource(value) {
  Object.assign(draft.value, { duplicate_downloader: value || '', duplicate_auto: false,
    duplicate_limit: 5, duplicate_max_age_minutes: 120 })
}
function selectArchive(value) {
  draft.value.archive_target = value || ''
  draft.value.duplicate_auto = false
}
function patrolEnabled(value) {
  if (!value) Object.assign(draft.value, { orphan_auto: false, duplicate_auto: false })
}
const issue = computed(() => {
  const d = draft.value
  const scheduleOn = d.patrol_enabled || d.unregistered_enabled || d.archive_enabled
  if (scheduleOn && (!d.downloaders?.length || (!d.all_sites && !d.site_ids?.length)))
    return ['scope', '定时检查需要选择下载器和站点。']
  if (d.orphan_downloader && !d.use_hr) return ['scope', orphanValidation.value]
  if (d.duplicate_downloader && !d.use_hr) return ['scope', duplicateValidation.value]
  const checks = { patrol: orphanValidation.value || duplicateValidation.value, archive: archiveError(d),
    unregistered: retirementError(d, eligibleSites.value) }
  return Object.entries(checks).find(([, error]) => !!error)
})
const validation = computed(() => issue.value?.[1] || '')
const canAutoReclaim = computed(() => !!(draft.value.patrol_enabled && draft.value.orphan_downloader && !orphanValidation.value))
function disableRetirement() {
  draft.value.retire_library = false
  draft.value.reclaim_files = false
}
function selectOrphan(name) {
  setOrphanDownloader(draft.value, name)
  if (!draft.value.orphan_legacy) hashInput.value = ''
}
const config = computed(() => props.state.config.review || {})
const schedule = computed(() => reviewSchedule(props.kind, config.value, props.state.config.enabled))
const scope = computed(() => {
  const c = config.value
  if (isRetirement.value) return c.unregistered_sites?.map(site).join('、') || '未选核验站点，不处理'
  return c.all_sites ? '全部站点' : c.site_ids?.map(site).join('、') || '未选站点，不处理'
})
const previewError = computed(() => reviewPreviewError(props.kind, reviewDraft(config.value), choices(config.value)))
const result = computed(() => props.state.reviews?.[props.kind] || {})
const runtime = computed(() => props.state.runtime?.['review_' + props.kind] || {})
const busy = computed(() => ['queued','running'].includes(runtime.value.status))
const site = id => props.state.options.sites.find(s => s.value === id)?.title || '站点 ' + id
const sharedCount = computed(() => (result.value.items || []).filter(i => i.informational).length)
const items = computed(() => (result.value.items || []).filter(i => {
  if (exactKind.value) return i.kind === exactKind.value &&
    (!issueCounts.value[issueFilter.value] || issueCategory(i) === issueFilter.value)
  if (!filter.value?.trim()) return !i.informational
  const text = [i.name, i.kind, i.reason, ...(i.site_ids || []).map(site), JSON.stringify(i.ends), i.old_hash, i.new_hash, i.downloader, i.hash, i.tracker, i.detail, i.hr].join(' ')
  return text.toLowerCase().includes((filter.value || '').trim().toLowerCase())
}))
const counts = computed(() => {
  const counts = {}
  for (const row of result.value.items || []) counts[row.kind] = (counts[row.kind] || 0) + 1
  return counts
})
function edit() {
  draft.value = reviewDraft(config.value)
  hashInput.value = draft.value.orphan_legacy_hashes.join('\n')
  section.value = draft.value.downloaders?.length && (draft.value.all_sites || draft.value.site_ids?.length) ? props.kind : 'scope'
  saveError.value = ''
  editing.value = true
}
function save() {
  if (validation.value) return
  const values = JSON.parse(JSON.stringify(valuesToSave.value))
  saveError.value = ''
  emit('save', values, () => { editing.value = false }, message => { saveError.value = message })
}
</script>
<template>
  <section class="review">
    <div class="review-header">
      <div>
        <div class="d-flex align-center flex-wrap ga-2">
          <h3 class="text-h6">{{ sectionNames[kind] }}</h3>
          <VChip size="small" variant="tonal" :color="schedule.active ? 'primary' : undefined">{{ schedule.label }}</VChip>
        </div>
        <p class="text-body-2 text-medium-emphasis mt-1">
          {{ config.downloaders?.join('、') || '尚未选择下载器' }} · {{ scope }}
          <span v-if="kind === 'archive' && config.archive_target"> · 归档到 {{ config.archive_target }}</span>
        </p>
      </div>
      <div class="review-controls d-flex flex-wrap ga-2">
        <VBtn variant="outlined" prepend-icon="mdi-tune-variant" :disabled="saving" @click="edit">范围与策略</VBtn>
        <VBtn color="primary" prepend-icon="mdi-magnify" :loading="busy" :disabled="saving || !!previewError" @click="emit('preview',kind)">{{ labels[kind] }}</VBtn>
      </div>
    </div>
    <div class="review-mode mb-4">
      <div>
        <strong>手动检查</strong>
        <span>不改任务或文件。{{ kind === 'archive' ? '本次核验结果会保留，供定时复查。' : '不累计定时确认次数。' }}</span>
      </div>
      <div>
        <strong :class="schedule.writes ? 'text-warning' : ''">{{ schedule.action }}</strong>
        <span v-if="kind === 'patrol' && config.orphan_downloader">
          {{ config.orphan_downloader }} · {{ config.orphan_min_retention_hours === 0 ? '额外保留期已关闭' : '至少保留 ' + (config.orphan_min_retention_hours ?? 48) + ' 小时' }}
          · 闲置至少 {{ config.orphan_hours }} 小时
          <template v-if="config.orphan_verified_sites?.length"> · 按考核结果核验 {{ config.orphan_verified_sites.map(site).join('、') }}</template>
          <template v-if="config.orphan_legacy"> · 历史辅种名单 {{ config.orphan_legacy_hashes?.length || 0 }} 个</template>
          <template v-if="schedule.active && config.orphan_auto"> · 两轮确认 · 每轮最多 {{ config.orphan_limit }} 个</template>
          <template v-else-if="config.orphan_auto && !state.config.enabled"> · 总开关关闭，自动回收未运行</template>
        </span>
        <span v-else-if="kind === 'patrol' && !config.duplicate_downloader">检查跨端重复、暂停和共享文件，保留现有做种。</span>
        <span v-else-if="isRetirement">仅核对明确未注册且登录后详情已失效的任务。考核放行后，至少间隔 {{ config.unregistered_hours ?? 6 }} 小时复查。超时只提示。<template v-if="schedule.writes">每轮最多 {{ config.unregistered_limit }} 个。</template></span>
        <span v-else-if="kind === 'archive'">新版完整入库并成功上报后，至少等待 {{ config.grace_hours ?? 24 }} 小时再复核。</span>
        <span v-if="kind === 'patrol' && config.duplicate_downloader">
          重复辅种 · {{ config.duplicate_downloader }} → {{ config.archive_target }} · {{ schedule.active && config.duplicate_auto ? '每轮最多 ' + config.duplicate_limit + ' 个' : '仅检查' }} · 保留文件
        </span>
      </div>
    </div>
    <VAlert v-if="isRetirement && localRetirement(config)" type="warning" variant="tonal" class="mb-3" density="compact">{{ retirementWarning }}</VAlert>
    <VAlert v-if="previewError" type="info" variant="tonal" class="mb-3" density="compact">请在「范围与策略」{{ previewError }}</VAlert>
    <VAlert v-if="runtime.status === 'failed'" type="warning" variant="tonal" class="mb-3">{{ runtime.message }}。下面保留上次结果。</VAlert>
    <VAlert v-for="err in result.errors" :key="err" type="warning" variant="tonal" class="mb-3">{{ err }}</VAlert>
    <div v-if="result.at" class="d-flex flex-wrap align-center ga-2 mb-4">
      <span class="text-caption">最近记录 {{ dateTime(result.at) }}<span v-if="typeof result.scheduled === 'boolean'"> · {{ result.scheduled ? '定时检查' : '手动预览' }}</span> · 扫描 {{ result.total }} 项</span>
      <VChip v-for="(count, name) in counts" :key="name" class="review-filter" size="small"
             :color="reviewKindColor(name)" :variant="exactKind === name ? 'flat' : 'tonal'"
             :aria-pressed="exactKind === name" :prepend-icon="exactKind === name ? 'mdi-check' : undefined"
             @click="selectKind(name)">
        {{ name }} <strong class="review-count">{{ count }}</strong>
      </VChip>
    </div>
    <p v-if="sharedCount && !filter?.trim()" class="text-caption text-medium-emphasis mb-3">
      已识别 {{ sharedCount }} 条跨站共享，默认折叠。点击上方共享标签查看来源和核对结果。
    </p>
    <div v-if="exactKind === '下载器异常'" class="d-flex flex-wrap align-center ga-2 mb-4" role="group" aria-label="按异常原因筛选">
      <span class="text-caption text-medium-emphasis">异常原因</span>
      <VChip v-for="(count, category) in issueCounts" :key="category" class="review-filter" size="small"
             color="warning" :variant="issueFilter === category ? 'flat' : 'tonal'"
             :aria-pressed="issueFilter === category" :prepend-icon="issueFilter === category ? 'mdi-check' : undefined"
             @click="issueFilter = issueFilter === category ? '' : category">
        {{ category }} <strong class="review-count">{{ count }}</strong>
      </VChip>
    </div>
    <VTextField v-if="result.items?.length" v-model="filter" label="按站点、名称、下载器、原因或哈希筛选" density="compact" clearable hide-details class="mb-3" @update:model-value="exactKind = ''" @click:clear="filter = ''" />
    <VExpansionPanels variant="accordion">
      <VExpansionPanel v-for="row in items" :key="rowKey(row)" :value="rowKey(row)">
        <VExpansionPanelTitle>
          <div class="review-entry">
            <div class="review-kind">
              <VChip variant="tonal" size="small" :color="reviewKindColor(row.kind)">{{ row.kind }}</VChip>
              <VChip v-if="row.kind === '下载器异常'" variant="tonal" size="small" color="warning">{{ issueCategory(row) }}</VChip>
              <span>{{ row.site_ids?.map(site).join(' / ') || '站点待核验' }}</span>
            </div>
            <strong>{{ row.name }}</strong>
            <div v-if="row.kind === '下载器异常' && !row.ends?.[0]?.issue" class="review-reason">旧记录未保存具体原因。点击「立即巡检」重新核对，不改任务和文件。</div>
            <div v-else class="review-reason">{{ row.reason }}</div>
            <div v-if="isRetirement" class="text-caption text-medium-emphasis">
              {{ row.downloader }}<span v-if="row.count"> · 已核验 {{ row.count }} 次</span>
              <span v-if="row.due"> · 最早复查 {{ dateTime(row.due) }}</span>
            </div>
            <div v-else-if="kind === 'patrol' && row.hash" class="text-caption text-medium-emphasis">
              {{ row.downloader }}<span v-if="row.bytes != null"> · {{ formatBytes(row.bytes) }}</span>
              <span v-if="row.due"> · 最早复查 {{ dateTime(row.due) }}</span>
            </div>
            <div class="text-caption text-medium-emphasis" v-else-if="row.due">最早复查 {{ dateTime(row.due) }} · 可回收上限 {{ formatBytes(row.bytes) }}</div>
          </div>
        </VExpansionPanelTitle>
        <VExpansionPanelText>
          <div v-if="isRetirement" class="review-entry my-2">
            <code>{{ row.hash }}</code>
            <span>Tracker · {{ row.tracker || '尚未确认' }}</span>
            <span>详情页 · {{ row.detail || '尚未确认' }}</span>
            <span v-if="row.hr">考核 · {{ row.hr }}</span>
            <span v-if="row.first_at">首次确认 · {{ dateTime(row.first_at) }}</span>
          </div>
          <div v-else-if="kind === 'patrol' && row.hash && !row.ends?.length" class="review-entry my-2">
            <span>哈希 <code>{{ row.hash }}</code></span>
          </div>
          <ReviewEnds v-if="row.ends?.length" :ends="row.ends" />
          <div v-if="row.old_hash" class="review-entry">
            <code>旧 {{ row.old_hash }}</code><code>新 {{ row.new_hash }}</code>
            <div v-for="file in row.files" :key="file.old_path">{{ file.episode }} · {{ file.old_path }} → {{ file.library_path }}</div>
          </div>
        </VExpansionPanelText>
      </VExpansionPanel>
    </VExpansionPanels>
    <p v-if="!items.length && (busy || !result.errors?.length)" class="text-center text-medium-emphasis pa-6">
      <template v-if="busy">核对中…</template>
      <template v-else-if="!result.at">先保存范围，再检查实际任务。</template>
      <template v-else-if="kind === 'archive' && result.total === 0">暂无下载保护插件确认的洗版记录，旧任务和文件保持不变。</template>
      <template v-else-if="sharedCount && !filter?.trim()">没有其他待核对的记录</template>
      <template v-else>没有符合条件的记录</template>
    </p>
    <VDialog v-model="editing" max-width="860" scrollable>
      <VCard class="review-settings">
        <VToolbar color="transparent" density="compact"><VToolbarTitle>范围与策略</VToolbarTitle><VBtn icon="mdi-close" aria-label="关闭范围与策略" :disabled="saving" @click="editing = false" /></VToolbar>
        <VTabs v-model="section" grow class="review-tabs" color="primary" aria-label="策略分类">
          <VTab v-for="(name,key) in sectionNames" :key="key" :value="key">{{ name }}</VTab>
        </VTabs>
        <VDivider />
        <VCardText :key="section" class="review-body">
          <template v-if="section === 'scope'">
          <p class="text-caption">三项检查共用以下下载器和站点。失效退种还需单独选择允许核验的站点。</p>
          <VSelect v-model="draft.downloaders" label="下载器" multiple chips closable-chips :items="state.options.downloaders" class="mt-4" />
          <VSwitch v-model="draft.all_sites" label="全部站点" color="primary" hide-details />
          <VSelect v-if="!draft.all_sites" v-model="draft.site_ids" multiple chips closable-chips :items="state.options.sites" label="仅选定站点，留空不处理" />
          <VSwitch v-model="draft.use_hr" label="使用 H&R 助手的有效考核结果，缺少结果时保留" color="primary" hide-details />
          <p class="text-caption">此项也用于常规清理。助手免考只说明考核条件已解除。是否能回收，仍需助手单独授权和本插件复核。</p>
          <VExpansionPanels class="my-4"><VExpansionPanel title="目录映射（默认沿用下载器设置）">
            <VExpansionPanelText>
              <p class="text-caption mb-3">设置后覆盖所选下载器的原映射，需列全该下载器的目录。临时目录指下载器内路径，若未被覆盖请再加一行。</p>
              <VRow v-for="(m,index) in draft.mappings" :key="index" dense>
                <VCol cols="12" md="3"><VSelect v-model="m.downloader" label="下载器" :items="state.options.downloaders" /></VCol>
                <VCol cols="12" md="3"><VTextField label="下载器目录" v-model="m.source" /></VCol>
                <VCol cols="12" md="3"><VTextField label="MoviePilot 目录" v-model="m.target" /></VCol>
                <VCol cols="10" md="2"><VTextField label="临时目录" v-model="m.temporary" /></VCol>
                <VCol cols="2" md="1"><VBtn icon="mdi-close" variant="text" aria-label="移除映射" @click="draft.mappings.splice(index,1)" /></VCol>
              </VRow>
              <VBtn variant="tonal" @click="draft.mappings.push({downloader:'',source:'',target:'',temporary:''})">添加目录映射</VBtn>
            </VExpansionPanelText>
          </VExpansionPanel></VExpansionPanels>
          </template>
          <template v-else-if="section === 'unregistered'">
          <p class="text-body-2 mb-4">仅退出失效任务，始终保留文件。所有 Tracker 明确报未注册、登录后详情明确失效且考核放行，才可进入复核。超时、登录失败或普通 404 都不退种。</p>
          <VSelect v-model="draft.unregistered_sites" label="失效核验站点" multiple chips closable-chips
                   :items="eligibleSites" no-data-text="请先在站点与保护中配置详情核验，并纳入共用范围"
                   persistent-hint hint="仅列出范围内支持详情核验的 NexusPHP 站点，新站点须主动选入。" />
          <VRow dense class="my-2">
            <VCol cols="12" md="6"><VSwitch v-model="draft.unregistered_enabled" label="定时核对失效种子" hide-details inset color="primary" @update:model-value="v => { if (!v) draft.unregistered_auto = false }" /></VCol>
            <VCol cols="12" md="6"><VSwitch v-model="draft.unregistered_notify" label="失效退种变化提醒" hide-details inset color="primary" /></VCol>
            <VCol cols="12" md="4"><VTextField v-model="draft.unregistered_cron" label="失效检查 Cron" /></VCol>
            <VCol cols="12" md="4"><VTextField v-model.number="draft.unregistered_hours" type="number" min="1" max="720" step="any" label="最短复核间隔（小时）" /></VCol>
            <VCol cols="12" md="4"><VTextField v-model.number="draft.unregistered_limit" type="number" min="1" max="20" step="1" label="每轮最多退出（个）" /></VCol>
          </VRow>
          <VSwitch v-model="draft.unregistered_auto" label="定时核实后自动退出任务，保留文件" :disabled="!draft.unregistered_enabled" hide-details inset color="warning" />
          <VAlert v-if="draft.unregistered_auto" variant="tonal" type="warning" density="compact">
            总开关启用后，定时检查至少两次均确认未注册和详情失效，才会自动退出任务。手动预览不会执行。其他清理策略保持独立。
          </VAlert>
          </template>
          <template v-else-if="section === 'patrol'">
          <p class="text-body-2">找出跨下载器重复、暂停和文件异常。巡检不会启动暂停任务，删除需单独授权。</p>
          <VRow dense class="my-2">
            <VCol cols="12" md="6"><VSwitch v-model="draft.patrol_enabled" label="定时巡检" @update:model-value="patrolEnabled" hide-details inset color="primary" /></VCol>
            <VCol cols="12" md="6"><VSwitch v-model="draft.patrol_notify" label="仅提醒新增或变化的异常" hide-details inset color="primary" /></VCol>
            <VCol cols="12" md="6"><VTextField v-model="draft.patrol_cron" label="巡检 Cron" /></VCol>
            <VCol cols="12" md="6"><VTextField v-model.number="draft.pause_minutes" type="number" min="1" label="新任务暂停观察（分钟）" /></VCol>
          </VRow>
          <VDivider class="mb-4" />
          <h4 class="mb-1">重复辅种交接</h4>
          <p class="text-body-2 mb-3">只处理指定来源里有 IYUU 成功记录和「辅种」标签的同站同哈希任务。归档端须完整做种、所有 Tracker 最近上报成功，两端考核允许交接。</p>
          <VSelect :model-value="draft.duplicate_downloader || null" @update:model-value="selectSource" clearable
                   label="重复辅种来源（可选）" :items="availableOrphans" no-data-text="请先在共用范围内选择非归档的 qBittorrent"
                   persistent-hint hint="留空仅报告重复。切换来源会关闭自动交接并恢复默认上限。" />
          <template v-if="draft.duplicate_downloader">
            <VSelect :model-value="draft.archive_target || null" @update:model-value="selectArchive" class="mt-3"
                     label="归档端（与旧版回收共用）" :items="archiveOptions" no-data-text="请先在共用范围选择 Transmission 下载器" />
            <VRow dense>
              <VCol cols="12" md="6"><VTextField label="归档上报有效期（分钟）" v-model.number="draft.duplicate_max_age_minutes" type="number" min="5" max="360" step="1" /></VCol>
              <VCol cols="12" md="6"><VTextField label="每轮交接上限（个）" v-model.number="draft.duplicate_limit" type="number" min="1" max="20" step="1" /></VCol>
            </VRow>
            <VSwitch v-model="draft.duplicate_auto" label="定时退出重复辅种，保留文件" color="warning" hide-details inset
                     :disabled="!draft.duplicate_auto && (!draft.patrol_enabled || !!duplicateValidation)" />
            <p class="text-caption">只退出来源端的空闲辅种，不暂停任务，不删除文件。任一端上报冲突或考核未确认时保留。手动巡检始终只读。</p>
          </template>
          <VDivider class="my-4" />
          <h4 class="mb-1">遗留辅种回收</h4>
          <p class="text-body-2 mb-3">仅检查 IYUU 辅种成功、原主种已退出的任务。默认要求有「辅种」标签，且 H&R 助手确认已配置免考并明确允许回收。</p>
          <VSelect :model-value="draft.orphan_downloader || null" @update:model-value="selectOrphan"
                   :items="availableOrphans" clearable label="遗留辅种下载器（可选）"
                   no-data-text="请先在共用范围内选择非归档的 qBittorrent"
                   persistent-hint hint="留空关闭。切换下载器会清空回收目录、核验站点和历史名单，并关闭自动回收。" />
          <template v-if="draft.orphan_downloader">
            <VCombobox v-model="draft.orphan_roots" multiple chips closable-chips label="遗留辅种下载目录"
                       persistent-hint hint="填写 MoviePilot 绝对路径，按回车确认。仅填写刷流下载目录，不能与媒体库或归档目录重叠。" class="mt-3" />
            <VRow dense class="mt-2">
              <VCol cols="12" md="4"><VTextField v-model.number="draft.orphan_min_retention_hours" type="number" min="0" max="87600" step="1" label="最短保留时长（小时）" hide-details /></VCol>
              <VCol cols="12" md="4"><VTextField v-model.number="draft.orphan_hours" type="number" min="1" max="8760" step="1" label="最短闲置时长（小时）" hide-details /></VCol>
              <VCol cols="12" md="4"><VTextField v-model.number="draft.orphan_limit" type="number" min="1" max="20" step="1" label="每轮最多回收（个）" hide-details /></VCol>
            </VRow>
            <p class="text-caption text-medium-emphasis mt-2">保留期从加入或完成的较晚时间算起。保留和闲置时长须同时满足，计时可重叠。保留时长填 0 仅关闭额外保护。</p>
            <VSelect v-model="draft.orphan_verified_sites" :items="availableSites" multiple chips closable-chips
                     label="按考核结果回收的站点（可选）" no-data-text="请先在共用范围选择站点" class="mt-3"
                     persistent-hint hint="所选站点无需预设免考。H&R 助手须确认本次任务无考核或已通过，并明确允许回收。其余站点仍需配置免考。" />
            <VSwitch v-model="draft.orphan_legacy" label="核验仅有「已整理」标签的历史辅种" color="primary" inset hide-details />
            <template v-if="draft.orphan_legacy">
              <VTextarea v-model="hashInput" rows="3" label="历史辅种哈希名单" persistent-hint
                         :hint="'已填 ' + valuesToSave.orphan_legacy_hashes.length + ' / 200 个。可粘贴多个完整哈希，用换行、空格或逗号分隔。'" />
              <p class="text-caption text-medium-emphasis mt-2">只认名单内、IYUU 来源唯一且本机下载量为零的任务。启用自动回收后的首次巡检会记录任务身份，删除后重加不会沿用授权。</p>
            </template>
            <VSwitch v-model="draft.orphan_auto" label="定时永久删除遗留辅种和独占文件" :disabled="!canAutoReclaim && !draft.orphan_auto" color="error" inset hide-details />
            <VAlert v-if="draft.orphan_auto" variant="tonal" type="warning" density="compact">
              启用总开关后，连续两轮定时巡检均通过才会退出任务并永久删除独占文件。暂停、上报失败、有人下载或存在其他引用时保留。手动巡检始终只读。
            </VAlert>
            <p v-else class="text-caption">当前只预览。开启定时巡检并补齐范围后，可单独授权自动回收。</p>
          </template>
          </template>
          <template v-else-if="section === 'archive'">
          <p class="text-body-2">先核对新旧文件和选集。新版已经入库并做种、旧版考核放行且宽限期已过，才可按授权退出旧任务。</p>
          <VRow dense class="my-2">
            <VCol cols="12" md="6"><VSwitch v-model="draft.archive_enabled" label="定时检查旧版" hide-details inset color="primary" /></VCol>
            <VCol cols="12" md="6"><VSwitch v-model="draft.archive_notify" label="回收状态变化提醒" hide-details inset color="primary" /></VCol>
            <VCol cols="12" md="6"><VTextField v-model="draft.archive_cron" label="回收检查 Cron" /></VCol>
            <VCol cols="12" md="6"><VTextField v-model.number="draft.grace_hours" type="number" min="24" label="宽限期（至少 24 小时）" /></VCol>
          </VRow>
          <VSelect :model-value="draft.archive_target || null" @update:model-value="selectArchive" clearable label="归档端（Transmission）" :items="archiveOptions" no-data-text="请先在共用范围选择 Transmission 下载器" />
          <VCombobox v-model="draft.archive_roots" label="允许回收的下载目录（MoviePilot 绝对路径）" multiple chips closable-chips />
          <VCombobox v-model="draft.library_roots" label="旧库入口所在的媒体库目录（单独授权）" multiple chips closable-chips />
          <VSwitch v-model="draft.retire_task" label="允许定时退出已被完全替换的旧任务" @update:model-value="v => { if (!v) disableRetirement() }" color="warning" hide-details />
          <VSwitch v-model="draft.retire_library" :disabled="!draft.retire_task" label="允许移除已核实的旧媒体库硬链接" color="warning" hide-details />
          <VSwitch v-model="draft.reclaim_files" :disabled="!draft.retire_task" label="额外允许逐项回收已确认无引用的旧下载文件" color="error" hide-details />
          <VAlert type="warning" variant="tonal" v-if="draft.retire_task">总开关与定时检查同时开启后，到期先核对预览，下轮再次通过才可执行。删除文件无法通过恢复设置撤销。</VAlert>
          </template>
        </VCardText>
        <VAlert v-if="localRetirement(draft)" type="warning" variant="tonal" density="compact" class="mx-4 mb-2" aria-live="polite">{{ retirementWarning }}</VAlert>
        <VAlert v-if="validation" type="warning" variant="tonal" density="compact" class="mx-4" aria-live="polite">
          {{ validation }}
          <VBtn v-if="issue[0] !== section" size="small" variant="text" @click="section = issue[0]">前往{{ sectionNames[issue[0]] }}</VBtn>
        </VAlert>
        <VAlert v-else-if="saveError" type="error" variant="tonal" density="compact" class="mx-4">{{ saveError }}</VAlert>
        <VDivider class="mt-2" />
        <VCardActions class="px-4">
          <span class="text-caption text-medium-emphasis">保存不执行</span><VSpacer />
          <VBtn :disabled="saving" @click="editing = false">取消</VBtn>
          <VBtn color="primary" variant="flat" :loading="saving" :disabled="!!validation" @click="save">保存设置</VBtn>
        </VCardActions>
      </VCard>
    </VDialog>
  </section>
</template>
<style scoped>
.review-header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 16px; }
.review-header > div { min-width: 0; }
.review-mode { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 2fr); gap: 12px; }
.review-mode > div { display: flex; flex-direction: column; gap: 4px; font-size: 14px; padding: 14px 16px; line-height: 1.5; background: rgb(var(--v-theme-surface)); border: var(--app-surface-border,1px solid rgba(var(--v-theme-on-surface),.12)); border-radius: var(--app-surface-radius,12px); }
.review-mode span { color: rgba(var(--v-theme-on-surface), var(--v-medium-emphasis-opacity, .7)); }
.review-settings { overflow-wrap: anywhere; }
.review-body { min-height: 0; }
.review-tabs { flex-shrink: 0; }
.review-tabs :deep(.v-tab) { min-width: 0; padding-inline: 6px; letter-spacing: 0; }
.review { min-width: 0; max-width: 100%; overflow-wrap: anywhere; }
.review-filter { font-weight: 500; }
.review :deep(.v-chip--variant-tonal .v-chip__content) {
  color: color-mix(in srgb, currentColor 63%, rgb(var(--v-theme-on-surface)));
}
.review-filter:focus-visible { outline: 2px solid currentColor; outline-offset: 2px; }
.review-count { margin-inline-start: 5px; font-variant-numeric: tabular-nums; }
.review-kind { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 10px; font-size: .85rem; }
.review-kind > span, .review-reason { color: rgba(var(--v-theme-on-surface), .76); }
.review-reason { font-size: .85rem; line-height: 1.55; }
.review-entry code { user-select: all; font-size: .8125rem; }
.review-entry { display: grid; gap: .375rem; padding-right: .5rem; line-height: 1.5; overflow-wrap: anywhere; min-width: 0; }
@media (max-width: 700px) {
  .review-mode { grid-template-columns: minmax(0,1fr); gap: 8px; }
  .review-mode > div { padding: 10px 12px; }
  .review-tabs :deep(.v-tab) { font-size: 13px; padding-inline: 3px; }
  .review-settings .review-body { padding: 16px; }
}
@media (max-width: 540px) {
  .review-controls { flex-basis: 100%; }
  .review-controls .v-btn { flex-grow: 1; }
}
</style>
