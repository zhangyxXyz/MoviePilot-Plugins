// 仅供离线 UI 验证，生产构建入口不引用本文件。
import { createApp, h } from 'vue'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import 'vuetify/styles'
import '@mdi/font/css/materialdesignicons.css'
import Workbench from './Workbench.vue'
import { taskDraft } from './utils'
const task = taskDraft({ id: 'demo1', name: 'CarPT · 失效种子复核', enabled: true, downloader: 'Transmission', site_ids: [3], mode: 'invalid', action: 'mark' })
const state = {
  reviews: { patrol: { at: Date.now()/1000, scheduled: true, total: 8, errors: [], items: [{
    key:'same', kind:'重复持有', name:'示例跨端任务', site_ids:[3], reason:'排队不代表重复上报，先核对归档端选集和两端考核，保留任务及文件',
    ends:[
      {downloader:'Transmission', id:276, state:'做种中', hash:'a'.repeat(40), announce:'未确认成功', announce_at:Date.now()/1000-90,
        files:'已选 1/1 个文件 · 分块齐全 · 文件齐全', hr:'待核验'},
      {downloader:'qBittorrent', state:'等待上传', hash:'a'.repeat(40), announce:'工作中，时间未知',
        files:'已选 1/1 个文件 · 分块齐全 · 文件齐全', hr:'无已知考核限制'},
    ],
  }, {
    key:'shared', kind:'IYUU 共享', informational:true, name:'示例历史共享', site_ids:[4],
    reason:'IYUU 历史辅种记录与下载器、哈希一致。本轮仍有原种哈希。仅展示，不补标签',
    ends:[{downloader:'Transmission', state:'做种中', hash:'9'.repeat(40), announce:'成功', files:'文件齐全', hr:'待核验'}],
  }, {
    key:'origin', kind:'来源待核实', name:'跨站示例.S01E01.2160p.WEB-DL.HEVC.DDP5.1.Dual.Audio', site_ids:[4], reason:'发现跨站共用文件且无下载记录',
    ends:[{downloader:'qBittorrent', state:'上传中', hash:'d'.repeat(40), announce:'成功', announce_at:Date.now()/1000-42,
      files:'已选 3/3 个文件 · 分块齐全 · 文件齐全', hr:'无已知考核限制'}],
  }, {
    key:'warn', kind:'下载器异常', name:'示例上报冲突', site_ids:[3], reason:'Transmission · Tracker 警告（1） · 站点提示同一种子重复做种。请核对其他客户端及站点尚未过期的连接',
    ends:[{downloader:'Transmission', id:279, state:'做种中', hash:'f'.repeat(40), announce:'成功', announce_at:Date.now()/1000-90,
      issue:{source:'Tracker 警告（1）', category:'重复做种', reason:'站点提示同一种子重复做种。请核对其他客户端及站点尚未过期的连接', tracker:true},
      announce_issues:['重复做种'], files:'已选 1/1 个文件 · 文件齐全', hr:'待核验'}],
  }, {
    key:'error', kind:'下载器异常', name:'示例目录待检查', site_ids:[4], reason:'检查临时文件、目录挂载与站点回报，保留下载数据',
    ends:[{downloader:'qBittorrent', state:'报缺文件', hash:'e'.repeat(64), announce:'待核验',
      files:'已选 1/1 个文件 · 分块待核验 · 无法核实文件或挂载', hr:'待核验'}],
  }, {
    key:'partial', kind:'缺块或选集', name:'示例单集选集', site_ids:[3], reason:'不自动补下载，保持暂停',
    ends:[{downloader:'Transmission', id:277, state:'暂停', hash:'1'.repeat(40), announce:'部分未成功',
      files:'已选 2/8 个文件 · 存在缺块 · 文件齐全', hr:'待核验'}],
  }, {
    key:'paused', kind:'完整但暂停', name:'示例暂停保留', site_ids:[3], reason:'暂停原因未知，可能为手动操作',
    ends:[{downloader:'Transmission', id:278, state:'暂停', hash:'2'.repeat(40), announce:'成功', announce_at:Date.now()/1000-60,
      files:'已选 1/1 个文件 · 分块齐全 · 文件齐全', hr:'无已知考核限制'}],
  }, {
    key:'orphan', kind:'遗留辅种', name:'示例独占辅种', site_ids:[4], reason:'原主种已消失，等待定时复核',
    downloader:'qBittorrent', hash:'b'.repeat(40), bytes:2147483648, due:Date.now()/1000+3600,
  }, {
    key:'done', kind:'已回收遗留辅种', name:'已回收示例', site_ids:[4], reason:'已退出任务并删除独占文件',
    downloader:'qBittorrent', hash:'c'.repeat(40), bytes:1073741824,
  }] }, unregistered: { at: Date.now()/1000, total: 3, errors: [], automatic: false, items: [{
    key:'missing', kind:'观察中', name:'失效核验示例', site_ids:[4], reason:'下次定时检查再核对',
    downloader:'qBittorrent', hash:'f'.repeat(40), tracker:'两个 Tracker 均未注册', detail:'已登录，种子不存在',
    hr:'无明确考核限制', first_at:Date.now()/1000, due:Date.now()/1000+21600, count:1,
  }] } },
  config: { review: {downloaders:['Transmission','qBittorrent'], mappings:[], all_sites:true, site_ids:[],
      patrol_cron:'15 7,19 * * *', pause_minutes:30, archive_target:'Transmission',
      archive_cron:'35 * * * *', archive_roots:[], grace_hours:24}, enabled: false, show_sidebar: true, revision: 'demo', sites: [{site_id:4,verification:'nexusphp',tracker_hosts:[]}], tasks: [task,
    taskDraft({ id: 'demo2', name: 'QB · 已整理任务保留', downloader: 'qBittorrent', site_ids: [3, 4] })] },
  options: { sites: [{ title: 'CarPT', value: 3 }, { title: '示例站点', value: 4 }], downloaders: [{ title: 'Transmission', value: 'Transmission', type: 'transmission' }, { title: 'qBittorrent', value: 'qBittorrent', type: 'qbittorrent' }] },
  plans: { demo1: { id: 'plan', task_id: 'demo1', revision: 'demo', action: 'mark', created_at: Date.now()/1000, candidate_count: 1, candidate_bytes: 12884901888,
    items: [
      { hash: 'a'.repeat(40), name: '示例影片.2025.1080p.BluRay', size: 12884901888, seed_hours: 720, ratio: 2.8, site_ids: [3], eligible: true, reasons: ['满足全部筛选及保护条件'], evidence: [{ site_id: 3, reason: 'Tracker 明确不存在；详情页确认删除；观察完成' }] },
      { hash: 'b'.repeat(40), name: '示例剧集.S01E06.2160p.WEB-DL', size: 3221225472, seed_hours: 72, ratio: 0.6, site_ids: [3], eligible: false, reasons: ['累计做种时间不足', '站点 3 缺少当前有效的失效复核'], evidence: [{ site_id: 3, reason: '站点请求超时，保留任务' }] },
      { hash: 'c'.repeat(40), name: '示例纪录片.2024.2160p', size: 8589934592, seed_hours: 360, ratio: 1.2, site_ids: [3], eligible: false, reasons: ['命中保护标签'], evidence: [] },
    ] } }, runs: [], runtime: {}, bindings: [],
}
const api = {
  async get() { return { success: true, data: JSON.parse(JSON.stringify(state)) } },
  async post(path, payload) {
    if (path.endsWith('/tasks')) {
      payload.id ||= `demo${Date.now()}`
      state.config.tasks = [...state.config.tasks.filter(t => t.id !== payload.id), JSON.parse(JSON.stringify(payload))]
      return { success: true, data: { id: payload.id } }
    }
    if (path.endsWith('/review/settings')) { state.config.review = payload; return {success:true} }
    if (path.endsWith('/settings')) { Object.assign(state.config, payload); state.plans = {} }
    return { success: true }
  },
  async delete(path) { state.config.tasks = state.config.tasks.filter(t => !path.endsWith('/'+t.id)); return { success: true } },
}
createApp({ render: () => h(components.VApp, {}, () => h(components.VMain, {}, () => h(Workbench, { api }))) })
  .use(createVuetify({ components, directives, theme: { defaultTheme: 'light', themes: { light: { colors: { primary: '#7367F0', background: '#f8f7fa' } } } } }))
  .mount('#app')
