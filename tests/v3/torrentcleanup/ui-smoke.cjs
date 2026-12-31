const { createRequire } = require('node:module');
const pluginRequire = createRequire(require('node:path').resolve(__dirname, '../../../plugins.v3/torrentcleanup/package.json'));
const { chromium } = pluginRequire('playwright');
const path = require('node:path');
const projectRoot = process.env.TORRENTCLEANUP_SCREENSHOTS || require('node:fs').mkdtempSync(path.join(require('node:os').tmpdir(), 'torrentcleanup-ui-'));
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH,headless:true,args:['--no-sandbox']});
 const page=await browser.newPage({viewport:{width:1440,height:1000}});
 page.setDefaultTimeout(10000); const errors=[]; page.on('pageerror',e=>errors.push(e.message));
 page.on('console', m=>{ if(m.type()==='error') errors.push(m.text()) });
 await page.goto('http://127.0.0.1:5177/preview.html');
 await page.getByRole('heading',{name:'种子清理'}).waitFor(); console.log('loaded');
 await page.waitForTimeout(450);
 await page.screenshot({path:path.join(projectRoot, 'preview-desktop.png'),fullPage:true});
 if(await page.getByRole('button',{name:'执行本次计划'}).isEnabled()) throw Error('Disabled global execution must block action');
 await page.getByRole('button',{name:'编辑',exact:true}).click();
 await page.getByLabel('任务名称').fill('CarPT · 测试保存');
 await page.getByRole('tab',{name:'清理条件'}).click();
 await page.waitForTimeout(450);
 await page.screenshot({path:path.join(projectRoot, 'preview-editor.png'),fullPage:true});
 await page.getByRole('button',{name:'保存任务'}).click(); console.log('save clicked');
 await page.getByRole('heading',{name:'CarPT · 测试保存'}).waitFor();
 await page.getByRole('button',{name:'站点与保护'}).click();
 await page.getByRole('button',{name:/CarPT.*详情未适配/}).click();
 await page.getByRole('button',{name:'保存',exact:true}).click();
 await page.getByRole('button',{name:'站点与保护'}).waitFor();
 await page.setViewportSize({width:390,height:844});
 await page.waitForTimeout(450);
 await page.screenshot({path:path.join(projectRoot, 'preview-mobile.png'),fullPage:true});
 await page.getByRole('tablist',{name:'种子清理功能'}).getByRole('tab',{name:'辅种巡检'}).click()
 await page.getByRole('button',{name:'立即巡检'}).click()
 const chip = name => page.locator('.review-filter').filter({hasText:new RegExp('^\\s*'+name+'\\s*1\\s*$')})
 const duplicate = chip('重复持有')
 await duplicate.click()
 if(await duplicate.getAttribute('aria-pressed') !== 'true' || await page.getByText('示例独占辅种').isVisible())
   throw Error('重复持有筛选未生效')
 await duplicate.click()
 await page.getByText('示例独占辅种').waitFor()
 if(await duplicate.getAttribute('aria-pressed') !== 'false') throw Error('再次点击应取消筛选')
 await page.getByText('示例跨端任务').click()
 const ends = page.locator('.review-end:visible')
 await ends.nth(1).waitFor()
 const names = (await ends.allTextContents()).map(s=>s.replace(/\s+/g,''))
 if(names.length!==2 || !names.some(s=>/Transmission.*#276.*做种中.*未确认成功/.test(s))
   || !names.some(s=>/qBittorrent.*等待上传.*工作中，时间未知/.test(s)))
   throw Error('双端状态或上报证据不完整')
 await page.locator('.review').getByText('a'.repeat(40),{exact:false}).first().waitFor()
 for(const width of [1440,320,390]) {
   await page.setViewportSize({width,height:width>700?1000:844})
   await ends.first().scrollIntoViewIfNeeded()
   await page.locator('.review .v-expansion-panel--active').evaluate(async panel => {
     await Promise.allSettled(panel.getAnimations({subtree:true}).map(animation => animation.finished))
   })
   const [a,b] = await ends.evaluateAll(nodes=>nodes.map(el=>el.getBoundingClientRect().toJSON()))
   if(width>700 ? Math.abs(a.top-b.top)>2 || a.right>b.left+1 : b.top<a.bottom-1)
     throw Error('双端巡检排版错误：'+width)
   if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth ||
     [...document.querySelectorAll('.review-end,.review-entry,.review-filter')].some(el=>el.scrollWidth>el.clientWidth+1)))
     throw Error('巡检内容超宽：'+width)
   if(width>700 && a.width+b.width<width*.8) throw Error('双端未利用可用宽度')
   if(width!==320) await page.screenshot({path:path.join(projectRoot, 'preview-patrol-'+width+'.png'),fullPage:true})
 }
 await chip('遗留辅种').click()
 if(await page.getByText('已回收示例').isVisible()) throw Error('状态过滤不能混入已回收项')
 await page.getByText('示例独占辅种').click()
 await page.getByText('b'.repeat(40)).waitFor()
 await page.getByText(/qBittorrent.*2.00 GB.*最早复查/).waitFor()
 await page.getByRole('button',{name:'范围与策略',exact:true}).click()
 const orphanAuto=page.getByLabel('定时永久删除遗留辅种和独占文件')
 const savePatrol=page.getByRole('button',{name:'保存设置'})
 if(await page.getByLabel('失效检查 Cron').count()) throw Error('巡检页混入失效退种设置')
 if(await orphanAuto.count()) throw Error('未选择下载器不应出现自动回收开关')
 await page.locator('.v-select').filter({hasText:'遗留辅种下载器'}).locator('.v-field').click()
 await page.getByRole('option',{name:'qBittorrent'}).click()
 await page.getByText(/检查遗留辅种需要启用/).waitFor()
 if(await savePatrol.isEnabled()) throw Error('未使用 H&R 助手不能回收')
 const settings=page.getByRole('dialog')
 await settings.getByRole('button',{name:'前往共用范围'}).click()
 await page.getByText(/使用 H&R 助手的有效考核结果/).click()
 await page.getByText(/请限定遗留辅种所在/).waitFor()
 await settings.getByRole('tab',{name:'辅种巡检'}).click()
 const roots=page.locator('.v-combobox').filter({hasText:'遗留辅种下载目录'}).locator('input').first()
 await roots.fill('/media/downloads/Flow')
 await roots.press('Enter')
 await roots.press('Tab')
 if(await orphanAuto.isEnabled() || await orphanAuto.isChecked()) throw Error('未启用定时巡检不能自动回收')
 await page.getByText('定时巡检',{exact:true}).click()
 await page.getByText('定时永久删除遗留辅种和独占文件',{exact:true}).click()
 await page.getByText(/连续两轮定时巡检均通过/).waitFor()
 const retention=settings.getByLabel('最短保留时长（小时）')
 if(await retention.inputValue()!=='48') throw Error('遗留辅种默认保留期有误')
 await retention.fill('87601')
 await settings.getByText(/最短保留时长须为/).waitFor()
 if(await savePatrol.isEnabled()) throw Error('保留期越界应禁止保存')
 await retention.fill('72')
 await page.locator('.v-select').filter({hasText:'重复辅种来源'}).locator('.v-field').click()
 await page.getByRole('option',{name:'qBittorrent'}).click()
 const duplicateAuto = settings.getByLabel('定时退出重复辅种，保留文件')
 if(await duplicateAuto.isChecked()) throw Error('重复任务不应默认启用自动交接')
 const maxAge = settings.getByLabel('归档上报有效期（分钟）')
 await maxAge.fill('4')
 if(await savePatrol.isEnabled()) throw Error('不应接受超出范围的上报有效期')
 await maxAge.fill('60')
 await settings.getByText('定时退出重复辅种，保留文件',{exact:true}).click()
 if(!await orphanAuto.isChecked()) throw Error('编辑保留期不应更改自动回收授权')
 if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw Error('Orphan overflow')
 await page.getByText(/连续两轮定时巡检均通过/).scrollIntoViewIfNeeded()
 await page.waitForTimeout(350)
 await page.screenshot({path:path.join(projectRoot,'preview-orphan-mobile.png'),fullPage:true})
 await savePatrol.click()
 await settings.waitFor({state:'hidden'})
 await page.getByText(/总开关关闭，自动回收未运行/).waitFor()
 await page.getByText(/至少保留 72 小时.*闲置至少 48 小时/).waitFor()
 await page.getByRole('button',{name:'范围与策略',exact:true}).click()
 if(!await orphanAuto.isChecked()) throw Error('遗留辅种授权回读错误')
 if(await retention.inputValue()!=='72') throw Error('遗留辅种保留期回读错误')
 if(!await duplicateAuto.isChecked() || await maxAge.inputValue()!=='60') throw Error('重复任务授权或上报有效期回读失败')
 await retention.fill('0')
 await page.getByText('定时巡检',{exact:true}).click()
 if(await orphanAuto.isChecked() || await duplicateAuto.isChecked()) throw Error('关闭定时巡检须取消自动回收和交接授权')
 await savePatrol.click()
 await settings.waitFor({state:'hidden'})
 await page.getByText(/额外保留期已关闭.*闲置至少 48 小时/).waitFor()
 await page.getByRole('tablist',{name:'种子清理功能'}).getByRole('tab',{name:'旧版回收'}).click()
 await page.getByText(/本次核验结果会保留，供定时复查/).waitFor()
 await page.getByRole('button',{name:'预览回收'}).click()
 await page.getByRole('button',{name:'范围与策略',exact:true}).click()
 if(await settings.getByRole('tab',{name:'旧版回收'}).getAttribute('aria-selected')!=='true') throw Error('当前策略定位错误')
 await settings.getByLabel('宽限期（至少 24 小时）').fill('96')
 await savePatrol.click()
 await settings.waitFor({state:'hidden'})
 await page.getByRole('tablist',{name:'种子清理功能'}).getByRole('tab',{name:'失效退种'}).click()
 const preview=page.getByRole('button',{name:'预览退种'})
 if(await preview.isEnabled()) throw Error('退种不能默认选择所有站点')
 await page.getByRole('button',{name:'范围与策略',exact:true}).click()
 const auto=page.getByLabel('定时核实后自动退出任务，保留文件')
 if(await auto.isEnabled() || await auto.isChecked()) throw Error('退种须独立授权')
 await page.getByText('定时核对失效种子',{exact:true}).click()
 const saveReview=page.getByRole('button',{name:'保存设置'})
 await page.getByText(/请明确选择至少一个/).waitFor()
 if(await saveReview.isEnabled()) throw Error('未选站点不能启用')
 await page.locator('.v-select').filter({hasText:'失效核验站点'}).locator('.v-field').click()
 await page.getByRole('option',{name:'示例站点'}).click()
 await page.keyboard.press('Escape')
 await page.getByText('定时核实后自动退出任务，保留文件',{exact:true}).click()
 await page.getByText(/定时检查至少两次/).waitFor()
 const warning=settings.getByText(/自动退种未联动 H&R 助手/)
 if(await warning.count()) throw Error('开启 H&R 时不应显示本地退种提醒')
 await settings.getByRole('tab',{name:'共用范围'}).click()
 await settings.getByText(/使用 H&R 助手的有效考核结果/).click()
 await warning.waitFor()
 await settings.getByRole('tab',{name:'失效退种'}).click()
 if(!await auto.isChecked()) throw Error('关闭 H&R 不应改写自动退种授权')
 await settings.getByRole('tab',{name:'共用范围'}).click()
 await settings.getByText(/使用 H&R 助手的有效考核结果/).click()
 await warning.waitFor({state:'hidden'})
 await settings.getByRole('tab',{name:'失效退种'}).click()
 if(!await auto.isChecked()) throw Error('重新开启 H&R 不应改写自动退种授权')
 await page.getByText('定时核对失效种子',{exact:true}).click()
 if(await auto.isChecked()) throw Error('停用定时检查应撤销自动退种')
 await saveReview.click()
 await settings.waitFor({state:'hidden'})
 await preview.click()
 await page.getByText('失效核验示例').click()
 await page.getByText(/两个 Tracker 均未注册/).waitFor()
 await page.getByText(/已核验 1 次/).waitFor()
 await page.waitForTimeout(450)
 await page.screenshot({path:path.join(projectRoot, 'preview-retirement.png'),fullPage:true})
 const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
 await page.setViewportSize({width:1440,height:1000})
 await page.getByRole('button',{name:'范围与策略',exact:true}).click()
 if(await auto.isChecked()) throw Error('退种设置回读有误')
 if(await page.getByLabel('最短复核间隔（小时）').inputValue() !== '6') throw Error('默认复核间隔有误')
 await page.waitForTimeout(450)
 await page.screenshot({path:path.join(projectRoot,'preview-retirement-settings.png'),fullPage:true})
 await settings.getByRole('tab',{name:'旧版回收'}).click()
 if(await settings.getByLabel('宽限期（至少 24 小时）').inputValue()!=='96') throw Error('保存其他页覆盖了旧版配置')
 await settings.getByRole('tab',{name:'辅种巡检'}).click()
 await settings.getByText('/media/downloads/Flow',{exact:true}).waitFor()
 if(await retention.inputValue()!=='0') throw Error('跨页保存不应重置已关闭的保留期')
 if(await orphanAuto.isChecked()) throw Error('切换页签不应重新开启自动回收')
 await page.waitForTimeout(350)
 await page.screenshot({path:path.join(projectRoot,'updated-patrol.png'),fullPage:true})
 console.log(JSON.stringify({errors,mobileOverflow:overflow,checks:['preview','disabled execution','edit task','save task','edit settings','save settings','mobile','patrol filters+dual layout','orphan preview+scope+toggle','save review','archive','unregistered']}));
 await browser.close();
 if(errors.length||overflow) process.exit(1);
})().catch(e=>{console.error(e);process.exit(1)});
