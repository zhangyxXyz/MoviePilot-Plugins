<script setup>
defineProps({ sections: { type: Array, required: true } })

// 数值与单位一起换行。站点配置和任务信息仅用 Vue 文本插值渲染。
const parts = line => line.split(/(\d+(?:\.\d+)? (?:GiB|KiB\/s|小时))/g)
</script>

<template>
  <dl class="policy-rules">
    <div v-for="section in sections" :key="section.title" class="policy-rules__row">
      <dt>{{ section.title }}</dt>
      <dd>
        <div v-for="line in section.lines" :key="line">
          <template v-for="(part, i) in parts(line)" :key="i">
            <strong v-if="i % 2">{{ part }}</strong><template v-else>{{ part }}</template>
          </template>
        </div>
      </dd>
    </div>
  </dl>
</template>

<style scoped>
.policy-rules {
  container-type: inline-size;
  margin: 0;
  font-size: .875rem;
  line-height: 1.55;
  text-align: start;
  white-space: normal;
  text-wrap: pretty;
  overflow-wrap: anywhere;
  color: rgb(var(--v-theme-on-surface));
}
.policy-rules__row {
  display: grid;
  grid-template-columns: 5.5em minmax(0, 1fr);
  gap: 0 12px;
  padding-block: 8px;
}
.policy-rules__row + .policy-rules__row {
  border-block-start: 1px solid rgba(var(--v-theme-on-surface), .12);
}
.policy-rules__row:first-child { padding-block-start: 0; }
.policy-rules__row:last-child { padding-block-end: 0; }
.policy-rules dt, .policy-rules strong { font-weight: 700; }
.policy-rules dd {
  margin: 0;
  color: rgba(var(--v-theme-on-surface), .82);
}
.policy-rules strong {
  color: rgb(var(--v-theme-on-surface));
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
@container (max-width: 380px) {
  .policy-rules__row { grid-template-columns: minmax(0, 1fr); gap: 3px; }
}
</style>
