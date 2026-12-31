<script setup>
import {computed,nextTick,onMounted,onUnmounted,ref,watch} from 'vue';

const props=defineProps({roles:{type:Array,default:()=>[]},states:{type:Object,default:()=>({})},
 mode:{type:String,default:'manage',validator:value=>['manage','workspace'].includes(value)},active:{type:Boolean,default:true}});
const emit=defineEmits(['status','open-workspace','open-manager']);
const PLUGIN_ID='daily_assistant';
const fallback={id:PLUGIN_ID,name:'日常助手',description:'在已启动的游戏窗口中执行日常任务，查看进度和运行日志。',version:'',installed:false,enabled:false,available:false,phase:'idle',message:''};
const tasks=[
 {id:'daily_claim',label:'领取庭院事务'}, {id:'mail_claim',label:'领取邮件'},
 {id:'gift_claim',label:'每日礼包'}, {id:'team_stamina',label:'同心队一键预存'},
 {id:'check',label:'检测地域鬼王次数'}, {id:'auto',label:'地域鬼王自动挑战'},
 {id:'finish',label:'战斗结算收尾'}, {id:'kirin',label:'麒麟挑战'},
 {id:'realm_4',label:'个人突破 · 退四打九'}, {id:'realm_2',label:'个人突破 · 退二打九'},
 {id:'realm_all',label:'个人突破 · 全打'},
 {id:'guild_raid',label:'阴阳寮突破 · 跳过战败'},
 {id:'six',label:'六道之门 · 茨木速刷'},
 {id:'pact',label:'组队契灵 · 双窗口'},
 {id:'snapshot',label:'截图并识别'},
];
const phaseNames={idle:'等待操作',ready:'就绪',installed:'已安装',enabled:'已启用',disabled:'已停用',
 installing:'正在安装',starting:'正在准备',running:'正在执行',stopping:'正在停止',stopped:'已停止',
 finished:'已完成',completed:'已完成',success:'已完成',failed:'执行失败',error:'出现错误'};
const pageNames={home:'庭院',home_menu:'庭院展开菜单',daily:'庭院事务页',daily_signin:'签到签文页',
 reward:'领取奖励弹窗',battle_rewards:'掉落奖励页',battle_result:'胜利结算页',battle_running:'战斗中',
 team_ready:'阵容准备页',mail_system:'系统邮件页',mail_special:'特别邮件页',mail_rewards:'邮件奖励弹窗',
 mail_claim_confirm:'邮件领取确认框',shop:'商店',shop_street:'商店街',gift_house:'礼包屋',
 gift_house_daily:'日常礼包页',gift_detail:'礼包详情',gift_rewards:'礼包奖励弹窗',catalog:'图鉴',
 ghost:'鬼王地图',ghost_filter:'鬼王热门榜',ghost_battle:'鬼王挑战准备页',team_lobby:'组队大厅',
 peer_team:'同心队成员页',peer_storage:'同心队预存页',peer_store_confirm:'一键预存确认框',
 kirin_lobby:'麒麟狩猎战页',kirin_ready:'麒麟阵容准备页',kirin_running:'麒麟战斗中',kirin_result:'麒麟结算页'};
const items=ref([]),task=ref({active:false}),logs=ref([]),cursor=ref(0),runtimeEvents=ref([]);
const connected=ref(false),loading=ref(true),working=ref(''),error=ref('');
const roleId=ref(''),action=ref('daily_claim'),autoScroll=ref(true),logPanel=ref(null);
let mounted=false,timer=null,statusInFlight=null,revision=0,errorSource='';
const plugin=computed(()=>items.value.find(item=>item.id===PLUGIN_ID)||fallback);
const installing=computed(()=>working.value==='install'||working.value==='import_package'||plugin.value.phase==='installing');
const controlsBusy=computed(()=>!!working.value||installing.value);
const workspaceVisible=computed(()=>plugin.value.installed&&plugin.value.enabled);
const isWorkspace=computed(()=>props.mode==='workspace');
const selectedRole=computed(()=>props.roles.find(role=>role.id===roleId.value));
const selectedRunning=computed(()=>!!selectedRole.value&&!!props.states[roleId.value]?.running);
const memberId=ref(''),pactRounds=ref(1)
const availableMembers=computed(()=>props.roles.filter(r=>r.id!==roleId.value&&props.states[r.id]?.running))
const validPair=computed(()=>action.value!=='pact'||availableMembers.value.some(r=>r.id===memberId.value))
const canStart=computed(()=>props.active&&isWorkspace.value&&connected.value&&workspaceVisible.value&&!controlsBusy.value&&!task.value.active&&selectedRunning.value&&validPair.value&&tasks.some(item=>item.id===action.value));
const pluginStatus=computed(()=>installing.value?'正在安装':!plugin.value.installed?'未安装':!plugin.value.enabled?'已停用':task.value.active?'运行中':'已启用');
const taskStatus=computed(()=>phaseNames[task.value.phase]||(task.value.active?'正在执行':'等待操作'));
const execution=computed(()=>{const value=task.value.execution;return value&&value.version===1&&value.available===true?value:null});
const currentPage=computed(()=>execution.value?pageLabel(execution.value.actual_page,execution.value.page_label):pageLabel(task.value.page,'','等待页面识别'));
const currentSkin=computed(()=>chineseLabel(execution.value?.skin,'未提供皮肤信息'));
const executionStage=computed(()=>({planned:'计划已就绪',running:'正在执行步骤',waiting:'等待页面',action:'正在操作',phase:'正在处理当前阶段',error:'执行出错',success:'当前阶段完成',stopping:'正在停止',stopped:'已停止'})[execution.value?.stage]||'等待状态更新');
const executionSteps=computed(()=>Array.isArray(execution.value?.steps)?execution.value.steps.filter(step=>step&&typeof step==='object').slice(0,100):[]);
const waitingLabels=computed(()=>Array.isArray(execution.value?.waiting_for)?execution.value.waiting_for.slice(0,20).map(target=>pageLabel(target?.page,target?.label,'目标页面')).join('、'):'');
const executionMessage=computed(()=>{const value=execution.value;if(!value)return '';return value.message===`当前页面：${value.page_label}`?`当前页面：${currentPage.value}`:plainText(value.message)});
const currentRole=computed(()=>props.roles.find(role=>role.id===task.value.role_id));
const currentAction=computed(()=>tasks.find(item=>item.id===task.value.action)?.label||'任务');
const startHint=computed(()=>task.value.active?'本次任务正在执行，请先停止或等待完成。':!roleId.value?'选择一个已启动的角色，再开始任务。':!selectedRunning.value?'所选角色尚未运行，请先在启动器中启动该角色。':'使用当前游戏账号执行所选任务，次数与阵容沿用各任务设置。');
function api(){return typeof window!=='undefined'&&typeof window.pywebview?.api?.plugins==='function'?window.pywebview.api:null}
function roleLabel(role){if(!role)return '角色已不在列表中';return [role.display_name||role.nickname||role.name||'未命名角色',role.display_server||role.server].filter(Boolean).join(' · ')}
function levelLabel(level){return ({info:'信息',warning:'提示',warn:'提示',error:'错误',critical:'错误',debug:'调试',success:'完成'})[String(level||'').toLowerCase()]||level||'信息'}
function logClass(level){const value=String(level||'').toLowerCase();return ['error','critical','错误'].includes(value)?'log-error':['warning','warn','提示'].includes(value)?'log-warning':''}
function startedAt(value){if(!value)return '';const numeric=Number(value),stamp=Number.isFinite(numeric)?(numeric<1e12?numeric*1000:numeric):value;const date=new Date(stamp);return Number.isNaN(date.getTime())?'':date.toLocaleTimeString('zh-CN',{hour12:false})}
function plainText(value,fallback=''){return typeof value==='string'&&value.trim()?value.slice(0,1600):fallback}
function chineseLabel(value,fallback){const label=plainText(value);return /[\u4e00-\u9fff]/.test(label)?label:fallback}
function pageLabel(page,label,fallback='未识别页面'){return chineseLabel(label,pageNames[page]||chineseLabel(page,fallback))}
function stepState(step){return ['running','success','skipped','failed'].includes(step.status)?step.status:'pending'}
function stepStatus(step){const status=stepState(step);if(status==='pending'&&!task.value.active&&['success','error','failed','stopped'].includes(task.value.phase))return '未执行';return ({running:'执行中',success:'成功',skipped:'已跳过',failed:'失败',pending:'待执行'})[status]}
function eventLabel(event){return ({plan:'更新计划',step:'步骤进展',page:'页面识别',wait:'等待页面',action:'执行操作',phase:'处理阶段',error:'执行出错',finish:'阶段结束'})[event]||'状态更新'}
function eventTransition(event){return event.event==='page'?`${pageLabel(event.from_page,'','未识别页面')} → ${pageLabel(event.to_page,'','未识别页面')}`:''}
function eventMessage(event){return event.event==='page'?`当前页面：${pageLabel(event.to_page,event.label)}`:plainText(event.message,chineseLabel(event.label,'状态已更新'))}
function runtimeTime(value){return typeof value==='string'&&/^\d{2}:\d{2}(:\d{2})?$/.test(value)?value:startedAt(value)}
function applyStatus(data){
 if(!data||typeof data!=='object')return;
 if(Array.isArray(data.items))items.value=data.items;
 if(data.task&&typeof data.task==='object')task.value=data.task;
 if(Array.isArray(data.runtime_events))runtimeEvents.value=data.runtime_events.filter(event=>event&&typeof event==='object').slice(-200);
 else if(data.task&&typeof data.task==='object')runtimeEvents.value=[];
 const receivedCursor=Number(data.cursor);
 if(data.cursor!==undefined&&Number.isFinite(receivedCursor)&&receivedCursor>=0&&receivedCursor<cursor.value){logs.value=[];cursor.value=0}
 const incoming=Array.isArray(data.logs)?data.logs:[];
 const fresh=incoming.filter(entry=>Number(entry.seq)>cursor.value);
 if(fresh.length){
  const seen=new Set(logs.value.map(entry=>Number(entry.seq)));
  logs.value=[...logs.value,...fresh.filter(entry=>{const seq=Number(entry.seq);if(seen.has(seq))return false;seen.add(seq);return true})].slice(-500);
  if(autoScroll.value)nextTick(()=>{if(mounted&&props.active&&logPanel.value)logPanel.value.scrollTop=logPanel.value.scrollHeight});
 }
 cursor.value=Math.max(cursor.value,Number(data.cursor)||0,...incoming.map(entry=>Number(entry.seq)||0));
 emit('status',data);
}
async function refreshStatus(){
 if(!mounted||!props.active)return;
 const bridge=api();connected.value=!!bridge;
 if(!bridge){loading.value=false;return}
 if(statusInFlight)return statusInFlight;
 const version=revision;
 const request=Promise.resolve().then(()=>bridge.plugins('status',{after:cursor.value}));
 statusInFlight=request;
 try{
  const response=await request;
  if(!mounted||!props.active||version!==revision)return;
  if(!response?.ok)throw Error(response?.error||'插件状态读取失败');
  applyStatus(response.data);
  if(errorSource==='status'){error.value='';errorSource=''}
 }catch(reason){if(mounted&&props.active&&version===revision){error.value=reason.message||'插件状态读取失败，请重试。';errorSource='status'}}
 finally{if(mounted&&props.active&&version===revision)loading.value=false;if(statusInFlight===request)statusInFlight=null}
}
async function perform(operation,payload={id:PLUGIN_ID}){
 if(!mounted||!props.active||controlsBusy.value)return false;
 const bridge=api();
 if(!bridge){connected.value=false;error.value='请在启动器内打开插件页面。';errorSource='operation';return false}
 working.value=operation;error.value='';errorSource='';const version=++revision;
 try{
  const response=await bridge.plugins(operation,payload);
  if(!mounted||!props.active||version!==revision)return false;
  if(!response?.ok)throw Error(response?.error||'插件操作未完成');
  if(response.cancelled||response.data?.cancelled)return false;
  return true;
 }catch(reason){if(mounted&&props.active&&version===revision){error.value=reason.message||'插件操作未完成，请重试。';errorSource='operation'}return false}
 finally{
  if(mounted){working.value='';await refreshStatus()}
 }
}
const sixRounds=ref(1)
const sixMarkMobs=ref(false)
function startTask(){
 if(!canStart.value)return
 const options=action.value==='six'?{six_rounds:sixRounds.value,six_mark_mobs:sixMarkMobs.value}:{}
 if(action.value==='pact')Object.assign(options,{member_id:memberId.value,pact_rounds:pactRounds.value})
 return perform('start',{id:PLUGIN_ID,role_id:roleId.value,action:action.value,...options})
}
function stopTask(){if(!props.active||!isWorkspace.value||!task.value.active||controlsBusy.value)return;return perform('stop',{id:PLUGIN_ID})}
watch(()=>props.roles.map(role=>role.id),ids=>{if(roleId.value&&!ids.includes(roleId.value))roleId.value=''});
function syncActivity(){
 revision++;clearInterval(timer);timer=null;statusInFlight=null;
 if(!mounted||!props.active)return;
 refreshStatus();
 timer=setInterval(()=>{if(mounted&&props.active&&api())refreshStatus()},1000);
}
watch(()=>props.active,syncActivity,{flush:'sync'});
function bridgeReady(){if(mounted&&props.active)refreshStatus()}
onMounted(()=>{mounted=true;syncActivity();window.addEventListener('pywebviewready',bridgeReady)});
onUnmounted(()=>{mounted=false;revision++;clearInterval(timer);timer=null;statusInFlight=null;window.removeEventListener('pywebviewready',bridgeReady)});
</script>

<template>
 <div class="plugin-center" :class="{'workspace-mode':isWorkspace}">
  <p v-if="!isWorkspace" class="hint plugin-intro">按需安装插件。安装并启用后，从「小工具」进入日常助手。</p>
  <p v-if="!connected&&!loading" class="hint" role="status">等待连接启动器，连接后即可{{isWorkspace?'使用日常助手':'管理本地插件'}}。</p>
  <div v-if="error" class="plugin-feedback" role="alert"><span>{{error}}</span><button type="button" :disabled="loading||!!working" @click="refreshStatus">重试</button></div>
  <section v-if="!isWorkspace" class="card plugin-card" aria-label="日常助手插件">
   <div class="plugin-heading">
    <span class="plugin-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="5" width="16" height="16" rx="3"/><path d="M8 3v4m8-4v4M4 10h16m-11 5 2 2 4-4"/></svg></span>
    <div class="plugin-title"><h3>{{plugin.name}} <small v-if="plugin.version">{{plugin.version}}</small></h3><p>{{plugin.description||fallback.description}}</p></div>
    <span class="plugin-badge" :class="{live:plugin.installed&&plugin.enabled&&!installing}">{{pluginStatus}}</span>
   </div>
   <p v-if="plugin.message" class="plugin-message" :class="{error:plugin.phase==='error'}" role="status">{{plugin.message}}</p>
   <div class="plugin-card-footer">
    <p class="hint">{{installing?'正在准备插件，请稍候…':!plugin.installed?'可导入兼容 API 1 的签名包，安装后手动开始任务。':'可导入兼容包升级或回退。保留历史版本和本地日志。'}}</p>
    <div class="plugin-actions">
     <button v-if="!plugin.installed" type="button" class="primary" :disabled="!connected||!plugin.available||controlsBusy||loading" @click="perform('install')">{{working==='install'?'正在安装…':'安装'}}</button>
     <button v-else type="button" :class="{'danger-outline':plugin.enabled,primary:!plugin.enabled}" :disabled="!connected||controlsBusy||task.active" @click="perform(plugin.enabled?'disable':'enable')">{{working==='enable'?'正在启用…':working==='disable'?'正在停用…':plugin.enabled?'停用':'启用'}}</button>
     <button type="button" :disabled="!connected||controlsBusy||task.active||loading" @click="perform('import_package')">{{working==='import_package'?'正在导入…':'导入安装包'}}</button>
     <button v-if="workspaceVisible" type="button" class="primary" :disabled="!connected||controlsBusy||!active" @click="emit('open-workspace')">打开日常助手</button>
    </div>
   </div>
  </section>

  <section v-if="isWorkspace&&workspaceVisible" class="card plugin-workspace" aria-label="日常助手任务工作区">
   <div class="workspace-heading"><div><h3>任务工作区</h3><p class="hint">任务运行前会将游戏物理客户区校准为 960 × 540。</p></div><span class="plugin-badge" :class="{live:task.active,failed:['error','failed'].includes(task.phase)}">{{taskStatus}}</span></div>
   <div class="task-controls">
    <div class="running-roles"><span>执行角色</span><div><button v-for="role in roles.filter(r=>states[r.id]?.running)" :key="role.id" :aria-pressed="roleId===role.id" :disabled="task.active||controlsBusy" @click="roleId=role.id">{{roleLabel(role)}}</button><small v-if="!roles.some(r=>states[r.id]?.running)">暂无已运行角色</small></div></div>
    <label for="plugin-task">任务<select id="plugin-task" v-model="action" :disabled="task.active||controlsBusy"><option v-for="item in tasks" :key="item.id" :value="item.id">{{item.label}}</option></select></label>
    <div class="task-actions"><button type="button" class="primary" :disabled="!canStart" @click="startTask">{{working==='start'?'正在开始…':'开始任务'}}</button><button type="button" class="danger-outline" :disabled="!connected||!task.active||controlsBusy||task.phase==='stopping'" @click="stopTask">{{working==='stop'||task.phase==='stopping'?'正在停止…':'停止'}}</button></div>
   </div>
   <div v-if="action==='pact'" class="task-hint">
    <div class="running-roles"><span>队员</span><div>
     <button v-for="role in availableMembers" :key="role.id" type="button" :aria-pressed="memberId===role.id" :disabled="task.active||controlsBusy" @click="memberId=role.id">{{roleLabel(role)}}</button>
     <small v-if="!availableMembers.length">请再启动一个队员窗口</small>
    </div></div>
    <label>最多 <select v-model.number="pactRounds" :disabled="task.active||controlsBusy"><option v-for="n in 99" :key="n" :value="n">{{n}} 场</option></select></label>
    上方执行角色为队长，请打开选好的契灵结契页。队员在庭院或契灵之境等待。失败放弃，不再次结契。
   </div>
   <div v-if="action==='six'" class="hint task-hint">
    <label>净佛刹轮数 <select v-model.number="sixRounds" :disabled="task.active||controlsBusy"><option v-for="n in 100" :key="n" :value="n">{{n}} 轮</option></select></label>
    <label><input type="checkbox" v-model="sixMarkMobs" :disabled="task.active||controlsBusy"> 标记小怪</label>
    沿用保存阵容，续局计入轮数。新开每轮 60 体力，有万相赐福就使用。
   </div>
   <p class="hint task-hint">{{startHint}} 插件不会自动启动角色。</p>
   <div v-if="task.role_id" class="task-summary" aria-live="polite"><span><strong>{{roleLabel(currentRole)}}</strong> · {{currentAction}}</span><span>{{currentPage}}</span><time v-if="startedAt(task.started_at)">开始于 {{startedAt(task.started_at)}}</time></div>
   <div class="runtime-layout">
    <section class="runtime-panel" aria-label="任务执行状态">
     <div class="runtime-heading"><h3>执行状态</h3><span v-if="execution" class="runtime-stage" :class="{'runtime-error-text':execution.stage==='error'}">{{executionStage}}</span></div>
     <p v-if="!execution" class="hint runtime-unavailable">暂未提供步骤状态</p>
     <template v-else>
      <dl class="runtime-facts">
       <div><dt>实际页面</dt><dd class="runtime-page">{{currentPage}}</dd></div>
       <div><dt>当前皮肤</dt><dd>{{currentSkin}}</dd></div>
       <div v-if="execution.task"><dt>当前流程</dt><dd>{{chineseLabel(execution.task,'当前任务')}}</dd></div>
       <div v-if="waitingLabels"><dt>等待目标</dt><dd class="runtime-wait">{{waitingLabels}}</dd></div>
       <div v-if="execution.last_action"><dt>最后动作</dt><dd>{{plainText(execution.last_action)}}</dd></div>
      </dl>
      <ol v-if="executionSteps.length" class="runtime-steps" aria-label="任务步骤">
       <li v-for="step in executionSteps" :key="step.index" class="runtime-step" :class="['step-'+stepState(step),{'is-current':step.index===execution.current_step}]" :aria-current="step.index===execution.current_step?'step':undefined">
        <span class="step-number">{{step.index}}</span><span class="step-label">{{chineseLabel(step.label,'步骤 '+step.index)}}</span><span class="step-status">{{stepStatus(step)}}</span>
       </li>
      </ol>
      <p v-else class="hint runtime-no-plan">当前阶段未提供步骤清单</p>
      <p v-if="executionMessage" class="runtime-message">{{executionMessage}}</p>
      <div v-if="execution.last_error" class="runtime-error" role="alert"><strong>错误原因</strong><p>{{plainText(execution.last_error)}}</p></div>
     </template>
     <details v-if="execution||runtimeEvents.length" class="runtime-history">
      <summary>状态转移记录 <span>{{runtimeEvents.length}} 条</span></summary>
      <ol v-if="runtimeEvents.length" class="runtime-events" aria-label="状态转移记录">
       <li v-for="event in runtimeEvents" :key="event.seq" :class="{'runtime-error-text':event.event==='error'}">
        <div class="runtime-event-meta"><time :title="plainText(event.time)">{{runtimeTime(event.time)}}</time><span>{{eventLabel(event.event)}}</span></div>
        <p v-if="eventTransition(event)" class="runtime-transition">{{eventTransition(event)}}</p>
        <p>{{eventMessage(event)}}</p>
       </li>
      </ol>
      <p v-else class="hint runtime-history-empty">等待状态记录…</p>
     </details>
    </section>
    <div class="runtime-logs">
     <div class="log-heading"><h3>运行日志</h3><label><input v-model="autoScroll" type="checkbox">自动滚动</label></div>
     <div ref="logPanel" class="plugin-logs" role="log" aria-label="插件运行日志" aria-live="polite" aria-relevant="additions">
      <p v-if="!logs.length" class="logs-empty">{{task.active?'正在等待任务日志…':'开始任务后，进度和调试信息会显示在这里。'}}</p>
      <div v-for="entry in logs" :key="entry.seq" class="plugin-log-row" :class="logClass(entry.level)"><time>{{entry.time}}</time><span class="log-level">{{levelLabel(entry.level)}}</span><span class="log-text">{{entry.text}}</span></div>
     </div>
     <p class="hint log-note">此处显示最近 500 条日志。切换页面不会停止正在执行的任务。</p>
    </div>
   </div>
  </section>
  <section v-else-if="isWorkspace" class="card plugin-unavailable" aria-label="日常助手暂不可用"><h3>{{loading?'正在读取插件状态':!plugin.installed?'日常助手尚未安装':'日常助手已停用'}}</h3><p class="hint">{{loading?'请稍候，正在连接本地插件。':'在设置的插件页安装并启用后，即可执行日常任务。'}}</p><button type="button" @click="emit('open-manager')">管理插件</button></section>
 </div>
</template>

<style scoped>
.running-roles>div{display:flex;gap:6px;flex-wrap:wrap;max-height:105px;overflow:auto;margin-top:6px}
.running-roles button[aria-pressed=true]{background:#b8843930;border-color:#be9158;font-weight:600}
.plugin-center{max-width:1100px;color:var(--skin-text,inherit)}.plugin-intro{margin-bottom:18px}.plugin-card,.plugin-workspace{background:var(--skin-surface,var(--paper));border-color:var(--skin-border,var(--line));box-shadow:none}.plugin-heading{display:flex;align-items:flex-start;gap:14px}.plugin-icon{width:42px;height:42px;border:1px solid var(--skin-border,var(--line));border-radius:9px;display:grid;place-items:center;background:var(--skin-base,#f6f2ea);color:var(--skin-accent,#785b40);flex:none}.plugin-icon svg{width:25px;height:25px}.plugin-title{flex:1;min-width:0}.plugin-title h3,.workspace-heading h3,.log-heading h3{font-size:15px;color:inherit}.plugin-title h3 small{font-weight:400;margin-left:7px;color:var(--skin-muted,var(--muted))}.plugin-title p{color:var(--skin-muted,var(--muted));line-height:1.8;margin-top:7px;overflow-wrap:anywhere}.plugin-badge{font-size:12px;white-space:nowrap;padding:4px 9px;border-radius:5px;border:1px solid var(--skin-border,var(--line));color:var(--skin-muted,var(--muted));background:var(--skin-base,#f6f2ea)}.plugin-badge.live{color:var(--skin-success,var(--green))}.plugin-message{margin-top:15px;line-height:1.8;color:var(--skin-accent,#785b40)}.plugin-card-footer{display:flex;align-items:center;gap:16px;justify-content:space-between;border-top:1px solid var(--skin-border,var(--line));padding-top:16px;margin-top:18px}.plugin-card-footer .hint{flex:1;max-width:630px}.plugin-actions,.task-actions{display:flex;gap:8px;flex:none;flex-wrap:wrap}.plugin-workspace{margin-top:18px}.workspace-heading{display:flex;justify-content:space-between;align-items:flex-start;gap:16px}.workspace-heading .hint{margin-top:7px}.task-controls{display:flex;gap:14px;align-items:flex-end;margin-top:20px;flex-wrap:wrap}.task-controls label{display:flex;flex-direction:column;gap:8px;flex:1;min-width:200px;color:var(--skin-muted,var(--muted));font-size:12px}.task-controls label:first-child{flex:1.35}.task-controls select{width:100%;height:38px}.task-actions{padding-bottom:1px}.task-hint{margin-top:12px;line-height:1.8}.task-summary{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:12px 14px;border-radius:6px;background:var(--skin-base,#f6f2ea);font-size:12px;margin-top:16px;color:var(--skin-muted,var(--muted))}.task-summary strong{color:var(--skin-text,#514538);font-weight:500}.task-summary time{margin-left:auto}.log-heading{display:flex;align-items:center;justify-content:space-between;margin:22px 0 10px;gap:12px}.log-heading label{display:flex;align-items:center;gap:7px;color:var(--skin-muted,var(--muted));font-size:12px}.plugin-logs{height:240px;min-height:140px;max-height:45vh;overflow:auto;border:1px solid var(--skin-border,var(--line));border-radius:6px;padding:12px 14px;background:var(--skin-base,#f8f4ec);font-size:12px;line-height:1.8;user-select:text}.logs-empty{color:var(--skin-muted,var(--muted));padding:8px 0}.plugin-log-row{display:grid;grid-template-columns:72px 30px minmax(0,1fr);gap:8px;align-items:baseline;padding:2px 0}.plugin-log-row time,.log-level{color:var(--skin-muted,var(--muted));font-size:11px;font-variant-numeric:tabular-nums}.plugin-log-row .log-text{white-space:pre-wrap;overflow-wrap:anywhere}.plugin-log-row.log-error .log-text,.plugin-log-row.log-error .log-level{color:var(--skin-danger,var(--red))}.plugin-log-row.log-warning .log-text{color:var(--skin-accent,#896438)}.log-note{margin-top:9px}.plugin-feedback{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 14px;border:1px solid var(--skin-danger,#c78b7c);border-radius:6px;color:var(--skin-danger,var(--red));margin-bottom:16px;overflow-wrap:anywhere}.plugin-center .hint{color:var(--skin-muted,#746650)}
.plugin-message.error,.plugin-badge.failed{color:var(--skin-danger,var(--red))}
.workspace-mode{display:flex;flex:1;flex-direction:column;gap:12px;min-width:0;min-height:0;max-width:none;margin-top:0;overflow:auto}.workspace-mode>.hint,.workspace-mode>.plugin-feedback,.workspace-mode>.plugin-unavailable{flex:none}.workspace-mode>.plugin-feedback{margin-bottom:0}.workspace-mode .plugin-workspace{display:flex;flex:1 0 auto;flex-direction:column;min-width:0;margin-top:0}.workspace-mode .plugin-workspace>:not(.runtime-layout){flex-shrink:0}.workspace-mode .plugin-logs{flex:1 1 220px;height:220px;min-height:220px;max-height:none}.plugin-unavailable{background:var(--skin-surface,var(--paper));border-color:var(--skin-border,var(--line));box-shadow:none}.plugin-unavailable .hint{margin:12px 0 18px}
.runtime-layout{display:grid;grid-template-columns:minmax(240px,.8fr) minmax(0,2fr);gap:18px;flex:1 0 320px;min-height:320px;margin-top:20px}.runtime-panel,.runtime-logs{min-width:0;min-height:0}.runtime-panel{overflow:auto;padding-right:15px;border-right:1px solid var(--skin-border,var(--line));font-size:12px}.runtime-heading{display:flex;align-items:baseline;justify-content:space-between;gap:10px;margin-bottom:12px}.runtime-heading h3{font-size:14px;white-space:nowrap}.runtime-stage{color:var(--skin-accent,#785b40);text-align:right}.runtime-unavailable{line-height:1.8;padding:4px 0}.runtime-facts{display:flex;flex-direction:column;gap:9px;margin:0 0 13px}.runtime-facts>div{display:grid;grid-template-columns:60px minmax(0,1fr);gap:8px}.runtime-facts dt{color:var(--skin-muted,var(--muted))}.runtime-facts dd{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}.runtime-page{font-weight:600}.runtime-wait{color:var(--skin-accent,#785b40)}.runtime-steps{list-style:none;padding:0;margin:10px 0;max-height:190px;overflow:auto;display:flex;flex-direction:column;gap:6px}.runtime-step{display:grid;grid-template-columns:22px minmax(0,1fr) auto;align-items:baseline;gap:7px;border:1px solid transparent;border-radius:5px;padding:7px 8px;color:var(--skin-muted,var(--muted))}.runtime-step.is-current{border-color:var(--skin-accent,#967351);background:var(--skin-base,#f6f2ea);color:var(--skin-text,#514538)}.step-number{font-variant-numeric:tabular-nums;color:var(--skin-muted,var(--muted))}.step-label{overflow-wrap:anywhere;line-height:1.6}.step-status{font-size:11px;white-space:nowrap}.step-success .step-status{color:var(--skin-success,var(--green))}.step-failed .step-status,.runtime-error-text{color:var(--skin-danger,var(--red))}.step-running .step-status{color:var(--skin-accent,#785b40)}.runtime-no-plan,.runtime-message{line-height:1.8;margin:10px 0;overflow-wrap:anywhere;white-space:pre-wrap}.runtime-error{border-left:2px solid var(--skin-danger,var(--red));padding:9px 10px;margin:12px 0;background:var(--skin-base,#f6f2ea);color:var(--skin-danger,var(--red));line-height:1.7}.runtime-error strong{font-size:12px}.runtime-error p{margin:4px 0 0;overflow-wrap:anywhere;white-space:pre-wrap}.runtime-history{margin-top:14px;padding-top:12px;border-top:1px solid var(--skin-border,var(--line))}.runtime-history summary{cursor:pointer;color:var(--skin-text,#514538);user-select:none}.runtime-history summary span{font-size:11px;color:var(--skin-muted,var(--muted));margin-left:5px}.runtime-events{list-style:none;margin:10px 0 0;padding:0;max-height:180px;overflow:auto}.runtime-events li{padding:9px 2px;border-bottom:1px solid var(--skin-border,var(--line))}.runtime-event-meta{display:flex;justify-content:space-between;gap:8px;color:var(--skin-muted,var(--muted));font-size:11px}.runtime-events p{margin:5px 0 0;line-height:1.7;overflow-wrap:anywhere;white-space:pre-wrap}.runtime-transition{color:var(--skin-accent,#785b40)}.runtime-history-empty{padding:12px 0}.runtime-logs{display:flex;flex-direction:column}.runtime-logs>.log-heading{flex:none;margin-top:0}.runtime-logs>.log-note{flex:none;line-height:1.8}
@media(max-width:1050px){.plugin-card-footer{align-items:flex-start;flex-direction:column}.plugin-actions{width:100%}.task-actions{width:100%}.task-summary time{margin-left:0}.plugin-logs{padding:10px}.plugin-log-row{grid-template-columns:65px 28px minmax(0,1fr);gap:6px}}
@media(max-width:1100px){.runtime-layout{display:flex;flex-direction:column;flex-basis:auto;min-height:0;gap:16px}.runtime-panel{flex:none;max-height:360px;border-right:0;border-bottom:1px solid var(--skin-border,var(--line));padding:0 0 14px}.runtime-logs{flex:1 0 300px;min-height:300px}.runtime-facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));column-gap:18px}.runtime-steps{max-height:145px}}
</style>
