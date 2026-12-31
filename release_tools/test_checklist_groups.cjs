const fs=require('fs'),path=require('path');
const {chromium,expect}=require('@playwright/test');
const root=path.resolve(__dirname,'..'),out=path.join(root,'test-results','live-canvas-'+Date.now());fs.mkdirSync(out,{recursive:true});
(async()=>{const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});try{
const page=await browser.newPage({viewport:{width:1466,height:974}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.addInitScript(()=>{
const wins=[{id:'1:10',pid:1,stamp:'10',title:'演示角色甲 · 测试区',rect:[100,100,400,300]},{id:'2:20',pid:2,stamp:'20',title:'演示角色乙 · 测试区',rect:[900,100,400,300]}],screens=[{id:'screen',work:[0,0,1920,1080],primary:true}];
const unified={enabled:false,screen:'screen',width:400,height:300,columns:3,gap:8,padding:8,new_row:true,shrink_new:false};for(const [i,w] of wins.entries()){w.plan=i?'方案乙':'方案甲';w.plan_color=i?'#578376':'#A6753B'}window.schemeApplies=0;window.moveCalls=[];window.wins=wins;window.activeMoves=0;window.maxMoves=0;
window.pywebview={api:{snapshot:async()=>({config:{unified_layout:unified,game:'fixture',accounts:[{id:'a',name:'角色甲',nickname:'角色甲',confirmed:true},{id:'b',name:'角色乙',confirmed:true}],pending:[],layout_plans:{测试方案:{roles:['a','b'],settings:{mode:'自定义坐标',width:400,height:300,aspect:false},windows:{a:{x:100,y:100,width:400,height:300},b:{x:900,y:100,width:400,height:300}}}},window_profiles:{}},states:{a:{running:true,pid:1,stamp:'10'},b:{running:false}},screens,logs:[],proxies:[],proxy_engine:{routes:{}},launches:{},updates:{phase:'idle'},source_root:'fixture'}),
command:async(a,p)=>({ok:true,data:a==='preview'?{rects:Object.fromEntries(p.ids.map(id=>{const v=p.profiles[id]||{x:100,y:100,width:400,height:300};return [id,[v.x,v.y,v.width,v.height]]})),work:[0,0,1920,1080],frame:[0,0]}:a==='detect_game'?{current_valid:true,candidates:[]}:{}}),update:async()=>({ok:true,data:{phase:'idle'}}),
scheme_layout:async(a,p={})=>{if(a==='status')return {ok:true,data:{settings:unified,warning:''}};if(a==='settings'){Object.assign(unified,p);return {ok:true,data:{settings:unified,warning:''}}}if(a==='preview')return {ok:true,data:{shrink:!!window.mustShrink,count:wins.length,windows:JSON.parse(JSON.stringify(wins))}};if(a==='apply'){window.schemeApplies++;window.shrinkAllowed=p.allow_shrink;return {ok:true,data:{results:wins.map(w=>({id:w.id,ok:true}))}}}return {ok:true,data:{}}},bounty_tasks:async(a,p={})=>{
 const history={ok:true,day:'2026-11-21',roles:[{key:'test',name:'悬赏测试角色',server:'测试区',captured_at:'2026-11-21T12:00:00+08:00',tasks:[{uid:'test1',name:'协作测试',category:'协作',round:'morning',finished:false,claimed:false,current:0,target:2,participants:[{label:'self',monster:'蝴蝶精',current:0,target:9},{label:'friend',monster:'天邪鬼青',current:0,target:6}],rewards:[{item_id:900002,name:'勾玉',count:30},{item_id:900003,name:'体力',count:30},{item_id:900001,name:'金币',count:10000},{item_id:960100,name:'鲜鱼',count:1},{item_id:960109,name:'排骨',count:1},{item_id:900173,name:'随机低级碎片',count:null},{item_id:900174,name:'随机中级碎片',count:null},{item_id:900175,name:'随机高级碎片',count:null}]}]}]};
 history.roles[0].tasks.push({...history.roles[0].tasks[0],uid:'share',name:'分享测试',category:'分享',participants:[],monster:'雨女'});
 if(a==='windows')return {ok:true,windows:[{id:'1:10',title:'悬赏测试窗口'}]};
 if(a==='read'){window.bountyTarget=p.target;return {ok:true,results:[{ok:true,count:1}],history}}
 return history;
},group_frames:async a=>{if(a==='show')window.groupVisible=true;if(a==='hide')window.groupVisible=false;return {ok:true,data:{visible:!!window.groupVisible,groups:1,error:''}}},regular_launch:async()=>({ok:true,data:{active:false,done:0,total:0,results:[]}}),
running_windows:async(a,p)=>{if(a==='list')return {ok:true,data:{windows:JSON.parse(JSON.stringify(wins)),screens}};
if(a==='preview')return {ok:true,data:{rects:Object.fromEntries(p.windows.map((w,i)=>[w.id,[300+i*30,300-i*30,400,300]]))}};
if(a==='place'){window.activeMoves++;window.maxMoves=Math.max(window.maxMoves,window.activeMoves);window.moveCalls.push(JSON.parse(JSON.stringify(p)));await new Promise(r=>setTimeout(r,90));for(const w of p.windows){const actual=wins.find(x=>x.id===w.id);if(actual)actual.rect=p.rects[w.id]}window.activeMoves--;return {ok:true,data:{results:p.windows.map(w=>({id:w.id,ok:true}))}}}
if(a==='close'){for(const w of p.windows){const i=wins.findIndex(x=>x.id===w.id);if(i>=0)wins.splice(i,1)}}return {ok:true,data:{results:(p.windows||[]).map(w=>({id:w.id,ok:true}))}}},blue_mail:async()=>({ok:true,data:{roles:[],revision:0}})}};
});
await page.addInitScript(()=>{
 const roles=[{key:'one',name:'昔乃',server:'循光世',group_id:'main',tasks:[]},{key:'two',name:'白小二',server:'循光世',group_id:'main',tasks:[]},{key:'three',name:'桃小一',server:'庭中酌',group_id:'',tasks:[]}];
 let groups=[{id:'main',name:'常玩',collapsed:false},{id:'',name:'未分组',collapsed:false}];let counter=0;
 const saved=JSON.parse(localStorage.getItem('group-fixture')||'null');if(saved){groups=saved.groups;for(const role of roles)role.group_id=saved.members[role.key]||''}
 window.pywebview.api.task_checklist=async(a,p)=>{
  if(a==='reminders')return {ok:true,data:[]};
  if(a==='groups'){
   if(p.action==='create')groups.splice(groups.length-1,0,{id:'new'+(++counter),name:p.name,collapsed:false});
   if(p.action==='rename')groups.find(g=>g.id===p.id).name=p.name;
   if(p.action==='assign')roles.find(r=>r.key===p.role).group_id=p.id;
   if(p.action==='toggle')groups.find(g=>g.id===p.id).collapsed=p.collapsed;
   if(p.action==='collapse_all')groups.forEach(g=>g.collapsed=p.collapsed);
   if(p.action==='remove'){groups=groups.filter(g=>g.id!==p.id);roles.filter(r=>r.group_id===p.id).forEach(r=>r.group_id='')}
   localStorage.setItem('group-fixture',JSON.stringify({groups,members:Object.fromEntries(roles.map(r=>[r.key,r.group_id]))}));
  }
  return JSON.parse(JSON.stringify({ok:true,data:{roles,groups,day:'2026-11-22',week:'2026-11-16'}}));
 };
});
await page.goto('http://127.0.0.1:5194');const nav=page.locator('.nav-item').filter({hasText:'日常清单'});await nav.click();
await expect(page.locator('[data-role-key]')).toHaveCount(3);
await page.locator('.overview-group button').filter({hasText:'常玩'}).click();await expect(page.locator('[data-role-key]')).toHaveCount(1);
await page.getByRole('button',{name:'每日任务',exact:true}).click();await expect(page.locator('.nav-group-toggle').filter({hasText:'常玩'})).toHaveAttribute('aria-expanded','false');await expect(page.locator('.role-scroll').getByRole('button',{name:/昔乃/})).toHaveCount(0);
await page.getByLabel('搜索清单角色',{exact:true}).fill('昔乃');await expect(page.locator('.role-scroll').getByRole('button',{name:/昔乃/})).toBeVisible();await page.getByLabel('搜索清单角色',{exact:true}).fill('');
await page.getByRole('button',{name:'分组管理',exact:true}).click();await page.getByLabel('新分组名称',{exact:true}).fill('养成号');await page.getByRole('button',{name:'新建分组',exact:true}).click();
await page.getByLabel('桃小一所在分组',{exact:true}).selectOption({label:'养成号'});await expect(page.getByLabel('桃小一所在分组',{exact:true})).toHaveValue('new1');
await page.getByLabel('重命名分组 养成号',{exact:true}).fill('小号');await page.getByLabel('重命名分组 养成号',{exact:true}).press('Tab');await expect(page.getByLabel('重命名分组 小号',{exact:true})).toBeVisible();
await page.getByRole('button',{name:'展开全部',exact:true}).click();await page.getByRole('button',{name:'完成分组',exact:true}).click();await page.getByRole('button',{name:'全部角色',exact:true}).click();await expect(page.locator('.overview-group')).toHaveCount(2);
await page.screenshot({path:path.join(out,'role-groups.png'),fullPage:true});
await page.reload();await nav.click();await expect(page.locator('.overview-group').filter({hasText:'小号'})).toBeVisible();await expect(page.locator('[data-role-key="three"]')).toBeVisible();
await page.getByRole('button',{name:'分组管理',exact:true}).click();await page.locator('.group-names>div').filter({has:page.getByLabel('重命名分组 小号',{exact:true})}).getByRole('button',{name:'移除分组',exact:true}).click();await expect(page.getByLabel('桃小一所在分组',{exact:true})).toHaveValue('');
for(const width of [1100,850]){await page.setViewportSize({width,height:800});if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('Group editor overflow '+width)}
if(errors.length)throw Error(errors.join('\n'));console.log('PASS group create/rename/assign/remove, cross-view collapse, search reveals collapsed roles, reload persistence and responsive editor');console.log(path.join(out,'role-groups.png'));
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
