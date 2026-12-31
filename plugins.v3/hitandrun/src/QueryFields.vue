<script setup>
import { computed } from 'vue'
const props = defineProps({ draft: Object, defaults: Object })
const emit = defineEmits(['update:draft'])
const fields = [
  ['interval_minutes','自动核验间隔（分钟）',5,1440],
  ['ttl_minutes','结论有效期（分钟）',1,1440],
  ['gap_seconds','两次请求至少间隔（秒）',5,3600],
  ['page_limit','每轮页数上限',1,5],
  ['backoff_minutes','首次失败等待（分钟）',1,1440],
  ['remind_hours','到期提前提醒（小时，0 关闭）',0,720],
]
const switches = [
  ['notify','异常与恢复提醒'],
  ['allow_pause','允许刷流插件判断未触发考核的暂停'],
  ['apply_tags','更新助手自有标签并共享结论'],
]
const choices = computed(() => [
  ...(props.defaults ? [{title:'跟随默认', value:'inherit'}] : []),
  {title:'关闭',value:false}, {title:'开启',value:true},
])
function change(key,value) {
  emit('update:draft',{...props.draft,[key]:value==='inherit'||value===''?null:value})
}
const validate = (value,min,max) => {
  if ((value==='' || value==null) && props.defaults) return true
  return (value!=='' && value!=null && Number.isInteger(+value) && +value>=min && +value<=max) || ('须填写 '+min+' 至 '+max+' 的整数')
}
</script>
<template>
<VTextField v-for="[key,label,min,max] in fields" :key="key" :model-value="draft[key]"
  type="number" :min="min" :max="max" :label="label" :clearable="!!defaults"
  @update:model-value="change(key,$event)" :rules="[v=>validate(v,min,max)]"
  :hint="defaults?'留空跟随默认 '+defaults[key]:''" :persistent-hint="!!defaults"/>
<VSelect v-for="[key,label] in switches" :key="key" class="wide" :label="label"
  :items="choices" :model-value="draft[key]??'inherit'" @update:model-value="change(key,$event)"
  :hint="defaults?'默认值为'+(defaults[key]?'开启':'关闭'):''" :persistent-hint="!!defaults"/>
<VAlert class="wide" variant="tonal" type="info">
  关闭标签更新时仅预览。开启后只在定时或下载事件扫描时更新自有标签。暂停还需刷流插件另行授权，助手不会直接启停任务。
</VAlert>
</template>
