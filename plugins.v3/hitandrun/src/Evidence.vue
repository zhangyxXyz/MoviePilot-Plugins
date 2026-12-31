<script setup>
import { dateTime, markerLabel, personalLabel } from './utils'
defineProps({ entry: Object, title: String })
</script>

<template>
<div class="evidence">
  <strong>{{ title }}</strong>
  <p v-if="entry.detail_reason || entry.detail_checked_at || typeof entry.marker === 'boolean'">
    详情页 · {{ markerLabel(entry.marker) }}
    <span v-if="entry.detail_reason"> · {{ entry.detail_reason }}</span>
    <span v-if="entry.detail_checked_at"> · {{ dateTime(entry.detail_checked_at) }}</span>
  </p>
  <p v-if="entry.error" class="text-error">{{ entry.error }}</p>
  <p v-if="entry.exempt">按下载器配置免考</p>
  <p v-if="entry.online || entry.mode !== 'local' && !entry.exempt">个人记录 · {{ personalLabel(entry) }}
    <span v-if="entry.checked_at"> · {{ dateTime(entry.checked_at) }}</span>
    <span v-if="entry.deadline"> · 截止 {{ dateTime(entry.deadline) }}</span>
    <span v-if="entry.remaining"> · 还需做种 {{ entry.remaining }}</span>
  </p>
  <p v-if="!entry.exempt">本地估算 · {{ entry.local_met ? '已达标' : '未达标' }} · 站规估算{{ entry.rule_estimate ? '达标' : '未达标或未设置' }}</p>
</div>
</template>

<style scoped>
.evidence{display:grid;gap:4px;border-inline-start:2px solid rgba(var(--v-theme-primary),.48);padding-inline-start:10px;overflow-wrap:anywhere;line-height:1.6;margin-block:12px}
.evidence p{margin:0;font-size:inherit}
</style>
