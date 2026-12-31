import {reactive,ref,computed,shallowReactive,onMounted,onUnmounted,watch} from 'vue'
import {activeSkin} from './skins.js'

export const toolCatalog=[
 {id:'blue',icon:'M4 20V4h16v16zM8 15v-3m4 3V8m4 7v-5',label:'资源记录',description:'按角色查看奖励邮件和每月收获'},
 {id:'checklist',icon:'m3 6 2 2 3-4m-5 9 2 2 3-4m4-5h9m-9 7h9M4 20h17',label:'日常清单',description:'跟踪每日、每周任务和到期提醒'},
 {id:'bounty',icon:'M5 4h14v16H5zM9 9h6m-6 5h4M3 4h18M3 20h18',label:'每日悬赏',description:'按奖励查看协作和分享任务'},
 {id:'shop',icon:'M3 10l2-6h14l2 6H3zm2 0v10h14V10m-9 10v-6h4v6',label:'神秘商店',description:'按羁绊筛选商品，比较各角色的最低价'},
 {id:'assistant',green:true,icon:'M4 5h16v16H4zM8 3v4m8-4v4M4 10h16m-11 5 2 2 4-4',label:'日常助手',description:'执行单项任务，管理日常方案与角色分配'},
 {id:'switcher',green:true,icon:'M3 4h14v4H7v9H3zM7 8h14v12H7zM10 14h8m-3-3 3 3-3 3',label:'窗口速切',description:'按方案或角色分组，一键切换游戏窗口'},
 {id:'monitor',green:true,icon:'M2 12h5l3-8 4 16 3-8h5',label:'多开监控',description:'查看各窗口的 CPU 和内存占用趋势'},
 {id:'disk',green:true,icon:'M3 14l3-10h12l3 10v6H3zM3 14h18M6 17h2m2 0h1',label:'磁盘管理',description:'统计角色占用，管理共享资源和清理缓存'}
]
const tabNames={windows:'运行窗口'}

export function useTabWindows({page,navigate,tell,greenMode,assistantAvailable,hiddenNavItems,launchRole,notifyExit,setExitAlerts,uiScaleState}) {
 const detached=reactive(new Set()),pending=ref(''),states=shallowReactive({})
 const refs=Object.fromEntries(["windows",...toolCatalog.map(t=>t.id)].map(k=>[k,ref(null)]))
 const menu=ref(null),hint=ref(null)
 const pinnedTools=ref([]),order=ref(toolCatalog.map(t=>t.id))
 const visibleTools=computed(()=>order.value.map(id=>toolCatalog.find(t=>t.id===id)).filter(t=>(t.id!=='assistant'||assistantAvailable.value)&&(!greenMode.value||t.green)&&!hiddenNavItems.value.includes(t.id)))
 const shortcuts=computed(()=>visibleTools.value.filter(t=>pinnedTools.value.includes(t.id)))
 const loaded=ref(false)
 const trayLayout=computed(()=>JSON.stringify(loaded.value?visibleTools.value.map(t=>({
  id:t.id,pinned:pinnedTools.value.includes(t.id),open:detached.has(t.id)
 })):[]))
 // Keep native menu updates in order even when several tools close together.
 let trayUpdate=Promise.resolve()
 watch([trayLayout,activeSkin],([layout,skin])=>{
  trayUpdate=trayUpdate.then(()=>{
   if(layout===trayLayout.value)return call('tray','',{items:JSON.parse(layout),skin})
  }).catch(e=>tell(e.message))
 })
 let saving=false
 async function customize(id,target){
  menu.value=null
  if(saving||!allowed(id))return
  const ids=[...order.value],pins=[...pinnedTools.value]
  if(target){
   const visible=visibleTools.value.map(t=>t.id)
   if(id===target||!visible.includes(target))return
   const index=visible.indexOf(target)
   visible.splice(visible.indexOf(id),1)
   visible.splice(index,0,id)
   let i=0
   ids.forEach((k,j)=>{if(visible.includes(k))ids[j]=visible[i++]})
  }else if(pins.includes(id))pins.splice(pins.indexOf(id),1)
  else pins.push(id)
  saving=true
  try{
   await call('customize','',{order:ids,pinned:pins})
   order.value=ids
   pinnedTools.value=pins
  }catch(e){tell(e.message)}
  finally{saving=false}
 }
 function toolMenu(e,key){
  menu.value={key,x:Math.max(4,Math.min(e.clientX,innerWidth-176)),y:Math.max(4,Math.min(e.clientY,innerHeight-56))}
 }
 async function loadTools(){
  try{
   const {pages,navigation={}}=await call('list')
   for(const key of pages)detached.add(key)
   const known=order.value
   if(Array.isArray(navigation.order))order.value=[...new Set([...navigation.order.filter(id=>known.includes(id)),...known])]
   if(Array.isArray(navigation.pinned))pinnedTools.value=known.filter(id=>navigation.pinned.includes(id))
   loaded.value=true
  }catch(e){tell(e.message)}
 }
 let drag=null, blockClick='', timer
 const api=()=>window.pywebview?.api
 const allowed=key=>key==='windows'||visibleTools.value.some(t=>t.id===key)
 async function call(action,key='',payload={}){
  const reply=await api().detach_tab(action,key,payload)
  if(!reply.ok)throw Error(reply.error||'窗口操作失败')
  return reply.data
 }
 function sync(){
  if(detached.size)call('sync','',{skin:activeSkin.value}).catch(e=>tell(e.message))
 }
 watch([activeSkin,()=>uiScaleState.value.mode,()=>uiScaleState.value.percent],sync)
 function dropZone(){
  const rect=document.querySelector('.shell>.sidebar')?.getBoundingClientRect()
  if(!rect||!innerWidth||!innerHeight)return null
  // Ratios map CSS coordinates to WebView client pixels even with launcher zoom.
  return [rect.left/innerWidth,rect.top/innerHeight,rect.right/innerWidth,rect.bottom/innerHeight]
 }
 async function openPinned(key){
  if(!shortcuts.value.some(t=>t.id===key)||pending.value)return
  if(detached.has(key)){
   try{await call('close',key,{dock:true})}catch(e){tell(e.message)}
  }else await navigate(key)
 }
 watch(shortcuts,list=>{
  if(toolCatalog.some(t=>t.id===page.value)&&!list.some(t=>t.id===page.value))navigate(visibleTools.value.length?'tools':'plans')
 })
 async function separate(key,tear=false){
  menu.value=null
  if(pending.value||!allowed(key))return
  pending.value=key
  try{
   // The host reactivates an existing tool or creates it if it has closed.
   if(key==='windows'&&detached.has(key)){await call('focus',key);return}
   const state=refs[key]?.value?.captureDetachedState?.()??states[key]??null
   const result=await call('open',key,{skin:activeSkin.value,state,dragZone:tear?dropZone():null})
   if(!result.pages.includes(key))return
   detached.add(key)
   if(page.value===key&&!await navigate('plans')){
    await call('close',key,{force:true})
    return
   }
   if(!allowed(key))await call('close',key,{force:true})
  }catch(e){tell(e.message)}
  finally{pending.value='';if(tear)clear()}
 }
 function runMenu(){
  const key=menu.value.key
  menu.value=null
  if(detached.has(key))call('close',key,{dock:true}).catch(e=>tell(e.message))
  else separate(key)
 }
 function clear(){menu.value=null;drag=null;hint.value=null}
 function down(event,key){
  if(event.button!==0||!event.isPrimary||pending.value)return
  const el=event.currentTarget
  el.setPointerCapture(event.pointerId)
  drag={key,id:event.pointerId,x:event.clientX,y:event.clientY,bounds:el.closest('.sidebar').getBoundingClientRect()}
 }
 function move(e){
  if(!drag||e.pointerId!==drag.id||drag.started)return
  const {bounds:b,key}=drag,x=e.clientX,y=e.clientY
  if(Math.hypot(x-drag.x,y-drag.y)<7&&!drag.moved)return
  drag.moved=true
  hint.value={x,y,key}
  if(x>=b.left-14&&x<=b.right+14&&y>=b.top-14&&y<=b.bottom+14)return
  // Hand off while the button is still down. The native window follows the
  // pointer across monitors even after this webview loses capture.
  drag.started=true
  suppressClick(key)
  separate(key,true)
 }
 function suppressClick(key){
  blockClick=key
  clearTimeout(timer)
  timer=setTimeout(()=>blockClick='',250)
 }
 function up(e){
  if(!drag||e.pointerId!==drag.id)return
  const current=drag
  move(e)
  if(current.moved)suppressClick(current.key)
  clear()
 }
 function tabAttrs(key){
  return {
   'data-tab':key,'data-popout':detached.has(key)||null,'data-tearing':hint.value?.key===key||null,
   title:tabNames[key]+(detached.has(key)?' · 点击唤起，右键收回':' · 拖出导航栏或右键独立显示'),
   onPointerdown:e=>down(e,key),onPointermove:move,onPointerup:up,onPointercancel:clear,
   onContextmenu:e=>{
    e.preventDefault();clear()
    menu.value={key,x:Math.max(4,Math.min(e.clientX,innerWidth-176)),y:Math.max(4,Math.min(e.clientY,innerHeight-56))}
   },
   onClick:()=>{
    if(blockClick===key||pending.value===key)return
    if(detached.has(key))separate(key)
    else navigate(key)
   }
  }
 }
 function outside(e){if(!e.target.closest('.tab-pop-menu'))menu.value=null}
 function escape(e){if(e.key==='Escape')clear()}
 function storage(e){if(e.key==='notifyRoleExit'&&notifyExit.value!==(e.newValue!=='off'))setExitAlerts(e.newValue!=='off')}
 watch(page,(_,previous)=>{
  if(previous==='windows'||refs[previous])delete states[previous]
 })
 watch([greenMode,hiddenNavItems,assistantAvailable],()=>{
  for(const k of detached)if(!allowed(k))call('close',k,{force:true}).catch(e=>tell(e.message))
  if(greenMode.value)for(const k of Object.keys(states))if(k!=='windows')delete states[k]
 })
 onMounted(()=>{
  window.__tabDropZone=dropZone
  window.__openTrayTool=key=>{
   if(visibleTools.value.some(t=>t.id===key))separate(key)
  }
  window.__showTabTarget=active=>document.querySelector('.shell>.sidebar')?.classList.toggle('tab-drop-target',active)
  window.__onDetachedClosed=async(key,dock,state)=>{
   detached.delete(key)
   if(!allowed(key))return
   states[key]=state
   if(dock&&(key==='windows'||shortcuts.value.some(t=>t.id===key)))await navigate(key)
  }
  window.__launchDetachedRole=id=>{if(greenMode.value)return {ok:false,error:'绿玩模式已开启'};launchRole(id);return {ok:true}}
  window.addEventListener('pointerdown',outside,true)
  window.addEventListener('keydown',escape)
  window.addEventListener('blur',clear)
  window.addEventListener('storage',storage)
  if(api()?.detach_tab)loadTools()
  else window.addEventListener('pywebviewready',loadTools,{once:true})
 })
 onUnmounted(()=>{
  clearTimeout(timer)
  window.removeEventListener('pywebviewready',loadTools)
  window.removeEventListener('pointerdown',outside,true)
  window.removeEventListener('keydown',escape)
  window.removeEventListener('blur',clear)
  window.removeEventListener('storage',storage)
  delete window.__onDetachedClosed
  delete window.__launchDetachedRole
  delete window.__tabDropZone
  delete window.__openTrayTool
  delete window.__showTabTarget
 })
 return {visibleTools,pinnedTools,shortcuts,customize,toolMenu,detached,tabAttrs,menu,hint,runMenu,refs,states,pending,openPinned,openTool:key=>separate(key)}
}
