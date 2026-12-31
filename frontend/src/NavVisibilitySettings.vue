<script setup>
const props=defineProps({items:{type:Array,required:true},hidden:{type:Array,default:()=>[]},busy:Boolean,error:String});
const emit=defineEmits(['save']);
function toggle(id,visible){
 const hidden=new Set(props.hidden);
 visible?hidden.delete(id):hidden.add(id);
 emit('save',props.items.filter(item=>hidden.has(item.id)).map(item=>item.id));
}
</script>
<template><section class="nav-visibility-settings" aria-label="小工具入口设置" :aria-busy="busy"><div class="nav-visibility-heading"><div><h3>小工具入口</h3><p>勾选要在「小工具」中显示的功能。</p></div><button :disabled="busy||!hidden.length" @click="emit('save',[])">全部显示</button></div><div class="nav-visibility-options"><label v-for="item in items" :key="item.id"><input type="checkbox" :checked="!hidden.includes(item.id)" :disabled="busy" @change="toggle(item.id,$event.target.checked)"><span>{{item.label}}</span></label></div><p class="nav-visibility-status" role="status" v-if="busy">正在保存…</p><p class="nav-visibility-error" role="alert" v-if="error">{{error}}</p></section></template>
<style scoped>
.nav-visibility-settings{margin-top:22px;padding-top:22px;border-top:1px solid #e3d8c7}.nav-visibility-heading{display:flex;align-items:center;justify-content:space-between;gap:16px}.nav-visibility-heading h3{font-size:15px;margin:0 0 7px}.nav-visibility-heading p,.nav-visibility-status{font-size:12px;line-height:1.8;color:#958570;margin:0}.nav-visibility-heading button{font-size:12px;white-space:nowrap;padding:7px 12px}.nav-visibility-options{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-top:16px}.nav-visibility-options label{display:flex;align-items:center;gap:9px;padding:12px 14px;border:1px solid #e5dccb;border-radius:7px;background:#faf7f0;font-size:13px;color:#78674f;cursor:pointer}.nav-visibility-options label:has(:checked){border-color:#d5decd;background:#f0f4ec;color:#4c654e}.nav-visibility-options label:has(:disabled){cursor:default;opacity:.65}.nav-visibility-options input{width:16px;height:16px;flex:none;margin:0;accent-color:#638066}.nav-visibility-status{margin-top:8px}.nav-visibility-error{font-size:12px;color:#ac4935;margin:8px 0 0}@media(max-width:900px){.nav-visibility-options{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>
