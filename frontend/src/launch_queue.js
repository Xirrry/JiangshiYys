// Queue submission and observed readiness are separate; stopping never closes submitted games.
export function abortableDelay(ms, signal) {
  if (signal.aborted) return Promise.resolve(false);
  return new Promise(resolve => {
    const finish = value => { clearTimeout(timer); signal.removeEventListener('abort', cancel); resolve(value); };
    const cancel = () => finish(false);
    const timer = setTimeout(() => finish(true), ms);
    signal.addEventListener('abort', cancel, {once:true});
  });
}
const pending = new Set(['queued','starting','submitted']);
export function createLaunchQueue({preflight, dispatch, probe, onChange=()=>{}, sleep=abortableDelay, now=()=>Date.now(), token}={}) {
  let sequence=0, controller=null, context=null;
  let state={items:[],dispatching:false,message:'',stopped:false};
  const copy=x=>JSON.parse(JSON.stringify(x));
  const publish=()=>{
    const time=now();
    if(state.began!=null&&state.finished==null){
      if(!busy()) state.finished=time;
      state.duration=Math.max(0,time-state.began);
    }
    for(const row of state.items){
      if(row.started!=null&&!pending.has(row.status)&&row.duration==null)
        row.duration=Math.max(0,time-row.started);
    }
    onChange(copy(state));
  };
  const newToken=token||(()=>`queue-${now()}-${++sequence}`);
  const busy=()=>state.dispatching||state.items.some(x=>pending.has(x.status));
  async function gate(row, earliest, signal) {
    const {cpu=85,memory=2,parallel=0}=context.options.smart_limits||{};
    let blockedAt;
    while(!signal.aborted) {
      const load=await probe(row.id,'load');
      if(signal.aborted||load.running) return;
      if(load.process_error) return load.process_error;
      if(parallel>0){
        api.reconcile();
        const loading=state.items.filter(x=>x.status==='submitted').length;
        if(loading>=parallel){
          state.message=`加载中 ${loading}/${parallel} · 等待空位`;publish();
          blockedAt=undefined;
          await sleep(600,signal);
          continue;
        }
      }
      const remaining=earliest-now();
      if(remaining>0) {
        state.message=`最短间隔 · 等待 ${Math.ceil(remaining/1000)} 秒`;publish();
        await sleep(remaining,signal);
        continue;
      }
      if(!Number.isFinite(load.cpu)||!Number.isFinite(load.available_mb)) throw Error('无法确认系统负载，已暂停后续启动');
      if(load.cpu<cpu&&load.available_mb>=memory*1024) return;
      blockedAt??=now();
      if(now()-blockedAt>=120000) throw Error('等待系统负载恢复超时，请稍后重试');
      state.message=load.cpu>=cpu?`CPU ${load.cpu}% · 等待降载`:`可用内存 ${load.available_mb} MB · 等待释放`;
      publish();
      await sleep(1500,signal);
    }
  }
  async function run(ids, nextContext, retry=false) {
    if(busy()) throw Error('请等待当前队列结束，或先停止后续启动');
    if(!ids.length) return;
    if(new Set(ids).size!==ids.length) throw Error('启动角色不能重复');
    if(!Number.isFinite(nextContext.delay)||nextContext.delay<0||nextContext.delay>300) throw Error('启动间隔需为 0～300 秒');
    context=copy(nextContext);controller=new AbortController();const signal=controller.signal;
    const {cpu=85,memory=2,parallel=0}=context.options?.smart_limits||{};
    if(context.options?.smart_launch&&(!Number.isInteger(cpu)||cpu<1||cpu>100||
       !Number.isFinite(memory)||memory<0||memory>256||!Number.isInteger(parallel)||parallel<0||parallel>100))
      throw Error('请检查智能启动参数');
    state.began=now();state.finished=null;state.duration=0;
    const selected=new Set(ids);
    const smart=context.options?.smart_launch===true;
    if(retry) {
      state.items=state.items.map(x=>selected.has(x.id)?{id:x.id,label:x.label,token:newToken(),status:'queued',error:''}:x);
    } else state.items=ids.map(id=>({id,label:context.names?.[id]||id,token:newToken(),status:'queued',error:''}));
    state.name=context.name||'当前组合';state.dispatching=true;state.stopped=false;state.message='正在检查启动条件';publish();
    try {
      await preflight(ids,copy(context));
      let earliest=0;
      const rows=ids.map(id=>state.items.find(x=>x.id===id));
      const checked=new Set();
      let dispatched=false;
      async function submit(row,index,retryOf) {
        const processError=smart&&await gate(row,earliest,signal);
        if(!signal.aborted&&processError){
          row.status='failed';row.error=processError;
          checked.add(row);publish();return;
        }
        if(signal.aborted) return;
        row.started=now();row.duration=null;row.status='starting';state.message=`${retryOf?'补启':'提交'} ${index+1}/${ids.length}`;publish();
        const started=now();
        try {
          const first=!dispatched&&!retryOf;
          dispatched=true;
          const result=await dispatch(row.id,row.token,copy(context),{first,retryOf});
          if(result?.error) {row.status='failed';row.error=result.error;}
          else if(result?.needs_rebind) {row.status='rebind';row.error='请先完成角色登录绑定';}
          else if(result?.focused||result?.reused||result?.existing) {row.status='ready';row.reused=true;}
          else {row.status='submitted';row.submittedAt=now();}
        } catch(error) {row.status='failed';row.error=error.message||'启动请求失败';}
        publish();
        if(row.status==='submitted'||row.status==='failed') earliest=started+context.delay*1000;
      }
      // Submit the entire first pass before spending any time on retries.
      for(const [i,row] of rows.entries()) {
        if(signal.aborted) break;
        if(!smart&&i>0&&context.delay>0) {
          state.message=`等待 ${context.delay} 秒 · ${i}/${ids.length}`;publish();
          if(!await sleep(context.delay*1000,signal)) break;
        }
        await submit(row,i);
      }
      // Desktop snapshots already reconcile all windows, including during dispatch.
      while(smart&&!signal.aborted) {
        api.reconcile();
        const row=rows.find(x=>x.status==='failed'&&!checked.has(x));
        if(!row) {
          const count=rows.filter(x=>x.status==='submitted').length;
          if(!count) break;
          const message=`后台跟踪 ${count} 个窗口`;
          if(state.message!==message){state.message=message;publish();}
          if(!await sleep(600,signal)) break;
          continue;
        }
        checked.add(row);
        let allowed=false;
        try {allowed=(await probe(row.id,'retry',row.token)).allowed;} catch { /* keep original failure */ }
        if(!allowed||signal.aborted) continue;
        const retryOf=row.token;
        Object.assign(row,{status:'queued',error:'',token:newToken(),retried:true});
        state.message=`${row.label} · 3 秒后补启一次`;publish();
        if(!await sleep(3000,signal)) break;
        await submit(row,rows.indexOf(row),retryOf);
      }
      if(smart) state.message='本轮已结束';
    } catch(error) {
      for(const row of state.items) if(selected.has(row.id)&&row.status==='queued') {
        row.status='failed';row.error=error.message||'启动检查失败';
      }
      state.message=error.message||'启动检查失败';
    } finally {
      if(signal.aborted) for(const row of state.items) if(row.status==='queued') row.status='cancelled';
      state.dispatching=false;
      if(signal.aborted) state.message='已停止后续启动';
      else if(state.items.some(x=>x.status==='submitted')) state.message='正在等待游戏窗口就绪';
      publish();
    }
  }
  const api={
    run,
    retry() {return run(state.items.filter(x=>x.status==='failed').map(x=>x.id),context,true);},
    stop() {
      controller?.abort();state.stopped=true;state.message='已停止后续启动';
      for(const row of state.items) if(row.status==='queued') row.status='cancelled';
      publish();
    },
    reconcile(launches={},routes={}) {
      let changed=false;
      for(const row of state.items) if(row.status==='submitted') {
        const launch=launches[row.id];
        if(launch?.request_id===row.token) {
          if(launch.phase==='ready') {row.duration=Number.isFinite(launch.elapsed)?Math.round(launch.elapsed*1000):now()-row.started;row.status='ready';row.error='';changed=true;}
          else if(launch.phase==='failed') {row.status='failed';row.error=launch.error||'启动失败';changed=true;}
          else if(launch.phase==='cancelled') {row.status='cancelled';changed=true;}
        }
        if(row.status==='submitted'&&now()-row.submittedAt>180000) {
          row.status='failed';row.error='等待窗口就绪超时，请查看游戏及代理状态后重试';changed=true;
        }
      }
      if(changed||(busy()&&now()-state.began-state.duration>=1000)) publish();
    },
    clear() {if(busy()) return false;state={items:[],dispatching:false,message:'',stopped:false};publish();return true;},
    snapshot:()=>copy(state),
    busy
  };
  return api;
}
