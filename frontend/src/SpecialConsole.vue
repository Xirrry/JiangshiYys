<script setup>
import {computed,ref,markRaw,watch,onMounted,onUnmounted,nextTick} from 'vue'
const props=defineProps({roles:Array,states:Object,visible:Boolean,shown:Boolean,history:Boolean,blocked:Boolean,occupied:{type:Array,default:()=>[]}})
const library={realm_all:'个人突破 · 全打',realm_4:'个人突破 · 退四打九',realm_2:'个人突破 · 退二打九',
 guild_raid:'阴阳寮突破',six:'六道之门 · 茨木速刷',team_battle:'同心队协战',team_battle_watch:'接手挂饼',pact:'组队契灵'}
const kinds={fire:'业火轮',wind:'风转符',water:'水灵鲤',thunder:'天雷鼓'}
const phases={queued:'排队中',starting:'启动中',running:'执行中',stopping:'停止中',stopped:'已停止',done:'已完成',error:'异常',idle:'待执行',lost:'待绑定'}
const clone=x=>JSON.parse(JSON.stringify(x))
const workspace=ref({rows:[],boards:[],templates:[]}),jobs=ref({}),records=ref([]),revision=ref(-1)
const busy=ref(false),error=ref(''),notice=ref(''),expanded=ref([]),checked=ref([]),query=ref(''),filter=ref('')
const windows=ref([]),picker=ref(),editor=ref(),manage=ref(),preset=ref(),search=ref(''),kind=ref(''),chosen=ref([])
const old=ref(null),selected=ref(null),preview=ref(''),tip=ref(''),aliases=ref([]),templatesName=ref(''),presetMode=ref('')
const draft=ref([]),targets=ref([]),templatesQuery=ref(''),onlyFree=ref(false),ready=ref(false)
const favorites=ref(JSON.parse(localStorage.getItem('assistant-favorites')||'[]')),category=ref('全部')
let timer,disposed=false,requestId=0,frameId=0,lastScan=0
const panels=ref([]);let level=500
const rows=computed(()=>workspace.value.rows)
const members=computed(()=>rows.value.flatMap(r=>r.members.map(m=>m.key)))
const label=r=>r.members.map(m=>m.name).join(' ＋ ')
const ext=m=>m.key.startsWith('window:')
const hasExternal=r=>r.members.some(ext)
const online=m=>ext(m)?windows.value.some(w=>w.key===m.key):props.states[m.key.slice(5)]?.running
const active=j=>['running','queued','starting','stopping'].includes(j?.state)
const job=r=>jobs.value[r.id]
const lost=r=>ready.value&&r.members.some(m=>ext(m)&&!online(m))
const phase=r=>!active(job(r))&&lost(r)?'lost':job(r)?.state||'idle'
const visibleRows=computed(()=>rows.value.filter(r=>(!filter.value||phase(r)===filter.value)&&
 [label(r),...r.members.map(m=>m.server||m.pid||''),...r.tasks.map(describe)].join(' ').includes(query.value.trim())))
const selectedRows=computed(()=>visibleRows.value.filter(r=>checked.value.includes(r.id)))
const scope=computed(()=>checked.value.length?selectedRows.value:visibleRows.value)
const runnable=computed(()=>scope.value.filter(r=>r.tasks.length&&['idle','stopped'].includes(phase(r))))
const stoppable=computed(()=>scope.value.filter(r=>active(job(r))))
const allOpen=computed(()=>visibleRows.value.every(r=>expanded.value.includes(r.id)))
const totals=(...states)=>Object.values(jobs.value).filter(j=>states.includes(j.state)).length
function describe(t){
 if(!t)return '尚未编排'
 const suffix=t.action==='six'?' · '+t.rounds+' 轮'+(t.mark?' · 标记小怪':''):t.action==='pact'?' · '+t.rounds+' 场':
 t.action==='team_battle'?' · '+kinds[t.kind]+t.floor+' 层'+(t.assist?' · 协战':''):''
 return library[t.action]+suffix
}
function current(r){
 const j=job(r)
 return j?.action==='enter_home'&&active(j)?'登录并进入庭院':describe(r.tasks[Math.min(j?.index||0,r.tasks.length-1)])
}
function message(r){
 const j=job(r),e=j?.execution
 if(phase(r)==='lost')return '外部窗口已关闭，需手动绑定'
 if(j?.state==='running')return [e?.page_label,e?.message||e?.last_action].filter(Boolean).join(' · ')||'正在执行'
 return j?.message||''
}
function toggle(id){expanded.value=expanded.value.includes(id)?expanded.value.filter(x=>x!==id):expanded.value.concat(id)}
function fold(){expanded.value=allOpen.value?[]:visibleRows.value.map(r=>r.id)}
watch([query,filter],()=>{checked.value=[]})
async function call(op,payload={}){
 const res=await window.pywebview.api.plugins('console',{op,...payload})
 if(!res.ok)throw Error(res.error||'助手请求失败')
 return res.data
}
function accept(data){
 if(data.revision!==revision.value){
  workspace.value=data.workspace;revision.value=data.revision
  checked.value=checked.value.filter(id=>rows.value.some(r=>r.id===id))
 }
 jobs.value=data.jobs
}
async function scan(){
 windows.value=await call('windows')
 ready.value=true;lastScan=Date.now()
}
async function poll(){
 clearTimeout(timer)
 if(disposed||!props.visible)return
 if(!busy.value&&window.pywebview?.api?.plugins){
  const id=++requestId
  try{
   const data=await call('load')
   if(id!==requestId||disposed)return
   accept(data)
   if(props.history&&props.shown)records.value=await call('history')
   if(props.shown&&rows.value.some(hasExternal)&&Date.now()-lastScan>6500&&!picker.value?.open)await scan()
   if(props.shown)for(const panel of panels.value)if(active(jobs.value[panel.id])||panel.live)await readPanel(panel)
  }catch(e){if(id===requestId)error.value=e.message}
 }
 clearTimeout(timer)
 if(!disposed&&props.visible)timer=setTimeout(poll,revision.value<0?1000:totals('queued','starting','running','stopping')?1250:8000)
}
watch(()=>[props.visible,props.shown,props.history],poll)
onMounted(poll)
onUnmounted(()=>{disposed=true;requestId++;clearTimeout(timer)})
async function run(fn){
 if(busy.value)return
 busy.value=true;error.value=notice.value='';requestId++
 try{
  if(revision.value<0)accept(await call("load"))
  await fn()
 }catch(e){error.value=e.message}
 finally{busy.value=false;poll()}
}
async function save(change){
 const next=clone(workspace.value)
 change(next)
 accept(await call('save',{revision:revision.value,workspace:next}))
}
function start(list){
 if(!list.length)return
 const summary=list.map(r=>label(r)+'　'+r.tasks.map(describe).join(' → ')).join('\n')
 if(!window.confirm('确认从头执行以下队列？未运行的启动器角色将启动并登录。\n'+summary))return
 run(async()=>{accept(await call('start',{revision:revision.value,ids:list.map(r=>r.id)}));checked.value=[]})
}
function stop(list){
 if(list.length>1&&!window.confirm('停止所选 '+list.length+' 项任务？'))return
 run(async()=>{accept(await call('stop',{ids:list.map(r=>r.id)}));notice.value='已请求停止，游戏内自动挑战需手动关闭'})
}
const roleOptions=computed(()=>props.roles.map(r=>({key:'role:'+r.id,name:r.nickname||r.name||r.id,server:r.server||''})))
const unavailable=m=>members.value.includes(m.key)||props.occupied.includes(m.key)
const candidates=computed(()=>{
 const byId=new Map(windows.value.map(w=>[w.key,w]))
 const roles=roleOptions.value.map(m=>({...m,...byId.get(m.key)}))
 const external=windows.value.filter(w=>w.external).map(w=>({...w,name:w.title||'阴阳师'}))
 const list=kind.value==='角色'?roles:kind.value==='重新绑定'?external:
 kind.value==='窗口'?[...external,...roles.filter(r=>r.pid)]:[...external,...roles]
 return list.filter(m=>(!sourceFilter.value||ext(m)===(sourceFilter.value==='外部'))&&(!onlyFree.value||!unavailable(m))&&[m.name,m.server,m.pid].join(' ').includes(search.value.trim()))
})
const pair=computed(()=>kind.value==='队伍')
const sourceFilter=ref('')
const free=computed(()=>candidates.value.filter(m=>!unavailable(m)))
function openPicker(type,row=null,index=0){
 run(async()=>{
  if(type!=='角色')await scan()
  if(manage.value.open)manage.value.close()
  kind.value=type;sourceFilter.value=type==='窗口'?'外部':'';old.value=row?{id:row.id,index}:null;chosen.value=[];search.value='';onlyFree.value=false
  preview.value=tip.value='';selected.value=null;frameId++
  picker.value.showModal()
 })
}
function choose(m){
 const pos=chosen.value.findIndex(x=>x.key===m.key)
 if(pos>=0)chosen.value.splice(pos,1)
 else if(old.value)chosen.value=[m]
 else if(!pair.value||chosen.value.length<2)chosen.value.push(m)
}
async function inspect(m,op='preview'){
 const seq=++frameId
 selected.value=m;preview.value='';tip.value=op==='focus'?'正在定位':'读取窗口预览…'
 try{
  const result=await call(op,{key:m.key})
  if(seq!==frameId)return
  if(op==='preview')preview.value=result
  tip.value=op==='focus'?'已定位窗口':''
 }catch(e){if(seq===frameId)tip.value=e.message}
}
function add(){
 run(async()=>{
  if(chosen.value.some(unavailable))throw Error('窗口已被占用，请重新选择')
  if(chosen.value.some(ext)){
   await scan()
   if(chosen.value.some(m=>ext(m)&&!online(m)))throw Error('外部窗口已变化，请重新选择')
  }
  const list=chosen.value.map(({key,name,server,pid})=>({key,name,server,pid}))
  const ids=[]
  await save(w=>{
   if(old.value){
    const m=w.rows.find(r=>r.id===old.value.id).members[old.value.index]
    Object.assign(m,list[0],{name:m.name})
   }else{
    const added=(pair.value?[list]:list.map(m=>[m])).map(members=>{
     const id=crypto.randomUUID();ids.push(id)
     return {id,members,tasks:pair.value?[{action:'pact',rounds:20}]:[]}
    })
    w.rows.unshift(...added)
   }
  })
  picker.value.close();filter.value=query.value='';await nextTick();checked.value=ids
  notice.value=old.value?'已重新绑定，请确认角色后手动从头执行':'已添加 '+ids.length+' 项'
 })
}
function management(r){old.value={id:r.id};aliases.value=clone(r.members);error.value='';manage.value.showModal()}
const managed=computed(()=>rows.value.find(r=>r.id===old.value?.id))
function rename(){
 run(async()=>{
  if(aliases.value.some(m=>!m.name.trim()))throw Error('请填写窗口备注')
  await save(w=>{w.rows.find(r=>r.id===old.value.id).members=aliases.value})
  manage.value.close()
 })
}
function remove(list){
 if(!window.confirm('从专项名单移除 '+list.length+' 项？游戏窗口和运行日志将保留。'))return
 run(async()=>{await save(w=>{w.rows=w.rows.filter(r=>!list.some(x=>x.id===r.id))});checked.value=[];manage.value.close()})
}
const editingPair=computed(()=>targets.value[0]?.members.length===2)
const actions=computed(()=>Object.keys(library).filter(k=>(k==='pact')===editingPair.value&&library[k].includes(templatesQuery.value.trim())&&
 (category.value==='全部'||category.value==='常用'&&favorites.value.includes(k)||category.value==='突破'&&library[k].includes('突破')||category.value==='挂机'&&k.startsWith('team_'))))
function favorite(k){
 favorites.value=favorites.value.includes(k)?favorites.value.filter(x=>x!==k):[...favorites.value,k]
 localStorage.setItem('assistant-favorites',JSON.stringify(favorites.value))
}
function edit(list,tasks){
 if(!list.length)return
 if(list.some(r=>r.members.length!==list[0].members.length)||tasks&&list[0].members.length!==(tasks[0].action==='pact'?2:1)){error.value='请分别选择单人角色和双人队伍';return}
 error.value='';targets.value=list;draft.value=clone(tasks||list[0].tasks);templatesQuery.value='';category.value='全部'
 editor.value.showModal()
}
function append(action){
 draft.value.push({action,rounds:action==='pact'?20:10,kind:'fire',floor:10,assist:true,mark:false})
}
function shift(i,d){draft.value.splice(i+d,0,draft.value.splice(i,1)[0])}
function commit(){
 if((targets.value.length>1||!draft.value.length)&&!window.confirm('替换所选 '+targets.value.length+' 项的完整任务队列？'))return
 run(async()=>{
  await save(w=>{for(const r of w.rows)if(targets.value.some(t=>t.id===r.id))r.tasks=clone(draft.value)})
  expanded.value=[...new Set([...expanded.value,...targets.value.map(t=>t.id)])];checked.value=[];editor.value.close()
 })
}
function openPreset(mode){presetMode.value=mode;templatesName.value='';error.value='';preset.value.showModal()}
function storePreset(){
 run(async()=>{
  const name=templatesName.value.trim()
  const key=presetMode.value==='模板'?'templates':'boards'
  await save(w=>{
   if(!name||w[key].some(x=>x.name===name))throw Error('请填写不重复的名称')
   w[key].push(key==='templates'?{name,tasks:clone(draft.value)}:{name,rows:clone(w.rows)})
  })
  preset.value.close()
 })
}
function loadBoard(b){
 if(!window.confirm('将替换当前名单和编排。未保存的配置将丢失，确定切换？'))return
 run(async()=>{await save(w=>{w.rows=clone(b.rows)});checked.value=[];preset.value.close()})
}
function loadTemplate(t){
 if((t.tasks[0].action==='pact')!==editingPair.value){error.value='该模板不适用于当前队伍人数';return}
 draft.value=clone(t.tasks);preset.value.close()
}
function logTone({level,text}){
 if(/错误|异常|失败|error/i.test(level))return 'problem'
 if(/重试|警告|warn/i.test(level)||/重试|正在重试/.test(text))return 'retry'
 if(/失败|异常中断|超时退出/.test(text))return 'problem'
 if(/成功|完成|success/i.test(level)||/成功$|执行完成|结算完成|已返回净佛刹，完成/.test(text))return 'live'
 return ''
}
function followTail(p){
 nextTick(()=>{if(p.follow&&p.box)p.box.scrollTop=p.box.scrollHeight})
}
function trackScroll(p,el){
 p.follow=el.scrollHeight-el.clientHeight-el.scrollTop<3
}
async function readPanel(p){
 const data=await call('logs',{run:p.run})
 const text=data.map(l=>l.time+' ['+l.level+'] '+l.text).join('\n')||'等待插件日志'
 if(text!==p.text){
  p.text=text
  p.lines=markRaw(data.map(l=>({...l,tone:logTone(l)})))
  p.alerts=markRaw(p.lines.filter(l=>l.tone==='problem'||l.tone==='retry'))
  followTail(p)
 }
 const current=jobs.value[p.id]
 if(current?.run===p.run)p.state=current.state
 p.live=current?.run===p.run&&active(current)
}
async function detail(j){
 if(!j)return
 let p=panels.value.find(x=>x.run===j.run)
 if(!p){panels.value.push({...j,x:Math.max(0,Math.min(innerWidth-656,80+panels.value.length*30)),y:Math.max(0,Math.min(innerHeight-450,60+panels.value.length%5*42)),text:'读取中…',lines:[],alerts:[],follow:true,only:false});p=panels.value.at(-1)}
 p.z=++level
 try{await readPanel(p)}catch(e){p.text=e.message}
}
function drag(e,p){
 if(e.target.closest('button'))return
 const h=e.currentTarget,dx=e.clientX-p.x,dy=e.clientY-p.y
 h.setPointerCapture(e.pointerId)
 h.onpointermove=t=>{p.x=Math.max(0,Math.min(innerWidth-h.parentElement.offsetWidth,t.clientX-dx));p.y=Math.max(0,Math.min(innerHeight-h.parentElement.offsetHeight,t.clientY-dy))}
 h.onlostpointercapture=()=>{h.onpointermove=null}
}
async function exportLogs(p,kind){
 try{
  if(kind==='copy'){await navigator.clipboard.writeText(p.text);p.note='已复制';return}
  const res=await window.pywebview.api.export_role_log({special:true,kind,role:p.run,filename:'专项-'+p.run.slice(-8)+'.'+kind,content:kind==='txt'?p.text:''})
  p.note=!res.ok?res.error:res.data.cancelled?'已取消':'已导出'
 }catch(e){p.note=e.message}
}
defineExpose({busy,running:computed(()=>totals('running','starting','stopping')),queued:computed(()=>totals('queued')),failures:computed(()=>totals('error')),
 editing:()=>[picker,editor,manage,preset].some(el=>el.value?.open)})
</script>
<template>
<section class="special">
 <div v-if="error||notice" role="status" :class="{problem:error}">{{error||notice}}</div>
 <template v-if="!history">
  <div class="row tools">
   <button @click="openPicker('角色')">＋ 添加角色</button><button @click="openPicker('窗口')">添加窗口</button><button @click="openPicker('队伍')">添加队伍</button>
   <button class="link" @click="fold">{{allOpen?'全部收起':'全部展开'}}</button>
   <span class="grow"/>
   <input type="search" v-model="query" placeholder="搜索角色、PID 或任务">
   <select v-model="filter" aria-label="状态"><option value="">全部状态</option><option v-for="(name,state) in phases" :key="state" :value="state">{{name}}</option></select>
   <button :disabled="!selectedRows.length||busy" @click="edit(selectedRows)">批量编排</button>
   <button v-if="selectedRows.length" :disabled="busy" @click="remove(selectedRows)">移除</button>
   <button :disabled="!stoppable.length||busy" @click="stop(stoppable)">停止{{checked.length?'所选':'当前'}} ({{stoppable.length}})</button>
   <button class="primary" :disabled="busy||blocked||!runnable.length" @click="start(runnable)">运行{{checked.length?'所选':'待执行'}} ({{runnable.length}})</button>
  </div>
  <div class="sheet">
   <div class="line head">
    <input type="checkbox" aria-label="全选" :checked="!!visibleRows.length&&selectedRows.length===visibleRows.length" @change="checked=$event.target.checked?visibleRows.map(r=>r.id):[]">
    <span>角色 / 队伍　{{visibleRows.length}}</span><span>游戏窗口</span><span>当前任务</span><span>进度</span><span>状态</span><span>操作</span>
   </div>
   <div v-for="r in visibleRows" :key="r.id" class="entry" :class="{chosen:checked.includes(r.id)}">
    <div class="line">
     <input type="checkbox" :value="r.id" v-model="checked" :aria-label="label(r)">
     <div><button class="link name" :title="label(r)" @click="management(r)">{{label(r)}}</button>
      <small>{{r.members.length===2?'队长 / 队员':hasExternal(r)?'PID '+r.members[0].pid:r.members[0].server}}</small></div>
     <button v-if="hasExternal(r)" class="source" @click="management(r)">{{r.members.every(ext)?'外部':'混合'}} ﹀</button>
     <span v-else :class="{live:r.members.every(online)}">{{r.members.every(online)?'● 已运行':'需启动'}}</span>
     <div>{{current(r)}}<small :title="message(r)">{{message(r)}}</small></div>
     <span v-if="job(r)?.settled">{{job(r).settled.done}} / {{job(r).settled.total}} {{job(r).action==='six'?'轮':'场'}}</span>
     <span v-else>{{r.tasks.length?Math.min((job(r)?.index||0)+1,r.tasks.length)+' / '+r.tasks.length+' 步':'—'}}</span>
     <span :class="{live:['running','done'].includes(phase(r)),problem:['error','lost'].includes(phase(r))}">{{phases[phase(r)]}}</span>
     <div class="row controls">
      <button class="link" aria-label="展开队列" @click="toggle(r.id)">{{expanded.includes(r.id)?'▴':'▾'}}</button>
      <button class="link" @click="edit([r])">编排</button>
      <button class="link" :disabled="!job(r)" @click="detail(job(r))">日志</button>
      <button v-if="active(job(r))" :disabled="busy||job(r).state==='stopping'" @click="stop([r])">{{job(r).state==='queued'?'取消':'停止'}}</button>
      <button v-else-if="phase(r)==='lost'" @click="openPicker('重新绑定',r,r.members.findIndex(m=>ext(m)&&!online(m)))">绑定</button>
      <button v-else :disabled="busy||blocked||!r.tasks.length" :class="{primary:!job(r)}" @click="start([r])">{{job(r)?'重跑':'启动'}}</button>
     </div>
    </div>
    <div class="steps row" v-if="expanded.includes(r.id)">
     <span v-for="(t,i) in r.tasks" :key="i" :class="{chosen:i===job(r)?.index}">{{i+1}}　{{describe(t)}}</span>
     <small v-if="!r.tasks.length">点击编排添加任务</small>
    </div>
   </div>
   <div class="empty" v-if="!visibleRows.length">{{rows.length?'没有匹配项':'添加角色、运行中的游戏窗口或契灵队伍，再为其编排任务。'}}</div>
  </div>
  <div class="row shortcuts">
   <small>任务模板</small><button class="link" v-for="t in workspace.templates" :key="t.name" @click="selectedRows.length?edit(selectedRows,t.tasks):notice='请先勾选成员'">{{t.name}}</button>
   <span class="grow"/><button class="link" :disabled="!rows.length" @click="openPreset('控制台方案')">保存控制台方案</button><button @click="openPreset('切换方案')">切换方案</button>
  </div>
 </template>
 <div class="sheet" v-else>
  <div v-for="(j,i) in records" :key="i" class="row record"><small>{{j.time.slice(0,19).replace('T',' ')}}</small><b>{{j.name}}</b><span>{{library[j.action]||'进入庭院'}}</span><span>{{phases[j.state]}}</span><span class="grow">{{j.message}}</span><button @click="detail(j)">日志</button></div>
  <div v-if="!records.length" class="empty">暂无专项记录</div>
 </div>
 <dialog ref="picker" class="assist-modal wide">
  <div class="row"><h3>{{old?'重新绑定':'添加'+kind}}</h3><span class="grow"/><button @click="picker.close()">关闭</button></div>
  <div class="row tools"><input type="search" placeholder="角色、区服或 PID" v-model="search">
   <select v-if="pair||kind==='窗口'" v-model="sourceFilter" aria-label="窗口来源"><option value="">全部来源</option><option>外部</option><option>启动器</option></select>
   <label><input type="checkbox" v-model="onlyFree">只看空闲</label>
   <button v-if="kind!=='角色'" @click="run(scan)">刷新窗口</button>
   <button v-if="!pair&&!old" @click="chosen=[...free]">全选可添加项</button>
  </div>
  <div class="split" :class="{single:kind==='角色'}">
   <div class="scroll">
    <div class="row candidate" v-for="m in candidates" :key="m.key">
     <label class="grow"><input type="checkbox" :checked="chosen.some(x=>x.key===m.key)" :disabled="unavailable(m)" @change="choose(m)">
     {{m.name}} <small>{{ext(m)?'外部':m.server}} {{m.pid?'PID '+m.pid:''}}</small></label>
     <small v-if="unavailable(m)">{{members.includes(m.key)?'已添加':'日常占用'}}</small>
     <button v-if="m.pid" @click="inspect(m)">预览</button>
     <button v-if="m.pid" @click="inspect(m,'focus')">定位</button>
    </div>
    <div class="empty" v-if="!candidates.length">没有匹配的角色或窗口</div>
   </div>
   <aside v-if="kind!=='角色'"><b>{{selected?.name||'窗口预览'}}</b><img v-if="preview" :src="preview" alt="窗口快照"><p>{{tip}}</p><small>外部窗口仅使用当前进程，关闭后需要手动重新绑定。</small></aside>
  </div>
  <div class="row tools"><span v-if="pair">队长 {{chosen[0]?.name||'待选择'}}　<button @click="chosen.reverse()" :disabled="chosen.length!==2">⇄</button>　队员 {{chosen[1]?.name||'待选择'}}</span><span v-else>已选 {{chosen.length}}</span>
   <span class="problem grow">{{error}}</span><button class="primary" :disabled="busy||!chosen.length||(pair&&chosen.length!==2)" @click="add">{{old?'确认绑定':'添加所选'}}</button></div>
 </dialog>
 <dialog ref="manage" class="assist-modal">
  <div class="row"><h3>成员管理</h3><span class="grow"/><button @click="manage.close()">关闭</button></div>
  <div v-for="(m,i) in aliases" :key="m.key" class="row tools">
   <template v-if="ext(m)"><input v-model="m.name" maxlength="32" aria-label="外部窗口备注"><small>PID {{m.pid}}</small><button :disabled="busy||active(job(managed))" @click="openPicker('重新绑定',managed,i)">重新绑定</button></template>
   <span v-else>{{m.name}} · {{m.server}}</span>
  </div>
  <p class="problem">{{error}}</p>
  <div class="row"><button :disabled="busy" @click="remove([managed])">从名单移除</button><span class="grow"/><button class="primary" v-if="aliases.some(ext)" @click="rename" :disabled="busy">保存备注</button></div>
 </dialog>
 <dialog ref="editor" class="assist-modal wide">
  <div class="row"><h3>任务编排　/　{{targets.length===1?label(targets[0]):targets.length+' 项'}}</h3><span class="grow"/><button @click="editor.close()">关闭</button></div>
  <div class="split tools">
   <div class="scroll">
    <input v-model="templatesQuery" type="search" placeholder="搜索任务">
    <div class="row tools"><button v-for="c in ['全部','常用','突破','挂机']" :key="c" :class="{chosen:category===c}" @click="category=c">{{c}}</button></div>
    <div class="row candidate" v-for="k in actions" :key="k"><b class="grow">{{library[k]}}</b><button class="link" @click="favorite(k)">{{favorites.includes(k)?'★':'☆'}}</button><button @click="append(k)">＋</button></div>
   </div>
   <div class="scroll"><div class="row"><b class="grow">执行队列　{{draft.length}} 项</b><button class="link" @click="draft=[]">清空</button></div>
    <div class="task" v-for="(t,i) in draft" :key="i">
     <div class="row"><span class="grow">{{i+1}}　{{library[t.action]}}</span>
      <button class="link" :disabled="!i" @click="shift(i,-1)">↑</button><button class="link" :disabled="i===draft.length-1" @click="shift(i,1)">↓</button><button class="link" @click="draft.splice(i,1)">×</button>
     </div>
     <div v-if="['six','pact'].includes(t.action)" class="row"><input type="number" min="1" :max="t.action==='six'?100:99" v-model.number="t.rounds">{{t.action==='six'?'轮':'场'}}<label v-if="t.action==='six'"><input type="checkbox" v-model="t.mark">标记小怪</label></div>
     <div v-if="t.action==='team_battle'" class="row"><select v-model="t.kind"><option v-for="(n,k) in kinds" :key="k" :value="k">{{n}}</option></select><input type="number" v-model.number="t.floor" min="1" max="10">层<label><input type="checkbox" v-model="t.assist">协战</label></div>
    </div>
   </div>
  </div>
  <div class="row"><button @click="openPreset('套用模板')">套用模板</button><button :disabled="!draft.length" @click="openPreset('模板')">存为模板</button>
   <span class="grow problem">{{error}}</span><button class="primary" :disabled="busy||targets.some(t=>active(job(t)))" @click="commit">保存编排</button></div>
 </dialog>
 <dialog ref="preset" class="assist-modal">
  <div class="row"><h3>{{presetMode}}</h3><span class="grow"/><button @click="preset.close()">关闭</button></div>
  <div class="row tools" v-if="presetMode==='切换方案'"><button v-for="b in workspace.boards" :key="b.name" @click="loadBoard(b)">{{b.name}}</button><small v-if="!workspace.boards.length">暂无方案</small></div>
  <div class="row tools" v-else-if="presetMode==='套用模板'"><button v-for="t in workspace.templates" :key="t.name" @click="loadTemplate(t)">{{t.name}}</button><small v-if="!workspace.templates.length">暂无模板</small></div>
  <div v-else class="row tools"><input maxlength="32" placeholder="名称" v-model="templatesName"><button class="primary" @click="storePreset" :disabled="busy">保存</button></div>
  <span class="problem">{{error}}</span>
 </dialog>
 <div class="log-panel" v-for="p in panels" :key="p.run" :style="{left:p.x+'px',top:p.y+'px',zIndex:p.z}" @pointerdown.capture="p.z=++level">
  <div class="row handle" @pointerdown="drag($event,p)"><b class="grow">{{p.name}} · 专项日志</b><small :class="{live:p.state==='running'||p.state==='done',problem:p.state==='error'}">{{phases[p.state]}}</small>
   <button aria-label="关闭日志" @click="panels=panels.filter(x=>x.run!==p.run)">×</button>
  </div>
  <div class="log-body" :ref="el=>p.box=el" @scroll="trackScroll(p,$event.target)" tabindex="0">
   <div v-if="!p.lines.length" class="log-empty">{{p.text}}</div>
   <div v-else-if="p.only&&!p.alerts.length" class="log-empty">暂无异常或重试记录</div>
   <div class="log-line" v-for="(l,i) in (p.only?p.alerts:p.lines)" :key="i" :class="l.tone">
    <time>{{l.time}}</time><span>{{l.level}}</span><div>{{l.text.trim()}}</div>
   </div>
  </div>
  <div class="row log-tools">
   <button @click="exportLogs(p,'copy')">复制</button><button @click="exportLogs(p,'txt')">导出 TXT</button><button @click="exportLogs(p,'zip')">错误包</button>
   <span class="grow"></span>
   <label><input type="checkbox" v-model="p.follow" @change="followTail(p)">自动滚动</label>
   <label><input type="checkbox" v-model="p.only" @change="followTail(p)">仅看异常</label>
  </div>
  <small v-if="p.note">{{p.note}}</small>
 </div>
</section>
</template>
<style scoped>
.special{display:flex;flex-direction:column;flex:1;min-height:0;gap:10px;--edge:var(--skin-border,var(--line));--surface:var(--skin-surface,#fffdf9)}
.row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.grow{flex:1;min-width:0}.sheet,.scroll{overflow:auto;min-height:0}.sheet{flex:1;background:var(--surface);border:1px solid var(--edge);border-radius:6px}
.line{display:grid;align-items:center;gap:8px;padding:11px 14px;grid-template-columns:18px minmax(120px,1fr) 90px minmax(165px,1.5fr) 75px 72px 200px}
.line>*,.line small,.name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;max-width:100%}.line small,.candidate small{display:block;opacity:.76;font-size:12px}
.head{position:sticky;top:0;background:var(--skin-base,#f5efe6);z-index:1;font-weight:600}.entry,.candidate,.record,.head{border-bottom:1px solid var(--edge)}.candidate,.record{padding:10px}
.controls{gap:2px;justify-content:flex-end;flex-wrap:nowrap}.controls button{padding-inline:8px}
.special .link{background:transparent;box-shadow:none;border:0;padding:4px 6px;min-height:24px;color:inherit}
.special .name{padding:0;font-weight:600;text-align:left}.link:hover{text-decoration:underline}.live{color:var(--skin-success,#42775a)}.problem{color:var(--skin-danger,#aa4033)}
.source,.steps span,.chosen,.entry:hover{background:#ab7f3415}.steps{padding:0 12px 12px 42px}.steps span{padding:7px 10px;border-radius:4px}.steps span.chosen{box-shadow:inset 0 -2px #956642}
.empty{text-align:center;padding:48px 10px;opacity:.76}.tools{margin:8px 0}.wide{width:min(940px,95vw)}
.split{display:grid;grid-template-columns:1fr 1fr;gap:14px;height:min(51vh,480px);margin:16px 0}.split.single{grid-template-columns:1fr}
.split>:last-child:not(:first-child){background:#ad7f3510;padding:14px;overflow:auto}
.task{padding:10px;background:var(--surface);border:1px solid var(--edge);border-radius:5px;margin-top:8px}
.special input[type=number]{width:72px}.special input[type=search]{width:164px}.special img{width:100%;margin-top:14px}
.log-panel{position:fixed;background:var(--surface);border:1px solid var(--edge);box-shadow:0 8px 48px #412a1629;border-radius:7px;resize:both;overflow:auto;display:flex;flex-direction:column;width:min(640px,95vw);min-width:min(345px,95vw);height:min(440px,90vh);min-height:min(240px,90vh);max-height:90vh;max-width:98vw;padding:12px}
.handle{cursor:move;touch-action:none}
.log-panel{container-type:inline-size;gap:9px}
.log-panel .handle b{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.log-panel button{padding:4px 10px;min-height:30px}
.log-body{flex:1;min-height:64px;overflow:auto;overscroll-behavior:contain;scrollbar-gutter:stable;border-block:1px solid var(--edge);padding:6px 0;user-select:text;cursor:text}
.log-line{display:grid;grid-template-columns:65px 36px minmax(0,1fr);gap:7px;align-items:baseline;font:13px/1.65 "Microsoft YaHei UI",sans-serif;padding:3px 2px;overflow-wrap:anywhere}
.log-line:hover{background:#ab805310}
.log-line time{font:13px Consolas,monospace;color:var(--skin-muted,#877d73)}
.log-line:not(.live,.problem,.retry) span,.log-empty{opacity:.68}
.log-line>div{white-space:pre-line}
.log-line.retry{color:var(--skin-warning,#a1631f)}
.log-tools{font-size:13px;padding-right:6px}
.log-tools label{display:flex;align-items:center;gap:4px;cursor:pointer;white-space:nowrap}
@container(max-width:450px){.log-tools .grow{flex-basis:100%;height:0}.log-tools{row-gap:3px}.log-line{gap:4px}}

:global(.assistant-compact) .entry .line{padding-block:5px}
@media(max-width:1020px){.line{grid-template-columns:18px 1fr 74px 1.3fr 64px 180px;padding-inline:8px}.line>:nth-child(5){display:none}}
@media(max-width:820px){.line{grid-template-columns:18px 1fr 70px 1fr 62px}.controls{grid-column:2/-1;justify-content:start}.head>:last-child{display:none}.split{grid-template-columns:1fr;height:auto}.scroll{max-height:34vh}}
</style>
