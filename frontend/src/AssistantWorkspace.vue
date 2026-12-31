<script setup>
import {ref,computed} from 'vue'
import PluginCenter from './PluginCenter.vue'
import RolePlans from './RolePlans.vue'
import SpecialConsole from './SpecialConsole.vue'
import './workspace-settings.css'
const props=defineProps({visible:Boolean,greenMode:Boolean,roles:Array,states:Object,isLaunching:Function,blocked:Boolean,incomingState:Object,resume:Boolean})
defineEmits(['manage','status'])
const tabs=['一键日常','专项任务','运行记录']
const tab=ref(tabs.includes(props.incomingState?.tab)?props.incomingState.tab:tabs[0])
const plans=ref(),special=ref(),settings=ref(),legacy=ref(),legacyOpen=ref(false),recordMode=ref('日常')
const compact=ref(localStorage.getItem('assistant-density')==='compact')
const prefs=ref({})
const dailyVisible=computed(()=>tab.value===tabs[0]||tab.value===tabs[2]&&recordMode.value==='日常')
function configure(){
 prefs.value={compact:compact.value,limit:plans.value.limit,skip:plans.value.skipDone,close:plans.value.closeAfter}
 settings.value.showModal()
}
function apply(){
 const p=prefs.value
 if(!Number.isInteger(p.limit)||p.limit<1||p.limit>36)return
 plans.value.preferences(p)
 compact.value=p.compact
 localStorage.setItem('assistant-density',p.compact?'compact':'normal')
 settings.value.close()
}
function captureDetachedState(){
 if(plans.value?.busy||special.value?.busy||settings.value?.open||legacyOpen.value||plans.value?.editing()||special.value?.editing())throw Error('请先完成当前编辑或关闭弹窗')
 return {tab:tab.value}
}
defineExpose({captureDetachedState})
</script>
<template>
 <main class="main assistant-page" :class="{'assistant-compact':compact}" aria-label="日常助手页面">
  <header class="page-header"><h1>日常助手</h1><div class="header-actions">
   <button v-if="!greenMode" @click="configure">⚙ 设置</button>
   <button @click="$emit('manage')">管理插件</button>
  </div></header>
  <template v-if="!greenMode">
   <div class="assistant-tabs">
    <button v-for="t in tabs" :key="t" :aria-pressed="tab===t" @click="tab=t">{{t}}</button>
    <span style="flex:1"/>
    <template v-if="tab===tabs[2]"><button v-for="m in ['日常','专项']" :key="m" :aria-pressed="recordMode===m" @click="recordMode=m">{{m}}记录</button></template>
    <button v-if="tab===tabs[1]" @click="legacyOpen=true;legacy.showModal()">单项工具</button>
   </div>
   <RolePlans ref="plans" :resume="resume" :visible="visible" v-show="dailyVisible" :tab="tab===tabs[2]?'运行记录':'角色分配'" :roles="roles" :states="states" :launching="isLaunching" :blocked="blocked" />
   <SpecialConsole ref="special" :occupied="plans?.occupied||[]" :visible="visible" :shown="!dailyVisible" v-show="!dailyVisible" :history="tab===tabs[2]" :roles="roles" :states="states" :blocked="blocked"/>
   <div class="assistant-foot">
    <button @click="tab=tabs[0]">日常并发 {{plans?.running||0}} / {{plans?.limit||3}}</button>
    <button @click="tab=tabs[1]">专项运行 {{special?.running||0}}</button>
    <span>排队 {{(plans?.queued||0)+(special?.queued||0)}}</span>
    <span v-if="special?.failures" class="problem">专项异常 {{special.failures}}</span>
   </div>
   <dialog ref="settings" class="assist-modal">
    <form @submit.prevent="apply">
     <h3>助手设置</h3>
     <label>一键日常并发上限　<input type="number" min="1" max="36" required v-model.number="prefs.limit" :disabled="plans?.active"></label>
     <small>仅限制一键日常。专项任务只检查窗口占用。</small>
     <label><input type="checkbox" v-model="prefs.skip"> 批量启动日常时仅运行未完成角色</label>
     <label><input type="checkbox" v-model="prefs.close"> 日常完成后关闭本轮新开的窗口</label>
     <label><input type="checkbox" v-model="prefs.compact"> 使用紧凑列表</label>
     <div class="header-actions"><button type="button" @click="settings.close()">取消</button><button class="primary">保存设置</button></div>
    </form>
   </dialog>
   <dialog ref="legacy" class="assist-modal legacy" @close="legacyOpen=false"><button @click="legacy.close()">关闭</button>
    <PluginCenter mode="workspace" :active="visible&&legacyOpen" :roles="roles" :states="states" @status="$emit('status',$event)"/>
   </dialog>
  </template>
  <PluginCenter v-else mode="workspace" :active="visible" :roles="roles" :states="states" @status="$emit('status',$event)" @open-manager="$emit('manage')" />
 </main>
</template>
<style>
.assistant-page>.page-header{flex:none}.assistant-page>.plugin-center{flex:1;min-height:0;max-width:none}
.assistant-tabs,.assistant-foot{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.assistant-tabs{padding-bottom:10px;margin-bottom:12px;border-bottom:1px solid var(--skin-border,var(--line))}
.assistant-tabs button[aria-pressed=true]{background:#b8843930;border-color:#be9158;font-weight:600}
.assistant-foot{border-top:1px solid var(--skin-border,var(--line));margin-top:8px;padding-top:6px;font-size:12px}
.assistant-foot button{background:none;border:0;box-shadow:none;font-size:12px;padding:4px 6px;min-height:24px}
.assist-modal{color:inherit;margin:auto;width:min(460px,94vw);max-height:90vh;overflow:auto;padding:20px;background:var(--skin-surface,#fffaf2);border:1px solid var(--skin-border,var(--line));border-radius:8px}
.assist-modal::backdrop{background:#30241955}
.assist-modal form>label{display:block;padding:14px 0}
.assist-modal.legacy{width:min(1040px,94vw)}
.assistant-compact .roster td{padding-block:4px!important}
:root .shell.compact-workbench.detached-shell>.main.assistant-page{margin:0!important;flex:1;min-height:0;height:auto!important;padding:16px!important}
</style>