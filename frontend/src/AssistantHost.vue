<script setup>
import * as Vue from 'vue'
const LegacyWorkspace=Vue.defineAsyncComponent(()=>import('./AssistantWorkspace.vue'))

defineOptions({inheritAttrs:false})
const page=Vue.shallowRef(null)
const inner=Vue.ref()
const error=Vue.ref('')
let style, disposed=false
defineExpose({captureDetachedState(){
  if(!inner.value) throw Error('请等待助手页面加载')
  return inner.value.captureDetachedState()
}})
Vue.onMounted(async()=>{
  try{
    const response=await window.pywebview.api.plugins('workspace_ui',{})
    if(disposed)return
    if(!response?.ok)throw Error(response?.error||'页面校验失败')
    if(!response.data){page.value=LegacyWorkspace;return}
    // Only the native bridge can supply publisher-verified code. Share the host Vue runtime.
    const {js,css}=response.data
    const component=new Function('Vue','"use strict";\n'+js+'\nreturn YysAssistantUI;')(Vue)
    if(typeof component?.render!=='function' && typeof component?.setup!=='function')throw Error('页面入口无效')
    style=document.createElement('style')
    style.textContent=css
    document.head.appendChild(style)
    page.value=component
  }catch(e){error.value=e.message}
})
Vue.onUnmounted(()=>{disposed=true;style?.remove()})
</script>
<template>
  <component v-if="page" :is="page" ref="inner" v-bind="$attrs"/>
  <main v-else class="main" role="status">
    <template v-if="error">助手页面加载失败，{{error}}。请在插件管理中重新导入兼容包。</template>
    <template v-else>正在加载日常助手…</template>
  </main>
</template>
