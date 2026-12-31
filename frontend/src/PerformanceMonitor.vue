<script setup>
import {ref,computed,shallowRef,onMounted,onUnmounted} from 'vue'
import MetricGraph from './MetricGraph.vue'
const props=defineProps({request:Function,initial:Object})
const rows=shallowRef([]),history=shallowRef([]),error=ref(''),loaded=ref(false)
const selected=ref(props.initial?.id||''),query=ref(''),paused=ref(false)
const sort=ref(props.initial?.sort||'memory'),view=ref(props.initial?.view||'both')
const modes={both:'双图',cpu:'CPU',memory:'内存'}
const metrics=computed(()=>view.value==='both'?['cpu','memory']:[view.value])
const current=computed(()=>rows.value.find(r=>r.id===selected.value))
const high=computed(()=>rows.value.filter(r=>r.alerts?.length).length)
const cpu=v=>Number.isFinite(v)?v.toFixed(1)+'%':'—'
const memory=v=>!Number.isFinite(v)?'—':v<1073741824?Math.round(v/1048576)+' MiB':(v/1073741824).toFixed(2)+' GiB'
const format={cpu,memory}
const list=computed(()=>{
 const q=query.value.toLowerCase().trim()
 return rows.value.filter(r=>!q||[r.label,r.title,r.server,r.pid,r.plan,r.group].some(s=>String(s||'').toLowerCase().includes(q)))
   .sort((a,b)=>(b[sort.value]??-1)-(a[sort.value]??-1)||a.pid-b.pid)
})
const points=computed(()=>{
 const now=history.value.at(-1)?.time
 return history.value.map(({time,values})=>{
  const records=Object.values(values)
  const sum=i=>records.length&&records.every(r=>Number.isFinite(r[i]))?records.reduce((s,r)=>s+r[i],0):null
  return {x:600-(now-time)/100,t:time,values,total:[sum(0),sum(1)]}
 })
})
const total=computed(()=>points.value.at(-1)?.total||[])
function series(id,metric){
 const i=metric==='cpu'?0:1
 return points.value.map(({x,t,values,total})=>({x,t,v:(id?values[id]:total)?.[i]}))
}
const sparkKey=computed(()=>view.value==='both'?sort.value:view.value)
const itemName=row=>row.label||row.title||'游戏窗口'
const stamp=ref('')
let disposed=false,loading=false,timer
async function refresh(){
 if(disposed||loading||paused.value||document.hidden)return
 loading=true
 clearTimeout(timer)
 try{
  const reply=await props.request('sample',{since:history.value.at(-1)?.time??0})
  if(disposed||paused.value)return
  const next=history.value.concat(reply.history)
  const end=next.at(-1)?.time||0
  history.value=next.filter(p=>end-p.time<=60000)
  rows.value=reply.rows
  if(selected.value&&!current.value)selected.value=''
  if(reply.history.length)stamp.value=new Date().toLocaleTimeString('zh-CN',{hour12:false})
  error.value=''
  loaded.value=true
 }catch(e){error.value=e.message}
 finally{
  loading=false
  if(!disposed&&!paused.value&&!document.hidden)timer=setTimeout(refresh,2000)
 }
}
function toggle(){
 paused.value=!paused.value
 if(paused.value)clearTimeout(timer)
 else refresh()
}
onMounted(()=>{refresh();document.addEventListener('visibilitychange',refresh)})
onUnmounted(()=>{disposed=true;clearTimeout(timer);document.removeEventListener('visibilitychange',refresh)})
defineExpose({captureDetachedState:()=>({id:selected.value,sort:sort.value,view:view.value})})
</script>
<template>
 <div class="performance-page">
  <aside>
   <div class="find">
    <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="8" cy="8" r="5.8"/><path d="m12.4 12.4 5 5"/></svg>
    <input type="search" v-model="query" aria-label="搜索窗口" placeholder="搜索角色、方案或 PID">
   </div>
   <button class="window-item overview" :aria-pressed="!selected" @click="selected=''">
    <span><b>全部窗口　{{rows.length}}</b><small>{{cpu(total[0])}}　{{memory(total[1])}}</small></span>
    <MetricGraph mini :samples="series('',sparkKey)" :metric="sparkKey" :format="format[sparkKey]"/>
   </button>
   <div class="list-heading">运行中 · {{list.length}}
    <select aria-label="窗口排序" v-model="sort"><option value="memory">内存从高到低</option><option value="cpu">CPU 从高到低</option></select>
   </div>
   <div class="process-list">
    <button v-for="r in list" :key="r.id" :aria-pressed="selected===r.id" @click="selected=r.id"
      class="window-item" :title="[itemName(r),r.server,'PID '+r.pid,...r.alerts||[]].filter(Boolean).join(' · ')">
     <span>
      <b><i v-if="r.alerts?.length" class="warn">● </i>{{itemName(r)}}</b>
      <small>{{r.server||'PID '+r.pid}}<template v-if="r.server"> · {{r.pid}}</template></small>
      <small>{{cpu(r.cpu)}}　{{memory(r.memory)}}</small>
     </span>
     <MetricGraph mini :samples="series(r.id,sparkKey)" :metric="sparkKey" :format="format[sparkKey]"/>
    </button>
    <p v-if="query&&!list.length">没有匹配的窗口</p>
   </div>
  </aside>
  <section class="detail">
   <div class="monitor-head">
    <div class="identity">
     <h1>{{current?itemName(current):'全部窗口'}}</h1>
     <small v-if="current">{{[current.server,current.plan,'PID '+current.pid].filter(Boolean).join(' · ')}}</small>
     <small v-else>游戏进程合计 · {{rows.length}} 个窗口</small>
    </div>
    <div class="mode" aria-label="图表布局">
     <button v-for="(name,key) in modes" :key="key" :aria-pressed="view===key" @click="view=key">{{name}}</button>
    </div>
    <button class="pause" @click="toggle">
     <svg viewBox="0 0 16 16" fill="currentColor"><path :d="paused?'M4 2l10 6-10 6z':'M4 3h3v10H4zm5 0h3v10H9z'"/></svg>
     {{paused?'继续':'暂停'}}
    </button>
   </div>
   <div v-if="error" class="warn" role="alert">{{error}}　<button @click="refresh">重试</button></div>
   <div v-if="!rows.length" class="empty">
    <svg viewBox="0 0 54 38" stroke="currentColor" stroke-width="2" fill="none" stroke-linejoin="round">
     <rect x="2" y="2" width="50" height="30" rx="4"/><path d="M18 37h18M7 19h9l5-10 8 16 5-12 4 6h9"/>
    </svg>
    {{error?'暂时无法获取性能信息':loaded?'暂无运行中的游戏窗口':'正在获取窗口信息…'}}
    <small v-if="loaded&&!error">{{paused?'继续监控后更新窗口列表':'游戏启动后将自动显示占用趋势'}}</small>
   </div>
   <div v-else class="graphs" :class="{single:view!=='both'}">
    <MetricGraph v-for="k in metrics" :key="k" :samples="series(selected,k)" :metric="k" :format="format[k]"/>
   </div>
   <footer>
    <span class="state" :class="{idle:paused||error}">{{paused?'已暂停':error?'采样失败':'每 2 秒更新'}}　{{stamp}}</span>
    <span v-if="current?.alerts?.length" class="warn">{{current.alerts.join(' · ')}}</span>
    <span v-else-if="!current&&high" class="warn" title="连续 30 秒 CPU ≥ 25% 或内存 ≥ 4 GiB">{{high}} 个窗口占用偏高</span>
    <span>CPU 按整机占比计算 · 工作集可能包含共享内存</span>
   </footer>
  </section>
 </div>
</template>
<style scoped>
.performance-page{
 --fg:var(--skin-text,#38352f);--muted:var(--skin-muted,#796f62);--border:var(--skin-border,#ded4c6);--panel:var(--skin-surface,#fffbf5);
 --cpu:#0786ba;--mem:#7560d5;--chart:color-mix(in srgb,var(--panel) 62%,transparent);
 color:var(--fg);font-size:13px;display:grid;grid-template-columns:clamp(232px,22vw,300px) minmax(0,1fr);grid-template-rows:minmax(0,1fr);
 gap:12px;padding:10px 12px 10px 8px;box-sizing:border-box;width:100%;height:100%;min-height:0;flex:1
}
:root[data-skin=ink] .performance-page{--cpu:#53c4eb;--mem:#b6a1ff}
:root[data-skin=dawn] .performance-page{--panel:#fdfbfc;--muted:#636476;--chart:#fafafd99}
aside,.detail{display:flex;flex-direction:column;min-width:0;min-height:0}
.performance-page :is(button,input,select){font:inherit;box-shadow:none;padding:0;margin:0;background:none;border:0;min-width:0;min-height:0;height:auto;color:inherit}
.performance-page button{cursor:pointer;border-radius:6px}
.performance-page button:hover{background:color-mix(in srgb,var(--fg) 6%,transparent)}
.find,.performance-page button.pause,.mode,.detail{background:color-mix(in srgb,var(--panel) 76%,transparent);border:1px solid var(--border);border-radius:6px}
.find{margin:0 4px 10px;padding:7px 9px;display:flex;align-items:center;gap:7px}
.find input{width:100%;outline:none}
.find:focus-within{border-color:var(--skin-accent)}
.find svg,.pause svg{width:15px;height:15px;flex:none}
.performance-page .window-item{display:flex;align-items:center;text-align:left;width:100%;padding:10px;gap:7px;position:relative;border:1px solid transparent}
.window-item span{flex:1;min-width:0}
.window-item b,.window-item small,.identity small,h1{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.window-item b{font-weight:500;font-size:14px}
small,.list-heading,.process-list p,footer{color:var(--muted);font-size:12px}
small{margin-top:4px;font-variant-numeric:tabular-nums}
.performance-page .window-item[aria-pressed=true]{background:var(--chart);border-color:var(--border)}
.window-item[aria-pressed=true]:before{content:'';position:absolute;left:0;top:32%;bottom:32%;width:3px;background:var(--skin-accent,#89513c);border-radius:3px}
.list-heading,.monitor-head,footer{display:flex;align-items:center;gap:10px}
.list-heading{justify-content:space-between;margin:10px 6px 4px}
.list-heading select{padding:5px;cursor:pointer;width:auto;max-width:138px}
.list-heading option{background:var(--panel);color:var(--fg)}
.process-list{overflow:auto;scrollbar-width:thin;flex:1}
.process-list p{text-align:center}
.detail{padding:18px 20px 12px;gap:18px;border-radius:9px;overflow:auto}
.identity{margin-right:auto;min-width:0}
h1{font-size:21px;font-weight:550;line-height:1.35;margin:0}
.mode,.pause{display:flex;align-items:center;flex:none;gap:3px;padding:2px}
.mode button{padding:5px 12px;border-radius:4px}
.mode button[aria-pressed=true]{background:var(--panel);box-shadow:0 0 0 1px var(--border),0 1px 3px #25232d17}
.performance-page button.pause{padding:7px 10px;gap:5px}
.graphs{display:grid;flex:1;gap:19px;grid-auto-rows:minmax(158px,1fr);min-height:335px}
.graphs.single{min-height:175px}
footer{justify-content:space-between;flex-wrap:wrap;border-top:1px solid var(--border);padding-top:10px}
.state:before{content:'';display:inline-block;width:6px;height:6px;border-radius:50%;margin:0 7px 2px 0;background:#40967a}
.state.idle:before{background:#c08e40}
.warn{font-style:normal;color:var(--skin-danger,#bb5936)}
.empty{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;font-size:15px}
.empty svg{width:48px;color:var(--muted);margin-bottom:10px}
@media(max-width:950px){.detail{padding:12px;gap:12px}.performance-page{gap:7px}.mode button{padding:5px 8px}}
</style>
<style>
:root .shell.detached-shell>.main:has(.performance-page){padding:0!important;display:flex;min-width:0}
</style>
