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
 const tasks=Array.from({length:45},(_,i)=>({id:'d'+i,name:'日常任务 '+i,period:'daily',status:'todo',enabled:true,detail:'当前进度 0 / 5',priority:'normal'}));
 const roles=Array.from({length:45},(_,i)=>({key:'role'+i,name:'角色 '+i,server:'测试区',tasks}));
 window.pywebview.api.task_checklist=async a=>({ok:true,data:a==='reminders'?[]:{roles,day:'2026-11-23',week:'2026-11-23'}});
 const goods=Array.from({length:50},(_,i)=>({key:String(i),product:411,name:'兑换道具 '+i,shop:'勋章商店',cycle:'weekly',bought:0,limit:1,remaining:1,quantity:1,costs:[]}));
 window.pywebview.api.weekly_shops=async a=>({ok:true,data:a==='windows'?[]:{roles:{one:{key:'one',name:'测试角色',server:'测试区',at:'2026-11-23T01:00:00',week:'2026-11-23',goods}},visible:goods.map(g=>g.key)}});
 const bounty={ok:true,day:'2026-11-23',roles:[{key:'one',name:'悬赏角色',server:'测试区',captured_at:'2026-11-23T01:00:00',tasks:Array.from({length:40},(_,i)=>({uid:'b'+i,name:'悬赏任务 '+i,category:'普通',round:'evening',rewards:[],participants:[]}))}]};
 window.pywebview.api.bounty_tasks=async a=>a==='windows'?{ok:true,windows:[]}:a==='launch_matches'?{ok:true,data:{}}:bounty;
 const shopGoods=Array.from({length:60},(_,i)=>({name:'神秘的符咒 '+i,product:490001,quantity:1,remaining:1,status:'available',flowers:0,rate:1,costs:[{currency:900001,amount:100}]}));
 window.pywebview.api.mystery_shop=async a=>({ok:true,data:a==='windows'?[]:{roles:{one:{role:{name:'商店角色',server:'测试区'},expires_at:Date.now()/1000+3600,captured_at:Date.now()/1000,shops:[{own:true,level:1,goods:shopGoods}]}}}});
 window.pywebview.api.blue_mail=async a=>({ok:true,data:a==='records'?[]:{roles:[],revision:0}});
});
await page.goto('http://127.0.0.1:5194');const navigate=async name=>page.locator('.nav-item').filter({hasText:name}).click();
async function scrollAndCheck(locator,header,label){
 await expect(locator).toBeVisible();const before=await header.boundingBox();
 const stats=await locator.evaluate(e=>{const max=e.scrollHeight-e.clientHeight;e.scrollTop=250;return {max,top:e.scrollTop,height:e.clientHeight}});
 if(stats.max<100||stats.top<100||stats.height<65)throw Error(label+' not internally scrollable '+JSON.stringify(stats));
 const after=await header.boundingBox();if(Math.abs(before.y-after.y)>1)throw Error(label+' moved header');
 if(await page.evaluate(()=>document.documentElement.scrollTop||document.body.scrollTop))throw Error(label+' scrolled outer frame');
}
for(const width of [1466,1100,850]){
 await page.setViewportSize({width,height:width===850?650:850});await navigate('日常清单');await page.getByRole('button',{name:'全部角色',exact:true}).click();
 await scrollAndCheck(page.locator('.overview-table'),page.locator('.checklist>.workspace-header'),'overview');
 await page.getByRole('button',{name:'每日任务',exact:true}).click();
 await scrollAndCheck(page.locator('.task-list'),page.locator('.task-panel>.heading'),'tasks');
 await expect(page.locator('.role-scroll')).toHaveJSProperty('scrollTop',0);
 await scrollAndCheck(page.locator('.role-scroll'),page.locator('.role-nav-head'),'roles');
 if(await page.locator('.task-list').evaluate(e=>e.scrollTop)!==250)throw Error('Sidebar altered task scroll');
 if(width===1466)await page.screenshot({path:path.join(out,'split-checklist.png')});
 await page.getByRole('button',{name:'周商店',exact:true}).click();await scrollAndCheck(page.locator('.shop-scroll'),page.locator('.checklist>.workspace-header'),'weekly shops');
 await navigate('每日悬赏');const bounty=page.frameLocator('iframe[title="每日悬赏"]');await scrollAndCheck(bounty.locator('#records'),bounty.locator('.workspace-header'),'bounty');
 if(await bounty.locator('body').evaluate(e=>e.scrollTop))throw Error('Bounty body scroll');
 await navigate('神秘商店');const shop=page.frameLocator('iframe[title="神秘商店"]');await scrollAndCheck(shop.locator('#content'),shop.locator('.workspace-header'),'mystery shop');if(await shop.locator('body').evaluate(e=>e.scrollTop))throw Error('Shop body scroll');
}
if(errors.length)throw Error(errors.join('\n'));console.log('PASS independent role/task scrolling, fixed headings/actions, overview/shop/bounty result scrolling, zero outer-frame scroll at 1466/1100/850');console.log(path.join(out,'split-checklist.png'));
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
