<script setup>
import {ref,computed,shallowRef,onMounted} from 'vue'
import DiskCleanup from './DiskCleanup.vue'
const props=defineProps({request:Function})
const tabs=['空间概览','共享资源','瘦身清理']
const categories={logs:'游戏日志',patches:'预下载补丁',images:'图片缓存',shaders:'着色器',other:'其他文件'}
const colors=['#bd865a','#8584d6','#55a79a','#699ed0','#aaa8b8']
const images={announce:'公告图片',face_big:'大表情',headicon:'头像',face_package:'表情包'}
const tab=ref(0),report=shallowRef(),prefs=ref(),loading=ref(false),saving=ref(false),cleaning=ref(false)
const error=ref(''),updated=ref(''),stale=ref(false),query=ref(''),sort=ref('size'),generation=ref(0)
const locked=computed(()=>loading.value||saving.value||cleaning.value)
const remaining=ref({count:0,size:0})
const rows=computed(()=>report.value?.rows.filter(r=>(r.name+' '+r.server).toLowerCase().includes(query.value.trim().toLowerCase())).sort((a,b)=>b[sort.value]-a[sort.value])||[])
function size(n=0){
 const i=Math.min(4,Math.floor(Math.log(Math.max(1,n))/Math.log(1024)))
 return +(n/1024**i).toFixed(i?2:0)+' '+['B','KiB','MiB','GiB','TiB'][i]
}
async function share(name){
 if(locked.value)return
 saving.value=true;error.value=''
 try{prefs.value=await props.request(name?'disk_sharing':'disk_prefs',name?{name,enabled:!prefs.value[name]}:{})}
 catch(e){error.value=e.message}
 finally{saving.value=false}
}
onMounted(()=>share())
async function scan(){
 if(locked.value)return
 error.value='';loading.value=true;report.value=null
 try{
  report.value=await props.request('disk_scan')
  generation.value++;stale.value=false;updated.value=new Date().toLocaleTimeString('zh-CN',{hour12:false})
 }catch(e){error.value=e.message}
 finally{loading.value=false}
}
defineExpose({captureDetachedState(){if(locked.value)throw Error('请等待当前磁盘操作完成');return {}}})
</script>
<template>
<div class="disk-page">
 <div class="disk-line">
  <nav><button v-for="(label,i) in tabs" :key="label" :disabled="cleaning" :aria-pressed="tab===i" @click="tab=i">{{label}}</button></nav>
  <small v-if="report">{{stale?'清理后请重新统计':updated+' 更新'}}</small>
  <button class="primary disk-scan" :disabled="locked" @click="scan">{{loading?'正在统计…':report?'重新统计':'开始统计'}}</button>
 </div>
 <p v-if="error" role="alert">{{error}}</p>
 <div v-if="report?.skipped" class="note">跳过了 {{report.skipped}} 个链接或无法访问的项目，统计可能不完整。</div>
 <section v-if="tab===1" class="surface">
  <div class="disk-line"><h2>图片缓存共享</h2><small v-if="report">共享图片占用 {{size(report.image_bytes)}}</small><button v-if="!prefs&&!saving" @click="share()">重试加载设置</button></div>
  <div class="choices">
   <button v-for="(label,key) in images" :key="key" role="switch" :aria-checked="!!prefs?.[key]" :disabled="locked||!prefs" @click="share(key)">
    <span>{{label}}<small v-if="report">已连接 {{report.image_links?.[key]||0}} 个角色</small></span><i/>
   </button>
  </div>
  <p>更改自动保存，角色下次启动时生效。首次共享保留原缓存，可能暂时增加占用。同名图片内容不同时跳过该目录。关闭共享后恢复保留的原缓存，已回收的图片可能需要重新下载。</p>
  <template v-if="report">
   <div class="disk-line"><h2>共享目录</h2><small>硬链接文件 {{size(report.hard_bytes)}} · 预计节省 {{size(report.saved)}}</small></div>
   <table><thead><tr><th>目录</th><th>连接数</th><th>实际占用</th><th>预计节省</th></tr></thead>
   <tbody><tr v-for="r in report.shared_rows" :key="r.name"><td>{{r.name}}</td><td>{{r.count}}</td><td>{{size(r.size)}}</td><td>{{size(r.saved)}}</td></tr></tbody></table>
   <p v-if="!report.shared_rows?.length">未发现已连接的游戏资源目录。</p>
   <p>节省量按每个目录链接替代一份完整副本估算，不含图片池和硬链接。</p>
  </template>
  <p v-else>完成统计后可查看各共享目录的连接数和占用。</p>
 </section>
 <section v-else-if="!report" class="surface intro">
  <svg viewBox="0 0 48 48" width="50" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M4 29 10 9h28l6 20v10H4zM4 29h40M9 34h11m15 0h4"/><ellipse cx="24" cy="19" rx="8" ry="5"/></svg>
  <h2>{{loading?'正在统计角色和共享目录':tab===2?'先统计可回收文件':'查看角色与共享资源占用'}}</h2>
  <p>统计只读取文件信息。回收前可按角色、文件类型和日志保留天数筛选，确认后才移入回收站。</p>
  <progress v-if="loading"/>
 </section>
 <section v-if="report&&tab===0" class="disk-overview">
  <div class="metrics">
   <div class="surface">角色独占<strong>{{size(report.private)}}</strong><small>{{report.rows.length}} 个角色</small></div>
   <button class="surface" @click="tab=1">共享资源 ↗<strong>{{size(report.shared)}}</strong><small>预计节省 {{size(report.saved)}}</small></button>
   <button class="surface" @click="tab=2">清理候选 ↗<strong>{{size(remaining.size)}}</strong><small>{{remaining.count}} 个文件 · 回收前再次校验</small></button>
  </div>
  <div class="surface">
   <div class="disk-line"><h2>独占空间分布</h2><small>按文件大小统计，共享资源单独计算</small></div>
   <div class="bar"><i v-for="(name,key,i) in categories" :key="key" :style="{flex:report.totals[key]||0,background:colors[i]}"/></div>
   <div class="legend"><span v-for="(name,key,i) in categories" :key="key"><i :style="{background:colors[i]}"/>{{name}} {{size(report.totals[key])}}</span></div>
   <p class="estimate">{{stale?'上次统计':'预计可优化'}} {{size(report.potential)}}，包括重复补丁 {{size(report.duplicate)}}、共享图片副本 {{size(report.redundant_images)}} 和超过 7 天的日志 {{size(report.totals.old_logs)}}。实际可回收量以清单为准。</p>
   <p v-if="report.unchecked">{{report.unchecked}} 个补丁包无法完成校验，未计入重复量。</p>
   <details v-if="report.patches&&report.totals.patches">
    <summary>预下载补丁明细 · {{report.patches.packages.length}} 种 ZIP · 客户端 {{report.patches.version||'版本未知'}}</summary>
    <table><thead><tr><th>版本或文件名</th><th>份数</th><th>大小</th><th>重复量</th><th>状态</th></tr></thead>
    <tbody><tr v-for="(pkg,index) in report.patches.packages" :key="index"><td :title="pkg.name">{{pkg.target?pkg.start+' → '+pkg.target:pkg.name}}</td><td>{{pkg.count}}</td><td>{{size(pkg.size)}}</td><td>{{size(pkg.duplicate)}}</td><td>{{pkg.status}}</td></tr></tbody></table>
    <p>临时下载 {{report.patches.temporary.count}} 份 · {{size(report.patches.temporary.size)}}，不计入重复量。版本按文件名推断，仅供参考。</p>
   </details>
  </div>
  <div class="surface">
   <div class="disk-line"><h2>角色占用</h2><input v-model="query" type="search" placeholder="搜索角色或区服"><select v-model="sort" aria-label="占用排序"><option value="size">总占用从高到低</option><option v-for="(name,key) in categories" :key="key" :value="key">{{name}}从高到低</option></select></div>
   <div class="scroll"><table><thead><tr><th>角色 / 区服</th><th>独占合计</th><th v-for="name in categories" :key="name">{{name}}</th></tr></thead>
   <tbody><tr v-for="r in rows" :key="r.id"><td>{{r.name}} <small>{{r.server}} {{r.partial?'· 不完整':''}}</small></td><td><b>{{size(r.size)}}</b></td><td v-for="(name,key) in categories" :key="key">{{size(r[key])}}</td></tr></tbody></table></div>
   <p v-if="!rows.length">{{query?'没有匹配的角色':'暂无角色'}}</p>
  </div>
 </section>
 <section v-if="report" v-show="tab===2" class="surface">
  <DiskCleanup :key="generation" :data="report" :size="size" :loading="loading" @remaining="remaining=$event" @busy="cleaning=$event" @changed="stale=true"/>
 </section>
</div>
</template>
<style scoped>
.disk-page{--line:var(--skin-border,#ded4c6);--dim:var(--skin-muted,#796f62);--card:var(--skin-surface,#fffbf5);--tint:color-mix(in srgb,currentColor 5%,transparent);color:var(--skin-text,#38352f);font-size:13px;flex:1;min-width:0;overflow:auto;padding:14px 20px 24px;font-variant-numeric:tabular-nums}
.disk-line,.legend,nav{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.disk-line>:first-child{margin-right:auto}
nav{gap:4px}
nav button{background:transparent!important;border:0!important;padding:8px 14px}
nav button[aria-pressed=true],nav button:hover{background:var(--tint)!important;box-shadow:inset 0 -2px var(--skin-accent)}
.surface{display:block;padding:17px 20px;margin-top:12px;border:1px solid var(--line);border-radius:9px;background:var(--card);min-width:0}
.metrics,.choices{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.metrics button.surface{text-align:left;height:auto;color:inherit}
.metrics button:hover,.choices button:hover{border-color:var(--skin-accent)}
strong{display:block;font-size:24px;font-weight:600;margin:6px 0}
.metrics>:nth-child(2) strong{color:#488f85}
.metrics>:last-child strong{color:#8979c9}
h2{font-size:15px;margin:0}
small,p,.note{color:var(--dim);font-size:12px;line-height:1.7}
[role=alert]{color:var(--skin-danger,#b65037)}
.bar{display:flex;border-radius:4px;height:14px;margin:16px 0;background:var(--tint);overflow:hidden}
.legend{gap:10px 20px;font-size:12px}
.legend i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px}
details{margin-top:16px;cursor:pointer}
.scroll{overflow:auto}
table{width:100%;border-collapse:collapse;margin-top:12px;font-size:12px}
th,td{padding:10px 8px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
th{background:var(--tint);font-weight:500}
th:first-child,td:first-child{text-align:left;white-space:normal;overflow-wrap:anywhere;min-width:125px}
.estimate,table+p{margin-top:12px}
p+.disk-line{margin-top:24px}
.choices{grid-template-columns:repeat(auto-fit,minmax(168px,1fr));margin:14px 0}
.choices button{display:flex;justify-content:space-between;align-items:center;text-align:left;height:auto;padding:12px}
.choices small{display:block}
.choices i{display:flex;background:var(--dim);width:34px;border-radius:16px;padding:3px}
.choices i:after{content:'';background:white;width:13px;height:13px;border-radius:50%}
.choices [aria-checked=true] i{background:var(--skin-accent);justify-content:flex-end}
.intro{text-align:center;padding:70px 18px}
.intro svg{color:#55a79a;margin-bottom:14px}
@media(max-width:780px){.surface{padding:12px}.disk-page{padding:10px}strong{font-size:18px}}
</style>
<style>
:root .shell.detached-shell>.main:has(.disk-page){padding:0!important;display:flex;min-width:0}
</style>
