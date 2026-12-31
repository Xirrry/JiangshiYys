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
 const base=()=>[{id:'d0',name:'大神每日',period:'daily',enabled:true,priority:'normal',status:'done',detail:'真实完成记录'},{id:'d1',name:'祈愿碎片',period:'daily',enabled:true,priority:'normal',status:'todo',detail:'当前进度'},{id:'w0',name:'大神三天',period:'weekly',enabled:true,priority:'normal',status:'todo',detail:'本周记录'}];
 const roles=[{key:'one',name:'昔乃',server:'循光世',group_id:'main',tasks:base()},{key:'two',name:'白小二',server:'循光世',group_id:'main',tasks:base()},{key:'three',name:'桃小一',server:'庭中酌',group_id:'',tasks:base()}];roles[0].tasks[0].enabled=false;roles[0].tasks[1].priority='important';let snapshots=[],configs={},serial=0;
 const snapshot=()=>JSON.parse(JSON.stringify({roles,snapshots,groups:[{id:'main',name:'主号',collapsed:false},{id:'',name:'未分组',collapsed:false}],day:'2026-11-23',week:'2026-11-23'}));
 window.pywebview.api.task_checklist=async(a,p)=>{
  if(a==='reminders')return {ok:true,data:[]};
  if(a==='snapshots'){
   window.snapshotAction=p;
   if(p.action==='save'){
    const source=roles.find(r=>r.key===p.role),tasks=source.tasks.filter(t=>p.scope==='all'||t.period===p.scope),id=p.id||'snapshot'+(++serial);configs[id]=Object.fromEntries(tasks.map(t=>[t.id,{enabled:t.enabled,priority:t.priority}]));
    snapshots=snapshots.filter(s=>s.id!==id);snapshots.push({id,name:p.name,scope:p.scope,source:source.name,at:'2026-11-23T01:00:00',count:tasks.length,enabled:tasks.filter(t=>t.enabled).length,important:tasks.filter(t=>t.priority==='important').length,muted:tasks.filter(t=>t.priority==='muted').length});return {ok:true,data:{snapshot:snapshot(),snapshot_id:id,count:tasks.length}};
   }
   if(p.action==='apply'){for(const key of p.roles)for(const t of roles.find(r=>r.key===key).tasks)if(configs[p.id][t.id])Object.assign(t,configs[p.id][t.id]);return {ok:true,data:{snapshot:snapshot(),applied:p.roles.length,count:Object.keys(configs[p.id]).length}}}
   if(p.action==='remove'){snapshots=snapshots.filter(s=>s.id!==p.id);return {ok:true,data:{snapshot:snapshot()}}}
  }
  return {ok:true,data:snapshot()};
 };
});
await page.goto('http://127.0.0.1:5194');await page.locator('.nav-item').filter({hasText:'日常清单'}).click();await page.locator('[data-role-key="one"] .role-link').click();await page.getByRole('button',{name:'任务设置',exact:true}).click();await page.getByRole('button',{name:'任务快照',exact:true}).click();
const dialog=page.getByRole('dialog',{name:'任务设置快照'});await expect(dialog).toBeVisible();await dialog.getByLabel('快照名称',{exact:true}).fill('主号每日');await dialog.getByLabel('快照保存范围',{exact:true}).selectOption('daily');await dialog.getByRole('button',{name:'保存为新快照',exact:true}).click();await expect(dialog.getByLabel('选择任务快照',{exact:true})).toHaveValue('snapshot1');
await dialog.getByRole('button',{name:'清空选择',exact:true}).click();await dialog.getByLabel('快照目标分组',{exact:true}).selectOption('main');await dialog.getByRole('button',{name:'全选当前列表',exact:true}).click();await dialog.getByRole('button',{name:'应用到所选 2 个角色',exact:true}).click();await expect(dialog.getByRole('status')).toContainText('已应用到 2 个角色');
await expect.poll(()=>page.evaluate(()=>window.snapshotAction)).toEqual({action:'apply',id:'snapshot1',roles:['one','two']});
await dialog.getByLabel('快照名称',{exact:true}).fill('主号新版');await dialog.getByRole('button',{name:'更新所选快照',exact:true}).click();await expect(dialog.locator('.snapshot-info strong')).toHaveText('主号新版');
await page.screenshot({path:path.join(out,'task-snapshots.png'),fullPage:true});
for(const width of [1100,850]){await page.setViewportSize({width,height:700});const box=await dialog.boundingBox();if(box.height>700||box.x<0||box.x+box.width>width)throw Error('Snapshot dialog overflow '+width);await expect(dialog.getByRole('button',{name:'应用到所选 2 个角色',exact:true})).toBeInViewport()}
await dialog.getByRole('button',{name:'关闭任务快照',exact:true}).click();await page.locator('.role-scroll').getByRole('button',{name:/白小二/}).click();await expect(page.getByLabel('监控 大神每日',{exact:true})).not.toBeChecked();await expect(page.getByLabel('祈愿碎片重要程度',{exact:true})).toHaveValue('important');await expect(page.locator('[data-task-id="d0"]')).toContainText('真实完成记录');
await page.getByRole('button',{name:'任务快照',exact:true}).click();await dialog.getByLabel('选择任务快照',{exact:true}).selectOption('snapshot1');await dialog.getByRole('button',{name:'删除快照',exact:true}).click();await expect(dialog.getByLabel('选择任务快照',{exact:true}).locator('option')).toHaveCount(1);
if(errors.length)throw Error(errors.join('\n'));console.log('PASS save/update/select snapshots, scoped multi-role/group application, configuration copied without progress, remove and responsive dialog');console.log(path.join(out,'task-snapshots.png'));
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
