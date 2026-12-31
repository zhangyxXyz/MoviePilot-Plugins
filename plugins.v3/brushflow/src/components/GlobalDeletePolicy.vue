<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useDisplay } from 'vuetify'
import TagInput from './TagInput.vue'
import {
  capacityModes, canReclaimLowYield, canReclaimStalls, iyuuReclaimActive, lowYieldReclaimActive, onDemandActive, retentionLabel, settingsFromStatus, settingsIssue, strictCapacityMode, validCleanupRoots,
} from '../utils'

const props = defineProps({
  modelValue: Boolean,
  draft: { type: Object, default: () => ({}) },
  initialTab: { type: String, default: 'general' },
  saveError: String,
  saving: Boolean,
})
const emit = defineEmits(['update:modelValue', 'save'])
const { xs } = useDisplay()
const local = ref({})
const tab = ref('general')
const body = ref(null)
const low = ref(null)
const high = ref(null)
const tried = ref(false)
const canLink = computed(() => local.value.global_proxy_delete && strictCapacityMode(local.value))
const lowYieldActive = computed(() => lowYieldReclaimActive(local.value))
const canRetry = computed(() => canReclaimStalls(local.value))
const reclaimStalls = computed(() => canRetry.value && local.value.global_stall_reclaim)
const showRoots = computed(() => tab.value !== 'general' && (canLink.value || reclaimStalls.value))
const issue = computed(() => settingsIssue(local.value, low.value, high.value))
const ruleFields = [
  { key: 'global_seed_ratio', label: '分享率达到' },
  { key: 'global_seed_size', label: '累计上传量达到（GiB）' },
  { key: 'global_download_time', label: '下载超时（小时）' },
  { key: 'global_seed_avgspeed', label: '平均上传低于（KiB/s）' },
]
function setLink(enabled) {
  local.value.global_iyuu_reclaim = enabled
  if (enabled && !local.value.global_inactive_hours) local.value.global_inactive_hours = 48
}
watch(() => props.modelValue, open => {
  if (!open) return
  local.value = settingsFromStatus(props.draft)
  const values = String(local.value.global_delete_size_range || '').split('-').map(Number)
  low.value = values[0] || null
  high.value = values[1] || null
  tab.value = props.initialTab
  tried.value = false
})
watch(tab, async () => {
  await nextTick()
  body.value?.$el?.scrollTo(0, 0)
})
function save() {
  if (props.saving) return
  tried.value = true
  if (issue.value) {
    tab.value = issue.value.tab
    return
  }
  emit('save', {
    ...local.value,
    global_delete_size_range: local.value.global_proxy_delete ? [low.value, high.value].join('-') : null,
  })
}
</script>

<template>
  <VDialog :model-value="modelValue" :fullscreen="xs" max-width="800" scrollable
    :persistent="saving" aria-label="全局设置" @update:model-value="emit('update:modelValue', $event)">
    <VCard class="flow-settings">
      <VToolbar color="transparent" density="comfortable">
        <VToolbarTitle>全局设置</VToolbarTitle>
        <VBtn icon="mdi-close" variant="text" aria-label="关闭全局设置" :disabled="saving" @click="emit('update:modelValue', false)" />
      </VToolbar>
      <VTabs v-model="tab" color="primary" grow class="flow-settings__tabs">
        <VTab value="general">常规</VTab>
        <VTab value="capacity">容量清理</VTab>
        <VTab value="stall">停滞重试</VTab>
      </VTabs>
      <VDivider />
      <VCardText ref="body" class="flow-settings__body">
        <section v-if="tab === 'general'" key="general">
          <div class="flow-pair">
            <VSwitch v-model="local.enabled" label="启用站点刷流" color="primary" hide-details inset />
            <VSwitch v-model="local.show_sidebar_nav" label="显示侧栏入口" color="primary" hide-details inset />
          </div>
          <VDivider class="my-4" />
          <h3>容量清理与停滞回收</h3>
          <div class="flow-retention mt-3">
            <VTextField v-model.number="local.global_min_retention_hours" type="number" min="0" max="87600" step="1"
              label="最低保留期（小时）" hint="默认 48 小时，填 0 关闭" persistent-hint />
            <p>加入或完成任务时开始计时，取较晚的时间。主种独立计时。辅种默认也要满保留期，零流量辅种可单独设置观察期。未完成的任务从加入时算起。保留期内仍可暂停和重试。</p>
          </div>
          <VDivider class="my-4" />
          <h3>新增任务限制</h3>
          <p>所有站点共用。达到上限时暂缓添加，留空或填 0 表示不限。下载位包含正在排队下载的任务，和做种队列分开计算。</p>
          <div class="flow-pair">
            <VTextField v-model.number="local.global_maxdlcount" type="number" min="0" label="同时下载任务数" clearable hide-details="auto" />
            <VTextField v-model.number="local.global_disksize" type="number" min="0" label="刷流容量上限（GiB）" clearable hide-details="auto" />
            <VTextField v-model.number="local.global_maxupspeed" type="number" min="0" label="总上传带宽阈值（KiB/s）" clearable hide-details="auto" />
            <VTextField v-model.number="local.global_maxdlspeed" type="number" min="0" label="总下载带宽阈值（KiB/s）" clearable hide-details="auto" />
          </div>
          <p class="mt-4">带宽阈值只决定是否新增任务。要给单个种子限速，请编辑相应站点的「运行限额」。</p>
          <p v-if="onDemandActive(local)">已开启按需清理。仅刷流容量不足时，会先检查能否安全腾出空间。</p>
          <VDivider class="my-4" />
          <h3>收益分析</h3>
          <div class="flow-retention mt-3">
            <VTextField v-model.number="local.global_low_yield_mib" type="number" min="0" max="1024" step="1"
              label="小额上传阈值（MiB）" hint="填 0 关闭预览和例外回收" persistent-hint />
            <div>
              <p v-if="lowYieldActive" class="text-warning">小额上传例外已开启。提高阈值会让更多任务和文件可能被提前永久删除。</p>
              <p v-else-if="local.global_low_yield_mib > 0">按主辅种近 24 小时合计上传量试算。当前仅预览，普通清理规则不变。</p>
              <p v-else>小额上传预览和例外回收已关闭。</p>
              <VBtn variant="text" color="primary" size="small" @click="tab = 'capacity'">设置容量清理</VBtn>
            </div>
          </div>
        </section>
        <section v-else-if="tab === 'capacity'" key="capacity">
          <VSwitch v-model="local.global_proxy_delete" label="启用全局容量清理" color="primary" inset hide-details />
          <div class="flow-inline">
            <span>最低保留期 {{ retentionLabel(local.global_min_retention_hours) }}</span>
            <VBtn variant="text" color="primary" size="small" @click="tab = 'general'">调整保留期</VBtn>
          </div>
          <p v-if="!local.global_proxy_delete">容量清理已关闭。停滞重试按自己的设置运行。</p>
          <template v-else>
            <VSelect v-model="local.global_cleanup_mode" :items="capacityModes" label="容量清理方式" hide-details class="mt-3" />
            <div class="flow-pair mt-5">
              <VTextField v-model.number="high" type="number" min="0" label="开始清理容量（GiB）" hide-details="auto" />
              <VTextField v-model.number="low" type="number" min="0" label="停止清理容量（GiB）" hide-details="auto" />
            </div>
            <div class="flow-inline mt-2">
              <span>刷流容量上限 {{ local.global_disksize ? local.global_disksize + ' GiB' : '不限' }}</span>
              <VBtn variant="text" color="primary" size="small" @click="tab = 'general'">调整上限</VBtn>
            </div>
            <p v-if="local.global_disksize && Number(high) > Number(local.global_disksize)" class="text-warning">
              开始清理容量高于新增上限，可能无法触发常规清理。
            </p>
            <template v-if="canLink">
              <VSwitch :model-value="onDemandActive(local)" :disabled="!(local.global_disksize > 0)"
                label="容量不足时按需清理" color="primary" inset hide-details @update:model-value="local.global_on_demand_cleanup = $event" />
              <p v-if="!(local.global_disksize > 0)">请先设置刷流容量上限。</p>
              <p v-else>新种子通过其他检查后，若仅受全局容量限制，可提前清理。按缺口整组回收，空间仍不够就不删。</p>
            </template>
            <VDivider class="my-4" />
            <h3>{{ canLink ? '回收文件的必要条件' : '清理候选条件' }}</h3>
            <p v-if="canLink">保留期和闲置时间都要满足。两轮确认已完成、无连接、无传输且考核放行，才会永久删除。</p>
            <p v-else>满足任一条件进入候选范围，仍需通过考核、标签与文件引用检查。全局条件留空时，仅按站点单独配置的条件筛选。</p>
            <div class="flow-pair">
              <VTextField v-model.number="local.global_min_seed_hours" type="number" min="0" clearable label="累计做种（小时）"
                :hint="canLink ? '填 0 取消累计要求，留空由站点设置' : ''" :persistent-hint="canLink" hide-details="auto" />
              <VTextField v-model.number="local.global_inactive_hours" type="number" min="0" clearable label="连续闲置（小时）" hide-details="auto" />
            </div>
            <p v-if="canLink && (local.global_min_seed_hours == null || local.global_min_seed_hours === '' || !(local.global_inactive_hours > 0))" class="mt-3 text-warning">
              时长未设全的任务会保留。站点可在任务中单独设置。
            </p>
            <template v-if="canLink">
              <div class="flow-pair mt-5">
                <VTextField v-model.number="local.global_queued_retention_hours" min="0" max="87600" step="1" type="number"
                  label="排队主种保留期（小时）" hint="仅累计做种填 0 时生效。从下载完成算起，填 0 始终保留排队主种。" persistent-hint />
                <VTextField v-model.number="local.global_stale_demand_hours" min="0" max="87600" step="1" type="number"
                  label="Tracker 观察期（小时）" hint="填 0 只清理无人下载的任务。开启需至少 48 小时。" persistent-hint />
              </div>
              <p v-if="local.global_stale_demand_hours >= 48" class="mt-3">按观察期内最高下载人数计时。单人观察 {{ local.global_stale_demand_hours }} 小时，多人至少 {{ Math.max(168, local.global_stale_demand_hours) }} 小时。上报正常且无活动满期后，可忽略下载人数。连接中或更新中暂停计时，发生传输或上报失败会重新观察。</p>
              <div v-if="local.global_stale_demand_hours >= 48" class="flow-retention mt-3">
                <VSelect v-model="local.global_tracker_grace_hours" :items="[
                  { title: '不保留', value: 0 }, { title: '保留 1 小时', value: 1 }, { title: '保留 2 小时', value: 2 },
                ]" label="Tracker 人数归零后" hide-details />
                <p>下载人数短暂归零时，可保留已观察时长和最高人数。超过所选时长后重新观察。</p>
              </div>
              <VDivider class="my-4" />
              <VSwitch :model-value="lowYieldActive" :disabled="!canReclaimLowYield(local)"
                label="小额上传例外回收" color="warning" inset hide-details @update:model-value="local.global_low_yield_reclaim = $event" />
              <div class="flow-inline">
                <span>整组上传阈值 {{ local.global_low_yield_mib > 0 ? local.global_low_yield_mib + ' MiB' : '已关闭' }}</span>
                <VBtn variant="text" color="primary" size="small" @click="tab = 'general'">调整上传阈值</VBtn>
              </div>
              <p v-if="!canReclaimLowYield(local)">启用需设置大于 0 的上传阈值，且全局连续闲置时间超过 6 小时。</p>
              <p v-else>整组完整观察 24 小时，期间有上传但低于阈值、无下载，且 Tracker 上报正常、无人下载。零上传或站点单独设有闲置时间时仍按原规则处理。</p>
              <p v-if="lowYieldActive" class="text-warning">需要腾出空间时，闲置满 6 小时即可提前永久删除整组任务和文件。仍须满足最低保留期、H&amp;R、文件引用和两轮无连接无传输检查。</p>
            </template>
            <details class="mt-4" :open="!canLink">
              <summary>{{ canLink ? '仅预览和仅移除任务时使用的条件' : '其他候选条件' }}</summary>
              <div class="flow-pair mt-4">
                <VTextField v-for="field in ruleFields" :key="field.key" v-model.number="local[field.key]" type="number" min="0" clearable :label="field.label" hide-details="auto" />
              </div>
              <VSwitch v-model="local.global_del_no_free" label="免费期结束且下载未完成" color="primary" inset hide-details />
            </details>
            <TagInput v-model="local.global_delete_except_tags" label="保护标签" hint="按回车添加。带任一标签的任务将保留，可在各站点覆盖。" persistent-hint class="mt-4" />
            <template v-if="canLink">
              <VSwitch :model-value="local.global_iyuu_reclaim" label="联动回收 IYUU 辅种" color="primary" inset hide-details class="mt-3" @update:model-value="setLink" />
              <p>只处理同一下载器内来源明确、文件清单完全一致的主种和辅种。组外仍有引用时整组保留。</p>
              <div v-if="local.global_iyuu_reclaim" class="flow-retention mt-3">
                <VTextField v-model.number="local.global_iyuu_grace_hours" min="0" max="87600" step="1" type="number"
                  label="零流量辅种观察期（小时）" hint="填 0 沿用普通保留期和闲置期" persistent-hint />
                <p>有 IYUU 成功记录和辅种标签，且从未下载或上传过数据的副本，单独计算观察期。主种计时不变。有过流量的任务仍须满足原保留期和闲置期。所有任务都要核对 Tracker 和个人考核。</p>
              </div>
              <p>免考站点请在「H&amp;R 助手 → 下载器任务」中设置。回收还需助手明确许可。</p>
            </template>
          </template>
          <p v-if="iyuuReclaimActive(draft) && !canLink" class="text-warning">保存后将关闭 IYUU 联动，H&amp;R 助手中的设置不变。</p>
          <p v-if="lowYieldReclaimActive(draft) && !lowYieldActive" class="text-warning">保存后将关闭小额上传例外回收。</p>
          <p v-if="onDemandActive(draft) && (!canLink || !(local.global_disksize > 0))" class="text-warning">保存后将关闭按需清理。</p>
        </section>
        <section v-else key="stall">
          <VSwitch v-model="local.global_stall_enabled" label="检查下载停滞" color="primary" inset hide-details />
          <p>仅处理未完成下载。还需在相应任务的「高级」中允许停滞暂停与重试。</p>
          <div class="flow-pair">
            <VTextField v-model.number="local.global_stall_minutes" type="number" min="1" max="43200" label="无进度时长（分钟）" hide-details="auto" />
            <VTextField v-model="local.global_stall_after" label="处理起始时间（留空不限）" hint="带时区，例如 2026-12-30T08:00:00+08:00" persistent-hint />
          </div>
          <div class="flow-pair flow-switches">
            <VSwitch v-model="local.global_stall_notify" :disabled="!local.global_stall_enabled" label="异常变化时通知" color="primary" inset hide-details />
            <VSwitch v-model="local.global_stall_pause" :disabled="!local.global_stall_enabled" label="允许暂停" color="primary" inset hide-details />
            <VSwitch v-model="local.global_pause_expired" :disabled="!local.global_stall_enabled" label="免费结束时检查暂停" color="primary" inset hide-details />
            <VSwitch v-model="local.global_stall_resume" :disabled="!local.global_stall_enabled" label="免费且有空位时重试" color="primary" inset hide-details />
          </div>
          <div class="flow-pair mt-3">
            <VTextField v-model.number="local.global_retry_minutes" type="number" min="1" max="43200" label="重试间隔（分钟）" hide-details="auto" />
            <VTextField v-model.number="local.global_retry_limit" type="number" min="0" max="20" label="最多重试次数" hide-details="auto" />
          </div>
          <p class="mt-3">移除「刷流停滞」标签可取消自动重试。</p>
          <VDivider class="my-4" />
          <VSwitch :model-value="reclaimStalls" :disabled="!canRetry" label="重试耗尽后删除任务和独占文件" color="warning" inset hide-details @update:model-value="local.global_stall_reclaim = $event" />
          <div class="flow-inline mb-2">
            <span>最低保留期 {{ retentionLabel(local.global_min_retention_hours) }}</span>
            <VBtn variant="text" color="primary" size="small" @click="tab = 'general'">调整保留期</VBtn>
          </div>
          <p v-if="!canRetry">请先开启检查、暂停和重试，重试次数至少为 1 次。保存当前设置将关闭停滞回收。</p>
          <p>独立于容量清理，仅回收插件暂停且重试用尽仍无进度的任务。两轮确认考核放行、无其他引用才会永久删除。手动暂停或仅免费期结束时保留。</p>
          <p v-if="reclaimStalls">若在 H&amp;R 助手中启用低下载量回收，助手核实无考核后可放行自己添加的全局 H&amp;R 标签。要停用某站的例外，请在该站的删除排除标签中填入 H&amp;R。</p>
        </section>
        <template v-if="showRoots">
          <VDivider class="my-4" />
          <h3>文件回收范围</h3>
          <p>容量清理与停滞回收共用此范围。仅填写 MoviePilot 容器内独立刷流目录的绝对路径。</p>
          <VCombobox v-model="local.global_cleanup_roots" multiple chips closable-chips
            label="允许回收的目录" hint="每个目录按回车确认" persistent-hint
            :error-messages="!validCleanupRoots(local.global_cleanup_roots) ? '请填写有效的独立目录，不能使用根目录。' : ''" />
        </template>
      </VCardText>
      <VDivider />
      <VAlert v-if="(tried && issue) || saveError" type="error" density="compact" variant="tonal" class="mx-4 mt-2">
        {{ tried && issue ? issue.message : saveError }}
      </VAlert>
      <VCardActions class="px-4">
        <VSpacer />
        <VBtn :disabled="saving" @click="emit('update:modelValue', false)">取消</VBtn>
        <VBtn variant="flat" color="primary" :loading="saving" @click="save">保存设置</VBtn>
      </VCardActions>
    </VCard>
  </VDialog>
</template>

<style scoped>
.flow-settings { max-block-size: min(90dvh, 52rem); }
.flow-settings__tabs { flex: 0 0 auto; }
.flow-settings__body { overflow-wrap: anywhere; }
.flow-settings__body h3 { font-size: 1rem; font-weight: 600; margin-bottom: 6px; }
.flow-settings__body p,
.flow-inline { font-size: .875rem; color: rgba(var(--v-theme-on-surface), var(--v-medium-emphasis-opacity)); line-height: 1.55; }
.flow-settings__body p { margin-bottom: 14px; }
.flow-inline { display: flex; align-items: center; flex-wrap: wrap; gap: 4px; }
.flow-settings__body summary { cursor: pointer; font-weight: 500; font-size: .9rem; }
.flow-pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; gap: 18px; }
.flow-retention { display: grid; grid-template-columns: 14rem minmax(0, 1fr); align-items: center; gap: 16px; }
.flow-retention p { margin-bottom: 0; }
.flow-switches { row-gap: 0; }
.flow-settings__body :deep(.v-chip__content) { overflow: hidden; text-overflow: ellipsis; }
.flow-settings__body :deep(.v-chip) { max-inline-size: 100%; }
@media (max-width: 599px) {
  .flow-settings { max-block-size: none; }
  .flow-settings__tabs :deep(.v-tab) { min-width: 0; padding-inline: 6px; }
  .flow-pair, .flow-retention { grid-template-columns: minmax(0, 1fr); }
  .flow-settings__body :deep(.v-selection-control .v-label) { white-space: normal; }
}
</style>
