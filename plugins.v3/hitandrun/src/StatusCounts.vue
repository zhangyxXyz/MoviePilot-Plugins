<script setup>
import { siteBuckets } from './utils'
defineProps({counts:Object,busy:Boolean})
defineEmits(['show'])
</script>
<template>
<section class="policy-card">
  <div class="section-heading">
    <h4>最近扫描</h4>
    <VBtn variant="text" color="primary" size="small" :disabled="busy" @click="$emit('show','')">全部记录</VBtn>
  </div>
  <div class="counts">
    <button v-for="(bucket,key) in siteBuckets" :key="key" type="button"
      :aria-label="bucket.title+' '+(counts[key]||0)" :disabled="busy||!counts[key]" @click="$emit('show',key)">
      <span>{{bucket.title}}</span>
      <strong :class="counts[key]?'text-'+(bucket.color||'primary'):''">{{counts[key]||0}}</strong>
    </button>
  </div>
</section>
</template>
<style scoped>
.counts{display:flex;flex-wrap:wrap;gap:8px}
.counts button{flex:1 1 88px;display:flex;flex-direction:column;align-items:flex-start;padding:10px 12px;gap:4px;background:rgba(var(--v-theme-on-surface),.04);border-radius:var(--app-surface-radius,10px);border:1px solid transparent}
.counts button:enabled:hover{border-color:rgba(var(--v-theme-primary),.5);background:rgba(var(--v-theme-primary),.06)}
.counts span{font-size:12px;opacity:.78}
.counts strong{font-size:20px;font-weight:600;line-height:1.2;font-variant-numeric:tabular-nums}
.counts button:disabled strong{opacity:.5}
</style>
