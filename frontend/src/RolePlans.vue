<script setup>
import {ref,computed,onMounted,onUnmounted,watch} from 'vue'
const props=defineProps({visible:Boolean,resume:Boolean,roles:Array,states:Object,tab:String,launching:Function,blocked:Boolean})
import RoleDetail from './RoleDetail.vue'
const picker=ref(), panels=ref([]), revision=ref(0)
let layer=100
const addIds=ref([]),filter=ref(''),newGroup=ref(''),addScheme=ref('basic')
const groups=computed(()=>[...new Set(['未分组',...Object.values(data.value.plans).map(p=>p.group||'未分组')])])
const candidates=computed(()=>props.roles.filter(r=>!data.value.plans[r.id]&&name(r).includes(filter.value.trim())))
function openPicker(){
  addIds.value=[];filter.value='';newGroup.value='';addScheme.value=id.value||'basic';error.value=''
  picker.value.showModal()
}
async function add(){
  busy.value=true
  try{
    await request('add',{roles:[...addIds.value],scheme:addScheme.value,group:newGroup.value,mode:'auto'})
    collapsed.value.delete(newGroup.value.trim()||'未分组')
    resetFilters();error.value='';note.value='已添加 '+addIds.value.length+' 个角色'
    picker.value.close()
  }catch(e){error.value=e.message}finally{busy.value=false}
}
function openDetail(r){
  const panel=panels.value.find(p=>p.id===r.id)
  if(panel)panel.layer=++layer
  else panels.value.push({id:r.id,layer:++layer})
}
function raise(panel){
  if(panel.layer!==layer)panel.layer=++layer
}
const openPanels=computed(()=>panels.value.map(panel=>({
  panel, role:props.roles.find(r=>r.id===panel.id), scheme:data.value.schemes[data.value.plans[panel.id]?.scheme]
})).filter(p=>p.role&&p.scheme))
const collapsed=ref(new Set()),destination=ref('')
const grouped=computed(()=>groups.value.map(group=>{
  const members=visible.value.filter(r=>(data.value.plans[r.id].group||'未分组')===group)
  const ids=members.filter(eligible).map(r=>r.id)
  return {group,members,ids,checked:ids.filter(id=>selected.value.includes(id)).length}
}).filter(g=>g.members.length))
function selectGroup(g,on){
  const ids=new Set(selected.value)
  for(const id of g.ids)on?ids.add(id):ids.delete(id)
  selected.value=[...ids]
}
async function move(){
  busy.value=true
  error.value=note.value=''
  try{
    await request('move',{roles:[...selected.value],group:destination.value.trim()})
    collapsed.value.delete(destination.value.trim())
    selected.value=[]
    resetFilters();note.value='已更新日常分组'
  }catch(e){error.value=e.message}finally{busy.value=false}
}
const data=ref({schemes:{},plans:{},history:[],results:{},catalog:[]})
const id=ref('basic'),title=ref(''),tasks=ref([]),selected=ref([]),query=ref('')
const busy=ref(false),error=ref(''),note=ref(''),weekly=ref(false)
const name=r=>[r.nickname||r.name||r.id,r.server].filter(Boolean).join(' · ')
const stateFilter=ref('全部角色'),groupFilter=ref('')
const limit=ref(Number(localStorage.getItem('daily-limit'))||3),skipDone=ref(localStorage.getItem('daily-skip')!=='false'),closeAfter=ref(localStorage.getItem('daily-close')==='true')
const statuses=['全部角色','待执行','排队中','执行中','已完成','异常']
const roster=computed(()=>props.roles.filter(r=>data.value.plans[r.id]))
const overview=computed(()=>Object.fromEntries(roster.value.map(r=>{
  const d=data.value, result=d.results[r.id]||{}
  const tasks=d.schemes[d.plans[r.id].scheme]?.tasks||[]
  const labels=tasks.map(k=>result.rows?.[k]?.label||'待检测')
  const total=labels.filter(l=>l!=='今日未开放').length
  const done=labels.filter(l=>['已完成','今日已运行'].includes(l)).length
  const pos=d.queued?.indexOf(r.id)??-1
  const state=pos>=0?'排队中':d.running?.includes(r.id)?'执行中':!eligible(r)||result.failed?'异常':result.done?'已完成':'待执行'
  const detail=tasks.map((k,i)=>(d.catalog.find(c=>c.id===k)?.name||k)+' · '+labels[i]).join('\n')
  const summary=pos>=0?'排队第 '+(pos+1)+' 位':!eligible(r)?'待绑定':
    state==='已完成'?(total?'已完成':'今日未开放'):
    result.message?.startsWith('最近检测')?(result.failed?'上次执行有失败项':'待执行'):result.message||'待执行'
  return [r.id,{state,total,done,detail,summary,checked:result.checked?.slice(-8)||'—'}]
})))
const groupName=r=>data.value.plans[r.id].group||'未分组'
const matching=computed(()=>roster.value.filter(r=>(!groupFilter.value||groupName(r)===groupFilter.value)&&name(r).includes(query.value.trim())))
const tally=(roles,state)=>roles.filter(r=>state==='全部角色'||overview.value[r.id].state===state).length
const visible=computed(()=>matching.value.filter(r=>stateFilter.value==='全部角色'||overview.value[r.id].state===stateFilter.value))
const available=roles=>roles.filter(r=>eligible(r)&&!props.launching(r.id)&&
  !['执行中','排队中'].includes(overview.value[r.id].state)&&(!skipDone.value||!data.value.results[r.id]?.done)).map(r=>r.id)
const targets=computed(()=>available(visible.value.filter(r=>!selected.value.length||selected.value.includes(r.id))))
watch([stateFilter,groupFilter],()=>{selected.value=[]})
function resetFilters(){
  stateFilter.value='全部角色';groupFilter.value='';query.value='';selected.value=[]
}
const eligible=r=>r.confirmed&&r.server_id&&r.short_id
const selectable=computed(()=>visible.value.filter(eligible).map(r=>r.id))
const count=k=>props.roles.filter(r=>data.value.plans[r.id]?.scheme===k).length
const records=computed(()=>data.value.history.map(h=>({...h,who:name(props.roles.find(r=>r.id===h.role)||{id:h.role})})).filter(h=>h.who.includes(query.value.trim())))
function edit(key){
  id.value=key
  const s=data.value.schemes[key]
  title.value=s?.name||''
  tasks.value=[...(s?.tasks||[])]
  note.value=''
  weekly.value=false
}
watch(()=>props.tab,()=>{
  query.value=''
  selected.value=[]
  note.value=''
  if(!id.value)edit('basic')
})
watch(query,()=>{selected.value=[]})
let timer, polling=false, disposed=false, requestRevision=0
const loaded=ref(false)
async function request(action,payload={}){
  const revision=++requestRevision
  const response=await window.pywebview.api.role_plans(action,payload)
  if(disposed||revision!==requestRevision)return
  if(!response.ok)throw Error(response.error)
  data.value=response.data
  if(!loaded.value){loaded.value=true;edit('basic');if(data.value.active&&data.value.limit)limit.value=data.value.limit}
}
async function tick(){
  if(disposed||polling||busy.value||!window.pywebview?.api?.role_plans)return
  polling=true
  try{
    const wasActive=data.value.active
    await request('load')
    if(wasActive||data.value.active)revision.value++
  }catch(e){error.value=e.message}finally{polling=false}
}
// This view only observes the launcher-owned scheduler.
function syncPolling(){
  clearInterval(timer)
  if(!props.visible)return
  tick()
  timer=setInterval(tick,data.value.active?600:loaded.value?30000:1000)
}
watch([()=>props.visible,()=>!!data.value.active,loaded],syncPolling)
onMounted(syncPolling)
onUnmounted(()=>{disposed=true;clearInterval(timer)})
async function save(action,role,batchIds){
  if(busy.value)return
  busy.value=true
  error.value=note.value=''
  const scheme=id.value, label=title.value.trim(), ids=[...selected.value]
  try{
    if(['daily','batch'].includes(action)){
      if(!Number.isInteger(limit.value)||limit.value<1||limit.value>36)throw Error('请输入 1 到 36 的整数并发数')
      localStorage.setItem('daily-limit',String(limit.value))
    }
    await request(action,{scheme,name:label,tasks:[...tasks.value],roles:batchIds||ids,mode:'auto',role,
      limit:limit.value,skip_done:skipDone.value,close_after:closeAfter.value})
    if(action==='scheme'){
      edit(Object.keys(data.value.schemes).find(k=>data.value.schemes[k].name===label))
      note.value='方案已保存'
    }else if(action==='assign'||action==='remove'){
      note.value='已更新 '+ids.length+' 个角色'
      resetFilters()
    }else if(action==='cancel')note.value='已取消后续步骤'
    else{
      if(action==='batch')selected.value=[]
      const failed=(batchIds||[role]).filter(k=>data.value.results[k]?.failed)
      if(failed.length)error.value=failed.length+' 个角色启动异常，请查看角色进度'
    }
  }catch(e){error.value=e.message}finally{busy.value=false}
  if(['daily','batch'].includes(action)&&data.value.active)tick()
}
const manager=ref(),assignment=ref(),assignId=ref(''),assignRole=ref('')
const active=computed(()=>!!data.value.active)
function preferences(p){
 if(!active.value)limit.value=p.limit
 skipDone.value=p.skip;closeAfter.value=p.close
}
watch([limit,skipDone,closeAfter],([n,skip,close])=>{
 if(Number.isInteger(n)&&n>=1&&n<=36)localStorage.setItem('daily-limit',String(n))
 localStorage.setItem('daily-skip',String(skip))
 localStorage.setItem('daily-close',String(close))
})
function dirty(){
 const original=data.value.schemes[id.value]
 return title.value!==(original?.name||'')||JSON.stringify(tasks.value)!==JSON.stringify(original?.tasks||[])
}
function discard(){return !busy.value&&(!dirty()||window.confirm('要放弃未保存的方案修改吗？'))}
function manage(){
 error.value=''
 edit(id.value||'basic')
 manager.value.showModal()
}
function closeManager(){if(discard()){manager.value.close();edit(id.value||'basic')}}
function shift(i,delta){tasks.value.splice(i+delta,0,tasks.value.splice(i,1)[0])}
function assignOne(r){
 assignRole.value=r.id;assignId.value=data.value.plans[r.id].scheme;error.value=''
 assignment.value.showModal()
}
async function applyOne(){
 busy.value=true
 try{
  await request('assign',{roles:[assignRole.value],scheme:assignId.value,mode:'auto'})
  error.value='';assignment.value.close()
 }catch(e){error.value=e.message}finally{busy.value=false}
}
defineExpose({busy,active,occupied:computed(()=>(data.value.running||[]).map(k=>'role:'+k)),limit,skipDone,closeAfter,preferences,
 running:computed(()=>data.value.running?.length||0),queued:computed(()=>data.value.queued?.length||0),
 editing:()=>!!(picker.value?.open||manager.value?.open||assignment.value?.open)})
</script>

<template>
<div class="plan-panel">
  <div v-if="error||note" role="status" :class="{problem:error}">{{error||note}}</div>
  <dialog ref="assignment" @cancel="busy&&$event.preventDefault()">
    <h3>分配日常方案</h3>
    <label class="item" v-for="(s,k) in data.schemes" :key="k"><input type="radio" :value="k" v-model="assignId">{{s.name}}</label>
    <p class="problem" v-if="error">{{error}}</p>
    <div class="bar"><button @click="assignment.close()">取消</button><button class="primary" :disabled="busy" @click="applyOne">应用</button></div>
  </dialog>
  <dialog ref="manager" class="scheme-manager" @cancel.prevent="closeManager">
   <div class="bar"><h3>管理日常方案</h3><span :class="{problem:error}">{{error||note}}</span><button @click="closeManager">关闭</button></div>
   <div class="split">
    <section class="card library">
      <h3>日常方案</h3>
      <button v-for="(s,k) in data.schemes" :key="k" :disabled="busy" :class="{chosen:id===k}" @click="discard()&&edit(k)">
        <b>{{s.name}}</b><small>{{s.tasks.length}} 项 · {{count(k)}} 个角色</small>
      </button>
      <button :disabled="busy" @click="discard()&&edit('')">＋ 新建方案</button>
    </section>
    <section class="card">
      <div class="bar">
        <input v-model="title" aria-label="方案名称" placeholder="方案名称" maxlength="32" @input="note=''">
        <button class="primary" :disabled="busy||!title.trim()||!tasks.length||weekly" @click="save('scheme')">保存方案</button>
      </div>
      <div class="bar"><button :disabled="!id||busy" @click="id='';title=title.slice(0,28)+' 副本'">复制方案</button><small>关联 {{count(id)}} 个角色</small></div>
      <div class="steps"><span v-for="(k,i) in tasks" :key="k">{{i+1}}　{{data.catalog.find(c=>c.id===k)?.name||k}}
        <button :disabled="i===0" @click="shift(i,-1)">‹</button><button :disabled="i===tasks.length-1" @click="shift(i,1)">›</button>
      </span></div>
      <div class="bar"><button :class="{chosen:!weekly}" @click="weekly=false">日常 · {{tasks.length}}</button><button :class="{chosen:weekly}" @click="weekly=true">周常</button></div>
      <p v-if="weekly">周常计划待接入，现有进度可在日常清单查看。</p>
      <template v-else>
        <p>本机记录项只看当天方案执行成功的记录，无法确认手动完成情况。地域鬼王未打满会重跑完整轮。</p>
        <details v-for="auto in [true,false]" :key="String(auto)" :open="auto">
        <summary>{{auto?'自动执行':'仅检测'}}</summary>
        <label class="item" v-for="t in data.catalog.filter(c=>!!c.auto===auto)" :key="t.id">
          <input type="checkbox" v-model="tasks" :value="t.id" @change="note=''">
          <small>{{tasks.indexOf(t.id)+1||''}}</small><span>{{t.name}}</span>
          <small :class="{live:t.auto}">{{t.local?'本机记录':t.auto?'可补做':'只检测'}}</small>
        </label></details>
      </template>
    </section>
  </div>
  </dialog>
  <section v-if="tab==='角色分配'" class="card">
    <div class="overview">
      <button v-for="label in statuses" :key="label" :aria-pressed="stateFilter===label"
        :class="{chosen:stateFilter===label}" @click="stateFilter=label">
        {{label}} <strong :class="{live:label==='已完成',bad:label==='异常'&&tally(matching,label)}">{{tally(matching,label)}}</strong>
      </button>
    </div>
    <div class="bar controls">
      <input v-model="query" type="search" placeholder="搜索角色或区服" aria-label="搜索角色或区服">
      <select v-model="groupFilter" aria-label="筛选分组"><option value="">全部分组</option><option v-for="g in groups" :key="g">{{g}}</option></select>
      <button @click="openPicker">＋ 添加角色</button><button :disabled="!loaded||busy" @click="manage">管理方案</button>
      <label class="limit">日常并发 <input type="number" min="1" max="36" v-model.number="limit" :disabled="!!data.active"></label>
      <label><input type="checkbox" v-model="skipDone"> 仅未完成</label>
      <label title="只关闭本次启动且确认完成的游戏，已打开的窗口会保留"><input type="checkbox" v-model="closeAfter"> 完成后关闭新开窗口</label>
      <button class="primary" :disabled="busy||blocked||!targets.length" @click="save('batch',null,targets)">{{selected.length?'启动所选':'启动一键日常'}}（{{targets.length}}）</button>
      <button v-if="data.active" :disabled="busy" @click="save('cancel')">全部停止</button>
    </div>
    <div class="bar grouping" v-show="selected.length">
      <span>已选 {{selected.length}} 个角色</span>
      <select :value="id" aria-label="日常方案" @change="edit($event.target.value)"><option v-for="(s,k) in data.schemes" :key="k" :value="k">{{s.name}}</option></select>
      <button :disabled="busy||!selected.length||!id" @click="save('assign')">分配方案</button>
      <input v-model="destination" list="assistant-groups" placeholder="选择或输入新分组" aria-label="目标分组">
      <datalist id="assistant-groups"><option v-for="g in groups" :key="g" :value="g"/></datalist>
      <button :disabled="busy||blocked||!selected.length||!destination.trim()" @click="move">移入分组</button>
      <button :disabled="busy" @click="save('remove')">从日常名单移除</button>
    </div>
    <p>点击角色名查看详情和日志。批量启动仅包含当前筛选范围，勾选后仅启动所选。地域鬼王可能重打，同心队会一键预存。</p>
    <table class="roster"><colgroup><col style="width:21%"><col style="width:12%"><col style="width:11%"><col style="width:17%"><col><col style="width:11%"><col style="width:122px"></colgroup>
    <thead><tr><th><input type="checkbox" aria-label="全选当前角色" :checked="!!selectable.length&&selected.length===selectable.length" @change="selected=$event.target.checked?[...selectable]:[]"> 角色</th><th>日常方案</th><th>游戏窗口</th><th>今日进度</th><th>当前任务</th><th>最近检测</th><th></th></tr></thead>
    <tbody v-for="g in grouped" :key="g.group">
    <tr class="group-heading"><td colspan="7">
      <button v-if="!selected.length" class="run-group" :disabled="busy||blocked||!available(g.members).length" @click="save('batch',null,available(g.members))">启动本组（{{available(g.members).length}}）</button>
      <input type="checkbox" :aria-label="'选择分组 '+g.group" :disabled="busy||!g.ids.length" :checked="!!g.checked&&g.checked===g.ids.length" :indeterminate="!!g.checked&&g.checked<g.ids.length" @change="selectGroup(g,$event.target.checked)">
      <button :aria-expanded="!collapsed.has(g.group)" @click="collapsed.has(g.group)?collapsed.delete(g.group):collapsed.add(g.group)">{{collapsed.has(g.group)?'▸':'▾'}} {{g.group}} · {{g.members.length}}</button>
      <small class="counts">已完成 {{tally(g.members,'已完成')}}　执行中 {{tally(g.members,'执行中')}}　异常 {{tally(g.members,'异常')}}</small>
      <small v-if="g.checked">已选 {{g.checked}}</small>
    </td></tr>
    <tr v-for="r in g.members" v-show="!collapsed.has(g.group)" :key="r.id" :class="{chosen:selected.includes(r.id)}">
      <td><label><input type="checkbox" v-model="selected" :disabled="!eligible(r)||busy" :value="r.id"></label><button class="person" @click="openDetail(r)">{{name(r)}}</button></td>
      <td><button class="person" @click="assignOne(r)">{{data.schemes[data.plans[r.id]?.scheme]?.name||'未分配'}}</button></td>
      <td><span :class="{live:states[r.id]?.running}">{{launching(r.id)?'启动中':states[r.id]?.running?'● 已运行':'未启动'}}</span></td>
      <td :title="overview[r.id].detail">
        <div class="meter"><progress :max="overview[r.id].total||1" :value="overview[r.id].done" :aria-label="name(r)+' 今日进度'"/>
          {{overview[r.id].done}}/{{overview[r.id].total}}</div>
      </td>
      <td class="task-stage" :class="{live:overview[r.id].state==='已完成',bad:overview[r.id].state==='异常'}">{{overview[r.id].summary}}</td>
      <td>{{overview[r.id].checked}}</td>
      <td class="operations">
        <button v-if="data.queued?.includes(r.id)" :disabled="busy" @click="save('cancel',r.id)">取消排队</button>
        <button v-else-if="data.running?.includes(r.id)" :disabled="busy" @click="save('cancel',r.id)">停止本角色</button>
        <button v-else :class="{primary:overview[r.id].state!=='已完成'}" :disabled="!eligible(r)||busy||blocked||launching(r.id)" @click="save('daily',r.id)">{{overview[r.id].state==='已完成'?'重新执行':overview[r.id].state==='异常'?'重试':'启动'}}</button>
      </td>
    </tr></tbody></table>
    <p v-if="!visible.length">当前没有匹配的角色，请添加角色或调整筛选条件。</p>
    <dialog ref="picker">
      <div class="bar"><h3>添加角色</h3><button @click="picker.close()">关闭</button></div>
      <p>只添加已确认身份的角色。这里的分组独立于角色管理。</p>
      <div class="bar">
        <input v-model="filter" type="search" placeholder="搜索待添加角色">
        <input v-model="newGroup" list="assistant-groups" maxlength="32" placeholder="选择或新建分组">
        <select v-model="addScheme" aria-label="添加时使用方案"><option v-for="(s,k) in data.schemes" :key="k" :value="k">{{s.name}}</option></select>
      </div>
      <div class="choices">
        <label v-for="r in candidates" :key="r.id"><input type="checkbox" :value="r.id" v-model="addIds" :disabled="!eligible(r)"> {{name(r)}} {{eligible(r)?'':'· 待绑定'}}</label>
        <p v-if="!candidates.length">没有可添加的角色</p>
      </div>
      <div class="bar"><span class="problem">{{error}}</span><button class="primary" :disabled="!addIds.length||busy" @click="add">添加所选角色（{{addIds.length}}）</button></div>
    </dialog>
    <RoleDetail v-for="({panel,role,scheme},index) in openPanels" :key="panel.id"
      :role="panel.id" :title="name(role)" :scheme="scheme" :catalog="data.catalog"
      :progress="data.results[panel.id]||{}" :running="!!data.running?.includes(panel.id)"
      :history="data.history.filter(h=>h.role===panel.id)" :revision="revision" :day="data.day"
      :slot-index="index" :count="openPanels.length" :layer="panel.layer"
      @raise="raise(panel)" @close="panels=panels.filter(p=>p.id!==panel.id)" />
  </section>
  <section class="card" v-else-if="tab==='运行记录'">
    <div class="bar"><h3>方案执行记录</h3><input v-model="query" type="search" placeholder="搜索角色或区服"></div>
    <p>显示最近 200 条方案记录。</p>
    <table><thead><tr><th>时间</th><th>角色</th><th>方案</th><th>执行情况</th></tr></thead>
    <tbody><tr v-for="(h,i) in records" :key="i"><td>{{h.time}}</td><td>{{h.who}}</td><td>{{h.scheme}}</td><td>{{h.message}}</td></tr></tbody></table>
    <p v-if="!records.length">暂无匹配的执行记录</p>
  </section>
</div>
</template>

<style scoped>
dialog{margin:auto;width:min(760px,90vw);padding:22px;border-radius:10px;border:1px solid var(--skin-border,var(--line));background:var(--skin-surface,#fffbf5);color:inherit}
dialog::backdrop{background:#23180855}
dialog .bar{justify-content:space-between}
.choices{max-height:52vh;overflow:auto;margin:16px 0;line-height:1.9;overflow-wrap:anywhere}
.choices{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.choices label{padding:8px;background:#b8843910}
.person{background:transparent;border:0;box-shadow:none}
.person:hover{text-decoration:underline}
.plan-panel{overflow:auto;min-height:0;flex:1}
.split{display:grid;grid-template-columns:minmax(180px,25%) 1fr;gap:16px;align-items:start}
section.card{padding:18px;margin:0;box-shadow:none}
.library button{display:block;width:100%;text-align:left;height:auto;margin-top:10px;padding:12px;white-space:normal}
.library small{display:block;margin-top:5px}
.bar,.item{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.item{cursor:pointer;border-top:1px solid var(--skin-border,var(--line));padding:11px 0}
.item span{flex:1}
.grouping{margin:12px 0}
.group-heading td{background:#ad853419;padding:4px 8px}
.group-heading button{border:none;background:transparent;font-weight:600}
.operations{text-align:right;white-space:nowrap}
.operations button+button{margin-left:8px}
.item small:first-of-type{width:22px}
h3{margin:0}
small,p{opacity:.82;line-height:1.6}
p,[role=status]{font-size:13px;margin:12px 0}
.chosen{background:#b8843926;border-color:#bf965b}
.live,[role=status]{color:var(--skin-success,#34745b)}
[role=status].problem{color:var(--skin-danger,#aa3423)}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:12px 8px;border-bottom:1px solid var(--skin-border,var(--line))}
th{background:#b8843912;white-space:nowrap}
td:first-child{white-space:nowrap}
input[type=checkbox]{accent-color:#916442;vertical-align:middle}
.roster{min-width:930px}
.overview{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:18px}
.overview button{display:flex;gap:18px;align-items:center;justify-content:space-between;flex:1;padding:12px 16px}
.overview strong{font-size:20px;font-variant-numeric:tabular-nums}
.controls label{display:flex;gap:6px;align-items:center;white-space:nowrap}
.limit{margin-left:auto}
.controls input[type=number]{width:65px}
.group-heading .run-group{float:right;border:1px solid var(--line);font-weight:400;background:var(--skin-surface,#fffbf5)}
.counts{margin-right:16px}
.task-stage{max-width:310px;overflow-wrap:anywhere}
.meter{display:flex;align-items:center;gap:10px;font-variant-numeric:tabular-nums}
progress{width:clamp(66px,7vw,135px);height:7px;appearance:none}
progress::-webkit-progress-bar{background:#aa875828;border-radius:8px}
progress::-webkit-progress-value{background:var(--skin-success,#648771);border-radius:8px}
.bad{color:var(--skin-danger,#ae432e)}
.operations button{min-width:82px}
dialog.scheme-manager{width:min(990px,94vw);max-height:90vh;overflow:auto}
.scheme-manager .split{margin-top:12px}
.steps{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}
.steps span,summary{padding:8px;background:#a8753514}
summary{cursor:pointer}
.steps button{min-height:22px;padding:0 5px;background:none;box-shadow:none;border:0}
@media(max-width:800px){.split{grid-template-columns:1fr}.library button{display:inline-block;width:auto}}
</style>
