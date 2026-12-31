<script setup>
import {computed,ref} from 'vue'
const props=defineProps({samples:Array,metric:String,mini:Boolean,format:Function})
const cursor=ref(null)
const valid=computed(()=>props.samples.filter(p=>Number.isFinite(p.v)))
const stats=computed(()=>{
 const numbers=valid.value.map(p=>p.v)
 const peak=numbers.length?Math.max(...numbers):null
 const mean=numbers.length?numbers.reduce((a,b)=>a+b,0)/numbers.length:null
 const step=props.metric==='cpu'?(peak<=10?2:10):peak<1073741824?67108864:536870912
 const bound=Math.max(step,Math.ceil(peak*1.12/step)*step)
 return {peak,mean,max:props.metric==='cpu'?Math.min(100,bound):bound}
})
const paths=computed(()=>{
 const groups=[]
 let last=null
 for(const p of props.samples){
  if(!Number.isFinite(p.v)){last=null;continue}
  if(!last||p.t-last.t>5200)groups.push([])
  groups.at(-1).push({...p,y:99-p.v/stats.value.max*98})
  last=p
 }
 return groups.map(g=>({line:'M'+g.map(p=>p.x+','+p.y).join(' L'),start:g[0].x,end:g.at(-1)}))
})
const hovered=computed(()=>{
 if(cursor.value==null||!valid.value.length)return null
 const p=valid.value.reduce((a,b)=>Math.abs(a.x-cursor.value)<Math.abs(b.x-cursor.value)?a:b)
 return Math.abs(p.x-cursor.value)>45?null:{...p,y:99-p.v/stats.value.max*98}
})
function move(e){
 if(props.mini)return
 const box=e.currentTarget.getBoundingClientRect()
 cursor.value=(e.clientX-box.left)*600/box.width
}
</script>
<template>
 <section class="metric-graph" :class="[metric,{mini}]">
  <header v-if="!mini">
   <span>{{metric==='cpu'?'CPU':'内存工作集'}}</span>
   <strong>{{format(samples.at(-1)?.v)}}</strong>
   <small>平均 {{format(stats.mean)}}　峰值 {{format(stats.peak)}}</small>
  </header>
  <div class="metric-canvas" @pointermove="move" @pointerleave="cursor=null">
   <svg viewBox="0 0 600 100" preserveAspectRatio="none" aria-hidden="true">
    <g v-for="p in paths" :key="p.start">
     <path :d="p.line+' L'+p.end.x+',100 L'+p.start+',100 Z'" fill="currentColor" opacity=".13"/>
     <path :d="p.line" fill="none" stroke="currentColor" stroke-width="1.6" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>
    </g>
   </svg>
   <i v-for="p in paths" :key="p.start" :style="{left:p.end.x/6+'%',top:p.end.y+'%'}"></i>
   <template v-if="!mini">
    <span class="bound">{{format(stats.max)}}</span>
    <span v-if="!valid.length" class="pending">{{metric==='cpu'&&samples.length===1?'等待下一次 CPU 采样':'暂无可用样本'}}</span>
    <div v-if="hovered" class="graph-hover" :style="{left:hovered.x/6+'%'}">
     <i :style="{top:hovered.y+'%'}"></i>
     <div :class="{reverse:hovered.x>420}">{{Math.round((600-hovered.x)/10)}} 秒前<b>{{format(hovered.v)}}</b></div>
    </div>
   </template>
  </div>
  <footer v-if="!mini"><span>60 秒前</span><span>30 秒前</span><span>最近采样</span></footer>
 </section>
</template>
<style scoped>
.metric-graph{--tone:var(--cpu);display:flex;flex-direction:column;min-height:0;gap:7px;color:var(--fg);font-variant-numeric:tabular-nums}
.memory{--tone:var(--mem)}
header,footer{display:flex;align-items:baseline;gap:12px}
header span{font-weight:500;font-size:14px}
header strong{font-weight:600;color:var(--tone);font-size:21px}
header small,footer,.bound,.pending{font-size:12px;color:var(--muted)}
header small{margin-left:auto}
footer{justify-content:space-between;font-size:11px}
.metric-canvas{position:relative;flex:1;min-height:0;color:var(--tone);border:1px solid color-mix(in srgb,currentColor 50%,transparent);border-radius:4px;cursor:crosshair;background:linear-gradient(to right,var(--grid) 1px,transparent 1px),linear-gradient(var(--grid) 1px,transparent 1px),var(--chart);background-position:-1px -1px;background-size:calc(100% / 6) 25%;--grid:color-mix(in srgb,currentColor 14%,transparent)}
svg{position:absolute;inset:0;width:100%;height:100%}
i{position:absolute;left:0;width:5px;height:5px;background:currentColor;border-radius:50%;transform:translate(-50%,-50%)}
.bound{position:absolute;left:7px;top:5px;font-size:11px}
.pending{position:absolute;inset:0;display:grid;place-items:center}
.graph-hover{position:absolute;inset:0 auto 0 0;border-left:1px solid currentColor;pointer-events:none}
.graph-hover i{width:7px;height:7px;border:1px solid var(--chart)}
.graph-hover div{position:absolute;top:10px;left:10px;white-space:nowrap;padding:8px 10px;border-radius:5px;background:var(--panel);color:var(--muted);font-size:12px;box-shadow:0 2px 12px #1e144522;border:1px solid var(--border)}
.graph-hover .reverse{right:10px;left:auto}
.graph-hover b{display:block;color:var(--fg);margin-top:3px}
.mini{height:36px;width:68px;pointer-events:none}
.mini .metric-canvas{cursor:inherit;background:var(--chart);overflow:hidden;border-color:color-mix(in srgb,currentColor 32%,transparent)}
.mini i{width:3px;height:3px}
</style>
