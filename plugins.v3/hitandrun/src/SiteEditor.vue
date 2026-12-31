<script setup>
import {computed} from 'vue'
import {detailRange,stallLimit,stallSummary} from './utils'
import QueryFields from './QueryFields.vue'
import TagInput from './TagInput.vue'
const props=defineProps({modelValue:Object, defaults:Object, sites:Array, fixed:Boolean, modes:Array, detection:Array, basis:Array, tested:Boolean, detailAdapters:Array})
const emit=defineEmits(['update:modelValue'])
const draft=computed({get:()=>props.modelValue,set:value=>emit('update:modelValue',value)})
const matches=[{title:'满足任一启用指标',value:'any'},{title:'满足全部启用指标',value:'all'}]
const triggers=[{title:'触发点不明',value:'unknown'},{title:'下载完成',value:'completed'},{title:'添加任务',value:'added'}]
const adapterLabels={carpt:'CARPT · 个人 H&R',audiences:'观众 · 下载考核'}
const adapters=computed(()=>[...new Set([...Object.keys(adapterLabels),...(props.detailAdapters||[])])].map(value=>({
  title:adapterLabels[value]||value,value,
})))
const isDetail=computed(()=>draft.value.detection==='detail')
const detailSupport=computed(()=>adapters.value.filter(a=>props.detailAdapters?.includes(a.value)).map(a=>a.title.split(' · ')[0]).join('、'))
const validAccount=value=>(!value&&!isDetail.value&&draft.value.mode==='local')||/^[1-9][0-9]{0,19}$/.test(value)||'请填本人账号的数字 ID'
function validMode(value) {
  if (value==='local') return !isDetail.value || '详情优先须选择站点优先或只信站点'
  return props.tested || '先用下载事件标记和仅本地保存，再回站点卡片测试连接'
}
</script>
<template>
<VSelect class="wide" v-model="draft.site_id" :items="sites" label="已保存的站点" :rules="[v=>!!v||'请选择站点']" :disabled="fixed"/>
<slot/>
<h4 class="wide">识别规则</h4>
<VSelect class="wide" v-model="draft.detection" :items="detection" label="识别方式"/>
<template v-if="isDetail">
  <VAlert class="wide" type="info" variant="tonal">
    种子详情用于识别 H&amp;R 标记，是否考察中或已通过以本人记录为准。详情页缺失、登录失效或识别不明时继续保护。
    <span v-if="detailSupport">当前支持{{detailSupport}}。</span>
  </VAlert>
  <VTextField v-model.number="draft.detail_ttl_hours" label="详情缓存（小时）" type="number" min="1" max="720" :rules="[v=>detailRange(v,1,720)]" hint="缓存标记，不延长个人考核结论的有效期" persistent-hint/>
  <VTextField v-model.number="draft.detail_batch" label="每轮详情上限（条）" type="number" min="1" max="10" :rules="[v=>detailRange(v,1,10)]" hint="与个人核验共用请求间隔和失败等待设置" persistent-hint/>
</template>
<VCombobox class="wide" v-model="draft.tracker_hosts" label="额外 Tracker 域名" multiple chips closable-chips hint="只填域名，不要粘贴含密钥的网址" persistent-hint/>
<TagInput class="wide" :model-value="(draft.extra_tags||[]).join(',')" @update:model-value="draft.extra_tags=$event.split(',').filter(Boolean)" label="本站额外保护标签" hint="只触发保护，不能证明站点要求考核。来源标签始终保留" persistent-hint/>
<h4 class="wide">个人核验</h4>
<VSelect v-model="draft.adapter" :items="adapters" label="站点个人考核页" clearable
  :rules="[v=>!isDetail||detailAdapters?.includes(v)||'该站点暂不支持详情识别，请更换识别方式']"/>
<VTextField v-model="draft.account_id" label="本站个人账号 ID" :rules="[validAccount]" hint="仅数字，沿用 MoviePilot 保存的登录凭据" persistent-hint/>
<VSelect class="wide" v-model="draft.mode" :items="modes" label="核验方式"
  :rules="[validMode]"/>
<VAlert class="wide" type="info" variant="tonal">
  <template v-if="!tested">
    首次绑定先选「读取下载事件标记」和「仅本地」，填写账号并保存。回站点卡片测试连接，完成后再选择在线核验。
  </template>
  <template v-if="isDetail">个人记录读取完整但为空时，可以启用详情优先。空表不能证明免考。</template>
  <template v-else>常规在线核验需要本人考核样本。只有支持详情优先的站点可在空表验证后启用详情策略。</template>
</VAlert>
<VSwitch v-if="draft.adapter==='carpt' && ['prefer','only'].includes(draft.mode) && draft.detection==='all'"
  class="wide" v-model="draft.zero_reseed" color="primary" inset label="放行未触发考核的 IYUU 零下载辅种"
  hint="只核对已绑定站内种子编号的完整辅种。个人记录必须有效且无该种考核，读取失败时保留保护。需开启自有标签更新。" persistent-hint/>
<h4 class="wide">站点考核条件</h4>
<VSelect v-model="draft.trigger" :items="triggers" label="开始考核的时间"/>
<VTextField type="number" :model-value="draft.deadline_hours" @update:model-value="draft.deadline_hours=$event?Number($event):null" min="1" clearable label="考核期限（小时）" hint="不清楚时留空" persistent-hint/>
<VTextField v-model.number="draft.rule_seed_hours" type="number" min="0" label="站规做种时长（小时）"/>
<VTextField v-model.number="draft.rule_ratio" type="number" min="0" label="站规分享指标"/>
<VSelect v-model="draft.rule_ratio_basis" :items="basis" label="站规分享指标口径"/>
<VSelect v-model="draft.rule_match" :items="matches" label="站规条件组合"/>
<h4 class="wide">站点默认条件</h4>
<p v-if="draft.mode!=='only'" class="wide text-caption">适用于未免考的任务。按下载器配置免考的单站任务可跳过这些条件。</p>
<p v-if="draft.mode==='only'" class="wide text-caption">只信站点时，下列条件仅供估算，不会用本地时长或分享率解除保护。</p>
<VTextField v-model.number="draft.seed_hours" type="number" min="0" label="累计做种目标（小时）" hint="含余量，0 关闭" persistent-hint/>
<VTextField v-model.number="draft.ratio" type="number" min="0" label="分享指标目标" :rules="[()=>draft.ratio>0||draft.seed_hours>0||'至少启用一项']" hint="0 关闭" persistent-hint/>
<VSelect v-model="draft.ratio_basis" :items="basis" label="本地分享指标口径"/>
<VSelect v-model="draft.local_match" :items="matches" label="本地条件组合"/>
<VSwitch class="wide" v-model="draft.require_complete" label="本地达标要求下载完成" color="primary" inset hint="未完成的任务始终不能转移。站点的明确限制优先于本地估算" persistent-hint/>
<h4 class="wide">查询限频与权限</h4>
<QueryFields v-model:draft="draft" :defaults="defaults"/>
<VTextField v-if="!isDetail" class="wide" v-model.number="draft.stall_reclaim_mib" label="刷流停滞回收上限（MiB）"
  type="number" min="0" max="1024" step="1" :rules="[()=>stallLimit(draft.stall_reclaim_mib)]"
  hint="0 关闭。开启后只允许重试耗尽的刷流任务越过全局 H&R 标签保护，站点单独排除的标签和最低保留期仍生效。" persistent-hint/>
<p v-if="isDetail||draft.stall_reclaim_mib>0" class="wide text-caption">{{isDetail?'刷流停滞回收 · ':''}}{{stallSummary(draft,defaults)}}</p>
</template>
