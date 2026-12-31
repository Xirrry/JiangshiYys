<script setup>
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue';
const props=defineProps({status:{type:Object,default:()=>({})},blocked:Boolean,working:Boolean,loading:Boolean,error:{type:String,default:''}});
const emit=defineEmits(['refresh','restore','exit']);
const selected=ref(''),confirmed=ref(false),panel=ref(null);
const backups=computed(()=>Array.isArray(props.status.backups)?props.status.backups:[]);
const choice=computed(()=>backups.value.find(row=>row.id===selected.value));
const canRestore=computed(()=>props.status.needed===true&&props.status.can_restore!==false&&!!choice.value&&confirmed.value&&!props.working&&!props.loading);
function stamp(value){if(value===undefined||value===null||value==='')return '';const date=new Date(typeof value==='number'?value*1000:value);return Number.isNaN(date.getTime())?String(value):date.toLocaleString('zh-CN',{hour12:false})}
function focusPanel(){if(props.blocked)nextTick(()=>panel.value?.focus())}
watch(()=>JSON.stringify([props.status.revision,props.status.needed,backups.value.map(row=>row.id)]),()=>{if(!backups.value.some(row=>row.id===selected.value))selected.value=backups.value[0]?.id||'';confirmed.value=false;focusPanel()},{immediate:true});
watch(selected,()=>confirmed.value=false);
function keyboard(event){
 if(!props.blocked)return;
 if(event.key==='Escape'){event.preventDefault();event.stopPropagation();return}
 if(event.key!=='Tab')return;
 const controls=[...(panel.value?.querySelectorAll('button:not(:disabled),input:not(:disabled),[tabindex="0"]')||[])].filter(el=>el.getClientRects().length);
 if(!controls.length){event.preventDefault();panel.value?.focus();return}
 const first=controls[0],last=controls.at(-1),active=document.activeElement;
 if(event.shiftKey&&(active===first||active===panel.value)){event.preventDefault();last.focus()}
 else if(!event.shiftKey&&(active===last||active===panel.value)){event.preventDefault();first.focus()}
}
function keepFocus(event){if(props.blocked&&panel.value&&!panel.value.contains(event.target))panel.value.focus()}
onMounted(()=>{focusPanel();document.addEventListener('focusin',keepFocus)});
onUnmounted(()=>document.removeEventListener('focusin',keepFocus));
</script>

<template>
 <div :class="{'config-recovery-mask':blocked}">
  <section ref="panel" class="config-recovery-panel" :class="{'config-recovery-blocking':blocked}" :role="blocked?'alertdialog':'region'" :aria-modal="blocked?'true':undefined" aria-labelledby="config-recovery-title" tabindex="-1" @keydown="keyboard">
   <header><span class="config-recovery-eyebrow">配置与恢复</span><h2 id="config-recovery-title">{{working?'正在恢复配置…':status.needed?'配置暂时无法使用':'配置状态正常'}}</h2><p>{{status.message||(status.needed?'角色与方案配置无法读取，请选择一份可用备份恢复。':'角色与方案配置可以正常读取。')}}</p></header>
   <div class="config-recovery-content">
    <p v-if="status.needed" class="config-recovery-preserve">原配置会保留。恢复前请先退出游戏并结束当前操作；恢复成功后重新核对角色和方案。</p>
    <div class="config-recovery-heading"><h3>可用备份</h3><button type="button" @click="emit('refresh')" :disabled="working||loading">{{loading?'正在检查…':'重新检查'}}</button></div>
    <div v-if="backups.length" class="config-backups" role="radiogroup" aria-label="选择配置备份">
     <label v-for="backup in backups" :key="backup.id" :class="{selected:selected===backup.id}"><input type="radio" name="configuration-backup" :value="backup.id" v-model="selected" :disabled="working||loading"><span><strong>{{backup.label||'配置备份'}}</strong><small>{{stamp(backup.time)}}<template v-if="backup.time"> · </template>{{backup.accounts??backup.roles??0}} 个角色 · {{backup.plans??0}} 个方案</small></span></label>
    </div>
    <p v-else class="config-no-backup">{{status.needed?'暂未找到通过检查的备份。请保留现有文件，退出软件后从你的手动备份恢复配置，再重新打开。':'尚无可用备份；后续保存配置时会保留可恢复的备份。'}}</p>
    <p class="config-recovery-choice" v-if="choice">已选择：<strong>{{choice.label||'配置备份'}}</strong>，包含 {{choice.accounts??choice.roles??0}} 个角色、{{choice.plans??0}} 个方案。</p>
    <p v-if="status.needed&&status.can_restore===false" class="config-recovery-error">当前文件暂时无法安全保留，请先处理上方问题，再重新检查。</p>
    <label class="config-recovery-confirm" v-if="status.needed&&choice"><input type="checkbox" v-model="confirmed" :disabled="working||loading">我确认使用上方备份恢复角色与方案配置</label>
    <p v-else-if="!status.needed" class="config-recovery-hint">当前配置正常，仅查看备份；配置损坏时会显示恢复入口。</p>
    <p v-if="error" class="config-recovery-error" role="alert">{{error}}</p>
   </div>
   <footer v-if="status.needed"><button type="button" @click="emit('exit')" :disabled="working">退出软件</button><button type="button" class="primary" @click="emit('restore',{id:selected,revision:status.revision,confirm:true})" :disabled="!canRestore">{{working?'正在恢复…':'恢复所选备份'}}</button></footer>
  </section>
 </div>
</template>

<style scoped>
.config-recovery-mask{position:fixed;inset:0;z-index:20000;display:flex;align-items:center;justify-content:center;padding:24px;background:#3b332d8f;backdrop-filter:blur(3px)}
.config-recovery-panel{width:100%;color:#4a4034;outline:none}.config-recovery-blocking{max-width:650px;max-height:calc(100dvh - 48px);display:flex;flex-direction:column;background:#fffaf2;border:1px solid #e0d0b7;border-radius:10px;box-shadow:0 18px 70px #22190f40;overflow:hidden}
.config-recovery-panel header{padding:0 0 16px;border-bottom:1px solid #e6dbca}.config-recovery-blocking header{padding:23px 26px 18px}.config-recovery-eyebrow{font-size:12px;color:#9b876a}.config-recovery-panel h2{font-size:21px;margin:7px 0 9px}.config-recovery-panel header p{font-size:13px;line-height:1.7;color:#8a735b;margin:0}.config-recovery-content{padding:16px 0}.config-recovery-blocking .config-recovery-content{padding:16px 26px 20px;overflow:auto;overscroll-behavior:contain}.config-recovery-preserve,.config-recovery-hint,.config-no-backup{font-size:13px;line-height:1.8;color:#8e785f;margin:0 0 15px}.config-recovery-heading{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:12px}.config-recovery-heading h3{font-size:14px}.config-recovery-heading button{font-size:12px;padding:6px 10px}.config-backups{display:grid;gap:7px;max-height:290px;overflow:auto;padding-right:3px}.config-backups label{display:flex;align-items:flex-start;gap:10px;padding:11px 12px;border:1px solid #e5dac9;border-radius:6px;background:#fffcf7;cursor:pointer}.config-backups label.selected{border-color:#b69a72;background:#f0e8d9}.config-backups input{flex:none;margin-top:2px}.config-backups span{min-width:0}.config-backups strong{font-size:13px;font-weight:600;overflow-wrap:anywhere}.config-backups small{display:block;font-size:12px;color:#9a866b;margin-top:5px;line-height:1.5}.config-recovery-choice{margin:16px 0 10px;font-size:13px;line-height:1.7}.config-recovery-confirm{display:flex;gap:8px;align-items:flex-start;line-height:1.7;font-size:13px;margin-top:17px}.config-recovery-confirm input{flex:none;margin-top:4px}.config-recovery-error{font-size:13px;line-height:1.7;color:#ac4136;margin:15px 0 0}.config-recovery-panel footer{display:flex;justify-content:flex-end;gap:10px;border-top:1px solid #e6dbca;padding:16px 26px;background:#fffaf2}.config-recovery-panel button:disabled{cursor:not-allowed}@media(max-width:650px){.config-recovery-mask{padding:12px}.config-recovery-blocking{max-height:calc(100dvh - 24px)}.config-recovery-blocking header{padding:18px}.config-recovery-blocking .config-recovery-content{padding:14px 18px}.config-recovery-panel footer{padding:14px 18px}}
</style>
