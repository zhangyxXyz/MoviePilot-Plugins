<script setup>
import { computed } from 'vue'
import { announceColor, dateTime, sharedReviewHash, reportedSuccessWithWarning } from './utils'

const props = defineProps({ ends: { type: Array, required: true } })
const sharedHash = computed(() => sharedReviewHash(props.ends))

function stateColor(state) {
  if (['做种中', '上传中', '强制做种'].includes(state)) return 'success'
  if (['等待上传', '下载中', '做种排队', '下载排队'].includes(state)) return 'info'
  if (['报缺文件', 'error'].includes(state)) return 'error'
  return undefined
}
</script>

<template>
  <div class="review-ends">
    <section v-for="end in ends" :key="end.downloader" class="review-end">
      <header>
        <strong>{{ end.downloader }}<span v-if="end.id != null"> #{{ end.id }}</span></strong>
        <VChip variant="tonal" size="small" :color="stateColor(end.state)">{{ end.state || '状态未知' }}</VChip>
      </header>
      <dl>
        <div>
          <dt>上报</dt>
          <dd class="review-announce">
            <VChip v-if="reportedSuccessWithWarning(end)" variant="tonal" size="small" color="info">客户端报成功</VChip>
            <VChip v-else variant="tonal" size="small" :color="announceColor(end.announce)">{{ end.announce || '待核验' }}</VChip>
            <VChip v-for="note in end.announce_issues" :key="note" variant="tonal" size="small" color="warning">{{ note }}</VChip>
            <time v-if="end.announce_at">{{ dateTime(end.announce_at) }}</time>
          </dd>
        </div>
        <div v-if="end.issue">
          <dt>任务</dt>
          <dd>
            <strong class="text-warning">{{ end.issue.source }} · {{ end.issue.category }}</strong>
            <div>{{ end.issue.reason }}</div>
          </dd>
        </div>
        <div><dt>文件</dt><dd>{{ end.files || '待核验' }}</dd></div>
        <div><dt>H&amp;R</dt><dd>{{ end.hr || '待核验' }}</dd></div>
        <div v-if="!sharedHash"><dt>哈希</dt><dd><code>{{ end.hash || '未知' }}</code></dd></div>
      </dl>
    </section>
  </div>
  <div v-if="sharedHash" class="review-same-hash">相同哈希 <code>{{ sharedHash }}</code></div>
</template>

<style scoped>
.review-ends {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 22rem), 1fr));
  gap: 12px;
  padding-block: 4px;
  overflow-wrap: anywhere;
}
.review-end {
  min-width: 0;
  padding: 14px 16px;
  border: 1px solid rgba(var(--v-theme-on-surface), .12);
  background: rgba(var(--v-theme-on-surface), .028);
  border-radius: 12px;
  font-size: .875rem;
  line-height: 1.55;
}
.review-end header, .review-announce, .review-same-hash {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 10px;
}
.review-end header { justify-content: space-between; }
.review-end header strong { font-size: .95rem; }
.review-end dl { display: grid; gap: 9px; margin-top: 12px; }
.review-end dl > div { display: grid; grid-template-columns: 3em minmax(0, 1fr); gap: 6px; }
.review-end dt, .review-announce > time, .review-same-hash {
  color: rgba(var(--v-theme-on-surface), .72);
}
.review-end dd { margin: 0; }
.review-same-hash { margin-top: 8px; overflow-wrap: anywhere; }
.review-announce > time, .review-same-hash, .review-ends code { font-size: .8rem; }
.review-ends code { user-select: all; font-variant-numeric: tabular-nums; }
@media (max-width: 540px) {
  .review-end { padding: 12px; }
  .review-ends { gap: 8px; }
}
</style>
