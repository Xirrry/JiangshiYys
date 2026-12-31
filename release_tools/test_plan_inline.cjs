const {chromium,expect}=require('@playwright/test')
const path=require('path')
;(async()=>{
 const browser=await chromium.launch({channel:process.env.TEST_BROWSER||'msedge',headless:true})
 let page;try {
  page=await browser.newPage({viewport:{width:1280,height:800}})
  page.setDefaultTimeout(4500)
  page.setDefaultNavigationTimeout(8000)
  const errors=[];page.on('pageerror',e=>errors.push(e.message))
  await page.route('**/*',route=>{
   const url=new URL(route.request().url())
   if(url.host!=='fixture.local')return route.abort()
   return route.fulfill({path:path.join(__dirname,'../frontend/dist',url.pathname==='/'?'index.html':url.pathname)})
  })
  await page.addInitScript(()=>{
   const accounts=['甲','乙'].map(id=>({id,name:id,confirmed:true,short_id:id,server_id:1}))
   window.saved=[]
   window.calls=[]
   const ok=data=>({ok:true,data})
   window.pywebview={api:{
    running_windows:async()=>ok({windows:[],screens:[]}),
    regular_launch:async()=>{window.calls.push('regular');await new Promise(r=>window.finishStatus=r);return ok({active:true})},
    group_frames:async()=>{window.calls.push('groups');return ok({visible:false})},
    scheme_layout:async()=>{window.calls.push('layout');return ok({settings:{}})},
    usage_consent:async()=>({ok:true,data:{accepted:true}}),
    snapshot:async()=>({config:{ui_preferences:JSON.parse(localStorage.getItem('mockPrefs')||'{}'),green_mode:true,accounts,pending:[],game:'fixture',layout_plans:{测试:{roles:['甲','乙'],settings:{},windows:{}}}},states:{},screens:[{id:'screen',work:[0,0,1920,1080]}],logs:[],proxies:[],launches:{},updates:{phase:'idle'}}),
    update:async()=>({ok:true,data:{phase:'idle'}}),
    command:async(a,p)=>{
      if(a==='appearance')localStorage.setItem('mockPrefs',JSON.stringify(p))
      if(a==='save_plan'){window.saved.push(p);await new Promise(resolve=>setTimeout(resolve,300))}
      return {ok:true,data:a==='preview'?{rects:{},work:[0,0,1920,1080],frame:[0,0]}:{current_valid:true,candidates:[]}}
    }
   }}
  })
  await page.goto('https://fixture.local/')
  const fields=page.locator('.plan-pref-grid select')
  await expect(fields).toHaveCount(3,{timeout:3000})
  for(const skin of ['dawn','paper','mist','bamboo','ink']){
   await page.evaluate(s=>document.documentElement.dataset.skin=s,skin)
   for(const width of [1024,1280,1920,2560,3840]){
    await page.setViewportSize({width,height:Math.max(720,Math.round(width*9/16))})
    const dims=await page.locator('.plan-window-policy>div,.plan-pref-grid').evaluateAll(nodes=>nodes.map(n=>[n.clientWidth,n.scrollWidth,n.clientHeight]))
    expect(dims).toHaveLength(2)
    if(width===1280){
     console.log(skin,dims)
     for(const selector of ['.plan-window-policy label','.plan-pref-grid select']){
      const tops=await page.locator(selector).evaluateAll(nodes=>nodes.map(n=>Math.round(n.getBoundingClientRect().top)))
      expect(tops).toHaveLength(3)
      expect(new Set(tops).size).toBe(1)
     }
    }
    for(const [w,scroll] of dims){expect(w).toBeGreaterThan(0);expect(scroll).toBeLessThanOrEqual(w+1)}
   }
  }
  await page.setViewportSize({width:1280,height:800})
  await fields.first().selectOption({index:1})
  await page.waitForFunction(()=>window.saved.length>0)
  await fields.nth(1).selectOption({index:2})
  await page.waitForFunction(()=>window.saved.length===2)
  expect(await page.evaluate(()=>window.saved.at(-1).game_preferences)).toEqual({mute_all:true,skip_intro:false,lowest_graphics:null})
  await page.locator('.game-global-entry').click()
  await expect(page.locator('.game-pref-dialog')).toBeVisible()
  await page.locator('.game-pref-dialog').locator('..').getByText('取消',{exact:true}).click()
  await page.locator('[aria-label="运行窗口"]').first().click()
  await page.waitForFunction(()=>!!window.finishStatus)
  await page.locator('[aria-label="启动方案"]').first().click()
  await expect(fields).toHaveCount(3)
  await page.evaluate(()=>window.finishStatus())
  await page.waitForTimeout(1300)
  expect(await page.evaluate(()=>window.calls)).toEqual(['regular'])
  const nav=page.locator('.shell>.sidebar')
  for(const [skin,name] of Object.entries({paper:'暖纸',bamboo:'竹青',mist:'雾蓝',ink:'墨夜',dawn:'晨雾'})){
   await nav.locator('[aria-label="设置"]').click()
   await page.locator('.settings-tabs').getByText('外观',{exact:true}).click()
   await page.getByLabel(name+'配色').click()
   await expect(page.locator('html')).toHaveAttribute('data-skin',skin)
   for(const top of [false,true]){
    const button=page.locator('.nav-position').getByText(top?'顶部':'侧边',{exact:true})
    await button.click()
    await expect(button).toHaveAttribute('aria-pressed','true')
    const rect=await nav.boundingBox(), panel=await page.locator('.settings-inline').boundingBox()
    expect(top?rect.width:rect.height).toBe(top?1280:skin==='dawn'?770:800)
    expect(top?panel.y:panel.x).toBeGreaterThanOrEqual((top?rect.height:rect.width)-1)
    if(!top)continue
    await nav.locator('[aria-label="启动方案"]').click()
    await expect(fields).toHaveCount(3)
    for(const width of [1024,1280,1920]){
     await page.setViewportSize({width,height:800})
     const main=await page.locator('.shell>.main:visible').first().boundingBox()
     expect(main.x).toBe(0)
     expect(main.y).toBeGreaterThanOrEqual(rect.height)
     expect(main.y+main.height).toBeLessThanOrEqual(801)
    }
    await page.setViewportSize({width:1280,height:800})
   }
   console.log('navigation',skin)
  }
  await page.reload()
  await expect(fields).toHaveCount(3)
  await expect(page.locator('.shell')).toHaveClass(/nav-top/)
  expect(errors).toEqual([])
  console.log('PASS')
 }catch(e){console.error((await page.locator('body').innerText()).slice(0,200));throw e}finally{await browser.close()}
})()
