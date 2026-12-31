<script setup>
import {computed,ref,onMounted,watch} from 'vue'
import TagInput from './TagInput.vue'
import QueryFields from './QueryFields.vue'
import SiteEditor from './SiteEditor.vue'
import StatusCounts from './StatusCounts.vue'
import SitePanel from './SitePanel.vue'
import Evidence from './Evidence.vue'
import {unwrap,errorText,dateTime,detailDefaults,stallSummary,hasAccountCheck,markerLabel,personalLabel,siteBuckets,recordBucket,exemptSites,hasExemption,activeSiteTasks,setExemptSites,updateSiteTasks} from './utils'
const props=defineProps({api:Object,pluginId:{type:String,default:'HitAndRun'}})
const emit=defineEmits(['action'])
const data=ref(null),busy=ref(false),error=ref(''),info=ref(''),mode=ref('tasks'),selected=ref(''),tab=ref('policy'),recordTab=ref('runs'),search=ref('')
const editor=ref(false),editKind=ref('tasks'),edit=ref({}),form=ref(null),removeOpen=ref(false),dragged=ref('')
const clone=x=>JSON.parse(JSON.stringify(x)),base=()=>`plugin/${props.pluginId}`
const items=computed(()=>data.value?.config[mode.value]||[])
const keyOf=x=>String(mode.value==='tasks'?x.id:x.site_id)
const current=computed(()=>items.value.find(x=>keyOf(x)===selected.value))
const siteName=id=>data.value?.options.sites.find(s=>s.value===id)?.title||`站点 ${id}`
const title=x=>mode.value==='tasks'?x.name:siteName(x.site_id)
const detectionItems=[{title:'种子详情优先',value:'detail'},{title:'读取下载事件标记，未知则保护',value:'marked'},{title:'本站全部按 H&R',value:'all'},{title:'普通任务不主动识别，额外标签仍生效',value:'none'}]
const answer=ref(null),bucket=ref('')
const modes=[{title:'仅本地',value:'local'},{title:'站点优先，本地兜底',value:'prefer'},{title:'只信站点',value:'only'}]
const modeName=rule=>modes.find(m=>m.value===rule.mode)?.title||'仅本地'
const tested=computed(()=>hasAccountCheck(edit.value,
  data.value?.config.sites.find(r=>r.site_id===edit.value.site_id),
  data.value?.checks?.[edit.value.site_id]))
const affected=computed(()=>data.value?.config.sites.filter(rule=>Object.keys(edit.value).some(key=>
  (rule[key]==null)&&edit.value[key]!==data.value.config.defaults[key])).map(rule=>siteName(rule.site_id)).join('、')||'无')
const basisItems=[{title:'下载器分享率',value:'client'},{title:'上传量／完整种子体积',value:'full_size'}]
const detectionName=v=>detectionItems.find(x=>x.value===v)?.title||v
const targets=s=>[s.seed_hours>0?`做种 ≥ ${s.seed_hours} 小时`:'',s.ratio>0?`${s.ratio_basis==='full_size'?'上传量／完整体积':'分享率'} ≥ ${s.ratio}`:''].filter(Boolean).join(s.local_match==='all'?' 且 ':' 或 ')
function searchable(row) {
  return [row.name,row.hash,row.downloader,stateName(row),row.error,row.reason,...(row.tags||[]),...(row.details||[]).flatMap(d=>
    [d.reason,d.error,d.detail_reason,personalLabel(d),d.detail_checked_at||d.detail_reason?markerLabel(d.marker):''])].join(' ').toLowerCase()
}
const scopedRecords=computed(()=>{
  const item=current.value
  if(!item) return []
  const site=mode.value==='sites'?item.site_id:null
  return (data.value?.records||[]).filter(r=>site==null?r.downloader===item.downloader:r.site_ids?.includes(site))
    .map(r=>({...r,bucket:recordBucket(r,site)}))
})
const counts=computed(()=>{
  const result={}
  for(const r of scopedRecords.value) if(r.bucket) result[r.bucket]=(result[r.bucket]||0)+1
  return result
})
const records=computed(()=>scopedRecords.value.filter(r=>(!bucket.value||r.bucket===bucket.value)&&
  (!search.value||searchable(r).includes(search.value.toLowerCase()))).sort((a,b)=>(b.checked_at||0)-(a.checked_at||0)))
function showRecords(key){
  bucket.value=key
  search.value=''
  recordTab.value='seeds'
  tab.value='records'
}
const runs=computed(()=>(data.value?.runs||[]).flatMap(run=>(run.tasks||[]).filter(t=>current.value&&(mode.value==='tasks'?t.task_id===current.value.id:t.details?.some(d=>d.site_ids?.includes(current.value.site_id)))).map(t=>({...t,started_at:run.started_at,finished_at:run.finished_at,details:mode.value==='sites'?t.details.filter(d=>d.site_ids?.includes(current.value.site_id)):t.details}))))
function stateName(r){
  if(r.absent)return '已不在下载器'
  if(r.error)return '更新失败'
  if(r.bucket==='exempt')return r.details?.some(d=>d.exempt)?'配置免考':'站点免考'
  if(r.bucket==='failed')return r.details?.some(d=>d.online==='failed'&&(mode.value==='tasks'||d.site_id===current.value.site_id))?'考核未达标':'核验失败'
  if(r.bucket==='verify'&&r.state==='protected')return '待核验 · 保护中'
  return siteBuckets[r.bucket]?.title||({protected:'保护中',unknown:'待核验',released:'已解除',clear:'未触发保护'})[r.state]||'待检查'
}
const protectedCount=computed(()=>records.value.filter(r=>r.owned?.length).length)
const availableSites=computed(()=>(data.value?.options.sites||[]).filter(s=>s.value===edit.value.site_id||!data.value.config.sites.some(r=>r.site_id===s.value)))
const effectiveSites=computed(()=>(data.value?.config.sites||[]).filter(s=>current.value?.site_ids==null||current.value.site_ids.includes(s.site_id)))
const scopeItems=computed(()=>(data.value?.options.sites||[]))
const exemptItems=computed(()=>exemptSites(scopeItems.value,data.value?.config.sites||[],edit.value.site_ids))
const taskList=computed(()=>data.value?.config.tasks||[])
const siteTasks=computed(()=>activeSiteTasks(taskList.value,current.value?.site_id))
const inactiveFor=id=>taskList.value.filter(t=>!t.enabled&&hasExemption(t,id)).map(t=>t.downloader)
const exemptionsFor=id=>activeSiteTasks(taskList.value,id).filter(t=>hasExemption(t,id))
const taskScope=t=>t.site_ids==null?'全部站点':t.site_ids.length+' 个站点'
const siteRelease=s=>s.mode==='only'?'只信个人记录':targets(s)
const localTitle=s=>s.mode==='only'?'仅参考':'未免考时'
const canWrite=s=>s.apply_tags??data.value.config.defaults.apply_tags
const siteDraftIds=ref([])
const draftTasks=computed(()=>activeSiteTasks(taskList.value,edit.value.site_id))
const draftOptions=computed(()=>draftTasks.value.map(t=>({title:t.downloader,value:t.id})))
const reclaimNames=computed(()=>draftTasks.value.filter(t=>t.reclaim_exempt&&siteDraftIds.value.includes(t.id)).map(t=>t.downloader))
function resetSiteDraft(siteId){
  siteDraftIds.value=exemptionsFor(siteId).map(t=>t.id)
}
watch(()=>edit.value.site_id, id=>{
  if(editKind.value==='sites') resetSiteDraft(id)
})
function updateScope(ids){
  edit.value.site_ids=ids
  setExemptSites(edit.value,edit.value.exempt_site_ids)
}
function updateDownloader(name){
  if(name!==edit.value.downloader)setExemptSites(edit.value,[])
  edit.value.downloader=name
}
const required=v=>!!String(v??'').trim()||'请填写此项'
async function load(){
  error.value=''
  try{
    data.value=unwrap(await props.api.get(base()+'/status'))
    if(!current.value)selected.value=items.value.length?keyOf(items.value[0]):''
  }catch(e){error.value=errorText(e)}
}
function select(item){
  info.value=''
  bucket.value=''
  answer.value=null
  selected.value=keyOf(item)
  tab.value='policy'
  search.value=''
}
function switchMode(value, item){
  mode.value=value
  select(item||items.value[0]||{})
  if(!items.value.length)selected.value=''
}
function openEditor(kind,value){
  editKind.value=kind
  error.value=''
  info.value=''
  const initial={
    tasks:()=>({id:crypto.randomUUID(),name:'标签扫描',enabled:true,downloader:'',cron:'7,22,37,52 * * * *',extra_tags:[],fallback_hours:168,remove_extra_tags:false,site_ids:null}),
    sites:()=>({site_id:null,detection:'marked',tracker_hosts:[],seed_hours:168,ratio:0,ratio_basis:'client',mode:'local',adapter:null,account_id:'',extra_tags:[],trigger:'unknown',deadline_hours:null,rule_seed_hours:0,rule_ratio:0,rule_match:'any',rule_ratio_basis:'client',local_match:'any',require_complete:true,apply_tags:false,allow_pause:false}),
    labels:()=>({confirmed_tag:data.value.config.confirmed_tag,pending_tag:data.value.config.pending_tag})
  }
  edit.value=clone(value||initial[kind]())
  if(kind==='sites'){
    edit.value={...detailDefaults,stall_reclaim_mib:0,...edit.value}
    resetSiteDraft(edit.value.site_id)
  }
  if(kind==='tasks'){
    edit.value.reclaim_exempt??=false
    setExemptSites(edit.value,edit.value.exempt_site_ids||[])
  }
  editor.value=true
}
async function persist(config){
  busy.value=true
  error.value=''
  try{
    unwrap(await props.api.post(base()+'/settings',config))
    emit('action')
    await load()
    return !error.value
  }catch(e){error.value=errorText(e);return false}
  finally{busy.value=false}
}
async function save(){
  if(busy.value||!(await form.value?.validate())?.valid)return
  const cfg=clone(data.value.config),kind=editKind.value
  if(kind==='labels')Object.assign(cfg,edit.value)
  else if(kind==='defaults')cfg.defaults=clone(edit.value)
  else{
    const field=kind==='tasks'?'id':'site_id'
    const index=cfg[kind].findIndex(x=>x[field]===edit.value[field])
    if(index<0)cfg[kind].push(clone(edit.value))
    else cfg[kind][index]=clone(edit.value)
    if(kind==='sites') updateSiteTasks(cfg.tasks,edit.value.site_id,siteDraftIds.value)
  }
  if(await persist(cfg)){
    editor.value=false
    if(kind==='tasks'||kind==='sites')switchMode(kind,edit.value)
    info.value='已保存'
  }
}
async function remove(){
  const cfg=clone(data.value.config)
  if(mode.value==='sites'){
    for(const task of cfg.tasks)
      if(task.exempt_site_ids)setExemptSites(task,task.exempt_site_ids.filter(id=>id!==current.value.site_id))
  }
  cfg[mode.value]=cfg[mode.value].filter(x=>keyOf(x)!==selected.value)
  if(await persist(cfg)){
    removeOpen.value=false
    bucket.value=''
    info.value='已移除配置，已有保护标签保留'
  }
}
async function reorder(from,to){if(busy.value||from===to)return;const cfg=clone(data.value.config),list=cfg[mode.value],a=list.findIndex(x=>keyOf(x)===from),b=list.findIndex(x=>keyOf(x)===to);if(a<0||b<0)return;list.splice(b,0,list.splice(a,1)[0]);await persist(cfg)}
function move(index,delta){const other=items.value[index+delta];if(other)reorder(keyOf(items.value[index]),keyOf(other))}
async function scan(){busy.value=true;error.value='';try{unwrap(await props.api.post(`${base()}/scan`,{task_id:current.value.id}));info.value='已排队预览。不会改标签，稍后刷新查看结果';tab.value='records';recordTab.value='runs'}catch(e){error.value=errorText(e)}finally{busy.value=false}}
async function verify(payload) {
  busy.value=true;error.value='';info.value='';answer.value=null
  const site_id=current.value.site_id
  try{
    const result=unwrap(await props.api.post(base()+(payload.selections?'/reseeds':'/verify'),{site_id,...payload},{timeout:120000}))
    answer.value={...result,site_id}
    if(result.check?.error||result.check?.detail_error) error.value=result.check.error||result.check.detail_error
    else info.value=result.message
    await load()
  }catch(e){error.value=errorText(e)}finally{busy.value=false}
}
onMounted(load)
</script>
<template>
<div class="hr-workbench">
<header class="toolbar">
  <h2>H&amp;R 助手</h2>
  <div class="actions">
    <VBtn icon="mdi-refresh" variant="text" aria-label="刷新" :disabled="busy" @click="load"/>
    <VBtn variant="tonal" :disabled="!data||busy" @click="openEditor('defaults',data.config.defaults)">通用默认值</VBtn>
    <VBtn variant="tonal" :disabled="!data||busy" @click="openEditor('labels')">保护标签</VBtn>
  </div>
</header>
<VAlert v-if="error&&!editor" type="error" class="mb-4" closable @click:close="error=''">{{error}}</VAlert>
<VAlert v-if="info" type="success" variant="tonal" class="mb-4" closable @click:close="info=''">{{info}}</VAlert>
<div v-if="data" class="hr-layout">
  <aside class="task-rail">
    <VBtnToggle :model-value="mode" @update:model-value="v=>switchMode(v)" mandatory divided variant="outlined" color="primary" class="view-toggle">
      <VBtn value="tasks">下载器任务</VBtn>
      <VBtn value="sites">站点规则</VBtn>
    </VBtnToggle>
    <VSelect v-if="items.length" class="mobile-select" :model-value="selected" :items="items.map(t=>({title:title(t),value:keyOf(t)}))"
      :label="mode==='sites'?'当前站点':'当前任务'" hide-details density="compact"
      @update:model-value="select(items.find(t=>keyOf(t)===$event))"/>
    <div v-for="(item,index) in items" :key="keyOf(item)" class="task-card"
      :class="{active:keyOf(item)===selected}" role="button" tabindex="0" :aria-pressed="keyOf(item)===selected"
      :draggable="!busy" @click="select(item)" @keydown.enter.self="select(item)" @keydown.space.self.prevent="select(item)"
      @dragstart="dragged=keyOf(item)" @dragover.prevent @drop.prevent="reorder(dragged,keyOf(item));dragged=''">
      <div class="task-heading">
        <strong>{{title(item)}}</strong>
        <VChip v-if="mode==='tasks'" size="small" :color="item.enabled?'success':'default'">{{item.enabled?'启用':'停用'}}</VChip>
        <VChip v-else size="small" :color="canWrite(item)?'primary':'default'">{{canWrite(item)?'更新标签':'只预览'}}</VChip>
      </div>
      <template v-if="mode==='tasks'">
        <p v-if="item.downloader!==item.name" class="muted">{{item.downloader}}</p>
        <div class="rail-row"><span>检查范围</span><span>{{taskScope(item)}}</span></div>
        <div class="rail-row"><span>配置免考</span><span :class="{'text-primary':item.exempt_site_ids?.length}">{{item.exempt_site_ids?.map(siteName).join('、')||'无'}}</span></div>
      </template>
      <template v-else>
        <p class="muted">{{modeName(item)}}</p>
        <div class="rail-row"><span>{{localTitle(item)}}</span><span>{{siteRelease(item)}}</span></div>
        <div class="rail-row"><span>配置免考</span><span :class="{'text-primary':exemptionsFor(item.site_id).length}">{{exemptionsFor(item.site_id).length}} 个下载器</span></div>
      </template>
      <div class="card-bottom">
        <VIcon icon="mdi-drag-vertical" size="18" class="muted"/>
        <VSpacer/>
        <VBtn icon="mdi-arrow-up" size="x-small" variant="text" aria-label="上移任务" :disabled="busy||index===0" @click.stop="move(index,-1)"/>
        <VBtn icon="mdi-arrow-down" size="x-small" variant="text" aria-label="下移任务" :disabled="busy||index===items.length-1" @click.stop="move(index,1)"/>
        <VBtn icon="mdi-pencil" size="x-small" variant="text" aria-label="编辑卡片" :disabled="busy" @click.stop="openEditor(mode,item)"/>
      </div>
    </div>
    <VBtn block variant="tonal" color="primary" prepend-icon="mdi-plus" :disabled="busy" @click="openEditor(mode)">{{mode==='tasks'?'新建任务':'新增站点规则'}}</VBtn>
  </aside>
  <main class="workspace">
    <template v-if="current">
      <div class="detail-heading">
        <div>
          <h3>{{title(current)}}</h3>
          <p class="muted" v-if="mode==='tasks'">{{current.downloader}} · {{current.enabled?'已启用':'已停用'}}</p>
          <p v-else class="muted">{{modeName(current)}} · {{canWrite(current)?'更新自有标签并共享结论':'仅供预览，不写标签'}}</p>
        </div>
        <div class="actions">
          <VBtn v-if="mode==='tasks'" variant="tonal" :loading="busy" :disabled="!current.enabled" @click="scan">立即预览</VBtn>
          <VBtn color="primary" prepend-icon="mdi-pencil" aria-label="编辑当前策略" :disabled="busy" @click="openEditor(mode,current)">编辑{{mode==='tasks'?'任务':'规则'}}</VBtn>
          <VBtn icon="mdi-delete-outline" variant="text" aria-label="移除当前配置" :disabled="busy" @click="removeOpen=true"/>
        </div>
      </div>
      <VTabs v-model="tab" color="primary" class="mb-4"><VTab value="policy">策略</VTab><VTab value="records">执行记录</VTab></VTabs>
      <div v-if="tab==='policy'" class="policy-body">
        <template v-if="mode==='tasks'">
          <section class="policy-card">
            <div class="section-heading">
              <h4>生效站点</h4>
              <VBtn variant="text" color="primary" size="small" @click="switchMode('sites')">管理站点规则</VBtn>
            </div>
            <p class="muted">{{current.site_ids==null?'覆盖全部站点，含后续新增站点。':'仅覆盖所选站点，未选中时保留现有标签。'}}多个站点共用的种子须分别核验。</p>
            <div v-if="current.site_ids!=null" class="tag-line">
              <VChip v-for="id in current.site_ids" :key="id" size="small">{{siteName(id)}}</VChip>
              <span v-if="!current.site_ids.length">未选择站点，本任务不处理种子。</span>
            </div>
            <div class="site-grid" v-if="effectiveSites.length">
              <button v-for="site in effectiveSites" :key="site.site_id" class="site-summary" @click="switchMode('sites',site)">
                <span class="site-heading"><strong>{{siteName(site.site_id)}}</strong><VIcon icon="mdi-chevron-right" size="18"/></span>
                <template v-if="hasExemption(current,site.site_id)">
                  <span class="text-primary">此下载器已配置免考</span>
                  <span class="muted">{{!current.enabled?'任务停用中':!canWrite(site)?'仅预览':current.reclaim_exempt?'可用于回收考核':'不用于回收考核'}}</span>
                </template>
                <template v-else>
                  <span>{{modeName(site)}}</span>
                  <span class="muted">{{siteRelease(site)}}</span>
                </template>
              </button>
            </div>
            <p v-if="current.exempt_site_ids?.length" class="muted">配置免考仅对归属明确的单站任务生效。已知个人限制和手工保护优先。回收还须通过清理插件的独立检查。</p>
          </section>
          <StatusCounts :counts="counts" :busy="busy" @show="showRecords"/>
          <section class="policy-card">
            <h4>扫描与保护</h4>
            <dl class="facts">
              <dt>扫描周期</dt><dd>{{current.cron}}</dd>
              <dt>未知站点参考</dt><dd>{{current.fallback_hours}} 小时</dd>
              <dt>考核保护</dt><dd>{{data.config.confirmed_tag}}</dd>
              <dt>待核验</dt><dd>{{data.config.pending_tag}}</dd>
              <dt>额外保护标签</dt><dd>{{current.extra_tags.join('、')||'无'}}</dd>
            </dl>
            <p class="muted">额外标签触发保护，不能证明存在考核。助手只移除自己添加的标签。停用后保留已有标签。</p>
          </section>
        </template>
        <template v-else>
          <section class="policy-card">
            <div class="section-heading">
              <h4>下载器免考</h4>
              <VBtn size="small" color="primary" variant="text" :disabled="busy" @click="openEditor('sites',current)">设置免考</VBtn>
            </div>
            <div class="policy-links">
              <button v-for="t in siteTasks" :key="t.id" class="policy-row" @click="switchMode('tasks',t)">
                <strong>{{t.downloader}}</strong>
                <span :class="{'text-primary':hasExemption(t,current.site_id)}">{{hasExemption(t,current.site_id)?'配置免考':'遵循站点规则'}}</span>
                <span class="muted">{{!canWrite(current)?'只预览':hasExemption(t,current.site_id)?(t.reclaim_exempt?'可用于回收考核':'不用于回收考核'):siteRelease(current)}}</span>
                <VIcon icon="mdi-chevron-right" size="18"/>
              </button>
            </div>
            <p class="muted" v-if="!siteTasks.length">暂无已启用且覆盖本站的下载器任务。</p>
            <p v-if="inactiveFor(current.site_id).length" class="muted">已停用，保留免考配置 · {{inactiveFor(current.site_id).join('、')}}</p>
            <p v-if="exemptionsFor(current.site_id).length" class="muted">配置免考由你指定，不代表站点确认。已知个人限制和手工保护仍有效。回收考核通过后，清理插件还会检查任务和文件。</p>
          </section>
          <StatusCounts :counts="counts" :busy="busy" @show="showRecords"/>
          <SitePanel :key="current.site_id" :rule="current" :check="data.checks?.[current.site_id]"
            :downloaders="siteTasks.map(t=>t.downloader)" :busy="busy" :answer="answer?.site_id===current.site_id?answer:null" @verify="verify"/>
          <section class="policy-card">
            <h4>站点默认规则</h4>
            <dl class="facts">
              <dt>识别方式</dt><dd>{{detectionName(current.detection)}}</dd>
              <dt>{{current.mode==='only'?'本地估算':'未免考时'}}</dt><dd>{{current.require_complete?'下载完成且 ':''}}{{targets(current)}}</dd>
              <dt>额外保护标签</dt><dd>{{current.extra_tags?.join('、')||'无'}}</dd>
              <dt>Tracker 域名</dt><dd>{{current.tracker_hosts.join('、')||'按站点域名匹配'}}</dd>
              <dt>刷流停滞回收</dt><dd>{{stallSummary(current,data.config.defaults)}}</dd>
            </dl>
            <p class="muted">{{current.mode==='only'?'仅以个人记录判断是否解除保护，本地条件只供参考。':'命中配置免考的单站任务可跳过本地条件。未免考的任务按上述条件判断。'}}</p>
          </section>
        </template>
      </div>
<div v-else class="records-card"><div class="records-toolbar"><VBtnToggle v-model="recordTab" mandatory variant="outlined" density="compact"><VBtn value="runs">扫描记录</VBtn><VBtn value="seeds">种子状态</VBtn></VBtnToggle><span class="muted small">当前范围 {{records.length}} 个种子 · {{protectedCount}} 个带自有保护标签</span></div>
<template v-if="recordTab==='runs'"><p class="muted small mb-3">{{mode==='sites'?'仅显示涉及本站标签变化的扫描':'仅显示当前下载器任务的扫描'}}，最多保留最近 100 轮</p><VExpansionPanels v-if="runs.length" variant="accordion"><VExpansionPanel v-for="(run,i) in runs" :key="`${run.started_at}-${i}`"><VExpansionPanelTitle><div class="run-heading"><span>{{dateTime(run.finished_at||run.started_at)}}</span><VChip size="small" :color="run.failed?'warning':'success'">{{run.failed?'有失败':'完成'}}</VChip><span class="muted">检查 {{run.checked}} · 更新 {{run.changed}} · 失败 {{run.failed}}</span></div></VExpansionPanelTitle><VExpansionPanelText><VAlert v-if="run.error" type="warning" variant="tonal" class="mb-3">{{run.error}}</VAlert><div v-for="detail in run.details" :key="detail.hash" class="change-row"><strong>{{detail.name}}</strong><div class="tag-line"><VChip v-for="label in detail.added" :key="'add'+label" size="small" color="primary">添加 {{label}}</VChip><VChip v-for="label in detail.removed" :key="'remove'+label" size="small" color="success">移除 {{label}}</VChip></div><p class="muted">{{detail.error||detail.reason}}</p><p v-if="detail.would_add?.length||detail.would_remove?.length">预计增加 {{detail.would_add?.join('、')||'无'}} · 预计移除 {{detail.would_remove?.join('、')||'无'}}</p></div><p v-if="!run.details?.length" class="muted">本轮无标签变化</p></VExpansionPanelText></VExpansionPanel></VExpansionPanels><div v-else class="empty">暂无扫描记录，可查看现有种子状态</div></template>
<template v-else>
<VChip v-if="bucket" class="mb-4" color="primary" closable @click:close="bucket=''">{{siteBuckets[bucket].title}} · {{counts[bucket]||0}} 条</VChip>
<VTextField v-model="search" prepend-inner-icon="mdi-magnify" label="搜索名称、Hash、下载器、状态或原因" hide-details density="compact" class="mb-4"/><VDataTable :item-value="r=>r.downloader+':'+r.hash" :mobile="null" :mobile-breakpoint="1040" :items="records" :headers="[{title:'种子',key:'name'},{title:'状态',key:'state'},{title:'做种小时',key:'seed_hours'},{title:'保护标签',key:'owned'},{title:'最近检查',key:'checked_at'}]" :items-per-page="10"><template #item.name="{item}"><div class="record-name">{{item.name}}</div><div class="muted small">{{item.downloader}}</div><div class="muted small">{{item.error||item.reason}}</div>
<details v-if="item.details?.length" class="small">
<summary>查看依据 · {{item.apply?'定时生效':'只预览'}}</summary>
<div>{{item.hash}}</div>
<Evidence v-for="d in item.details" :key="d.site_id" :entry="d" :title="siteName(d.site_id)"/>
<div>现有 {{item.tags?.join('、')||'无'}} · 预计增加 {{item.would_add?.join('、')||'无'}} · 预计移除 {{item.would_remove?.join('、')||'无'}}</div></details></template><template #item.state="{item}"><VChip size="small" :color="siteBuckets[item.bucket]?.color||(item.state==='released'?'success':'default')">{{stateName(item)}}</VChip></template><template #item.owned="{item}"><div class="tag-line"><VChip v-for="label in item.owned" :key="label" size="small">{{label}}</VChip></div></template><template #item.checked_at="{item}">{{dateTime(item.checked_at)}}</template></VDataTable></template></div>
</template><div v-else class="empty">从左侧新建{{mode==='tasks'?'下载器任务':'站点规则'}}</div></main>
</div>
<VDialog v-model="editor" max-width="860" scrollable><VCard><VToolbar color="transparent"><VToolbarTitle>{{editKind==='defaults'?'通用默认值':editKind==='labels'?'保护标签':editKind==='tasks'?'下载器任务':'站点规则'}}</VToolbarTitle><VSpacer/><VBtn icon="mdi-close" aria-label="关闭编辑器" @click="editor=false"/></VToolbar><VCardText class="editor-body"><VAlert v-if="error" type="error" class="mb-4">{{error}}</VAlert><VForm ref="form" @submit.prevent="save"><div class="form-grid">
<template v-if="editKind==='tasks'">
  <VTextField v-model="edit.name" label="任务名称" :rules="[required]"/>
  <VSelect :model-value="edit.downloader" @update:model-value="updateDownloader" :items="data?.options.downloaders" label="下载器" :rules="[required]"/>
  <VSwitch class="wide" v-model="edit.enabled" label="启用任务" hint="停用后不再扫描，也不再提供新的考核结果。保留已有标签。" persistent-hint color="primary" inset/>
  <h4 class="wide">生效范围</h4>
  <VSwitch class="wide" :model-value="edit.site_ids==null" @update:model-value="updateScope($event?null:scopeItems.map(s=>s.value))" label="全部站点" hint="包含后续新增站点。未识别的站点只预览。" persistent-hint color="primary" inset/>
  <VSelect v-if="edit.site_ids!=null" class="wide" :model-value="edit.site_ids" @update:model-value="updateScope" :items="scopeItems" label="生效站点" multiple chips closable-chips hint="取消站点时会一并取消对应免考。未选择站点时不处理任务。" persistent-hint/>
  <VSelect class="wide" :model-value="edit.exempt_site_ids" @update:model-value="setExemptSites(edit,$event)" :items="exemptItems" label="免考站点" multiple chips closable-chips
    no-data-text="请先为生效范围内的站点添加规则" persistent-hint
    hint="仅当前下载器上归属明确的单站任务可跳过本地考核。手工保护和已知个人考核限制优先。"/>
  <VSwitch class="wide" v-model="edit.reclaim_exempt" :disabled="!edit.exempt_site_ids?.length" color="primary" inset
    label="允许配置免考用于回收考核" persistent-hint hint="适用于本下载器的全部免考站点。开启后仅通过 H&R 检查，是否回收仍由清理插件判断。"/>
  <h4 class="wide">扫描与保护</h4>
  <VTextField v-model="edit.cron" label="扫描 Cron" :rules="[required]"/>
  <VTextField v-model.number="edit.fallback_hours" type="number" min="1" label="未知站点参考时长（小时）"/>
  <TagInput class="wide" :model-value="edit.extra_tags.join(',')" @update:model-value="edit.extra_tags=$event.split(',').filter(Boolean)" label="额外保护标签" hint="回车添加，逗号分隔。仅触发保护，不作为站点考核证据。" persistent-hint/>
</template>
<SiteEditor v-else-if="editKind==='sites'" v-model="edit" :sites="availableSites" :fixed="data?.config.sites.some(s=>s.site_id===edit.site_id)"
 :defaults="data?.config.defaults" :detail-adapters="data.options.detail_adapters||[]" :tested="tested" :modes="modes" :detection="detectionItems" :basis="basisItems">
  <VSelect class="wide" v-model="siteDraftIds" :items="draftOptions" :disabled="!edit.site_id||!draftOptions.length"
    label="免考下载器" multiple chips closable-chips persistent-hint
    :hint="!edit.site_id?'先选择站点。':!draftOptions.length?'暂无已启用且覆盖本站的下载器任务。':'与下载器任务中的免考站点同步。只对单站任务生效，手工保护和已知个人限制优先。'"/>
  <p v-if="inactiveFor(edit.site_id).length" class="wide text-caption">以下任务已停用，本次保留原免考配置 · {{inactiveFor(edit.site_id).join('、')}}</p>
  <VAlert v-if="reclaimNames.length" class="wide text-body-2" density="compact" variant="tonal" type="info">{{reclaimNames.join('、')}} 的免考同时用于回收考核。清理插件仍会检查任务和文件。</VAlert>
</SiteEditor>
<template v-else-if="editKind==='defaults'">
<VAlert type="info" variant="tonal" class="wide">只有跟随默认的选项会变动。当前受影响站点为 {{affected}}</VAlert>
<QueryFields v-model:draft="edit"/>
</template>
<template v-else><VTextField v-model="edit.confirmed_tag" label="考核保护标签" :rules="[required]" hide-details="auto"/><VTextField v-model="edit.pending_tag" label="无法明确识别" :rules="[required]" hide-details="auto"/><p class="wide text-caption muted">只迁移助手自己添加的标签。其他来源的标签始终保留。</p></template>
</div></VForm></VCardText><VCardActions><VSpacer/><VBtn @click="editor=false">取消</VBtn><VBtn color="primary" :loading="busy" @click="save">保存</VBtn></VCardActions></VCard></VDialog>
<VDialog v-model="removeOpen" max-width="480"><VCard title="移除配置"><VCardText>移除“{{current?title(current):''}}”的配置，已有标签保留。{{mode==='sites'?'同时移除所有下载器对本站的免考配置。失去映射的任务将不再自动解除。':''}}</VCardText><VCardActions><VSpacer/><VBtn @click="removeOpen=false">取消</VBtn><VBtn color="error" :loading="busy" @click="remove">移除</VBtn></VCardActions></VCard></VDialog>
</div></template>
<style scoped>
.hr-workbench{container:hr / inline-size;max-width:1600px;margin:auto;color:rgb(var(--v-theme-on-surface));min-width:0;overflow-wrap:anywhere;padding:clamp(8px,1.6vw,20px)}
.toolbar,.detail-heading,.hr-workbench :deep(.section-heading),.records-toolbar,.card-bottom,.task-heading,.site-heading{display:flex;align-items:center;justify-content:space-between;gap:10px}
.toolbar,.detail-heading,.hr-workbench :deep(.section-heading),.records-toolbar{flex-wrap:wrap}
.toolbar,.records-toolbar{margin-bottom:18px}
.toolbar h2{font-size:22px}
.hr-layout{display:grid;grid-template-columns:clamp(254px,25%,324px) minmax(0,1fr);gap:22px}
.workspace,.task-rail,.policy-body,.site-summary,.policy-card,.records-card{min-width:0}
.task-rail,.policy-body{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;align-content:start}
.policy-body{gap:16px}
.view-toggle{display:flex;width:100%}
.view-toggle :deep(.v-btn){flex:1;font-size:14px;padding:0 8px}
.mobile-select{display:none}
.task-card,.policy-card,.records-card,.detail-heading{border:var(--app-surface-border,1px solid rgba(var(--v-theme-on-surface),.13));border-radius:var(--app-surface-radius,12px);background:rgb(var(--v-theme-surface))}
.task-card{padding:14px 16px 10px;cursor:pointer;transition:border-color .2s}
.task-card.active{border-color:rgb(var(--v-theme-primary));background:rgba(var(--v-theme-primary),.06)}
.task-card:focus-visible,.policy-row:focus-visible,.site-summary:focus-visible{outline:2px solid rgb(var(--v-theme-primary));outline-offset:2px}
.task-heading strong,.site-heading strong{min-width:0;line-height:1.5;font-size:15px}
.task-heading .v-chip{flex-shrink:0}
.task-card p,.task-card .rail-row,.policy-card p,.detail-heading p,.facts{font-size:13px;line-height:1.65}
.task-card p,.detail-heading p{margin-top:4px}
.rail-row{display:grid;grid-template-columns:4.5em minmax(0,1fr);gap:8px;margin-top:8px}
.rail-row span:first-child,.muted,.facts dt{opacity:.72}
.card-bottom{margin-top:8px;gap:2px}
.detail-heading,.records-card,.policy-card{padding:18px 22px}
.detail-heading h3{font-size:19px;line-height:1.4}
.detail-heading>div{min-width:0}
.policy-card :deep(h4){font-size:16px;line-height:1.6}
.hr-workbench :deep(.section-heading){margin-bottom:10px}
.actions,.tag-line,.run-heading{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.tag-line,.policy-card p{margin-top:10px}
.policy-links{display:grid;gap:2px}
.policy-row{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(95px,.7fr) minmax(0,1fr) 18px;gap:12px;padding:12px 8px;align-items:center;text-align:left;border-radius:8px;font-size:13px}
.policy-row:hover,.site-summary:hover,.task-card:hover{background:rgba(var(--v-theme-primary),.06)}
.policy-row:nth-child(odd):not(:hover){background:rgba(var(--v-theme-on-surface),.035)}
.policy-row strong{font-size:14px;font-weight:600}
.facts{display:grid;grid-template-columns:auto minmax(0,1fr);gap:10px 18px;margin-top:12px}
.site-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(188px,100%),1fr));gap:12px;margin-top:14px}
.site-summary{display:grid;align-content:start;gap:6px;text-align:left;padding:14px;border:1px solid rgba(var(--v-theme-on-surface),.12);border-radius:10px;background:rgba(var(--v-theme-on-surface),.025);font-size:13px}
.site-summary:hover{border-color:rgb(var(--v-theme-primary))}
.small,.change-row p{font-size:12px}
.run-heading,.change-row strong{font-size:13px}
.change-row{padding:16px 0;border-bottom:1px solid rgba(var(--v-theme-on-surface),.1)}
.record-name{max-width:340px;line-height:1.6}
.workspace :deep(td){padding-block:14px!important}
.empty{text-align:center;padding:48px 12px;opacity:.7}
.hr-workbench details{margin-top:6px}
.hr-workbench summary{cursor:pointer;color:rgb(var(--v-theme-primary))}
.form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px 20px}
.form-grid :deep(h4){padding-top:16px;border-top:1px solid rgba(var(--v-theme-on-surface),.12)}
.wide,.editor-body :deep(.wide){grid-column:1/-1}
.editor-body{padding:24px!important}
.editor-body :deep(.v-input__details){padding-top:6px;line-height:1.5}
.editor-body :deep(.v-input){min-width:0}
.editor-body :deep(.v-select__selection),.editor-body :deep(.v-select__selection-text),.editor-body :deep(.v-input .v-label){white-space:normal;overflow-wrap:anywhere}
.editor-body :deep(.v-chip__content){max-width:100%;white-space:normal;overflow-wrap:anywhere}
.editor-body :deep(.v-select__selection .v-chip){height:auto;min-height:24px}
.records-card :deep(.v-data-table__tr--mobile > td){grid-template-columns:minmax(72px,auto) minmax(0,1fr);padding:6px 4px!important}
.records-card :deep(.v-data-table__tr--mobile > td:first-child){grid-template-columns:minmax(0,1fr);text-align:left}
.records-card :deep(.v-data-table__tr--mobile > td:first-child .v-data-table__td-value){text-align:left;margin-top:8px}
.records-card :deep(.v-data-table__td-value){min-width:0;overflow-wrap:anywhere}
@container hr (max-width:940px){
  .hr-layout{grid-template-columns:minmax(0,1fr);gap:16px}
  .task-rail{grid-template-columns:minmax(0,1fr) auto;align-items:center}
  .task-card{display:none}
  .mobile-select{display:flex;min-width:0}
  .view-toggle{grid-column:1/-1}
}
@container hr (max-width:640px){
  .detail-heading,.policy-card,.records-card{padding:14px}
  .policy-row{grid-template-columns:minmax(0,1fr) auto 18px;gap:4px 8px}
  .policy-row strong{grid-column:1/3}
  .policy-row .v-icon{grid-column:3;grid-row:1/3}
  .policy-row .muted{grid-column:2}
  .actions{gap:4px}
  .toolbar .actions .v-btn:not(.v-btn--icon){padding:0 10px}
  .toolbar{margin-bottom:12px}
  .facts{gap:8px 12px}
}
@container hr (max-width:420px){
  .task-rail{grid-template-columns:minmax(0,1fr)}
  .policy-row{grid-template-columns:minmax(0,1fr) 18px}
  .policy-row strong,.policy-row .muted{grid-column:1}
  .policy-row .v-icon{grid-column:2;grid-row:1/4}
}
@media(max-width:700px){.form-grid{grid-template-columns:1fr}.editor-body{padding:14px!important}}
</style>
