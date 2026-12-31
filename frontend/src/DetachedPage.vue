<script setup>
import {ref,computed,shallowRef,onMounted,onUnmounted} from 'vue'
import AssistantWorkspace from './AssistantHost.vue'
import RunningWindows from './RunningWindows.vue'
import QuickSwitch from './QuickSwitch.vue'
import DiskManager from './DiskManager.vue'
import PerformanceMonitor from './PerformanceMonitor.vue'
import Checklist from './Checklist.vue'
import DojoRecords from './DojoRecords.vue'
import BountyTasks from './BountyTasks.vue'
import MysteryShop from './MysteryShop.vue'
import {chooseSkin} from './skins.js'
import {toolCatalog} from './useTabWindows.js'
import './dawn.css'
import './tab-windows.css'

const page=new URLSearchParams(location.search).get('detached')
const title=toolCatalog.find(t=>t.id===page)?.label||'运行窗口'
const content={windows:RunningWindows,blue:DojoRecords,checklist:Checklist,bounty:BountyTasks,shop:MysteryShop,switcher:QuickSwitch}[page]
const nativeCaption=ref(true)
const ready=ref(false),pinned=ref(false),panel=shallowRef(null),warning=ref(''),incoming=shallowRef(null)
const maximized=ref(false),canDock=ref(false),startupError=ref('')
const options=ref({})
const hasBridge=()=>typeof window.pywebview?.api?.detached_window==='function'
let startupTimer,starting=false,disposed=false
const notifyExit=ref(localStorage.getItem('notifyRoleExit')!=='off')
const roles=ref([]),states=ref({})
const roleLabel=a=>states.value[a.id]?.running?'定位窗口':'启动'
function setAlerts(v){notifyExit.value=v;localStorage.setItem('notifyRoleExit',v?'on':'off')}
async function request(action,payload={}){
 if(!hasBridge())throw Error('窗口尚未连接，请稍后再试')
 const r=await window.pywebview.api.detached_window(action,payload)
 if(!r?.ok)throw Error(r?.error||'窗口操作未完成')
 return r.data
}
const assistant=ref(null)
let assistantTimer
async function updateAssistant(){
 const context=await request('assistant_context')
 if(!context)throw Error('主窗口未就绪')
 if(disposed)return
 assistant.value=context
 if(warning.value===assistantWarning)warning.value=''
 scheduleAssistantRefresh()
}
const assistantWarning='角色状态刷新失败，正在重试'
function scheduleAssistantRefresh(){
 clearTimeout(assistantTimer)
 if(disposed)return
 assistantTimer=setTimeout(async()=>{
  try{await updateAssistant()}
  catch{
   if(disposed)return
   warning.value=assistantWarning
   scheduleAssistantRefresh()
  }
 },3000)
}
async function updateRoles(){
 const s=await window.pywebview.api.snapshot()
 roles.value=[...s.config.accounts,...s.config.pending]
 states.value=s.states
}
async function launchRole(id){await request('launch',{id});await updateRoles()}
const props=computed(()=>page==='windows'?{notifyExit:notifyExit.value,onAlerts:setAlerts,onMonitor:()=>action('monitor')}:page==='bounty'?{roles:roles.value,roleLabel,launchRole}:{})
async function action(name,payload={}){
 try{
  warning.value=''
  await request(name,payload)
  if(name==='pin')pinned.value=payload.enabled
 }catch(e){warning.value=e.message}
}
function syncFrame(){
 const root=document.querySelector('iframe')?.contentDocument?.documentElement
 if(root)Object.assign(root.dataset,document.documentElement.dataset)
}
function applySkin(skin){chooseSkin(skin);syncFrame()}
function onFrame(e){if(e.target.tagName==='IFRAME')syncFrame()}
let press=null
function startMove(event){
 if(event.button!==0||!event.isPrimary)return
 press={x:event.clientX,y:event.clientY,id:event.pointerId}
 event.currentTarget.setPointerCapture(event.pointerId)
}
function trackMove(event){
 if(!press||press.id!==event.pointerId||!(event.buttons&1))return
 if(Math.hypot(event.clientX-press.x,event.clientY-press.y)<4)return
 press=null
 event.currentTarget.releasePointerCapture(event.pointerId)
 action('move')
}
async function start(){
 if(disposed||starting||ready.value||!hasBridge())return
 starting=true
 startupError.value=''
 clearTimeout(startupTimer)
 try{
  const ctx=await request('context')
  nativeCaption.value=ctx.nativeCaption===true
  applySkin(ctx.skin);incoming.value=ctx.state
  pinned.value=!!ctx.pinned
  options.value=ctx.options||{}
  maximized.value=!!ctx.maximized
  if(page==='bounty')await updateRoles()
  if(page==='assistant')await updateAssistant()
  ready.value=true
 }catch(e){startupError.value='页面加载失败，请重试'}
 finally{starting=false}
}
function connect(){
 startupError.value=''
 clearTimeout(startupTimer)
 startupTimer=setTimeout(()=>{
  if(hasBridge())start()
  else startupError.value='暂时无法连接主窗口'
 },6000)
 start()
}
onMounted(()=>{
 window.__syncDetachedSkin=applySkin
 window.__setTabMaximized=value=>maximized.value=value
 window.__showDockTarget=value=>canDock.value=value
 window.__captureTab=()=>{
  if(!ready.value)return null
  try{return {ok:true,state:panel.value?.captureDetachedState()??incoming.value}}
  catch(e){warning.value=e.message;return {ok:false,error:e.message}}
 }
 document.addEventListener('load',onFrame,true)
 window.addEventListener('launcher-ui-scale',syncFrame)
 // pywebview creates an empty api object before registering the window functions.
 window.addEventListener('pywebviewready',start)
 connect()
})
onUnmounted(()=>{
 disposed=true
 clearTimeout(startupTimer)
 window.removeEventListener('pywebviewready',start)
 document.removeEventListener('load',onFrame,true)
 window.removeEventListener('launcher-ui-scale',syncFrame)
 clearTimeout(assistantTimer)
 delete window.__syncDetachedSkin
 delete window.__setTabMaximized
 delete window.__showDockTarget
 delete window.__captureTab
})
</script>
<template>
<div class="shell compact-workbench detached-shell">
 <div v-if="!nativeCaption" class="tab-strip" :class="{'can-dock':canDock}">
  <button :title="pinned?'取消置顶':'置顶窗口'" aria-label="置顶窗口" :aria-pressed="pinned" @click="action('pin',{enabled:!pinned})">
   <svg viewBox="0 0 16 16"><path class="pin-head" d="M5 2h6l-1 4 2.5 3v1h-9V9L6 6z"/><path d="M8 10v4"/></svg>
  </button>
  <button v-if="page==='windows'" title="收回主窗口" aria-label="收回主窗口" @click="action('dock')">
   <svg viewBox="0 0 16 16"><path d="M7 3H2v11h11V9M14 2 7 9m0-4v4h4"/></svg>
  </button>
  <div class="tab-grip" @pointerdown="startMove" @pointermove="trackMove" @lostpointercapture="press=null" @dblclick="action('maximize')">
   <span v-if="canDock">松开收回主窗口</span>
   <span v-else class="tab-name">{{title}}</span>
  </div>
  <button title="最小化" aria-label="最小化" @click="action('minimize')"><svg viewBox="0 0 16 16"><path d="M3 8.5h10"/></svg></button>
  <button :title="maximized?'还原':'最大化'" :aria-label="maximized?'还原':'最大化'" @click="action('maximize')">
   <svg viewBox="0 0 16 16"><path v-if="maximized" d="M5.5 5.5V2.5h8v8h-3m-8-5h8v8h-8z"/><rect v-else x="3" y="3" width="10" height="10" rx="1"/></svg>
  </button>
  <button class="tab-close" title="关闭" aria-label="关闭" @click="action('close')"><svg viewBox="0 0 16 16"><path d="M3 3l10 10M3 13 13 3"/></svg></button>
 </div>
 <div v-if="nativeCaption&&canDock" class="tab-warning">松开收回主窗口</div>
 <div v-if="warning"  class="tab-warning" role="alert" @click="warning=''">{{warning}}</div>
 <AssistantWorkspace :key="assistant.installedAt" v-if="ready&&page==='assistant'" ref="panel" visible resume
   :incoming-state="incoming" :roles="assistant.roles" :states="assistant.states" :green-mode="assistant.greenMode"
   :is-launching="id=>assistant.launching.includes(id)" :blocked="assistant.blocked" @manage="action('assistant_settings')" />
 <main v-else class="main blue-page">
  <QuickSwitch v-if="ready&&page==='switcher'" ref="panel" :request="request" :options="options"/>
  <DiskManager v-else-if="ready&&page==='disk'" ref="panel" :request="request"/>
  <PerformanceMonitor v-else-if="ready&&page==='monitor'" ref="panel" :request="request" :initial="incoming"/>
  <component v-else-if="ready" :is="content" ref="panel" v-bind="props" :incoming-state="incoming"/>
  <div v-else class="tab-loading" role="status">
   <template v-if="startupError">{{startupError}}<button @click="connect">重试</button></template>
   <template v-else>正在打开页面…</template>
  </div>
 </main>
</div>
</template>
<style scoped>
.detached-shell>.tab-strip{height:34px;border-bottom:1px solid color-mix(in srgb,currentColor 8%,transparent)}
.tab-name{justify-self:start;padding-left:5px;font-size:13px;font-weight:500;pointer-events:none}
.detached-shell>.tab-strip button[aria-pressed=true]{background:var(--skin-selection);color:var(--skin-text)}
</style>
