/** 本地 Vite 开发服务器，所有站点和写入入口均为内存数据。 */
const path = require('node:path')
const fs = require('node:fs')
const assert = require('node:assert/strict')
const root = path.resolve(__dirname, '../../../plugins.v3/hitandrun')
const req = require('node:module').createRequire(path.join(root, 'package.json'))
const {chromium} = req('playwright')
const entry = `
  import {createApp,h} from 'vue'
  import {createVuetify} from 'vuetify'
  import * as components from 'vuetify/components'
  import * as directives from 'vuetify/directives'
  import 'vuetify/styles'
  import '@mdi/font/css/materialdesignicons.css'
  import Workbench from '/src/Workbench.vue'
  const defaults={interval_minutes:30,ttl_minutes:30,page_limit:5,gap_seconds:5,backoff_minutes:30,remind_hours:24,apply_tags:false,notify:false,allow_pause:false}
  const site={site_id:1,mode:'local',adapter:'carpt',account_id:'777',trigger:'unknown',detection:'all',tracker_hosts:[],extra_tags:[],seed_hours:168,ratio:0,ratio_basis:'client',local_match:'any',require_complete:true,rule_seed_hours:0,rule_ratio:0,rule_match:'any',rule_ratio_basis:'client'}
  const audience={...site,site_id:2,adapter:'audiences',account_id:'123',detection:'marked'}
  const evidence={site_id:2,marker:false,detail_reason:'未见种子黑标',detail_checked_at:1700000000,online:'pending',state:'protected'}
  const task={id:'qb',name:'测试任务',downloader:'QB',enabled:true,site_ids:null,extra_tags:['辅种'],fallback_hours:168,cron:'*/15 * * * *'}
  const data={config:{defaults,sites:[site,audience],tasks:[task],confirmed_tag:'H&R',pending_tag:'H&R待核验'},options:{detail_adapters:['audiences'],sites:[{value:1,title:'CARPT'},{value:2,title:'观众'}],downloaders:[{value:'QB',title:'QB'}]},records:[{site_ids:[2],downloader:'QB',name:'演示任务',hash:'f'.repeat(40),state:'protected',details:[evidence]}],runs:[],checks:{2:{adapter:'audiences',account_id:'123',tested:false,categories:['pending','failed','pardoned','passed'],completed_round:1700000000,detail_count:2}}}
  data.config.sites.push({...site,site_id:3,adapter:null,account_id:'',detection:'none',seed_hours:24,apply_tags:true})
  data.config.tasks.push(
    {...task,id:'tr',downloader:'TransmissionX',name:'归档保种',exempt_site_ids:[2],reclaim_exempt:false},
    {...task,id:'off',downloader:'已关闭',name:'已停用任务',enabled:false,exempt_site_ids:[3]},
    {...task,id:'limited',name:'其他任务',downloader:'其他下载器',site_ids:[2],exempt_site_ids:[2]})
  data.options.sites.push({value:4,title:'新站甲'},{value:5,title:'新站乙'})
  data.options.sites.push({value:3,title:'馒头'})
  data.options.downloaders.push({value:'TR',title:'TR'})
  for(const [name,detail] of [
    ['等待任务',{state:'unknown',local_wait:true}],
    ['免考任务',{state:'clear',exempt:true}],
    ['已解除任务',{state:'released',urgent:true}],
    ['待核验任务',{state:'unknown'}]
  ]) data.records.push({site_ids:[3],downloader:'QB',hash:name,name,state:detail.state,details:[{...detail,mode:'local',site_id:3}]})
  const api={get:async()=>({success:true,data:structuredClone(data)}),post:async(path,body)=>{
    if(path.endsWith('/settings')) {data.config=body;window.saved=body}
    if(path.endsWith('/verify')){
      window.verified=body
      return {success:true,data:{message:'只读测试成功',...(body.hash?{name:'演示任务',tags:['辅种'],plan:{details:[evidence],would_add:['H&R'],would_remove:[]}}:{})}}
    }
    if(path.endsWith('/scan')) window.preview=body
    return {success:true}
  }}
  createApp({render:()=>h(components.VApp,{},()=>h(components.VMain,{},()=>h(Workbench,{api})))})
    .use(createVuetify({components,directives})).mount('#app')
`
async function run(){
 const {createServer}=await import(req.resolve('vite'))
 const vue=(await import(req.resolve('@vitejs/plugin-vue'))).default
 const server=await createServer({root,configFile:false,logLevel:'error',server:{host:'127.0.0.1',port:0},plugins:[
   vue(),{name:'offline-test',resolveId:id=>id==='/local-test.js'?path.join(root,'local-test.js'):null,
     load:id=>id===path.join(root,'local-test.js')?entry:null}
 ]})
 await server.listen()
 let browser
 try{
   const fallback='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
   browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||(fs.existsSync(fallback)?fallback:undefined)})
   const page=await browser.newPage({viewport:{width:1280,height:870}})
   const errors=[]
   page.on('pageerror',e=>errors.push(e.message))
   page.setDefaultTimeout(12000)
   await page.route('**/hr-ui',route=>route.fulfill({contentType:'text/html',body:'<meta name="viewport" content="width=device-width,initial-scale=1"><div id="app"></div><script type="module" src="/local-test.js"></script>'}))
   await page.goto('http://127.0.0.1:'+server.httpServer.address().port+'/hr-ui')
   const click=name=>page.getByRole('button',{name,exact:true}).first().click()
   const dialog=page.getByRole('dialog')
   const choose=async (container,label,option)=>{
     await container.locator('.v-select').filter({hasText:label}).first().locator('.v-field__append-inner').click()
     await page.getByRole('option',{name:option,exact:true}).first().click()
   }
   const multi=async(label,text)=>{
     await choose(dialog,label,text)
     await page.keyboard.press('Escape')
   }
   const save=async()=>{
     await click('保存')
     await dialog.waitFor({state:'hidden'})
   }
   const reclaim=dialog.getByLabel('允许配置免考用于回收考核')
   await click('编辑当前策略')
   assert.equal(await reclaim.isDisabled(),true)
   await choose(dialog,'免考站点','馒头')
   await page.keyboard.press('Escape')
   await dialog.getByText('允许配置免考用于回收考核',{exact:true}).click()
   assert.equal(await reclaim.isChecked(),true)
   await save()
   await click('刷新')
   assert.deepEqual(await page.evaluate(()=>window.saved.tasks[0].exempt_site_ids),[3])
   assert.equal(await page.evaluate(()=>window.saved.tasks[0].reclaim_exempt),true)
   await page.getByText('此下载器已配置免考').waitFor()
   await click('编辑当前策略')
   await choose(dialog,'下载器','TR')
   assert.equal(await reclaim.isChecked(),false)
   assert.equal(await dialog.locator('.v-select').filter({hasText:'免考站点'}).getByText('馒头').count(),0)
   await click('取消')
   await click('立即预览')
   assert.equal(await page.evaluate(()=>window.preview.task_id),'qb')
   await page.getByRole('tab',{name:'策略'}).click()
   await click('管理站点规则')
   await page.locator('.task-card').filter({hasText:'馒头'}).click()
   assert.equal(await page.getByText(/本人账号|最近成功读取|测试连接|未绑定/).count(),0)
   await page.locator('.policy-row').filter({hasText:'QB'}).getByText('可用于回收考核',{exact:true}).waitFor()
   await page.getByText(/已停用，保留免考配置/).waitFor()
   await click('设置免考')
   await multi('免考下载器','TransmissionX')
   await click('取消')
   await dialog.waitFor({state:'hidden'})
   assert.deepEqual(await page.evaluate(()=>window.saved.tasks[1].exempt_site_ids),[2])
   await click('设置免考')
   assert.equal(await dialog.locator('.v-select').filter({hasText:'免考下载器'}).getByText('TransmissionX').count(),0)
   await multi('免考下载器','TransmissionX')
   await save()
   await click('刷新')
   assert.deepEqual(await page.evaluate(()=>window.saved.tasks.map(t=>t.exempt_site_ids)),[[3],[2,3],[3],[2]])
   assert.ok(!await page.evaluate(()=>Object.hasOwn(window.saved.sites[2],'exempt_site_ids')))
   await page.locator('.policy-row').filter({hasText:'TransmissionX'}).click()
   await click('编辑当前策略')
   await dialog.locator('.v-select').filter({hasText:'免考站点'}).getByText('馒头',{exact:true}).waitFor()
   assert.equal(await reclaim.isChecked(),false)
   await click('取消')
   await page.locator('.site-summary').filter({hasText:'馒头'}).click()
   await click('新增站点规则')
   await choose(dialog,'已保存的站点','新站甲')
   await multi('免考下载器','QB')
   await choose(dialog,'已保存的站点','新站乙')
   assert.equal(await dialog.locator('.v-select').filter({hasText:'免考下载器'}).getByText('QB').count(),0)
   await click('取消')
   for (const [filter,name] of [['待本地达标 1','等待任务'],['已免考 1','免考任务'],['待核验 1','待核验任务']]){
     await click(filter)
     await page.getByText(name,{exact:true}).first().waitFor()
     assert.equal(await page.locator('.record-name').count(),1)
     await page.getByRole('tab',{name:'策略'}).click()
   }
   await page.getByRole('button',{name:'临期 0'}).waitFor()
   await page.getByRole('button',{name:'失败 0'}).waitFor()
   await page.locator('.task-card').filter({hasText:'CARPT'}).click()
   await click('测试连接')
   await page.getByText('只读测试成功').waitFor()
   await click('编辑当前策略')
   await page.getByRole('dialog').getByLabel('累计做种目标（小时）').fill('172')
   const stallLimit = page.getByRole('dialog').getByLabel('刷流停滞回收上限（MiB）')
   assert.equal(await stallLimit.inputValue(),'0')
   await stallLimit.fill('1')
   await page.getByRole('dialog').getByText(/1 MiB 暂未生效/).waitFor()
   await click('保存')
   await page.getByText('已保存',{exact:true}).waitFor()
   assert.equal(await page.evaluate(()=>window.saved.sites[0].seed_hours),172)
   assert.equal(await page.evaluate(()=>window.saved.sites[0].stall_reclaim_mib),1)
   await click('通用默认值')
   await page.getByRole('dialog').getByLabel('自动核验间隔（分钟）').fill('45')
   await page.getByText(/当前受影响站点为 CARPT/).waitFor()
   await click('取消')
   await page.locator('.task-card').filter({hasText:'观众'}).click()
   await page.getByText(/已读完本人记录/).waitFor()
   await click('编辑当前策略')
   await choose(dialog,'识别方式','种子详情优先')
   await choose(dialog,'核验方式','站点优先，本地兜底')
   const hours=dialog.getByLabel('详情缓存（小时）'), batch=dialog.getByLabel('每轮详情上限（条）')
   assert.equal(await hours.inputValue(),'168')
   assert.equal(await batch.inputValue(),'3')
   await hours.fill('721')
   await batch.fill('0')
   await click('保存')
   await page.getByText('请填 1 至 720 的整数',{exact:true}).waitFor()
   await page.getByText('请填 1 至 10 的整数',{exact:true}).waitFor()
   await hours.fill('24')
   await batch.fill('4')
   await click('保存')
   await dialog.waitFor({state:'hidden'})
   assert.deepEqual(await page.evaluate(()=>window.saved.sites.slice(1,2).map(x=>[x.detection,x.mode,x.detail_ttl_hours,x.detail_batch])),[['detail','prefer',24,4]])
   await page.getByText(/详情优先 · 每轮最多 4 条/).waitFor()
   await choose(page.locator('.workspace'),'已启用下载器','QB')
   await page.getByRole('textbox',{name:/完整 Hash/}).fill('f'.repeat(40))
   await click('只读核验')
   await page.getByText(/未见种子黑标/).waitFor()
   await page.getByText(/个人记录 · 考察中/).waitFor()
   assert.equal(await page.evaluate(()=>window.verified.site_id),2)
   await page.setViewportSize({width:360,height:820})
   await page.waitForTimeout(350)
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false)
   await click('编辑当前策略')
   await hours.waitFor()
   assert.equal(await dialog.evaluate(node=>node.scrollWidth>node.clientWidth),false)
   await click('取消')
   await click('全部记录')
   await page.getByText(/查看依据/).first().click()
   await page.getByText(/未见种子黑标/).waitFor()
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false)
   const table=page.locator('.records-card .v-table__wrapper')
   assert.equal(await table.evaluate(el=>el.scrollWidth>el.clientWidth),false)
   assert.ok(await table.locator('details').evaluate(el=>el.clientWidth)>200)
   await page.getByRole('tab',{name:'策略'}).click()
   await choose(page.locator('.task-rail'),'当前站点','馒头')
   await click('设置免考')
   await multi('免考下载器','QB')
   await save()
   assert.equal(await page.evaluate(()=>window.saved.tasks[0].reclaim_exempt),false)
   await page.locator('.policy-row').filter({hasText:'QB'}).click()
   await click('编辑当前策略')
   assert.equal(await reclaim.isDisabled(),true)
   assert.equal(await dialog.evaluate(el=>el.scrollWidth>el.clientWidth),false)
   await click('取消')
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false)
   await click('站点规则')
   await click('新增站点规则')
   await choose(dialog,'已保存的站点','新站甲')
   await multi('免考下载器','TransmissionX')
   await save()
   await click('刷新')
   assert.equal(await page.evaluate(()=>window.saved.sites.at(-1).site_id),4)
   assert.deepEqual(await page.evaluate(()=>window.saved.tasks[1].exempt_site_ids),[2,3,4])
   await page.locator('.policy-row').filter({hasText:'TransmissionX'}).getByText('配置免考',{exact:true}).waitFor()
   await click('移除当前配置')
   await click('移除')
   await dialog.waitFor({state:'hidden'})
   assert.deepEqual(await page.evaluate(()=>window.saved.tasks[1].exempt_site_ids),[2,3])
   assert.deepEqual(errors,[])
   console.log('H&R 助手桌面与手机页面通过，已核对双向免考、回收开关、范围、取消、站点增删、状态筛选、预览、站点只读测试、编辑保存、默认值影响列表、空表策略保存、详情限频和个人结论。')
 }finally{if(browser)await browser.close();await server.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
