<script setup>
import {ref,computed,onMounted,onUnmounted,watch} from 'vue'
const props=defineProps({request:Function,options:Object,embedded:Boolean})
const prefs=ref({opacity:100,edge:false,group:'plan',...props.options})
const rows=ref([]),folded=ref(new Set()),query=ref(''),settings=ref(false)
const menu=ref(null),confirming=ref(false),error=ref(''),selected=ref(''),side=ref('')
const now=ref(Date.now()),busy=ref(false)
const groups=computed(()=>{
 const data=new Map(),role=prefs.value.group==='role',q=query.value.trim().toLowerCase()
 const ordered=role?[...rows.value].sort((a,b)=>a.groupIndex-b.groupIndex||a.roleIndex-b.roleIndex):rows.value
 for(const row of ordered){
  const name=role?row.group:row.plan
  if(q&&![name,row.label,row.server,row.pid].some(v=>String(v).toLowerCase().includes(q)))continue
  if(!data.has(name))data.set(name,[])
  data.get(name).push(row)
 }
 return [...data]
})
function duration(start){
 const minutes=Math.max(0,Math.floor((now.value-start)/60000))
 if(!Number.isFinite(minutes))return ''
 const hours=Math.floor(minutes/60)
 if(hours>=24)return Math.floor(hours/24)+'d'+(hours%24?' '+hours%24+'h':'')
 return (hours?hours+'h ':'')+minutes%60+'m'
}
function dismiss(){menu.value=null;confirming.value=false;settings.value=false}
function context(event,row){
 dismiss()
 menu.value={row,x:Math.max(4,Math.min(event.clientX,innerWidth-166)),y:Math.max(4,Math.min(event.clientY,innerHeight-148))}
}
function toggle(name){if(folded.value.has(name))folded.value.delete(name);else folded.value.add(name)}
let loading=false,timer,revision=0
async function refresh(){
 if(loading||side.value||document.hidden||busy.value)return
 const seq=revision
 loading=true
 try{
  const list=await props.request('switch',{op:'switcher'})
  if(seq!==revision)return
  rows.value=list
  now.value=Date.now()
  if(menu.value&&!list.some(row=>row.id===menu.value.row.id))dismiss()
 }catch(e){error.value=e.message}
 finally{loading=false}
}
async function act(row,op){
 if(busy.value)return
 busy.value=true;revision++;error.value='';dismiss()
 try{
  const result=await props.request('switch',{op,id:row.id})
  if(result?.focused===false)error.value='系统未切换输入焦点，请点击「'+row.label+'」窗口'
  if(op==='focus'||op==='restore')selected.value=row.id
 }catch(e){error.value=e.message}
 finally{busy.value=false;refresh()}
}
async function change(update){
 const next={...prefs.value,...update}
 try{
  await props.request('switch_settings',next)
  prefs.value=next
  if(update.group)folded.value.clear()
 }catch(e){error.value=e.message}
}
watch(()=>!!menu.value||settings.value,active=>props.request('interacting',{active}).catch(()=>{}))
function keydown(e){if(e.key==='Escape')dismiss()}
function outside(e){if(!e.target.closest('.switch-popup,.switch-settings,.switch-options'))dismiss()}
onMounted(()=>{
 window.__switchEdge=value=>{side.value=value;if(!value)refresh()}
 window.addEventListener('pointerdown',outside,true)
 window.addEventListener('keydown',keydown)
 window.addEventListener('focus',refresh)
 document.addEventListener('visibilitychange',refresh)
 refresh()
 timer=setInterval(refresh,3500)
})
onUnmounted(()=>{
 clearInterval(timer)
 delete window.__switchEdge
 window.removeEventListener('pointerdown',outside,true)
 window.removeEventListener('keydown',keydown)
 window.removeEventListener('focus',refresh)
 document.removeEventListener('visibilitychange',refresh)
})
defineExpose({captureDetachedState:()=>null})
</script>
<template>
 <section class="quick-switch">
  <div class="switch-head">
   <button v-for="(label,id) in {plan:'启动方案',role:'角色分组'}" :key="id" :aria-pressed="prefs.group===id" @click="change({group:id})">{{label}}</button>
   <span>{{rows.length}} 个</span>
   <button v-if="!embedded" class="switch-options" aria-label="速切设置" title="速切设置" :aria-expanded="settings" @click="settings=!settings">
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M2 6h4m4 0h8M2 14h8m4 0h4"/><circle cx="8" cy="6" r="2"/><circle cx="12" cy="14" r="2"/></svg>
   </button>
  </div>
  <div v-if="settings" class="switch-settings">
   <label>不透明度<input type="range" min="55" max="100" step="5" :value="prefs.opacity" @change="change({opacity:+$event.target.value})">{{prefs.opacity}}%</label>
   <label><input type="checkbox" :checked="prefs.edge" @change="change({edge:$event.target.checked})">靠近屏幕左右边缘时自动隐藏</label>
  </div>
  <input v-model="query" class="switch-search" type="search" aria-label="搜索窗口" placeholder="搜索角色、区服或进程号">
  <button v-if="error" class="switch-error" @click="error=''">{{error}}　×</button>
  <div class="switch-scroll" @scroll="dismiss">
   <section v-for="[name,members] in groups" :key="name">
    <button class="switch-group" :aria-expanded="!!query||!folded.has(name)" @click="toggle(name)">
     <span>{{!query&&folded.has(name)?'▸':'▾'}}</span><b>{{name}}</b><small>{{members.length}}</small>
    </button>
    <template v-if="query||!folded.has(name)">
     <button v-for="row in members" :key="row.id" class="switch-row" :class="{chosen:selected===row.id}"
       :title="row.label+' · '+row.server+'  PID '+row.pid" @click="act(row,'focus')" @contextmenu.prevent="context($event,row)">
      <i></i><strong>{{row.label}}</strong><small>{{row.server||'#'+row.pid}}</small><time title="进程运行时长">{{duration(row.started)}}</time>
     </button>
    </template>
   </section>
   <p v-if="!groups.length" class="switch-empty">{{rows.length?'没有匹配的窗口':'暂无运行中的游戏窗口'}}</p>
  </div>
  <div v-if="menu" class="switch-popup" :style="{left:menu.x+'px',top:menu.y+'px'}">
   <template v-if="confirming">
    <p>关闭「{{menu.row.label}}」的游戏窗口？</p>
    <button class="danger" @click="act(menu.row,'request_close')">确认关闭</button>
    <button @click="dismiss">取消</button>
   </template>
   <template v-else>
    <button @click="act(menu.row,'minimize')">最小化</button>
    <button @click="act(menu.row,'restore')">恢复窗口</button>
    <button class="danger" @click="confirming=true">关闭窗口…</button>
   </template>
  </div>
  <div v-if="side" class="edge-handle"></div>
 </section>
</template>
<style>
html:has(.quick-switch),body:has(.quick-switch),#app:has(.quick-switch),.shell.detached-shell:has(.quick-switch){min-width:0!important;min-height:0!important;width:100%!important;overflow:hidden}
:root .detached-shell>.main:has(.quick-switch){padding:0!important;min-width:0;display:flex}
.quick-switch{display:flex;flex-direction:column;flex:1;min-width:0;min-height:0;gap:9px;padding:10px;color:var(--skin-text,#272633);font-size:13px;user-select:none}
.quick-switch button{background:none;border:0;box-shadow:none;padding:6px 8px;min-width:0;min-height:0;height:auto;border-radius:5px;color:inherit;font:inherit;text-align:left;cursor:pointer}
.quick-switch button:hover,.quick-switch .chosen{background:var(--skin-selection,#e8e7ed)}
.switch-head,.switch-row,.switch-group,.switch-settings label{display:flex;align-items:center;gap:6px}
.switch-head{font-size:12px;gap:2px;flex-wrap:wrap}
.switch-head span{margin-left:auto;color:var(--skin-muted)}
.switch-head button[aria-pressed=true]{background:var(--skin-surface,#fff);box-shadow:0 1px 3px #281a3820;font-weight:600}
.switch-options svg{display:block}
.switch-settings{display:grid;gap:10px;font-size:12px;padding:8px}
.switch-settings input[type=range]{flex:1;min-width:40px;width:auto;accent-color:var(--skin-accent);padding:0;height:18px}
.quick-switch .switch-search{border:1px solid var(--skin-border,#ddd);background:var(--skin-surface,#fff);border-radius:6px;color:inherit;padding:7px 10px;font:inherit;min-width:0;width:100%;height:32px}
.switch-scroll{overflow:auto;min-height:0;flex:1;scrollbar-width:thin}
.quick-switch .switch-group,.quick-switch .switch-row{width:100%;padding:9px 8px}
.switch-group{color:var(--skin-muted)!important;font-size:12px!important}
.switch-group small{margin-left:auto}
.switch-row strong,.switch-row small,.switch-group b{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.switch-row strong{font-weight:500}
.switch-row small{max-width:34%}
.switch-row time,.switch-row small,.switch-group small,.switch-empty{color:var(--skin-muted);font-size:12px}
.switch-row time{white-space:nowrap;margin-left:auto;font-variant-numeric:tabular-nums}
.switch-row i{background:var(--skin-success,#418874);height:6px;width:6px;border-radius:50%;flex:none}
.switch-row.chosen{box-shadow:inset 3px 0 var(--skin-accent)}
.switch-empty{text-align:center;padding:24px 0}
.switch-popup{position:fixed;z-index:12;background:var(--skin-surface,#fff);padding:5px;border-radius:8px;border:1px solid var(--skin-border);box-shadow:0 6px 22px #211a3326;width:160px;box-sizing:border-box;overflow-wrap:anywhere}
.switch-popup p{margin:6px;max-height:48px;overflow:auto}
.switch-popup button{display:block;width:100%}
.quick-switch :is(.danger,.switch-error){color:var(--skin-danger,#a14233)}
.edge-handle{position:fixed;inset:0;background:var(--skin-accent,#875641);z-index:1000}
</style>
