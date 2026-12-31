<script setup>
const transfer=defineProps({incomingState:Object})
import ReadToolbar from './ReadToolbar.vue';
import {useChecklistRoleDrag} from './checklist-role-drag.js';
import {freshnessTip} from './checklist-freshness.js';
import {isTaskComplete} from './checklist-status.js';
import {ref,computed,onMounted,onUnmounted,watch} from 'vue';
import {backgroundRead} from './background-read.js';
import TaskSettingSnapshots from './TaskSettingSnapshots.vue';
import ChecklistGroups from './ChecklistGroups.vue';
import {groupChecklistRows} from './checklist-groups.js';
import ChecklistOverview from './ChecklistOverview.vue';
const data=ref({roles:[]}),period=ref('overview'),roleKey=ref(''),settings=ref(false),busy=ref(false),message=ref(''),filter=ref('all'),roleSearch=ref(''),groupEditing=ref(false),snapshotsOpen=ref(false);
const readResults=ref([]),readDetails=ref(false),windows=ref([]),windowKey=ref(''),windowLoading=ref(false),windowError=ref('');
const readSummary=computed(()=>{const rows=readResults.value,failed=rows.filter(x=>x.error).length,missing=rows.filter(x=>!x.error&&x.missing>0).length;return `读取完成 · 成功 ${rows.length-failed} 个窗口`+(failed?` · 失败 ${failed} 个`:'')+(missing?` · ${missing} 个窗口有未加载数据`:'')});
async function loadWindows(){windowLoading.value=true;windowError.value='';try{windows.value=await call('windows');if(!windows.value.some(w=>w.id===windowKey.value))windowKey.value=windows.value[0]?.id||''}catch(e){windowError.value=e.message}finally{windowLoading.value=false}}
const taskScroller=ref(null);
watch([roleKey,period],()=>requestAnimationFrame(()=>{if(taskScroller.value)taskScroller.value.scrollTop=0}));
const labels={unknown:'未知',todo:'未完成',done:'已完成',claimable:'待领取',active:'进行中',fostering:'寄养中',home:'待寄养',card_running:'生效中',card_expired:'待换卡',cooldown:'冷却中',occupied:'已有徒弟',ready:'冷却结束',inactive:'暂无记录',progressing:'积累中',target_met:'已达标',unavailable:'未开放'};
const manualStates=['unknown','todo','done','claimable','active'];
const isDone=isTaskComplete;
const reminds=t=>t.priority!=='muted'&&t.available!==false;
const role=computed(()=>data.value.roles.find(r=>r.key===roleKey.value));
const visibleRoles=computed(()=>data.value.roles.filter(r=>!roleSearch.value||(r.name+' '+r.server).includes(roleSearch.value)));
const drag=useChecklistRoleDrag(groupAction);
async function moveGroupKey(event,id){
 if(!event.altKey||!['ArrowUp','ArrowDown'].includes(event.key))return;
 event.preventDefault();event.stopPropagation();
 if(drag.saving.value)return;
 const groups=data.value.groups||[],index=groups.findIndex(group=>group.id===id),down=event.key==='ArrowDown',target=groups[index+(down?1:-1)];
 if(index<0||!target)return;
 drag.saving.value=true;
 try{await (groupAction)({action:'group_move',id,before:target.id,after:down})}
 finally{drag.saving.value=false}
}
const roleGroups=computed(()=>groupChecklistRows(data.value.groups,visibleRoles.value,r=>r,true));
async function groupAction(payload){message.value='';try{data.value=await call('groups',payload);if(!data.value.roles.some(r=>r.key===roleKey.value))roleKey.value=data.value.roles[0]?.key||'';return true}catch(e){message.value=e.message;return false}}
const tasks=computed(()=>role.value?.tasks.filter(t=>t.period===period.value&&(settings.value||t.enabled))||[]);
const monitored=computed(()=>tasks.value.filter(t=>t.enabled&&!t.monitor&&reminds(t)));
const done=computed(()=>monitored.value.filter(isDone).length);
const summary=computed(()=>[
 {label:'待处理',count:monitored.value.filter(t=>!isDone(t)&&t.status!=='unknown').length,tone:'pending'},
 {label:'未知',count:monitored.value.filter(t=>t.status==='unknown').length,tone:'muted'},
 {label:'计时提醒',count:tasks.value.filter(t=>t.enabled&&reminds(t)&&t.monitor&&t.id!=='mentoring_points').length,tone:'muted'}
,{label:'上周储存',count:tasks.value.filter(t=>t.enabled&&t.priority!=='muted'&&t.storage?.remaining>0).length,tone:'pending'}
].filter(x=>x.count));
const shopRank=t=>['勋章商店','荣誉商店','寮商店','神龛','千物宝库','契灵商店','寄售屋'].indexOf(t.name.split(' · ')[0]);
const priorityRank=t=>t.priority==='important'?0:t.priority==='muted'?2:1;
const compareShop=(a,b)=>shopRank(a)-shopRank(b)||priorityRank(a)-priorityRank(b)||({411:0,490001:1,434111:2}[a.icon]??3)-({411:0,490001:1,434111:2}[b.icon]??3);
const dailyRank=t=>t.id==='evening_boss'?8.5:Number(t.id.slice(1));
function category(t){if(t.category==='guild')return '阴阳寮活动';if(t.category==='mentoring')return '师徒任务';if(t.category==='shop')return '每周兑换';if(t.monitor)return '定时提醒';if(t.lifetime)return '累计福利';if(period.value==='daily')return ['d0','d1','d2','d3'].includes(t.id)?'每日事务':'挑战与资源';return ['w0','w1','w2','w6','w7','w8'].includes(t.id)?'福利与分享':'每周挑战'}
const groups=computed(()=>{const map=new Map();for(const t of tasks.value){if(!settings.value&&filter.value==='pending'&&((isDone(t)&&!(t.storage?.remaining>0))||!reminds(t)))continue;const name=category(t);if(!map.has(name))map.set(name,[]);map.get(name).push(t)}const order=period.value==='daily'?['每日事务','挑战与资源','阴阳寮活动','师徒任务','定时提醒']:['福利与分享','每周挑战','阴阳寮活动','每周兑换','累计福利'];return [...map].map(([name,items])=>({name,items:name==='每周兑换'?items.sort(compareShop):name==='师徒任务'?items.sort((a,b)=>['mentoring_practice','mentoring_points','mentoring_recruit'].indexOf(a.id)-['mentoring_practice','mentoring_points','mentoring_recruit'].indexOf(b.id)):name==='挑战与资源'?items.sort((a,b)=>dailyRank(a)-dailyRank(b)):items})).map(g=>({...g,items:[...g.items].sort((a,b)=>g.name==='每周兑换'?compareShop(a,b):priorityRank(a)-priorityRank(b))})).sort((a,b)=>order.indexOf(a.name)-order.indexOf(b.name))});
function roleProgress(r){const ts=r.tasks.filter(t=>t.enabled&&!t.monitor&&reminds(t)&&t.period===period.value);return ts.filter(isDone).length+' / '+ts.length}
function prayerName(t){const names=[...new Set((t.parts||[]).map(p=>p.hero_name).filter(Boolean))];return names.length===1?names[0]:''}
const sourceTip=freshnessTip;
async function call(action,payload={}){const r=await window.pywebview.api.task_checklist(action,payload);if(!r.ok)throw Error(r.error);return r.data}
let loadRevision=0
async function load(){
 const revision=++loadRevision
 const previous=data.value
 try{
  const snapshot=await call('load')
  if(revision!==loadRevision||previous!==data.value)return
  data.value=snapshot
  if(!role.value)roleKey.value=data.value.roles[0]?.key||''
 }catch(e){if(revision===loadRevision)message.value=e.message}
}
let pendingChanges=0
async function change(task,payload,role=roleKey.value){
 const revision=++loadRevision
 pendingChanges++
 try{
  const snapshot=await call('set',{role,task:task.id,...payload})
  if(revision===loadRevision){
   if(Array.isArray(snapshot?.roles))data.value=snapshot
   else await load()
  }
 }catch(e){message.value=e.message}
 finally{pendingChanges--}
}
async function read(target='all',chosenRole=''){if(busy.value)return;busy.value=true;message.value='';readResults.value=[];readDetails.value=false;try{const r=await backgroundRead('checklist',chosenRole?{role:chosenRole}:{target});readResults.value=r.results||[];await load()}catch(e){message.value=e.message}finally{busy.value=false}}
function openRole(key,tab='daily'){roleKey.value=key;period.value=tab;settings.value=false}
const toggling=ref(false)
async function toggleAll(enabled){
 if(toggling.value)return
 toggling.value=true
 const role=roleKey.value
 try{for(const task of tasks.value)await change(task,{enabled},role)}
 finally{toggling.value=false}
}
async function refreshReadControls(){await loadWindows();await load();if(windowError.value)message.value=windowError.value}
let monitorTimer;onMounted(()=>{refreshReadControls().then(()=>requestAnimationFrame(()=>{if(taskScroller.value)taskScroller.value.scrollTop=transfer.incomingState?.scroll||0}));monitorTimer=setInterval(()=>{if(!busy.value&&!pendingChanges&&!document.hidden)load()},15000)});onUnmounted(()=>{loadRevision++;clearInterval(monitorTimer)});
const transferFields={period,roleKey,filter,roleSearch,windowKey}
for(const [key,field] of Object.entries(transferFields)){
 if(transfer.incomingState&&Object.hasOwn(transfer.incomingState,key))field.value=transfer.incomingState[key]
}
function captureDetachedState(){
 if(busy.value||settings.value||snapshotsOpen.value||groupEditing.value)throw Error('请先完成当前操作或关闭弹窗')
 const state=Object.fromEntries(Object.entries(transferFields).map(([key,field])=>[key,field.value]))
 state.scroll=taskScroller.value?.scrollTop||0
 return JSON.parse(JSON.stringify(state))
}
defineExpose({captureDetachedState})
</script>
<template>
<div class="checklist workspace-page">
 <header class="workspace-header"><div><h1>日常清单</h1></div><slot/><ReadToolbar :windows="windows" v-model="windowKey" :busy="busy||windowLoading" @refresh="refreshReadControls" @read="read($event)" @all="read('all')"><template #current><button v-if="period!=='overview'" :disabled="busy||!role" @click="read('all',roleKey)">读取当前角色</button></template></ReadToolbar></header>

 <div class="bar"><div class="tabs workspace-view-switch"><button :class="{chosen:period==='overview'}" :aria-pressed="period==='overview'" @click="period='overview'">全部角色</button><button :class="{chosen:period==='daily'}" :aria-pressed="period==='daily'" @click="period='daily'">每日任务</button><button :class="{chosen:period==='weekly'}" :aria-pressed="period==='weekly'" @click="period='weekly'">每周任务</button></div><button class="group-manager-toggle" :aria-pressed="groupEditing" @click="groupEditing=!groupEditing">{{groupEditing?'收起分组管理':'分组管理'}}</button><span class="period-label">{{period==='weekly'?data.week:data.day}}{{period==='weekly'?' 起的一周':''}}</span></div>
 <TaskSettingSnapshots v-if="snapshotsOpen&&role" :source="role" :roles="data.roles" :snapshots="data.snapshots||[]" :groups="data.groups||[{id:'',name:'未分组'}]" @updated="data=$event" @close="snapshotsOpen=false"/>
 <p v-if="message" class="notice" role="status">{{message}}</p>
 <div v-if="readResults.length" class="read-feedback"><div class="read-feedback-summary"><span role="status">{{readSummary}}</span><button :aria-expanded="readDetails" @click="readDetails=!readDetails">{{readDetails?'收起详情':'查看详情'}}</button><button aria-label="关闭读取结果" @click="readResults=[]">×</button></div><div v-if="readDetails" class="read-feedback-details"><p class="read-feedback-hint">未加载的数据保留原记录。</p><div v-for="(result,index) in readResults" :key="index" class="read-result"><strong>{{result.title}}</strong><span>{{result.error||('获得 '+result.count+' 项有效状态'+(result.missing?' · '+result.missing+' 项未加载':''))}}</span><p v-if="result.warning">{{result.warning}}</p></div></div></div>
 <ChecklistGroups v-if="groupEditing" :busy="drag.saving.value" :roles="data.roles" :archived-roles="data.archived_roles||[]" :groups="data.groups||[{id:'',name:'未分组'}]" @action="groupAction" @close="groupEditing=false"/>
 <ChecklistOverview v-if="period==='overview'" :roles="data.roles" :groups="data.groups" :busy="busy" :group-action="groupAction" @open="openRole" @read="read('all',$event)"/>
 <div v-else class="layout"><aside class="role-nav"><div class="role-nav-head"><span>角色</span><small>{{data.roles.length}} 位</small></div><input class="role-search" aria-label="搜索清单角色" placeholder="搜索角色 / 区服" v-model="roleSearch"><div class="role-scroll" @click.capture="drag.click($event)" :aria-busy="drag.saving.value"><section v-for="g in roleGroups" :key="g.id" class="nav-role-group"><button v-if="g.showHeader" class="nav-group-toggle" @keydown="moveGroupKey($event,g.id)" :data-checklist-group="g.id" draggable="true" @dragstart="drag.startGroup($event,g.id)" @dragend="drag.clear" title="拖动分组标题调整顺序，或按 Alt + ↑ / ↓ 移动分组" :class="{'drag-group-target':drag.hoverGroup.value===g.id,'role-dragging':drag.groupDragged.value===g.id,'role-drop-before':drag.groupHovered.value===g.id&&!drag.groupAfter.value,'role-drop-after':drag.groupHovered.value===g.id&&drag.groupAfter.value}" @dragover="drag.overGroup($event,g.id)" @drop="drag.drop($event,g.id)" :aria-expanded="!!roleSearch||!g.collapsed" @click="groupAction({action:'toggle',id:g.id,collapsed:!g.collapsed})"><span>{{roleSearch||!g.collapsed?'▾':'▸'}} {{g.name}}</span><small>{{g.rows.length}}</small></button><div v-if="roleSearch||!g.collapsed"><button v-for="r in g.rows" :key="r.key" draggable="true" :data-checklist-role="r.key" :class="{selected:r.key===roleKey,'role-dragging':drag.dragged.value===r.key,'role-drop-before':drag.hovered.value===r.key&&!drag.after.value,'role-drop-after':drag.hovered.value===r.key&&drag.after.value}" @dragstart="drag.start($event,r.key)" @dragend="drag.clear" @dragover="drag.overRole($event,r.key)" @drop="drag.drop($event,g.id,r.key)" title="拖动排序，拖到分组标题可移动分组" @click="roleKey=r.key"><span><strong>{{r.name}}</strong><small>{{r.server||'区服待识别'}}</small></span><em>{{roleProgress(r)}}</em></button></div></section><p v-if="!visibleRoles.length" class="role-empty">{{data.roles.length?'没有匹配的角色':'检测运行窗口后，角色会显示在这里。'}}</p></div></aside>
 <section v-if="role" class="task-panel" :class="{'editing-preferences':settings}"><div class="heading"><div class="role-title"><h2>{{role.name}}</h2><span>{{role.server}}</span><button class="preferences-toggle" :aria-pressed="settings" @click="settings=!settings">{{settings?'完成设置':'任务设置'}}</button></div><div v-if="settings" class="setting-actions"><button @click="snapshotsOpen=true">任务快照</button><button :disabled="toggling" @click="toggleAll(true)">本类全开</button><button :disabled="toggling" @click="toggleAll(false)">本类全关</button></div><label v-else><input type="checkbox" :checked="filter==='pending'" @change="filter=$event.target.checked?'pending':'all'"> 只看未完成</label></div>
 <p v-if="settings" class="preference-note">仅设置当前角色。重要任务优先展示；不提醒的任务保留记录，不计入待办与完成率。待领取统一不催领。</p>
 <div class="completion"><span><b>{{done}}</b> / {{monitored.length}} 已完成</span><div class="progress-track" role="progressbar" aria-label="清单完成进度" :aria-valuenow="done" :aria-valuemin="0" :aria-valuemax="monitored.length||1"><i :style="{width:(monitored.length?done/monitored.length*100:0)+'%'}"></i></div><span v-for="s in summary" :key="s.label" :class="s.tone">{{s.count}} {{s.label}}</span></div>
 <div class="list-columns" aria-hidden="true"><span>任务</span><span>当前进度</span><span>{{settings?'重要程度 / 监控':'状态'}}</span></div>
 <div class="task-list" ref="taskScroller"><section v-for="group in groups" :key="group.name" class="task-group"><h3>{{group.name}}<span>{{group.items.length}} 项</span></h3><div v-for="t in group.items" :key="t.id" class="task-row" :class="[t.status,{disabled:!t.enabled}]" :data-task-id="t.id"><div class="task-name"><span class="state-mark" aria-hidden="true">{{isDone(t)?'✓':t.monitor?'◷':t.status==='claimable'?'!':''}}</span><strong>{{t.name}}</strong><small v-if="!settings&&t.priority==='important'" class="priority-tag important">重要</small><small v-if="!settings&&t.priority==='muted'" class="priority-tag">不提醒</small><small v-if="t.source==='manual'" class="manual-tag">手动</small></div><div class="task-detail" :title="sourceTip(t)"><div v-if="!(t.id==='d1'&&t.parts?.length)" :class="{'storage-progress-inline':t.storage?.remaining>0}"><span>{{t.detail.replace(/ · (?:货币充足，可直接换完|可直接换完，无需刷取)/g,'')}}</span><small v-if="t.storage?.remaining>0" class="stored-reward-note" title="上周储存奖励，本周内有效"> · 上周存余 {{t.storage.remaining}} 次</small></div><div v-if="t.parts?.length" class="prayer-inline"><span v-if="t.id==='d1'&&prayerName(t)" class="prayer-name">{{prayerName(t)}}</span><div class="prayer-parts"><span v-for="part in t.parts" :key="part.name" :title="part.detail"><b>{{part.name}}</b><span :class="part.status">{{typeof part.current==='number'&&typeof part.target==='number'?part.current+'/'+part.target:part.status==='todo'?'未发起':labels[part.status]}}</span></span></div></div><small v-if="t.lifetime" class="lifetime-note">累计福利，不按周重置</small></div><div class="row-status"><div v-if="settings" class="task-preferences"><select :aria-label="t.name+'重要程度'" :value="t.priority||'normal'" @change="change(t,{priority:$event.target.value})"><option value="important">重要</option><option value="normal">普通</option><option value="muted">不提醒</option></select><input type="checkbox" :aria-label="'监控 '+t.name" :checked="t.enabled" @change="change(t,{enabled:$event.target.checked})"></div><span v-else-if="t.monitor||t.available===false" class="status-label" :title="sourceTip(t)">{{labels[t.status]}}</span><select v-else class="status-select" :aria-label="'修改 '+t.name+'状态'" :title="sourceTip(t)+' · 可手动修改，下次检测以游戏数据为准'" :value="t.status" @change="change(t,{status:$event.target.value})"><option v-for="key in manualStates" :key="key" :value="key">{{t.id==='d1'&&key==='active'?'祈愿中':labels[key]}}</option></select></div></div></section></div>
 <p v-if="!groups.length" class="empty">{{settings?'本类暂无任务':tasks.length?'当前筛选下没有任务':'本类监控已全部关闭，可进入监控设置重新开启。'}}</p>
 </section><section v-else class="no-role">读取游戏窗口，开始查看角色清单。</section></div>
 <footer v-if="period!=='overview'">关闭监控或设为不提醒的任务不计入完成率，待领取不催领；寄养与结界卡单独计时。日期按北京时间切换；读取失败保留上次记录，缺少有效数据标为未知。</footer>
</div>
</template>
<style scoped>
.checklist{height:100%;overflow:auto;padding:24px;background:#f6f2e9;color:#3b413b;box-sizing:border-box}header,.header-actions,.bar,.tabs,.single-read,.heading,.role-title,.completion,.setting-actions{display:flex;align-items:center;gap:10px}header{justify-content:space-between;flex-wrap:wrap;margin-bottom:23px}h1{font-size:25px;margin:0 0 7px}h2{font-size:19px;margin:0}p{margin:0;color:#897c69;font-size:12px}button,select,input.role-search{font:inherit;color:inherit;border:1px solid #dfd3bf;border-radius:6px;background:#fffcf6;padding:9px 12px;font-size:13px;box-sizing:border-box}button{cursor:pointer}button:disabled{opacity:.5;cursor:wait}.primary{background:#456052;border-color:#456052;color:#fff}.single-read{flex-wrap:wrap;margin-bottom:16px;padding:12px;background:#fffcf6;border:1px solid #e5dac8;border-radius:8px}.single-read select{flex:1;min-width:190px;max-width:100%}.bar{border-bottom:1px solid #dfd6c6;margin-bottom:22px;padding:0 0 12px;flex-wrap:wrap}.tabs{gap:4px}.tabs button{border-color:transparent;background:transparent}.tabs .chosen{background:#e4ebdf;color:#3c5946;font-weight:600;border-color:#d3dfcc}.period-label{font-size:12px;color:#938674;margin-left:auto}.settings-toggle{margin-left:14px}.layout{display:grid;grid-template-columns:195px minmax(0,1fr);gap:24px;align-items:start}.role-nav{position:sticky;top:0;min-width:0}.role-nav-head{display:flex;justify-content:space-between;color:#8e806c;font-size:12px;padding:0 8px 12px}.role-nav-head small{font-size:11px}.role-search{width:100%;background:transparent!important;margin-bottom:12px}.role-scroll{max-height:calc(100vh - 330px);min-height:150px;overflow:auto;padding-right:5px}.role-scroll button{width:100%;display:flex;align-items:center;gap:6px;justify-content:space-between;padding:11px 10px;text-align:left;border-color:transparent;background:transparent;margin-bottom:3px}.role-scroll button>span{min-width:0}.role-scroll strong{font-size:13px;font-weight:500;display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.role-scroll small{display:block;font-size:11px;color:#a18c70;margin-top:5px}.role-scroll em{font-size:11px;color:#8a9589;font-style:normal;white-space:nowrap}.role-scroll .selected{background:#e9e1d1;border-color:#e1d3bc;box-shadow:inset 3px 0 #5b6e5c}.role-empty{padding:15px 8px;line-height:1.8}.task-panel{min-width:0;background:#fffcf6;border:1px solid #e4dac9;border-radius:9px;overflow:hidden}.heading{justify-content:space-between;padding:20px 20px 12px;flex-wrap:wrap}.role-title span{font-size:12px;color:#9b8970}.completion{padding:0 20px 19px;font-size:12px;flex-wrap:wrap;color:#8e826f}.completion b{font-size:18px;color:#456052;font-weight:600}.progress-track{height:4px;width:100px;background:#e8e4d8;border-radius:4px;overflow:hidden}.progress-track i{height:100%;display:block;background:#8ca080}.completion .pending{color:#a17e4d}.completion .muted{color:#9b907f}.list-columns,.task-row{display:grid;grid-template-columns:minmax(185px,1fr) minmax(230px,1.65fr) 100px;column-gap:16px;padding:0 20px}.list-columns{background:#f1ecdf;border-block:1px solid #e8dfd0;padding-block:11px;color:#97856d;font-size:11px}.list-columns>span:nth-child(3){text-align:right}.task-group h3{font-size:11px;letter-spacing:.5px;font-weight:500;color:#9c886c;padding:17px 20px 8px;margin:0;display:flex;align-items:center;gap:9px}.task-group h3 span{color:#b4a58f;font-size:10px;letter-spacing:0}.task-row{min-height:53px;align-items:center;border-bottom:1px solid #eee7da}.task-group:last-child .task-row:last-child{border-bottom:none}.task-row:hover{background:#f8f5ec}.task-name{display:flex;align-items:center;gap:10px;min-width:0;padding-block:14px}.task-name strong{font-size:13px;font-weight:500;line-height:1.6}.state-mark{flex-shrink:0;width:16px;height:16px;border:1px solid #d8cdb9;border-radius:50%;font-size:10px;display:grid;place-items:center;color:#9d8b6e;box-sizing:border-box}.done .state-mark{background:#e6eddf;border-color:#c8d6bd;color:#6d875d}.done .task-name strong{color:#818b7a}.claimable .state-mark,.home .state-mark,.card_expired .state-mark{border-color:#d1b182;color:#ad7a35}.task-detail{font-size:12px;line-height:1.8;padding-block:12px;overflow-wrap:anywhere;color:#7d7566}.done .task-detail{color:#969b8b}.unknown .task-detail{color:#a29786}.row-status{text-align:right}.status-label{font-size:11px;white-space:nowrap;color:#9b8060}.done .status-label{color:#789168}.unknown .status-label{color:#ac9e88}.claimable .status-label,.home .status-label,.card_expired .status-label{color:#b27e36}.fostering .status-label,.card_running .status-label,.active .status-label{color:#587563}.manual-tag{font-size:10px;color:#9e8a6d;white-space:nowrap}.lifetime-note{font-size:10px;color:#a69881}.prayer-parts{display:flex;gap:4px 15px;flex-wrap:wrap;font-size:11px}.prayer-parts>span{display:inline-flex;gap:6px}.prayer-parts b{font-weight:400;color:#a18f76}.prayer-parts .done{color:#789168}.disabled{opacity:.45}.setting-actions button{font-size:12px;padding:6px 10px}.empty,.no-role{padding:45px 20px;text-align:center;color:#9e907a;font-size:13px}.notice{background:#eee4cf;padding:12px;border-radius:7px;margin-bottom:16px;line-height:1.8}.no-role{border:1px dashed #dfd3bf;border-radius:9px}footer{font-size:11px;color:#a08e75;margin-top:18px;line-height:1.8}label{font-size:12px;white-space:nowrap}input{accent-color:#456052}.row-status input{width:15px;height:15px}
.task-row{min-height:43px}.task-name{padding-block:10px}.task-detail{padding-block:8px}.task-group h3{padding-top:13px;padding-bottom:6px}.done .task-name strong{color:#75816e}.done .task-detail{color:#858d7c}
@media(max-width:1150px){.layout{grid-template-columns:160px minmax(0,1fr);gap:15px}.list-columns,.task-row{grid-template-columns:minmax(165px,1fr) minmax(180px,1.3fr) 100px;gap:10px;padding-inline:15px}.heading{padding-inline:15px}.completion{padding-inline:15px}.task-group h3{padding-inline:15px}.checklist{padding:18px}}
@media(max-width:850px){.layout{grid-template-columns:135px minmax(0,1fr);gap:10px}.list-columns{display:none}.task-row{grid-template-columns:minmax(0,1fr) 100px;min-height:65px}.task-name{grid-column:1;grid-row:1;padding-bottom:0}.task-detail{grid-column:1;grid-row:2;padding:2px 0 12px 26px}.row-status{grid-column:2;grid-row:1/3}.header-actions{flex-wrap:wrap}.completion{gap:8px}.progress-track{width:70px}.settings-toggle{margin-left:0}.period-label{margin-left:0}}
.status-select{appearance:none;-webkit-appearance:none;font-size:11px;padding:5px 0;width:76px;background:transparent;border:0;border-radius:0;color:#9b8060;text-align:right;text-align-last:right;cursor:pointer}.status-select:hover{background:transparent;text-decoration:underline;text-underline-offset:3px}.status-select:focus-visible{outline:1px solid #baa98d;outline-offset:3px;background:transparent}.done .status-select{color:#789168}.unknown .status-select{color:#9f927f}.active .status-select{color:#587563}.prayer-name{font-size:12px;color:#746d5d}
.prayer-inline{display:flex;align-items:baseline;gap:12px;white-space:nowrap}.prayer-inline .prayer-parts{flex-wrap:nowrap;gap:12px}.prayer-inline .prayer-name{flex-shrink:0}.prayer-inline .prayer-parts>span{gap:5px}
.cooldown .status-label{color:#a17e4d}.ready .status-label{color:#587563}.occupied .status-label,.inactive .status-label{color:#9b907f}
.target_met .status-label{color:#587563}.progressing .status-label{color:#9b8060}
.priority-tag{font-size:10px;color:#ac9e88;white-space:nowrap}.priority-tag.important{color:#6b805c}.task-preferences{display:flex;align-items:center;justify-content:flex-end;gap:12px}.task-preferences select{font-size:11px;padding:5px 7px;width:84px;min-height:30px;background:#fffcf6;border:1px solid #dfd3bf;border-radius:5px;color:#7d7566}.editing-preferences .list-columns,.editing-preferences .task-row{grid-template-columns:minmax(185px,1fr) minmax(180px,1.65fr) 140px}.preference-note{padding:0 20px 16px;font-size:11px;color:#998a74;line-height:1.8}@media(max-width:850px){.editing-preferences .task-row{grid-template-columns:minmax(0,1fr) 140px}.editing-preferences .list-columns{display:none}}
.preferences-toggle{font-size:11px;padding:5px 9px;min-height:28px;margin-left:6px;background:transparent;color:#897c69}.preferences-toggle[aria-pressed=true]{background:#e4ebdf;border-color:#cbd9c3;color:#456052}.role-title{flex-wrap:wrap}
.group-manager-toggle{font-size:12px;background:transparent;padding:6px 10px}.role-scroll .nav-group-toggle{margin:7px 0 5px;padding:7px 8px;background:#ece7da;border-radius:5px;font-size:11px;color:#897c69;border:0}.role-scroll .nav-group-toggle>span{overflow-wrap:anywhere}.role-scroll .nav-group-toggle small{margin:0;flex:none}.nav-role-group{margin-bottom:7px}
.unavailable .status-label,.unavailable .task-detail,.unavailable .task-name strong{color:#ab9e89}
.storage-progress-inline{display:flex;align-items:baseline;min-width:0;white-space:nowrap}.storage-progress-inline>span{min-width:0;overflow:hidden;text-overflow:ellipsis}.stored-reward-note{flex:none;display:inline;font-size:11px;color:#a17e4d;line-height:1.8;white-space:nowrap}
/* Fixed workspace chrome; each column owns its scroll. */
.checklist{display:flex;flex-direction:column;min-height:0;overflow:hidden}.checklist>.workspace-header,.checklist>.bar,.checklist>footer{flex:none}.checklist>.notice{flex:none;max-height:80px;overflow:auto}.checklist>.group-editor{flex:none;max-height:45%;overflow:auto}.checklist>.layout{flex:1;min-height:0;align-items:stretch;overflow:hidden}.role-nav{position:static;display:flex;flex-direction:column;min-height:0;overflow:hidden}.role-nav-head,.role-search{flex:none}.role-scroll{flex:1;min-height:0;max-height:none;overflow:auto;overscroll-behavior:contain}.task-panel{display:flex;flex-direction:column;min-height:0;overflow:hidden}.task-panel>.heading,.task-panel>.completion,.task-panel>.list-columns,.task-panel>.preference-note{flex:none}.task-list{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain}.checklist>footer{margin-top:12px}.empty{flex:none}

.window-picker{position:relative;font-size:13px}.window-picker>summary{cursor:pointer;list-style:none;border:1px solid #dfd3bf;border-radius:6px;background:#fffcf6;padding:9px 12px}.window-picker>summary::-webkit-details-marker{display:none}.window-picker[open]>summary{border-color:#91a18c;color:#456052}.window-picker-panel{position:absolute;right:0;top:calc(100% + 8px);z-index:20;width:340px;max-width:calc(100vw - 70px);padding:16px;border:1px solid #dfd3bf;border-radius:8px;background:#fffcf6;box-shadow:0 8px 28px #463d3026;box-sizing:border-box;display:grid;gap:10px}.window-picker-panel label{font-size:12px;color:#897c69}.window-picker-panel select{width:100%;min-width:0}.window-picker-actions{display:flex;justify-content:flex-end;gap:8px}.read-feedback{flex:none;margin-bottom:14px;border-bottom:1px solid #e5dac8;font-size:12px;color:#897c69}.read-feedback-summary{display:flex;align-items:center;gap:12px;min-height:36px}.read-feedback-summary>span{flex:1}.read-feedback-summary button{border:0;background:transparent;padding:5px;color:#687c66;font-size:12px}.read-feedback-details{max-height:180px;overflow:auto;padding:5px 12px 12px;background:#fffcf6}.read-feedback-hint{margin-bottom:8px}.read-result{display:flex;gap:8px 16px;flex-wrap:wrap;padding:8px 0;border-top:1px solid #eee7da;line-height:1.7}.read-result strong{font-weight:500;color:#5e675c}.read-result p{width:100%;overflow-wrap:anywhere}
.freshness-label{display:block;font-size:10px;line-height:1.6;color:#a49783}.freshness-label.fresh{color:#7b8e73}.freshness-label.failed,.freshness-label.retained{color:#aa885d}
.nav-group-toggle[draggable=true]{cursor:grab}.role-dragging{opacity:.4}.role-drop-before{box-shadow:inset 0 2px #6d8668!important}.role-drop-after{box-shadow:inset 0 -2px #6d8668!important}.drag-group-target{background:#dce6d4!important;outline:1px dashed #829776}.role-scroll [draggable=true]{cursor:grab}.role-scroll [draggable=true]:active{cursor:grabbing}
</style>
