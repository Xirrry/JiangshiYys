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
 const task=(category,name,item_id,reward)=>({uid:name,name,category,round:'morning',finished:false,claimed:false,current:0,target:9,monster:name,participants:category==='协作'?[{label:'self',monster:'蝴蝶精',current:0,target:9},{label:'friend',monster:'天邪鬼青',current:2,target:6}]:[],rewards:[{item_id,name:reward,count:30}]});
 const history={ok:true,day:'2026-11-21',roles:[{key:'a',name:'秋日来信',server:'黄金爪',captured_at:'2026-11-21T13:00:00+08:00',tasks:[task('协作','蝴蝶青鬼',900002,'勾玉'),task('分享','现世妖怪',900003,'体力'),task('普通','跳跳哥哥',900001,'金币')]},{key:'b',name:'月下听风',server:'循光世',captured_at:'2026-11-21T13:00:00+08:00',tasks:[task('分享','雨女',960100,'鲜鱼'),task('普通','提灯小僧',900001,'金币')]}]};
 window.pywebview.api.bounty_tasks=async(a,p={})=>a==='windows'?{ok:true,windows:[{id:'1:10',title:'演示窗口'}]}:a==='read'?{ok:true,results:[{ok:true}],history}:history;
 const good=(name,product,flowers=0,quantity=1)=>({name,product,flowers,quantity,costs:[{currency:900002,amount:40,original:50}],rate:.8,special:true,remaining:2,status:'available'});
 const role=(name,server,goods)=>({role:{name,server},captured_at:Date.now()/1000,expires_at:Date.now()/1000+3600,shops:[{own:true,index:0,level:5,goods},{own:false,index:1,level:4,goods:[good('四星太鼓',200034,2)]}]});
 const state={roles:{a:role('秋日来信','黄金爪',[good('御行达摩(碎片)',434111,2,3),good('神秘的符咒',490001,1,2),good('樱饼',900273)]),b:role('月下听风','循光世',[good('三星太鼓',200033,1),good('大蛇的逆鳞',900217,0,50),good('逢魔之魂',900218,0,20)])},errors:[]};
 window.pywebview.api.mystery_shop=async(a,p={})=>({ok:true,data:a==='windows'?[{id:'1:10',title:'演示窗口'}]:state});
});
await page.goto('http://127.0.0.1:5194');
await page.getByRole('button',{name:'每日悬赏',exact:false}).click();
const bounty=page.frameLocator('iframe[title="每日悬赏"]');
await expect(bounty.locator('.task')).toHaveCount(5);
for(const view of ['cards','list','focus']){
 await bounty.locator(`[data-bounty-view="${view}"]`).click();
 await expect(bounty.locator('body')).toHaveAttribute('data-view',view);
 await expect(bounty.locator('.task')).toHaveCount(5);
 await expect(bounty.locator('.target-name').first()).toContainText('蝴蝶精');
 await page.screenshot({path:root+`/test-results/bounty-view-${view}.png`,fullPage:true});
}
await expect(bounty.locator('.focus-section')).toHaveCount(4);
await expect(bounty.locator('.task-context').first()).toContainText('秋日来信');
await bounty.locator('#filter-type').selectOption('分享');await expect(bounty.locator('.task')).toHaveCount(2);
await bounty.locator('[data-bounty-view="list"]').click();await expect(bounty.locator('.task')).toHaveCount(2);
await bounty.locator('#reset-filters').click();await expect(bounty.locator('.task')).toHaveCount(5);
await page.getByRole('button',{name:'神秘商店',exact:false}).click();
const shop=page.frameLocator('iframe[title="神秘商店"]');
await expect(shop.locator('#source')).toHaveValue('own');
await shop.locator('#source').selectOption('all');
for(const view of ['cards','list','focus']){
 await shop.locator(`[data-shop-view="${view}"]`).click();
 await expect(shop.locator('body')).toHaveAttribute('data-view',view);
 await expect(shop.locator('.good')).toHaveCount(view==='focus'?7:8);
 await page.screenshot({path:root+`/test-results/shop-view-${view}.png`,fullPage:true});
}
await expect(shop.locator('.focus-group')).toHaveCount(5);
await expect(shop.locator('.item-context').first()).toContainText('秋日来信');
await shop.locator('#focus').selectOption('taiko');await expect(shop.locator('.good')).toHaveCount(3);
await shop.locator('[data-shop-view="list"]').click();await expect(shop.locator('.good')).toHaveCount(3);
await shop.locator('#focus').selectOption('all');
for(const width of [1120,900]){
 await page.setViewportSize({width,height:800});
 for(const [frame,key] of [[shop,'shop'],[bounty,'bounty']]){
  await page.getByRole('button',{name:key==='shop'?'神秘商店':'每日悬赏',exact:false}).click();
  for(const view of ['cards','list','focus']){
   await frame.locator(`[data-${key}-view="${view}"]`).click();
   const overflow=await frame.locator('body').evaluate(el=>document.documentElement.scrollWidth>document.documentElement.clientWidth+1);
   expect(overflow,`${key} ${view} ${width}px overflow`).toBe(false);
  }
 }
}
await page.reload();await page.getByRole('button',{name:'神秘商店',exact:false}).click();await expect(page.frameLocator('iframe[title="神秘商店"]').locator('body')).toHaveAttribute('data-view','focus');
await page.getByRole('button',{name:'每日悬赏',exact:false}).click();await expect(page.frameLocator('iframe[title="每日悬赏"]').locator('body')).toHaveAttribute('data-view','focus');
expect(errors).toEqual([]);console.log('PASS: six view layouts, cross-role grouping, task targets, filter consistency, narrow windows, saved view selection and no JS errors');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exitCode=1});
