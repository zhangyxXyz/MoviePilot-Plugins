<script setup>
import { computed, ref } from 'vue'
import {dateTime,detailDefaults} from './utils'
import Evidence from './Evidence.vue'
const props=defineProps({rule:Object,check:Object,downloaders:Array,busy:Boolean,answer:Object})
const emit=defineEmits(['verify'])
const downloader=ref(null),hash=ref(''),tid=ref('')
const online=computed(()=>props.rule.mode!=='local')
const bound=computed(()=>!!(props.rule.adapter&&props.rule.account_id))
const detailActive=computed(()=>props.rule.detection==='detail')
const emptyCheck=computed(()=>props.check?.completed_round&&!props.check?.login&&!props.check?.error&&!props.check?.tested)
const valid=computed(()=>downloader.value&&/^(?:[a-f\d]{40}|[a-f\d]{64})$/i.test(hash.value))
</script>
<template>
<section v-if="bound" class="policy-card">
<div class="section-heading">
  <h4>{{online?'个人记录':'启用在线核验前'}}</h4>
  <VBtn :disabled="busy" color="primary" variant="tonal" size="small" @click="emit('verify',{})">测试连接</VBtn>
</div>
<template v-if="online">
<p>本人账号 {{rule.account_id||'未绑定'}}</p>
<p>最近成功读取 {{dateTime(check?.success_at)}} · 下次允许请求 {{dateTime(check?.next_at)}}</p>
</template>
<p v-if="bound" class="muted">{{check?.tested?'本人考核样本已验证':emptyCheck?'已读完本人记录，暂无可核验样本':'尚未完成本人记录测试'}} · 已核对 {{check?.categories?.length||0}} / 4 个分类</p>
<template v-if="detailActive">
  <p>详情优先 · 每轮最多 {{rule.detail_batch??detailDefaults.detail_batch}} 条 · 缓存 {{rule.detail_ttl_hours??detailDefaults.detail_ttl_hours}} 小时</p>
  <p class="muted">详情缓存 {{check?.detail_count??0}} 条 · 下次允许请求 {{dateTime(check?.detail_next_at)}}</p>
  <p class="muted">详情页用来识别种子标记。个人记录决定是否考察中或已达标。列表为空不代表免考。</p>
  <VAlert v-if="check?.detail_error" type="warning" variant="tonal" class="my-3">{{check.detail_error}}</VAlert>
</template>
<VAlert v-if="bound&&check?.error" type="warning" variant="tonal" class="my-3">{{check.error}}</VAlert>
<p v-if="bound" class="muted">{{online?'测试连接只读个人记录。核验一颗会按当前策略检查，不改标签。':'可先测试连接，再编辑站点规则开启在线核验。'}}</p>
</section>
<section v-if="online&&bound" class="policy-card">
<p v-if="rule.adapter==='carpt' && ['prefer','only'].includes(rule.mode) && rule.detection==='all'" class="muted">
  IYUU 零下载辅种 · {{ rule.zero_reseed ? '个人记录确认无考核后放行' : '沿用站点规则' }}
</p>
<h4>核验一颗</h4>
<div class="verify-fields">
<VSelect v-model="downloader" label="已启用下载器" hide-details :items="downloaders"/>
<VTextField v-model.trim="hash" label="完整 Hash" hide-details clearable/>
<VBtn variant="tonal" color="primary" :loading="busy" :disabled="!valid" @click="emit('verify',{downloader,hash})">只读核验</VBtn>
</div>
<details v-if="rule.adapter==='carpt' && rule.mode==='prefer' && rule.detection==='all'" class="mt-3">
<summary>补核历史零下载辅种</summary>
<p class="muted">只处理有 IYUU 记录的任务。填写上方下载器和完整哈希，再输入本站种子编号。将核对详情、本人做种量及考核记录。保存的证据可用于下一次回收核验，不会直接删除任务。</p>
<div class="d-flex flex-wrap align-center ga-2 mt-2">
<VTextField v-model.trim="tid" label="本站种子编号" inputmode="numeric" hide-details />
<VBtn :disabled="!valid || !/^[1-9][0-9]{0,18}$/.test(tid)" :loading="busy" variant="tonal" color="primary"
  @click="emit('verify',{downloader,selections:{[hash.toLowerCase()]:tid}})">核对并保存</VBtn>
</div>
</details>
<template v-if="answer?.plan">
<p>{{answer.name}}<span v-if="answer.plan.reason"> · {{answer.plan.reason}}</span></p>
<Evidence v-for="d in answer.plan.details" :key="d.site_id" :entry="d" :title="'站点 '+d.site_id"/>
<p>现有标签 {{answer.tags?.join('、')||'无'}} · 预计增加 {{answer.plan.would_add?.join('、')||'无'}} · 预计移除 {{answer.plan.would_remove?.join('、')||'无'}}</p>
</template>
</section>
</template>
<style scoped>
.verify-fields{display:grid;gap:12px;grid-template-columns:minmax(150px,1fr) minmax(170px,2fr) auto;align-items:center;margin-top:16px}
.verify-fields :deep(.v-input){min-width:0}
p{font-size:13px;line-height:1.65;margin-top:10px}.muted{opacity:.75}
@container hr (max-width:940px){.verify-fields{grid-template-columns:minmax(0,1fr)}}
</style>
