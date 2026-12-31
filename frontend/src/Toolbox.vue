<script setup>
import {ref} from 'vue'
const props=defineProps({
 pins:{type:Array,required:true},
 tools:{type:Array,required:true},
 opened:{type:Set,required:true},
 pending:String,
 reminders:Number
})
const emit=defineEmits(['open','manage','customize','menu'])
const dragging=ref(''),over=ref('')
function start(e,id){
 dragging.value=id
 e.dataTransfer.effectAllowed='move'
 e.dataTransfer.setData('text/plain',id)
}
function end(){dragging.value=over.value=''}
function drop(id){
 if(dragging.value)emit('customize',dragging.value,id)
 end()
}
function shift(id,step){
 const dest=props.tools[props.tools.findIndex(t=>t.id===id)+step]
 if(dest)emit('customize',id,dest.id)
}
</script>

<template>
 <main class="main toolbox-page">
  <section class="toolbox" aria-labelledby="toolbox-title">
   <header class="toolbox-header">
    <div>
     <h1 id="toolbox-title">小工具</h1>
     <p>点击独立打开 · 拖动排序 · 右键固定到主导航</p>
    </div>
    <button type="button" class="toolbox-manage" @click="$emit('manage')">
     <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2 6h4m4 0h8M2 14h8m4 0h4"/><circle cx="8" cy="6" r="2"/><circle cx="12" cy="14" r="2"/></svg>
     管理入口
    </button>
   </header>
   <div class="toolbox-grid">
    <div v-for="item in tools" :key="item.id" class="toolbox-slot" draggable="true"
      :class="{'dragging':dragging===item.id,'destination':over===item.id&&dragging!==item.id}"
      @dragstart="start($event,item.id)" @dragover.prevent="dragging&&(over=item.id)" @dragend="end" @drop.prevent="drop(item.id)"
      @contextmenu.prevent="$emit('menu',$event,item.id)">
    <button :data-tool="item.id" type="button"
      @keydown.alt.left.prevent="shift(item.id,-1)" @keydown.alt.right.prevent="shift(item.id,1)"
      class="toolbox-item" :class="{'is-open':opened.has(item.id)}"
      :aria-label="item.label" :aria-describedby="'tool-info-'+item.id" :aria-busy="pending===item.id"
      :title="opened.has(item.id)?'唤起窗口':'在独立窗口打开'" @click="$emit('open',item.id)">
     <svg class="toolbox-art" viewBox="0 0 72 72" aria-hidden="true" stroke-linecap="round" stroke-linejoin="round">
      <g v-if="item.id==='blue'">
       <rect x="9" y="12" width="48" height="52" rx="9" fill="#5274b9"/>
       <rect x="12" y="50" width="43" height="11" rx="5" fill="#e1ecff"/>
       <rect x="9" y="8" width="48" height="48" rx="8" fill="#7da1e4"/>
       <path d="M18 8v48" stroke="#6386cb" stroke-width="3"/>
       <path d="M27 38v-7m9 7V21m9 17V27" stroke="#f5f8ff" stroke-width="5"/>
       <circle cx="53" cy="51" r="13" fill="#e29a45"/>
       <circle cx="53" cy="49" r="12" fill="#ffcf74" stroke="#fff2c4" stroke-width="1.6"/>
       <path d="m53 43 5 6-5 6-5-6z" fill="#d28a37"/>
      </g>
      <g v-else-if="item.id==='checklist'">
       <rect x="10" y="10" width="50" height="55" rx="9" fill="#458e83"/>
       <rect x="10" y="8" width="50" height="54" rx="9" fill="#73b5a7"/>
       <rect x="16" y="14" width="38" height="42" rx="4" fill="#f5fffb"/>
       <rect x="24" y="5" width="22" height="13" rx="5" fill="#398377"/>
       <path d="M31 11h8" stroke="#c1eadc" stroke-width="3"/>
       <path d="m22 27 2 2 4-5m-6 14 2 2 4-5" fill="none" stroke="#419989" stroke-width="2.5"/>
       <path d="M34 27h12m-12 11h9M22 49h12" stroke="#98cabe" stroke-width="3"/>
       <circle cx="53" cy="51" r="13" fill="#38917e" stroke="#def9e8" stroke-width="2"/>
       <path d="m47 51 4 4 8-9" fill="none" stroke="#fff" stroke-width="3"/>
      </g>
      <g v-else-if="item.id==='bounty'">
       <path d="M13 13h44v46H13z" fill="#c87357"/>
       <path d="M17 12h36v45H17z" fill="#ffe4bb"/>
       <path d="M24 23h22M24 30h14" fill="none" stroke="#cb854e" stroke-width="3.5"/>
       <rect x="6" y="7" width="58" height="10" rx="5" fill="#cf7251"/>
       <rect x="6" y="52" width="58" height="10" rx="5" fill="#c36146"/>
       <path d="M14 9v6m42-6v6M14 54v6" stroke="#ffc978" stroke-width="4"/>
       <path d="M44 50 39 65l8-3 5 5 4-15" fill="#bc513a"/>
       <circle cx="50" cy="45" r="14" fill="#f3a843" stroke="#fff1c9" stroke-width="2"/>
       <path d="m50 36 2.8 5.5 6.2.8-4.5 4.3 1 6.3-5.5-3-5.5 3 1-6.3-4.5-4.3 6.2-.8z" fill="#fff7dc"/>
      </g>
      <g v-else-if="item.id==='shop'">
       <rect x="11" y="23" width="50" height="39" rx="5" fill="#8b73ba"/>
       <rect x="16" y="32" width="40" height="25" rx="2" fill="#fff1dc"/>
       <path d="M33 36h16v22H33z" fill="#ad95da"/>
       <circle cx="44" cy="47" r="1.7" fill="#fff7db"/>
       <path d="M6 26 14 10h44l8 16v3q-6 10-12 0-6 10-12 0-6 10-12 0-6 10-12 0-6 10-12 0z" fill="#9276c8"/>
       <path d="m18 26 5-16h9l-2 16v3q-6 10-12 0zm24 0-2-16h9l5 16v3q-6 10-12 0z" fill="#e0cffd"/>
       <path d="M13 9h46" stroke="#795aab" stroke-width="5"/>
       <path d="m23 37 2 6 5 2-5 2-2 6-2-6-5-2 5-2z" fill="#e5a34d"/>
      </g>
      <g v-else-if="item.id==='assistant'">
       <rect x="9" y="13" width="53" height="49" rx="10" fill="#6456ae"/>
       <rect x="9" y="9" width="53" height="49" rx="10" fill="#998be0"/>
       <rect x="14" y="23" width="43" height="30" rx="5" fill="#f7f5ff"/>
       <path d="M22 6v10M49 6v10" stroke="#50418c" stroke-width="5"/>
       <path d="m26 38 6 6 13-14" stroke="#7969c8" fill="none" stroke-width="4"/>
      </g>
      <g v-else-if="item.id==='switcher'">
       <rect x="5" y="7" width="52" height="44" rx="7" fill="#477692"/>
       <path d="M12 14h16" stroke="#cde8ed" stroke-width="3"/>
       <rect x="15" y="20" width="53" height="44" rx="7" fill="#62a9cd" stroke="#def3fa" stroke-width="2"/>
       <path d="M27 36h28l-7-7m7 18H27l7 7" stroke="#fff" fill="none" stroke-width="4"/>
      </g>
      <g v-else-if="item.id==='monitor'">
       <path d="M30 50h12v11H30z" fill="#7874ad"/>
       <rect x="20" y="60" width="32" height="5" rx="2.5" fill="#69669b"/>
       <rect x="4" y="8" width="64" height="46" rx="8" fill="#635b9a"/>
       <rect x="8" y="12" width="56" height="36" rx="5" fill="#9386e1"/>
       <path d="M13 33h10l6-13 10 21 7-16 5 8h8" fill="none" stroke="#fff" stroke-width="4"/>
       <circle cx="59" cy="33" r="3.5" fill="#a8f2df"/>
      </g>
      <g v-else>
       <path d="M5 42 15 15Q16 10 22 10H50Q56 10 57 15L67 42Z" fill="#79bdb4"/>
       <ellipse cx="36" cy="26" rx="16" ry="10" fill="#def6ed"/>
       <ellipse cx="36" cy="26" rx="5" ry="3.5" fill="#47867e"/>
       <path d="m49 23 4 10-14-4z" fill="#32675f"/>
       <rect x="4" y="39" width="64" height="22" rx="6" fill="#39776f"/>
       <path d="M14 50h21" stroke="#b8e5dd" stroke-width="4" stroke-linecap="round"/>
       <circle cx="56" cy="50" r="3.5" fill="#dcff94"/>
      </g>
     </svg>
     <span class="toolbox-copy" :id="'tool-info-'+item.id">
      <span class="toolbox-name">{{item.label}}
       <small v-if="item.id==='checklist'&&reminders">{{reminders}} 项到期</small>
      </span>
      <span class="toolbox-description">{{item.description}}</span>
     </span>
     <span class="toolbox-end">
      <span v-if="pending===item.id">打开中</span>
      <span v-else-if="opened.has(item.id)" class="toolbox-open">已打开</span>
     </span>
    </button>
    <button type="button" class="toolbox-pin" :aria-pressed="pins.includes(item.id)"
      :aria-label="(pins.includes(item.id)?'取消固定':'固定')+item.label"
      :title="pins.includes(item.id)?'取消固定':'固定到主导航'" @click="$emit('customize',item.id)">
     <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 2h6l-1 4 2.5 3v1h-9V9L6 6zM8 10v4"/></svg>
    </button>
    </div>
   </div>
  </section>
 </main>
</template>

<style scoped>
.toolbox-page{overflow-y:auto;color:var(--skin-text,#413a31)}
.toolbox{width:100%;max-width:930px;margin:0 auto;padding:24px 8px 32px}
.toolbox-header{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:24px}
.toolbox-header h1{font-size:22px;font-weight:600;line-height:1.4;margin:0}
.toolbox-header p,.toolbox-description{color:var(--skin-muted,#806f60);font-size:13px;line-height:1.65;margin:6px 0 0}
.toolbox-manage svg,.toolbox-end svg{width:16px;height:16px;stroke:currentColor;stroke-width:1.45;stroke-linejoin:round;stroke-linecap:round;fill:none}
.toolbox-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;user-select:none}
.toolbox-slot{position:relative;min-width:0}
.toolbox-slot.dragging{opacity:.5}
.toolbox-slot.destination{outline:2px solid var(--skin-accent);outline-offset:2px;border-radius:10px}
.toolbox-slot .toolbox-item{width:100%;height:100%}
.toolbox-slot .toolbox-end{position:absolute;right:52px;top:17px}
.toolbox .toolbox-slot .toolbox-pin{position:absolute;top:8px;right:10px;display:grid;place-items:center;width:30px;height:30px;min-height:0;min-width:0;padding:0;border:0;border-radius:6px;color:var(--skin-muted);background:transparent}
.toolbox-pin svg{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.3;stroke-linejoin:round;transform:rotate(40deg)}
.toolbox-slot .toolbox-pin[aria-pressed=true] svg{fill:currentColor;transform:none;color:var(--skin-text)}
.toolbox .toolbox-slot .toolbox-pin:hover{background:var(--skin-selection)}
.toolbox button{font:inherit;cursor:pointer;height:auto;color:inherit;background:var(--skin-surface,#fffcf6);border:1px solid var(--skin-border,#dfd3c1);box-shadow:none}
:root[data-skin=dawn] .toolbox button{background:rgb(255 255 255 / 58%)}
.toolbox .toolbox-manage{display:flex;align-items:center;gap:7px;padding:7px 12px;border-radius:5px;white-space:nowrap;font-size:13px}
.toolbox .toolbox-item{display:flex;align-items:center;text-align:left;gap:18px;min-height:134px;border-radius:10px;padding:20px 22px;white-space:normal;transition:background-color .14s,border-color .14s}
.toolbox-art{flex:none;width:64px;height:64px}
.toolbox-copy{display:flex;flex-direction:column;min-width:0}
.toolbox-name{display:flex;gap:10px;align-items:center;flex-wrap:wrap;font-size:17px;font-weight:600}
.toolbox-name small{color:var(--skin-accent,#835430);background:var(--skin-selection,#efe6d5);font-size:12px;font-weight:400;padding:3px 7px;border-radius:5px}
:root[data-skin=ink] .toolbox-name small{color:var(--skin-text,#e7edeb)}
.toolbox-end{display:flex;align-self:flex-start;align-items:center;font-size:12px;white-space:nowrap;margin-left:auto;color:var(--skin-muted,#806f60)}
.toolbox-open{display:flex;align-items:center;gap:6px;color:var(--skin-success,#477865)}
.toolbox-open:before{content:'';background:currentColor;width:6px;height:6px;border-radius:50%}
.toolbox button:hover,.toolbox button:focus-visible{border-color:var(--skin-accent,#946947);background:var(--skin-raised,#f8efe2)}
:root[data-skin=dawn] .toolbox button:hover{background:rgb(255 255 255 / 88%);border-color:rgb(134 83 63 / 45%)}
.toolbox button:active{box-shadow:inset 0 1px 4px #0001}
@media(max-width:1100px){.toolbox .toolbox-item{gap:12px;padding:16px}.toolbox-art{width:52px;height:52px}}
@media(max-width:850px){.toolbox-grid{grid-template-columns:1fr}.toolbox .toolbox-item{min-height:104px}}
</style>
