<script setup>
import {ref,computed,watch,onMounted,onUnmounted,nextTick} from 'vue'
const props=defineProps({
  role:String,title:String,scheme:Object,progress:Object,catalog:Array,
  day:String,running:Boolean,history:Array,revision:Number,count:Number,slotIndex:Number,layer:Number
})
defineEmits(['raise','close'])
const panel=ref(),feed=ref(),x=ref(0),y=ref(0)
let drag=null, moved=false
function position(left,top){
  const {offsetWidth:w,offsetHeight:h}=panel.value
  x.value=Math.max(8,Math.min(innerWidth-w-8,left))
  y.value=Math.max(8,Math.min(innerHeight-h-8,top))
}
function fit(){
  if(moved)return position(x.value,y.value)
  const {offsetWidth:w,offsetHeight:h}=panel.value
  const paired=props.count>1&&innerWidth>=1450
  const offset=(Math.floor(props.slotIndex/(paired?2:1))%6)*30
  const left=paired?innerWidth-18-w-(props.slotIndex%2)*(w+20)
    :Math.max((innerWidth-w)/2,Math.min(360,innerWidth-w-18))
  position(left-offset,(innerHeight-h)/2+offset)
}
watch(()=>[props.count,props.slotIndex],fit,{flush:'post'})
function start(e){
  if(e.button!==0||e.target.closest('button'))return
  drag={id:e.pointerId,dx:e.clientX-x.value,dy:e.clientY-y.value}
  e.currentTarget.setPointerCapture(e.pointerId)
}
function move(e){
  if(drag?.id===e.pointerId){moved=true;position(e.clientX-drag.dx,e.clientY-drag.dy)}
}
const observer=new ResizeObserver(fit)
onMounted(()=>{
  observer.observe(panel.value)
  fit()
  window.addEventListener('resize',fit)
  refresh()
})
onUnmounted(()=>{observer.disconnect();window.removeEventListener('resize',fit)})
function status(k){
  const p=props.progress
  if(props.running&&p.current===k)return '执行中'
  if(props.running&&p.ran?.includes(k)&&p.rows?.[k]?.label==='未完成')return '等待复查'
  return p.rows?.[k]?.label||'待检测'
}
const showHistory=ref(false)
const logs=ref([]),notice=ref(''),error=ref(''),saving=ref(false),follow=ref(true)
let loading=false,pending=false,token=''
function scrollEnd(){
  if(feed.value&&follow.value)feed.value.scrollTop=feed.value.scrollHeight
}
async function refresh(){
  if(loading){pending=true;return}
  loading=true
  try{
    const day=props.day
    const res=await window.pywebview.api.role_plans('detail',{role:props.role,after:logs.value.length,token})
    if(day!==props.day)return
    if(!res.ok)throw Error(res.error)
    error.value=''
    token=res.data.token
    if(!res.data.after)logs.value=res.data.logs
    else if(res.data.logs.length)logs.value.push(...res.data.logs)
    else return
    await nextTick()
    scrollEnd()
  }catch(e){error.value=e.message}
  finally{loading=false;if(pending){pending=false;refresh()}}
}
watch(()=>props.day,()=>{logs.value=[];token='';refresh()})
watch(()=>[props.running,props.revision],(_,prev)=>{
  if(props.running||prev[0])refresh()
})
watch([follow,showHistory],scrollEnd,{flush:'post'})
const content=computed(()=>[
  props.title+' · '+props.scheme.name,props.progress.message||'尚未执行',
  ...props.scheme.tasks.map(k=>[props.catalog.find(c=>c.id===k)?.name||k,status(k),props.progress.rows?.[k]?.detail].filter(Boolean).join('  ')),
  '', '运行日志',...logs.value.map(e=>'['+e.time+'] ['+e.level+'] '+e.text),
  '', '方案记录',...props.history.map(e=>e.time+'  '+e.message)
].join('\r\n'))
async function copy(){
  const text=content.value
  try{await navigator.clipboard.writeText(text)}
  catch{
    const field=document.createElement('textarea')
    field.value=text
    field.style.cssText='position:fixed;left:-9999px'
    document.body.appendChild(field)
    try{
      field.select()
      if(!document.execCommand('copy'))throw Error()
    }catch{notice.value='复制失败，请使用导出';return}
    finally{field.remove()}
  }
  notice.value='已复制'
}
async function save(kind='txt'){
  saving.value=true
  notice.value=''
  const stamp=new Date().toLocaleString('sv-SE').replace(/\D/g,'')
  const filename=(kind==='zip'?'日常错误包-':'日常日志-')+props.title.replace(/[\\/:*?"<>|\x00-\x1f]/g,'_').slice(0,90)+'-'+stamp+'.'+kind
  try{
    const res=await window.pywebview.api.export_role_log({kind,filename,role:props.role,content:kind==='txt'?content.value:''})
    if(!res.ok)throw Error(res.error)
    notice.value=res.data.cancelled?'已取消':kind==='zip'
      ?'已导出错误包，附带 '+res.data.included+' 张截图'+(res.data.skipped?'，跳过 '+res.data.skipped+' 张，原因见错误日志':'')
      :'已导出'
  }catch(e){notice.value='导出失败 · '+e.message}
  finally{saving.value=false}
}
</script>
<template>
  <div ref="panel" class="role-window" :class="{multiple:count>1}" role="dialog" :aria-label="title+' 日常详情'" tabindex="-1"
    :style="{left:x+'px',top:y+'px',zIndex:layer}" @pointerdown.capture="$emit('raise')" @focusin="$emit('raise')" @keydown.esc.stop="$emit('close')">
    <div class="handle" @pointerdown="start" @pointermove="move" @lostpointercapture="drag=null">
      <strong>{{title}}</strong><span>{{scheme.name}}</span>
      <button @click="$emit('close')">关闭</button>
    </div>
    <div class="summary">{{progress.message||'尚未执行'}}</div>
    <div class="body-grid">
    <div class="task-pane">
    <div class="heading"><b>任务详情</b><small>{{scheme.tasks.length}} 项</small></div>
    <div class="tasks">
      <div v-for="(k,i) in scheme.tasks" :key="k" class="task">
        <span>{{i+1}}. {{catalog.find(c=>c.id===k)?.name||k}}<small>{{progress.rows?.[k]?.detail}}</small></span>
        <strong :class="{active:running&&progress.current===k, failed:status(k).endsWith('失败')}">{{status(k)}}</strong>
      </div>
    </div>
    </div>
    <div class="log-pane">
    <div class="tools">
      <div class="views" role="group" aria-label="记录类型">
        <button :aria-pressed="!showHistory" @click="showHistory=false">运行日志 <small>今日 {{logs.length}} 条</small></button>
        <button :aria-pressed="showHistory" @click="showHistory=true">方案记录 <small>{{history.length}}</small></button>
      </div>
      <div v-show="!showHistory" class="actions">
      <label><input v-model="follow" type="checkbox"> 自动滚动</label>
      <button @click="copy">复制日志</button><button :disabled="saving" @click="save()">导出 TXT</button>
      <button :disabled="saving||!logs.length" title="打包今日一键日常日志和关联的失败截图" @click="save('zip')">导出错误包</button>
    </div>
    </div>
    <div v-show="showHistory" class="feed records">
      <div v-if="!history.length" class="empty">暂无方案记录</div>
      <div v-for="(entry,i) in history" :key="i" class="record">
        <time>{{entry.time}}</time><span>{{entry.message}}</span>
      </div>
    </div>
    <div v-show="!showHistory" ref="feed" class="feed">
      <div v-if="!logs.length&&!error" class="empty">今日暂无一键日常运行日志</div>
      <div v-for="entry in logs" :key="entry.seq" class="entry" :class="{bad:entry.level==='错误'}"><time>{{entry.time}}</time><span>{{entry.level}}</span><span>{{entry.text}}</span></div>
    </div>
    <div v-if="error||notice" role="status" :class="{bad:error}">{{error||notice}}</div>
    </div>
    </div>
  </div>
</template>
<style scoped>
.role-window{
  position:fixed;display:flex;flex-direction:column;container-type:inline-size;
  width:1040px;height:740px;max-width:calc(100vw - 32px);max-height:calc(100vh - 48px);
  min-width:min(510px,100vw - 32px);min-height:min(450px,100vh - 48px);
  resize:both;overflow:auto;overflow-wrap:anywhere;font-size:14px;
  border:1px solid var(--skin-border,var(--line));border-radius:12px;
  background:var(--skin-surface,#fffbf5);box-shadow:0 14px 48px #42281032
}
@media(min-width:1450px){.role-window.multiple{width:min(1040px,50vw - 190px)}}
.handle,.task,.tools,label,.heading{display:flex;align-items:center;gap:12px}
.handle{cursor:grab;touch-action:none;user-select:none;padding:18px 26px;background:#ad85340d;border-bottom:1px solid var(--line)}
.handle:active{cursor:grabbing}
.handle strong{font-size:18px}
.handle button,.actions{margin-left:auto}
button{padding:7px 13px}
.summary{padding:16px 26px 0;line-height:1.6}
.active,[role=status]{color:var(--skin-success,#34745b)}
.body-grid{flex:1;min-height:0;display:grid;grid-template-columns:29% minmax(0,1fr);grid-template-rows:100%;gap:26px;padding:16px 26px 26px}
.task-pane,.log-pane{display:flex;flex-direction:column;min-height:0;min-width:0;gap:12px}
.task-pane{border-right:1px solid var(--line);padding-right:22px}
.heading,.tools{min-height:38px;flex-wrap:wrap}
.heading b{font-size:16px}
.tasks{overflow:auto;min-height:0}
.task{justify-content:space-between;border-top:1px solid var(--line);padding:15px 0;line-height:1.6}
.task strong{white-space:nowrap;font-size:13px}
.task strong.failed{color:var(--skin-danger,#b33c2c)}
small,time,.handle span{opacity:.72}
.task small{display:block;line-height:1.7}
.tools label{font-size:13px;gap:6px}
.feed{flex:1;min-height:105px;overflow:auto;overscroll-behavior:contain;background:#ad853407;border:1px solid var(--line);border-radius:7px;padding:12px 18px;user-select:text}
.entry{display:grid;grid-template-columns:5em 2.4em minmax(0,1fr);gap:12px;padding:5px 0;white-space:pre-wrap;line-height:1.7;font-size:14px}
time{font-variant-numeric:tabular-nums}
.empty{text-align:center;padding:42px;opacity:.7}
.bad{color:var(--skin-danger,#aa3423)}
.tools{flex:none}
.views,.actions{display:flex;flex-wrap:wrap;align-items:center;gap:10px}
.views button{padding:7px 9px;background:transparent;border-color:transparent;color:inherit}
.views button:hover{background:#ad853410}
.views button[aria-pressed=true]{background:#ad85341a;border-color:var(--line);font-weight:600}
.record{display:grid;grid-template-columns:9em minmax(0,1fr);gap:14px;padding:14px 0;line-height:1.8;white-space:pre-wrap}
.record+.record{border-top:1px solid var(--line)}
.records{padding-block:2px}
@container (max-width:620px){
  .record{grid-template-columns:1fr;gap:3px}
  .tools{min-height:auto;flex:none}
  .actions{margin-left:0}
}
@container (max-width:880px){
  .body-grid{grid-template-columns:100%;grid-template-rows:auto minmax(160px,1fr);gap:16px;padding:12px 20px 20px;overflow:auto}
  .task-pane{border:none;padding:0;max-height:min(220px,30vh);gap:6px}
  .task{padding:9px 0}
  .handle{padding:14px 20px}
  .summary{padding:12px 20px 0}
  .tools{gap:8px}
}
</style>
