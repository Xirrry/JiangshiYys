const {chromium,expect}=require('@playwright/test')
const path=require('path')
;(async()=>{
 const browser=await chromium.launch({channel:process.env.TEST_BROWSER||'msedge',headless:true})
 try {
  const page=await browser.newPage({viewport:{width:1280,height:800}})
  page.setDefaultTimeout(4500)
  page.on('pageerror',e=>console.error(e.message))
  await page.route('**/*',route=>{
   const url=new URL(route.request().url())
   if(url.host!=='fixture.local')return route.abort()
   return route.fulfill({path:path.join(__dirname,'../frontend/dist',url.pathname==='/'?'index.html':url.pathname)})
  })
  await page.addInitScript(()=>{
   const accounts=['甲','乙'].map(id=>({id,name:id,confirmed:true,short_id:id,server_id:1}))
   const plugins={items:[{id:'daily_assistant',installed:true,enabled:true}],task:{active:false}}
   const data={schemes:{basic:{name:'基础日常',tasks:[]}},history:[],plans:{},catalog:[{id:'d6',name:'地域鬼王',auto:true}],results:{}}
   window.pywebview={api:{
    update:async()=>({ok:true,data:{phase:'idle'}}),
    detach_tab:async()=>({ok:true,data:{pages:[],navigation:{pinned:['assistant']}}}),
    usage_consent:async()=>({ok:true,data:{accepted:true}}),
    snapshot:async()=>({config:{green_mode:false,accounts,pending:[],game:'fixture'},plugins,states:{甲:{running:true}},screens:[],logs:[],proxies:[],proxy_engine:{routes:{}},launches:{},updates:{phase:'idle'}}),
    task_checklist:async a=>({ok:true,data:a==='load'?{roles:[],day:'2026-12-16',week:'2026-12-14'}:[]}),
    plugins:async()=>({ok:true,data:plugins}),
    role_plans:async(a,p)=>{
     if(a==='detail')return {ok:true,data:{logs:[{text:'甲的日志'}]}}
     data.running??=[]
     if(a==='batch')data.running.push(...p.roles)
     if(a==='daily')data.running.push(p.role)
     if(a==='cancel')data.running=p.role?data.running.filter(r=>r!==p.role):[]
     data.active=data.running[0]
     if(a==='assign'||a==='add')for(const r of p.roles)data.plans[r]=p
     if(a==='scheme')data.schemes[p.scheme]=p
     return {ok:true,data:JSON.parse(JSON.stringify(data))}
    }
   }}
  })
  await page.goto('https://fixture.local/')
  await page.locator('[aria-label="日常助手"]').click()
  await page.locator('.running-roles button').click()
  const tab=t=>page.locator('.assistant-tabs').getByText(t,{exact:true}).click()
  await tab('任务方案')
  const panel=page.locator('.plan-panel')
  await panel.getByText('地域鬼王',{exact:true}).click()
  await panel.getByText('保存方案').click()
  await expect(panel.getByText('方案已保存')).toBeVisible()
  await panel.getByText('周常',{exact:true}).click()
  await expect(panel.getByText(/周常计划待接入/)).toBeVisible()
  await tab('角色分配')
  await expect(panel.locator('.person')).toHaveCount(0)
  await panel.getByText('＋ 添加角色').click()
  await panel.locator('.choices label').first().click()
  await panel.getByText('添加所选角色（1）').click()
  await expect(panel.locator('.person')).toHaveCount(1)
  await panel.locator('.person').click()
  await expect(panel.locator('.role-window')).toContainText('地域鬼王')
  await panel.locator('.role-window').getByText('运行日志').click()
  await expect(panel.locator('.role-window')).toContainText('甲的日志')
  await panel.locator('.role-window').getByText('关闭').click()
  await panel.getByText('启动一键日常（1）',{exact:true}).click()
  await panel.getByText('＋ 添加角色').click()
  await panel.locator('.choices label').first().click()
  await panel.getByText('添加所选角色（1）').click()
  await panel.getByText('启动一键日常（1）',{exact:true}).click()
  await expect(panel.getByText('停止本角色')).toHaveCount(2)
  await panel.getByText('停止本角色').last().click()
  await expect(panel.getByText('停止本角色')).toHaveCount(1)
  await panel.getByText('全部停止').click()
  await tab('运行记录')
  await expect(panel.getByText('暂无匹配的执行记录')).toBeVisible()
  console.log('登录计划界面测试通过')
 } finally {await browser.close()}
})()
