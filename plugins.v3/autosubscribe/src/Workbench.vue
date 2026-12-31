<script setup>
import {ref,computed,onMounted,onUnmounted,watch,nextTick} from 'vue'
import {sources,statuses,dateTime,unwrap,errorText,lines,draft,orderedIds,taskOperations,matchesMedia} from './utils'
const props=defineProps({api:{type:Object,default:()=>({})},pluginId:{type:String,default:'AutoSubscribe'}})
const emit=defineEmits(['action'])
const state=ref({config:{enabled:false,tasks:[]},records:[],runs:[],runtime:{},plans:{},next_runs:{},ranks:{}})
const failedPosters=ref(new Set())
const contentElement=ref(null),fullPageHeight=ref(1600)
let sizeObserver,lastContentWidth=0,cardBodyHeight=88,contentHeaderHeight=184,paginationHeight=72
function measureFullPage(){
  if(window.matchMedia('(max-width:850px)').matches){lastContentWidth=0;return}
  const el=contentElement.value
  if(!el)return
  const width=el.clientWidth
  if(!width||Math.abs(width-lastContentWidth)<1)return
  lastContentWidth=width
  const grid=el.querySelector('.media-grid'),card=grid?.querySelector('.media-card')
  if(card){cardBodyHeight=card.querySelector('.media-body').getBoundingClientRect().height;contentHeaderHeight=grid.getBoundingClientRect().top-el.getBoundingClientRect().top}
  const pagination=el.querySelector('.v-pagination')
  if(pagination)paginationHeight=pagination.getBoundingClientRect().height
  const columns=Math.max(1,Math.floor((width+16)/206)),rows=Math.ceil(24/columns)
  const cardWidth=(width-(columns-1)*16)/columns
  fullPageHeight.value=Math.ceil(contentHeaderHeight+rows*((cardWidth-2)*1.25+cardBodyHeight+2)+(rows-1)*16+paginationHeight)
}
const selected=ref(''),tab=ref('history'),sourceFilter=ref(''),statusFilter=ref(''),kindFilter=ref(''),search=ref('')
const loading=ref(false),saving=ref(false),error=ref(''),info=ref(''),editor=ref(false),editing=ref(draft()),textActors=ref(''),textTitles=ref(''),textUrls=ref(''),dragged=ref(''),page=ref(1)
const settingsOpen=ref(false),settingsDraft=ref({}),deleteOpen=ref(false)
const base=computed(()=>`plugin/${props.pluginId}`),tasks=computed(()=>state.value.config.tasks)
const task=computed(()=>tasks.value.find(t=>t.id===selected.value))
const visibleTasks=computed(()=>tasks.value.filter(t=>!sourceFilter.value||t.source===sourceFilter.value))
const operations=computed(()=>Object.fromEntries(tasks.value.map(t=>[t.id,taskOperations(state.value,t.id)])))
const current=computed(()=>operations.value[selected.value] || {})
const busy=computed(()=>!!current.value.active)
const scan=computed(()=>current.value.scan)
const preview=computed(()=>current.value.preview)
const plan=computed(()=>current.value.plan)
const match=r=>matchesMedia(r,search.value,kindFilter.value)
const matchesOrigin=(r,taskId='',source='')=>(r.origins||[r]).some(o=>(!taskId||o.task_id===taskId)&&(!source||o.source===source))
const rows=computed(()=>state.value.records.filter(r=>matchesOrigin(r,selected.value,sourceFilter.value)&&match(r)))
const history=computed(()=>rows.value.filter(r=>['subscribed','migrated'].includes(r.status)))
const completed=computed(()=>rows.value.filter(r=>r.status==='completed'))
const pending=computed(()=>rows.value.filter(r=>!['subscribed','migrated','completed'].includes(r.status)&&(!statusFilter.value||r.status===statusFilter.value)))
const previewRows=computed(()=>(plan.value?.items||[]).filter(match))
const displayed=computed(()=>tab.value==='history'?history.value:tab.value==='completed'?completed.value:tab.value==='pending'?pending.value:previewRows.value)
const paged=computed(()=>displayed.value.slice((page.value-1)*24,page.value*24))
const runs=computed(()=>state.value.runs.filter(r=>!selected.value||r.task_id===selected.value).slice().reverse())
const sourceOptions=Object.entries(sources).map(([value,title])=>({value,title}))
const kindOptions=[{title:'全部',value:'all'},{title:'电影',value:'movie'},{title:'电视剧',value:'tv'},{title:'动漫剧集',value:'anime'}]
const mediaOptions=[{title:'全部类型',value:''},...kindOptions.filter(x=>x.value!=='all')]
const statusOptions=[{title:'全部状态',value:''},...Object.entries(statuses).filter(([key])=>!['subscribed','migrated','completed','eligible'].includes(key)).map(([value,title])=>({value,title}))]
const hasFilters=computed(()=>!!(search.value?.trim()||kindFilter.value||(tab.value==='pending'&&statusFilter.value)))
function clearFilters(){search.value='';kindFilter.value='';statusFilter.value=''}
const count=(id)=>state.value.records.filter(r=>matchesOrigin(r,id)&&['subscribed','migrated','completed'].includes(r.status)).length
let timer
watch([selected,tab,sourceFilter,statusFilter,kindFilter,search],()=>page.value=1)
watch(selected,()=>{info.value='';clearFilters();tab.value='history'},{flush:'sync'})
watch(displayed,list=>{page.value=Math.min(page.value,Math.max(1,Math.ceil(list.length/24)))})
watch(sourceFilter,()=>{if(task.value && sourceFilter.value && task.value.source!==sourceFilter.value)selected.value=''})
watch(()=>editing.value.source,(value)=>{if(!editing.value.id&&value==='wish')Object.assign(editing.value,{media_type:'all',min_year:0,min_rating:0,min_votes:0,min_popularity:0,cron:'0,30 * * * *',scan_limit:50,max_add:5})})
const taskRuntime=id=>operations.value[id]?.active||operations.value[id]?.scan||{}
const runLabels={running:'正在扫描',queued:'扫描排队中',failed:'上次扫描失败',done:'上次扫描完成',stopped:'扫描已停止'}
function taskStatus(id) {
  if(operations.value[id]?.rankRecovered)return '榜单预览成功'
  const r=taskRuntime(id)
  if(r.preview)return r.status==='queued'?'预览排队中':'正在预览'
  return runLabels[r.status]||'等待扫描'
}
const taskRule=t=>t.source==='popular'?['订阅人次',`≥ ${t.min_popularity}`]:t.source==='douban'?['豆瓣评分',`≥ ${t.min_rating}`]:t.source==='actor'?['关注演员',t.actors.join('、')||'未设置']:t.source==='wish'?['想看范围',`最近 ${t.wish_days} 天`]:['关注作品',`${t.titles.length} 部作品`]
async function refresh(silent=false){if(loading.value)return;loading.value=true;try{state.value=unwrap(await props.api.get(`${base.value}/status`));if(!silent)error.value=''}catch(e){error.value=errorText(e)}finally{loading.value=false}}
async function post(path,payload={}){saving.value=true;error.value='';try{const r=unwrap(await props.api.post(base.value+path,payload));emit('action');await refresh(true);return r}catch(e){error.value=errorText(e);throw e}finally{saving.value=false}}
function openEditor(t={}){editing.value=draft(t);textActors.value=editing.value.actors.join('\n');textTitles.value=editing.value.titles.join('\n');textUrls.value=editing.value.rss_urls.join('\n');editor.value=true}
async function save(){const t={...editing.value,actors:lines(textActors.value),titles:lines(textTitles.value),rss_urls:textUrls.value.split('\n').map(x=>x.trim()).filter(Boolean)};if(!t.id)delete t.id;try{const r=await post('/tasks',t);selected.value=r.id;editor.value=false;info.value='任务已保存，原有顺序保持不变'}catch{}}
async function sortTo(from,to){if(saving.value||!from||from===to)return;try{await post('/tasks/order',{ids:orderedIds(tasks.value,from,to)});info.value='任务顺序已保存'}catch{}}
async function move(id,delta){const i=tasks.value.findIndex(t=>t.id===id),other=tasks.value[i+delta];if(other)await sortTo(id,other.id)}
async function run(previewOnly){
  const id=selected.value
  if(!id||busy.value||saving.value)return
  info.value=''
  try{
    await post(`/tasks/${id}/${previewOnly?'preview':'run'}`)
    if(selected.value!==id)return
    clearFilters()
    tab.value=previewOnly?'preview':'runs'
  }catch{}
}
async function remove(){try{unwrap(await props.api.delete(`${base.value}/tasks/${selected.value}`));deleteOpen.value=false;selected.value='';await refresh();info.value='任务已删除，已有订阅和历史保留'}catch(e){error.value=errorText(e)}}
async function saveSettings(){try{await post('/settings',settingsDraft.value);settingsOpen.value=false;info.value='设置已保存'}catch{}}
async function rowAction(row,action){try{await post('/history/'+action,{ids:action==='hide'?(row.record_ids||[row.id]):[row.id]});info.value=action==='hide'?'展示记录已隐藏，去重记录保留':'已加入下轮重试'}catch{}}
const safeLink=x=>/^https?:\/\//.test(x||'')?x:undefined
const posterUrl=x=>safeLink(x)?`/api/v1/system/img/0?imgurl=${encodeURIComponent(x)}&cache=true`:undefined
onMounted(async()=>{await refresh();await nextTick();measureFullPage();sizeObserver=new ResizeObserver(measureFullPage);if(contentElement.value)sizeObserver.observe(contentElement.value);timer=setInterval(()=>refresh(true),5000)})
onUnmounted(()=>{clearInterval(timer);sizeObserver?.disconnect()})
</script>
<template>
<div class="auto-workbench">
  <div class="toolbar"><div><h2>自动订阅</h2><p class="muted">热门媒体、豆瓣榜单、演员作品、将映关注和豆瓣想看</p></div><div class="actions"><VBtn variant="text" icon="mdi-refresh" aria-label="刷新" @click="refresh()"/><VBtn variant="tonal" @click="settingsDraft={enabled:state.config.enabled,show_sidebar:state.config.show_sidebar};settingsOpen=true">设置</VBtn></div></div>
  <VAlert v-if="error" type="error" variant="tonal" closable class="mb-3" @click:close="error=''">{{error}}</VAlert>
  <VAlert v-if="info" type="success" variant="tonal" closable class="mb-3" @click:close="info=''">{{info}}</VAlert>
  <div class="layout" :style="{'--full-page-height':fullPageHeight+'px'}">
    <div class="task-rail-frame"><aside class="task-sidebar"><VSelect v-model="sourceFilter" :items="[{title:'全部来源',value:''},...sourceOptions]" label="来源分类" hide-details density="compact" class="mb-3"/>
      <button class="all-history" :class="{active:!selected}" @click="selected='';tab='history'">全部订阅历史 <span>{{state.records.filter(r=>['subscribed','migrated','completed'].includes(r.status)&&matchesOrigin(r,'',sourceFilter)).length}}</span></button>
      <div class="task-scroll soft-scrollbar" tabindex="0" aria-label="自动订阅任务列表">
      <div v-for="(t,index) in visibleTasks" :key="t.id" class="task-card" :class="{active:selected===t.id}" draggable="true" @dragstart="dragged=t.id" @dragover.prevent @drop.prevent="sortTo(dragged,t.id);dragged=''" @click="selected=t.id;tab='history'" @keydown.enter.self="selected=t.id;tab='history'" tabindex="0" role="button" :aria-label="t.name">
        <div class="task-heading"><VIcon size="18" class="muted">mdi-drag-vertical</VIcon><strong :title="t.name">{{t.name}}</strong><VChip size="x-small" :color="t.enabled?'success':'default'">{{t.enabled?'启用':'停用'}}</VChip></div>
        <div class="task-tags"><span class="task-pill task-tag-source">{{sources[t.source]}}</span><span class="task-pill task-tag">{{kindOptions.find(k=>k.value===t.media_type)?.title}}</span></div>
        <div class="task-details">
          <div class="task-info-row"><span class="task-pill task-info-label">{{taskRule(t)[0]}}</span><span class="task-pill task-info-value" :title="taskRule(t)[1]">{{taskRule(t)[1]}}</span></div>
          <div class="task-info-row"><span class="task-pill task-info-label">每次新增</span><span class="task-pill task-info-value">最多 {{t.max_add}} 部<span class="task-history-count">历史 {{count(t.id)}} 部</span></span></div>
          <div class="task-info-row"><span class="task-pill task-info-label">下次扫描</span><span class="task-pill time-pill" :class="{'time-pill-empty':!state.next_runs[t.id]}" :title="dateTime(state.next_runs[t.id])">{{state.next_runs[t.id]?dateTime(state.next_runs[t.id]):'未安排'}}</span></div>
          <div class="task-info-row"><span class="task-pill task-info-label">上次扫描</span><span class="task-pill time-pill" :class="{'time-pill-empty':!operations[t.id]?.scan?.finished_at}" :title="dateTime(operations[t.id]?.scan?.finished_at)">{{operations[t.id]?.scan?.finished_at?dateTime(operations[t.id]?.scan?.finished_at):'暂无记录'}}</span></div>
        </div>
        <div class="card-bottom"><span class="run-status" :class="'run-status--'+(operations[t.id]?.rankRecovered?'done':taskRuntime(t.id).status||'idle')" :title="operations[t.id]?.rankRecovered?'等待下次正式扫描':taskRuntime(t.id).error||''"><span class="status-dot" aria-hidden="true"/>{{taskStatus(t.id)}}</span><div><VBtn size="x-small" variant="text" icon="mdi-arrow-up" aria-label="上移任务" :disabled="tasks[0]?.id===t.id||saving" @click.stop="move(t.id,-1)"/><VBtn size="x-small" variant="text" icon="mdi-arrow-down" aria-label="下移任务" :disabled="tasks.at(-1)?.id===t.id||saving" @click.stop="move(t.id,1)"/><VBtn size="x-small" variant="text" icon="mdi-pencil" aria-label="编辑任务" @click.stop="openEditor(t)"/></div></div>
      </div>
      </div>
      <div class="task-create"><VBtn block color="primary" variant="tonal" prepend-icon="mdi-plus" @click="openEditor()">新建任务</VBtn></div>
    </aside></div>
    <main ref="contentElement" class="task-content">
      <div class="detail-heading"><div><h3>{{task?.name||'全部订阅历史'}}</h3><p class="muted"><template v-if="task">{{sources[task.source]}} · 下次扫描 {{state.next_runs[selected]?dateTime(state.next_runs[selected]):'未安排'}}</template><template v-else>按来源、类型和处理状态筛选</template></p></div><div v-if="task" class="actions"><VBtn variant="tonal" :disabled="busy||saving" @click="run(true)">预览</VBtn><VBtn color="primary" :disabled="busy||saving||!task.enabled||!state.config.enabled" @click="run(false)">立即运行</VBtn><VBtn icon="mdi-pencil" variant="text" aria-label="编辑当前任务" :disabled="busy" @click="openEditor(task)"/><VBtn icon="mdi-delete-outline" variant="text" aria-label="删除任务" :disabled="busy" @click="deleteOpen=true"/></div></div>
      <div v-if="task && current.rankRecovered" class="preview-summary" role="status">
        <VIcon size="17" color="success">mdi-check-circle-outline</VIcon>
        <strong>已重新读取榜单</strong>
        <span>{{preview.rank_source}} · 仅预览，等待下次正式扫描</span>
        <VBtn size="small" variant="text" @click="tab='preview'">查看预览</VBtn>
      </div>
      <div v-else-if="task && scan?.status==='failed'" class="run-notice" role="status">
        <div>
          <div class="notice-heading"><VIcon size="17" color="warning">mdi-alert-circle-outline</VIcon><strong>上次扫描失败</strong><span>{{dateTime(scan.finished_at || scan.started_at)}}</span></div>
          <div class="notice-reason">{{scan.error || '请查看运行记录'}}</div>
        </div>
        <div class="actions">
          <VBtn size="small" variant="text" @click="tab='runs'">查看记录</VBtn>
          <VBtn size="small" variant="tonal" color="primary" :disabled="busy||saving" @click="run(true)">仅预览重试</VBtn>
        </div>
      </div>
      <div v-if="busy" role="status" class="small">{{taskStatus(selected)}}<VProgressLinear indeterminate color="primary" class="my-2"/></div>
      <VTabs v-model="tab" color="primary" show-arrows class="result-tabs">
        <VTab value="history">订阅历史 <span>{{history.length}}</span></VTab>
        <VTab value="completed">已完成 <span>{{completed.length}}</span></VTab>
        <VTab value="pending">待处理与跳过 <span>{{pending.length}}</span></VTab>
        <VTab v-if="task" value="preview">预览结果 <span v-if="plan">{{previewRows.length}}</span></VTab>
        <VTab value="runs">运行记录</VTab>
      </VTabs>
      <div v-if="tab!=='runs'" class="filters">
        <VTextField v-model="search" label="搜索片名" prepend-inner-icon="mdi-magnify" clearable hide-details density="compact"/>
        <VSelect v-model="kindFilter" :items="mediaOptions" label="媒体类型" hide-details density="compact"/>
        <VSelect v-if="tab==='pending'" v-model="statusFilter" :items="statusOptions" label="处理状态" hide-details density="compact"/>
      </div>
      <div v-if="tab==='preview'" class="preview-summary" role="status">
        <template v-if="current.active?.preview">正在检查候选作品，不会创建订阅。</template>
        <template v-else-if="plan">
          <strong>预计新增 {{plan.would_add ?? '—'}} 部</strong>
          <span>扫描 {{plan.scanned ?? plan.items.length}} 部 · 预览于 {{dateTime(plan.time)}}</span>
          <span v-if="preview?.rank_source">{{preview.rank_source}}</span>
          <span>只读结果，正式运行时重新检查。</span>
        </template>
        <template v-else-if="preview?.status==='failed'"><strong class="text-warning">预览失败</strong>{{dateTime(preview.finished_at)}} · {{preview.error}}</template>
        <template v-else-if="preview?.status==='stopped'">预览已停止，暂无有效结果。</template>
        <template v-else>点击预览查看候选作品，不会创建订阅。</template>
      </div>
      <div v-if="tab==='runs'" class="run-list">
        <div v-for="(r,i) in runs" :key="i" class="run-row">
          <VChip size="small" variant="tonal" :color="r.status==='failed'?'error':r.status==='done'?'success':undefined">{{({done:'完成',failed:'失败',stopped:'已停止'})[r.status]||r.status}}</VChip>
          <span>{{r.preview?'预览':'订阅扫描'}}</span>
          <span class="muted">{{dateTime(r.started_at)}}</span>
          <strong v-if="!task">{{r.task_name}}</strong>
          <span v-if="r.rank_source" class="muted">{{r.rank_source}}</span>
          <span>{{r.error || (r.preview ? `检查 ${r.scanned ?? '—'} 部` : `扫描 ${r.scanned ?? '—'} 部，新增 ${r.added ?? '—'} 部`)}}</span>
        </div>
        <p v-if="!runs.length" class="empty">暂无运行记录</p>
      </div>
      <div v-else class="media-results"><div class="media-grid"><article v-for="r in paged" :key="r.id" class="media-card">
        <div class="poster-wrap"><a class="poster-link" :href="safeLink(r.detail_link)" target="_blank" rel="noopener noreferrer"><img v-if="posterUrl(r.poster)&&!failedPosters.has(r.poster)" class="auto-poster-image" :src="posterUrl(r.poster)" :alt="r.title||'影视海报'" loading="lazy" @error="failedPosters.add(r.poster)"/><div v-else class="poster-placeholder"><VIcon size="36">mdi-movie-outline</VIcon><span>暂无海报</span></div></a><span class="poster-status" :class="{positive:['subscribed','migrated','completed','eligible'].includes(r.status)}">{{statuses[r.status]||r.status}}</span><span v-if="r.douban_rating||r.tmdb_rating" class="poster-rating">{{r.douban_rating?'豆瓣':'TMDB'}} {{r.douban_rating||r.tmdb_rating}}</span></div>
        <div class="media-body"><strong :title="r.title">{{r.title||'待识别作品'}}</strong><div class="media-meta"><span>{{r.year||'年份待确认'}}{{r.season?` · 第 ${r.season} 季`:''}}</span><span v-if="r.popularity">{{r.popularity}} 人订阅</span></div><p v-if="!['subscribed','migrated','completed'].includes(r.status)" class="media-reason" :title="r.reason">{{r.reason}}</p><div class="media-footer"><span class="media-origin" :title="`${r.task_name} · ${r.legacy_time||dateTime(r.time)}`">{{task?.name||(r.task_name==='迁移历史'?sources[r.source]:(r.task_name||sources[r.source]))}}</span><div v-if="tab!=='preview'" class="media-actions"><VBtn v-if="['retry','waiting','filtered','limited'].includes(r.status)" size="x-small" variant="text" icon="mdi-refresh" aria-label="下轮重试" @click="rowAction(r,'retry')"/><VBtn size="x-small" variant="text" icon="mdi-eye-off-outline" aria-label="隐藏记录" @click="rowAction(r,'hide')"/></div></div></div>
      </article></div><div v-if="!displayed.length && (tab!=='preview'||plan)" class="empty">
        <template v-if="hasFilters">没有匹配的作品 <VBtn size="small" variant="text" @click="clearFilters">清空筛选</VBtn></template>
        <template v-else>{{tab==='preview'?'本次预览没有候选作品':'暂无记录'}}</template>
      </div><VPagination v-if="displayed.length>24" v-model="page" :length="Math.ceil(displayed.length/24)" :total-visible="5"/></div>
    </main>
  </div>
  <VDialog v-model="editor" max-width="820" scrollable><VCard class="task-editor"><VCardTitle>{{editing.id?'编辑任务':'新建任务'}}</VCardTitle><VCardText class="task-editor-body"><VAlert v-if="error" type="error" variant="tonal" class="mb-3">{{error}}</VAlert><VTextField v-model="editing.name" label="任务名称"/><div class="form-grid"><VSelect v-model="editing.source" :items="sourceOptions" label="来源" :disabled="!!editing.id"/><VSelect v-model="editing.media_type" :items="kindOptions" label="媒体类型"/><VTextField v-model="editing.cron" label="执行周期" hint="Cron 表达式，例如 0 9 * * * 表示每天 9 点" persistent-hint/><VSwitch v-model="editing.enabled" label="启用任务" color="primary"/></div>
    <template v-if="editing.source==='popular'"><VTextField v-model.number="editing.min_popularity" type="number" label="最低订阅人次" hint="MoviePilot 用户订阅统计，与评分不同，需要开启系统订阅数据共享" persistent-hint/></template>
    <template v-if="editing.source==='douban'"><VSelect v-model="editing.ranks" :items="Object.entries(state.ranks).map(([value,title])=>({value,title}))" label="豆瓣榜单" multiple chips/><VTextarea v-model="textUrls" label="自定义豆瓣 RSS 地址" rows="2" hint="每行一个地址，与上方榜单合并扫描" persistent-hint/><VAlert type="info" variant="tonal" class="my-3">使用豆瓣评分筛选，TMDB 用于媒体识别。豆瓣评分获取失败时等待重试。</VAlert></template>
    <template v-if="editing.source==='wish'"><div class="form-grid"><VTextField v-model="editing.douban_user" label="豆瓣账号 ID" hint="填写个人主页 people 后面的账号 ID，不是昵称" persistent-hint/><VTextField v-model.number="editing.wish_days" type="number" label="回看最近多少天"/></div><VAlert type="info" variant="tonal" class="my-3">只同步账号动态里的想看，不导入看过或在看。首次同步受 RSS 返回范围限制，默认建议不设评分和年份门槛。</VAlert></template>
    <VTextarea v-if="editing.source==='actor'" v-model="textActors" label="演员姓名或 TMDB 人物 ID" rows="2" hint="每行一位，姓名有歧义时请使用人物 ID" persistent-hint/>
    <VTextarea v-if="editing.source==='release'" v-model="textTitles" label="关注作品" rows="4" hint="每行一部，建议包含年份，剧集可带 S02 等季数。搜索结果不唯一时等待补充信息" persistent-hint/>
    <div class="form-grid mt-4"><VTextField v-model.number="editing.min_year" type="number" label="最低年份" hint="0 表示不限"/><VTextField v-model.number="editing.min_rating" type="number" min="0" max="10" step="0.1" :label="['douban','wish'].includes(editing.source)?'最低豆瓣评分':'最低 TMDB 评分'" hint="0 表示不按评分筛选"/><VTextField v-model.number="editing.min_votes" type="number" label="最低评分人数" hint="0 表示不限"/><VSelect v-model="editing.season_mode" :items="[{title:'明确季度优先，否则第 1 季',value:'first'},{title:'未指定季度时检查全部正片季',value:'all'}]" label="剧集季度"/><VTextField v-model.number="editing.scan_limit" type="number" label="每次扫描作品数"/><VTextField v-model.number="editing.max_add" type="number" label="每次最多新增订阅" hint="重复、失败和跳过不占新增额度" persistent-hint/><VSelect v-model="editing.release_mode" :items="[{title:'识别后订阅',value:'recognized'},{title:'临近上映才订阅',value:'near_release'}]" label="订阅时机"/><VTextField v-if="editing.release_mode==='near_release'" v-model.number="editing.release_days" type="number" label="提前多少天关注上映" hint="已上映作品也会检查"/></div><VTextField v-model="editing.save_path" label="下载保存目录" hint="留空使用 MoviePilot 默认目录" persistent-hint/>
    <p class="muted mt-3">修改后保持原卡片位置和历史，新的条件从下一轮扫描生效。</p>
  </VCardText><VCardActions><VSpacer/><VBtn @click="editor=false">取消</VBtn><VBtn color="primary" :loading="saving" :disabled="!editing.name.trim()" @click="save">保存</VBtn></VCardActions></VCard></VDialog>
  <VDialog v-model="settingsOpen" max-width="550"><VCard title="自动订阅设置"><VCardText><VSwitch v-model="settingsDraft.enabled" label="启用插件" color="primary"/><VSwitch v-model="settingsDraft.show_sidebar" label="在订阅分组显示侧栏入口" color="primary"/><p class="muted">关闭插件后可以预览，任务不会创建新订阅，已有订阅继续由 MoviePilot 管理。</p></VCardText><VCardActions><VSpacer/><VBtn @click="settingsOpen=false">取消</VBtn><VBtn color="primary" :loading="saving" @click="saveSettings">保存</VBtn></VCardActions></VCard></VDialog>
  <VDialog v-model="deleteOpen" max-width="420"><VCard title="删除此任务？"><VCardText>已有订阅和历史会保留，该任务不再自动运行。</VCardText><VCardActions><VSpacer/><VBtn @click="deleteOpen=false">取消</VBtn><VBtn color="error" @click="remove">删除任务</VBtn></VCardActions></VCard></VDialog>
</div>
</template>
<style scoped>
/* Reserve space for the outlined select label above the clipped task rail. */
.task-sidebar{padding-top:12px}
.task-rail-frame{position:relative;height:var(--full-page-height);min-height:440px;align-self:start}.task-sidebar{position:absolute;inset:0;display:flex;flex-direction:column;min-height:0;overflow:hidden}.task-sidebar>.v-input,.task-sidebar>.all-history,.task-create{flex:0 0 auto}.task-scroll{flex:1;min-height:0;overflow-y:auto;overflow-x:hidden;padding-right:4px;scrollbar-gutter:stable}.task-scroll .task-card:last-child{margin-bottom:0}.task-create{padding-top:12px}.task-content{min-height:var(--full-page-height);overflow:visible}.soft-scrollbar{scrollbar-width:thin;scrollbar-color:transparent transparent;overscroll-behavior-y:contain}.soft-scrollbar:hover,.soft-scrollbar:focus-within{scrollbar-color:rgba(var(--v-theme-on-surface),.25) transparent}.soft-scrollbar::-webkit-scrollbar{width:6px}.soft-scrollbar::-webkit-scrollbar-track{background:transparent}.soft-scrollbar::-webkit-scrollbar-thumb{background:transparent;border-radius:999px}.soft-scrollbar:hover::-webkit-scrollbar-thumb,.soft-scrollbar:focus-within::-webkit-scrollbar-thumb{background:rgba(var(--v-theme-on-surface),.25)}@media(hover:none){.soft-scrollbar{scrollbar-color:rgba(var(--v-theme-on-surface),.2) transparent}.soft-scrollbar::-webkit-scrollbar-thumb{background:rgba(var(--v-theme-on-surface),.2)}}

.task-pill{display:inline-block;justify-self:start;max-width:100%;min-width:0;padding:2px 8px;border-radius:999px;background:rgba(var(--v-theme-primary),.09);border:1px solid rgba(var(--v-theme-primary),.12);color:rgb(var(--v-theme-on-surface));font-size:11px;line-height:1.4;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}

.task-tags{display:flex;align-items:center;flex-wrap:wrap;gap:6px;margin-top:8px}.task-tag{background:rgba(var(--v-theme-on-surface),.04);color:rgba(var(--v-theme-on-surface),.65)}.task-tag-source{background:rgba(var(--v-theme-primary),.1);color:rgb(var(--v-theme-primary))}.task-details{display:grid;gap:4px;margin-top:6px}.task-info-row{display:grid;grid-template-columns:56px minmax(0,1fr);align-items:center;gap:6px;min-height:20px}.task-details .task-pill{border:0;background:transparent;font-size:12px;padding:0}.task-details .task-info-label{color:rgba(var(--v-theme-on-surface),.65)}.task-info-value{font-variant-numeric:tabular-nums}.task-history-count{margin-left:6px;padding-left:6px;border-left:1px solid rgba(var(--v-theme-on-surface),.15);color:rgba(var(--v-theme-on-surface),.6)}.time-pill{font-variant-numeric:tabular-nums}.time-pill.time-pill-empty{opacity:.6}.run-status{display:inline-flex;align-items:center;gap:6px;font-size:12px;font-weight:500;color:rgba(var(--v-theme-on-surface),.55)}.status-dot{width:6px;height:6px;border-radius:50%;background:currentColor;flex-shrink:0}.run-status--done{color:rgb(var(--v-theme-success))}.run-status--failed{color:rgb(var(--v-theme-error))}.run-status--running{color:rgb(var(--v-theme-info))}.run-status--queued{color:rgb(var(--v-theme-warning))}

.auto-workbench{padding:20px;max-width:1600px;margin:auto;color:rgb(var(--v-theme-on-surface))}.toolbar,.detail-heading{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:20px}.toolbar h2{font-size:24px}.muted{opacity:.65}.small{font-size:12px}.actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.layout{display:grid;grid-template-columns:280px minmax(0,1fr);gap:24px;height:auto;min-height:0}aside{min-width:0}.all-history{width:100%;text-align:left;border:1px solid rgba(var(--v-theme-on-surface),.12);padding:14px;border-radius:10px;margin-bottom:12px;display:flex;justify-content:space-between}.task-card{border:1px solid rgba(var(--v-theme-on-surface),.12);border-radius:12px;padding:14px;margin-bottom:12px;cursor:pointer;background:rgb(var(--v-theme-surface));transition:border-color .2s}.task-card.active,.all-history.active{border-color:rgb(var(--v-theme-primary));background:rgba(var(--v-theme-primary),.06)}.task-heading{display:flex;align-items:center;gap:6px}.task-heading strong{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.card-bottom{display:flex;justify-content:space-between;align-items:center;margin-top:8px}.filters{display:flex;flex-wrap:wrap;gap:12px;margin:18px 0}.filters>*{flex:1 1 130px;min-width:0}.filters>*:first-child{flex:3 1 200px}.media-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:16px}.media-card{border:1px solid rgba(var(--v-theme-on-surface),.1);border-radius:12px;overflow:hidden;background:rgb(var(--v-theme-surface))}.media-body{padding:10px 12px}.media-body>strong{display:block;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;line-height:1.4;font-size:14px;min-height:0}.media-body p{margin:3px 0 0}.poster-wrap{position:relative;aspect-ratio:4/5;background:rgba(var(--v-theme-on-surface),.05);overflow:hidden}.poster-link{display:block;position:absolute;inset:0}.auto-poster-image{display:block;width:100%;height:100%;object-fit:cover;opacity:1}.poster-placeholder{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;opacity:.5;font-size:12px}.poster-status{position:absolute;top:9px;left:9px;background:rgba(20,25,35,.83);color:#fff;border-radius:6px;padding:4px 7px;font-size:11px}.poster-status.positive{background:rgba(28,99,75,.9)}.poster-rating{position:absolute;bottom:9px;right:9px;border-radius:6px;background:rgba(0,0,0,.75);color:#ffe6a0;padding:4px 7px;font-size:12px}.media-meta{display:flex;gap:6px;justify-content:space-between;font-size:11px;opacity:.65;margin:8px 0 0;line-height:1.4}.media-reason{font-size:11px;opacity:.65;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.media-footer{display:flex;gap:5px;align-items:center;justify-content:space-between;margin-top:0;line-height:1.4}.media-origin{display:inline-block;min-width:0;max-width:100%;margin-left:-7px;padding:2px 6px;border-radius:999px;background:rgba(var(--v-theme-primary),.09);border:1px solid rgba(var(--v-theme-primary),.12);color:rgb(var(--v-theme-on-surface));font-size:11px;line-height:1.4;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.poster{background:rgba(var(--v-theme-on-surface),.05)}.poster-placeholder{height:100%;display:grid;place-items:center}.media-actions{display:flex;justify-content:flex-end;flex-shrink:0}.media-actions :deep(.v-btn){width:24px;height:24px}.empty{text-align:center;padding:70px 20px;opacity:.55}.run-row{display:flex;align-items:center;overflow-wrap:anywhere;gap:12px;flex-wrap:wrap;padding:16px 0;border-bottom:1px solid rgba(var(--v-theme-on-surface),.1);font-size:13px}.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:24px 20px}.task-editor-body{display:flex;flex-direction:column;gap:24px;padding-top:24px!important}.task-editor-body>*{flex-shrink:0}.task-editor-body>:deep(.v-input),.form-grid>:deep(.v-input){min-width:0}.task-editor :deep(.v-field){--v-input-control-height:56px;min-height:56px}.task-editor :deep(.v-field__input){min-height:56px}.task-editor :deep(.v-input__details){padding-top:8px;line-height:1.5}.task-editor :deep(.v-card-actions){gap:12px;padding:16px 24px}.task-editor :deep(.v-card-actions .v-btn){min-height:40px;min-width:80px}main{min-width:0}.detail-heading p{font-size:13px;margin-top:4px}@media(max-width:850px){.layout{grid-template-columns:1fr}.toolbar,.detail-heading{align-items:flex-start;flex-direction:column}.layout{height:auto}.task-rail-frame{height:clamp(320px,60dvh,520px);min-height:320px}.task-content{min-height:0}.task-card{width:100%;flex-shrink:0}.all-history{width:100%}.filters{flex-wrap:wrap}.form-grid{grid-template-columns:1fr}.auto-workbench{padding:12px}.media-grid{grid-template-columns:repeat(auto-fill,minmax(140px,1fr))}}

/* 区分上次正式运行和本次预览，保持标题和操作在窄列可读。 */
.detail-heading { flex-wrap: wrap; gap: 10px; margin-bottom: 12px; overflow-wrap: anywhere; }
.run-notice, .preview-summary, .notice-heading { display:flex; align-items:center; flex-wrap:wrap; }
.run-notice, .preview-summary {
  font-size: .8125rem;
  line-height: 1.55;
  gap: 6px 14px;
  padding: 10px 14px;
  margin-bottom: 10px;
  overflow-wrap: anywhere;
  border-radius: 10px;
}
.run-notice {
  justify-content: space-between;
  background: rgba(var(--v-theme-warning),.065);
  border: 1px solid rgba(var(--v-theme-warning),.23);
}
.notice-heading { gap: 2px 6px; }
.notice-heading span { color: rgba(var(--v-theme-on-surface),.7); font-variant-numeric:tabular-nums; }
.notice-reason { margin-inline-start: 23px; }
.preview-summary { background: rgba(var(--v-theme-primary),.07); }
.result-tabs span:not([class]) {
  font-size: .75rem;
  display: inline-block;
  margin-inline-start: 6px;
  padding-inline: 6px;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface),.06);
  font-variant-numeric: tabular-nums;
}
@media(max-width:850px) {
  .layout { grid-template-columns:minmax(0,1fr); }
  .task-rail-frame { height:clamp(310px,46dvh,400px);min-height:310px; }
  .task-card,.all-history { padding:10px 12px; margin-bottom:8px; }
  .task-create { padding-top:6px; }
  .toolbar,.detail-heading { flex-direction:row;flex-wrap:wrap; }
  .toolbar .muted { display:none; }
  .run-row { gap:6px 10px; }
  .actions { gap:4px; }
  .run-notice { padding:10px; }
  .run-notice .actions { margin-inline-start:auto; }
  .media-grid { gap:12px; grid-template-columns:repeat(auto-fill,minmax(min(100%,132px),1fr)); }
  .media-body { padding:8px; }
  .media-origin { margin-left:0; }
}
</style>
