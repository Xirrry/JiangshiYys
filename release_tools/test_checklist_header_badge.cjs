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
 window.pywebview.api.task_checklist=async a=>({ok:true,data:a==='reminders'?Array.from({length:12},(_,i)=>({key:String(i),name:'测试角色',ends_at:1})):{roles:[],day:'2026-11-22',week:'2026-11-16'}});
 window.pywebview.api.weekly_shops=async a=>({ok:true,data:a==='windows'?[{id:'1',title:'昔乃 · 循光世'}]:{roles:{},visible:[]}});
 window.pywebview.api.mystery_shop=async a=>({ok:true,data:a==='windows'?[{id:'1',title:'昔乃 · 循光世'}]:{roles:{}}});
 window.pywebview.api.blue_mail=async a=>({ok:true,data:a==='records'?[]:a==='windows'?[]:{roles:[],revision:0}});
 window.pywebview.api.bounty_tasks=async a=>a==='launch_matches'?{ok:true,data:{}}:a==='windows'?{ok:true,windows:[{id:'1',title:'昔乃 · 循光世'}]}:{ok:true,roles:[],day:'2026-11-22'};
});
await page.goto('http://127.0.0.1:5194');
async function navigate(name){await page.locator('.nav-item').filter({hasText:name}).click()}
async function check(surface,label,width){
 const header=surface.locator('.workspace-header');await expect(header).toBeVisible();
 const box=await header.boundingBox();if(box.y>80)throw Error(label+' header too low '+box.y);
 const title=await header.locator('h1').evaluate(e=>getComputedStyle(e).fontSize);if(title!==(width<=850?'23px':'25px'))throw Error(label+' wrong title '+title);
 const overflow=await surface.locator('body').count()?await surface.locator('body').evaluate(e=>e.scrollWidth>innerWidth):await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
 if(overflow)throw Error(label+' page overflow '+width);
}
for(const width of [1466,1100,850]){
 await page.setViewportSize({width,height:974});
 await navigate('日常清单');await check(page.locator('.checklist'),'checklist',width);
 await page.getByRole('button',{name:'全部角色',exact:true}).click();
 await expect(page.locator('#checklist-shop-actions')).toBeHidden();
 const header=await page.locator('.checklist>.workspace-header').boundingBox();const action=await page.locator('.checklist>.workspace-header>.workspace-actions').boundingBox();
 if(width>850&&Math.abs((header.x+header.width)-(action.x+action.width))>3)throw Error('Read toolbar not right aligned');
 await expect(page.locator('.nav-reminder-count')).toHaveText('12');
 const labelBox=await page.locator('.nav-item').filter({hasText:'日常清单'}).locator('.nav-label').boundingBox();const badgeBox=await page.locator('.nav-reminder-count').boundingBox();
 if(labelBox.x+labelBox.width>badgeBox.x)throw Error('Sidebar badge overlaps label');
 if(width===1466)await page.screenshot({path:path.join(out,'checklist-header.png')});
await expect(page.getByRole('button',{name:'读取全部窗口',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'周商店',exact:true}).click();await expect(page.locator('#checklist-shop-actions').getByRole('button',{name:'读取全部窗口',exact:true})).toBeVisible();await expect(page.locator('.weekly-shops .embedded-header')).toBeHidden();
 if(width===1466)await page.screenshot({path:path.join(out,'weekly-shops.png')});
 await navigate('每日悬赏');const bounty=page.frameLocator('iframe[title="每日悬赏"]');await check(bounty,'bounty',width);await expect(bounty.locator('.workspace-header #all')).toBeVisible();await expect(bounty.locator('.workspace-filters #day')).toBeVisible();
 if(width===1466)await page.screenshot({path:path.join(out,'bounty.png')});
 await navigate('神秘商店');const shop=page.frameLocator('iframe[title="神秘商店"]');await check(shop,'mystery shop',width);await shop.locator('#window').selectOption('1');await expect(shop.locator('#read')).toHaveText('读取所选窗口');await shop.locator('#window').selectOption('all');await expect(shop.locator('#read')).toHaveText('读取全部窗口');
 if(width===1466)await page.screenshot({path:path.join(out,'mystery-shop.png')});
 await navigate('资源记录');await check(page.locator('.dojo-page'),'resources',width);await expect(page.locator('.dojo-header').getByRole('button',{name:'读取全部窗口',exact:true})).toBeVisible();
 if(width===1466)await page.screenshot({path:path.join(out,'resources.png')});
 await navigate('运行窗口');await check(page.locator('.window-canvas-page'),'running windows',width);
}
if(errors.length)throw Error(errors.join('\n'));console.log('PASS consistent headers, read actions, selected/all labels, embedded toolbar, filters and no page overflow at 1466/1100/850');console.log(out);
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
