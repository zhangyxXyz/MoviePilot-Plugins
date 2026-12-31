<script setup>
import { computed, ref, watch } from 'vue'
import { useDisplay } from 'vuetify'
import { formatDateTime, unwrapResponse } from '../utils'
import { sampleBytes, sampleDuration, sortYieldGroups, yieldRate } from '../yield'

const props = defineProps({ modelValue: Boolean, api: Object, base: String })
const emit = defineEmits(['update:modelValue'])
const { xs } = useDisplay()
const report = ref(null)
const loading = ref(false)
const error = ref('')
const period = ref('day')
const order = ref('low')
const search = ref('')
const summary = computed(() => report.value?.[period.value])
const groups = computed(() => report.value?.groups || [])
const available = computed(() => groups.value.filter(group => yieldRate(group[period.value]) != null).length)
const orders = computed(() => {
  const options = [{ title: '每 GiB 上传从低到高', value: 'low' }, { title: '每 GiB 上传从高到低', value: 'high' }]
  if (period.value === 'day' && report.value?.low_yield_mib > 0) {
    const count = groups.value.filter(group => group.low_candidate).length
    options.push({ title: '仅看小额上传试算（' + count + ' 组）', value: 'preview' })
  }
  return options
})
const visible = computed(() => sortYieldGroups(groups.value, period.value, order.value, search.value))
const mainShare = computed(() => {
  const { main_uploaded, aux_uploaded } = summary.value || {}
  const all = main_uploaded + aux_uploaded
  return all > 0 && main_uploaded >= 0 && aux_uploaded >= 0 ? 100 * main_uploaded / all : null
})

let request = 0
async function load() {
  const id = ++request
  loading.value = true
  error.value = ''
  try {
    const value = unwrapResponse(await props.api.get(props.base + '/yield'))
    if (id !== request) return
    if (!value || !value.day || !value.week) throw new Error('暂时没有可用的收益报告')
    report.value = value
  } catch (err) {
    if (id === request) error.value = err?.message || '收益分析加载失败'
  } finally {
    if (id === request) loading.value = false
  }
}

watch(() => [props.modelValue, props.base], ([open]) => {
  request++
  report.value = null
  if (!open) return
  period.value = 'day'
  order.value = 'low'
  search.value = ''
  load()
}, { immediate: true })
watch(orders, options => {
  if (!options.some(option => option.value === order.value)) order.value = 'low'
})

function volume(row, field) {
  return row?.hours > 0 ? sampleBytes(row[field]) : '—'
}
</script>

<template>
  <VDialog :model-value="modelValue" :fullscreen="xs" scrollable max-width="940"
    aria-label="收益分析" @update:model-value="emit('update:modelValue', $event)">
    <VCard class="yield-view">
      <VToolbar color="transparent" density="comfortable">
        <VToolbarTitle>收益分析</VToolbarTitle>
        <VBtn icon="mdi-refresh" variant="text" aria-label="刷新收益分析" :loading="loading" @click="load" />
        <VBtn icon="mdi-close" variant="text" aria-label="关闭收益分析" @click="emit('update:modelValue', false)" />
      </VToolbar>
      <VTabs v-model="period" color="primary" :grow="xs">
        <VTab value="day">近 24 小时</VTab>
        <VTab value="week">近 7 天</VTab>
      </VTabs>
      <VDivider />
      <VCardText class="yield-body">
        <VProgressLinear v-if="loading" indeterminate color="primary" aria-label="正在读取收益" />
        <VAlert v-if="error" type="error" variant="tonal" density="compact">
          {{ error }}<span v-if="report">，仍显示上次数据。</span>
          <VBtn variant="text" size="small" :disabled="loading" @click="load">重试</VBtn>
        </VAlert>
        <template v-if="report">
          <div class="yield-row yield-note">
            <span>下载器实测流量，站点结算以个人记录为准。</span>
            <span v-if="report.sampled_at">采样于 {{ formatDateTime(report.sampled_at * 1000) }}</span>
          </div>
          <section v-if="summary?.hours > 0" class="yield-summary" aria-label="实测流量">
            <dl class="yield-numbers">
              <div><dt>上传</dt><dd>{{ sampleBytes(summary.uploaded) }}</dd></div>
              <div><dt>下载</dt><dd>{{ sampleBytes(summary.downloaded) }}</dd></div>
              <div><dt>每占用 1 GiB 的上传量</dt><dd>{{ sampleBytes(yieldRate(summary)) }}</dd></div>
            </dl>
            <div v-if="mainShare != null" class="yield-meter" aria-hidden="true">
              <div :style="{ width: mainShare + '%' }"></div>
            </div>
            <div class="yield-row">
              <div class="yield-key">
                <span>主种 {{ sampleBytes(summary.main_uploaded) }}</span>
                <span>辅种 {{ sampleBytes(summary.aux_uploaded) }}</span>
              </div>
              <span class="yield-note">已观察 {{ sampleDuration(summary) }}{{ summary.complete ? '' : ' · 样本未满' }}</span>
            </div>
          </section>
          <div v-else class="yield-summary">
            <h3>{{ report.sampled_at ? '等待下一次采样' : '等待首次采样' }}</h3>
            <p>需要两次有效采样才能计算流量。刷新只读取已有记录。</p>
          </div>

          <section v-if="report.sites?.length || report.candidates?.length" aria-label="站点流量">
            <h3>站点流量</h3>
            <div class="yield-note">按主种所属站点汇总，计入关联辅种和退出前已采集的流量。</div>
            <div v-if="report.main_count > groups.length" class="yield-note">
              已核对 {{ groups.length }} / {{ report.main_count }} 个刷流主种。部分共享文件或归属不明的任务不计入排名。
            </div>
            <div v-for="site in report.sites" :key="site.site" class="yield-site">
              <strong>{{ site.site }}</strong>
              <span>上传 {{ volume(site[period], 'uploaded') }}</span>
              <span>其中辅种 {{ volume(site[period], 'aux_uploaded') }}</span>
              <span>下载 {{ volume(site[period], 'downloaded') }}</span>
              <span class="yield-note">{{ sampleDuration(site[period]) }}</span>
            </div>
            <details v-if="report.candidates?.length" class="yield-more">
              <summary>候选人数覆盖情况</summary>
              <p class="yield-note">下载和做种人数均大于零才计为有效。开启需求优先后，每新增 5 个任务仍有 1 次优先尝试最新发布的种子。</p>
              <div v-for="item in report.candidates" :key="item.site" class="yield-row mt-2">
                <strong>{{ item.site }} · 有效 {{ item.usable }}/{{ item.total }}</strong>
                <span>有人下载 {{ item.peers_positive }} · 有人做种 {{ item.seeders_positive }}</span>
                <span class="yield-note">{{ item.enabled ? '需求优先' : '最新优先' }} · {{ formatDateTime(item.at) }}</span>
              </div>
            </details>
            <details v-if="period === 'week' && report.days?.length" class="yield-more">
              <summary>按自然日查看</summary>
              <div v-for="day in report.days" :key="day.date" class="yield-site">
                <strong>{{ day.date }}</strong>
                <span>上传 {{ volume(day, 'uploaded') }}</span>
                <span>其中辅种 {{ volume(day, 'aux_uploaded') }}</span>
                <span>下载 {{ volume(day, 'downloaded') }}</span>
                <span class="yield-note">{{ day.hours > 0 ? sampleDuration(day) : '无样本' }}</span>
              </div>
            </details>
          </section>

          <section aria-label="当前文件组">
            <div class="yield-row">
              <h3>当前文件组</h3>
              <span class="yield-note">样本完整 {{ available }} / {{ groups.length }} 组</span>
            </div>
            <p class="yield-note">按每 GiB 占用产生的上传量排名，同一文件只计一次空间。样本不足的组列在末尾。</p>
            <p v-if="report.tracker_grace_hours > 0" class="yield-note">Tracker 下载人数归零后，原有进度最多保留 {{ report.tracker_grace_hours }} 小时。</p>
            <div v-if="period === 'day' && report.low_yield_mib > 0" class="mt-3">
              <strong v-if="report.low_yield_reclaim === true" class="text-warning">小额上传例外已开启 · 容量清理可提前永久删除任务和文件</strong>
              <strong v-else>小额上传仅预览 · 普通清理规则不变</strong>
              <p class="yield-note">整组近 24 小时有上传但不足 {{ report.low_yield_mib }} MiB、无下载，已过保留期且闲置满 6 小时。零上传和站点自定闲置时间的任务按原规则处理。</p>
              <p class="yield-note">试算结果仅供参考。实际回收须上报正常、无人下载，并通过 H&amp;R、文件引用及两轮无连接无传输检查。</p>
            </div>
            <template v-if="groups.length">
              <div class="yield-filters">
                <VTextField v-model="search" label="搜索站点、名称或哈希" type="search"
                  prepend-inner-icon="mdi-magnify" density="compact" hide-details />
                <VSelect v-model="order" label="查看顺序" :items="orders" density="compact" hide-details />
              </div>
              <p v-if="!visible.length" class="mt-3">没有符合当前条件的文件组。</p>
              <details v-for="group in visible" :key="group.hash" class="yield-group">
                <summary>
                  <div class="yield-row">
                    <div class="yield-text">
                      <strong>{{ group.name || group.hash }}</strong>
                      <div class="yield-note">
                        {{ group.site }} · {{ sampleBytes(group.size) }} · 上传 {{ volume(group[period], 'uploaded') }}
                        <span v-if="group.low_candidate && period === 'day'" class="text-warning"> · 小额上传试算命中</span>
                      </div>
                    </div>
                    <span class="yield-rate">
                      <template v-if="yieldRate(group[period]) != null">{{ sampleBytes(group[period].per_gib) }} / GiB</template>
                      <template v-else>样本不足</template>
                      <VIcon icon="mdi-chevron-down" size="18" aria-hidden="true" />
                    </span>
                  </div>
                </summary>
                <dl class="yield-details">
                  <div><dt>实测</dt><dd>{{ sampleDuration(group[period]) }} · 主种上传 {{ volume(group[period], 'main_uploaded') }} · 辅种上传 {{ volume(group[period], 'aux_uploaded') }} · 下载 {{ volume(group[period], 'downloaded') }}</dd></div>
                  <div v-if="group.reason"><dt>上轮清理</dt><dd>{{ group.reason }}</dd></div>
                  <div v-if="group.tracker_reason"><dt>Tracker</dt><dd>{{ group.tracker_reason }}</dd></div>
                  <div v-if="group.eta > 0"><dt>常规时间条件</dt><dd>预计 {{ formatDateTime(group.eta * 1000) }} 满足保留期和闲置要求。再次活动会顺延，实际回收还需复核。</dd></div>
                  <div v-if="report.low_yield_mib > 0 && group.low_preview"><dt>24 小时试算</dt><dd>{{ group.low_preview }}</dd></div>
                  <div><dt>主种哈希</dt><dd>{{ group.hash }}</dd></div>
                </dl>
              </details>
            </template>
            <p v-else class="mt-2">当前没有可核对的文件组。</p>
          </section>
        </template>
      </VCardText>
    </VCard>
  </VDialog>
</template>

<style scoped>
.yield-view { max-block-size: min(90dvh, 56rem); }
.yield-body { overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.yield-body section { margin-block: 16px 22px; }
.yield-body p { margin: 4px 0; }
.yield-body h3 { font-size: 1rem; font-weight: 600; }
.yield-body strong { font-weight: 500; }
.yield-row, .yield-key { display: flex; align-items: center; gap: 6px 16px; flex-wrap: wrap; }
.yield-row { justify-content: space-between; }
.yield-note, .yield-numbers dt, .yield-details dt { color: rgba(var(--v-theme-on-surface), var(--v-medium-emphasis-opacity)); font-size: .83rem; }
.yield-summary, .yield-details { background: rgba(var(--v-theme-on-surface), .04); border-radius: 10px; padding: 16px; }
.yield-numbers { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.yield-numbers dd { font-size: 1.35rem; font-weight: 600; }
.yield-meter { margin-block: 14px 8px; height: 7px; background: rgb(var(--v-theme-info)); border-radius: 4px; overflow: hidden; }
.yield-meter div { height: 100%; background: rgb(var(--v-theme-primary)); }
.yield-key span::before { content: ''; display: inline-block; inline-size: 9px; block-size: 9px; background: rgb(var(--v-theme-primary)); border-radius: 50%; margin-inline-end: 6px; }
.yield-key span + span::before { background: rgb(var(--v-theme-info)); }
.yield-site { display: grid; grid-template-columns: 1fr 1.2fr 1.5fr 1.2fr 1fr; align-items: baseline; gap: 4px 10px; padding-block: 9px; font-size: .875rem; }
.yield-body summary { cursor: pointer; }
.yield-more { margin-top: 8px; }
.yield-more summary { color: rgb(var(--v-theme-primary)); font-size: .875rem; padding-block: 6px; }
.yield-filters { display: grid; gap: 12px; grid-template-columns: minmax(0, 1fr) minmax(0, 16rem); margin-block: 16px 10px; }
.yield-group, .yield-site + .yield-site { border-top: 1px solid rgba(var(--v-border-color), var(--v-border-opacity)); }
.yield-group { margin-top: 4px; }
.yield-group summary { list-style: none; padding-block: 12px; }
.yield-group summary::-webkit-details-marker { display: none; }
.yield-text { flex: 1; min-inline-size: 0; }
.yield-text strong { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.yield-group[open] strong { white-space: normal; }
.yield-rate { display: inline-flex; align-items: center; gap: 8px; font-weight: 500; font-size: .875rem; }
.yield-group[open] .yield-rate > :last-child { transform: rotate(180deg); }
.yield-details { display: grid; gap: 6px; font-size: .875rem; padding: 12px; margin-bottom: 10px; }
.yield-details div { display: grid; grid-template-columns: 6rem minmax(0, 1fr); gap: 2px 8px; }
@media (max-width: 729px) {
  .yield-site { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .yield-site strong { grid-column: 1 / -1; }
  .yield-filters { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 599px) {
  .yield-view { max-block-size: none; }
  .yield-summary { padding: 12px; }
  .yield-numbers { gap: 8px; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .yield-numbers > div:last-child { grid-column: 1 / -1; display: flex; align-items: baseline; gap: 6px; }
  .yield-numbers dd { font-size: 1.1rem; }
  .yield-text { flex-basis: 100%; }
  .yield-rate { justify-content: space-between; width: 100%; }
  .yield-details div { grid-template-columns: minmax(0, 1fr); }
}
</style>
