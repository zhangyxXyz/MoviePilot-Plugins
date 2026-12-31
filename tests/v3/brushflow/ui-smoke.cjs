// 在本地 Vite 上运行，所有请求均由浏览器中的内存替身处理。
const path = require('node:path')
const fs = require('node:fs')
const assert = require('node:assert/strict')
const { chromium } = require('playwright')
const root = path.resolve(__dirname, '../../../plugins.v3/brushflow')
const req = require('node:module').createRequire(path.join(root, 'package.json'))
const entry = `
import { createApp,h } from 'vue'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import 'vuetify/styles'
import Workbench from '/src/components/BrushFlowWorkbench.vue'
const tasks = ['甲站','乙站'].map((name,i) => ({
  name, id:String(i+1), site_name:name, site_id:i+1, enabled:true, state:'running',
  statistic:{active:2}, downloader:'Flow', proxy_delete:true, brush_interval:10, check_interval:5,
}))
const data = {
  enabled:true, tasks, options:{sites:tasks.map(t=>({value:t.site_id,title:t.name})),
    downloaders:['qBittorrent','qBittorrentFlow','Transmission'].map(value=>({title:value,value}))},
  global_maxdlcount:3, global_disksize:600, global_proxy_delete:true, global_iyuu_reclaim:true,
  global_cleanup_mode:'reclaim', global_cleanup_roots:['/media/Flow'], global_iyuu_exempt_sites:[2],
  global_delete_size_range:'450-550',global_min_seed_hours:168,global_inactive_hours:48,
  global_stall_enabled:true,global_stall_pause:true,global_stall_resume:true,global_stall_reclaim:true,
  global_hr_guard_enabled:true,global_seed_size:12,global_pause_expired:false,global_retry_limit:3,
  global_delete_except_tags:'保护,不删',global_stall_after:'2026-12-30T08:00:00+08:00',
  summary:{seeding_size:598*1024**3},slot_snapshot:{at:1798568555,used:3,limit:3,stalled:1},
  capacity_preview:{started_at:'2026-12-30 10:20:30',high_gb:550,before_gb:610,after_gb:598,
    status:'cycle_complete',min_retention_hours:36,skipped:{保护标签:3,主种或辅种未满最低保留期:2,加入或完成时间待核验:1,
      '辅种最低保留期未满 36 小时':3,'主种连续闲置 2/48 小时':1},
    skip_details:[
      {reason:'辅种最低保留期未满 36 小时',name:'同名',hash:'a12345678',member_name:'副本',member_hash:'c12345678',progress:'已保留 12/36 小时'},
      {reason:'辅种最低保留期未满 36 小时',name:'同名',hash:'b12345678',progress:'已保留 24/36 小时'},
      {reason:'主种连续闲置 2/48 小时',name:'Episode'.repeat(20),hash:'d12345678'},
    ],
    shared:[{path:'/media/Flow/episode.mp4',hashes:['abc'],names:['episode']}]},
  stall_reclaim:{enabled:true},stall_alerts:{}
}
const api = {
  async get(url) {
    if (url === 'plugin/BrushFlow/yield') {
      window.yieldLoads = (window.yieldLoads || 0) + 1
      if (window.yieldMode === 'fail') return {success:false,message:'读取收益失败'}
      if (window.yieldMode === 'empty') return {success:true,data:{day:{},week:{},groups:[]}}
      const day = {hours:24,complete:true,uploaded:3*1024**3,main_uploaded:2*1024**3,
        aux_uploaded:1024**3,downloaded:1024**3,per_gib:1024**3}
      const week = {...day,hours:30,complete:false,per_gib:null}
      const site = '甲站'
      const groups = [{hash:'a'.repeat(40),hashes:['abcdef'],site,day,week,size:3*1024**3,
        name:'Episode'.repeat(20),reason:'核验考核',tracker_reason:'单人观察 2/48 小时',
        low_preview:'上传超过预览阈值',low_candidate:false,eta:1798630000}]
      return {success:true,data:{sampled_at:1798568555,day,week,groups,sites:[{site,day,week}],
        days:[{date:'2026-12-30',...day}],low_yield_mib:data.global_low_yield_mib ?? 1,low_yield_reclaim:data.global_low_yield_reclaim,
        candidates:[{site,enabled:true,usable:6,total:100,peers_positive:6,seeders_positive:80,at:'2026-12-30 01:00:00'}]}}
    }
    if (url.endsWith('/status')) return {success:true,data:structuredClone(data)}
    const id=url.split('?')[0].split('/').pop()
    if (id==='2' && window.delay) await new Promise(r=>setTimeout(r,300))
    if (id==='2' && window.fail) throw Error('详情无法读取')
    return {success:true,data:{task:structuredClone(tasks.find(t=>t.id===id)),runs:[
      {id:'12345678',kind:'brush',admission:{status:'not_ready',needed:10*1024**3,reclaimed:0}}
    ]}}
  },
  async post(url,payload) {
    if (!url.endsWith('/settings')) throw Error('意外请求')
    if (window.rejectSave) return {success:false,message:'模拟保存失败'}
    window.saved=JSON.parse(JSON.stringify(payload))
    Object.assign(data,window.saved)
    return {success:true,data:structuredClone(data)}
  }
}
const compact=location.search.includes('compact')
createApp({render:()=>h(components.VApp,{},()=>h(components.VMain,{},()=>h(Workbench,{api,compact,showClose:compact})))})
  .use(createVuetify({components,directives,theme:{defaultTheme:compact?'dark':'light'}})).mount('#app')
`

async function main() {
  const { createServer } = await import(path.join(root,'node_modules/vite/dist/node/index.js'))
  const vue = (await import(req.resolve('@vitejs/plugin-vue'))).default
  const id = path.join(root,'local-test.js')
  const server = await createServer({root,configFile:false,logLevel:'error',server:{host:'127.0.0.1',port:0},plugins:[
    vue(),{name:'offline-test',resolveId:file=>file==='/local-test.js'?id:null,load:file=>file===id?entry:null},
  ]})
  await server.listen()
  let browser
  try {
    const chrome='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
    browser=await chromium.launch({headless:true,executablePath:fs.existsSync(chrome)?chrome:undefined})
    for(const width of [1280,390,320]){
      const page=await browser.newPage({hasTouch:width<700,viewport:{width,height:840}})
      const errors=[]
      page.on('pageerror',e=>errors.push(e.message))
      page.setDefaultTimeout(5000)
      await page.route('**/flow-test*',route=>route.fulfill({contentType:'text/html',body:'<meta name="viewport" content="width=device-width,initial-scale=1"><div id="app"></div><script type="module" src="/local-test.js"></script>'}))
      await page.goto('http://127.0.0.1:'+server.httpServer.address().port+'/flow-test'+(width===320?'?compact':''))
      const button=name=>page.getByRole('button',{name,exact:true}).last()
      const tab=name=>page.getByRole('tab',{name,exact:true}).last()
      const text=label=>page.getByText(label,{exact:true}).last()
      const field=label=>page.getByLabel(label,{exact:true}).last()
      const settings=page.getByRole('dialog',{name:'全局设置'})
      const retention=field('最低保留期（小时）')
      const fits=async(locator, label)=>{
        const widths=await locator.evaluate(el=>[el.scrollWidth,el.clientWidth])
        assert.ok(widths[0]<=widths[1]+1, label+' '+width+' '+widths.join('/'))
      }
      await text('刷流占用 598.0 GiB').waitFor()
      await fits(page.locator('body'),'工作台')
      assert.equal(await page.getByRole('dialog').count(),0)
      assert.equal(await page.evaluate(()=>window.yieldLoads),undefined)
      await button('收益分析').click()
      const analysis=page.getByRole('dialog',{name:'收益分析'})
      await analysis.getByText('1 GiB / GiB').waitFor()
      await analysis.getByText('小额上传仅预览',{exact:false}).waitFor()
      await text('候选人数覆盖情况').click()
      await text('甲站 · 有效 6/100').waitFor()
      await analysis.locator('.yield-group summary').press('Enter')
      await text('单人观察 2/48 小时').waitFor()
      await text('上传超过预览阈值').waitFor()
      await fits(analysis.locator('.yield-body'),'收益分析')
      await tab('近 7 天').click()
      await text('样本不足').waitFor()
      await text('按自然日查看').click()
      await text('2026-12-30').waitFor()
      const search=field('搜索站点、名称或哈希')
      await search.fill('not found')
      await text('没有符合当前条件的文件组。').waitFor()
      await search.fill('ABCDEF')
      await text('样本不足').waitFor()
      assert.equal(await page.evaluate(()=>window.yieldLoads),1)
      await page.evaluate(()=>window.yieldMode='fail')
      await button('刷新收益分析').click()
      await analysis.getByText('仍显示上次数据。',{exact:false}).waitFor()
      await page.evaluate(()=>window.yieldMode='empty')
      await button('重试').click()
      await text('等待首次采样').waitFor()
      await button('关闭收益分析').click()
      await analysis.waitFor({state:'hidden'})
      assert.equal(await button('新建任务').isVisible(),true)
      await button('新建任务').click()
      await tab('选种规则').click()
      const editor=page.locator('.brushflow-editor')
      await editor.getByText('下载器判重',{exact:true}).waitFor()
      const demand=field('优先选择下载需求高的种子')
      assert.equal(await demand.isChecked(),false)
      await text('优先选择下载需求高的种子').click()
      assert.equal(await demand.isChecked(),true)
      const scope=editor.locator('.v-select').filter({hasText:'Hash 判重范围'})
      await scope.locator('.v-chip').nth(2).waitFor()
      assert.equal(await scope.locator('.v-chip').count(),3)
      await fits(page.locator('.brushflow-editor__body'),'判重范围')
      await scope.locator('.v-chip__close').last().click()
      assert.equal(await scope.locator('.v-chip').count(),2)
      await button('关闭').click()
      await editor.waitFor({state:'hidden'})
      if(width<960)assert.equal(await button('下移当前任务').isVisible(),true)
      await tab('运行诊断').click()
      await text('按需清理 · 缺口 10.00 GiB · 回收 0.00 GiB · 待复核').waitFor()
      await button('运行详情').click()
      const report=page.getByRole('dialog',{name:'运行详情'})
      await report.getByText('610 GiB → 598 GiB',{exact:false}).waitFor()
      await report.getByText('当时最低保留期 36 小时',{exact:false}).waitFor()
      await report.getByText('48 小时',{exact:true}).waitFor()
      await report.getByText('主种或辅种未满最低保留期 · 2 组').waitFor()
      await report.getByText('加入或完成时间待核验 · 1 组').waitFor()
      await report.getByText('跳过原因（10 组）').waitFor()
      const skips=report.getByRole('region',{name:'各组跳过原因'})
      assert.equal(await skips.locator('summary').count(),2)
      assert.equal(await skips.locator('li').count(),0)
      const held=skips.getByText('辅种最低保留期未满 36 小时 · 3 组')
      await held.press('Enter')
      await skips.getByText('主种 · 同名 · a1234567',{exact:true}).waitFor()
      await skips.getByText('受阻辅种 · 副本 · c1234567',{exact:true}).waitFor()
      await skips.getByText('主种 · 同名 · b1234567',{exact:true}).waitFor()
      await skips.getByText('已保留 12/36 小时').waitFor()
      await skips.getByText('另有 1 组未记录明细').waitFor()
      assert.equal(await skips.locator('li').count(),2)
      await skips.getByText('主种连续闲置 2/48 小时 · 1 组').click()
      await skips.getByText('Episode'.repeat(20),{exact:false}).waitFor()
      await fits(skips,'跳过原因')
      await held.press('Space')
      await skips.getByText('已保留 12/36 小时').waitFor({state:'detached'})
      assert.equal(await skips.locator('li').count(),1)
      assert.equal(await report.getByText('/media/Flow/episode.mp4',{exact:true}).count(),0)
      await report.getByText('共享文件明细',{exact:false}).click()
      await report.getByText('/media/Flow/episode.mp4',{exact:true}).waitFor()
      await fits(page.locator('.capacity-report'),'运行详情')
      await button('容量清理设置').click()
      await settings.waitFor()
      await fits(page.locator('.flow-settings__body'),'容量清理')
      assert.equal(await field('零流量辅种观察期（小时）').inputValue(),'0')
      await field('零流量辅种观察期（小时）').fill('6')
      await settings.getByText('联动回收 IYUU 辅种').click()
      await field('零流量辅种观察期（小时）').waitFor({state:'hidden'})
      await settings.getByText('容量不足时按需清理').click()
      const small=field('小额上传例外回收')
      assert.equal(await small.isChecked(),false)
      await settings.getByText('小额上传例外回收',{exact:true}).click()
      await settings.getByText('闲置满 6 小时即可提前永久删除',{exact:false}).waitFor()
      await field('累计做种（小时）').fill('0')
      assert.equal(await field('排队主种保留期（小时）').inputValue(),'168')
      assert.equal(await field('Tracker 观察期（小时）').inputValue(),'0')
      await field('Tracker 观察期（小时）').fill('24')
      await button('保存设置').click()
      await settings.getByText('Tracker 观察期须为',{exact:false}).waitFor()
      await field('Tracker 观察期（小时）').fill('48')
      await settings.locator('.v-select').filter({hasText:'Tracker 人数归零后'}).click()
      await page.getByRole('option',{name:'保留 2 小时'}).click()
      await settings.getByText('多人至少 168 小时',{exact:false}).waitFor()
      await settings.getByText('单人观察 48 小时',{exact:false}).waitFor()
      assert.doesNotMatch(await settings.innerText(),/完成满\s*7\s*天/)
      await fits(page.locator('.flow-settings__body'),'按需清理')
      await field('开始清理容量（GiB）').fill('430')
      await settings.getByText('最低保留期 48 小时').waitFor()
      await button('调整保留期').click()
      assert.equal(await retention.inputValue(),'48')
      assert.equal(await field('小额上传阈值（MiB）').inputValue(),'1')
      await field('小额上传阈值（MiB）').fill('5')
      await settings.getByText('提高阈值',{exact:false}).waitFor()
      await fits(page.locator('.flow-settings__body'),'常规')
      await retention.fill('')
      await tab('停滞重试').click()
      await button('保存设置').click()
      await settings.getByText('最低保留期须为',{exact:false}).waitFor()
      assert.equal(await page.evaluate(()=>window.saved),undefined)
      await retention.fill('72')
      await field('同时下载任务数').fill('5')
      await button('保存设置').click()
      await settings.getByText('开始清理容量必须大于',{exact:false}).waitFor()
      assert.equal(await page.evaluate(()=>window.saved),undefined)
      await field('开始清理容量（GiB）').fill('560')
      await tab('停滞重试').click()
      await fits(page.locator('.flow-settings__body'),'停滞重试')
      await settings.getByText('最低保留期 72 小时').waitFor()
      await field('最多重试次数').fill('4')
      await page.evaluate(()=>window.rejectSave=true)
      await button('保存设置').click()
      await settings.getByText('模拟保存失败').waitFor()
      await page.evaluate(()=>window.rejectSave=false)
      await button('保存设置').click()
      await settings.waitFor({state:'hidden'})
      const saved=await page.evaluate(()=>window.saved)
      assert.deepEqual(saved.global_cleanup_roots,['/media/Flow'])
      assert.equal(saved.global_delete_size_range,'450-560')
      assert.equal(saved.global_maxdlcount,5)
      assert.equal(saved.global_on_demand_cleanup,true)
      assert.equal(saved.global_iyuu_grace_hours,6)
      assert.equal(saved.global_min_seed_hours,0)
      assert.equal(saved.global_queued_retention_hours,168)
      assert.equal(saved.global_stale_demand_hours,48)
      assert.equal(saved.global_tracker_grace_hours,2)
      assert.equal(saved.global_low_yield_mib,5)
      assert.equal(saved.global_low_yield_reclaim,true)
      assert.equal(saved.global_min_retention_hours,72)
      assert.equal(saved.global_retry_limit,4)
      assert.equal(saved.global_iyuu_reclaim,false)
      assert.equal(saved.global_hr_guard_enabled,true)
      assert.equal(saved.global_stall_reclaim,true)
      assert.equal(saved.global_pause_expired,false)
      assert.equal(saved.global_seed_size,12)
      assert.equal('global_iyuu_exempt_sites' in saved,false)
      assert.equal('capacity_preview' in saved,false)
      await page.evaluate(()=>window.yieldMode='normal')
      await button('收益分析').click()
      await analysis.getByText('容量清理可提前永久删除任务和文件',{exact:false}).waitFor()
      await button('关闭收益分析').click()
      await analysis.waitFor({state:'hidden'})
      await button('全局设置').click()
      await field('同时下载任务数').fill('9')
      await retention.fill('0')
      await button('取消').click()
      await settings.waitFor({state:'hidden'})
      await button('全局设置').click()
      assert.equal(await field('同时下载任务数').inputValue(),'5')
      assert.equal(await retention.inputValue(),'72')
      await retention.fill('0')
      await tab('停滞重试').click()
      await settings.getByText('最低保留期 已关闭').waitFor()
      await button('调整保留期').click()
      await button('保存设置').click()
      await settings.waitFor({state:'hidden'})
      assert.equal(await page.evaluate(()=>window.saved.global_min_retention_hours),0)
      await button('运行详情').click()
      await report.getByText('已关闭',{exact:true}).waitFor()
      await report.getByText('容量不足时按缺口回收').waitFor()
      await report.getByText('整组 24 小时上传不足 5 MiB',{exact:false}).waitFor()
      await report.getByText('单人 48 小时 · 多人 168 小时').waitFor()
      await report.getByText('当时最低保留期 36 小时',{exact:false}).waitFor()
      assert.equal(await skips.locator('li').count(),0)
      await button('关闭运行详情').click()
      await report.waitFor({state:'hidden'})
      if(width>960){
        await page.evaluate(()=>window.delay=true)
        await button('编辑 乙站').click()
        await page.locator('.brushflow-task-item').first().click()
        await page.waitForTimeout(400)
        assert.equal(await page.getByRole('dialog').count(),0)
        await page.evaluate(()=>{window.delay=false;window.fail=true})
        await button('编辑 乙站').click()
        await text('详情无法读取').waitFor()
        assert.equal(await page.getByRole('dialog').count(),0)
        await page.locator('.brushflow-task-item').first().click()
      }
      await tab('任务概览').click()
      const policyButton = page.locator('.brushflow-facts .policy-text__trigger').first()
      await policyButton.scrollIntoViewIfNeeded()
      if (width > 700) await policyButton.hover()
      else await policyButton.tap()
      const panel = page.locator('.policy-text__panel:visible')
      await panel.waitFor()
      await fits(panel,'策略明细')
      const values = await panel.locator('strong').allTextContents()
      for (const value of ['560 GiB','450 GiB','48 小时','168 小时']) assert.ok(values.includes(value),value)
      assert.equal(await panel.getByText('IYUU 辅种',{exact:true}).count(),0)
      const bounds = await panel.boundingBox()
      assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width + 1)
      await page.keyboard.press('Escape')
      await panel.waitFor({state:'hidden'})
      await tab('任务配置').click()
      await button('编辑当前任务').click()
      await field('任务名称').fill('未保存的修改')
      await tab('删种规则').click()
      await page.locator('.policy-preview').getByText('排队主种还须完成满 168 小时',{exact:false}).waitFor()
      await field('累计做种目标（小时）').fill('72')
      await page.locator('.policy-preview').getByText('累计做种至少 72 小时',{exact:false}).waitFor()
      await field('累计做种目标（小时）').fill('0')
      await page.locator('.policy-preview').getByText('不要求累计做种',{exact:false}).waitFor()
      await button('容量清理设置').click()
      await settings.waitFor()
      assert.equal(await field('开始清理容量（GiB）').inputValue(),'560')
      await button('取消').click()
      await settings.waitFor({state:'hidden'})
      await tab('基础与调度').click()
      assert.equal(await field('任务名称').inputValue(),'未保存的修改')
      assert.deepEqual(errors,[])
      await page.close()
      console.log(width+'px 测试通过')
    }
  } finally {
    if(browser)await browser.close()
    await server.close()
  }
}
main().catch(e=>{console.error(e);process.exitCode=1})
