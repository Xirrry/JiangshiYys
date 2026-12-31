<script setup>
import {computed,ref,watch,onUnmounted,shallowRef} from 'vue'
const props=defineProps({data:Object,size:Function,loading:Boolean})
const emit=defineEmits(['busy','changed','remaining'])
const kind=ref('all'),role=ref(''),days=ref(7),page=ref(0)
const busy=ref(false),selected=ref(null),notice=ref(''),error=ref('')
const removed=ref(new Set())
const deadline=Date.now()+Math.max(0,props.data.review_ms??1800000)
const seconds=ref(0)
function valid(){
 seconds.value=Math.max(0,Math.ceil((deadline-Date.now())/1000))
 return seconds.value>0
}
valid()
const ticker=setInterval(()=>{if(!valid())clearInterval(ticker)},1000)
onUnmounted(()=>clearInterval(ticker))
watch(()=>removed.value.size,()=>{
 const remaining=props.data.cleanup.filter(r=>!removed.value.has(r.key))
 emit('remaining',{count:remaining.length,size:remaining.reduce((n,r)=>n+r.size,0)})
},{immediate:true})
const roles=computed(()=>new Map(props.data.rows.map(r=>[r.id,[r.name,r.server].filter(Boolean).join(' · ')])))
const items=computed(()=>props.data.cleanup.filter(r=>!removed.value.has(r.key)&&
 (!role.value||role.value===r.role)&&(kind.value==='all'||kind.value===r.kind)&&
 (r.kind!=='log'||r.modified*1000<Date.now()-days.value*86400000)))
const total=computed(()=>items.value.reduce((s,r)=>s+r.size,0))
const limit=30
const visible=computed(()=>items.value.slice(page.value*limit,(page.value+1)*limit))
const checked=ref(new Set()),batch=shallowRef(null),stop=ref(false)
const chosen=computed(()=>items.value.filter(r=>checked.value.has(r.key)))
const bytes=list=>list.reduce((s,r)=>s+r.size,0)
const allPage=computed(()=>visible.value.length>0&&visible.value.every(r=>checked.value.has(r.key)))
const failed=ref([]),progress=ref(0)
watch([kind,role,days],()=>{page.value=0;checked.value.clear();notice.value=error.value='';failed.value=[]})
onUnmounted(()=>{stop.value=true})
function togglePage(){
 const add=!allPage.value
 for(const r of visible.value)add?checked.value.add(r.key):checked.value.delete(r.key)
}
function preview(){
 const list=chosen.value
 if(!valid()||!list.length||busy.value)return
 batch.value={list,roles:new Set(list.map(r=>r.role)).size,images:list.filter(r=>r.kind==='image').length,logs:list.filter(r=>r.kind==='log').length,bytes:bytes(list)}
 failed.value=[];progress.value=0;error.value=notice.value=''
}
async function recycleBatch(){
 if(!valid()||!batch.value||busy.value||props.loading)return
 const {list}=batch.value
 let done=0,skipped=0,freed=0
 busy.value=true;stop.value=false;emit('busy',true)
 try{
  while(!stop.value&&progress.value<list.length){
   if(!valid())throw Error('清单已过期，请重新统计')
   const start=progress.value
   let end=start+1
   while(end<list.length&&end-start<20&&list[start].kind!=='patch'&&list[end].kind===list[start].kind)end++
   const chunk=list.slice(start,end)
   const reply=await window.pywebview.api.disk_cleanup('recycle_batch',chunk.map(r=>r.key),true)
   if(!reply.ok)throw Error(reply.error)
   for(const status of reply.results){
    const r=list[progress.value]
    if(status.key!==r.key)throw Error('清理结果异常，请重新统计')
    if(status.status==='done'){
     removed.value.add(r.key);checked.value.delete(r.key);done++;freed+=r.size
    }else{
     if(status.status==='skipped')skipped++
     failed.value.push({...r,reason:status.error})
    }
    progress.value++
   }
   if(reply.stopped||progress.value!==end)throw Error(reply.stopped||'清理中断，请重新统计')
  }
 }catch(e){error.value=e.message}
 finally{
  if(done)emit('changed')
  notice.value='已回收 '+done+' 个 · '+props.size(freed)+'，跳过 '+skipped+' 个，失败 '+(failed.value.length-skipped)+' 个，未处理 '+(list.length-progress.value)+' 个'
  page.value=Math.min(page.value,Math.max(0,Math.ceil(items.value.length/limit)-1))
  batch.value=null;busy.value=false;emit('busy',false)
 }
}
async function act(action,row){
 if(!valid()||busy.value||props.loading||!row||action==='recycle'&&selected.value?.key!==row.key)return
 busy.value=true;emit('busy',true);notice.value=error.value=''
 try{
  const r=await window.pywebview.api.disk_cleanup(action,row.key,action==='recycle')
  if(!r.ok)throw Error(r.error)
  if(action==='recycle'){
   removed.value.add(row.key)
   checked.value.delete(row.key)
   if(!visible.value.length&&page.value)page.value--
   notice.value='已移入回收站 · '+row.file
   emit('changed')
  }
 }catch(e){error.value=e.message}
 finally{selected.value=null;busy.value=false;emit('busy',false)}
}
</script>
<template>
<section class="slim" aria-label="瘦身清理">
 <div class="line"><strong>清理清单</strong><small v-if="seconds">剩余有效时间 {{Math.floor(seconds/60)}} 分 {{seconds%60}} 秒</small><b v-else role="alert" class="warn">清单已过期，请重新统计</b></div>
 <p class="note">可回收过期日志、旧版重复补丁及已共享的原图片副本。回收前请退出游戏。切换筛选会清空勾选，翻页保留勾选。</p>
 <div v-if="!batch" class="line filters">
  <select v-model="kind" aria-label="清理类型" :disabled="busy||!!selected"><option value="all">全部类型</option><option value="log">游戏日志</option><option value="patch">重复补丁</option><option value="image">共享图片副本</option></select>
  <select v-model="days" aria-label="日志保留期" :disabled="busy||!!selected||['patch','image'].includes(kind)"><option v-for="n in [7,14,30,60,90]" :key="n" :value="n">保留 {{n}} 天日志</option></select>
  <select v-model="role" aria-label="清理角色" :disabled="busy||!!selected"><option value="">全部角色</option><option v-for="[id,label] in roles" :key="id" :value="id">{{label}}</option></select>
  <b>{{items.length}} 个 · {{size(total)}}</b>
 </div>
 <div v-if="!selected&&!batch" class="line batch-tools">
  <div class="actions">
   <label><input type="checkbox" :disabled="!seconds||busy||!visible.length" :checked="allPage" :indeterminate="!allPage&&visible.some(r=>checked.has(r.key))" @change="togglePage">本页全选</label>
   <button :disabled="!seconds||busy||!items.length" @click="checked=new Set(items.map(r=>r.key))">全选筛选结果</button>
   <button :disabled="busy||!checked.size" @click="checked.clear()">取消全选</button>
  </div>
  <div class="actions"><b>已选 {{chosen.length}} 个 · {{size(bytes(chosen))}}</b><button class="primary" :disabled="!seconds||!chosen.length||busy" @click="preview">批量回收</button></div>
 </div>
 <div class="feedback" aria-live="polite">{{notice}} <span v-if="error" class="warn">{{error}}</span></div>
 <details v-if="failed.length" class="reasons"><summary>查看跳过和失败原因（{{failed.length}}）</summary>
  <p v-for="r in failed" :key="r.key">{{roles.get(r.role)}} · {{r.file}} · {{r.reason}}</p>
 </details>
 <div v-if="batch" class="confirm">
  <strong>{{busy?'正在回收':'确认批量移入回收站？'}}</strong>
  <p>{{batch.roles}} 个角色 · {{batch.list.length}} 个文件 · {{size(batch.bytes)}}</p>
  <p>游戏日志 {{batch.logs}} 个 · 重复补丁 {{batch.list.length-batch.logs-batch.images}} 个 · 图片副本 {{batch.images}} 个</p>
  <p class="note">图片保留共享文件，关闭共享后可能需要重新下载。每种重复补丁保留一份，游戏可能重新下载。回收后诊断日志将不完整。清空回收站后才会释放空间。</p>
  <template v-if="busy"><progress :max="batch.list.length" :value="progress"></progress>
   <div class="line">{{progress}} / {{batch.list.length}}<button :disabled="stop" @click="stop=true">{{stop?'当前小批次完成后停止':'停止清理'}}</button></div>
  </template>
  <div v-else class="actions"><button @click="batch=null">取消</button><button class="warn" :disabled="!seconds" @click="recycleBatch">确认批量回收</button></div>
 </div>
 <div v-else-if="selected" class="confirm">
  <strong>移入回收站？</strong>
  <p>{{roles.get(selected.role)}} · {{size(selected.size)}}</p>
  <p>{{selected.file}}</p>
  <p class="note">{{selected.kind==='image'?'保留共享图片，关闭共享后该角色可能需要重新下载。':selected.kind==='patch'?'其他角色保留一份相同补丁，游戏仍可能重新下载。':'回收后游戏诊断记录将不完整。'}}清空回收站后才会释放磁盘空间。</p>
  <div class="actions"><button :disabled="busy" @click="selected=null">取消</button><button class="warn" :disabled="!seconds||busy" @click="act('recycle',selected)">{{busy?'正在处理…':'确认移入回收站'}}</button></div>
 </div>
 <template v-else>
  <div class="files" :key="page+'-'+kind+'-'+days+'-'+role">
   <div v-for="r in visible" :key="r.key" class="file">
    <input type="checkbox" v-model="checked" :value="r.key" :disabled="!seconds||busy" :aria-label="'选择 '+roles.get(r.role)+' '+r.file">
    <div><b>{{roles.get(r.role)}}</b><small>{{r.kind==='image'?'共享图片副本':r.kind==='patch'?'重复补丁':'游戏日志'}} · {{new Date(r.modified*1000).toLocaleDateString('zh-CN')}}</small></div>
    <span :title="r.file">{{r.file}}</span><b>{{size(r.size)}}</b>
    <div class="actions"><button :disabled="!seconds||busy" @click="act('locate',r)">定位</button><button :disabled="!seconds||busy" class="warn" @click="selected=r;notice=error=''">回收</button></div>
   </div>
   <p v-if="!items.length" class="empty">当前条件下没有可清理的文件</p>
  </div>
  <div class="line bottom"><small>按文件大小降序 · 清空回收站后才会释放空间</small><div class="actions" v-if="items.length>limit"><button :disabled="page===0||busy" @click="page--">上一页</button>{{page+1}} / {{Math.ceil(items.length/limit)}}<button :disabled="(page+1)*limit>=items.length||busy" @click="page++">下一页</button></div></div>
 </template>
</section>
</template>
<style scoped>
.line,.actions{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.slim .note,small{font-size:12px;color:var(--dim);line-height:1.6}
.slim .note{margin:10px 0 15px}
.filters{justify-content:flex-start;background:var(--tint);padding:10px;border-radius:7px}
.filters b{margin-left:auto;color:inherit}
.filters select{max-width:200px}
.feedback{padding:6px 0;color:inherit}
.files{overflow:auto}
.file{display:grid;grid-template-columns:18px minmax(0,1fr) minmax(0,1.3fr) 90px 112px;align-items:center;gap:10px;padding:9px 6px;overflow-wrap:anywhere;border-bottom:1px solid var(--line)}
.batch-tools{margin-top:12px}
.batch-tools label{display:flex;align-items:center;gap:6px;cursor:pointer}
.slim input[type=checkbox]{width:15px;height:15px;margin:0;accent-color:var(--skin-accent)}
.slim progress{width:100%;accent-color:var(--skin-accent)}
.reasons{max-height:130px;overflow:auto;color:var(--skin-danger,#984c31);overflow-wrap:anywhere}
.file small{display:block}
.file span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.file>b{text-align:right}
.actions{justify-content:flex-end;gap:6px}
.warn{color:var(--skin-danger,#ac4a33)}
.confirm{background:var(--tint);padding:18px;border-radius:8px;overflow-wrap:anywhere}
.empty{text-align:center;padding:35px}
.bottom{margin-top:12px}
</style>
