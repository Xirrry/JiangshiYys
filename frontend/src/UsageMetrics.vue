<script setup>
import WindowTrends from './WindowTrends.vue'
import {windowSample} from './windowSample.js'
import DiskCleanup from './DiskCleanup.vue'
import {computed,ref,onMounted,onUnmounted} from 'vue'
const props=defineProps({live:Boolean,sharing:Object,saving:Boolean})
const emit=defineEmits(['sharing'])
function toggleSharing(name,input){
 const next=input.checked
 input.checked=props.sharing?.[name]===true
 emit('sharing',name,next)
}
const result=ref(null),loading=ref(false),error=ref(''),sort=ref('memory'),updated=ref('')
let timer,alive=true
const cleaning=ref(false),stale=ref(false)
const diskSort=ref('size')
const categories=[
 ['logs','游戏日志','#a57649'],['patches','预下载补丁','#658674'],
 ['images','图片缓存','#907398'],['shaders','着色器','#66859b'],['other','其他文件','#b6a891']
]
function size(n){
 if(n==null)return '—'
 const i=Math.max(0,Math.min(4,Math.floor(Math.log2(n||1)/10)))
 return (n/1024**i).toLocaleString('zh-CN',{maximumFractionDigits:1})+' '+['B','KB','MB','GB','TB'][i]
}
const rows=computed(()=>{
 const data=result.value?.rows||[]
 const key=props.live?sort.value:diskSort.value
 return [...data].sort((a,b)=>(b[key]??-1)-(a[key]??-1))
})
function sum(key){
 return rows.value.length&&rows.value.every(r=>r[key]!=null)?rows.value.reduce((n,r)=>n+r[key],0):null
}
const percent=n=>n==null?'—':n.toFixed(1)+'%'
async function refresh(){
 if(!alive||loading.value)return
 loading.value=true
 try{
  const reply=props.live?await windowSample():await window.pywebview.api.usage_metrics('disk')
  if(!reply.ok)throw Error(reply.error)
  result.value=reply.data
  stale.value=false
  updated.value=new Date().toLocaleTimeString('zh-CN',{hour12:false})
  error.value=''
 }catch(e){error.value=e.message;result.value=null}
 finally{
  loading.value=false
  if(alive&&props.live)timer=setTimeout(refresh,2000)
 }
}
onMounted(()=>{if(props.live)refresh()})
onUnmounted(()=>{alive=false;clearTimeout(timer)})
</script>
<template>
<section class="usage">
 <div v-if="!live" class="image-sharing">
  <div class="share-options">
   <b>图片缓存共享</b>
   <label v-for="[name,label] in [['announce','公告图片'],['face_big','大表情'],['headicon','头像'],['face_package','表情包']]" :key="name">
    <input type="checkbox" :checked="sharing?.[name]===true" :disabled="saving"
     @change="toggleSharing(name,$event.target)">{{label}}
    <small v-if="result?.image_links">已连接 {{result.image_links[name]||0}} 个角色</small>
   </label>
   <span v-if="result?.image_links">共享图片 {{size(result.image_bytes)}}</span>
  </div>
  <div class="disk-note">角色下次启动时生效。首次共享保留原缓存，可能临时增加占用。同名图片不同则跳过该目录。关闭后恢复保留的原缓存，已回收的图片可能需要重新下载。</div>
 </div>
 <div class="usage-tools">
  <span>{{live?'每 2 秒更新 · 统计游戏窗口':'统计已保存及待确认角色 · 点击列名按占用从高到低排序'}}{{updated?' · '+updated:''}}</span>
  <select v-if="live" v-model="sort" aria-label="性能排序"><option value="memory">内存从高到低</option><option value="cpu">CPU 从高到低</option></select>
  <button v-else class="primary" @click="refresh" :disabled="loading||cleaning">{{loading?'正在统计…':result?'重新统计':'开始统计'}}</button>
 </div>
 <p v-if="error" role="alert">{{error}}</p>
 <template v-if="result">
  <DiskCleanup v-if="!live&&result.cleanup" :key="updated" :data="result" :size="size" :loading="loading" @busy="cleaning=$event" @changed="stale=true"/>
  <div v-if="stale" class="disk-note">下方统计仍为上次扫描结果，重新统计可更新占用。移入回收站后仍会占用磁盘空间。</div>
  <WindowTrends v-if="live" :sample="result"/><div class="usage-summary" v-if="live">
   <div>游戏窗口<strong>{{rows.length}}</strong></div><div>CPU 合计<strong>{{percent(sum('cpu'))}}</strong></div><div>工作集合计<strong>{{size(sum('memory'))}}</strong></div>
  </div>
  <div class="usage-summary disk-summary" v-else>
   <div>角色独占<strong>{{size(result.private)}}</strong></div><div>共享资源<strong>{{size(result.shared)}}</strong></div><div>共享节省约<strong>{{size(result.saved)}}</strong></div>
   <div>预计可优化<strong>{{size(result.potential)}}</strong></div>
  </div>
  <template v-if="!live&&result.totals">
   <div class="disk-breakdown">
    <div class="disk-bar" v-if="result.private"><i v-for="[key,label,color] in categories" :key="key" :style="{background:color,flex:result.totals[key]}" :title="label+' '+size(result.totals[key])"></i></div>
    <div class="disk-legend"><span v-for="[key,label,color] in categories" :key="key"><i :style="{background:color}"></i>{{label}} <b>{{size(result.totals[key])}}</b></span></div>
   </div>
   <div class="disk-note">预计可优化包含重复补丁 <b>{{size(result.duplicate)}}</b>、共享图片副本 <b>{{size(result.redundant_images||0)}}</b> 和超过 7 天未修改的日志 <b>{{size(result.totals.old_logs)}}</b>。仅统计同路径且内容一致的 ZIP 副本，临时下载不计入可优化空间。</div>
   <p v-if="result.unchecked">{{result.unchecked}} 个补丁包读取失败、格式异常或正在变化，未计入重复量。</p>
   <details class="patch-review" v-if="result.patches && result.totals.patches">
    <summary>预下载补丁明细 · {{result.patches.packages.length}} 种 ZIP <span>原版客户端 {{result.patches.version||'版本未知'}}</span></summary>
    <div class="usage-scroll" v-if="result.patches.packages.length">
     <table><thead><tr><th>起始 → 目标版本</th><th>份数</th><th>总占用</th><th>重复占用</th><th>比对结果</th></tr></thead>
     <tbody><tr v-for="(pkg,index) in result.patches.packages" :key="index">
      <td :title="pkg.name">{{pkg.target?pkg.start+' → '+pkg.target:pkg.name}}</td>
      <td>{{pkg.count}}</td><td>{{size(pkg.size)}}</td><td>{{size(pkg.duplicate)}}</td><td>{{pkg.status}}</td>
     </tr></tbody></table>
    </div>
    <div class="disk-note">临时下载 {{result.patches.temporary.count}} 份 · {{size(result.patches.temporary.size)}}，不计入重复量。版本按文件名推断，仅供比对，不能据此判断补丁可删除或安装。</div>
   </details>
  </template>
  <p v-if="result.skipped">有 {{result.skipped}} 个链接或无法访问的项目已跳过，统计可能不完整。</p>
  <div class="usage-scroll" v-if="rows.length">
   <table v-if="!live" class="disk-table"><thead><tr><th>角色</th><th>区服</th>
    <th v-for="[key,label] in [...categories,['size','独占大小']]" :key="key" :aria-sort="diskSort===key?'descending':'none'"><button @click="diskSort=key">{{label}}{{diskSort===key?' ↓':''}}</button></th>
   </tr></thead><tbody><tr v-for="r in rows" :key="r.id">
    <td :title="r.name">{{r.name}}</td><td>{{r.server||'—'}}</td>
    <td v-for="[key] in categories" :key="key">{{r[key]?size(r[key]):'—'}}</td>
    <td><b>{{r.partial?'约 ':''}}{{size(r.size)}}</b></td>
   </tr></tbody></table>
   <table v-else><thead><tr><th>窗口名称</th><th>PID</th><th>CPU</th><th>内存工作集</th></tr></thead>
   <tbody><tr v-for="r in rows" :key="r.id"><td :title="r.title||r.name">{{r.title||r.name}} <strong v-if="r.alerts?.length" style="color:#aa4127">{{r.alerts.join(' · ')}}</strong></td><td>{{live?r.pid:r.server||'—'}}</td><td v-if="live">{{percent(r.cpu)}}</td><td>{{r.partial?'约 ':''}}{{size(live?r.memory:r.size)}}</td></tr></tbody></table>
  </div>
  <p v-else>{{live?'暂无运行中的游戏窗口':'暂无角色记录'}}</p>
 </template>
 <p v-else-if="loading" role="status">{{live?'正在采样…':'正在统计文件并校验重复补丁，耗时取决于文件数量和磁盘速度…'}}</p>
 <footer v-if="live">连续 30 秒 CPU ≥ 25% 或内存 ≥ 4 GiB 时标记偏高。CPU 按整机占比计算，首次采样或无法获取时显示 —。各进程工作集可能包含相同的共享内存。</footer>
 <footer v-else>按文件大小统计，共享目录和硬链接只计一次。节省量按每个目录链接替代一份完整副本估算。仅查看，不清理文件。</footer>
</section>
</template>
<style scoped>
.usage{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;min-width:0;font-size:13px;color:#574636}
.usage-tools,.usage footer{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;font-size:12px;color:#826e59;line-height:1.6;margin:0;padding:0;border:0}
.usage-summary{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.usage-summary div{padding:12px 14px;border-radius:8px;background:#f1ebdf;font-size:12px}
.usage-summary div:last-child{background:#e8eedf;color:#42634f}
.image-sharing{border-bottom:1px solid #e8dcc9;padding-bottom:12px}
.share-options,.share-options label{display:flex;align-items:center;gap:7px}
.share-options{gap:12px 24px;flex-wrap:wrap;margin-bottom:7px}
.share-options label{cursor:pointer}
.share-options input[type=checkbox]{accent-color:#48644d;width:15px;height:15px;margin:0}
.share-options small,.share-options span{font-size:12px;color:#806950}
.disk-summary{grid-template-columns:repeat(4,minmax(0,1fr))}
.disk-bar,.disk-legend,.disk-legend span{display:flex;align-items:center}
.disk-bar{overflow:hidden;border-radius:5px;margin-bottom:10px}
.disk-bar i{height:9px}
.disk-legend{gap:8px 24px;flex-wrap:wrap}
.disk-legend span{gap:7px}
.disk-legend i{height:8px;width:8px;border-radius:50%}
.disk-note{font-size:12px;color:#76624c;line-height:1.6}
.patch-review{min-width:0;background:#f6f1e7;border-radius:7px;padding:10px 12px}
.patch-review summary{cursor:pointer;font-weight:600;color:#48644d}
.patch-review summary span{margin-left:14px;color:#79664f;font-weight:400;font-size:12px}
.patch-review .usage-scroll{max-height:24vh;background:#fffbf4;margin-top:10px}
.patch-review .disk-note{margin-top:8px}
.usage .disk-table th button{padding:0;background:none;border:0;box-shadow:none;color:inherit;min-height:0;height:auto;font-size:13px}
.usage .disk-table th[aria-sort=descending] button{color:#41644d;font-weight:700}
@media(max-width:900px){.disk-summary{grid-template-columns:repeat(2,minmax(0,1fr))}}
.usage strong{display:block;padding-top:5px;font-size:19px;font-variant-numeric:tabular-nums}
.usage-scroll{max-height:43vh;overflow:auto;border:1px solid #e8dcc9;border-radius:8px}
.usage table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:13px}
.usage th,.usage td{padding:10px;text-align:right;white-space:nowrap;border-bottom:1px solid #eee4d5}
.usage th{position:sticky;top:0;background:#f7f1e6;font-weight:500}
.usage :is(td,th):first-child{text-align:left;max-width:220px;overflow:hidden;text-overflow:ellipsis}
.usage tbody tr:hover{background:#f5f4e9}
.usage p{margin:0;color:#996344}
</style>
