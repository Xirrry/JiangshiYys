<script setup>
import {ref} from 'vue'
const props=defineProps({incomingState:Object})
const frame=ref(null)
import paletteCss from './skin-palette.css?raw';
import workspaceCss from './workspace-layout.css?raw';
import desktopCss from './desktop-ui.css?raw';
import dataSkinCss from './dawn-data-pages.css?raw';
import page from './mystery-shop-page.html?raw';
function captureDetachedState(){
 const child=frame.value?.contentWindow
 if(!child?.captureDetachedState)throw Error('页面正在加载，请稍后再试')
 return child.captureDetachedState()
}
defineExpose({captureDetachedState})
const bridge = `<script>
const incomingTabState=${JSON.stringify(props.incomingState||null).replaceAll('<','\\u003c')};
async function shopCall(action,payload={}) {
 const result=await parent.pywebview.api.mystery_shop(action,payload);
 if(!result.ok)throw new Error(result.error||'神秘商店操作失败');
 return result.data;
}
window.pywebview={api:{load:()=>shopCall('load'),windows:()=>shopCall('windows'),read:target=>shopCall('read',{target}),mains:keys=>shopCall('mains',{keys}),read_bonds:key=>shopCall('read_bonds',{key})}};
<\/script>`;
const content=page.replace('<html lang="zh-CN">','<html lang="zh-CN" data-skin="'+document.documentElement.dataset.skin+'">').replace('</style>','</style><style>'+paletteCss+workspaceCss+dataSkinCss+desktopCss+'</style>').replace('<script>',()=>bridge+'<script>');
</script>
<template><iframe ref="frame" class="shop-page" title="神秘商店" :srcdoc="content"></iframe></template>
<style scoped>.shop-page{width:100%;height:100%;min-height:0;border:0;display:block;}</style>
