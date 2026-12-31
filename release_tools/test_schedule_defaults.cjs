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
 const shop=(id,name,icon,priority='normal')=>({id,name,icon,priority,status:'todo',period:'weekly',enabled:true,category:'shop',detail:'本周剩余',available:true});
 const role={key:'one',name:'昔乃',server:'循光世',tasks:[{id:'d7',name:'阴界之门',period:'daily',enabled:true,priority:'normal',available:false,status:'unavailable',detail:'周五至周日开放 · 今日未开放'},
 shop('a','神龛 · 御行达摩',411),shop('b','勋章商店 · 御行达摩',411),shop('c','荣誉商店 · 蓝票',490001),shop('d','勋章商店 · 蓝票',490001),shop('e','寮商店 · 黑碎礼包',434111,'important'),shop('f','荣誉商店 · 御行达摩碎片',434111),shop('g','寮商店 · 蓝票',490001),shop('h','千物宝库 · 蓝票',490001),shop('i','千物宝库 · 御行达摩碎片',434111),shop('pact_shop_souls','契灵商店 · 100御魂兑换',0)]};
 window.pywebview.api.task_checklist=async a=>({ok:true,data:a==='reminders'?[]:{roles:[role],day:'2026-11-23',week:'2026-11-23'}});
});
await page.goto('http://127.0.0.1:5194');await page.locator('.nav-item').filter({hasText:'日常清单'}).click();await expect(page.locator('[data-role-key="one"] td').nth(1)).toContainText('暂无提醒任务');
await page.locator('[data-role-key="one"] .role-link').click();await expect(page.locator('[data-task-id="d7"]')).toContainText('未开放');await expect(page.locator('[data-task-id="d7"] select')).toHaveCount(0);await expect(page.locator('.completion')).toContainText('0 / 0');
await page.getByRole('button',{name:'每周任务',exact:true}).click();const names=await page.locator('.task-name strong').allTextContents();const shops=names.map(n=>n.split(' · ')[0]);
for(const name of new Set(shops)){const positions=shops.flatMap((s,i)=>s===name?[i]:[]);if(positions.at(-1)-positions[0]+1!==positions.length)throw Error('Shop split: '+name)}
await expect(page.locator('.task-row').first()).toContainText('勋章商店');await page.screenshot({path:path.join(out,'shop-group-order.png'),fullPage:true});
if(errors.length)throw Error(errors.join('\n'));console.log('PASS closed task excluded from counts with visible closed status, shops remain adjacent despite priority/product differences');console.log(path.join(out,'shop-group-order.png'));
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
