<script setup>
import {ref,onMounted,onUnmounted} from 'vue'
import {windowSample,historyRows} from './windowSample.js'
const props=defineProps({compact:Boolean,sample:Object})
const metric=ref('memory'),keys=['cpu','memory']
const labels={cpu:'CPU',memory:'内存'}
const format=k=>{const v=historyRows.value.at(-1)?.[k];return v==null?'—':k==='cpu'?v.toFixed(1)+'%':(v/1073741824).toFixed(2)+' GiB'}
function line(k){
 const rows=historyRows.value,peak=k==='cpu'?100:Math.max(1,...rows.map(x=>x[k]||0))*1.2
 return rows.map((r,i)=>r[k]==null?'':((!i||rows[i-1][k]==null)?'M':'L')+(300-(rows.at(-1).time-r.time)/200)+' '+(98-r[k]*96/peak)).join(' ')
}
let timer
onMounted(()=>{if(props.compact){const tick=()=>{if(!document.hidden)windowSample().catch(()=>{})};tick();timer=setInterval(tick,2000)}})
onUnmounted(()=>clearInterval(timer))
</script>
<template>
<div class="trends" :class="{mini:compact}" title="游戏窗口合计 · 最近 60 秒">
 <div class="trend-keys"><button v-for="k in keys" :key="k" :disabled="compact" :class="{picked:!compact&&metric===k}" @click="metric=k">{{labels[k]}}　{{format(k)}}<svg :class="k" viewBox="0 0 300 100" preserveAspectRatio="none"><path :d="line(k)"/></svg></button></div>
 <div v-if="!compact" class="plot">游戏窗口 · {{labels[metric]}} 合计　{{format(metric)}}<svg :class="metric" viewBox="0 0 300 100" preserveAspectRatio="none"><path :d="line(metric)"/></svg><small>60 秒前<span style="float:right">现在</span></small></div>
</div>
</template>
<style scoped>
.trends,.trend-keys button{display:flex;align-items:center;gap:12px}.trends{margin:12px 0}.trend-keys button{font-size:12px;margin:4px 0;justify-content:space-between;width:100%}.picked{box-shadow:inset 3px 0 #895339}.plot{flex:1;font-size:12px}.trends svg{width:68px;height:33px;stroke:#258fce;fill:none;border:1px solid #76a0d850;border-radius:3px}.trends svg.memory{stroke:#8966ed;border-color:#8966ed55}.trends path{vector-effect:non-scaling-stroke;stroke-width:1.5}.plot svg{display:block;width:100%;height:155px;background:linear-gradient(90deg,#8876aa20 1px,transparent 1px),linear-gradient(#8876aa20 1px,transparent 1px);background-size:10% 25%;margin:5px 0}.mini{margin:0}.mini .trend-keys{display:flex;gap:17px}.mini button{cursor:default;opacity:1;margin:0;padding:0;border:0;background:none;color:inherit;font-size:11px;white-space:nowrap;gap:5px}.mini svg{width:50px;height:16px;border:0;order:-1}
</style>
