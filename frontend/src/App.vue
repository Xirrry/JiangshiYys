<script setup>

import {ref,toRaw,defineAsyncComponent,computed,watch,onMounted,onUnmounted,nextTick} from 'vue';
import userManual from './user_manual.html?raw';
import UiScaleSettings from './UiScaleSettings.vue';
import NavVisibilitySettings from './NavVisibilitySettings.vue';
import PlayModeSettings from './PlayModeSettings.vue';
import ConfigRecovery from './ConfigRecovery.vue';
import PluginCenter from './PluginCenter.vue';
import AssistantWorkspace from './AssistantHost.vue';
const assistantResume=ref(false);
import brand from './brand.json';
import appIcon from './assets/app-icon.png';
import {skins,activeSkin,chooseSkin} from './skins.js';
import RunningWindows from './RunningWindows.vue';
import './manual.css';
import './multilaunch-ui.css';
import './dawn.css';
import './workspace-settings.css';
import './tab-windows.css';
import './role-manager.css';
import Toolbox from './Toolbox.vue';
import {useTabWindows,toolCatalog} from './useTabWindows.js';
import WindowTrends from './WindowTrends.vue';
import {cloneJson,applyRoleSizes,reorderMembers} from './model.js';
import {snapMove,liveMover} from './window-drag.js';
import {createLaunchQueue} from './launch_queue.js';
import MemberActionIcon from './MemberActionIcon.vue';
const updateInfo=ref({phase:'idle',message:'尚未检查更新',auto_check:true});
const updateBusy=computed(()=>['checking','downloading','installing','restarting'].includes(updateInfo.value.phase));
async function installUpdate(download=false){if(queueBusy.value||busy.value){tell('请先结束当前操作');return}if(page.value==='manager'&&!await navigate('plans'))return;if(!await flushPlanSave())return;if(!confirm('安装更新会关闭并重启启动器。普通游戏窗口可保持运行；使用软件代理的角色需先关闭，建议备份 data。旧版文件会保留；个人数据移动至新版，不会删除。继续？'))return;await updateAction(download?'download_install':'install',{confirm:true})}
async function updateAction(action,payload){try{const r=await window.pywebview.api.update(action,payload);if(!r.ok)throw Error(r.error);updateInfo.value=r.data}catch(e){tell(e.message)}}
// Session-only discoverability switch; existing launch settings are preserved.
const advancedVisible=ref(false);
let advancedClicks=0,advancedClickStart=0;
function unlockAdvanced(){if(greenMode.value)return;const now=Date.now();if(now-advancedClickStart>5000){advancedClicks=0;advancedClickStart=now}if(++advancedClicks<7)return;advancedClicks=0;advancedClickStart=0;advancedVisible.value=!advancedVisible.value;tell(advancedVisible.value?'实验功能入口已显示（本次运行有效）':'实验功能入口已隐藏')}
const proxyRiskNotice='IP 代理功能未经完整测试，不保证可行性、兼容性或稳定性。检测通过不代表游戏所有流量均已代理，可能出现连接失败、掉线或客户端异常，请谨慎使用。';
const deviceRiskNotice='设备接口隔离功能未经完整测试，不保证可行性、兼容性或稳定性，也不保证形成独立硬件身份。可能出现登录异常或客户端退出，请谨慎使用。';
const cfg=ref({accounts:[],pending:[],layout_plans:{},window_profiles:{}}), states=ref({}), screens=ref([]), logs=ref([]), ready=ref(false), busy=ref(false), toast=ref('');
const assistantState=ref({items:[],task:{active:false}});
const assistantPlugin=computed(()=>assistantState.value.items.find(item=>item.id==='daily_assistant'));
const assistantAvailable=computed(()=>assistantPlugin.value?.installed===true&&assistantPlugin.value?.enabled===true);
const assistantTaskActive=computed(()=>assistantState.value.task?.active===true);
function updateAssistantStatus(data){if(!data||typeof data!=='object'||data.error)return;assistantState.value={items:Array.isArray(data.items)?data.items:assistantState.value.items,task:data.task&&typeof data.task==='object'?data.task:assistantState.value.task}}
const configuration=ref({needed:false,message:'',revision:'',backups:[]}),configurationError=ref(''),configurationLoading=ref(false),configurationRestoring=ref(false),trayLaunching=ref(false);
const configurationBlocked=computed(()=>configuration.value.needed===true||configurationRestoring.value);
let configurationEpoch=0;
function discardRecoveryDraft(){
 clearTimeout(planSaveTimer);clearTimeout(previewTimer);serial++;planConfigRevision++;
 planMover.discard();drag=null;planBaseline.value='';activePlan.value='';checked.value=[];selected.value='';profiles.value={};workspaceSelection=null;
 planSaveError.value='';modal.value='';dismissPreviewMenu();closeMemberMenus();
}
function applyConfigurationStatus(value,summary=false){
 if(!value||typeof value!=='object')return;
 const needed=value.needed===true,first=needed&&configuration.value.needed!==true,same=value.revision===configuration.value.revision;
 const loaded=value.backups_loaded===true||(!summary&&value.backups_loaded!==false);
 const backups=loaded?(Array.isArray(value.backups)?value.backups:[]):same?configuration.value.backups:[];
 configuration.value={...value,needed,backups,backups_loaded:loaded||(same&&configuration.value.backups_loaded===true)};
 if(first){configurationEpoch++;discardRecoveryDraft()}
}
async function fetchConfiguration(){
 const api=window.pywebview?.api;
 if(!api?.configuration)return configuration.value;
 const epoch=configurationEpoch,response=await api.configuration('status');
 if(epoch!==configurationEpoch)return configuration.value;
 if(!response.ok)throw Error(response.error||'无法检查配置状态');
 applyConfigurationStatus(response.data);return configuration.value;
}
async function settleRecoveryDraft(){
 configurationEpoch++;discardRecoveryDraft();
 await Promise.allSettled([planSavePromise||Promise.resolve(),planMover.flush()]);
 discardRecoveryDraft();
}
async function reloadRecoveredWorkspace(){
 await settleRecoveryDraft();page.value='plans';modal.value='';
 await refresh(true,true);await nextTick();
}
async function checkConfiguration(){
 if(configurationLoading.value||configurationRestoring.value)return;
 configurationLoading.value=true;configurationError.value='';
 const needed=configuration.value.needed===true;
 try{await fetchConfiguration();if(needed&&!configuration.value.needed){configurationRestoring.value=true;await reloadRecoveredWorkspace();tell('配置已重新载入')}}
 catch(error){configurationError.value=error.message||'配置检查失败'}
 finally{configurationRestoring.value=false;configurationLoading.value=false}
}
async function restoreConfiguration(selection){
 if(configurationRestoring.value||configurationLoading.value||!configuration.value.needed||selection.confirm!==true)return;
 configurationRestoring.value=true;configurationError.value='';
 try{
  await settleRecoveryDraft();
  const response=await window.pywebview.api.configuration('restore',selection);
  if(!response.ok)throw Error(response.error||'配置恢复失败');
  await fetchConfiguration();if(configuration.value.needed)throw Error('配置尚未恢复，请重新检查备份');
  await reloadRecoveredWorkspace();tell('配置已恢复，请核对角色与方案');
 }catch(error){configurationError.value=error.message||'配置恢复失败';try{await fetchConfiguration()}catch{}}
 finally{configurationRestoring.value=false}
}

const activityNow=ref(Date.now());
const greenMode=computed(()=>cfg.value.green_mode!==false),modeSaving=ref(false),modeError=ref('');
let modeConfigRevision=0,identityReadSequence=0;
async function savePlayMode(enabled){
 if(modeSaving.value||enabled===greenMode.value)return;
 if(busy.value||queueBusy.value){modeError.value='请先结束当前操作再切换使用模式';return}
 modeSaving.value=true;modeError.value='';modeConfigRevision++;
 try{const saved=await raw('green_mode',{enabled});if(typeof saved!=='boolean')throw Error('未取得使用模式，请重试');cfg.value.green_mode=saved}
 catch(error){modeError.value=error.message||'使用模式未能保存'}
 finally{modeSaving.value=false;modeConfigRevision++}
}
watch(greenMode,enabled=>{if(enabled){identityReadSequence++;readCandidate.value=null;readId.value='';if(modal.value==='confirm')modal.value='';advancedVisible.value=false;fosterAlerts.value=[];if(page.value==='tools'){page.value='plans';modal.value=''}}else refreshFosterAlerts()});
const checked=ref([]), selected=ref(''), expanded=ref(new Set(['未分组'])), screen=ref(''), planName=ref('默认方案'), gamePath=ref(''), profiles=ref({});
const screenHardwareId=ref(''),screenMatchWarning=ref('');
const copyDraft=ref({name:'',new_name:''}),copyWorking=ref(false),copyError=ref('');
const previewMenu=ref(null);let previewMenuTrigger=null;
const settings=ref({width:960,height:540,columns:3,gap:8,padding:8,aspect:true,start_x:0,start_y:0,offset_x:100,offset_y:100,mode:'网格排列'}), auto=ref(false);
const preview=ref({rects:{},work:[0,0,1920,1080],frame:[0,0]}), previewError=ref(''), modal=ref('');
const editor=ref({}), readCandidate=ref(null), readId=ref(''), reading=ref(false), filter=ref(''), groupName=ref(''), groupOld=ref(''), groupAction=ref('new');
const pathExpanded=ref(false), sizeDraft=ref({width:960,height:540});
const addDraft=ref({display_name:'',display_server:''}),addError=ref('');
const detectingGame=ref(false), detectedGames=ref([]), gameDetectMessage=ref(''), purgeTarget=ref(null), purgeInfo=ref(null), purgeError=ref('');
const statusFilter=ref('全部'), metaDraft=ref({note:'',group:'未分组'}), removeIds=ref([]);
const page=ref('plans'), memberDraft=ref([]), activePlan=ref(''), planBaseline=ref('');
const fosterAlerts=ref([]);let fosterAlertTimer;
let alertRevision=0
async function refreshFosterAlerts(){
 const revision=++alertRevision
 if(greenMode.value){fosterAlerts.value=[];return}
 try{
   if(!window.pywebview?.api?.task_checklist)return
   const r=await window.pywebview.api.task_checklist('reminders')
   if(r.ok&&revision===alertRevision&&!greenMode.value)fosterAlerts.value=r.data
 }catch{}
}
watch(greenMode,enabled=>{
 clearInterval(fosterAlertTimer)
 if(enabled)alertRevision++
 else fosterAlertTimer=setInterval(refreshFosterAlerts,30000)
},{immediate:true})
onUnmounted(()=>{alertRevision++;clearInterval(fosterAlertTimer)})

const uiScaleState=ref({mode:'auto',percent:100,factor:1,density:'comfortable',screen:{},dpi:1,limited:false}),uiScaleBusy=ref(false),uiScaleError=ref('');
function applyDisplayScale(state){if(!state||!['auto','manual'].includes(state.mode))return;uiScaleState.value=state;if(state.active)document.documentElement.dataset.uiAdapted='true';document.documentElement.dataset.uiDensity=state.density||'comfortable';for(const frame of document.querySelectorAll('iframe'))try{if(frame.contentDocument){frame.contentDocument.documentElement.dataset.uiDensity=state.density||'comfortable';if(document.documentElement.dataset.uiAdapted)frame.contentDocument.documentElement.dataset.uiAdapted=document.documentElement.dataset.uiAdapted}}catch{}}
function handleDisplayScale(event){applyDisplayScale(event.detail)}
function handleScaleFrame(event){const frame=event.target;if(frame?.tagName==='IFRAME')try{if(frame.contentDocument){if(frame.matches('.bounty-page,.shop-page'))frame.contentDocument.documentElement.dataset.skin=activeSkin.value;frame.contentDocument.documentElement.dataset.uiDensity=uiScaleState.value.density||'comfortable';if(document.documentElement.dataset.uiAdapted)frame.contentDocument.documentElement.dataset.uiAdapted=document.documentElement.dataset.uiAdapted}}catch{}}
onMounted(()=>{window.addEventListener('launcher-ui-scale',handleDisplayScale);document.addEventListener('load',handleScaleFrame,true)});
onUnmounted(()=>{window.removeEventListener('launcher-ui-scale',handleDisplayScale);document.removeEventListener('load',handleScaleFrame,true)});
async function saveUiScale(preferences){if(uiScaleBusy.value)return;uiScaleBusy.value=true;uiScaleError.value='';try{const response=await window.pywebview.api.ui_scale('settings',preferences);if(!response.ok)throw Error(response.error);applyDisplayScale(response.data)}catch(error){uiScaleError.value=error.message||String(error)}finally{uiScaleBusy.value=false}}
const settingsTab=ref('mode');
const embeddedTools={
 blue:defineAsyncComponent(()=>import('./DojoRecords.vue')),
 checklist:defineAsyncComponent(()=>import('./Checklist.vue')),
 bounty:defineAsyncComponent(()=>import('./BountyTasks.vue')),
 shop:defineAsyncComponent(()=>import('./MysteryShop.vue')),
 disk:defineAsyncComponent(()=>import('./DiskManager.vue')),
 monitor:defineAsyncComponent(()=>import('./PerformanceMonitor.vue')),
 switcher:defineAsyncComponent(()=>import('./QuickSwitch.vue'))
};
async function inlineRequest(action,p={}){
 const api=window.pywebview.api;
 if(action==='disk_prefs')return cfg.value.image_sharing||{};
 if(action==='interacting'||action==='switch_settings')return;
 let result;
 if(action==='disk_scan')result=await api.usage_metrics('disk');
 else if(action==='disk_sharing')result=await api.command('image_sharing',p);
 else if(action==='sample')result=await api.usage_metrics('monitor',p.since||0);
 else if(action==='switch')result=await api.running_windows(p.op==='focus'?'switch_focus':p.op,{windows:[{id:p.id}]});
 else throw Error('不支持的操作');
 if(!result?.ok)throw Error(result?.error||'请求失败');
 return result.data;
}
const inlineProps=computed(()=>{
 if(page.value==='bounty')return {roles:roles.value,launchRole,roleLabel:r=>states.value[r.id]?.running?'定位窗口':'启动'};
 if(page.value==='switcher')return {request:inlineRequest,embedded:true};
 if(page.value==='monitor')return {request:inlineRequest,initial:tabStates.monitor};
 if(page.value==='disk')return {request:inlineRequest};
 return {incomingState:tabStates[page.value]};
});
const settingsTabs=computed(()=>[{id:'mode',label:'使用模式'},{id:'appearance',label:'外观'},{id:'plugins',label:'插件'},{id:'directory',label:'游戏目录'},{id:'configuration',label:'配置与恢复'},{id:'logs',label:'运行记录'},{id:'help',label:'使用说明'},{id:'updates',label:'软件更新'},...(advancedVisible.value?[{id:'proxies',label:'代理管理'}]:[])]);
const settingsInline=computed(()=>page.value==='settings'&&settingsTabs.value.some(t=>t.id===modal.value));
async function openSettings(tab=settingsTab.value){if(!await navigate('settings'))return;settingsTab.value=tab;if(tab==='proxies')openProxies();else modal.value=tab;if(tab==='configuration')checkConfiguration();}
watch(assistantAvailable,available=>{if(!available&&page.value==='assistant')openSettings('plugins')});
watch(modal,value=>{if(page.value==='settings'){if(settingsTabs.value.some(t=>t.id===value))settingsTab.value=value;else if(!value)modal.value=settingsTab.value;}});
const optionalNavItems=toolCatalog;

const toolReminders=computed(()=>visibleTools.value.some(t=>t.id==='checklist')?fosterAlerts.value.length:0);
async function manageTools(){
 await openSettings('appearance')
 await nextTick()
 document.querySelector('.nav-visibility-settings')?.scrollIntoView({block:'center'})
}
const hiddenNavItems=ref([]),navSaving=ref(false),navError=ref('');
const sidebarCollapsed=ref(false),sidebarSaving=ref(false);
let navConfigRevision=0;
function normalizeHiddenNav(value){return optionalNavItems.filter(item=>Array.isArray(value)&&value.includes(item.id)).map(item=>item.id)}
function applyHiddenNav(value){hiddenNavItems.value=normalizeHiddenNav(value);cfg.value.ui_preferences={...cfg.value.ui_preferences,hidden_nav_items:[...hiddenNavItems.value]}}
async function saveNavVisibility(hidden){
 if(greenMode.value)hidden=optionalNavItems.filter(t=>(t.green?hidden:hiddenNavItems.value).includes(t.id)).map(t=>t.id);
 if(navSaving.value)return;
 const previous=[...hiddenNavItems.value];
 navSaving.value=true;navError.value='';navConfigRevision++;applyHiddenNav(hidden);
 try{const saved=await raw('nav_visibility',{hidden:[...hiddenNavItems.value]});if(!Array.isArray(saved))throw Error('未取得导航设置，请重试');applyHiddenNav(saved)}
 catch(error){applyHiddenNav(previous);navError.value=error.message||'导航设置未能保存'}
 finally{navConfigRevision++;navSaving.value=false}
}
function applySidebarCollapsed(value){sidebarCollapsed.value=value===true;cfg.value.ui_preferences={...cfg.value.ui_preferences,sidebar_collapsed:sidebarCollapsed.value}}
async function toggleSidebar(){
 if(sidebarSaving.value)return;
 const previous=sidebarCollapsed.value;
 sidebarSaving.value=true;navConfigRevision++;applySidebarCollapsed(!previous);
 try{const saved=await raw('sidebar_collapsed',{collapsed:sidebarCollapsed.value});if(typeof saved!=='boolean')throw Error('未取得侧栏设置，请重试');applySidebarCollapsed(saved)}
 catch(error){applySidebarCollapsed(previous);tell(error.message||'侧栏设置未能保存')}
 finally{navConfigRevision++;sidebarSaving.value=false}
}
const roleView=ref('cards'), viewSaving=ref(false);
const dawn=computed(()=>activeSkin.value==='dawn');
const initialNav=new URLSearchParams(location.hash.slice(1)).get('top');
const topNav=ref(initialNav===null?localStorage.getItem('launcher-top-nav')!=='off':initialNav==='1');
const savingAppearance=ref(false);
async function setAppearance(skin,top){
 if(savingAppearance.value)return;
 savingAppearance.value=true;
 try{
  await raw('appearance',{skin,top_nav:top});
  chooseSkin(skin);
  topNav.value=top;
  try{localStorage.setItem('launcher-top-nav',top?'on':'off')}catch{}
 }catch(e){tell(e.message)}finally{savingAppearance.value=false}
}
function syncCaption(){
 const api=window.pywebview?.api;
 if(api?.set_dawn_caption)void api.set_dawn_caption(activeSkin.value).catch(()=>{});
}
watch(activeSkin,syncCaption);
watch(activeSkin,skin=>{
 for(const frame of document.querySelectorAll('iframe.bounty-page,iframe.shop-page')){
  const root=frame.contentDocument?.documentElement;
  if(root)root.dataset.skin=skin;
 }
});
const planSearch=ref(''),memberFilter=ref(0);
const visiblePlans=computed(()=>plans.value.filter(n=>!dawn.value||n.toLowerCase().includes(planSearch.value.trim().toLowerCase())));
watch([activePlan,activeSkin],()=>{memberFilter.value=0;planSearch.value='';nextTick(schedulePreview)});
watch(topNav,()=>nextTick(schedulePreview));
const memberView=ref(dawn.value?'table':'list'), memberViewSaving=ref(false);
async function chooseMemberView(view){if(view===memberView.value||memberViewSaving.value)return;const old=memberView.value;memberView.value=view;memberViewSaving.value=true;try{await raw('member_view',{view})}catch(e){memberView.value=old;tell(e.message)}finally{memberViewSaving.value=false}}
async function chooseRoleView(view){if(view===roleView.value||viewSaving.value)return;const before=roleView.value;roleView.value=view;viewSaving.value=true;try{await raw('role_view',{view})}catch(e){roleView.value=before;tell(e.message)}finally{viewSaving.value=false}}
const inheritGamePrefs=p=>({mute_all:p?.mute_all??null,skip_intro:p?.skip_intro??null,lowest_graphics:p?.lowest_graphics??null});
const planGamePrefs=ref(inheritGamePrefs());
const prefFields=[{key:'mute_all',label:'声音',on:'强制静音'},{key:'skip_intro',label:'登录动画',on:'关闭动画'},{key:'lowest_graphics',label:'画质',on:'最低画质'}];
const gamePrefs=ref({mute_all:true,skip_intro:true,lowest_graphics:true}), gamePrefsWorking=ref(false);
async function saveGamePrefs(){
  gamePrefsWorking.value=true;
  try{await raw('game_preferences',{...gamePrefs.value});await refresh(false,true);modal.value='';tell('全局默认已保存，继承这些设置的角色下次启动生效')}catch(e){tell(e.message)}finally{gamePrefsWorking.value=false}
}
const globalGamePrefsSummary=computed(()=>{const p={mute_all:true,skip_intro:true,lowest_graphics:true,...cfg.value.game_preferences};return [p.mute_all?'静音':'',p.skip_intro?'关闭动画':'',p.lowest_graphics?'最低画质':''].filter(Boolean).join(' · ')||'不强制游戏设置'});
function openGamePrefs(){gamePrefs.value={mute_all:true,skip_intro:true,lowest_graphics:true,...cfg.value.game_preferences};modal.value='gameprefs'}
const limitsFor=(value={})=>({cpu:value?.cpu??85,memory:value?.memory??2,parallel:value?.parallel??0});
const smartLimits=ref(limitsFor());
const elapsedLabel=ms=>ms>=60000?Math.floor(ms/60000)+'m '+Math.floor(ms%60000/1000)+'s':(ms/1000).toFixed(1)+'s';
const planPolicy=ref({});
const policyFields=[['background_saving','后台省资源','后台降低 CPU 优先级，切回前台恢复'],['lock_position','锁定位置','手动排列或拖动预览可更新锁定位置'],['lock_size','锁定大小','最小化和最大化时暂停锁定']];
const checkedRoleIds=computed(()=>new Set(checked.value));
const policyStates=computed(()=>Object.fromEntries(policyFields.map(([key])=>[key,policyState(key)])));
function policyState(key){
  if(typeof planPolicy.value[key]==='boolean')return planPolicy.value[key];
  const values=new Set(roles.value.filter(r=>checkedRoleIds.value.has(r.id)).map(r=>r.window_policy?.[key]===true));
  return values.size>1?null:values.has(true);
}
const smartLaunch=ref(false), launchDelay=ref(0), batchLaunching=ref(false), batchProgress=ref('');
const notifyExit=ref(localStorage.getItem('notifyRoleExit')!=='off');
const exitNotices=ref([]);
function setExitAlerts(value){
  notifyExit.value=value;
  localStorage.setItem('notifyRoleExit',value?'on':'off');
  if(!value)exitNotices.value=[];
}
function updateExits(next){
  if(!notifyExit.value||!next)return;
  exitNotices.value=exitNotices.value.filter(x=>next[x.id]&&!next[x.id].running&&next[x.id].stamp===x.stamp);
  for(const [id,row] of Object.entries(next)){
    const old=states.value[id];
    if(!row.exit_notice||row.running||!old?.running||old.stamp!==row.stamp||old.pid!==row.pid)continue;
    if(queueState.value.items.some(x=>x.id===id&&['submitted','starting','queued'].includes(x.status)))continue;
    exitNotices.value.push({id,stamp:row.stamp,reason:row.exit_notice});
  }
}
async function restartExited(item){
  if(queueBusy.value||busy.value)return;
  await refresh();
  if(!exitNotices.value.includes(item))return;
  await launchRole(item.id);
}
const queueState=ref({items:[],dispatching:false,message:''}), queueOpen=ref(false);
const queuePending=computed(()=>queueState.value.items.filter(x=>['queued','starting','submitted'].includes(x.status)).length);
const queueReady=computed(()=>queueState.value.items.filter(x=>x.status==='ready').length);
const queueFailed=computed(()=>queueState.value.items.filter(x=>x.status==='failed').length);
const queueBusy=computed(()=>queueState.value.dispatching||queuePending.value>0);
function queueStatus(status){return ({queued:'待提交',starting:'正在提交',submitted:'准备窗口',ready:'已就绪',failed:'失败',cancelled:'已取消',rebind:'需登录绑定'})[status]||status}

const deviceSummaries=ref({}),deviceChecks=ref({}),deviceChecking=ref(false);
const proxies=ref([]), proxyEngine=ref({ready:false,message:'游戏转发未就绪'}), proxyWorking=ref(false), proxyDraft=ref({}), proxyResult=ref(null), bindProxyId=ref(''), bindRoleIds=ref([]);
const dnsResult=ref(null), deleteProxyConfirm=ref(false);
async function deleteProxy(){if(!proxyDraft.value.id||proxyWorking.value)return;proxyWorking.value=true;try{await raw('proxy_delete',{id:proxyDraft.value.id});await refresh(false,true);editProxy(proxies.value[0]||null);tell('本地代理已移除')}catch(e){tell(e.message)}finally{proxyWorking.value=false}}
async function restoreLaoYuLines(){if(proxyWorking.value)return;try{await raw('laoyu_restore',{port:laoyuPort.value});await probeLaoYu()}catch(e){tell(e.message)}}
async function testProxyDns(){if(!proxyDraft.value.id||proxyWorking.value)return;proxyWorking.value=true;dnsResult.value=null;try{dnsResult.value=await raw('proxy_dns_test',{id:proxyDraft.value.id})}catch(e){dnsResult.value={ok:false,error:e.message}}finally{proxyWorking.value=false}}
const backendDraft=ref('builtin'), laoyuPort=ref(22999), laoyuInfo=ref(null);
const proxyRoutes=computed(()=>proxyEngine.value.routes||{});
const proxyActiveCount=computed(()=>Object.values(proxyRoutes.value).filter(x=>x.active).length);
const proxySessions=computed(()=>Object.values(proxyRoutes.value).filter(x=>x.active||x.phase==='failed'||x.phase==='cancelled').slice(-6));
function proxyPhase(phase){return ({idle:'尚未启动',starting:'正在准备',syncing_proxy:'正在同步老鱼线路',binding_proxy:'正在绑定游戏 PID',creating_suspended_game:'正在准备游戏',waiting_administrator:'等待管理员授权与转发保护',running_tcp_trial:'内置 TCP 代理运行中',running_laoyu:'老鱼专业版代理运行中',game_exited:'已结束',cancelled:'已取消',failed:'代理启动失败',broker_disconnected:'代理组件断开，正在关闭角色',waiting_owned_game_exit_before_release:'等待游戏退出后释放保护',waiting_owned_family_exit_before_release:'等待游戏及子进程退出后释放保护',not_started:'代理进程已结束'})[phase]||phase||'尚未启动'}
async function saveProxyBackend(){proxyWorking.value=true;try{await raw('proxy_backend',{backend:backendDraft.value,port:laoyuPort.value});await refresh(false,true);tell('代理执行方式已保存')}catch(e){tell(e.message)}finally{proxyWorking.value=false}}
async function probeLaoYu(){const chosen=proxyDraft.value.id;proxyWorking.value=true;laoyuInfo.value=null;try{laoyuInfo.value=await raw('laoyu_probe',{port:laoyuPort.value});await refresh(false,true);editProxy(proxies.value.find(p=>p.id===chosen)||proxies.value[0]||null)}catch(e){laoyuInfo.value={ok:false,error:e.message}}finally{proxyWorking.value=false}}
async function syncLaoYu(){if(!proxyDraft.value.id)return;proxyWorking.value=true;try{await raw('laoyu_sync',{id:proxyDraft.value.id});tell('代理已同步到老鱼；已有匹配线路会直接复用')}catch(e){tell(e.message)}finally{proxyWorking.value=false}}

function proxyOptionLabel(p){return `${p.name} · ${p.host}:${p.port}${p.laoyu_sign?' · 老鱼':''}`}
function proxyLabel(id){const p=proxies.value.find(p=>p.id===id);return id?(p?proxyOptionLabel(p):'代理已缺失'):'直连'}
function editProxy(p=null){deleteProxyConfirm.value=false;dnsResult.value=null;proxyDraft.value={id:p?.id||'',laoyu_managed:!!p?.laoyu_managed,laoyu_sign:p?.laoyu_sign||'',laoyu_exit_ip:p?.laoyu_exit_ip||'',laoyu_area:p?.laoyu_area||'',name:p?.name||'',host:p?.host||'',port:p?.port||1080,enabled:p?.enabled??true,username:'',password:'',clear_auth:false};proxyResult.value=p?.last_test||null}
function openProxies(){if(!advancedVisible.value)return;editProxy(proxies.value[0]||null);backendDraft.value=proxyEngine.value.backend||'builtin';laoyuPort.value=proxyEngine.value.laoyu_port||22999;laoyuInfo.value=null;modal.value='proxies';if(backendDraft.value==='laoyu')probeLaoYu()}
async function saveProxy(){proxyWorking.value=true;try{const id=await raw('proxy_save',{...proxyDraft.value});proxyDraft.value.password='';proxyDraft.value.username='';await refresh(false,true);editProxy(proxies.value.find(p=>p.id===id));tell('代理已保存，认证信息使用当前 Windows 用户加密')}catch(e){tell(e.message)}finally{proxyWorking.value=false}}
async function testProxy(id=proxyDraft.value.id){if(!id||proxyWorking.value)return;proxyWorking.value=true;proxyResult.value=null;try{proxyResult.value=await raw('proxy_test',{id});await refresh(false,true)}catch(e){tell(e.message)}finally{proxyWorking.value=false}}
async function closeProxyRole(id){id=id||proxyEngine.value.trial?.role_id;if(!id)return;try{await execute('close',{ids:[id],force:true});await refresh(false,true);tell('已请求关闭代理角色并清理连接')}catch{}}
function openProxyBinding(){if(!advancedVisible.value)return;bindRoleIds.value=[...checked.value];bindProxyId.value='';modal.value='proxybind'}
async function bindProxies(){try{const n=await execute('proxy_bind',{ids:bindRoleIds.value,proxy_id:bindProxyId.value});await refresh(false,true);modal.value='';tell(`已更新 ${n} 个角色的代理绑定`)}catch{}}
let workspaceSelection=null;
const launchFeedback=ref({}), serverLaunches=ref({});
const launchQueue=createLaunchQueue({
  probe:async(id,mode,token)=>{
    const result=await window.pywebview.api.launch_probe(id,mode,token||null);
    if(!result.ok)throw Error(result.error);
    return result.data;
  },
  preflight:(_ids,context)=>raw('launch_preflight',{ids:context.layoutIds}),
  dispatch:async(id,request_id,context,step)=>{
    launchFeedback.value[id]={phase:'requesting',error:''};
    try{
      const result=await raw('start',{...context.options,ids:[id],layout_ids:context.layoutIds,request_id,arrange_reused:step?.first!==false,...(step?.retryOf?{retry_of:step.retryOf}:{})});
      const row=result?.find(x=>x.id===id);
      if(!row)throw Error('未取得启动结果，请检查运行记录');
      launchFeedback.value[id]={phase:row.error?'failed':'done',error:row.error||''};

      if(row.needs_rebind){selected.value=id;modal.value='rebind'}
      await refresh(false,true);
      return row;
    }catch(e){launchFeedback.value[id]={phase:'failed',error:e.message};throw e}
  },
  onChange:value=>{queueState.value=value;batchLaunching.value=value.dispatching;batchProgress.value=value.message}
});
function stopLaunchQueue(){if(!queueState.value.dispatching||queueState.value.stopped)return;launchQueue.stop();tell('已终止后续启动，已经提交的角色继续准备')}
async function retryLaunchQueue(){if(queueBusy.value)return;queueOpen.value=true;try{await launchQueue.retry()}catch(e){tell(e.message)}}
function clearLaunchQueue(){if(launchQueue.clear())queueOpen.value=false}
function isLaunching(id){return (proxyRoutes.value[id]?.active&&['starting','syncing_proxy','binding_proxy','creating_suspended_game','waiting_administrator'].includes(proxyRoutes.value[id]?.phase))||launchFeedback.value[id]?.phase==='requesting'||serverLaunches.value[id]?.phase==='starting'}
function launchError(id){return launchFeedback.value[id]?.error||serverLaunches.value[id]?.error||''}
function roleLaunchLabel(a){return isLaunching(a.id)?'正在启动…':states.value[a.id]?.running?'定位窗口':status(a)==='需重新绑定'?'登录绑定':launchError(a.id)?'重试':'启动'}
const draggedRole=ref(''), roleDropGroup=ref(''), floatingRole=ref(null), floatPoint=ref({x:0,y:0}), settlingRole=ref(false), landedRole=ref(''), floatingEl=ref(null), dragKind=ref('role'), landedPlan=ref('');
let blankDragImage=null, roleDropPending=false, landingTimer=null, motionFrame=0, motionX=0, motionY=0;
function moveFloat(x,y){motionX=x;motionY=y;if(motionFrame)return;motionFrame=requestAnimationFrame(()=>{motionFrame=0;if(floatingEl.value)floatingEl.value.style.transform=`translate3d(${motionX}px,${motionY}px,0)`})}
function hideNativeGhost(e){blankDragImage=document.createElement('canvas');blankDragImage.width=blankDragImage.height=1;blankDragImage.style.cssText='position:fixed;left:0;top:0;pointer-events:none';document.body.append(blankDragImage);e.dataTransfer.setDragImage(blankDragImage,0,0)}
function trackRoleDrag(e){if((!draggedRole.value&&!draggedPlan.value&&!draggedMember.value)||roleDropPending||(!e.clientX&&!e.clientY))return;moveFloat(e.clientX+16,e.clientY+12)}
function clearRoleFloat(){if(motionFrame)cancelAnimationFrame(motionFrame);motionFrame=0;floatingRole.value=null;settlingRole.value=false;blankDragImage?.remove();blankDragImage=null}
function beginRoleDrag(e,id){if(busy.value||roleDropPending||e.target.closest('button,input')){e.preventDefault();return}clearTimeout(landingTimer);clearRoleFloat();dragKind.value='role';landedRole.value='';settlingRole.value=false;draggedRole.value=id;floatingRole.value=roles.value.find(a=>a.id===id);floatPoint.value={x:e.clientX+16,y:e.clientY+12};e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',id);hideNativeGhost(e)}
function hoverRoleGroup(e,name){if(!draggedRole.value)return;e.preventDefault();e.dataTransfer.dropEffect='move';roleDropGroup.value=name;trackRoleDrag(e)}
function finishRoleDrag(){draggedRole.value='';roleDropGroup.value='';if(!roleDropPending)clearRoleFloat()}
async function dropRoleGroup(e,name){if(!draggedRole.value)return;e.preventDefault();e.stopPropagation();const id=draggedRole.value,role=roles.value.find(a=>a.id===id);if(!role||!knownGroups.value.includes(name)||(role.group||'未分组')===name){finishRoleDrag();return}roleDropPending=true;settlingRole.value=true;finishRoleDrag();try{await execute('group',{kind:'assign',name,ids:[id]});expanded.value.add(name);await refresh(false,true);await nextTick();const target=document.querySelector(`[data-role-id="${CSS.escape(id)}"]`);if(target){target.scrollIntoView({block:'nearest',behavior:'instant'});const rect=target.getBoundingClientRect();moveFloat(rect.left,rect.top);landedRole.value=id}tell(`已将 ${role.nickname||role.name} 移入“${name}”`);landingTimer=setTimeout(()=>{clearRoleFloat();landedRole.value=''},180)}catch{clearRoleFloat()}finally{roleDropPending=false}}

onMounted(()=>document.addEventListener('dragover',trackRoleDrag));
onUnmounted(()=>{document.removeEventListener('dragover',trackRoleDrag);clearTimeout(landingTimer);clearRoleFloat()});
let pollTimer,previewTimer,toastTimer,drag=null,serial=0;
const roles=computed(()=>[...cfg.value.accounts,...cfg.value.pending].map(role=>({...role,nickname:role.display_name||role.nickname,server:role.display_server||role.server})));
const visible=computed(()=>roles.value.filter(a=>`${a.nickname||a.name} ${a.server||''} ${a.note||''}`.toLowerCase().includes(filter.value.toLowerCase())&&(statusFilter.value==='全部'||status(a)===statusFilter.value)));
const removed=computed(()=>cfg.value.removed_roles||[]);
const removing=computed(()=>roles.value.filter(a=>removeIds.value.includes(a.id)));
const knownGroups=computed(()=>[...new Set(['未分组',...(cfg.value.groups||[]),...roles.value.map(a=>a.group||'未分组')])]);
const groups=computed(()=>[...new Set(['未分组',...(cfg.value.groups||[]),...visible.value.map(a=>a.group||'未分组')])].map(name=>({name,roles:visible.value.filter(a=>(a.group||'未分组')===name)})));
// Directory filtering is local to the manager. Plan member selection uses the original groups.
const directoryOpen=ref(localStorage.getItem('launcher-role-directory')==='on')
const directoryGroup=ref('')
const managerGroups=computed(()=>groups.value.filter(g=>
  (!directoryGroup.value||g.name===directoryGroup.value) &&
  (g.roles.length||(!filter.value.trim()&&statusFilter.value==='全部'))))
const managerVisible=computed(()=>directoryGroup.value?managerGroups.value.flatMap(g=>g.roles):visible.value)
const managerChecked=computed(()=>managerVisible.value.filter(a=>checkedRoleIds.value.has(a.id)).length)
function selectDirectory(name){
  directoryGroup.value=name
  if(name&&!expanded.value.has(name))toggleExpanded(name)
  nextTick(()=>document.querySelector('.manager-workspace .groups')?.scrollTo(0,0))
}
function toggleDirectory(){
  directoryOpen.value=!directoryOpen.value
  if(!directoryOpen.value)selectDirectory('')
  try{localStorage.setItem('launcher-role-directory',directoryOpen.value?'on':'off')}catch{}
}
watch(knownGroups,names=>{if(!names.includes(directoryGroup.value))directoryGroup.value=''})
const running=computed(()=>Object.values(states.value).filter(s=>s.running).length);
const chosen=computed(()=>roles.value.find(a=>a.id===selected.value));
const targets=computed(()=>checked.value.length?checked.value.filter(id=>roles.value.some(a=>a.id===id)):(selected.value?[selected.value]:[]));
const draggedPlan=ref(''), dropPlan=ref('');
const plans=computed(()=>{const keys=Object.keys(cfg.value.layout_plans||{});return [...new Set([...(cfg.value.plan_order||[]).filter(n=>keys.includes(n)),...keys])]});
async function persistPlanOrder(names){const previous=cfg.value.plan_order;cfg.value.plan_order=[...names];try{await execute('plan_order',{names});return true}catch{cfg.value.plan_order=previous;return false}}
function beginPlanDrag(e,name){if(busy.value||roleDropPending){e.preventDefault();return}clearTimeout(landingTimer);clearRoleFloat();dragKind.value='plan';landedPlan.value='';draggedPlan.value=name;floatingRole.value={name,server:`${cfg.value.layout_plans[name]?.roles?.length||0} 个角色`};floatPoint.value={x:e.clientX+16,y:e.clientY+12};e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',name);hideNativeGhost(e)}
function hoverPlanDrag(e,name){if(!draggedPlan.value)return;e.preventDefault();e.dataTransfer.dropEffect='move';if(dropPlan.value!==name)dropPlan.value=name;trackRoleDrag(e)}
function finishPlanDrag(){draggedPlan.value='';dropPlan.value='';if(!roleDropPending)clearRoleFloat()}
async function dropScheme(e,name){e.preventDefault();const from=draggedPlan.value;if(!from||from===name){finishPlanDrag();return}const names=plans.value.filter(n=>n!==from),rect=e.currentTarget.getBoundingClientRect();names.splice(names.indexOf(name)+(e.clientY>rect.top+rect.height/2?1:0),0,from);roleDropPending=true;settlingRole.value=true;finishPlanDrag();try{if(await persistPlanOrder(names)){await nextTick();const target=document.querySelector(`[data-plan-name="${CSS.escape(from)}"]`);if(target){const r=target.getBoundingClientRect();moveFloat(r.left,r.top);landedPlan.value=from}landingTimer=setTimeout(()=>{clearRoleFloat();landedPlan.value=''},180)}else clearRoleFloat()}finally{roleDropPending=false}}
async function stepScheme(name,delta){if(busy.value)return;const names=[...plans.value],i=names.indexOf(name),j=i+delta;if(j<0||j>=names.length)return;[names[i],names[j]]=[names[j],names[i]];await persistPlanOrder(names)}

const members=computed(()=>checked.value.map(id=>roles.value.find(a=>a.id===id)).filter(Boolean));
const draggedMember=ref(''), dropMember=ref(''), memberDropAfter=ref(false), landedMember=ref('');
function positionMemberMenu(event,id){
 selected.value=id;
 placeMemberMenu(event.currentTarget,document.getElementById('member-actions-'+id));
}
function placeMemberMenu(trigger,menu){
 if(!trigger||!menu)return;
 const rect=trigger.getBoundingClientRect(),width=156,height=86;
 menu.style.left=Math.max(8,Math.min(rect.right-width,window.innerWidth-width-8))+'px';
 menu.style.top=(rect.bottom+height+8<window.innerHeight?rect.bottom+6:Math.max(8,rect.top-height-6))+'px';
}
function refreshMemberMenus(){
 document.querySelectorAll('.member-card-menu:popover-open').forEach(menu=>{
  const trigger=menu.closest('.scheme-member')?.querySelector('.member-card-more'),bounds=trigger?.closest('.scheme-members')?.getBoundingClientRect(),rect=trigger?.getBoundingClientRect();
  if(!rect||!bounds||rect.bottom<=bounds.top||rect.top>=bounds.bottom)menu.hidePopover();
  else placeMemberMenu(trigger,menu);
 });
}
function hideMemberMenu(event){event.currentTarget.closest('[popover]')?.hidePopover()}
function closeMemberMenus(){document.querySelectorAll('.member-card-menu:popover-open').forEach(menu=>menu.hidePopover())}
onMounted(()=>window.addEventListener('resize',closeMemberMenus));
onUnmounted(()=>window.removeEventListener('resize',closeMemberMenus));
function beginMemberDrag(e,id){if(busy.value||batchLaunching.value||roleDropPending||e.target.closest('button,input,[popover]')){e.preventDefault();return}clearTimeout(landingTimer);clearRoleFloat();dragKind.value='member';landedMember.value='';draggedMember.value=id;floatingRole.value=roles.value.find(a=>a.id===id);floatPoint.value={x:e.clientX+16,y:e.clientY+12};e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',id);hideNativeGhost(e)}
function hoverMemberDrag(e,id){if(!draggedMember.value)return;e.preventDefault();e.dataTransfer.dropEffect='move';const r=e.currentTarget.getBoundingClientRect();dropMember.value=id;memberDropAfter.value=memberView.value==='cards'?e.clientX>r.left+r.width/2:e.clientY>r.top+r.height/2;trackRoleDrag(e)}
function finishMemberDrag(){draggedMember.value='';dropMember.value='';if(!roleDropPending)clearRoleFloat()}
async function dropMemberOrder(e,id){if(!draggedMember.value)return;e.preventDefault();e.stopPropagation();const from=draggedMember.value;if(from===id){finishMemberDrag();return}roleDropPending=true;settlingRole.value=true;checked.value=reorderMembers(checked.value,from,id,memberDropAfter.value);finishMemberDrag();try{await nextTick();const target=document.querySelector(`[data-member-id="${CSS.escape(from)}"]`);if(target){const r=target.getBoundingClientRect();moveFloat(r.left,r.top);landedMember.value=from}landingTimer=setTimeout(()=>{clearRoleFloat();landedMember.value=''},180)}finally{roleDropPending=false}}
function stepMember(id,delta){if(busy.value||batchLaunching.value)return;const i=checked.value.indexOf(id),j=i+delta;if(i<0||j<0||j>=checked.value.length)return;checked.value=reorderMembers(checked.value,id,checked.value[j],delta>0)}

function hardwareForScreen(id){const item=screens.value.find(s=>s.id===id),key=item?.hardware_id||'';return key&&screens.value.filter(s=>s.hardware_id===key).length===1?key:''}
function chooseScreen(){screenHardwareId.value=hardwareForScreen(screen.value);screenMatchWarning.value=''}
function planScreen(plan){
 const key=plan.screen_hardware_id||'';
 if(key){const matches=screens.value.filter(s=>s.hardware_id===key);return matches.length===1?matches[0]:null}
 const exact=screens.value.find(s=>s.id===plan.screen_device);if(exact)return exact;
 return (plan.screen?screens.value[parseInt(plan.screen)-1]:null)||screens.value[0]||null;
}
function refreshScreenIdentity(){if(!screenHardwareId.value)return;const matches=screens.value.filter(s=>s.hardware_id===screenHardwareId.value);if(matches.length===1){screen.value=matches[0].id;screenMatchWarning.value=''}else screenMatchWarning.value=matches.length?'目标屏幕标识重复，请重新选择目标屏幕':'方案的目标屏幕未连接，请重新选择目标屏幕'}
function planFingerprint(){const ids=[...checked.value];return JSON.stringify({name:planName.value,ids,settings:settings.value,profiles:Object.fromEntries(Object.entries(profiles.value).filter(([id])=>checkedRoleIds.value.has(id))),screen:screen.value,screen_hardware_id:screenHardwareId.value,auto:auto.value,launch_delay:launchDelay.value,smart_launch:smartLaunch.value,smart_limits:limitsFor(smartLimits.value),window_policy:planPolicy.value,game_preferences:planGamePrefs.value})}
const planDirty=computed(()=>planBaseline.value!==''&&planFingerprint()!==planBaseline.value);
const planSaving=ref(false),planSaveError=ref(''),planTransition=ref(false),planClosing=ref(false);
let planSaveTimer,planSavePromise=null,planConfigRevision=0;
const planSaveLabel=computed(()=>planSaveError.value?'保存失败':planSaving.value?'正在保存…':planDirty.value?'等待自动保存…':activePlan.value?'已自动保存':'修改后自动保存');
function schedulePlanSave(){
  clearTimeout(planSaveTimer);
  if(!ready.value||configurationBlocked.value||page.value==='manager'||planTransition.value||planClosing.value)return;
  planSaveError.value='';
  if(!planDirty.value)return;
  planSaveTimer=setTimeout(()=>{
    if(drag||planSettling){schedulePlanSave();return}
    flushPlanSave();
  },450);
}
function recordSavedPlan(draft,name,oldName){
  planConfigRevision++;
  const existing=cfg.value.layout_plans||{};
  const saved={...existing[oldName||name],settings:draft.settings,roles:draft.ids,windows:Object.fromEntries(Object.entries(draft.profiles).filter(([id])=>draft.ids.includes(id))),screen_device:draft.screen,screen_hardware_id:draft.screen_hardware_id||'',auto:draft.auto,launch_delay:draft.launch_delay,smart_launch:draft.smart_launch,smart_limits:draft.smart_limits,window_policy:draft.window_policy,game_preferences:draft.game_preferences};
  if(oldName&&oldName!==name){
    cfg.value.layout_plans=Object.fromEntries(Object.entries(existing).map(([key,value])=>[key===oldName?name:key,key===oldName?saved:value]));
    cfg.value.plan_order=(cfg.value.plan_order||Object.keys(existing)).map(key=>key===oldName?name:key);
  }else cfg.value.layout_plans={...existing,[name]:saved};
}
async function flushPlanSave(){
  clearTimeout(planSaveTimer);
  await nextTick();
  if(configurationBlocked.value)return false;
  if(page.value==='manager'||!planBaseline.value)return true;
  if(drag)await release();
  if(planSettling)await planMover.flush();
  if(planSavePromise)return planSavePromise;
  if(!planDirty.value){planSaveError.value='';return true;}
  planSavePromise=(async()=>{
    planSaving.value=true;
    try{
      const epoch=configurationEpoch;
      while(planDirty.value&&page.value!=='manager'&&!configurationBlocked.value){
        if(drag||planSettling){schedulePlanSave();return false}
        // The baseline must describe this exact request, never newer edits made
        // while it is in flight. Subsequent edits are drained in the next pass.
        const draft=JSON.parse(planFingerprint()),name=draft.name.trim(),oldName=activePlan.value;
        if(!name)throw Error('请填写方案名称');
        if(name!==oldName&&plans.value.includes(name))throw Error('已有同名方案，请使用其他名称');
        await raw('save_plan',{...draft,name,old_name:oldName});
        if(epoch!==configurationEpoch||configurationBlocked.value)return false;
        recordSavedPlan(draft,name,oldName);
        activePlan.value=name;
        if(planName.value===draft.name)planName.value=name;
        planBaseline.value=JSON.stringify({...draft,name});
        planSaveError.value='';
      }
      return true;
    }catch(error){planSaveError.value=error.message||'自动保存失败，请重试';return false}
    finally{planSaving.value=false}
  })();
  try{return await planSavePromise}finally{planSavePromise=null}
}
async function changePlanContext(action){
  if(configurationBlocked.value||planTransition.value||planClosing.value)return false;
  planTransition.value=true;
  try{if(!await flushPlanSave())return false;return await action()!==false}
  catch(error){tell(error.message);return false}
  finally{planTransition.value=false}
}
watch(()=>[page.value,planFingerprint()],schedulePlanSave,{flush:'post'});
onUnmounted(()=>clearTimeout(planSaveTimer));
function tell(message){toast.value=message;clearTimeout(toastTimer);toastTimer=setTimeout(()=>toast.value='',6000)}
async function raw(action,p={}){if(configurationBlocked.value&&action!=='finish_close')throw Error('配置需要恢复，暂时不能执行此操作');const r=await window.pywebview.api.command(action,p);if(!r.ok)throw Error(r.error);return r.data}
async function execute(action,p={}){busy.value=true;try{return await raw(action,p)}catch(e){tell(e.message);throw e}finally{busy.value=false}}
// A bridge snapshot is always a new JSON tree. Do not invalidate unchanged lists.
function replaceChanged(target,value){
  if(JSON.stringify(toRaw(target.value))===JSON.stringify(value))return false;
  target.value=value;
  return true;
}
let refreshing=false;
async function pollSnapshot(){
  if(refreshing)return;
  refreshing=true;
  try{await refresh()}finally{refreshing=false}
}
async function refresh(initial=false,force=false){
 activityNow.value=Date.now();
 if(!window.pywebview?.api)return;if(!initial&&!force&&(draggedRole.value||draggedPlan.value||draggedMember.value||roleDropPending||settlingRole.value))return;const planRevision=planConfigRevision,navRevision=navConfigRevision,modeRevision=modeConfigRevision,epoch=configurationEpoch;const s=await window.pywebview.api.snapshot();if(epoch!==configurationEpoch)return;if(s.configuration){const changed=s.configuration.revision!==configuration.value.revision;applyConfigurationStatus(s.configuration,true);if(changed&&(configuration.value.needed||modal.value==='configuration'))void checkConfiguration()}if(configuration.value.needed)return;if(s.plugins)updateAssistantStatus(s.plugins);if(modeSaving.value||modeRevision!==modeConfigRevision)s.config.green_mode=cfg.value.green_mode;if(navSaving.value||sidebarSaving.value||navRevision!==navConfigRevision){s.config.ui_preferences={...s.config.ui_preferences,hidden_nav_items:[...hiddenNavItems.value],sidebar_collapsed:sidebarCollapsed.value}}else{hiddenNavItems.value=normalizeHiddenNav(s.config.ui_preferences?.hidden_nav_items);sidebarCollapsed.value=s.config.ui_preferences?.sidebar_collapsed===true;}if(planRevision!==planConfigRevision){s.config.layout_plans=cloneJson(cfg.value.layout_plans||{});s.config.plan_order=[...(cfg.value.plan_order||[])]}const previous=new Map([...cfg.value.accounts,...cfg.value.pending].map(r=>[r.id,r.proxy_id||'']));for(const role of [...s.config.accounts,...s.config.pending]){if(previous.has(role.id)&&previous.get(role.id)!==(role.proxy_id||''))delete launchFeedback.value[role.id]}if(s.ui_scale&&!uiScaleBusy.value&&(initial||JSON.stringify(toRaw(uiScaleState.value))!==JSON.stringify(s.ui_scale)))applyDisplayScale(s.ui_scale);
 if(s.updates)replaceChanged(updateInfo,s.updates);
 replaceChanged(cfg,s.config);
 updateExits(s.states);
 const stateChanged=replaceChanged(states,s.states);
 replaceChanged(deviceSummaries,s.devices||{});
 replaceChanged(proxies,s.proxies||[]);
 if(s.proxy_engine)replaceChanged(proxyEngine,s.proxy_engine);
 replaceChanged(serverLaunches,s.launches||{});
 launchQueue.reconcile(s.launches||{},s.proxy_engine?.routes||{});const screenChanged=replaceChanged(screens,s.screens);
 if(!initial)refreshScreenIdentity();
 replaceChanged(logs,s.logs);
 const known=new Set(roles.value.map(a=>a.id));
 if(checked.value.some(id=>!known.has(id)))checked.value=checked.value.filter(id=>known.has(id));
 // Running games can change their frame without changing process identity.
 if(!initial&&(screenChanged||stateChanged||previewError.value||
    (page.value==='plans'&&targets.value.some(id=>s.states[id]?.running)&&performance.now()-lastPreview>=15000)))schedulePreview();
 if(initial){
 const prefs=s.config.ui_preferences;
 const previousDawn=activeSkin.value;
 if(prefs?.skin)chooseSkin(prefs.skin);
 if(typeof prefs?.top_nav==='boolean')topNav.value=prefs.top_nav;
 if(!prefs?.member_view)memberView.value=dawn.value?'table':'list';
 if(previousDawn===activeSkin.value)syncCaption();
 gamePrefs.value={mute_all:true,skip_intro:true,lowest_graphics:true,...s.config.game_preferences};const savedMember=s.config.ui_preferences?.member_view;if(['cards','list','table'].includes(savedMember))memberView.value=savedMember;const savedView=s.config.ui_preferences?.role_view;if(['cards','list','table'].includes(savedView))roleView.value=savedView;gamePath.value=s.config.game||'';profiles.value=cloneJson(s.config.window_profiles||{});screen.value=s.screens[0]?.id||'';screenHardwareId.value=hardwareForScreen(screen.value);if(plans.value.length){planName.value=plans.value[0];loadPlan()}else{newPlan(true)}}}
function payload(){return {ids:targets.value,settings:cloneJson(settings.value),profiles:cloneJson(profiles.value),screen:screen.value,screen_hardware_id:screenHardwareId.value,auto:auto.value,launch_delay:launchDelay.value,smart_launch:smartLaunch.value,smart_limits:limitsFor(smartLimits.value),policy_plan:planName.value.trim(),window_policy:{...planPolicy.value},game_preferences:cloneJson(planGamePrefs.value)}}
let lastPreview=0;
watch(()=>page.value,tab=>{if(tab==='plans')schedulePreview()});
function schedulePreview(){clearTimeout(previewTimer);if(drag)return;previewTimer=setTimeout(updatePreview,130)}
async function updatePreview(){clearTimeout(previewTimer);if(!ready.value||configurationBlocked.value||drag)return;lastPreview=performance.now();const n=++serial;try{const r=await raw('preview',payload());if(n===serial){preview.value=r;previewError.value=''}}catch(e){if(n===serial)previewError.value=e.message}}
watch([checked,selected,settings,profiles,screen],schedulePreview,{deep:true});
watch(()=>[sizeDraft.value.width,settings.value.aspect],()=>{if(settings.value.aspect)sizeDraft.value.height=Math.round(Number(sizeDraft.value.width)*9/16)});
function groupCheck(g){return g.roles.length>0&&g.roles.every(a=>checkedRoleIds.value.has(a.id))}
function toggleGroup(g){const s=new Set(checked.value);if(groupCheck(g))g.roles.forEach(a=>s.delete(a.id));else g.roles.forEach(a=>s.add(a.id));checked.value=[...s]}
function toggleExpanded(name){const s=new Set(expanded.value);s.has(name)?s.delete(name):s.add(name);expanded.value=s}
function queueProgress(id){const row=serverLaunches.value[id];if(!row||row.phase!=='starting')return '';const stage=row.stage==='configuring_window'?'设置窗口':'等待窗口';const seconds=Math.max(0,Math.floor(Number(row.elapsed)||0));return `${stage} · ${seconds}s`}
function fitPreviewName(el){
 const base=el.closest('.big-monitor')?14:12,width=el.clientWidth;if(!width)return;
 const css=getComputedStyle(el),canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
 const text=el.textContent||'';let measured;
 if(ctx){ctx.font=`${css.fontWeight} ${base}px ${css.fontFamily}`;measured=ctx.measureText(text).width}else measured=[...text].reduce((sum,ch)=>sum+(ch.charCodeAt(0)<128?.56:1),0)*base;
 const size=Math.max(11,Math.min(base,Math.floor((width/Math.max(1,measured)*base)*10)/10));
 if(el.style.fontSize!==`${size}px`)el.style.fontSize=`${size}px`;
}
const vPreviewName={mounted(el){const fit=()=>{cancelAnimationFrame(el._previewFitFrame);el._previewFitFrame=requestAnimationFrame(()=>fitPreviewName(el))};el._previewFit=fit;if(typeof ResizeObserver!=='undefined'){el._previewFitObserver=new ResizeObserver(fit);el._previewFitObserver.observe(el)}fit()},updated(el){el._previewFit?.()},unmounted(el){el._previewFitObserver?.disconnect();cancelAnimationFrame(el._previewFitFrame)}};
function closePreviewMenu(restoreFocus=false){previewMenu.value=null;const trigger=previewMenuTrigger;previewMenuTrigger=null;if(restoreFocus&&trigger?.isConnected)trigger.focus({preventScroll:true})}
function showPreviewMenu(event,id){
 event.preventDefault();event.stopPropagation();if(busy.value||planSettling||drag||!roles.value.some(a=>a.id===id))return;
 closeMemberMenus();selected.value=id;previewMenuTrigger=event.currentTarget;
 const rect=event.currentTarget.getBoundingClientRect(),keyboard=event.type==='keydown';
 previewMenu.value={id,x:Math.max(8,Math.min(keyboard?rect.left:event.clientX,innerWidth-228)),y:Math.max(8,Math.min(keyboard?rect.bottom:event.clientY,innerHeight-174))};
 nextTick(()=>document.querySelector('.preview-context-menu button:not(:disabled)')?.focus({preventScroll:true}));
}
function previewWindowKey(event,id){if(event.key==='ContextMenu'||event.key==='F10'&&event.shiftKey||event.key==='Enter'||event.key===' ')showPreviewMenu(event,id)}
function previewMenuKey(event){
 if(event.key==='Escape'){event.preventDefault();event.stopPropagation();closePreviewMenu(true);return}
 if(event.key==='Tab'){closePreviewMenu();return}
 if(!['ArrowDown','ArrowUp','Home','End'].includes(event.key))return;event.preventDefault();
 const buttons=[...event.currentTarget.querySelectorAll('button:not(:disabled)')],current=buttons.indexOf(document.activeElement);
 const index=event.key==='Home'?0:event.key==='End'?buttons.length-1:(current+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length;buttons[index]?.focus();
}
function outsidePreviewMenu(event){if(previewMenu.value&&!event.target.closest?.('.preview-context-menu'))closePreviewMenu()}
function escapePreviewMenu(event){if(event.key==='Escape'&&previewMenu.value){event.preventDefault();closePreviewMenu(true)}}
function dismissPreviewMenu(){closePreviewMenu()}
async function previewAction(action){const id=previewMenu.value?.id;if(!id)return;closePreviewMenu();if(action==='launch')await launchRole(id,true);else if(action==='close')await closeMember(id);else editRole(id)}
watch([page,modal],dismissPreviewMenu);
onMounted(()=>{document.addEventListener('pointerdown',outsidePreviewMenu);window.addEventListener('keydown',escapePreviewMenu);window.addEventListener('resize',dismissPreviewMenu);document.addEventListener('scroll',dismissPreviewMenu,true)});
onUnmounted(()=>{document.removeEventListener('pointerdown',outsidePreviewMenu);window.removeEventListener('keydown',escapePreviewMenu);window.removeEventListener('resize',dismissPreviewMenu);document.removeEventListener('scroll',dismissPreviewMenu,true)});
function nameFor(id){const a=roles.value.find(a=>a.id===id);return a?.nickname||a?.name||'角色'}
function previewTitle(id,r){const a=roles.value.find(a=>a.id===id);return `${nameFor(id)} · ${a?.server||'待确认区服'}\n${r[2]} × ${r[3]} · ${states.value[id]?.running?'运行中':'未运行'}`}
function roleSize(a){const p=profiles.value[a.id]||settings.value;return `${p.width||settings.value.width} × ${p.height||settings.value.height}`}
function status(a){if(isLaunching(a.id))return a.proxy_id?'代理准备中':'正在启动';if(states.value[a.id]?.running)return proxyRoutes.value[a.id]?.active?(proxyRoutes.value[a.id]?.provider==='laoyu'?'老鱼代理':'TCP 代理'):'运行中';if(a.proxy_id)return '代理已绑定';if(a.imported&&a.cache_mode!=='fresh-single-role')return '需重新绑定';return a.confirmed||a.display_name?'已就绪':'待完善信息'}
function offlineLabel(a){
 if(states.value[a.id]?.running||isLaunching(a.id))return '';
 const closed=Number(states.value[a.id]?.last_closed_at);
 if(!Number.isFinite(closed)||closed<=0)return '';
 const minutes=Math.floor(Math.max(0,activityNow.value-closed*1000)/60000);
 const hours=Math.floor(minutes/60),days=Math.floor(hours/24);
 if(days)return `暂歇 ${days}d${hours%24?' '+hours%24+'h':''}`;
 return `暂歇 ${hours?hours+'h ':''}${minutes%60}m`;
}
function activityLabel(a){const label=status(a);if(!states.value[a.id]?.running&&!isLaunching(a.id)&&launchError(a.id))return '启动失败';return ['已就绪','代理已绑定'].includes(label)?offlineLabel(a)||label:label}
function activityTitle(a){
 const text=offlineLabel(a),network=advancedVisible.value?'网络：'+proxyLabel(a.proxy_id):'';
 return [text?'距上次关闭游戏窗口的时间':'',text?status(a)+' · 上次关闭：'+new Date(Number(states.value[a.id].last_closed_at)*1000).toLocaleString('zh-CN',{hour12:false}):'',network].filter(Boolean).join('\n');
}
async function launchRole(id,withinScheme=false){if(batchLaunching.value||isLaunching(id))return;launchFeedback.value[id]={phase:'requesting',error:''};try{const r=await execute(withinScheme?'start_member':'single_start',withinScheme?{...payload(),id}:{id});selected.value=id;launchFeedback.value[id]={phase:'done',error:''};if(r.needs_rebind){modal.value='rebind';return}if(r.pending){tell('已启动')}else tell(r.proxy?(proxyEngine.value.backend==='laoyu'?'正在准备老鱼线路并绑定角色':'正在准备 TCP 代理，请完成管理员授权'):r.focused?'已定位游戏窗口':withinScheme?'正在启动，将使用本方案的尺寸和位置':'正在等待游戏窗口，默认 960 × 540');await refresh()}catch(e){launchFeedback.value[id]={phase:'failed',error:e.message}}}

function editMeta(id){selected.value=id;const a=roles.value.find(a=>a.id===id);metaDraft.value={display_name:a.display_name||a.nickname||a.name||'',display_server:a.display_server||a.server||'',note:a.note||'',group:a.group||'未分组',proxy_id:a.proxy_id||'',device_identity:a.device_identity?cloneJson(a.device_identity):null,game_preferences:inheritGamePrefs(a.game_preferences)};modal.value='meta'}
function devicePhaseLabel(phase){return ({off:'保存配置：未启用',configured:'已配置，待下次启动',loaded:'本次启动已加载，尚未核验',unverified:'当前窗口未核验',checked:'上次核验时已启用',component_inactive:'上次核验时未启用',check_failed:'无法确认当前状态'})[phase]||'尚未核验'}
function deviceStatusFor(id){const summary=deviceSummaries.value[id]||{phase:'off'};const checked=deviceChecks.value[id];if(['loaded','unverified'].includes(summary.phase)&&checked?.pid===summary.pid&&checked?.stamp===summary.stamp)return checked;return summary}
async function checkDevice(){if(deviceChecking.value)return;const id=selected.value;deviceChecking.value=true;try{deviceChecks.value[id]=await raw('device_check',{id})}catch(e){tell(e.message)}finally{deviceChecking.value=false}}
async function generateDeviceProfile(){if(metaDraft.value.device_identity&&!window.confirm('重新生成会改变设备参数。保存后，角色下次启动将使用新参数。确定继续吗？'))return;try{metaDraft.value.device_identity=await execute('device_profile',{id:selected.value});tell('已生成独立设备参数，默认关闭；保存角色后保留')}catch{}}
async function disableRoleComponents(){metaDraft.value.proxy_id='';if(metaDraft.value.device_identity)metaDraft.value.device_identity={...metaDraft.value.device_identity,enabled:false};await saveMeta()}
async function saveMeta(){try{await execute('role_meta',{ids:[selected.value],...Object.fromEntries(Object.entries(metaDraft.value).filter(([key])=>!greenMode.value||!['proxy_id','device_identity'].includes(key)||(key==='proxy_id'&&metaDraft.value.proxy_id===''&&chosen.value?.proxy_id)||(key==='device_identity'&&metaDraft.value.device_identity?.enabled!==true&&chosen.value?.device_identity?.enabled===true)))});modal.value='';await refresh();tell('角色设置已保存')}catch{}}
function askRemove(ids){if(!ids.length){tell('请先勾选要删除的角色');return}removeIds.value=[...ids];modal.value='remove'}
async function removeRoles(){try{const n=await execute('remove_roles',{ids:removeIds.value});if(removeIds.value.includes(selected.value))selected.value='';readCandidate.value=null;modal.value='';await refresh();profiles.value=cloneJson(cfg.value.window_profiles||{});await updatePreview();tell(`已删除 ${n} 个角色，缓存保留，可从已移除列表恢复`)}catch{}}
async function restoreRole(id){try{await execute('restore_role',{id});await refresh();profiles.value=cloneJson(cfg.value.window_profiles||{});tell('角色已恢复；需要时重新加入排列方案')}catch{}}
function openGroup(kind,name=''){groupAction.value=kind;groupOld.value=name;groupName.value=kind==='rename'?name:'';modal.value='group'}
async function saveGroup(){try{const p={kind:groupAction.value,name:groupAction.value==='rename'?groupOld.value:groupName.value,new:groupName.value,ids:targets.value};await execute('group',p);expanded.value.add(groupName.value);modal.value='';await refresh()}catch{}}
async function ungroup(name){try{await execute('group',{kind:'remove',name});await refresh()}catch{}}
async function chooseGame(){const path=await window.pywebview.api.choose_folder();if(path)gamePath.value=path}
async function applySizes(){if(!checked.value.length){tell('请先为方案添加角色');return}try{profiles.value=applyRoleSizes(profiles.value,checked.value,sizeDraft.value,settings.value.aspect);tell('已修改本方案的窗口尺寸')}catch(e){tell(e.message)}}
async function detectGame(automatic=false){if(detectingGame.value)return;const draft=gamePath.value;detectingGame.value=true;gameDetectMessage.value='正在检查游戏安装位置…';try{const result=await raw('detect_game',{automatic});detectedGames.value=result.candidates||[];if(result.saved){await refresh(false,true);if(gamePath.value===draft)gamePath.value=result.candidates[0].path;gameDetectMessage.value='已自动检测并保存游戏目录';tell(gameDetectMessage.value)}else if(automatic&&result.current_valid){gameDetectMessage.value='当前游戏目录有效'}else if(!detectedGames.value.length){gameDetectMessage.value='未找到游戏，请打开原游戏后重新检测，或手动浏览目录';if(automatic&&!modal.value)modal.value='directory'}else{gameDetectMessage.value=detectedGames.value.length===1?'已找到游戏，点击保存并识别即可使用':'检测到多个安装目录，请选择后保存';if(detectedGames.value.length===1&&gamePath.value===draft)gamePath.value=detectedGames.value[0].path;if(automatic&&!modal.value)modal.value='directory'}}catch(e){gameDetectMessage.value=e.message}finally{detectingGame.value=false}}
function cacheBytes(value){return value>=1073741824?(value/1073741824).toFixed(2)+' GB':value>=1048576?(value/1048576).toFixed(1)+' MB':value>=1024?(value/1024).toFixed(1)+' KB':value+' B'}
async function askPurge(record){purgeTarget.value=record;purgeInfo.value=null;purgeError.value='';modal.value='purge';try{const info=await execute('inspect_removed',{id:record.role.id});if(purgeTarget.value?.role.id===record.role.id)purgeInfo.value=info}catch(e){purgeError.value=e.message}}
async function purgeRemoved(){if(!purgeTarget.value||!purgeInfo.value)return;try{const result=await execute('delete_removed',{id:purgeTarget.value.role.id,confirmed:true,cleanup_token:purgeInfo.value.token});await refresh(false,true);purgeTarget.value=null;purgeInfo.value=null;modal.value='removed';tell('已删除角色私有缓存与记录，私有文件大小 '+cacheBytes(result.bytes))}catch(e){purgeInfo.value=null;purgeError.value=e.message}}
async function saveGame(){try{gamePath.value=await execute('game',{path:gamePath.value});await refresh();pathExpanded.value=false;modal.value='';tell('游戏目录已保存')}catch{}}
const {visibleTools,pinnedTools,shortcuts,customize,toolMenu,detached,openTool,openPinned,tabAttrs,menu:tabMenu,hint:tabHint,runMenu,refs:tabRefs,states:tabStates,pending:tabPending}=useTabWindows({
 page,navigate,tell,greenMode,assistantAvailable,hiddenNavItems,launchRole,notifyExit,setExitAlerts,uiScaleState
});
watch(()=>detached.has('assistant'),(open,wasOpen)=>{
 if(wasOpen&&!open)assistantResume.value=true
})
onMounted(()=>{
 window.__assistantContext=()=>({
  installedAt:assistantPlugin.value?.installed_at,
  roles:roles.value.map(({id,name,nickname,server,display_name,display_server,group,confirmed,server_id,short_id})=>({id,name,nickname,server,display_name,display_server,group,confirmed,server_id,short_id})),
  states:states.value,greenMode:greenMode.value,blocked:batchLaunching.value||busy.value,
  launching:roles.value.filter(r=>isLaunching(r.id)).map(r=>r.id)
 })
 window.__assistantSettings=()=>openSettings('plugins')
})
onUnmounted(()=>{delete window.__assistantContext;delete window.__assistantSettings})
function openAssistant(){
 if(hiddenNavItems.value.includes('assistant'))return manageTools()
 if(pinnedTools.value.includes('assistant'))return openPinned('assistant')
 return openTool('assistant')
}
function navigate(next){
 if(next!==page.value&&shortcuts.value.some(t=>t.id===page.value)){
  try{tabRefs[page.value]?.value?.captureDetachedState?.()}
  catch(error){tell(error.message);return Promise.resolve(false)}
 }
 if(next==='assistant'&&!assistantAvailable.value)return Promise.resolve(false);if(next==='tools'&&!visibleTools.value.length)return Promise.resolve(false);if(next===page.value)return Promise.resolve(true);return changePlanContext(()=>{if(page.value==='settings'&&next!=='settings')modal.value='';if(next===page.value)return;if(next==='manager'){workspaceSelection={ids:[...checked.value],selected:selected.value,profiles:cloneJson(profiles.value),clean:!planDirty.value};checked.value=[];selected.value=''}else if(workspaceSelection){if(workspaceSelection.clean&&cfg.value.layout_plans?.[activePlan.value]){planName.value=activePlan.value;loadPlan()}else{checked.value=workspaceSelection.ids.filter(id=>roles.value.some(a=>a.id===id));selected.value=roles.value.some(a=>a.id===workspaceSelection.selected)?workspaceSelection.selected:'';profiles.value=Object.fromEntries(Object.entries(workspaceSelection.profiles).filter(([id])=>roles.value.some(a=>a.id===id)))}workspaceSelection=null}page.value=next;filter.value='';statusFilter.value='全部'})}
function requestLauncherClose(){
  if(configurationRestoring.value){tell('配置正在恢复，请稍候');return true}
  if(configuration.value.needed){raw('finish_close').catch(error=>tell(error.message));return true}
  if(['installing','restarting'].includes(updateInfo.value.phase)){tell('正在安装更新，请稍候');return true}
  if(planClosing.value)return true;
  if(planTransition.value||batchLaunching.value||busy.value||Object.values(launchFeedback.value).some(s=>s.phase==='requesting')){tell('当前操作正在处理，请稍后再关闭');return true}
  (async()=>{
    if(page.value==='manager'&&!await navigate('plans'))return;
    planClosing.value=true;
    try{if(await flushPlanSave())await raw('finish_close')}
    catch(error){tell(error.message)}
    finally{planClosing.value=false}
  })();
  return true;
}
onMounted(()=>{window.__requestLauncherClose=requestLauncherClose;window.__launchSavedPlanFromTray=launchSavedPlanFromTray});
onUnmounted(()=>{delete window.__requestLauncherClose;delete window.__launchSavedPlanFromTray});
function switchPlan(name){const current=name===activePlan.value;return changePlanContext(()=>{const target=current?activePlan.value:name;if(!cfg.value.layout_plans?.[target])throw Error('方案已变化，请刷新后重试');planName.value=target;loadPlan()})}
async function openCopyPlan(){await changePlanContext(()=>{if(!activePlan.value)throw Error('请先保存当前方案');let name=`${activePlan.value} 副本`,i=2;while(plans.value.includes(name))name=`${activePlan.value} 副本 ${i++}`;copyDraft.value={name:activePlan.value,new_name:name};copyError.value='';modal.value='copy-plan';nextTick(()=>{const input=document.getElementById('copy-plan-name');input?.focus();input?.select()})})}
async function copyPlan(){
 if(copyWorking.value)return;const name=copyDraft.value.new_name.trim();copyError.value='';
 if(!name){copyError.value='请填写新方案名称';return}if(name.length>60){copyError.value='方案名称最多60字';return}if(plans.value.includes(name)){copyError.value='已有同名方案，请使用其他名称';return}
 copyWorking.value=true;
 try{await changePlanContext(async()=>{try{const result=await raw('copy_plan',{name:copyDraft.value.name,new_name:name});const saved=typeof result==='string'?result:result?.name||name;planConfigRevision++;await refresh(false,true);if(!cfg.value.layout_plans?.[saved])throw Error('方案已复制，请刷新后查看');planName.value=saved;loadPlan();modal.value='';tell('方案已复制')}catch(error){copyError.value=error.message||'复制失败';return false}})}finally{copyWorking.value=false}
}
function resetNewPlan(persist=false){let name='新建方案',i=2;while(plans.value.includes(name))name=`新建方案 ${i++}`;planName.value=name;activePlan.value='';checked.value=[];selected.value='';profiles.value={};sizeDraft.value={width:960,height:540};settings.value={width:960,height:540,columns:3,gap:8,padding:8,aspect:true,start_x:0,start_y:0,offset_x:100,offset_y:100,mode:'网格排列'};auto.value=false;launchDelay.value=0;smartLaunch.value=false;smartLimits.value=limitsFor();planPolicy.value={};planGamePrefs.value=inheritGamePrefs();screenHardwareId.value=hardwareForScreen(screen.value);screenMatchWarning.value='';planBaseline.value=persist?'new-plan':planFingerprint();planSaveError.value='';schedulePreview()}
function newPlan(force=false){return force?resetNewPlan():changePlanContext(async()=>{resetNewPlan(true);return flushPlanSave()})}
async function showPlanFrame(){const r=await window.pywebview.api.group_frames('show',{plan:activePlan.value});tell(r.ok?'本方案分组框已显示，点击框上“收起”隐藏':r.error)}
function loadPlan(){const p=cfg.value.layout_plans?.[planName.value];if(!p)return;settings.value={width:960,height:540,columns:3,gap:8,padding:8,aspect:true,start_x:0,start_y:0,offset_x:100,offset_y:100,mode:'网格排列',...cloneJson(p.settings||{})};profiles.value=cloneJson(p.windows||{});checked.value=(p.roles||[]).filter(id=>roles.value.some(a=>a.id===id));selected.value=checked.value[0]||'';auto.value=!!p.auto;launchDelay.value=Number(p.launch_delay)||0;smartLaunch.value=p.smart_launch===true;smartLimits.value=limitsFor(p.smart_limits);planPolicy.value={...p.window_policy};planGamePrefs.value=inheritGamePrefs(p.game_preferences);activePlan.value=planName.value;const target=planScreen(p);screen.value=target?.id||'';screenHardwareId.value=p.screen_hardware_id||hardwareForScreen(screen.value);screenMatchWarning.value=target?'':'方案的目标屏幕无法唯一识别，请重新选择目标屏幕';planBaseline.value=planFingerprint();planSaveError.value='';schedulePreview()}
function deletePlan(){return changePlanContext(async()=>{
  if(!activePlan.value||!confirm(`删除启动方案“${activePlan.value}”？角色和账号缓存会保留。`))return;
  clearTimeout(planSaveTimer);
  await execute('delete_plan',{name:activePlan.value});
  planConfigRevision++;
  await refresh();
  if(plans.value.length){planName.value=plans.value[0];loadPlan()}else resetNewPlan();
})}
const memberPickerCollapsed=ref(new Set()),memberPickerSearchCollapsed=ref(new Set());
try{const saved=JSON.parse(localStorage.getItem('plan-member-picker-collapsed')||'[]');if(Array.isArray(saved))memberPickerCollapsed.value=new Set(saved.filter(name=>typeof name==='string'))}catch{}
watch(filter,()=>{memberPickerSearchCollapsed.value=new Set()});
function memberPickerOpen(name){return !(filter.value.trim()?memberPickerSearchCollapsed.value:memberPickerCollapsed.value).has(name)}
function toggleMemberPicker(name){const searching=!!filter.value.trim(),target=searching?memberPickerSearchCollapsed:memberPickerCollapsed;const next=new Set(target.value);next.has(name)?next.delete(name):next.add(name);target.value=next;if(!searching)try{localStorage.setItem('plan-member-picker-collapsed',JSON.stringify([...next]))}catch{}}
function openMembers(){memberDraft.value=[...checked.value];filter.value='';statusFilter.value='全部';modal.value='members'}
function confirmMembers(){checked.value=memberDraft.value.filter(id=>roles.value.some(a=>a.id===id));if(!checked.value.includes(selected.value))selected.value=checked.value[0]||'';modal.value='';schedulePreview()}
function removeMember(id){checked.value=checked.value.filter(key=>key!==id);if(selected.value===id)selected.value=checked.value[0]||''}
async function launchSavedPlanFromTray(name){
 if(trayLaunching.value||queueBusy.value||batchLaunching.value||busy.value||planTransition.value||planClosing.value||assistantTaskActive.value)return {ok:false,error:'当前操作尚未结束，请在主界面查看启动队列'};
 if(!ready.value)return {ok:false,error:'主界面尚未就绪，请稍候'};
 trayLaunching.value=true;
 const fail=message=>{tell(message);return {ok:false,error:message}};
 try{
  if(typeof name!=='string'||!name)return fail('请选择已保存方案');
  const consentApi=window.pywebview?.api?.usage_consent;
  if(consentApi){const consent=await consentApi('status');if(!consent.ok||consent.data?.accepted!==true)return fail('请先在主界面阅读并同意使用须知')}
  await fetchConfiguration();if(configurationBlocked.value)return fail('配置需要恢复，请先在主界面处理');
  if(!await flushPlanSave())return fail(planSaveError.value||'当前方案尚未保存，请在主界面处理');
  await refresh(false,true);if(configurationBlocked.value)return fail('配置需要恢复，请先在主界面处理');
  if(!cfg.value.layout_plans?.[name])return fail('方案已不存在，请重新选择');
  if(!await navigate('plans')||!await switchPlan(name))return fail('未能切换到指定方案，请在主界面查看');
  if(screenMatchWarning.value)return fail(screenMatchWarning.value);
  const ids=[...targets.value],seconds=Number(launchDelay.value);
  if(!ids.length)return fail('方案没有可启动角色，请先添加角色');
  if(!Number.isFinite(seconds)||seconds<0||seconds>300)return fail('启动间隔需为 0～300 秒');
  if(ids.length>1&&ids.some(id=>{const role=roles.value.find(a=>a.id===id);return !role?.confirmed&&!role?.display_name?.trim()}))return fail('请先填写角色名称后再批量启动');
  void start();
  return {ok:true,accepted:true,plan:name};
 }catch(error){return fail(error.message||'未能启动方案')}
 finally{trayLaunching.value=false}
}

async function startSavedPlan(name){if(await switchPlan(name))await start()}
const arranging=ref(false)
async function arrange(){
 if(busy.value||arranging.value)return
 if(screenMatchWarning.value){tell(screenMatchWarning.value);return}
 arranging.value=true
 try{
  const result=await execute('arrange',{...payload(),details:true})
  const {count,skipped,issues}=typeof result==='number'?{count:result,skipped:0,issues:[]}:result
  const summary=[`已排列 ${count} 个窗口`]
  if(skipped)summary.push(`跳过 ${skipped} 个未确认运行的角色`)
  if(issues.length)summary.push(`${issues.length} 个异常，${issues[0]}`)
  tell(summary.join(' · '))
  void refresh().catch(()=>tell(summary[0]+'，状态刷新失败'))
 }catch{}finally{arranging.value=false}
}
async function restore(){try{const n=await execute('restore');tell(`已恢复 ${n} 个窗口位置`)}catch{}}
function planRunning(name){return (cfg.value.layout_plans?.[name]?.roles||[]).filter(id=>states.value[id]?.running).length}
async function closePlanWindows(name){try{const n=await execute('close_plan',{name,force:true});tell(n?`已关闭“${name}”的 ${n} 个游戏窗口`:'该方案没有可关闭的已跟踪窗口');await refresh()}catch{}}
async function closeMember(id){try{const n=await execute('close',{ids:[id],force:true});tell(n?`已关闭 ${nameFor(id)}`:'没有可关闭的已跟踪进程');launchFeedback.value[id]={phase:'done',error:''};await refresh()}catch{}}
async function closeRoles(all=false){try{const ids=all?roles.value.map(a=>a.id):targets.value;const n=await execute('close',{ids,force:true});tell(`已关闭 ${n} 个游戏窗口`);await refresh()}catch{}}
async function start(){
  if(configurationBlocked.value){tell('配置需要恢复，请先在主界面处理');return}
  if(queueBusy.value){queueOpen.value=true;tell('请等待当前队列完成，或停止后续启动');return}
  if(screenMatchWarning.value){tell(screenMatchWarning.value);return}
  const options=payload(),ids=[...options.ids],seconds=Number(launchDelay.value);
  if(!ids.length){tell('请先为方案添加角色');return}
  if(!Number.isFinite(seconds)||seconds<0||seconds>300){tell('启动间隔需为 0～300 秒');return}
  if(ids.length>1&&ids.some(id=>{const role=roles.value.find(a=>a.id===id);return !role?.confirmed&&!role?.display_name?.trim()})){tell('请先填写角色名称后再批量启动');return}
  queueOpen.value=true;
  try{await launchQueue.run(ids,{delay:seconds,layoutIds:ids,options:cloneJson(options),name:planName.value,names:Object.fromEntries(ids.map(id=>[id,nameFor(id)]))})}catch(e){tell(e.message)}
}


async function rebind(){try{const a=await execute('reset_legacy',{id:selected.value});modal.value='';await refresh();selected.value=a.id;checked.value=[a.id];if(page.value==='manager')await launchRole(a.id);else await start()}catch{}}
function openAddRole(){if(busy.value)return;addDraft.value={display_name:'',display_server:''};addError.value='';modal.value='add-role'}
async function add(){
 if(busy.value)return;
 addError.value='';
 try{const a=await execute('add',{display_name:addDraft.value.display_name.trim(),display_server:addDraft.value.display_server.trim()});await refresh();selected.value=a.id;checked.value=[a.id];expanded.value.add(a.group||'未分组');modal.value='';tell('角色已添加')}
 catch(error){addError.value=error.message||'角色未能添加'}
}
async function readRole(id=selected.value,quiet=false){if(greenMode.value||busy.value||!id||reading.value||readCandidate.value)return;const sequence=++identityReadSequence;reading.value=true;try{const candidate=await raw('read',{id});if(greenMode.value||sequence!==identityReadSequence)return;const role=roles.value.find(a=>a.id===id);if(!role)return;if(role?.target_short_id&&(role.target_short_id!==candidate.short_id||role.target_server_id!==candidate.server_id))throw Error('当前登录角色与目标角色不符，请切换角色');readCandidate.value=candidate;readId.value=id;modal.value='confirm';}catch(e){if(!quiet&&!greenMode.value&&sequence===identityReadSequence)tell(e.message)}finally{reading.value=false}}
async function confirmRole(){if(greenMode.value||!readCandidate.value||busy.value)return;try{await execute('confirm',{id:readId.value,identity:readCandidate.value});readCandidate.value=null;modal.value='';await refresh();tell('角色信息已确认保存')}catch{}}
function rejectRole(){readCandidate.value=null;modal.value='';}
function editRole(id){selected.value=id;const a=profiles.value[id]||{};const rect=preview.value.rects[id]||[preview.value.work[0]+8,preview.value.work[1]+8];editor.value={width:a.width||settings.value.width,height:a.height||settings.value.height,x:a.x??rect[0],y:a.y??rect[1]};modal.value='window'}
async function openLayout(){if(await navigate('plans'))modal.value='layout'}
async function saveWindow(){profiles.value[selected.value]={...editor.value};modal.value='';schedulePreview();tell('已修改本方案的角色窗口设置')}
function rectStyle(rect){const w=preview.value.work;return {left:`${(rect[0]-w[0])/w[2]*100}%`,top:`${(rect[1]-w[1])/w[3]*100}%`,width:`${rect[2]/w[2]*100}%`,height:`${rect[3]/w[3]*100}%`}}
let planMoveFailed=false,planSettling=false;
const planMover=liveMover(async job=>{if(configurationBlocked.value)throw Error('配置需要恢复，已停止移动窗口');const r=await window.pywebview.api.running_windows('place',job);if(!r.ok)throw Error(r.error);const failed=r.data.results.filter(x=>!x.ok);if(failed.length)throw Error(failed.map(x=>x.error).join('；'));return r.data},()=>{},e=>{planMoveFailed=true;tell('实时移动失败：'+e.message)});
function press(e,id){closePreviewMenu();if(e.button!==0||busy.value||planSettling)return;serial++;planMoveFailed=false;selected.value=id;const stage=e.currentTarget.parentElement.getBoundingClientRect();const tracked=states.value[id];planMover.reset();drag={id,sx:e.clientX,sy:e.clientY,stage,rects:cloneJson(preview.value.rects),frame:[...preview.value.frame],moved:false,runtime:tracked?.running&&tracked.pid&&tracked.stamp?{id:`${tracked.pid}:${tracked.stamp}`,pid:tracked.pid,stamp:tracked.stamp}:null};e.currentTarget.setPointerCapture(e.pointerId)}
function move(e){if(!drag)return;const dx=e.clientX-drag.sx,dy=e.clientY-drag.sy;if(!drag.moved&&Math.abs(dx)+Math.abs(dy)<4)return;if(!drag.moved){clearTimeout(previewTimer);for(const [id,r] of Object.entries(drag.rects))profiles.value[id]={x:r[0],y:r[1],width:r[2]-drag.frame[0],height:r[3]-drag.frame[1]};settings.value.mode='自定义坐标';drag.moved=true}const r=drag.rects[drag.id],w=preview.value.work,scale=drag.stage.width/w[2];const [mx,my]=snapMove({[drag.id]:r},[dx/scale,dy/drag.stage.height*w[3]],Object.entries(drag.rects).filter(([id])=>id!==drag.id).map(([,rect])=>rect),[w],Math.min(32,8/scale),e.altKey);profiles.value[drag.id].x=r[0]+mx;profiles.value[drag.id].y=r[1]+my;const position=[r[0]+mx,r[1]+my,r[2],r[3]];preview.value.rects[drag.id]=position;if(drag.runtime)planMover.push({windows:[drag.runtime],rects:{[drag.runtime.id]:position}})}
async function release(){if(!drag)return;const moved=drag.moved,runtime=drag.runtime;drag=null;if(moved){planSettling=true;await planMover.flush();planSettling=false;schedulePreview();schedulePlanSave();if(!planMoveFailed)tell(runtime?'运行窗口已实时移动，布局将自动保存':'已调整布局，将自动保存')}}
let disposed=false;
async function init(){if(disposed||ready.value)return;ready.value=true;try{await fetchConfiguration();await refresh(true);if(!configurationBlocked.value){await nextTick();await updatePreview();detectGame(true);updateAction('startup')}if(disposed)return;pollTimer=setInterval(()=>pollSnapshot().catch(()=>{}),3000)}catch(e){ready.value=false;tell(e.message)}}
onMounted(()=>{if(window.pywebview?.api)init();else window.addEventListener('pywebviewready',init,{once:true})});
onUnmounted(()=>{disposed=true;window.removeEventListener('pywebviewready',init);clearInterval(pollTimer);clearTimeout(previewTimer);planMover.flush()});
</script>

<template>
<div class="shell compact-workbench" :inert="!!tabPending||planTransition||planClosing||configurationBlocked||trayLaunching" :class="{'management-page':page==='manager',['role-view-'+roleView]:page==='manager','sidebar-collapsed':sidebarCollapsed&&!topNav,'nav-top':topNav,'plans-page':page==='plans'}">
 <div v-if="tabHint" class="tab-drag-hint" :style="{left:tabHint.x+'px',top:tabHint.y+'px'}">运行窗口</div>
 <div v-if="tabMenu" class="tab-pop-menu" :style="{left:tabMenu.x+'px',top:tabMenu.y+'px'}">
  <button v-if="tabMenu.key!=='windows'" autofocus @click="customize(tabMenu.key)">{{pinnedTools.includes(tabMenu.key)?'取消固定':'固定到主导航'}}</button>
  <button v-else autofocus @click="runMenu">{{detached.has(tabMenu.key)?'↙　收回主窗口':'↗　在独立窗口中打开'}}</button>
 </div>
 <aside class="sidebar">
  <div class="brand"><img class="brand-icon" :src="appIcon" alt="软件图标"><div><strong>{{brand.name}}</strong><small>{{greenMode?'绿玩模式 · 独立运行':'数据模式 · 独立运行'}}</small></div></div>
  <div class="sidebar-nav-heading"><div class="nav-caption">工作台</div><button class="sidebar-toggle" @click="toggleSidebar" :disabled="sidebarSaving" :aria-expanded="!sidebarCollapsed" :aria-label="sidebarCollapsed?'展开侧栏':'收起侧栏'" :title="sidebarCollapsed?'展开侧栏':'收起侧栏'"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" :class="{collapsed:sidebarCollapsed}"><path d="m14 7-5 5 5 5"/></svg></button></div>

  <button class="nav-item" :class="{active:page==='plans'}" title="启动方案" aria-label="启动方案" @click="navigate('plans')"><svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 9h18M9 9v12"/></svg><span class="nav-label">启动方案</span><b>主</b></button>
  <button class="nav-item" :class="{active:page==='windows'}" v-bind="tabAttrs('windows')" aria-label="运行窗口"><svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="7" width="14" height="14" rx="2"/><path d="M7 3h12a2 2 0 0 1 2 2v12M3 11h14"/></svg><span class="nav-label">运行窗口</span></button>
  <button class="nav-item" :class="{active:page==='manager'}" title="角色管理" aria-label="角色管理" @click="navigate('manager')"><svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/></svg><span class="nav-label">角色管理</span><em>{{roles.length}}</em></button>
  <button v-if="visibleTools.length" class="nav-item" :class="{active:page==='tools'}" title="小工具" aria-label="小工具" @click="navigate('tools')">
   <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/><path d="m17.5 2 4.5 4.5-4.5 4.5L13 6.5z"/></svg>
   <span class="nav-label">小工具</span><span v-if="toolReminders" class="nav-reminder-count" :title="toolReminders+' 项寄养或结界卡已到期'" :aria-label="toolReminders+' 项到期提醒'">{{toolReminders}}</span>
  </button>
  <button v-for="tool in shortcuts" :key="tool.id" class="nav-item" :aria-label="tool.label" :title="tool.label+' · 右键取消固定'"
    :class="{active:page===tool.id}" :aria-current="page===tool.id?'page':null" :data-shortcut="tool.id"  :data-popout="detached.has(tool.id)||null" @click="openPinned(tool.id)" @contextmenu.prevent="toolMenu($event,tool.id)">
   <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path :d="tool.icon"/></svg>
   <span class="nav-label">{{tool.label}}</span><b v-if="tool.id==='assistant'&&assistantTaskActive">运行中</b>
  </button>

  <button class="nav-item" :class="{active:page==='settings'}" title="设置" aria-label="设置" @click="openSettings()"><svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 3-.6 2.1-2 .9L4.3 5.5 2.8 8l1.5 1.7-.2 2.3L3 13.8l1.5 2.6 2.2-.4 1.9 1.2L9 20h3l.7-2.1 2-.9 2.1.5 1.5-2.6-1.5-1.7.2-2.3 1.1-1.8-1.5-2.6-2.2.4-1.9-1.2L12 3H9Z"/><circle cx="10.5" cy="11.5" r="3"/></svg><span class="nav-label">设置</span></button>
  <button class="nav-item" :class="{active:page==='about'}" title="关于" aria-label="关于" @click="navigate('about')">
   <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.5"/></svg><span class="nav-label">关于</span>
  </button>
  <div class="sidebar-bottom"><p><i></i> 数据保存在本机</p><button v-if="updateInfo.release" class="update-available" @click="openSettings('updates')" :aria-label="'发现新版 v'+updateInfo.release.version" :title="'发现新版 v'+updateInfo.release.version"><svg class="sidebar-update-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12m-4-4 4 4 4-4M5 17v4h14v-4"/></svg><span>发现新版 v{{updateInfo.release.version}}</span></button><small>{{ready?'v'+brand.version+(brand.local_build?' · 本地测试版':brand.release_channel==='experimental'?' · 实验版':''):'正在连接本机服务…'}}</small></div>
 </aside>
 <footer v-if="dawn" class="dawn-footer"><span>v{{brand.version}}</span><span>运行角色　{{running}}</span><WindowTrends v-if="running&&ready" compact/><span class="dawn-end">{{greenMode?'绿玩模式':'数据模式'}}　·　数据保存在本机</span></footer>
 <main class="main" v-show="page==='plans'||page==='manager'">
  <header class="page-header workspace-header"><div><div class="title-line"><h1>{{page==='plans'?'启动方案':'角色管理'}}</h1><span v-if="page==='plans'" class="plan-summary">已选 {{checked.length}}　运行中 {{running}}</span><div v-else class="manager-stats"><span>已保存 {{cfg.accounts.length}}</span><span>运行中 {{running}}</span><span>待确认 {{cfg.pending.length}}</span></div></div></div><div class="header-actions plan-main-actions" v-if="page==='plans'"><button class="primary" :disabled="busy||queueBusy||!ready||!checked.length" @click="start">{{batchLaunching?batchProgress:'启动当前组合'}} <span class="action-count">{{checked.length}}</span></button><button v-if="queueState.dispatching" class="danger-outline plan-stop-launch" :disabled="queueState.stopped" @click="stopLaunchQueue" title="停止后续启动，保留已打开的游戏窗口">{{queueState.stopped?'正在终止…':'终止'}}</button><button v-if="queueState.items.length" class="queue-trigger" :class="{active:queueBusy}" @click="queueOpen=!queueOpen" :aria-expanded="queueOpen">启动队列 {{queueReady}} / {{queueState.items.length}}<span v-if="queueFailed" class="queue-failure-count">{{queueFailed}} 失败</span></button><details class="close-actions"><summary :aria-disabled="busy" title="直接结束所选范围内的游戏，跳过游戏确认">关闭 ▾</summary><div class="workspace-action-menu"><button :disabled="busy||!targets.some(id=>states[id]?.running)" @click="closeRoles();$event.currentTarget.closest('details').open=false">关闭当前组合 <small>{{targets.filter(id=>states[id]?.running).length}} 个运行中</small></button><button v-if="planDirty&&activePlan" :disabled="busy||!planRunning(activePlan)" @click="closePlanWindows(activePlan);$event.currentTarget.closest('details').open=false" :title="'按已保存成员关闭：'+activePlan">关闭已保存方案 <small>{{activePlan}}</small></button><button class="close-all-action" :disabled="busy||!running" @click="closeRoles(true);$event.currentTarget.closest('details').open=false">关闭全部游戏 <small>{{running}} 个运行中</small></button></div></details></div><div class="header-actions workspace-actions" v-else><button v-if="!greenMode" @click="readRole()" :disabled="busy||reading||!selected||!states[selected]?.running" title="在列表中选择已启动并登录的角色，读取游戏名称和区服">{{reading?'读取中…':'读取角色信息'}}</button><button v-if="queueState.items.length" class="queue-trigger" :class="{active:queueBusy}" @click="queueOpen=!queueOpen" :aria-expanded="queueOpen">启动队列 {{queueReady}} / {{queueState.items.length}}<span v-if="queueFailed" class="queue-failure-count">{{queueFailed}} 失败</span></button><button class="primary" @click="openAddRole" :disabled="busy">＋ 添加角色</button></div><section class="launch-queue-panel" v-if="queueOpen&&queueState.items.length" aria-label="方案启动队列" @keydown.esc.stop="queueOpen=false"><div class="queue-heading"><div><strong :title="queueState.name">启动队列 · {{queueState.name}}</strong><small>{{queueState.dispatching?queueState.message:queuePending?'正在等待窗口就绪':'本轮已结束'}}</small></div><button class="queue-dismiss" @click="queueOpen=false" aria-label="收起启动队列">×</button></div><div class="queue-summary"><span v-if="queueState.duration!=null">本轮 {{elapsedLabel(queueState.duration)}}</span><span>{{queueReady}} 已就绪</span><span>{{queuePending}} 等待中</span><span v-if="queueFailed" class="error">{{queueFailed}} 失败</span></div><div class="queue-task-list"><div v-for="(item,i) in queueState.items" :key="item.id" class="queue-task" :class="'queue-'+item.status"><span class="queue-index">{{i+1}}</span><div><strong>{{item.label||nameFor(item.id)}}{{item.retried?' · 补启 1 次':item.reused?' · 已复用':''}}</strong><small v-if="item.duration!=null&&!item.reused">耗时 {{elapsedLabel(item.duration)}}</small><small v-if="item.error" class="error">{{item.error}}</small><small v-else-if="item.status==='submitted'&&proxyRoutes[item.id]?.active">{{proxyPhase(proxyRoutes[item.id].phase)}}</small><small v-else-if="item.status==='submitted'&&queueProgress(item.id)" class="queue-stage">{{queueProgress(item.id)}}</small></div><span class="queue-status">{{queueStatus(item.status)}}</span></div></div><div class="queue-controls"><button v-if="queueState.dispatching" class="danger-outline" :disabled="queueState.stopped" @click="stopLaunchQueue" title="停止后续启动，保留已打开的游戏窗口">{{queueState.stopped?'正在终止…':'终止'}}</button><button @click="retryLaunchQueue" :disabled="queueBusy||!queueFailed">仅重试失败项<span v-if="queueFailed">（{{queueFailed}}）</span></button><button @click="clearLaunchQueue" :disabled="queueBusy">清除记录</button></div><p class="hint">停止只影响未提交的角色，已提交的游戏不会被关闭。重试保留本轮方案的尺寸、顺序和排列位置。</p></section></header>
  <p class="page-intro">{{page==='plans'?'为不同场景保存角色组合；同一角色可出现在多个方案中，共用一份账号缓存。':'统一管理角色身份、备注、分组与登录缓存；删除角色会同步移出所有启动方案。'}}</p>
  <section class="summary-card"><div><span class="count-dot"></span>已保存 <strong>{{cfg.accounts.length}}</strong> 个角色<span class="summary-sep">/</span>待确认 <strong>{{cfg.pending.length}}</strong> 个<span class="summary-sep">/</span>已勾选 <strong>{{checked.length}}</strong> 个<span class="summary-sep">/</span>运行中 <strong>{{running}}</strong> 个</div><div class="actions" v-if="page==='manager'"><button class="primary" @click="openAddRole" :disabled="busy">＋ 添加角色</button></div></section>
  <div class="workspace-grid" :class="{'manager-workspace':page==='manager'}">
   <div class="left-column">

    <section class="card launch-plans" v-if="page==='plans'"><div class="card-heading"><div><h2>{{dawn?'我的方案':'方案列表'}}</h2></div><button class="primary" @click="newPlan()">＋ 新建</button></div><input v-if="dawn" class="dawn-search" type="search" v-model="planSearch" placeholder="搜索方案" aria-label="搜索方案"><p v-if="dawn&&plans.length&&!visiblePlans.length" class="hint">没有匹配的方案</p><div class="plan-list"><article v-for="n in visiblePlans" :key="n" class="plan-tile" :class="{active:activePlan===n,dragging:draggedPlan===n,'drop-target':dropPlan===n,'plan-landed':landedPlan===n}" :data-plan-name="n" draggable="true" @dragstart="beginPlanDrag($event,n)" @dragover="hoverPlanDrag($event,n)" @dragleave="dropPlan=''" @drop="dropScheme($event,n)" @dragend="finishPlanDrag" @keydown.alt.up.prevent="stepScheme(n,-1)" @keydown.alt.down.prevent="stepScheme(n,1)" title="拖动排序，也可聚焦后按 Alt + ↑ / ↓"><button class="plan-select" @click="switchPlan(n)"><strong>{{n}}</strong><em v-if="dawn">{{planRunning(n)}} / {{cfg.layout_plans[n].roles?.length||0}}</em><span><template v-if="!dawn">{{(cfg.layout_plans[n].roles||[]).length}} 个角色 · </template>{{cfg.layout_plans[n].settings?.mode||'网格排列'}}</span><small>{{(cfg.layout_plans[n].roles||[]).map(nameFor).join('、')||'暂无角色'}}</small></button></article><p v-if="!plans.length" class="hint">暂无已保存方案</p></div></section>
    <section class="card scheme-editor" :class="'member-view-'+memberView" v-if="page==='plans'"><div class="card-heading"><div><h2>方案成员 <span class="plan-save-status" :class="{error:planSaveError}" role="status">{{planSaveLabel}}</span></h2><p class="hint">{{members.length}} 个角色 · 拖动排序</p></div><div class="member-heading-tools"><div class="view-switch" role="group" aria-label="方案成员显示方式"><button v-for="v in [{id:'list',label:'列表'},{id:'cards',label:'卡片'},{id:'table',label:'表格'}]" :key="v.id" :class="{active:memberView===v.id}" :aria-pressed="memberView===v.id" :disabled="memberViewSaving" @click="chooseMemberView(v.id)">{{v.label}}</button></div><button @click="openMembers">＋ 角色</button></div></div><div class="scheme-name"><label><input aria-label="方案名称" v-model="planName" :disabled="planTransition" maxlength="60" placeholder="例如：日常六开、周末大号"></label><button @click="openCopyPlan" :disabled="busy||planTransition||!activePlan">复制方案</button><button class="danger-outline" @click="deletePlan" :disabled="busy||planTransition||!activePlan">删除</button></div><p class="plan-save-error error" v-if="planSaveError" role="alert">自动保存失败：{{planSaveError}} <button @click="flushPlanSave" :disabled="planSaving">重试</button></p><div class="dawn-filter" v-if="dawn"><button v-for="(text,i) in ['全部','运行中','未运行']" :key="text" :aria-pressed="memberFilter===i" @click="memberFilter=i">{{text}}　{{members.filter(a=>!i||!!states[a.id]?.running===(i===1)).length}}</button><span>{{settings.mode}}</span></div><div class="scheme-members" @scroll.passive="refreshMemberMenus"><div class="member-table-head" v-if="memberView==='table'&&members.length"><span>昵称</span><span>区服</span><span>尺寸</span><span>状态</span><span>操作</span></div><div v-for="a in members" v-show="!dawn||!memberFilter||!!states[a.id]?.running===(memberFilter===1)" :key="a.id" class="scheme-member" :data-live="!!states[a.id]?.running" :class="{focused:selected===a.id,'member-dragging':draggedMember===a.id,'member-drop-before':dropMember===a.id&&!memberDropAfter,'member-drop-after':dropMember===a.id&&memberDropAfter,'member-landed':landedMember===a.id}" :data-member-id="a.id" draggable="true" tabindex="0" @dragstart="beginMemberDrag($event,a.id)" @dragover="hoverMemberDrag($event,a.id)" @drop="dropMemberOrder($event,a.id)" @dragend="finishMemberDrag" @keydown.alt.up.prevent="stepMember(a.id,-1)" @keydown.alt.down.prevent="stepMember(a.id,1)" title="拖动排序；也可按 Alt + ↑ / ↓ 调整，修改自动保存" @click="selected=a.id"><template v-if="memberView==='cards'"><div class="member-card-heading"><strong :title="a.nickname||a.name">{{a.nickname||a.name}}</strong><small class="member-status" :class="{live:states[a.id]?.running,starting:isLaunching(a.id)}" :title="activityTitle(a)">{{activityLabel(a)}}</small></div>
<div class="member-card-meta" v-if="!launchError(a.id)" :title="(a.server||'未填写区服')+' · '+roleSize(a)"><span class="member-card-server">{{a.server||'未填写区服'}}</span><i aria-hidden="true">·</i><span class="member-card-size">{{roleSize(a)}}</span></div><div v-else class="member-card-error" :title="launchError(a.id)">{{launchError(a.id)}}</div>
<div class="member-card-actions"><button class="member-start member-icon-button" @click.stop="launchRole(a.id,true)" :disabled="busy||batchLaunching||isLaunching(a.id)" :aria-label="roleLaunchLabel(a)" :title="roleLaunchLabel(a)" :aria-busy="isLaunching(a.id)"><MemberActionIcon :kind="isLaunching(a.id)?'pending':states[a.id]?.running?'focus':'launch'"/></button><button v-if="states[a.id]?.running" class="member-close member-icon-button" @click.stop="closeMember(a.id)" :disabled="busy" title="关闭此角色的游戏窗口" aria-label="关闭"><MemberActionIcon kind="close"/></button><button class="member-card-more" :popovertarget="'member-actions-'+a.id" @click.stop="positionMemberMenu($event,a.id)" :aria-label="(a.nickname||a.name)+'的更多操作'" title="更多操作"><MemberActionIcon kind="more"/></button></div>
<div :id="'member-actions-'+a.id" class="member-card-menu" popover="auto" role="group" :aria-label="(a.nickname||a.name)+'的方案操作'" @click.stop @keydown.stop><button autofocus @click="hideMemberMenu($event);editRole(a.id)" :disabled="busy">窗口设置</button><button class="member-card-remove" @click="hideMemberMenu($event);removeMember(a.id)" :disabled="busy||planTransition">移出方案</button></div></template><template v-else><div><strong>{{a.nickname||a.name}}</strong><small :class="{error:!!launchError(a.id)}" :title="launchError(a.id)||a.server">{{launchError(a.id)||a.server||'未填写区服'}}<span v-if="!launchError(a.id)&&offlineLabel(a)" class="member-offline-inline" :title="activityTitle(a)">· {{offlineLabel(a)}}</span></small></div><span class="member-server" :title="a.server">{{a.server||'待确认'}}</span><span class="member-size">{{roleSize(a)}}</span><small class="member-status" :title="activityTitle(a)">{{activityLabel(a)}}</small><div class="member-actions"><button class="member-start member-icon-button" @click.stop="launchRole(a.id,true)" :disabled="busy||batchLaunching||isLaunching(a.id)" :aria-label="roleLaunchLabel(a)" :title="roleLaunchLabel(a)" :aria-busy="isLaunching(a.id)"><MemberActionIcon :kind="isLaunching(a.id)?'pending':states[a.id]?.running?'focus':'launch'"/></button><button class="member-settings member-icon-button" @click.stop="editRole(a.id)" aria-label="设置" title="窗口设置"><MemberActionIcon kind="settings"/></button><button class="member-close member-icon-button" @click.stop="closeMember(a.id)" :disabled="busy||!states[a.id]?.running" aria-label="关闭" title="关闭此角色的游戏窗口"><MemberActionIcon kind="close"/></button><button class="member-remove member-icon-button" @click.stop="removeMember(a.id)" aria-label="移出" title="移出方案"><MemberActionIcon kind="remove"/></button></div></template></div><div class="scheme-empty" v-if="!members.length"><p>方案中还没有角色</p><button @click="openMembers">＋ 添加角色到方案</button></div></div><p class="hint">窗口尺寸与坐标独立保存在本方案中。修改自动保存。</p></section>
    <section class="card roles-card" v-if="page==='manager'" aria-label="角色列表">
     <div class="manager-tools">
      <button :aria-pressed="directoryOpen" @click="toggleDirectory" title="切换分组目录"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/></svg>分组</button>
      <div class="search"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg><input aria-label="搜索角色" type="search" v-model="filter" placeholder="搜索昵称、区服或备注"></div><select class="status-filter" v-model="statusFilter" aria-label="按角色状态筛选"><option v-for="s in ['全部','已就绪','运行中','待完善信息','需重新绑定']" :key="s">{{s}}</option></select>
      <div class="manager-spacer"></div>
      <button @click="openGroup('new')">＋ 新建分组</button><button @click="modal='removed'">已移除（{{removed.length}}）</button>
      <div class="view-switch" role="group" aria-label="角色显示方式"><button v-for="v in [{id:'cards',label:'卡片'},{id:'list',label:'列表'},{id:'table',label:'表格'}]" :key="v.id" :class="{active:roleView===v.id}" :aria-pressed="roleView===v.id" :disabled="viewSaving" @click="chooseRoleView(v.id)">{{v.label}}</button></div>
     </div>
     <div class="manager-body">
      <nav class="manager-directory" v-if="directoryOpen" aria-label="角色分组">
       <button :aria-pressed="!directoryGroup" @click="selectDirectory('')">全部角色<small>{{visible.length}}</small></button>
       <button v-for="g in groups" :key="g.name" :title="g.name" :aria-pressed="directoryGroup===g.name" @click="selectDirectory(g.name)" @dragover="hoverRoleGroup($event,g.name)" @drop="dropRoleGroup($event,g.name)"><span>{{g.name}}</span><small>{{g.roles.length}}</small></button>
      </nav>
      <div class="manager-results">
     <div class="group-drop-dock" v-if="draggedRole"><span>拖到分组：</span><div v-for="name in knownGroups" :key="name" class="group-drop-chip" :class="{over:roleDropGroup===name}" @dragover="hoverRoleGroup($event,name)" @drop="dropRoleGroup($event,name)">{{name}}</div></div>
     <div class="groups"><div v-if="!managerGroups.length" class="manager-empty">没有匹配的角色 <button @click="filter='';statusFilter='全部';selectDirectory('')">清除筛选</button></div><section class="account-group" :class="{'role-drop-target':roleDropGroup===g.name}" v-for="g in managerGroups" :key="g.name" @dragover="hoverRoleGroup($event,g.name)" @drop="dropRoleGroup($event,g.name)"><div class="group-header"><button class="expand" :aria-expanded="expanded.has(g.name)" :aria-label="g.name" @click="toggleExpanded(g.name)">{{expanded.has(g.name)?'▾':'▸'}}</button><input type="checkbox" :aria-label="'选择分组 '+g.name" :checked="groupCheck(g)" @change="toggleGroup(g)"><strong @click="toggleExpanded(g.name)">{{g.name}}</strong><span class="muted">{{g.roles.length}} 个角色 · {{g.roles.filter(a=>states[a.id]?.running).length}} 个运行中</span><div class="group-actions"><button @click="groupName=g.name;groupAction='assign';modal='group'">移入此组</button><button v-if="g.name!=='未分组'" @click="openGroup('rename',g.name)">重命名</button><button v-if="g.name!=='未分组'" @click="ungroup(g.name)">取消分组</button></div></div>
       <div class="group-roles" v-if="expanded.has(g.name)"><div class="role-table-heading" v-if="roleView==='table'&&g.roles.length"><span></span><span>昵称</span><span>区服</span><span>备注</span><span>状态</span><span>操作</span></div><div class="role-row" :class="{focused:selected===a.id,picked:checked.includes(a.id),'role-dragging':draggedRole===a.id,'role-landed':landedRole===a.id}" :data-role-id="a.id" draggable="true" @dragstart="beginRoleDrag($event,a.id)" @dragend="finishRoleDrag" title="拖动卡片可移入其他分组" v-for="a in g.roles" :key="a.id" @click="selected=a.id"><input type="checkbox" :value="a.id" :aria-label="'选择 '+(a.nickname||a.name)" v-model="checked" @click.stop><div class="role-identity"><strong :title="a.nickname||a.name">{{a.nickname||a.name}}</strong><small :title="a.server">{{a.server||'未填写区服'}}</small><small class="role-note" v-if="a.note&&!launchError(a.id)" :title="a.note">备注：{{a.note}}</small><small class="launch-error" v-if="launchError(a.id)" :title="launchError(a.id)">{{launchError(a.id)}}</small></div><span class="role-cell-server" :title="a.server">{{a.server||'未填写区服'}}</span><span class="role-cell-note" :title="a.note">{{a.note||'—'}}</span><span class="status" :title="activityTitle(a)" :class="{live:states[a.id]?.running,pending:!a.confirmed&&!a.display_name,offline:!!offlineLabel(a)}"><i></i><span>{{activityLabel(a)}}</span></span><div class="role-actions"><button class="role-start" :class="{starting:isLaunching(a.id)}" @click.stop="launchRole(a.id)" :disabled="busy||batchLaunching||isLaunching(a.id)">{{roleLaunchLabel(a)}}</button><button class="role-more-button" @click.stop="editMeta(a.id)" title="管理角色" aria-label="管理角色">⋯</button></div></div><div class="empty-group" v-if="!g.roles.length">此分组暂无角色，可将角色卡片拖到这里。</div></div>
      </section></div>
      </div>
     </div>
     <div class="manager-batch">
      <label><input type="checkbox" :disabled="!managerVisible.length" :checked="!!managerChecked&&managerChecked===managerVisible.length" :indeterminate="!!managerChecked&&managerChecked<managerVisible.length" @change="checked=$event.target.checked?managerVisible.map(a=>a.id):[]">全选当前（{{managerVisible.length}}）</label>
      <template v-if="checked.length"><strong>已选 {{checked.length}}</strong>
       <button @click="checked=[]">取消全选</button><button @click="closeRoles()" :disabled="busy">关闭所选</button><button v-if="advancedVisible" @click="openProxyBinding" :disabled="!checked.length||busy">绑定代理</button>
       <div class="manager-spacer"></div><button class="danger-outline" @click="askRemove(checked)" :disabled="busy||!checked.length">删除所选（{{checked.length}}）</button>
      </template>
      <button v-else-if="selected&&states[selected]?.running" :title="nameFor(selected)" :disabled="busy" @click="closeRoles()">关闭当前 · {{nameFor(selected)}}</button>
     </div>
    </section>

   </div>
   <aside class="right-column" v-if="page==='plans'"><section class="card layout-card"><div class="card-heading"><div><h2>方案配置</h2></div><span class="section-number">02</span></div>
    <p class="current-scheme-label">正在编辑：<strong>{{planName}}</strong><span> · {{planSaveLabel}}</span></p>
    <div class="preview-heading"><strong>目标屏幕</strong><button @click="refresh();schedulePreview()">刷新屏幕</button></div><select v-model="screen" @change="chooseScreen" aria-label="方案目标屏幕"><option v-if="!screen" disabled value="">请选择目标屏幕</option><option v-for="(s,i) in screens" :value="s.id" :key="s.id">{{i+1}}. {{s.work[2]}} × {{s.work[3]}}{{s.primary?' · 主屏幕':''}}</option></select><p v-if="screenMatchWarning" class="error screen-match-warning" role="status">{{screenMatchWarning}}</p>
    <p class="workarea-caption">可用区域 {{preview.work[2]}} × {{preview.work[3]}} px · 根据显示器自动读取</p>
    <div class="monitor-frame"><div class="monitor-top"><span>排列预览</span><small>{{targets.length}} 个窗口</small></div><div class="stage" :style="{aspectRatio:`${preview.work[2]}/${preview.work[3]}`}"><div class="stage-window" :data-live="!!states[id]?.running" :class="{chosen:id===selected,compact:r[2]/preview.work[2]<0.22}" :title="previewTitle(id,r)" v-for="(r,id,i) in preview.rects" :key="id" :style="rectStyle(r)" :data-preview-role="id" tabindex="0" role="button" aria-haspopup="menu" :aria-label="nameFor(id)+'的窗口操作'" @contextmenu="showPreviewMenu($event,id)" @keydown="previewWindowKey($event,id)" @pointerdown="press($event,id)" @pointermove="move" @pointerup="release" @pointercancel="release"><b v-preview-name>{{i+1}} {{nameFor(id)}}</b><small>{{states[id]?.running?'运行中':'未运行'}}</small></div></div><button class="enlarge" @click="openLayout">↗ 放大编辑</button></div>
    <div class="preview-selection"><span class="selection-label">当前角色</span><template v-if="chosen"><strong>{{nameFor(selected)}}</strong><small>{{chosen.server||'待确认区服'}}</small></template><span v-else>点击预览或账号行选择角色</span></div>
    <div class="layout-modes"><button v-for="m in ['网格排列','错落排列','反向错落','自定义坐标']" :class="{selected:settings.mode===m}" @click="settings.mode=m" :key="m" :aria-pressed="settings.mode===m">{{m==='网格排列'?'整齐网格':m==='自定义坐标'?'自定义坐标':m}}</button></div>
    <section class="size-section compact-size"><div class="size-heading"><h3>窗口尺寸 <small>px</small></h3><label class="aspect-setting"><input type="checkbox" v-model="settings.aspect">锁定 16:9</label></div><div class="dimension-inputs"><label><span>宽度</span><input aria-label="游戏窗口宽度" type="number" min="160" step="16" v-model.number="sizeDraft.width"></label><span class="dimension-times">×</span><label><span>高度</span><input aria-label="游戏窗口高度" type="number" min="90" step="9" v-model.number="sizeDraft.height" :disabled="settings.aspect"></label></div><button class="primary size-apply" @click="applySizes" :disabled="busy||!checked.length">应用尺寸</button><p class="hint">修改自动保存；点击“排列窗口”应用到游戏。</p></section>
    <section v-if="['错落排列','反向错落'].includes(settings.mode)"><h3 class="arrangement-title">对角线参数 <small>px</small></h3><div class="field-grid"><label>起始 X<input aria-label="起始 X" type="number" min="0" max="16384" v-model.number="settings.start_x"></label><label>起始 Y<input aria-label="起始 Y" type="number" min="0" max="16384" v-model.number="settings.start_y"></label><label>横向偏移<input aria-label="横向偏移" type="number" min="0" max="16384" v-model.number="settings.offset_x"></label><label>纵向偏移<input aria-label="纵向偏移" type="number" min="0" max="16384" v-model.number="settings.offset_y"></label></div><p class="hint">起始位置相对目标屏幕工作区，另加四周留白；偏移为相邻窗口的距离。</p></section>
    <h3 class="arrangement-title">排列参数</h3><div class="field-grid"><label>列数<input type="number" min="1" max="20" v-model.number="settings.columns" :disabled="settings.mode!=='网格排列'"></label><label>窗口间距<input type="number" min="0" v-model.number="settings.gap"></label><label>四周留白<input type="number" min="0" v-model.number="settings.padding"></label></div>
    <div class="layout-footer"><span class="layout-section-label">窗口布局</span><button @click="showPlanFrame" :disabled="!activePlan">显示本方案分组框</button><button @click="restore">恢复位置</button></div><button class="primary arrange-action" @click="arrange" :disabled="busy||!targets.length||!!previewError">{{arranging?'正在排列…':'一键排列 · '+targets.length+' 个角色'}}</button><section class="startup-options"><h3 style="display:flex;align-items:center;justify-content:space-between">启动选项<label class="startup-auto" title="按最短间隔连续启动，窗口可同时加载。超过负载限制时暂停，普通角色启动时进程退出可补启一次。"><input type="checkbox" v-model="smartLaunch" :disabled="queueBusy">智能启动</label></h3><div v-if="smartLaunch" class="smart-limits">
  <label>CPU 上限 %<input v-model.number="smartLimits.cpu" type="number" min="1" max="100" :disabled="queueBusy"></label>
  <label>预留 GiB<input v-model.number="smartLimits.memory" type="number" min="0" max="256" step="0.5" :disabled="queueBusy"></label>
  <label>同时加载<input v-model.number="smartLimits.parallel" type="number" min="0" max="100" :disabled="queueBusy"></label>
  <small>同时加载填 0 不限数量，已就绪窗口不占名额</small>
</div><div class="startup-controls"><label class="startup-auto"><input type="checkbox" v-model="auto">启动后自动排列</label><label class="launch-delay-setting"><span>{{smartLaunch?'最短间隔':'启动间隔'}}</span><div><input aria-label="方案启动间隔秒数" type="number" min="0" max="300" step="0.5" v-model.number="launchDelay" :disabled="batchLaunching"><span>秒</span></div></label></div><section class="plan-window-policy" aria-label="运行窗口设置">
  <h3>运行窗口</h3>
  <div><label v-for="[key,label,hint] in policyFields" :key="key" :title="hint">
    <input type="checkbox" :checked="policyStates[key]===true" :indeterminate="policyStates[key]===null" :disabled="queueBusy" @change="planPolicy[key]=$event.target.checked">{{label}}
  </label></div>
  <small v-if="policyFields.some(([key])=>policyStates[key]===null)">半选表示成员原设置不同，勾选后统一应用。</small>
</section><section class="plan-prefs">
  <div class="plan-prefs-heading"><h3>方案游戏设置</h3><button class="game-global-entry" @click="openGamePrefs()" :disabled="queueBusy" :title="'全局默认：'+globalGamePrefsSummary">全局</button></div>
  <div class="plan-pref-grid"><label v-for="field in prefFields" :key="field.key"><span>{{field.label}}</span><select title="不强制会保留当前游戏设置，重启游戏后生效" v-model="planGamePrefs[field.key]" :disabled="queueBusy"><option :value="null" title="继承角色设置">继承角色</option><option :value="true">{{field.on}}</option><option :value="false">不强制</option></select></label></div></section></section><p class="hint error" v-if="previewError">{{previewError}}</p>

   </section></aside>
  </div>
  <footer class="page-footer"><span>账号缓存与排列方案保存在本机</span><span>窗口操作仅针对本工具跟踪的进程</span></footer>
 </main>
 <AssistantWorkspace :key="assistantPlugin?.installed_at" v-if="assistantAvailable&&!detached.has('assistant')" v-show="page==='assistant'"
   :ref="tabRefs.assistant" :visible="page==='assistant'" :incoming-state="tabStates.assistant"
   :resume="assistantResume" :green-mode="greenMode" :roles="roles" :states="states" :is-launching="isLaunching"
   :blocked="batchLaunching||busy" @status="updateAssistantStatus" @manage="openSettings('plugins')" />
  <main class="main about-page" v-if="page==='about'"><section><h1>关于</h1><div class="about-content"><div class="about-hero"><img :src="appIcon" alt="僵尸痒痒鼠图标"><div><h3>{{brand.name}}</h3><p>{{brand.description}}</p><button type="button" class="about-version" style="border:0;background:transparent;padding:0;font:inherit;color:inherit" @click="unlockAdvanced">v{{brand.version}} · Windows x64</button></div></div><section class="about-author"><span class="about-label">作者</span><strong>{{brand.author}}</strong><p>感谢使用 {{brand.name}}。希望它能让角色管理、多窗口启动和日常切换更方便。</p></section><dl class="about-facts"><div><dt>QQ</dt><dd class="author-contact">{{brand.qq}}</dd></div><div><dt>邮箱</dt><dd class="author-contact">{{brand.email}}</dd></div><div><dt>主要功能</dt><dd>独立角色登录环境、启动方案、窗口排列、游戏偏好与角色代理</dd></div><div><dt>数据保存</dt><dd>角色、方案和代理配置保存在本机软件目录中</dd></div><div><dt>运行方式</dt><dd>Windows EXE 入口 · Python 后端 · Vue 界面</dd></div></dl><p class="about-note">本工具不包含游戏本体。游戏及第三方组件的名称、素材与版权归相应权利人所有。</p><div class="about-update-shortcut"><button @click="openSettings('updates')">软件更新</button><span>当前 v{{brand.version}}</span></div><div class="about-links"><button @click="openSettings('help')">阅读使用手册</button><span>作者：{{brand.author}} · v{{brand.version}}</span></div></div></section></main>
  <main class="main blue-page inline-tool" v-if="page!=='assistant'&&shortcuts.some(t=>t.id===page)" :key="page">
    <component :is="embeddedTools[page]" :ref="tabRefs[page]" v-bind="inlineProps"/>
  </main>
  <Toolbox v-if="page==='tools'" :tools="visibleTools" :pins="pinnedTools" @customize="customize" @menu="toolMenu" :opened="detached" :pending="tabPending" :reminders="toolReminders" @open="openTool" @manage="manageTools" />
  <main class="main blue-page" v-if="page==='windows'"><RunningWindows @monitor="openTool('monitor')" :monitor-visible="!hiddenNavItems.includes('monitor')" :ref="tabRefs.windows" :incoming-state="tabStates.windows" :notify-exit="notifyExit" @alerts="setExitAlerts" /></main>
 <Teleport to="body"><div v-if="floatingRole" ref="floatingEl" class="role-drag-float" :class="{settling:settlingRole}" :style="{transform:`translate3d(${floatPoint.x}px,${floatPoint.y}px,0)`}"><strong>{{floatingRole.nickname||floatingRole.name}}</strong><span>{{floatingRole.server||'未填写区服'}}</span><small>{{settlingRole?'正在落位…':dragKind==='member'?(dropMember?'放到「'+nameFor(dropMember)+'」'+(memberDropAfter?'后面':'前面'):'拖动调整方案成员顺序'):dragKind==='plan'?(dropPlan?'放到「'+dropPlan+'」附近':'拖动调整方案顺序'):(roleDropGroup?'放入「'+roleDropGroup+'」':'拖到目标分组')}}</small></div></Teleport>
 <Teleport to="body"><div v-if="previewMenu" class="preview-context-menu" role="menu" :aria-label="nameFor(previewMenu.id)+'的窗口操作菜单'" :style="{left:previewMenu.x+'px',top:previewMenu.y+'px'}" @contextmenu.prevent @keydown="previewMenuKey"><div class="preview-context-name">{{nameFor(previewMenu.id)}}</div><button role="menuitem" @click="previewAction('launch')" :disabled="busy||batchLaunching||isLaunching(previewMenu.id)"><MemberActionIcon :kind="states[previewMenu.id]?.running?'focus':'launch'"/><span>{{states[previewMenu.id]?.running?'定位窗口':'启动'}}</span></button><button role="menuitem" @click="previewAction('settings')" :disabled="busy"><MemberActionIcon kind="settings"/><span>窗口设置</span></button><button role="menuitem" class="preview-context-close" @click="previewAction('close')" :disabled="busy||!states[previewMenu.id]?.running"><MemberActionIcon kind="close"/><span>关闭窗口</span></button></div></Teleport>
 <aside class="exit-notices" role="status" v-if="exitNotices.length">
 <div v-for="item in exitNotices" :key="item.id">
  <span><b>{{nameFor(item.id)}}</b> · {{item.reason}}</span>
  <button :disabled="busy||queueBusy||isLaunching(item.id)" @click="restartExited(item)">重新启动</button>
  <button aria-label="忽略退出提醒" @click="exitNotices=exitNotices.filter(x=>x.id!==item.id)">×</button>
 </div>
 <button v-if="exitNotices.length>1" @click="exitNotices=[]">全部忽略</button>
</aside><Transition name="toast"><div class="toast" v-if="toast">{{toast}}</div></Transition>
 <div class="modal-mask" :class="{'settings-inline':settingsInline}" v-if="modal" @click.self="settingsInline||modal==='window'?null:modal==='confirm'?rejectRole():modal=''">
  <header class="settings-page-header" v-if="settingsInline"><h1>设置</h1><p>管理外观、游戏目录和运行偏好</p></header>
  <nav class="settings-tabs" aria-label="设置分类" v-if="settingsInline"><button v-for="tab in settingsTabs" :key="tab.id" :class="{active:modal===tab.id}" :aria-pressed="modal===tab.id" @click="openSettings(tab.id)">{{tab.label}}</button></nav>
  <section class="modal" :data-dialog="modal" :class="{wide:modal==='layout'||modal==='roles'||modal==='removed'||modal==='members'||modal==='proxies'||modal==='help','manual-dialog':modal==='help'}"><header><div><small class="eyebrow">{{brand.name}}</small><h2>{{({mode:'使用模式',appearance:'外观',plugins:'插件',configuration:'配置与恢复','add-role':'添加角色',group:groupAction==='assign'?'移入分组':groupAction==='rename'?'重命名分组':'新建分组',window:'独立窗口配置',confirm:'确认角色信息',layout:'排列预览与编辑',logs:'运行记录',help:'使用说明',updates:'软件更新',roles:'账号列表',directory:'游戏安装目录',disk:'磁盘空间',gameprefs:'全局游戏默认',proxies:'代理管理',proxybind:'绑定角色代理',members:'选择方案角色','copy-plan':'复制启动方案',meta:'管理角色',remove:'删除角色',removed:'已移除角色',purge:'永久删除角色与缓存',rebind:'重新绑定角色'})[modal]}}</h2></div><button v-if="!settingsInline" aria-label="关闭弹窗" class="modal-close" :disabled="busy&&modal==='add-role'" @click="modal==='confirm'?rejectRole():modal=''">×</button></header>
   <template v-if="modal==='copy-plan'"><p class="hint">复制「{{copyDraft.name}}」的成员、排列和游戏设置，角色与登录缓存共用。</p><label class="field-label" for="copy-plan-name">新方案名称</label><input id="copy-plan-name" v-model="copyDraft.new_name" maxlength="60" @keyup.enter="copyPlan" :disabled="copyWorking"><p v-if="copyError" class="error" role="alert">{{copyError}}</p><footer><button @click="modal=''" :disabled="copyWorking">取消</button><button class="primary" @click="copyPlan" :disabled="copyWorking">{{copyWorking?'正在复制…':'复制方案'}}</button></footer></template>
   <template v-if="modal==='add-role'"><p class="hint">名称和区服均可留空，添加后打开独立游戏窗口。<span v-if="!greenMode">登录后可点击「读取角色信息」。</span><span v-else>可稍后在「管理角色」中手动补填。</span></p><label class="field-label" for="new-role-display-name">角色名称（可选）</label><input id="new-role-display-name" aria-label="新角色名称" v-model="addDraft.display_name" maxlength="60" placeholder="留空使用“新角色”" @keyup.enter="add" :disabled="busy"><label class="field-label" for="new-role-display-server">区服（可选）</label><input id="new-role-display-server" aria-label="新角色区服" v-model="addDraft.display_server" maxlength="60" placeholder="例如：循光世" @keyup.enter="add" :disabled="busy"><p class="error" v-if="addError" role="alert">{{addError}}</p><footer><button @click="modal=''" :disabled="busy">取消</button><button class="primary" @click="add" :disabled="busy">{{busy?'正在添加…':'添加并启动'}}</button></footer></template>
   <template v-if="modal==='gameprefs'"><p class="hint">全局默认供角色和方案继承，下次启动时生效。</p><div class="game-pref-options game-pref-dialog"><label><input type="checkbox" v-model="gamePrefs.mute_all" :disabled="gamePrefsWorking||queueBusy"><span><strong>关闭全部声音</strong><small>音乐、音效、视频和语音均关闭，音量归零。</small></span></label><label><input type="checkbox" v-model="gamePrefs.skip_intro" :disabled="gamePrefsWorking||queueBusy"><span><strong>关闭登录 / 开场动画</strong><small>使用游戏内的登录动画关闭选项。</small></span></label><label><input type="checkbox" v-model="gamePrefs.lowest_graphics" :disabled="gamePrefsWorking||queueBusy"><span><strong>最低画质</strong><small>30 帧、最低渲染档位；抗锯齿保留游戏设置。</small></span></label></div><p class="hint">“不强制”会覆盖上级要求，保留当前游戏设置，不恢复历史值。已运行窗口需重启后生效。</p><footer><button @click="modal=''" :disabled="gamePrefsWorking">取消</button><button class="primary" @click="saveGamePrefs" :disabled="gamePrefsWorking||queueBusy">{{gamePrefsWorking?'保存中…':'保存全局默认'}}</button></footer></template>

   <template v-if="modal==='proxies'">
    <div class="feature-warning" role="note"><strong>⚠ 使用警告</strong><p>{{proxyRiskNotice}}</p></div>
    <div class="proxy-overview"><div><strong>角色代理</strong><p>在角色管理中绑定，之后直接使用角色或方案的启动按钮。</p></div><span class="proxy-capacity">{{proxyActiveCount}} {{proxyEngine.backend==='laoyu'?'个运行中':'/ 1 运行中'}}</span></div>
    <div class="proxy-provider"><label>代理执行<select v-model="backendDraft" :disabled="proxyWorking||proxyActiveCount>0"><option value="builtin">内置 TCP · 同时 1 个角色</option><option value="laoyu">老鱼专业版 · 本机 API</option></select></label><label v-if="backendDraft==='laoyu'">API 端口<input v-model.number="laoyuPort" type="number" min="1" max="65535" :disabled="proxyWorking||proxyActiveCount>0"></label><button @click="saveProxyBackend" :disabled="proxyWorking||proxyActiveCount>0">保存执行方式</button><button v-if="backendDraft==='laoyu'" @click="probeLaoYu" :disabled="proxyWorking">检测老鱼连接</button></div><p class="hint proxy-scope" v-if="laoyuInfo">{{laoyuInfo.ok?`已读取老鱼 ${laoyuInfo.lines} 条线路 · 新增 ${laoyuInfo.added||0} 条 · 已更新 ${laoyuInfo.updated||0} 条${laoyuInfo.skipped?' · 不支持的线路 '+laoyuInfo.skipped+' 条':''}`:laoyuInfo.error}}</p><p class="hint proxy-scope">当前使用：{{proxyEngine.backend==='laoyu'?'老鱼专业版。启动前自动同步或复用线路，并确认角色 PID 绑定；流量转发及 DNS、UDP 能力由老鱼设置决定。':'内置 IPv4 TCP；UDP / IPv6 不提供代理转发，DNS 接管暂停。'}}</p>
    <div class="proxy-workspace"><div class="proxy-pool"><div class="proxy-pool-tools"><button @click="editProxy()" :disabled="proxyWorking">＋ 添加 SOCKS5</button><button v-if="backendDraft==='laoyu'" @click="probeLaoYu" :disabled="proxyWorking">{{proxyWorking?'读取中…':'刷新老鱼线路'}}</button><button v-if="backendDraft==='laoyu'&&proxyEngine.laoyu_hidden" @click="restoreLaoYuLines" :disabled="proxyWorking">恢复已移除线路（{{proxyEngine.laoyu_hidden}}）</button></div><button class="proxy-pool-item" v-for="p in proxies" :key="p.id" :class="{active:proxyDraft.id===p.id}" @click="editProxy(p)" :disabled="proxyWorking"><strong>{{p.name}}</strong><small>{{p.host}}:{{p.port}}</small><small><span class="proxy-source-badge" v-if="p.laoyu_sign">{{p.laoyu_managed?'老鱼线路':'已关联老鱼'}}</span>{{p.laoyu_missing?'线路已移除':p.enabled?'已启用':'已停用'}} · {{roles.filter(a=>a.proxy_id===p.id).length}} 个角色绑定</small><small v-if="p.laoyu_exit_ip">出口 {{p.laoyu_exit_ip}}</small></button><p class="hint" v-if="!proxies.length">添加代理后，在角色管理中为角色选择它。</p></div>
    <div class="proxy-editor"><div class="field-grid two"><label>名称<input v-model="proxyDraft.name" maxlength="60" placeholder="例如：日常代理"></label><label>类型<input value="SOCKS5 · TCP" disabled></label><label>主机地址<input v-model="proxyDraft.host" :readonly="proxyDraft.laoyu_managed" placeholder="IP 或域名，不含协议"></label><label>端口<input type="number" min="1" max="65535" v-model="proxyDraft.port" :readonly="proxyDraft.laoyu_managed"></label><label>用户名<input v-model="proxyDraft.username" :readonly="proxyDraft.laoyu_managed" autocomplete="off" placeholder="留空保留已保存凭证"></label><label>密码<input type="password" v-model="proxyDraft.password" :readonly="proxyDraft.laoyu_managed" autocomplete="new-password" placeholder="留空保留已保存凭证"></label></div><p v-if="proxyDraft.laoyu_managed" class="hint">此线路由老鱼读取，地址和认证请在老鱼中修改后刷新；名称可在此重命名。<span v-if="proxyDraft.laoyu_exit_ip">老鱼检测出口：{{proxyDraft.laoyu_exit_ip}} {{proxyDraft.laoyu_area}}</span></p><div class="check-options" v-if="!proxyDraft.laoyu_managed"><label><input type="checkbox" v-model="proxyDraft.enabled">启用代理</label><label><input type="checkbox" v-model="proxyDraft.clear_auth">清除认证信息</label></div><div class="actions"><button class="primary" @click="saveProxy" :disabled="proxyWorking">保存代理</button><button v-if="proxyEngine.backend==='laoyu'" @click="syncLaoYu" :disabled="proxyWorking||!proxyDraft.id">同步此代理到老鱼</button><button @click="navigate('manager')">前往角色管理绑定</button><button v-if="proxyDraft.id" class="proxy-delete-button" @click="deleteProxyConfirm=!deleteProxyConfirm" :disabled="proxyWorking">删除代理</button><span class="hint">凭证仅在本机加密保存</span></div>
    <div v-if="deleteProxyConfirm" class="proxy-delete-confirm"><div><strong>移除“{{proxyDraft.name}}”？</strong><p v-if="roles.some(a=>a.proxy_id===proxyDraft.id)">此代理已被角色绑定，请先在下方角色管理中解除绑定或切换代理。</p><p v-else>只删除启动器中的记录，不删除老鱼原线路。<span v-if="proxyDraft.laoyu_sign">刷新时不会自动加回，可通过“恢复已移除老鱼线路”找回。</span></p></div><div class="actions"><button @click="deleteProxyConfirm=false">取消</button><button class="danger-outline" @click="deleteProxy" :disabled="proxyWorking||roles.some(a=>a.proxy_id===proxyDraft.id)">确认移除</button></div></div>
    <div class="proxy-bound-roles" v-if="proxyDraft.id"><span class="hint">已绑定角色</span><button v-for="a in roles.filter(a=>a.proxy_id===proxyDraft.id)" :key="a.id" @click="editMeta(a.id)">{{a.nickname||a.name}} · {{a.server||'待确认'}}</button><span class="hint" v-if="!roles.some(a=>a.proxy_id===proxyDraft.id)">暂无绑定</span></div>
    <details class="proxy-diagnostics"><summary>连接检测与诊断</summary><div class="actions"><button @click="testProxy()" :disabled="proxyWorking||!proxyDraft.id">{{proxyWorking?'检测中…':'检测代理连接'}}</button><button @click="testProxyDns" :disabled="proxyWorking||!proxyDraft.id">检测 DNS 通道</button></div><p class="hint">检测使用已保存配置，请先保存修改。</p><div v-if="proxyResult" class="proxy-test-result"><strong>TCP 连接：{{proxyResult.tcp?'通过':'未通过'}}</strong><p>出口 IP：{{proxyResult.exit_ip||'未取得'}} · {{proxyResult.latency_ms??'—'}} ms</p><p v-if="proxyResult.error" class="error">{{proxyResult.error}}</p><p v-if="proxyResult.exit_error" class="hint">{{proxyResult.exit_error}}（出口查询失败不等于 TCP 不可用）</p><p class="hint">UDP 协商：{{proxyResult.udp_associate?'通过':'未通过'}} · 数据往返：{{proxyResult.udp?'通过':'未通过'}}</p><p v-if="proxyResult.udp_error" class="hint">{{proxyResult.udp_error}}</p></div><div v-if="dnsResult" class="proxy-test-result"><strong>DNS 代理通道：{{dnsResult.ok?'通过':'未通过'}}</strong><p v-if="dnsResult.ok">加密解析成功 · {{dnsResult.latency_ms}} ms · 未回退本机 DNS</p><p v-else class="error">{{dnsResult.error}}</p><p class="hint">仅检测解析通道，游戏 DNS 自动接管未启用。</p></div></details>
    </div></div>
    <section class="proxy-runtime" v-for="route in proxySessions" :key="route.ticket"><div class="proxy-runtime-heading"><div><strong>{{nameFor(route.role_id)}}</strong><span>{{proxyPhase(route.phase)}}</span></div><button v-if="route.active" class="danger-outline" @click="closeProxyRole(route.role_id)" :disabled="busy">{{['starting','syncing_proxy','binding_proxy','creating_suspended_game','waiting_administrator'].includes(route.phase)?'取消启动':'关闭角色'}}</button></div><p v-if="route.phase==='failed'" class="error">{{route.message||'代理连接异常，请关闭角色后检查配置。'}}</p><details><summary>连接详情</summary><p v-if="route.provider==='laoyu'">老鱼 PID 线路：{{route.line_confirmed?'已确认':'等待确认'}} · 进程组 {{route.family_processes||0}} 个进程</p><template v-else><p>已转发 {{route.tcp_proxied||0}} · 已阻止 {{route.blocked||0}} · 外部直连记录 {{route.direct_external||0}} · 未分类 {{route.direct_unclassified||0}}</p><p class="hint">进程组 {{route.family_processes||0}} 个进程 · DNS 接管未启用。</p></template><p class="hint">运行状态表示组件绑定已确认，不等于完整出口或断线防泄漏验证。</p></details></section>
   </template>
   <template v-if="modal==='proxybind'"><div class="feature-warning" role="note" v-if="bindProxyId"><strong>⚠ 使用警告</strong><p>{{proxyRiskNotice}}</p></div><p>为 {{bindRoleIds.length}} 个勾选角色设置代理。</p><select v-model="bindProxyId" class="full-select"><option value="">直连</option><option v-for="p in proxies.filter(p=>p.enabled)" :key="p.id" :value="p.id">{{proxyOptionLabel(p)}}</option></select><p class="proxy-experiment" v-if="bindProxyId">保存后，角色和方案的启动按钮会按代理管理中选定的执行方式运行。内置 TCP 同时支持 1 个角色；老鱼专业版会为各角色分别绑定线路。</p><footer><button @click="modal=''">取消</button><button class="primary" @click="bindProxies" :disabled="busy">保存绑定</button></footer></template>
   <template v-if="modal==='mode'"><PlayModeSettings :green="greenMode" :busy="modeSaving" :error="modeError" @save="savePlayMode" /></template>
   <PluginCenter v-if="modal==='plugins'" mode="manage" :roles="roles" :states="states" @status="updateAssistantStatus" @open-workspace="openAssistant" />
   <template v-if="modal==='appearance'"><div class="nav-position">导航栏位置<button :aria-pressed="!topNav" :disabled="savingAppearance" @click="setAppearance(activeSkin,false)">侧边</button><button :aria-pressed="topNav" :disabled="savingAppearance" @click="setAppearance(activeSkin,true)">顶部</button></div><div class="skin-grid"><button v-for="skin in skins" :key="skin.id" class="skin-choice" :aria-label="skin.name+'配色'" :aria-pressed="activeSkin===skin.id" :disabled="savingAppearance" @click="setAppearance(skin.id,topNav)"><span class="skin-sample" aria-hidden="true" :style="{'--sample-base':skin.colors[0],'--sample-side':skin.colors[1],'--sample-accent':skin.colors[2]}"><span class="skin-sample-side"></span><span class="skin-sample-main"><span class="skin-sample-bar"></span><span class="skin-sample-cards"><i></i><i></i></span></span></span><span class="skin-caption"><strong>{{skin.name}}</strong><small>{{skin.description}}</small></span></button></div><NavVisibilitySettings :items="optionalNavItems.filter(t=>(!greenMode||t.green)&&(t.id!=='assistant'||assistantAvailable))" :hidden="hiddenNavItems" :busy="navSaving" :error="navError" @save="saveNavVisibility" /><UiScaleSettings :state="uiScaleState" :busy="uiScaleBusy" :error="uiScaleError" @save="saveUiScale" /></template>
   <template v-if="modal==='directory'"><label class="field-label">游戏安装目录</label><div class="path-input"><input v-model="gamePath" placeholder="例如 D:\Game\yys"><button @click="chooseGame">浏览</button></div><div class="game-detect-actions"><button @click="detectGame()" :disabled="detectingGame||busy">{{detectingGame?'正在检测…':'自动检测游戏目录'}}</button><span class="hint" aria-live="polite">{{gameDetectMessage}}</span></div><div class="game-candidates" v-if="detectedGames.length"><button v-for="candidate in detectedGames" :key="candidate.path" @click="gamePath=candidate.path" :class="{chosen:gamePath===candidate.path}"><strong>{{candidate.path}}</strong><small>{{candidate.sources.join(' · ')}}</small></button></div><p class="hint">选择游戏根目录。已有有效配置会保留；检测到多个目录时由你选择。账号缓存仍保存在启动器目录下。</p><footer><button @click="modal=''">取消</button><button class="primary" @click="saveGame" :disabled="busy||detectingGame||!gamePath">保存并识别</button></footer></template>
   <template v-if="modal==='members'"><p class="hint">这里选择的是当前方案成员。同一个角色可以同时加入多个方案。</p><div class="path-input"><input v-model="filter" placeholder="搜索昵称、区服或备注"><button @click="memberDraft=[...new Set([...memberDraft,...visible.map(a=>a.id)])]">选中搜索结果</button><button @click="memberDraft=[]">清空选择</button></div><div class="sync-table"><div class="table-head"><span></span><span>角色昵称</span><span>区服</span><span>状态</span></div><section v-for="g in groups.filter(g=>g.roles.length)" :key="g.name" class="member-picker-group"><div class="member-picker-heading"><button class="member-picker-toggle" :aria-expanded="memberPickerOpen(g.name)" :aria-label="(memberPickerOpen(g.name)?'收起 ':'展开 ')+g.name" @click="toggleMemberPicker(g.name)"><span aria-hidden="true">{{memberPickerOpen(g.name)?'▾':'▸'}}</span><strong>{{g.name}} <small>{{g.roles.length}} 个角色</small></strong></button><button @click="memberDraft=[...new Set([...memberDraft,...g.roles.map(a=>a.id)])]">选择本组</button></div><div class="member-picker-rows" v-show="memberPickerOpen(g.name)"><label v-for="a in g.roles" :key="a.id"><input type="checkbox" v-model="memberDraft" :value="a.id"><strong>{{a.nickname||a.name}}<small v-if="a.note"> · {{a.note}}</small></strong><span>{{a.server||'待确认区服'}}</span><small>{{status(a)}}</small></label></div></section><p class="hint" v-if="!visible.length">没有匹配的角色</p></div><footer><span>已选择 {{memberDraft.length}} 个角色</span><button @click="modal=''">取消</button><button class="primary" @click="confirmMembers">确认方案成员</button></footer></template>
   <template v-if="modal==='group'"><label class="field-label">分组名称</label><input v-model="groupName" placeholder="例如：常用角色、老板一组" @keyup.enter="saveGroup"><p class="hint" v-if="groupAction==='assign'">将 {{targets.length}} 个所选角色移入该分组。</p><footer><button class="primary" @click="saveGroup">保存分组</button></footer></template>
   <template v-if="modal==='window'"><div class="identity-banner"><strong>{{chosen?.nickname||chosen?.name}}</strong><span>{{chosen?.server}}</span></div><div class="field-grid two"><label>画面宽度<input type="number" min="160" v-model.number="editor.width"></label><label>画面高度<input type="number" min="90" v-model.number="editor.height"></label><label>屏幕 X 坐标<input type="number" v-model.number="editor.x"></label><label>屏幕 Y 坐标<input type="number" v-model.number="editor.y"></label></div><p class="hint">坐标使用目标屏幕的物理坐标，副屏可为负数；自定义模式使用此位置。</p><footer><button @click="modal=''">取消</button><button class="primary" @click="saveWindow" :disabled="busy">保存窗口配置</button></footer></template>
   <template v-if="modal==='confirm'&&readCandidate"><div class="identity-banner"><strong>{{readCandidate.nickname}}</strong><span>{{readCandidate.server}} · {{readCandidate.server_id}}</span></div><p>这些角色信息是否正确？确认后会用以上名称和区服更新此角色，并保存当前独立登录缓存。</p><footer><button @click="rejectRole">不正确，重新选择</button><button class="primary" @click="confirmRole" :disabled="busy">信息正确，保存角色</button></footer></template>
   <template v-if="modal==='layout'"><p class="hint">拖动可吸附排列，Alt 临时取消吸附；运行中的窗口实时移动，调整自动保存。</p><div class="big-monitor"><div class="stage" :style="{aspectRatio:`${preview.work[2]}/${preview.work[3]}`}"><div class="stage-window" :data-live="!!states[id]?.running" :class="{chosen:id===selected,compact:r[2]/preview.work[2]<0.22}" :title="previewTitle(id,r)" v-for="(r,id,i) in preview.rects" :key="id" :style="rectStyle(r)" :data-preview-role="id" tabindex="0" role="button" aria-haspopup="menu" :aria-label="nameFor(id)+'的窗口操作'" @contextmenu="showPreviewMenu($event,id)" @keydown="previewWindowKey($event,id)" @pointerdown="press($event,id)" @pointermove="move" @pointerup="release" @pointercancel="release"><b v-preview-name>{{i+1}} {{nameFor(id)}}</b><small>{{states[id]?.running?'运行中':'未运行'}}</small></div></div></div><p class="error" v-if="previewError">{{previewError}}</p><footer><button v-if="selected" @click="editRole(selected)">编辑所选角色</button><button class="primary" @click="arrange" :disabled="busy||!!previewError">应用到运行中窗口</button></footer></template>
   <template v-if="modal==='configuration'&&!configurationBlocked"><ConfigRecovery :status="configuration" :working="configurationRestoring" :loading="configurationLoading" :error="configurationError" @refresh="checkConfiguration"/></template>
   <template v-if="modal==='logs'"><div class="all-logs"><p v-if="!logs.length" class="hint">暂无运行记录</p><div v-for="(l,i) in logs" :key="i"><time>{{l.time}}</time> {{l.message}}</div></div></template>
   <template v-if="modal==='roles'"><div class="sync-table"><div class="table-head"><span></span><span>角色昵称</span><span>区服</span><span>状态</span></div><label v-for="a in roles" :key="a.id"><input type="checkbox" v-model="checked" :value="a.id"><strong>{{a.nickname||a.name}}</strong><span>{{a.server||'未填写区服'}}</span><small>{{status(a)}}</small></label></div><footer><button class="primary" @click="modal='';start()">启动所选角色</button></footer></template>
   <template v-if="modal==='meta'"><div class="identity-banner"><strong>{{chosen?.nickname||chosen?.name}}</strong><span>{{chosen?.server||'未填写区服'}}</span></div><label class="field-label" for="role-display-name">角色名称</label><input id="role-display-name" aria-label="角色名称" v-model="metaDraft.display_name" maxlength="60" placeholder="填写角色名或自定义名称"><label class="field-label" for="role-display-server">区服</label><input id="role-display-server" aria-label="角色区服" v-model="metaDraft.display_server" maxlength="60" placeholder="填写角色所在区服"><div class="plain-launch-settings" v-if="greenMode&&(chosen?.proxy_id||chosen?.device_identity?.enabled)"><p class="hint">此角色保存了代理或设备组件设置，绿玩模式不会启用。</p><button @click="disableRoleComponents" :disabled="busy">关闭组件配置并保存</button></div><label class="field-label">分组（可输入新名称）</label><input v-model="metaDraft.group" list="role-groups" maxlength="40"><datalist id="role-groups"><option v-for="g in knownGroups" :value="g" :key="g"/></datalist><template v-if="advancedVisible"><label class="field-label">代理绑定</label><select class="full-select" v-model="metaDraft.proxy_id"><option value="">直连</option><option v-for="p in proxies" :key="p.id" :value="p.id">{{proxyOptionLabel(p)}}{{p.enabled?'':'（已停用）'}}</option></select><p class="hint" v-if="metaDraft.proxy_id">{{proxyEngine.message}}。保存后直接点击“启动”，由当前代理执行方式接管。内置模式需管理员授权；老鱼模式需专业版软件和本机 API 处于运行状态。</p><div class="feature-warning" role="note" v-if="metaDraft.proxy_id"><strong>⚠ 使用警告</strong><p>{{proxyRiskNotice}}</p></div></template><details class="role-preference-fold"><summary>角色游戏设置</summary><div class="role-game-preferences"><label v-for="field in prefFields" :key="field.key"><span>{{field.label}}</span><select v-model="metaDraft.game_preferences[field.key]"><option :value="null">继承全局默认</option><option :value="true">{{field.on}}</option><option :value="false">不强制</option></select></label></div><p class="hint">单独启动使用角色设置；方案启动时方案覆盖优先。下次启动生效，“不强制”保留游戏当前设置。</p></details><section v-if="advancedVisible" class="device-profile-settings"><label class="field-label">设备接口隔离 · 实验性</label><div class="feature-warning" role="note"><strong>⚠ 使用警告</strong><p>{{deviceRiskNotice}}</p></div><div class="device-status-row"><strong>{{devicePhaseLabel(deviceStatusFor(selected).phase)}}</strong><button v-if="states[selected]?.running" @click="checkDevice" :disabled="busy||deviceChecking">{{deviceChecking?'正在核验…':'检查当前窗口'}}</button></div><p class="hint" v-if="deviceStatusFor(selected).checked_at">核验时间：{{new Date(deviceStatusFor(selected).checked_at*1000).toLocaleTimeString('zh-CN',{hour12:false})}}</p><p class="hint" v-if="deviceStatusFor(selected).hint">{{deviceStatusFor(selected).hint}}</p><p class="hint error" v-if="deviceStatusFor(selected).error">{{deviceStatusFor(selected).error}}</p><p class="hint" v-if="deviceStatusFor(selected).api_calls?.length">接口调用：名称 {{deviceStatusFor(selected).api_calls[0]}} · 卷 {{deviceStatusFor(selected).api_calls[1]}} · 网卡 {{deviceStatusFor(selected).api_calls[2]}} / {{deviceStatusFor(selected).api_calls[3]}}。这是核验时的快照，不代表完整身份覆盖。</p><p class="hint">窗口就绪后启用。仅覆盖计算机名、卷序列号与两种网卡查询接口；不覆盖启动早期、固件、MachineGuid 或 SDK 缓存，不代表完整硬件身份隔离。</p><button @click="generateDeviceProfile" :disabled="busy||states[selected]?.running">{{metaDraft.device_identity?'重新生成参数':'生成独立设备参数'}}</button><template v-if="metaDraft.device_identity"><label class="device-enable"><input type="checkbox" v-model="metaDraft.device_identity.enabled" :disabled="states[selected]?.running">下次启动启用实验</label><dl><dt>设备名称</dt><dd>{{metaDraft.device_identity.computer_name}}</dd><dt>卷序列号</dt><dd>{{metaDraft.device_identity.volume_serial.toString(16).toUpperCase()}}</dd><dt>MAC 基值</dt><dd>{{metaDraft.device_identity.mac}}</dd></dl><p class="hint">同一角色在不同方案中共用这些参数。运行期间不能更改；开启可能导致客户端不兼容，初始化失败会关闭该角色。修改后点击保存。</p></template></section><label class="field-label">备注</label><textarea v-model="metaDraft.note" maxlength="200" rows="3" placeholder="例如：主号、日常号、用途说明"></textarea><p class="hint">备注仅保存在本机，不修改游戏昵称。{{metaDraft.note.length}} / 200 字</p><footer><button class="danger-outline" @click="askRemove([selected])">删除此角色</button><button class="primary" @click="saveMeta" :disabled="busy">保存</button></footer></template>
   <template v-if="modal==='remove'"><p>将从当前列表删除以下 {{removing.length}} 个角色，并移出排列方案。正在运行的角色需先退出游戏。</p><div class="removal-list"><div v-for="a in removing" :key="a.id"><strong>{{a.nickname||a.name}}</strong><span>{{a.server||'待确认区服'}}</span></div></div><p class="hint">本地账号缓存保留，平安志来源不变。可以在“已移除”中恢复；此操作不会释放磁盘空间。</p><footer><button @click="modal=''">取消</button><button class="primary" @click="removeRoles" :disabled="busy||!removing.length">确认删除 {{removing.length}} 个角色</button></footer></template>
   <template v-if="modal==='purge'&&purgeTarget"><div class="identity-banner"><strong>{{purgeTarget.role.nickname||purgeTarget.role.name}}</strong><span>{{purgeTarget.role.server||'待确认区服'}}</span></div><p>确认后将真正删除这个角色的私有登录缓存及已移除记录。无法从本工具恢复；再次使用需重新添加并登录。</p><section class="cleanup-summary" v-if="purgeInfo"><strong>待清理私有文件：{{cacheBytes(purgeInfo.bytes)}}</strong><p>{{purgeInfo.files}} 个文件 · {{purgeInfo.resource_links}} 个资源链接</p><code>{{purgeInfo.root}}</code><small>不计入共享游戏资源；硬链接文件和磁盘压缩可能影响实际释放空间。</small></section><p v-else-if="!purgeError" class="hint">正在统计私有缓存，请稍候…</p><p v-if="purgeError" class="error cleanup-error">{{purgeError}}</p><button v-if="purgeError" @click="askPurge(purgeTarget)" :disabled="busy">重新统计缓存</button><p class="hint">仅清理上方角色目录。资源链接只移除链接本身，原游戏资源、平安志来源和历史配置备份保留。</p><footer><button @click="modal='removed'" :disabled="busy">取消</button><button class="danger-outline" @click="purgeRemoved" :disabled="busy||!purgeInfo||!!purgeError">{{busy&&purgeInfo?'正在清理…':'确认删除并清理缓存'}}</button></footer></template>
   <template v-if="modal==='removed'"><p class="hint">这里保留已移除角色的记录及本地缓存。恢复角色不会恢复旧排列方案中的勾选状态。</p><div class="removed-list"><div v-for="a in removed" :key="a.role.id"><div><strong>{{a.role.nickname||a.role.name}}</strong><p>{{a.role.server||'待确认区服'}} · {{a.removed_at}}</p><small v-if="a.role.note">{{a.role.note}}</small></div><div class="removed-actions"><button @click="restoreRole(a.role.id)" :disabled="busy">恢复角色</button><button class="danger-outline" @click="askPurge(a)" :disabled="busy">永久删除并清理</button></div></div><p v-if="!removed.length" class="hint">暂无已移除角色。</p></div></template>
   <template v-if="modal==='rebind'"><p>此角色来自旧版混合缓存。将新建空白登录目录，旧目录保留；首次需要重新登录。</p><footer><button @click="modal=''">取消</button><button class="primary" @click="rebind">重新绑定并启动</button></footer></template>

   <template v-if="modal==='updates'"><section class="app-update"><div class="update-version-line"><strong>当前 v{{brand.version}}</strong><span>{{brand.release_channel==='experimental'?'测试版更新通道':'正式版更新通道'}}</span></div><label><input type="checkbox" :checked="updateInfo.auto_check" @change="updateAction('settings',{auto_check:$event.target.checked})"> 启动时自动检查更新</label><p class="update-state" :data-phase="updateInfo.phase" aria-live="polite">{{updateInfo.message}}</p><p class="error" v-if="updateInfo.error">{{updateInfo.error}}</p><p class="hint" v-if="updateInfo.checked_at">上次检查：{{updateInfo.checked_at}} · {{updateInfo.source}}</p><p v-if="updateInfo.release"><strong>v{{updateInfo.release.version}}</strong> · {{updateInfo.release.experimental?'测试版本':'正式版本'}} · {{(updateInfo.release.size/1048576).toFixed(1)}} MB</p><progress v-if="updateInfo.phase==='downloading'" :value="updateInfo.received" :max="updateInfo.total||1"></progress><div v-if="updateInfo.phase==='downloading'" class="update-progress-meta"><span>{{Math.min(100,Math.floor(updateInfo.received/(updateInfo.total||1)*100))}}% · {{(updateInfo.received/1048576).toFixed(1)}} / {{(updateInfo.total/1048576).toFixed(1)}} MB</span><span>{{(updateInfo.speed/1048576).toFixed(1)}} MB/s</span></div><pre v-if="updateInfo.release" class="update-notes">{{updateInfo.release.notes}}</pre><div class="update-actions"><button @click="updateAction('check')" :disabled="updateBusy">{{updateInfo.phase==='checking'?'正在检查…':'检查更新'}}</button><button class="primary" v-if="updateInfo.release&&updateInfo.phase!=='downloaded'" @click="installUpdate(true)" :disabled="updateBusy">{{updateInfo.phase==='downloading'?'正在下载…':updateInfo.phase==='installing'?'准备安装…':updateInfo.phase==='restarting'?'正在重启…':'下载并安装'}}</button><button v-if="updateInfo.release&&updateInfo.phase!=='downloaded'" @click="updateAction('download')" :disabled="updateBusy">仅下载</button><button v-if="updateInfo.phase==='downloading'" @click="updateAction('cancel')" :disabled="updateInfo.cancel_pending">{{updateInfo.cancel_pending?'正在取消…':'取消下载'}}</button><button class="primary" v-if="updateInfo.phase==='downloaded'" @click="installUpdate()" :disabled="updateBusy">安装并重启</button><button v-if="updateInfo.phase==='downloaded'" @click="updateAction('folder')">打开下载目录</button><button @click="updateAction('gitee_page')">Gitee 发布页</button><button @click="updateAction('page')">GitHub 发布页</button></div><p class="hint">从 Gitee 与 GitHub 检查更新，选择可用的新版本。安装包经过 SHA-256 校验。下载文件在软件内 update-downloads 目录，安装暂存与旧版文件在 _updates 目录，个人 data 原地保留。方案会自动保存；使用软件代理的游戏需要关闭。</p></section></template>
   <template v-if="modal==='help'"><div class="manual-content" v-html="userManual"></div></template>
  </section>
 </div>
 <Teleport to="body"><ConfigRecovery v-if="configurationBlocked" :status="configuration" blocked :working="configurationRestoring" :loading="configurationLoading" :error="configurationError" @refresh="checkConfiguration" @restore="restoreConfiguration" @exit="requestLauncherClose"/></Teleport>
 <div class="connecting" v-if="!ready"><span class="spinner"></span>正在连接本机启动服务…</div>
</div>
</template>

<style scoped>
.smart-limits{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;color:#78634d;font-size:12px;margin:8px 0}
.smart-limits input{display:block;width:100%;min-width:0;margin-top:4px;padding:4px 6px}
.smart-limits small{grid-column:1/-1;line-height:1.4}
.exit-notices{position:fixed;bottom:18px;right:18px;max-height:32vh;overflow:auto;z-index:1000;max-width:90vw;border:1px solid #decbb3;background:#fffaf2;padding:10px;border-radius:10px;box-shadow:0 5px 22px #49392122}
.exit-notices div{display:flex;gap:8px;align-items:center;font-size:13px;padding:4px}
.exit-notices span{flex:1}

.member-picker-group{margin:0 0 12px}.member-picker-heading{display:flex;justify-content:space-between;align-items:center;padding:9px 12px;background:#eee8db;border-bottom:1px solid #dfd3bf;border-radius:6px 6px 0 0}.member-picker-heading strong{font-size:13px}.member-picker-heading small{font-size:11px;font-weight:400;color:#948674;margin-left:7px}.member-picker-heading button{padding:4px 9px;font-size:11px}.member-picker-rows>label{border-bottom:1px solid #ece4d7}.member-picker-heading{padding:0 12px 0 0}.member-picker-heading .member-picker-toggle{flex:1;min-width:0;display:flex;gap:8px;align-items:center;text-align:left;padding:12px;border:0;background:transparent;border-radius:5px}.member-picker-heading .member-picker-toggle:hover{background:#e7dfd0}.member-picker-toggle>span{font-size:12px;color:#948674}

.layout-modes{flex-wrap:wrap}.layout-modes>button{flex:1 1 40%}.layout-footer{flex-wrap:wrap;gap:6px}
</style>
