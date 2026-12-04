"""Vue desktop bridge. Existing profiles stay on disk; only explicit actions write."""
import copy
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import shutil
import threading
import time
import uuid
import subprocess
import sys
import pinganzhi_sync
import role_reader
import window_layout
import window_groups
import proxy_support
import proxy_dns
import laoyu_support
import game_preferences
import game_discovery
import profile_cleanup
import device_identity
import app_updates
import blue_tickets
import mail_reader
import bounty_tasks
import task_checklist
import weekly_shops
import bounty_transport
import mystery_shop
from close_guard import UniformUiScale

ROOT = Path(__file__).resolve().parent


class DesktopApi:
    def __init__(self, data_root=None):
        loader = importlib.machinery.SourceFileLoader('desktop_business', str(ROOT / 'launcher.pyw'))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        self._app = importlib.util.module_from_spec(spec)
        loader.exec_module(self._app)
        self._root = Path(data_root or ROOT)
        self._app.DATA = self._root / 'data'
        self._app.CONFIG = self._app.DATA / 'accounts.json'
        self._lock = threading.RLock()
        self._logs = []
        self._sources = {}
        self._backed_up = False
        self._children = []
        self._group_frames=None
        self._window_inventory={}
        self._role_activity=None
        self._observed_role_processes={}
        self._regular_children=[]
        self._regular_cancel=threading.Event()
        self._regular_status={'active':False,'done':0,'total':0,'results':[]}
        self._launch_status = {}
        self._cleanup_plans = {}
        self._device_sessions = {}
        self._mail_reading = False
        self._bounty_reading = False
        self._bounty_store = None
        self._shop_reading = False
        self._shop_store = None
        self._mail_batch_progress = {'active':False}
        self._updates = app_updates.UpdateManager(self._root, json.loads((ROOT / "brand.json").read_text(encoding="utf-8")))
        self._updating = False
        self._updates.install_callback = self._complete_update
        self._updates.install_failed = self._update_failed
        self._blue = blue_tickets.BlueStore(self._root)
        self._allow_close = False
        self._ui_scale = UniformUiScale(preferences_file=self._root / 'data/ui-scale.json')
        self._proxies = proxy_support.ProxyStore(self._root)
        self._note('Vue 桌面版已就绪，原有角色、分组和排列方案已保留。')

    def _config(self):
        cfg = self._app.read_json(self._app.CONFIG, {'game': 'D:/Game/yys', 'accounts': [], 'pending': []})
        cfg.setdefault('pending', [])
        # Fail closed for new installations and older configurations.
        cfg['green_mode'] = cfg.get('green_mode') is not False
        return cfg

    def _green_mode_enabled(self):
        return self._config().get('green_mode') is not False

    def _require_data_access(self):
        if self._green_mode_enabled():
            raise ValueError('绿玩模式已关闭读取和注入功能，可在工具与设置的使用模式中切换')

    def _set_green_mode(self, p):
        enabled = p.get('enabled')
        if type(enabled) is not bool:
            raise ValueError('绿玩模式开关必须为布尔值')
        cfg = self._config()
        if enabled and cfg['green_mode'] is False:
            job = getattr(self, '_data_read_job', None)
            if self._mail_reading or self._bounty_reading or self._shop_reading or getattr(self, '_read_entry_count', 0) or (job and job.get('state') == 'running'):
                raise ValueError('请等待读取结束后再启用绿玩模式')
            if any(x.get('phase') in ('starting', 'requesting', 'queued') for x in self._launch_status.values()):
                raise ValueError('请等待启动结束后再切换使用模式')
            if any(x.get('active') for x in self._proxy_routes().values()) or any(not session.process_ended() for session in self._device_sessions.values()):
                raise ValueError('请先关闭使用代理或设备组件的游戏窗口，再启用绿玩模式')
        cfg['green_mode'] = enabled
        self._save(cfg)
        return enabled

    def _save(self, cfg):
        if not self._backed_up and self._app.CONFIG.exists():
            shutil.copy2(self._app.CONFIG, self._app.CONFIG.with_name(f'accounts.before-vue-{time.time_ns()}.json'))
            self._backed_up = True
        self._app.write_json(self._app.CONFIG, cfg)

    def _note(self, message):
        self._logs.append({'time': time.strftime('%H:%M:%S'), 'message': str(message)})
        self._logs = self._logs[-150:]

    def _roles(self):
        cfg = self._config()
        return cfg['accounts'] + cfg['pending']

    def _ids(self, ids):
        known = {a['id'] for a in self._roles()}
        if not isinstance(ids, list) or len(ids) != len(set(ids)) or any(i not in known for i in ids):
            raise ValueError('角色列表已变化，请刷新后重试')
        return ids

    def _state(self, key):
        try:
            value = self._app.read_json(self._app.account_folder(self._app.DATA / 'profiles', key) / 'running.json', {})
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    @staticmethod
    def _role_process_identity(state):
        pid, stamp = state.get('pid'), state.get('stamp')
        if type(pid) is int and 0 < pid <= 0xffffffff and type(stamp) is int and stamp > 0:
            return pid, stamp
        return None

    def _observe_role_activity(self, tracked):
        """Record only exits witnessed by this launcher, tied to the exact process.

        An old running.json first seen after a restart is not evidence of when
        its game closed. Keeping the creation stamp with each saved exit also
        prevents a previous session's offline clock from leaking into a new one.
        """
        path = self._root / 'data' / 'role-activity.json'
        if self._role_activity is None:
            try:
                saved = self._app.read_json(path, {})
                saved = saved.get('roles', {}) if isinstance(saved, dict) else {}
            except (OSError, ValueError):
                saved = {}
            self._role_activity = {
                key: value for key, value in saved.items()
                if isinstance(key, str) and isinstance(value, dict)
                and self._role_process_identity(value)
                and type(value.get('last_closed_at')) is int and value['last_closed_at'] > 0
            } if isinstance(saved, dict) else {}
        states, changed = {}, False
        for key, state in tracked.items():
            state = state if isinstance(state, dict) else {}
            identity = self._role_process_identity(state)
            previous = self._observed_role_processes.get(key)
            if previous != identity:
                self._observed_role_processes.pop(key, None)
            running, confirmed = False, False
            if identity:
                try:
                    running = self._app.process_stamp(identity[0]) == identity[1]
                    confirmed = True
                except OSError:
                    # Permission or kernel-query failure is not a witnessed exit.
                    pass
            if running:
                self._observed_role_processes[key] = identity
            elif confirmed and previous == identity:
                self._observed_role_processes.pop(key, None)
                self._role_activity[key] = {'pid': identity[0], 'stamp': identity[1],
                                            'last_closed_at': int(time.time())}
                changed = True
            saved = self._role_activity.get(key, {})
            closed_at = saved.get('last_closed_at') if confirmed and not running and self._role_process_identity(saved) == identity else None
            states[key] = {'running': running, 'pid': state.get('pid'),
                           'stamp': str(state['stamp']) if state.get('stamp') else None,
                           'last_closed_at': closed_at}
        if changed:
            try:
                self._app.write_json(path, {'version': 1, 'roles': self._role_activity})
            except OSError:
                # Keep the timestamp for this session; do not break window controls
                # or rewrite the full file on every subsequent status poll.
                self._note('离线时间已记录，但暂时无法保存到本机。')
        return states

    def _running(self, state):
        try:
            return bool(state.get('pid') and self._app.process_stamp(state['pid']) == state.get('stamp'))
        except OSError:
            return False

    def usage_consent(self, action='status', payload=None):
        """Persist the first-use acknowledgment independently of role/config data."""
        version='2026-11-23.5'
        path=self._root/'data'/'usage-consent.json'
        try:
            with self._lock:
                if action=='decline':
                    import webview
                    self._allow_close=True
                    webview.windows[0].destroy()
                    return {'ok':True,'data':{'accepted':False,'version':version}}
                if action=='accept':
                    if not isinstance(payload,dict) or payload.get('version')!=version or payload.get('agreed') is not True:
                        raise ValueError('请阅读并勾选同意当前版本的使用说明')
                    from datetime import datetime,timezone
                    record={'version':version,'accepted':True,'accepted_at':datetime.now(timezone.utc).isoformat(timespec='seconds')}
                    path.parent.mkdir(parents=True,exist_ok=True)
                    temporary=path.with_suffix('.json.tmp')
                    temporary.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
                    temporary.replace(path)
                elif action!='status':raise ValueError('使用说明操作无效')
                try:record=json.loads(path.read_text(encoding='utf-8'))
                except (OSError,ValueError):record={}
                accepted=isinstance(record,dict) and record.get('version')==version and record.get('accepted') is True
                return {'ok':True,'data':{'accepted':accepted,'version':version}}
        except Exception as error:return {'ok':False,'error':str(error)}

    def ui_scale(self, action='status', payload=None):
        try:
            with self._lock:
                if action=='settings':return {'ok':True,'data':self._ui_scale.configure(payload)}
                if action!='status':raise ValueError('界面缩放操作无效')
                return {'ok':True,'data':self._ui_scale.status}
        except Exception as error:return {'ok':False,'error':str(error)}

    def snapshot(self):
        with self._lock:
            cfg = self._config()
            tracked = {a['id']: self._state(a['id']) for a in cfg['accounts'] + cfg['pending']}
            states = self._observe_role_activity(tracked)
            devices = self._device_summaries(tracked)
            routes = self._proxy_routes()
            bound = {a['id'] for a in cfg['accounts']+cfg['pending'] if a.get('proxy_id')}
            for key, route in routes.items():
                if key in bound and not route.get('active') and not states.get(key,{}).get('running'):
                    if route.get('phase')=='failed':
                        self._launch_status[key]={**self._launch_status.get(key,{}),'phase':'failed','error':route.get('message') or '代理组件异常，角色已关闭，请检查代理后重试'}
                    elif route.get('phase')=='cancelled':
                        self._launch_status[key]={**self._launch_status.get(key,{}),'phase':'cancelled','error':''}
            return {'config': cfg, 'ui_scale': self._ui_scale.status, 'states': states, 'devices': devices, 'screens': window_layout.screens(), 'logs': self._logs,
                    'proxies': self._proxies.public(), 'proxy_engine': {'ready': True, 'backend': cfg.get('proxy_backend','builtin'), 'laoyu_port': cfg.get('laoyu_port',22999), 'laoyu_hidden': self._proxies.hidden_laoyu(cfg.get('laoyu_port',22999)), 'mode': 'tcp', 'capacity': None if cfg.get('proxy_backend')=='laoyu' else 1, 'message': '由老鱼专业版执行代理，线路和进程绑定在启动前确认' if cfg.get('proxy_backend')=='laoyu' else '内置 TCP 代理：同时支持 1 个代理角色，DNS 接管未启用', 'trial': self._proxy_trial_status(), 'routes': routes}, 'launches': copy.deepcopy(self._launch_status), 'updates': self._updates.status(), 'version': 'v'+json.loads((ROOT/'brand.json').read_text(encoding='utf-8'))['version'], 'source_root': str(pinganzhi_sync.default_root())}

    def update(self, action='status', payload=None):
        try:
            if action == 'startup':
                data = self._updates.start('check') if self._updates.auto else self._updates.status()
            elif action in ('install', 'download_install'):
                return self._request_update_install(action, payload or {})
            elif action in ('check', 'download'):
                data = self._updates.start(action)
            elif action == 'cancel':
                data = self._updates.cancel()
            elif action == 'settings':
                data = self._updates.settings((payload or {}).get('auto_check'))
            elif action == 'page':
                data = self._updates.open_page()
            elif action == 'gitee_page':
                data = self._updates.open_page('gitee')
            elif action == 'folder':
                data = self._updates.open_download()
            elif action == 'status':
                data = self._updates.status()
            else:
                raise ValueError('不支持的更新操作')
            return {'ok': True, 'data': data}
        except Exception as error:
            return {'ok': False, 'error': str(error)}

    def _request_update_install(self, action, payload):
        with self._lock:
            if payload.get('confirm') is not True:
                raise ValueError('请确认安装并重启')
            if self._updating or self._updates.busy:
                raise ValueError('已有更新操作正在处理')
            self._check_update_idle()
            self._updating = True
            try:
                return {'ok': True, 'data': self._updates.start(action)}
            except Exception:
                self._updating = False
                raise

    def _check_update_idle(self):
        if self._mail_reading or self._bounty_reading or self._shop_reading:
            raise ValueError('请等待游戏数据读取结束后再更新')
        # Ordinary game windows survive a launcher update; only proxy controllers
        # depend on the launcher installation and must be released first.
        if any(x.get('active') for x in self._proxy_routes().values()):
            raise ValueError('请先关闭使用软件代理的游戏窗口或取消代理启动，再安装更新；普通游戏窗口无需关闭。')
        if any(x.get('phase') in ('starting', 'requesting', 'queued') for x in self._launch_status.values()):
            raise ValueError('启动操作尚未结束，请稍后再安装。')

    def _update_failed(self):
        with self._lock:
            self._updating = False

    def _complete_update(self, job):
        import os
        import webview
        with self._lock:
            self._check_update_idle()
            stamp = self._app.process_stamp(os.getpid())
            if not stamp:
                raise ValueError('无法核对当前进程，安装已停止')
            subprocess.Popen([str(job / 'ApplyUpdate.exe'), str(self._root.resolve()), str(os.getpid()), str(stamp)], cwd=job, creationflags=subprocess.CREATE_NO_WINDOW)
            self._allow_close = True
            webview.windows[0].destroy()

    def regular_launch(self, action='status', payload=None):
        """Original game directory, native environment, no identity/profile injection."""
        p=payload or {}
        try:
            with self._lock:
                if action=='status':return {'ok':True,'data':copy.deepcopy(self._regular_status)}
                if action=='stop':
                    self._regular_cancel.set()
                    return {'ok':True,'data':copy.deepcopy(self._regular_status)}
                if action!='start':raise ValueError('常规启动操作无效')
                if self._updating:raise ValueError('正在安装更新，请稍后再试')
                if self._regular_status['active']:raise ValueError('常规启动正在进行，请等待或停止后续启动')
                count=p.get('count',1);delay=p.get('delay',1)
                if type(count) is not int or not 1<=count<=20:raise ValueError('每次可打开1–20个窗口')
                if type(delay) not in (int,float) or not 0<=delay<=60:raise ValueError('启动间隔为0–60秒')
                game,exe=self._app.find_game(self._config().get('game',''))
                self._regular_cancel=threading.Event();cancel=self._regular_cancel
                self._regular_status={'active':True,'done':0,'total':count,'results':[],'stopped':False}
                thread=threading.Thread(target=self._regular_worker,args=(game,exe,count,delay,cancel),daemon=True);thread.start()
                return {'ok':True,'data':copy.deepcopy(self._regular_status)}
        except Exception as error:return {'ok':False,'error':str(error)}

    def _regular_worker(self, game, exe, count, delay, cancel):
        try:
            for index in range(count):
                if cancel.is_set():break
                with self._lock:
                    if self._updating:cancel.set();break
                    try:
                        # Intentionally bypass prepare(), proxy/device components and role registration.
                        child=subprocess.Popen([str(exe)],cwd=game)
                        self._regular_children=[p for p in self._regular_children if p.poll() is None]
                        self._regular_children.append(child)
                        result={'index':index+1,'ok':True,'pid':child.pid}
                        self._note('常规启动已提交第 '+str(index+1)+' 个窗口')
                    except Exception as error:result={'index':index+1,'ok':False,'error':str(error)}
                    self._regular_status['results'].append(result);self._regular_status['done']=index+1
                if index<count-1 and cancel.wait(delay):break
        finally:
            with self._lock:
                self._regular_status['active']=False;self._regular_status['stopped']=cancel.is_set()

    def _window_groups(self, rows, cfg=None):
        cfg=cfg or self._config();plans=cfg.get('layout_plans',{})
        states={k:self._state(k) for plan in plans.values() for k in plan.get('roles',[])}
        return window_groups.group_rows(rows,plans,cfg.get('plan_order',[]),states)

    def _ordered_windows(self,rows):
        ordered=[];cfg=self._config();names=list(dict.fromkeys([*cfg.get('plan_order',[]),*cfg.get('layout_plans',{})]))
        for name,members in self._window_groups(rows,cfg):
            index=names.index(name) if name in names else len(names)
            for row in members:ordered.append({**row,'plan':name,'plan_color':window_groups.COLORS[index%4]})
        return ordered

    def _unified_settings(self, value=None):
        source={**{'screen':'','columns':3,'width':960,'height':540,'gap':8,'padding':8,'new_row':True,'aspect':True,'auto_columns':False},**(value or {})}
        result={k:int(source[k]) for k in ('columns','width','height','gap','padding')}
        if not 1<=result['columns']<=50 or not 160<=result['width']<=16384 or not 90<=result['height']<=16384 or any(not 0<=result[k]<=1000 for k in ('gap','padding')):raise ValueError('按方案排列参数超出范围')
        result.update({k:bool(source[k]) for k in ('new_row','aspect','auto_columns')});result['screen']=str(source['screen'])
        return result

    def _unified_screen(self, settings):
        screens=window_layout.screens()
        target=next((s for s in screens if s['id']==settings['screen']),None)
        if not target and settings['screen']:raise ValueError('统一排列的目标屏幕已断开，请重新选择屏幕')
        if not target:target=next((s for s in screens if s['primary']),screens[0] if screens else None)
        if not target:raise ValueError('没有可用显示器')
        return target

    def scheme_layout(self, action='status', payload=None):
        p=payload or {}
        try:
            with self._lock:
                cfg=self._config();saved=self._unified_settings(cfg.get('unified_layout'))
                if action=='status':return {'ok':True,'data':{'settings':saved,'warning':''}}
                if self._updating:raise ValueError('正在安装更新，请稍后再试')
                if action=='settings':
                    settings=self._unified_settings({**saved,**p})
                    self._unified_screen(settings)
                    cfg['unified_layout']=settings;self._save(cfg)
                    return {'ok':True,'data':{'settings':settings,'warning':''}}
                if action not in ('preview','apply'):raise ValueError('按方案排列操作无效')
                settings=self._unified_settings({**saved,**p.get('settings',{})});target=self._unified_screen(settings)
                rows=window_layout.running_game_windows(role_reader.game_pids(),self._app.process_stamp)
                groups=self._window_groups(rows,cfg)
                if not rows:raise ValueError('没有可整理的运行窗口')
                frame=(0,0)
                for row in rows:
                    f=window_layout.border({'pid':row['pid'],'stamp':int(row['stamp'])},self._app.process_stamp);frame=(max(frame[0],f[0]),max(frame[1],f[1]))
                opts={k:settings[k] for k in ('columns','width','height','gap','padding','new_row','aspect','auto_columns')}
                shrunk=False
                try:rects=window_groups.plan_blocks(groups,target['work'],frame=frame,**opts)
                except window_groups.LayoutSpaceError:
                    rects=window_groups.plan_blocks(groups,target['work'],frame=frame,shrink=True,**opts);shrunk=True
                if action=='preview':return {'ok':True,'data':{'rects':rects,'shrink':shrunk,'count':len(rows),'screen':target['id'],'windows':self._ordered_windows(rows)}}
                if shrunk and p.get('allow_shrink') is not True:raise window_groups.LayoutSpaceError('窗口空间不足，请先确认缩小后整理，或切换屏幕')
                ordered=[r for _,members in groups for r in members]
                self._window_inventory={r['id']:r for r in rows}
                moved=self.running_windows('place',{'windows':ordered,'rects':rects})
                if not moved['ok']:raise ValueError(moved['error'])
                results=moved['data']['results']
                self._note('已按方案顺序整理 '+str(sum(r['ok'] for r in results))+' 个窗口')
                return {'ok':True,'data':{'results':results,'shrink':shrunk}}
        except Exception as error:return {'ok':False,'error':str(error)}

    def group_frames(self, action='status', payload=None):
        try:
            with self._lock:
                if action=='status':return {'ok':True,'data':self._group_frames.status() if self._group_frames else {'visible':False,'groups':0,'error':''}}
                if action=='hide':
                    data=self._group_frames.command('hide') if self._group_frames else {'visible':False,'groups':0,'error':''}
                    return {'ok':True,'data':data}
                if action!='show':raise ValueError('分组框操作无效')
                if self._updating:raise ValueError('正在安装更新，请稍后再试')
                cfg=self._config();plans=cfg.get('layout_plans',{});name=(payload or {}).get('plan')
                if name is not None and name not in plans:raise ValueError('请先保存方案，再显示分组框')
                rows=window_layout.running_game_windows(role_reader.game_pids(),self._app.process_stamp)
                states={key:self._state(key) for plan in plans.values() for key in plan.get('roles',[])}
                groups=window_groups.group_rows(rows,plans,cfg.get('plan_order',[]),states,only=name)
                if not groups:raise ValueError('没有可显示的运行窗口，请先启动'+('该方案' if name else '游戏'))
                if self._group_frames is None or self._group_frames.stopped:self._group_frames=window_groups.GroupFrames(self._app.process_stamp)
                return {'ok':True,'data':self._group_frames.command('show',groups)}
        except Exception as error:return {'ok':False,'error':str(error)}

    def close_group_frames(self):
        if self._group_frames:self._group_frames.close()

    def running_windows(self, action='list', payload=None):
        p=payload or {}
        try:
            with self._lock:
                if self._updating:raise ValueError('正在安装更新，请稍后再试')
                # Reuse the verified inventory while dragging; act() still checks the
                # process creation stamp immediately before every native move.
                selected=p.get('windows',[])
                cache=self._window_inventory
                if action=='place' and isinstance(selected,list) and selected and all(isinstance(w,dict) and w.get('id') in cache for w in selected):
                    rows=list(cache.values())
                else:
                    rows=window_layout.running_game_windows(role_reader.game_pids(),self._app.process_stamp)
                    self._window_inventory={row['id']:row for row in rows}
                screens=window_layout.screens()
                if action=='list':return {'ok':True,'data':{'windows':self._ordered_windows(rows),'screens':screens}}
                selected=p.get('windows',[])
                if not isinstance(selected,list) or not selected or len(selected)>200:raise ValueError('请先选择运行窗口')
                known={r['id']:r for r in rows};ids=[r['id'] for r in selected]
                if len(ids)!=len(set(ids)) or any(k not in known for k in ids):raise ValueError('窗口已退出或变化，请刷新后重新选择')
                states={k:{'pid':known[k]['pid'],'stamp':int(known[k]['stamp'])} for k in ids}
                if action=='close':
                    if p.get('stop_regular') is True:self._regular_cancel.set()
                    selected_processes={self._role_process_identity(state) for state in states.values()}
                    tracked={role['id']:self._state(role['id']) for role in self._roles()}
                    tracked={key:state for key,state in tracked.items() if self._role_process_identity(state) in selected_processes}
                    self._observe_role_activity(tracked)
                    results=[]
                    for key in ids:
                        try:
                            window_layout.terminate_tracked(states[key]);results.append({'id':key,'ok':True})
                        except Exception as error:results.append({'id':key,'ok':False,'error':str(error)})
                    self._observe_role_activity(tracked)
                    return {'ok':True,'data':{'results':results}}
                if action=='place':
                    rects=p.get('rects',{})
                    for key in ids:
                        r=rects.get(key)
                        if not isinstance(r,list) or len(r)!=4 or any(type(v) is not int for v in r) or not 160<=r[2]<=16384 or not 90<=r[3]<=16384:raise ValueError('窗口位置或尺寸无效')
                        if not any(r[0]>=m['work'][0] and r[1]>=m['work'][1] and r[0]+r[2]<=m['work'][0]+m['work'][2] and r[1]+r[3]<=m['work'][1]+m['work'][3] for m in screens):raise ValueError('窗口超出屏幕工作区，请调整位置')
                    results=[]
                    for key in ids:
                        try:
                            hwnd=window_layout.guarded_window(states[key],self._app.process_stamp)
                            u=window_layout.api();u.IsIconic.argtypes=[window_layout.W.HWND];u.IsZoomed.argtypes=[window_layout.W.HWND];u.ShowWindow.argtypes=[window_layout.W.HWND,window_layout.C.c_int]
                            if u.IsIconic(hwnd) or u.IsZoomed(hwnd):u.ShowWindow(hwnd,9)
                            window_layout.act(states[key],self._app.process_stamp,rectangle=rects[key]);
                            if p.get('stack') is True:window_layout.raise_tracked(states[key],self._app.process_stamp)
                            results.append({'id':key,'ok':True})
                        except Exception as error:results.append({'id':key,'ok':False,'error':str(error)})
                    return {'ok':True,'data':{'results':results}}
                if action=='focus':
                    self._focus_window(states[ids[0]])
                    return {'ok':True,'data':{}}
                if action not in ('preview','apply'):raise ValueError('不支持的窗口操作')
                screen=next((r for r in screens if r['id']==p.get('screen')),None)
                if not screen:raise ValueError('目标屏幕已变化，请刷新')
                settings=p.get('settings',{})
                opts={k:int(settings.get(k,v)) for k,v in [('width',960),('height',540),('columns',3),('gap',8),('padding',8)]}
                if not 160<=opts['width']<=16384 or not 90<=opts['height']<=16384 or not 1<=opts['columns']<=50 or any(not 0<=opts[k]<=1000 for k in ('gap','padding')):raise ValueError('排列参数超出范围')
                opts.update(aspect=bool(settings.get('aspect',True)),mode=settings.get('mode','网格排列'),auto_columns=bool(settings.get('auto_columns',False)))
                if opts['mode'] not in ('网格排列','错落排列','反向错落','自定义坐标'):raise ValueError('排列模式无效')
                opts.update({k:int(settings.get(k,v)) for k,v in [('start_x',0),('start_y',0),('offset_x',100),('offset_y',100)]})
                frames=[window_layout.border(states[k],self._app.process_stamp) for k in ids]
                frame=(max(f[0] for f in frames),max(f[1] for f in frames))
                profiles=p.get('profiles',{}) if opts['mode']=='自定义坐标' else {}
                rects=window_layout.profile_rectangles(ids,screen['work'],profiles,frame=frame,**opts)
                if action=='preview':return {'ok':True,'data':{'work':screen['work'],'rects':rects,'frame':frame}}
                results=[]
                for key in ids:
                    try:
                        # Revalidate identity just before each window action.
                        hwnd=window_layout.guarded_window(states[key],self._app.process_stamp)
                        u=window_layout.api();u.IsIconic.argtypes=[window_layout.W.HWND];u.IsZoomed.argtypes=[window_layout.W.HWND];u.ShowWindow.argtypes=[window_layout.W.HWND,window_layout.C.c_int]
                        if u.IsIconic(hwnd) or u.IsZoomed(hwnd):u.ShowWindow(hwnd,9)
                        window_layout.act(states[key],self._app.process_stamp,rectangle=rects[key]);
                        if opts['mode'] in ('错落排列','反向错落'):window_layout.raise_tracked(states[key],self._app.process_stamp)
                        results.append({'id':key,'ok':True})
                    except Exception as error:results.append({'id':key,'ok':False,'error':str(error)})
                return {'ok':True,'data':{'results':results}}
        except Exception as error:return {'ok':False,'error':str(error)}

    def data_read_job(self, action='status', payload=None):
        p=payload or {}
        try:
            with self._lock:
                if action == 'start':self._require_data_access()
            with self._lock:
                current=getattr(self,'_data_read_job',None)
                if action=='status':
                    if not current or p.get('id')!=current['id']:raise ValueError('读取任务不存在，请刷新记录')
                    return {'ok':True,'data':copy.deepcopy(current)}
                if action=='start':self._require_data_access()
                if action!='start' or p.get('kind') not in ('checklist','shops'):raise ValueError('读取任务无效')
                if self._updating:raise ValueError('正在安装更新，请稍后再试')
                if current and current['state']=='running' or self._mail_reading or self._bounty_reading or self._shop_reading or getattr(self, '_read_entry_count', 0):raise ValueError('已有读取任务，请等待完成')
                job={'id':uuid.uuid4().hex,'state':'running'}
                self._data_read_job=job
                kind=p['kind'];request=copy.deepcopy(p.get('request') or {})
                def work():
                    try:
                        reply=self.task_checklist('read',request) if kind=='checklist' else self.weekly_shops('read',request)
                    except Exception as error:reply={'ok':False,'error':str(error)}
                    with self._lock:job.update(state='finished',reply=reply)
                threading.Thread(target=work,daemon=True,name='data-read-job').start()
                return {'ok':True,'data':copy.deepcopy(job)}
        except Exception as error:return {'ok':False,'error':str(error)}

    def weekly_shops(self,action='load',payload=None):
        p=payload or {};reading=False
        try:
            with self._lock:
                if action == 'read':self._require_data_access()
                if self._updating:raise ValueError('正在安装更新，请稍后再试')
                store=weekly_shops.WeeklyShopStore(self._root)
                if action=='read':
                    if self._mail_reading or self._bounty_reading or self._shop_reading or getattr(self, '_read_entry_count', 0):raise ValueError('已有读取任务，请稍后再试')
                    self._shop_reading=True;reading=True
                if action=='display':
                    if self._shop_reading:raise ValueError('正在读取商店，请读取完成后保存显示选择')
                    return {'ok':True,'data':store.display(p.get('keys'))}
            if action=='load':data=store.load()
            elif action=='windows':data=store.windows(self._app)
            elif action=='read':data=store.read(self._app,p.get('target','all'))
            else:raise ValueError('操作无效')
            return {'ok':True,'data':data}
        except Exception as e:return {'ok':False,'error':str(e)}
        finally:
            if reading:
                with self._lock:self._shop_reading=False

    def task_checklist(self, action='load', payload=None):
        p=payload or {};reading=False
        try:
            with self._lock:
                if action == 'read':self._require_data_access()
                if self._updating:raise ValueError('正在安装更新，请稍后再试')
                store=task_checklist.ChecklistStore(self._root)
                if action=='read':
                    if self._mail_reading or self._bounty_reading or self._shop_reading or getattr(self, '_read_entry_count', 0):raise ValueError('已有读取任务，请等待完成')
                    self._bounty_reading=True;reading=True
            if action=='windows':
                rows=window_layout.running_game_windows(role_reader.game_pids(),self._app.process_stamp)
                return {'ok':True,'data':[{'id':x['id'],'title':x['title']} for x in rows]}
            if action=='reminders':return {'ok':True,'data':store.foster_reminders()}
            if action=='set':store.set(p)
            elif action=='groups':store.group(p)
            elif action=='snapshots':
                result=store.setting_snapshot(p)
                return {'ok':True,'data':{'snapshot':store.load(),**result}}
            elif action=='read':
                rows=window_layout.running_game_windows(role_reader.game_pids(),self._app.process_stamp)
                if not rows:raise ValueError('没有运行中的游戏窗口')
                target=p.get('target','all')
                selected_role=p.get('role')
                if selected_role:
                    if not any(role['key']==selected_role for role in store.load()['roles']):raise ValueError('所选角色不存在，请刷新记录')
                    rows=[task_checklist.running_role_window(self._app,selected_role,ROOT)]
                elif target!='all':
                    rows=[row for row in rows if row['id']==target]
                    if len(rows)!=1:raise ValueError('所选窗口已关闭或重启，请刷新窗口列表后重试')
                results=[]
                catalog=json.loads((ROOT/'servers.json').read_text(encoding='utf-8'))['servers']
                def fetch(row):return bounty_transport.read_checklist(row['pid'],int(row['stamp']),self._app.process_stamp,ROOT/'hardware/checklist-reader/checklist_agent.dll')
                for row,doc,error in bounty_transport.read_windows(rows,fetch):
                    try:
                        if error:raise error
                        identity=doc['role']
                        if selected_role and str(identity['server_id'])+':'+str(identity['short_id'])!=selected_role:raise ValueError('窗口角色已变化，请重试；原记录已保留')
                        role_reader.parse_identity([[identity['short_id'],identity['server_id'],identity['nickname'],1]],[])
                        identity['server']=next((x['name'] for x in catalog if str(x['id'])==str(identity['server_id'])),'区服待识别')
                        evidence=doc.get('_guild_boss_evidence',{})
                        if 'd9' not in doc.get('observations',{}) and evidence:
                            # An undated server result can confirm an already dated weekly record,
                            # but must never establish a new week's completion by itself.
                            detail='本周已完成 · 伤害 '+format(evidence['damage'],',')
                            if type(evidence.get('rank')) is int and evidence['rank']>0:detail+=' · 第 '+str(evidence['rank'])+' 名'
                            role_key=str(identity['server_id'])+':'+str(identity['short_id'])
                            with store.connect() as db:
                                prior=db.execute('SELECT source,status,detail FROM observations WHERE role=? AND task=? AND bucket=?',(role_key,'d9',task_checklist.bucket('weekly'))).fetchone()
                            previous=dict(zip(('source','status','detail'),prior)) if prior else None
                            if previous and previous['source']=='auto' and previous['status']=='done' and previous['detail']==detail:
                                doc['observations']['d9']={'status':'done','detail':detail}
                            else:doc['_support_refresh_warning']='已查到退治战绩，但场次日期未核实，保留原记录'
                        doc['_read_window']=row['id']
                        store.save(doc)
                        result={'title':row['title'],'count':len(doc.get('observations',{})),'missing':len(task_checklist.SUPPORTED)-len(doc.get('observations',{})),'warning':doc.get('_support_refresh_warning','')}
                        results.append(result)
                    except Exception as e:
                        store.record_read_failure(window=row['id'],role=selected_role,error=str(e))
                        results.append({'title':row['title'],'error':str(e)})
                return {'ok':True,'data':{'results':results}}
            elif action!='load':raise ValueError('操作无效')
            return {'ok':True,'data':store.load()}
        except Exception as e:return {'ok':False,'error':str(e)}
        finally:
            if reading:
                with self._lock:self._bounty_reading=False

    def bounty_tasks(self, action='history', payload=None):
        p = payload or {}
        reading = False
        try:
            with self._lock:
                if action == 'read':self._require_data_access()
                if self._updating:
                    raise ValueError('正在安装更新，请稍后再试')
                if self._bounty_store is None:
                    self._bounty_store = bounty_tasks.BountyStore(self._root, self._app)
                store = self._bounty_store
                if action == 'read':
                    if self._mail_reading or self._bounty_reading or self._shop_reading or getattr(self, '_read_entry_count', 0):
                        raise ValueError('已有游戏数据读取任务，请等待完成')
                    self._bounty_reading = True
                    reading = True
            if action == 'launch_matches':
                import server_merges
                keys=p.get('keys',[])
                if not isinstance(keys,list) or len(keys)>2000:raise ValueError('角色列表无效')
                with self._lock:roles=copy.deepcopy([r for r in self._roles() if r.get('confirmed')])
                matches={}
                for key in keys:
                    if not isinstance(key,str) or len(key)>80 or len(key.split(':'))!=2 or not all(x.isdigit() for x in key.split(':')):continue
                    found=server_merges.matches(key,roles)
                    if len(found)==1:matches[key]=found[0]['id']
                return {'ok':True,'data':matches}
            if action == 'history':
                return store.history(p.get('day'))
            if action == 'windows':
                return store.windows()
            if action == 'read':
                return store.read(p.get('target', 'all'))
            raise ValueError('悬赏操作无效')
        except Exception as error:
            return {'ok': False, 'error': str(error)}
        finally:
            if reading:
                with self._lock:
                    self._bounty_reading = False

    def mystery_shop(self, action='load', payload=None):
        p = payload or {}
        reading = False
        try:
            with self._lock:
                if action in ('read', 'read_bonds'):self._require_data_access()
                if self._updating:
                    raise ValueError('正在安装更新，请稍后再试')
                if self._shop_store is None:
                    self._shop_store = mystery_shop.ShopStore(self._root, self._app)
                store = self._shop_store
                if action in ('read','read_bonds'):
                    if self._mail_reading or self._bounty_reading or self._shop_reading or getattr(self, '_read_entry_count', 0):
                        raise ValueError('已有游戏数据读取任务，请等待完成')
                    self._shop_reading = True
                    reading = True
            def decorated(data):
                data.update(store.main_settings(self._roles(),group_names=self._config().get('groups',[])))
                return data
            if action == 'read_bonds':
                return {'ok':True,'data':decorated(store.read_main_bonds(p.get('key')))}
            if action == 'mains':
                store.main_settings(self._roles(),p.get('keys'),group_names=self._config().get('groups',[]))
                return {'ok':True,'data':decorated(store.load())}
            if action == 'load':
                return {'ok': True, 'data': decorated(store.load())}
            if action == 'windows':
                return {'ok': True, 'data': store.windows()}
            if action == 'read':
                return {'ok': True, 'data': decorated(store.read(p.get('target', 'all')))}
            raise ValueError('神秘商店操作无效')
        except Exception as error:
            return {'ok': False, 'error': str(error)}
        finally:
            if reading:
                with self._lock:
                    self._shop_reading = False

    def blue_records(self, action='load', payload=None):
        try:
            p = payload or {}
            with self._lock:
                if self._updating:
                    raise ValueError('正在安装更新，请稍后再试')
                roles = copy.deepcopy(self._roles())
                if action == 'load':
                    data = self._blue.sync_mail_blue(None,roles)['snapshot']
                elif action == 'sync_mail':
                    data = self._blue.sync_mail_blue(p.get('revision'),roles)
                elif action == 'subjects':
                    data = self._blue.subjects(p.get('ids'), p.get('revision'), roles)
                elif action == 'save':
                    data = self._blue.save(p.get('rows'), p.get('revision'), p.get('allow_replace', False), roles)
                elif action == 'history':
                    data = self._blue.history(p.get('role_id'), p.get('date'))
                else:
                    raise ValueError('不支持的蓝票操作')
                return {'ok': True, 'data': data}
        except Exception as error:
            return {'ok': False, 'error': str(error)}

    def _mail_bound_role(self, envelope, pid, stamp):
        identity=envelope.get('role',{})
        roles=self._roles()
        exact=[r for r in roles if str(r.get('short_id'))==str(identity.get('short_id'))
               and str(r.get('server_id'))==str(identity.get('server_id'))]
        if len(exact)==1:return exact[0]['id']
        if len(exact)>1:raise ValueError('存在重复的已绑定角色，请先整理重复记录')
        # Merged servers can expose a physical server different from the login zone.
        # Accept only a tracked, creation-time-matched window whose own fresh login
        # configuration confirms the saved role. Never match by nickname alone.
        verified=[]
        servers=self._app.read_json(ROOT/'servers.json',{})['servers']
        for role in roles:
            if not role.get('confirmed') or str(role.get('short_id'))!=str(identity.get('short_id')):continue
            state=self._state(role['id'])
            if state.get('pid')!=pid or state.get('stamp')!=stamp:continue
            config=self._app.account_folder(self._app.DATA/'profiles',role['id'])/'game/Documents/clientconfig'
            try:
                current=role_reader.read_identity(pid,stamp,self._app.process_stamp,config,servers)
            except (OSError,ValueError):continue
            if (str(current['short_id'])==str(identity.get('short_id'))
                    and str(current['server_id'])==str(role.get('server_id'))
                    and current['nickname']==identity.get('nickname')):
                verified.append(role['id'])
        if len(verified)!=1:
            raise ValueError('当前窗口无法与已确认角色唯一对应；请使用启动器启动该角色，并进入庭院后重试')
        return verified[0]

    def _mail_server_name(self, envelope):
        identity=envelope.get('role',{})
        catalog=self._app.read_json(ROOT/'servers.json',{}).get('servers',[])
        identity['server']=next((s['name'] for s in catalog if str(s['id'])==str(identity.get('server_id'))),'区服名称待识别')
        return envelope

    def _read_all_mail(self, p):
        self._require_data_access()
        with self._lock:
            if self._updating:raise ValueError('正在安装更新，请稍后再试')
            if p.get('confirm') is not True:raise ValueError('请确认临时只读读取')
            if self._mail_reading or self._bounty_reading or self._shop_reading:raise ValueError('已有游戏数据读取任务，请稍后再试')
            snapshot=self._blue.mail_archives(self._roles())
            if p.get('revision')!=snapshot['revision']:raise ValueError('记录已变化，请刷新后重试')
            targets=[(pid,self._app.process_stamp(pid)) for pid in sorted(role_reader.game_pids())]
            self._mail_reading=True
            self._mail_batch_progress={'active':True,'done':0,'total':len(targets),'label':'准备读取'}
        results=[];revision=snapshot['revision']
        try:
            for index,(pid,stamp) in enumerate(targets):
                with self._lock:self._mail_batch_progress.update(done=index,label=f'窗口 {index+1} / {len(targets)}')
                try:
                    if not stamp or self._app.process_stamp(pid)!=stamp:raise ValueError('窗口已退出或进程已变化')
                    envelope=self._mail_server_name(mail_reader.read(pid,stamp,self._app.process_stamp,ROOT/'hardware/mail-reader/mail_agent.dll'))
                    with self._lock:
                        current=self._blue.mail_archives(self._roles())
                        if current['revision']!=revision:raise ValueError('记录被其他操作修改，请刷新后重试')
                        result=self._blue.import_mail(envelope,revision,self._roles(),project_blue=True,standalone=True)
                    revision=result['snapshot']['revision']
                    results.append({'pid':pid,'label':result['label'],'ok':True,'added':result['added'],'duplicates':result['duplicates'],'loaded_count':result['loaded_count'],'warnings':result['warnings']})
                except Exception as error:results.append({'pid':pid,'ok':False,'error':str(error)})
                with self._lock:self._mail_batch_progress['done']=index+1
            with self._lock:snapshot=self._blue.mail_archives(self._roles())
            return {'results':results,'snapshot':snapshot,'added':sum(r.get('added',0) for r in results),'duplicates':sum(r.get('duplicates',0) for r in results),'succeeded':sum(bool(r['ok']) for r in results),'failed':sum(not r['ok'] for r in results)}
        finally:
            with self._lock:
                self._mail_reading=False
                self._mail_batch_progress.update(active=False)

    def blue_mail(self, action='list', payload=None):
        p=payload or {};reserved=False
        try:
            with self._lock:
                if action in ('read', 'read_role', 'read_all'):
                    self._require_data_access()
                    if self._mail_reading or self._bounty_reading or self._shop_reading or getattr(self, '_read_entry_count', 0):raise ValueError('已有游戏数据读取任务，请稍后再试')
                    self._read_entry_count=1;reserved=True
            expected_scope=None
            if action=='read_role':
                if p.get('confirm') is not True:raise ValueError('请确认临时只读读取')
                expected_scope=self._blue.mail_archive_scope(p.get('role_id',''))
                row=task_checklist.running_role_window(self._app,expected_scope,ROOT)
                p={**p,'pid':row['pid'],'stamp':str(row['stamp'])}
                action='read'
            if action=='read_all':return {'ok':True,'data':self._read_all_mail(p)}
            with self._lock:
                if action=='read':self._require_data_access()
                if self._updating:raise ValueError('正在安装更新，请稍后再试')
                if action=='status':return {'ok':True,'data':copy.deepcopy(self._mail_batch_progress)}
                if action=='archives':return {'ok':True,'data':self._blue.mail_archives(self._roles())}
                if action=='groups':return {'ok':True,'data':self._blue.mail_group(p,self._roles())}
                if action=='records':return {'ok':True,'data':self._blue.mail_records(self._roles())}
                if action=='list':
                    rows=[]
                    u=window_layout.api()
                    for pid in sorted(role_reader.game_pids()):
                        stamp=self._app.process_stamp(pid)
                        if not stamp:continue
                        hwnd=window_layout.window_for(pid)
                        title=''
                        if hwnd:
                            buffer=window_layout.C.create_unicode_buffer(u.GetWindowTextLengthW(hwnd)+1)
                            u.GetWindowTextW(hwnd,buffer,len(buffer))
                            title=buffer.value.strip()
                        if self._app.process_stamp(pid)!=stamp:continue
                        rows.append({'pid':pid,'stamp':str(stamp),'title':title or f'游戏窗口 {len(rows)+1}（标题未就绪）'})
                    return {'ok':True,'data':rows}
                if action!='read' or p.get('confirm') is not True:raise ValueError('请确认临时只读读取')
                if self._mail_reading or self._bounty_reading or self._shop_reading:raise ValueError('已有游戏数据读取任务，请稍后再试')
                pid=int(p.get('pid',0));stamp=self._app.process_stamp(pid)
                if pid not in role_reader.game_pids() or not stamp or str(stamp)!=str(p.get('stamp')):raise ValueError('游戏窗口已变化，请刷新')
                self._mail_reading=True
            try:
                envelope=self._mail_server_name(mail_reader.read(pid,stamp,self._app.process_stamp,ROOT/'hardware/mail-reader/mail_agent.dll'))
                if expected_scope:
                    identity=envelope.get('role',{})
                    scope=str(identity.get('server_id'))+':'+str(identity.get('short_id'))
                    if scope!=expected_scope:raise ValueError('窗口角色已变化，本次未保存，请重试')
                with self._lock:
                    result=self._blue.import_mail(envelope,p.get('revision'),self._roles(),project_blue=True,standalone=True)
                return {'ok':True,'data':result}
            finally:
                with self._lock:self._mail_reading=False
        except Exception as error:return {'ok':False,'error':str(error)}
        finally:
            if reserved:
                with self._lock:self._read_entry_count=0

    def blue_export(self, payload):
        try:
            import base64
            import webview
            kind = payload.get('kind')
            if kind not in ('json', 'csv', 'png'):
                raise ValueError('导出格式无效')
            content = payload.get('content')
            if not isinstance(content, str) or len(content) > 24 * 1024 * 1024:
                raise ValueError('导出内容过大')
            raw = base64.b64decode(content, validate=True) if kind == 'png' else content.encode('utf-8-sig' if kind == 'csv' else 'utf-8')
            if kind == 'png' and not raw.startswith(bytes.fromhex('89504e470d0a1a0a')):
                raise ValueError('图片格式无效')
            filename = payload.get('filename', '蓝票记录.' + kind)
            if not isinstance(filename, str) or len(filename)>180 or not filename.endswith('.'+kind) or any(c in filename for c in '/\\:*?\"<>|') or any(ord(c)<32 for c in filename):
                raise ValueError('导出文件名无效')
            file = webview.windows[0].create_file_dialog(webview.FileDialog.SAVE, save_filename=filename)
            if not file:
                return {'ok': True, 'data': {'cancelled': True}}
            target = Path(file[0] if isinstance(file, (list, tuple)) else file)
            if target.is_symlink() or target.is_junction():
                raise ValueError('导出目标不能是链接')
            target.write_bytes(raw)
            return {'ok': True, 'data': {'cancelled': False}}
        except Exception as error:
            return {'ok': False, 'error': str(error)}

    def choose_folder(self):
        import webview
        result = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)
        return result[0] if result else None

    def command(self, action, payload=None):
        operations = {'green_mode': self._set_green_mode, 'game': self._game, 'device_profile': self._device_profile, 'device_check': self._device_check, 'detect_game': self._detect_game, 'delete_removed': self._delete_removed, 'inspect_removed': self._inspect_removed, 'game_preferences': self._game_preferences, 'group': self._group, 'save_plan': self._save_plan,
                      'delete_plan': self._delete_plan, 'window': self._window, 'preview': self._preview,
                      'arrange': self._arrange, 'restore': self._restore, 'close': self._close,
                      'start': self._start, 'add': self._add, 'read': self._read, 'confirm': self._confirm,
                      'scan_sync': self._scan_sync, 'sync': self._sync, 'reset_legacy': self._reset_legacy, 'role_meta': self._role_meta,
                      'remove_roles': self._remove_roles, 'restore_role': self._restore_role, 'single_start': self._single_start, 'plan_order': self._plan_order, 'finish_close': self._finish_close, 'role_view': self._role_view, 'close_plan': self._close_plan, 'start_member': self._start_member, 'member_view': self._member_view, 'nav_visibility': self._nav_visibility, 'sidebar_collapsed': self._sidebar_collapsed, 'proxy_save': self._proxy_save, 'proxy_delete': self._proxy_delete, 'laoyu_restore': self._laoyu_restore, 'proxy_test': self._proxy_test, 'proxy_bind': self._proxy_bind, 'proxy_trial_start': self._proxy_trial_start, 'proxy_backend': self._proxy_backend, 'laoyu_probe': self._laoyu_probe, 'laoyu_sync': self._laoyu_sync, 'proxy_dns_test': self._proxy_dns_test, 'launch_preflight': self._launch_preflight}
        try:
            if self._updating:
                raise ValueError('正在准备更新，请完成或取消更新后再操作。')
            if action not in operations:
                raise ValueError('不支持的操作')
            with self._lock:
                if action in ('read', 'confirm', 'device_profile', 'device_check') or action.startswith(('proxy_', 'laoyu_')):
                    self._require_data_access()
                return {'ok': True, 'data': operations[action](payload or {})}
        except Exception as error:
            return {'ok': False, 'error': str(error)}

    def _device_session_alive(self, key):
        session = self._device_sessions.get(key)
        return session is not None and not session.process_ended()

    def _device_summaries(self, tracked):
        for key, session in list(self._device_sessions.items()):
            if session.process_ended():
                session.release_handles()
                self._device_sessions.pop(key, None)
        summaries = {}
        for role in self._roles():
            key = role['id']
            profile = role.get('device_identity')
            state = tracked.get(key,{})
            session = self._device_sessions.get(key)
            phase = 'off'
            if isinstance(profile,dict) and profile.get('enabled') is True:
                if session and session.pid==state.get('pid') and session.stamp==state.get('stamp'):
                    phase = 'loaded'
                elif self._running(state):
                    phase = 'unverified'
                else:
                    phase = 'configured'
            summaries[key] = {'phase':phase,'pid':state.get('pid'),'stamp':str(state.get('stamp') or '')}
        return summaries

    def _device_check(self, p):
        with self._lock:
            key = self._ids([p.get('id')])[0]
            role = next(r for r in self._roles() if r['id']==key)
            state = self._state(key)
            profile = role.get('device_identity')
            if not isinstance(profile,dict) or profile.get('enabled') is not True:
                return {'phase':'off','pid':state.get('pid'),'stamp':str(state.get('stamp') or '')}
            session = self._device_sessions.get(key)
            if not session or session.pid!=state.get('pid') or session.stamp!=state.get('stamp'):
                return {'phase':'unverified' if self._running(state) else 'configured','pid':state.get('pid'),'stamp':str(state.get('stamp') or ''),'hint':'当前启动器没有这个窗口的加载记录。需要核验时，请退出角色后从当前启动器重新启动。'}
            if session.process_ended():
                session.release_handles()
                self._device_sessions.pop(key,None)
                return {'phase':'configured','pid':state.get('pid'),'stamp':str(state.get('stamp') or '')}
        try:
            # On demand only, outside the main UI/config lock; no polling thread injection.
            status = session.read_status()
        except (OSError,ValueError):
            return {'phase':'check_failed','pid':state.get('pid'),'stamp':str(state.get('stamp') or ''),'error':'当前窗口状态核验失败，不能确认组件仍在启用。'}
        with self._lock:
            current = self._state(key)
            if self._device_sessions.get(key) is not session or current.get('pid')!=session.pid or current.get('stamp')!=session.stamp or session.process_ended():
                return {'phase':'unverified','pid':current.get('pid'),'stamp':str(current.get('stamp') or ''),'hint':'核验期间窗口已变化，旧结果已忽略，请刷新后重试。'}
        return {'phase':'checked' if status.get('active') else 'component_inactive','pid':session.pid,'stamp':str(session.stamp),'api_calls':status.get('api_calls',[]),'checked_at':time.time()}

    def _device_profile(self, p):
        key = self._ids([p.get('id')])[0]
        if self._running(self._state(key)) or self._device_session_alive(key) or self._proxy_routes().get(key,{}).get('active'):
            raise ValueError('请先退出角色及代理会话，再生成设备参数')
        return device_identity.new_profile()

    def _activate_device(self, key, role):
        if self._green_mode_enabled():
            return
        profile = device_identity.normalize(role.get('device_identity'))
        if not profile or not profile['enabled']:
            return
        state = self._state(key)
        old = self._device_sessions.get(key)
        if old and old.pid==state.get('pid') and old.stamp==state.get('stamp'):
            return
        if old:
            old.release_handles()
        self._device_sessions[key] = device_identity.Session(ROOT,state,profile,self._app.process_stamp)
        self._note('已启用实验性设备接口视图；不代表完整硬件身份隔离。')

    def _game_preferences(self, p):
        prefs = game_preferences.normalize(p)
        cfg = self._config()
        cfg['game_preferences'] = prefs
        self._save(cfg)
        self._note('游戏启动设置已保存，将在角色下次启动前应用。')
        return prefs

    def _detect_game(self, p):
        automatic = p.get('automatic') is True
        with self._lock:
            original = self._config().get('game', '')
        # Startup does not rescan or replace an already valid user configuration.
        if automatic:
            try:
                if original:
                    game, exe = self._app.find_game(original)
                    return {'current_valid': True, 'candidates': [{'path':str(game), 'executable':str(exe), 'sources':['当前配置']}], 'saved':False}
            except (OSError, ValueError):
                pass
        result = game_discovery.discover(self._app.find_game, original)
        result['saved'] = False
        with self._lock:
            cfg = self._config()
            if automatic and not result['current_valid'] and len(result['candidates']) == 1 and cfg.get('game', '') == original:
                cfg['game'] = result['candidates'][0]['path']
                self._save(cfg)
                result['saved'] = True
                self._note('已自动检测并保存游戏安装目录。')
        return result

    def _game(self, p):
        game, exe = self._app.find_game(p['path'])
        cfg = self._config()
        cfg['game'] = str(game)
        self._save(cfg)
        return str(game)

    def _group(self, p):
        cfg = self._config()
        kind, name = p['kind'], str(p.get('name', '')).strip()
        if not name:
            raise ValueError('请填写分组名称')
        groups = set(cfg.get('groups', []))
        if kind == 'new':
            groups.add(name)
        elif kind in ('rename', 'remove'):
            if name == '未分组':
                raise ValueError('默认分组不能重命名或取消')
            new = str(p.get('new', '')).strip() if kind == 'rename' else '未分组'
            if not new:
                raise ValueError('请填写新名称')
            groups.discard(name)
            groups.add(new)
            for a in cfg['accounts'] + cfg['pending']:
                if a.get('group') == name:
                    a['group'] = new
        elif kind == 'assign':
            ids = self._ids(p['ids'])
            groups.add(name)
            for a in cfg['accounts'] + cfg['pending']:
                if a['id'] in ids:
                    a['group'] = name
        else:
            raise ValueError('无效的分组操作')
        cfg['groups'] = sorted(groups)
        self._save(cfg)

    def _layout(self, p):
        ids = self._ids(p.get('ids', []))
        settings = dict(p.get('settings') or {})
        profiles = p['profiles'] if 'profiles' in p else self._config().get('window_profiles', {})
        screens = window_layout.screens()
        screen = next((s for s in screens if s['id'] == p.get('screen')), screens[0] if screens else None)
        if not screen:
            raise ValueError('没有可用显示器')
        frame = (0, 0)
        for key in ids:
            try:
                frame = window_layout.border(self._state(key), self._app.process_stamp)
                break
            except (OSError, ValueError):
                pass
        rects = window_layout.profile_rectangles(ids, screen['work'], profiles, frame=frame, **settings)
        return ids, rects, screen['work'], frame

    def _preview(self, p):
        ids, rects, work, frame = self._layout(p)
        return {'rects': rects, 'work': work, 'frame': frame}

    @staticmethod
    def _launch_delay(value):
        import math
        if isinstance(value, bool):
            raise ValueError('启动间隔需为 0～300 秒')
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            raise ValueError('启动间隔需为 0～300 秒') from None
        if not math.isfinite(seconds) or not 0 <= seconds <= 300:
            raise ValueError('启动间隔需为 0～300 秒')
        return seconds

    def _save_plan(self, p):
        self._layout(p)
        name = str(p.get('name', '')).strip()
        if not name:
            raise ValueError('请填写方案名称')
        cfg = self._config()
        plans = cfg.setdefault('layout_plans', {})
        old_name = str(p.get('old_name') or '').strip()
        if old_name and old_name not in plans:
            raise ValueError('原方案已不存在，请刷新后重试')
        if old_name != name and name in plans and 'old_name' in p:
            raise ValueError('已有同名方案，请使用其他名称')
        saved = {**plans.get(old_name or name, {}), 'settings': p['settings'], 'roles': p['ids'],
            'windows': {key: value for key, value in p.get('profiles', {}).items() if key in p['ids']}, 'screen_device': p.get('screen'), 'auto': bool(p.get('auto')), 'launch_delay': self._launch_delay(p.get('launch_delay', 0)), 'game_preferences':game_preferences.overrides(p.get('game_preferences'))}
        if old_name and old_name != name:
            cfg['layout_plans'] = {name if key == old_name else key: saved if key == old_name else value
                                   for key, value in plans.items()}
            cfg['plan_order'] = list(dict.fromkeys(name if key == old_name else key
                for key in cfg.get('plan_order', list(plans)) if key in plans))
        else:
            plans[name] = saved
        self._save(cfg)
        self._note(f'已保存排列方案：{name}')
        return name

    def _plan_order(self, p):
        cfg = self._config()
        order = p.get('names')
        known = set(cfg.get('layout_plans', {}))
        if not isinstance(order, list) or any(not isinstance(n, str) for n in order) or len(order) != len(set(order)) or set(order) != known:
            raise ValueError('方案列表已变化，请刷新后重新排序')
        cfg['plan_order'] = list(order)
        self._save(cfg)
        return order

    def _delete_plan(self, p):
        cfg = self._config()
        cfg.setdefault('layout_plans', {}).pop(p['name'], None)
        self._save(cfg)

    def _window(self, p):
        self._layout(p)
        cfg = self._config()
        known = {a['id'] for a in self._roles()}
        profiles = {key: {k: int(v) for k, v in value.items() if k in ('x', 'y', 'width', 'height')}
                    for key, value in p.get('profiles', {}).items() if key in known}
        cfg['window_profiles'] = profiles
        self._save(cfg)

    def _arrange(self, p):
        ids, rects, work, frame = self._layout(p)
        cfg = self._config()
        positions = cfg.setdefault('last_window_positions', {})
        count = 0
        for key in ids:
            try:
                positions[key] = window_layout.act(self._state(key), self._app.process_stamp, rectangle=rects[key])
                if p.get('settings',{}).get('mode') in ('错落排列','反向错落'):window_layout.raise_tracked(self._state(key),self._app.process_stamp)
                count += 1
            except (OSError, ValueError):
                pass
        if not count:
            raise ValueError('所选角色没有已出现的、由本工具跟踪的游戏窗口')
        self._save(cfg)
        self._note(f'已排列 {count} 个游戏窗口')
        return count

    def _restore(self, p):
        count = 0
        for key, rect in self._config().get('last_window_positions', {}).items():
            if key not in {a['id'] for a in self._roles()}:
                continue
            try:
                window_layout.act(self._state(key), self._app.process_stamp, rectangle=rect)
                count += 1
            except (OSError, ValueError):
                pass
        self._note(f'已恢复 {count} 个窗口位置')
        return count

    def _close_plan(self, p):
        cfg = self._config()
        name = p.get('name')
        if not isinstance(name, str) or name not in cfg.get('layout_plans', {}):
            raise ValueError('启动方案已不存在，请刷新后重试')
        known = {a['id'] for a in cfg['accounts'] + cfg['pending']}
        ids = list(dict.fromkeys(key for key in cfg['layout_plans'][name].get('roles', []) if key in known))
        return self._close({'ids': ids, 'force': bool(p.get('force'))})

    def _close(self, p):
        ids = self._ids(p['ids'])
        count = 0
        routes = self._proxy_routes()
        self._observe_role_activity({key:self._state(key) for key in ids})
        for key in ids:
            trial = routes.get(key,{})
            try:
                if trial.get('active'):
                    ticket = trial.get('ticket')
                    if ticket:
                        cancel = (self._root / 'data/laoyu-sessions' if trial.get('provider')=='laoyu' else ROOT / 'proxy-engine-experiment/tickets') / (ticket + '.cancel')
                        cancel.parent.mkdir(exist_ok=True)
                        cancel.write_text('cancel', encoding='ascii')
                        self._launch_status[key]={**self._launch_status.get(key,{}),'phase':'cancelled','error':''}
                    if not self._running(self._state(key)):
                        count += 1
                        continue
                if p.get('force'):
                    if window_layout.terminate_tracked(self._state(key)):
                        count += 1
                        self._launch_status[key]={**self._launch_status.get(key,{}),'phase':'cancelled','error':''}
                else:
                    window_layout.act(self._state(key), self._app.process_stamp, close=True)
                    count += 1
            except (OSError, ValueError):
                pass
        self._observe_role_activity({key:self._state(key) for key in ids})
        self._note(f'已请求关闭或取消 {count} 个角色' if p.get('force') else f'已向 {count} 个已跟踪窗口发送正常关闭请求')
        return count

    def _launch_result(self, key, phase, error, options):
        current = self._launch_status.get(key,{})
        expected = options.get('request_id')
        if current.get('request_id') != expected:
            return False
        if current.get('phase')=='cancelled' and phase!='cancelled':
            return False
        row = {'phase':phase,'error':error}
        if expected:
            row['request_id']=expected
        self._launch_status[key]=row
        return True

    def _title_later(self, key, options):
        for attempt in range(25):
            try:
                with self._lock:
                    current = self._launch_status.get(key,{})
                    if current.get('request_id')!=options.get('request_id') or current.get('phase')=='cancelled':
                        return
                    role = next(a for a in self._roles() if a['id']==key)
                    server = role.get('display_server') or role.get('server')
                    title = (role.get('display_name') or role.get('nickname') or role.get('name','阴阳师')) + (' · '+server if server else '')
                    window_layout.act(self._state(key), self._app.process_stamp, title=title)
                    if options.get('single'):
                        ids, rects, work, frame = self._layout({**options,'ids':options.get('layout_ids',options['ids'])})
                        window_layout.act(self._state(key), self._app.process_stamp, rectangle=rects[key])
                        if options.get('settings',{}).get('mode') in ('错落排列','反向错落'):
                            for member in ids:
                                try:window_layout.raise_tracked(self._state(member),self._app.process_stamp)
                                except (OSError,ValueError):pass
                    elif options.get('auto') and (role.get('confirmed') or self._has_display_name(role)):
                        self._arrange({**options,'ids':options.get('layout_ids',options['ids'])})
                    try:
                        self._activate_device(key, role)
                    except Exception:
                        self._close({'ids':[key],'force':True})
                        self._launch_status[key]={'phase':'failed','error':'设备实验初始化失败，已关闭该角色；可关闭实验设置后重试','request_id':options.get('request_id')}
                        return
                    self._launch_result(key,'ready','',options)
                    return
            except (OSError, ValueError, StopIteration):
                time.sleep(2)
        with self._lock:
            self._launch_result(key,'failed','游戏窗口未就绪或尺寸设置失败，请检查游戏窗口后重试定位',options)

    def _finish_close(self, p):
        import webview
        self._allow_close = True
        webview.windows[0].destroy()
        return True

    def _focus_window(self, state):
        """Activate on the native UI thread that received the user's click.

        pywebview runs bridge calls on worker threads. Windows may refuse a
        worker's SetForegroundWindow even while the launcher's form is active.
        Keep the PID/creation-time guard inside the dispatched operation.
        """
        result, failures = [], []
        def activate():
            try:
                result.append(window_layout.act(state, self._app.process_stamp, focus=True))
            except Exception as error:
                failures.append(error)
        try:
            import webview
        except ImportError:
            native = None
        else:
            views = getattr(webview, 'windows', [])
            native = getattr(views[0], 'native', None) if views else None
        if native is not None and hasattr(native, 'Invoke'):
            from System import Action
            native.Invoke(Action(activate))
        else:
            activate()
        if failures:
            raise failures[0]
        if not result:
            raise ValueError('窗口定位未完成，请重试')
        return result[0]

    def _reuse_running(self, key, options=None, *, focus=True):
        options = options or {}
        state = self._state(key)
        if focus:
            activation = self._focus_window(state)
            outcome = dict(activation) if isinstance(activation, dict) else {'focused': True}
        else:
            # A scheme launch reuses running games without activating them in
            # sequence. Verify their current PID, creation time and window owner
            # through the same guarded operation, without any mutation flags.
            window_layout.act(state, self._app.process_stamp)
            outcome = {'focused': False, 'reused': True}
        self._launch_status[key] = {'phase': 'ready', 'error': '',
                                   **({'request_id': options['request_id']} if options.get('request_id') else {})}
        return {**outcome, 'id': key, 'existing': True}

    def _start_member(self, p):
        key = self._ids([p.get('id')])[0]
        members = self._ids(p.get('ids', []))
        if key not in members:
            raise ValueError('此角色已不在当前方案中，请刷新后重试')
        if self._running(self._state(key)):
            return self._reuse_running(key, p)
        self._layout(p)  # Retain the member's original scheme slot.
        options = {**p, 'ids': [key], 'layout_ids': members, 'single': True}
        result = self._start(options)[0]
        if result.get('error'):
            raise ValueError(result['error'])
        return result

    def _single_start(self, p):
        key = self._ids([p.get('id')])[0]
        if self._running(self._state(key)):
            return self._reuse_running(key)
        options = {'ids': [key], 'single': True, 'profiles': {},
                   'settings': {'width': 960, 'height': 540, 'columns': 1, 'gap': 0,
                                'padding': 8, 'aspect': True, 'mode': '网格排列'}}
        result = self._start(options)[0]
        if result.get('error'):
            raise ValueError(result['error'])
        return result

    def _start(self, p):
        request_id = p.get('request_id')
        if request_id is not None and (not isinstance(request_id,str) or not 1<=len(request_id)<=80):
            raise ValueError('启动请求标识无效')
        ids = self._ids(p['ids'])
        if 'layout_ids' in p:
            layout_ids = self._ids(p['layout_ids'])
            if any(key not in layout_ids for key in ids):
                raise ValueError('启动角色不在方案排列列表内')
        if not ids:
            raise ValueError('请先勾选角色')
        reuse_focus = len(ids) == 1 and len(p.get('layout_ids', ids)) == 1
        roles = {a['id']: a for a in self._roles()}
        self._observe_role_activity({key:self._state(key) for key in ids})
        existing = [key for key in ids if self._running(self._state(key))]
        result = [self._reuse_running(key, p, focus=reuse_focus) for key in existing]
        ids = [key for key in ids if key not in existing]
        if not ids:
            return result
        self._launch_preflight({'ids': [key for key in p.get('layout_ids', ids) if not self._running(self._state(key))]})
        if len(ids) > 1 and any(not roles[i].get('confirmed') and not self._has_display_name(roles[i]) for i in ids):
            raise ValueError('请先填写角色名称后再批量启动')
        game, exe = self._app.find_game(self._config()['game'])
        for key in ids:
            role = roles[key]
            if role.get('imported') and role.get('cache_mode') != 'fresh-single-role':
                result.append({'id': key, 'needs_rebind': True})
                continue
            try:
                if self._running(self._state(key)):
                    result.append(self._reuse_running(key, p, focus=reuse_focus))
                    continue
                preferences = game_preferences.resolve(self._config(), key, p.get('game_preferences'))
                self._launch_status[key] = {'phase':'starting','error':'',**({'request_id':request_id} if request_id else {})}
                if role.get('proxy_id'):
                    provider = self._config().get('proxy_backend','builtin')
                    ticket = self._laoyu_start(key, role['proxy_id'], preferences) if provider=='laoyu' else self._proxy_trial_start({'role_id': key, 'proxy_id': role['proxy_id'], 'game_preferences':preferences})
                    threading.Thread(target=self._watch_proxy_start,
                                     args=(key, ticket, copy.deepcopy(p), provider), daemon=True).start()
                    result.append({'id': key, 'proxy': True, 'starting': True})
                    continue
                child, profile = self._app.launch(game, exe, key, preferences)
                self._observe_role_activity({key:self._state(key)})
                self._children.append(child)
                threading.Thread(target=self._title_later, args=(key, copy.deepcopy(p)), daemon=True).start()
                self._note(f'已启动 {role.get("display_name") or role.get("nickname") or role.get("name", "新角色")}，PID {child.pid}')
                result.append({'id': key, 'pid': child.pid, 'pending': not role.get('confirmed')})
            except (OSError, ValueError, RuntimeError) as error:
                self._launch_result(key,'failed',str(error),p)
                result.append({'id': key, 'error': str(error)})
        return result

    @staticmethod
    def _display_name(value):
        if not isinstance(value, str):
            raise ValueError('角色名称必须为文字')
        if len(value.strip()) > 60 or any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError('角色名称最多 60 字，不能包含换行或控制字符')
        return value.strip()

    @staticmethod
    def _display_server(value):
        if not isinstance(value, str):
            raise ValueError('区服名称必须为文字')
        if len(value.strip()) > 60 or any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError('区服名称最多 60 字，不能包含换行或控制字符')
        return value.strip()

    @staticmethod
    def _has_display_name(role):
        try:
            return bool(DesktopApi._display_name(role.get('display_name', '')))
        except ValueError:
            return False

    def _add(self, p):
        display_name = self._display_name(p.get('display_name', ''))
        display_server = self._display_server(p.get('display_server', ''))
        cfg = self._config()
        role = {'id': uuid.uuid4().hex, 'name': '新角色', 'confirmed': False, 'group': p.get('group') or '未分组'}
        if display_name:
            role['display_name'] = display_name
        if display_server:
            role['display_server'] = display_server
        cfg['pending'].append(role)
        self._save(cfg)
        result = self._start({'ids': [role['id']]})
        if result and result[0].get('error'):
            raise ValueError(result[0]['error'])
        return role

    def _read(self, p):
        key = self._ids([p['id']])[0]
        state = self._state(key)
        if not self._running(state):
            raise ValueError('请先启动此角色的游戏窗口')
        profile = self._app.account_folder(self._app.DATA / 'profiles', key)
        servers = self._app.read_json(ROOT / 'servers.json', {})['servers']
        identity = role_reader.read_identity(state['pid'], state['stamp'], self._app.process_stamp,
                                             profile / 'game/Documents/clientconfig', servers)
        return identity

    def _confirm(self, p):
        identity = self._read(p)
        if identity != p['identity']:
            raise ValueError('角色信息已变化，请重新核对')
        self._save(role_reader.confirm_role(self._config(), p['id'], identity))
        self._note(f'已保存角色：{identity["nickname"]} · {identity["server"]}')

    def _role_view(self, p):
        view = p.get('view')
        if view not in ('cards', 'list', 'table'):
            raise ValueError('不支持的角色视图')
        cfg = self._config()
        cfg.setdefault('ui_preferences', {})['role_view'] = view
        self._save(cfg)
        return view

    def _member_view(self, p):
        view = p.get('view')
        if view not in ('cards', 'list', 'table'):
            raise ValueError('不支持的角色视图')
        cfg = self._config()
        cfg.setdefault('ui_preferences', {})['member_view'] = view
        self._save(cfg)
        return view

    def _nav_visibility(self, p):
        allowed = ('blue', 'checklist', 'bounty', 'shop')
        hidden = p.get('hidden') if isinstance(p, dict) else None
        if not isinstance(hidden, list) or any(not isinstance(key, str) or key not in allowed for key in hidden):
            raise ValueError('请选择有效的侧栏功能入口')
        hidden = [key for key in allowed if key in hidden]
        cfg = self._config()
        if not isinstance(cfg.get('ui_preferences'), dict):
            cfg['ui_preferences'] = {}
        cfg['ui_preferences']['hidden_nav_items'] = hidden
        self._save(cfg)
        return hidden

    def _sidebar_collapsed(self, p):
        collapsed = p.get('collapsed') if isinstance(p, dict) else None
        if type(collapsed) is not bool:
            raise ValueError('请选择有效的侧栏显示方式')
        cfg = self._config()
        if not isinstance(cfg.get('ui_preferences'), dict):
            cfg['ui_preferences'] = {}
        cfg['ui_preferences']['sidebar_collapsed'] = collapsed
        self._save(cfg)
        return collapsed

    def _launch_preflight(self, p):
        ids = self._ids(p.get('ids', []))
        roles = {a['id']: a for a in self._roles()}
        for key in ids:
            if self._green_mode_enabled() and (roles[key].get('proxy_id') or (isinstance(roles[key].get('device_identity'), dict) and roles[key]['device_identity'].get('enabled') is True)):
                raise ValueError('此角色配置了代理或设备组件，绿玩模式不会启用；请在管理角色中关闭组件配置后启动')
            profile=device_identity.normalize(roles[key].get('device_identity'))
            if profile and profile['enabled']:
                if not roles[key].get('confirmed'):
                    raise ValueError('请先以关闭设备实验的方式完成角色登录确认')
                if not (ROOT/'hardware/IdentityView.dll').is_file():
                    raise ValueError('设备实验组件缺失，已阻止启动')
        proxied = [roles[key] for key in ids if roles[key].get('proxy_id')]
        backend = self._config().get('proxy_backend','builtin')
        if backend != 'laoyu' and len(proxied) > 1:
            raise ValueError('当前同时支持 1 个 TCP 代理角色；此方案包含多个代理角色，请先调整角色绑定或分别启动')
        trial = self._proxy_trial_status()
        if backend=='laoyu' and trial.get('active') and proxied:
            raise ValueError('内置代理仍在运行，请先关闭该角色再使用老鱼')
        if backend!='laoyu' and any(x.get('active') for x in self._laoyu_states().values()) and proxied:
            raise ValueError('老鱼代理角色仍在运行，请先关闭后再使用内置代理')
        if trial.get('active') and trial.get('role_id') in ids and not self._running(self._state(trial['role_id'])):
            raise ValueError('此角色的代理正在准备，请等待管理员授权和游戏窗口出现')
        for role in proxied:
            self._require_proxy_route(role)
            if backend!='laoyu' and trial.get('active') and trial.get('role_id') != role['id']:
                raise ValueError('已有另一个代理角色运行，请先关闭该角色；直连角色仍可启动')
        return {'ok': True, 'proxied': len(proxied), 'capacity': None if backend=='laoyu' else 1}

    def _watch_proxy_start(self, key, ticket, options, provider='builtin'):
        file = (self._root / 'data/laoyu-sessions' if provider=='laoyu' else ROOT / 'proxy-engine-experiment/tickets') / (ticket + '.json')
        deadline = time.monotonic() + 140
        while time.monotonic() < deadline:
            report = self._app.read_json(file, {})
            if report.get('phase') in ('running_tcp_trial','running_laoyu'):
                with self._lock:
                    self._observe_role_activity({key:self._state(key)})
                self._title_later(key, options)
                return
            trial = self._laoyu_states().get(key,{}) if provider=='laoyu' else self._proxy_trial_status()
            if report.get('phase')=='cancelled':
                with self._lock:
                    self._launch_result(key,'cancelled','',options)
                return
            if report.get('phase') in ('failed', 'broker_disconnected', 'game_exited') or not trial.get('active'):
                message = report.get('message') or '代理启动未完成或已取消；请检查管理员授权、代理连接后重试，未回退直连'
                with self._lock:
                    self._launch_result(key,'failed',message,options)
                    self._note(message)
                return
            time.sleep(.4)
        with self._lock:
            self._launch_result(key,'failed','代理启动等待超时，请先关闭该角色后重试',options)

    def _laoyu_states(self):
        requests = self._app.read_json(self._root / 'data/laoyu-requests.json', {})
        result = {}
        if not isinstance(requests,dict):
            return result
        for key, request in requests.items():
            ticket = request.get('ticket','')
            if len(ticket)!=32 or any(c not in '0123456789abcdef' for c in ticket):
                continue
            report = self._app.read_json(self._root / 'data/laoyu-sessions' / (ticket+'.json'), {})
            active = self._running(request)
            if not active and report.get('phase','starting') in ('starting','syncing_proxy','binding_proxy','running_laoyu'):
                report = {**report,'phase':'failed','message':'老鱼代理控制进程已结束，请检查角色窗口及老鱼状态后重试','error_type':'ControllerExited'}
            result[key] = {**report, 'active': active, 'role_id': key,
                           'ticket': ticket, 'provider': 'laoyu', 'phase': report.get('phase','starting')}
        return result

    def _proxy_routes(self):
        trial = self._proxy_trial_status()
        result = {trial['role_id']: {**trial,'provider':'builtin'}} if trial.get('role_id') else {}
        for key, route in self._laoyu_states().items():
            if route.get('active') or not result.get(key,{}).get('active'):
                result[key] = route
        return result

    def _proxy_backend(self, p):
        backend = p.get('backend')
        if backend not in ('builtin','laoyu'):
            raise ValueError('仅支持内置 TCP 或老鱼专业版')
        if any(x.get('active') for x in self._proxy_routes().values()):
            raise ValueError('请先关闭正在启动或运行的代理角色，再切换代理执行方式')
        port = int(p.get('port',22999))
        if not 1<=port<=65535:
            raise ValueError('老鱼 API 端口无效')
        cfg = self._config()
        cfg.update(proxy_backend=backend,laoyu_port=port)
        self._save(cfg)
        return backend

    def _laoyu_probe(self, p):
        client = laoyu_support.Client(p.get('port',22999))
        rows = client.lines()
        with self._lock:
            result = self._proxies.import_laoyu(rows, client.port)
        return {'ok':True, 'lines':len(rows), 'enabled':sum(not x.get('ban') for x in rows), **result}

    def _laoyu_sync(self, p):
        with self._lock:
            cfg = self._config()
            if cfg.get('proxy_backend')!='laoyu':
                raise ValueError('请先保存老鱼专业版为代理执行方式')
            spec = self._proxies.spec(p.get('id'))
            port = cfg.get('laoyu_port',22999)
        laoyu_support.Client(port).ensure_line(spec)
        return {'ok':True}

    def _laoyu_start(self, key, proxy_id, preferences=None):
        self._require_data_access()
        if self._proxy_routes().get(key,{}).get('active'):
            raise ValueError('该角色的代理正在启动或运行')
        ticket = uuid.uuid4().hex
        cfg = self._config()
        child = subprocess.Popen([sys.executable,str(ROOT/'laoyu_controller.py'),
                                  '--role',key,'--proxy',proxy_id,'--ticket',ticket,
                                  '--port',str(cfg.get('laoyu_port',22999)), '--game-prefs',json.dumps(preferences if preferences is not None else game_preferences.resolve(cfg,key))],
                                 cwd=str(ROOT),creationflags=subprocess.CREATE_NO_WINDOW)
        self._children.append(child)
        file = self._root/'data/laoyu-requests.json'
        requests = self._app.read_json(file,{})
        requests[key] = {'ticket':ticket,'pid':child.pid,'stamp':self._app.process_stamp(child.pid)}
        self._app.write_json(file,requests)
        self._note('已请求老鱼专业版代理启动，将在确认 PID 线路后运行游戏。')
        return ticket

    def _proxy_trial_status(self):
        request = self._app.read_json(self._root / 'data/proxy-trial-ui.json', {})
        ticket = request.get('ticket', '')
        if not ticket or len(ticket) != 32 or any(c not in '0123456789abcdef' for c in ticket):
            return {'active': False, 'phase': 'idle'}
        status = self._app.read_json(ROOT / 'proxy-engine-experiment/tickets' / (ticket + '.json'), {})
        active = self._running(request)
        return {**status, 'active': active, 'ticket': ticket, 'role_id': request.get('role_id'), 'proxy_id': request.get('proxy_id'),
                'phase': status.get('phase', 'starting' if active else 'not_started')}

    def _proxy_trial_start(self, p):
        self._require_data_access()
        if self._proxy_trial_status().get('active'):
            raise ValueError('已有代理角色启动或运行中，请先关闭该角色')
        ids = self._ids([p.get('role_id')])
        role = next(a for a in self._config()['accounts'] if a['id'] == ids[0])
        if not role.get('confirmed'):
            raise ValueError('请选择已确认的角色')
        if self._running(self._state(ids[0])):
            raise ValueError('请先退出该角色现有游戏窗口')
        proxy_id = str(p.get('proxy_id') or '')
        self._proxies.spec(proxy_id)
        engine = ROOT / 'proxy-engine-experiment'
        if not all((engine / name).is_file() for name in
                   ('game_tcp_trial.py', 'bin/YysProxyCore.dll', 'bin/WinDivert.dll', 'bin/WinDivert64.sys')):
            raise ValueError('TCP 代理组件不完整')
        ticket = uuid.uuid4().hex
        child = subprocess.Popen([sys.executable, str(engine / 'game_tcp_trial.py'),
                                  '--role', ids[0], '--proxy', proxy_id, '--ticket', ticket, '--game-prefs',json.dumps(game_preferences.resolve(self._config(),ids[0],p.get('game_preferences')))],
                                 cwd=str(ROOT), creationflags=subprocess.CREATE_NO_WINDOW)
        self._children.append(child)
        self._app.write_json(self._root / 'data/proxy-trial-ui.json',
                             {'ticket': ticket, 'role_id': ids[0], 'proxy_id': proxy_id, 'pid': child.pid,
                              'stamp': self._app.process_stamp(child.pid)})
        self._note('已请求 TCP 代理启动；管理员授权及转发保护就绪后才会运行游戏。')
        return ticket

    def _proxy_delete(self, p):
        key = p.get('id')
        if not any(x['id']==key for x in self._proxies.records()):
            raise ValueError('代理已不存在，请刷新后重试')
        bound = [a for a in self._roles() if a.get('proxy_id')==key]
        if bound:
            raise ValueError(f'此代理已绑定 {len(bound)} 个角色，请先解除绑定或改用其他代理')
        # The old standalone experiment entry can use an unbound proxy.
        trial = self._proxy_trial_status()
        if trial.get('active') and trial.get('proxy_id') in (None,key):
            raise ValueError('此代理正在使用，请结束对应角色后再删除记录')
        self._proxies.remove(key)
        self._note('已移除一条本地代理记录；老鱼原线路保持不变。')
        return True

    def _laoyu_restore(self, p):
        port = int(p.get('port',self._config().get('laoyu_port',22999)))
        if not 1<=port<=65535:
            raise ValueError('老鱼 API 端口无效')
        return self._proxies.restore_laoyu(port)

    def _proxy_save(self, p):
        old = next((x for x in self._proxies.records() if x['id']==p.get('id')),None)
        if old and old.get('laoyu_managed'):
            p = {'id':old['id'],'name':p.get('name',old['name']),'host':old['host'],
                 'port':old['port'],'enabled':old.get('enabled',True)}
        return self._proxies.save(p)

    def _proxy_dns_test(self, p):
        with self._lock:
            spec = self._proxies.spec(p.get('id'))
        started = time.monotonic()
        result = proxy_dns.probe(spec)
        result.update(latency_ms=round((time.monotonic()-started)*1000),
                      process_capture_verified=False, system_dns_verified=False)
        with self._lock:
            current = self._proxies.spec(p.get('id'))
            if any(current.get(k) != spec.get(k) for k in ('host','port','credentials')):
                raise ValueError('代理配置已变化，请重新检测')
        return result

    def _proxy_test(self, p):
        with self._lock:
            spec = self._proxies.spec(p.get('id'))
        result = proxy_support.diagnose(spec)
        with self._lock:
            current = self._proxies.spec(p.get('id'))
            if all(current.get(k) == spec.get(k) for k in ('host', 'port', 'credentials')):
                self._proxies.remember(spec['id'], result)
        return result

    def _validate_proxy_binding(self, ids, proxy_id):
        if proxy_id:
            self._proxies.spec(proxy_id)
        cfg_roles = {a['id']: a for a in self._roles()}
        routes = self._proxy_routes()
        for key in ids:
            trial = routes.get(key,{})
            if cfg_roles[key].get('proxy_id', '') != proxy_id and (self._running(self._state(key)) or self._device_session_alive(key) or (trial.get('active') and trial.get('role_id') == key)):
                raise ValueError('角色仍在运行，请退出后再修改代理绑定')

    def _clear_proxy_feedback(self, key):
        # Binding edits invalidate old workers and retire only inactive request pointers.
        # Keep session reports on disk; never touch credentials or game profiles.
        self._launch_status[key] = {'phase':'cancelled', 'error':'', 'request_id':uuid.uuid4().hex}
        file = self._root / 'data/laoyu-requests.json'
        requests = self._app.read_json(file, {})
        if key in requests and not self._running(requests[key]):
            requests.pop(key)
            self._app.write_json(file, requests)
        file = self._root / 'data/proxy-trial-ui.json'
        request = self._app.read_json(file, {})
        if request.get('role_id') == key and not self._running(request):
            self._app.write_json(file, {})

    def _proxy_bind(self, p):
        ids = self._ids(p.get('ids', []))
        if not ids:
            raise ValueError('请先选择角色')
        proxy_id = str(p.get('proxy_id') or '')
        self._validate_proxy_binding(ids, proxy_id)
        cfg = self._config()
        for role in cfg['accounts'] + cfg['pending']:
            if role['id'] in ids:
                if role.get('proxy_id', '') != proxy_id:
                    self._clear_proxy_feedback(role['id'])
                role['proxy_id'] = proxy_id
        self._save(cfg)
        return len(ids)

    def _require_proxy_route(self, role):
        if not role.get('proxy_id'):
            return
        self._proxies.spec(role['proxy_id'])
        if not role.get('confirmed'):
            raise ValueError('请先使用直连完成角色登录绑定，再启用代理')
        if self._config().get('proxy_backend')=='laoyu':
            if not (ROOT/'laoyu_controller.py').is_file():
                raise ValueError('老鱼启动组件不完整，未回退直连')
            return
        engine = ROOT / 'proxy-engine-experiment'
        if not all((engine / name).is_file() for name in
                   ('game_tcp_trial.py', 'bin/YysProxyCore.dll', 'bin/WinDivert.dll', 'bin/WinDivert64.sys')):
            raise ValueError('代理组件不完整，已阻止启动，未回退直连')

    def _role_meta(self, p):
        ids = self._ids(p.get('ids', []))
        if not ids:
            raise ValueError('请先选择角色')
        display_name = self._display_name(p['display_name']) if 'display_name' in p else None
        display_server = self._display_server(p['display_server']) if 'display_server' in p else None
        proxy_id = str(p.get('proxy_id') or '')
        if 'proxy_id' in p:
            self._validate_proxy_binding(ids, proxy_id)
        note = str(p.get('note', '')).strip()
        group = str(p.get('group', '')).strip() or '未分组'
        if len(note) > 200 or len(group) > 40:
            raise ValueError('备注最多 200 字，分组名称最多 40 字')
        prefs = game_preferences.overrides(p.get('game_preferences')) if 'game_preferences' in p else None
        device = device_identity.normalize(p.get('device_identity')) if 'device_identity' in p else None
        cfg = self._config()
        for role in cfg['accounts'] + cfg['pending']:
            if role['id'] in ids and 'device_identity' in p and role.get('device_identity') != device:
                if self._running(self._state(role['id'])) or self._device_session_alive(role['id']) or self._proxy_routes().get(role['id'],{}).get('active'):
                    raise ValueError('请先退出游戏及代理会话，再修改设备实验设置')
                if device and device['enabled'] and not role.get('confirmed'):
                    raise ValueError('请先完成角色登录确认，再开启设备实验')
        for role in cfg['accounts'] + cfg['pending']:
            if role['id'] in ids:
                role.update(note=note, group=group)
                if display_name is not None:
                    role['display_name'] = display_name
                if display_server is not None:
                    role['display_server'] = display_server
                if 'device_identity' in p:
                    role['device_identity'] = device
                if prefs is not None:
                    role['game_preferences'] = prefs
                if 'proxy_id' in p:
                    if role.get('proxy_id', '') != proxy_id:
                        self._clear_proxy_feedback(role['id'])
                    role['proxy_id'] = proxy_id
        if group != '未分组' and group not in cfg.setdefault('groups', []):
            cfg['groups'].append(group)
        self._save(cfg)

    def _remove_roles(self, p):
        ids = self._ids(p.get('ids', []))
        if not ids:
            raise ValueError('请先选择要删除的角色')
        # Validate the whole selection before making any change.
        routes = self._proxy_routes()
        if any(self._running(self._state(key)) or self._device_session_alive(key) or routes.get(key,{}).get('active') for key in ids):
            raise ValueError('所选角色仍有游戏在运行，请先正常退出后再删除')
        cfg = self._config()
        archive = cfg.setdefault('removed_roles', [])
        for collection in ('accounts', 'pending'):
            for role in cfg[collection]:
                if role['id'] in ids:
                    archive.append({'role': copy.deepcopy(role), 'collection': collection,
                                    'removed_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                                    'window': cfg.get('window_profiles', {}).get(role['id'])})
            cfg[collection] = [a for a in cfg[collection] if a['id'] not in ids]
        for plan in cfg.get('layout_plans', {}).values():
            plan['roles'] = [key for key in plan.get('roles', []) if key not in ids]
            plan['windows'] = {key: value for key, value in plan.get('windows', {}).items() if key not in ids}
        for field in ('window_profiles', 'last_window_positions'):
            cfg[field] = {key: value for key, value in cfg.get(field, {}).items() if key not in ids}
        self._save(cfg)
        self._note(f'已从列表删除 {len(ids)} 个角色，本地缓存保留，可从已移除列表恢复')
        return len(ids)

    def _removed_cleanup_record(self, key):
        cfg = self._config()
        records = [r for r in cfg.get('removed_roles', []) if r['role']['id'] == key]
        if len(records) != 1:
            raise ValueError('已移除记录已变化，请刷新后重试')
        if any(r['id'] == key for r in cfg['accounts'] + cfg['pending']):
            raise ValueError('角色已恢复到当前列表，不能删除')
        if self._running(self._state(key)) or self._device_session_alive(key) or self._proxy_routes().get(key, {}).get('active'):
            raise ValueError('该角色仍有游戏或代理会话在运行，请先关闭')
        return cfg, records[0]

    def _inspect_removed(self, p):
        key = p.get('id')
        self._removed_cleanup_record(key)
        base = self._app.DATA / 'profiles'
        plan = profile_cleanup.inspect(base, self._app.account_folder(base, key))
        now = time.monotonic()
        self._cleanup_plans = {token: row for token, row in self._cleanup_plans.items() if now-row['created'] < 300}
        if len(self._cleanup_plans) >= 32:
            self._cleanup_plans.pop(next(iter(self._cleanup_plans)))
        token = uuid.uuid4().hex
        self._cleanup_plans[token] = {'role_id':key, 'created':now, 'plan':plan}
        return {field:plan[field] for field in ('root','bytes','files','resource_links','hardlinked_files')} | {'token':token}

    def _delete_removed(self, p):
        if p.get('confirmed') is not True:
            raise ValueError('请先确认永久删除角色及其私有缓存')
        key = p.get('id')
        cfg, record = self._removed_cleanup_record(key)
        ticket = self._cleanup_plans.pop(p.get('cleanup_token'), None)
        if not ticket or ticket['role_id'] != key or time.monotonic()-ticket['created'] >= 300:
            raise ValueError('删除确认已失效，请重新统计缓存后确认')
        base = self._app.DATA / 'profiles'
        expected = self._app.account_folder(base, key).absolute()
        if Path(ticket['plan']['root']) != expected:
            raise ValueError('缓存路径不匹配，已停止')
        try:
            result = profile_cleanup.execute(base, ticket['plan'])
            cfg['removed_roles'] = [r for r in cfg['removed_roles'] if r is not record]
            self._save(cfg)
        except (OSError, ValueError) as error:
            raise ValueError('清理未完成，角色记录保留；缓存可能已部分清理。请关闭相关程序后重新统计：'+str(error)) from None
        self._launch_status.pop(key, None)
        self._note('已永久删除角色及其私有缓存；共享游戏资源与平安志来源保留。')
        return {'id':key, **result}

    def _restore_role(self, p):
        cfg = self._config()
        record = next((a for a in cfg.get('removed_roles', []) if a['role']['id'] == p.get('id')), None)
        if not record:
            raise ValueError('未找到已移除角色，请刷新后重试')
        role = record['role']
        active = cfg['accounts'] + cfg['pending']
        duplicate = any(a['id'] == role['id'] or
                        (role.get('short_id') and role.get('server_id') and
                         a.get('short_id') == role['short_id'] and a.get('server_id') == role['server_id']) or
                        (role.get('pinganzhi_source_id') and a.get('pinganzhi_source_id') == role['pinganzhi_source_id'] and
                         a.get('pinganzhi_source_root') == role.get('pinganzhi_source_root')) for a in active)
        if duplicate:
            raise ValueError('此角色已在当前列表中，请使用已有角色')
        cfg[record['collection']].append(role)
        if record.get('window'):
            cfg.setdefault('window_profiles', {})[role['id']] = record['window']
        cfg['removed_roles'] = [a for a in cfg['removed_roles'] if a is not record]
        self._save(cfg)
        self._note('已恢复角色：' + str(role.get('nickname') or role.get('name')))
        return role['id']

    def _scan_sync(self, p):
        root = Path(p.get('root') or self._config().get('pinganzhi_root') or pinganzhi_sync.default_root())
        sources = pinganzhi_sync.scan_accounts(root)
        self._sources = {a['meta']['id']: a for a in sources}
        return {'root': str(root), 'accounts': [{'id': a['meta']['id'], 'nickname': a['nickname'], 'server': a['server']}
                                              for a in sources]}

    def _replace_role(self, cfg, old, new):
        old_id = old['id'] if old else None
        if old:
            new['group'] = old.get('group') or '未分组'
            new['note'] = old.get('note', '')
            for field in ('display_name', 'display_server'):
                if field in old:
                    new[field] = old[field]
            new['proxy_id'] = old.get('proxy_id', '')
            new['game_preferences'] = copy.deepcopy(old.get('game_preferences',{}))
            new['device_identity'] = copy.deepcopy(old.get('device_identity'))
        cfg['accounts'] = [a for a in cfg['accounts'] if a['id'] != old_id]
        cfg['pending'] = [a for a in cfg['pending'] if a['id'] != old_id]
        cfg['accounts' if new.get('confirmed') else 'pending'].append(new)
        for plan in cfg.get('layout_plans', {}).values():
            plan['roles'] = [new['id'] if key == old_id else key for key in plan.get('roles', [])]
            plan['windows'] = {new['id'] if key == old_id else key: value for key, value in plan.get('windows', {}).items()}
        cfg['window_profiles'] = {new['id'] if key == old_id else key: value for key, value in cfg.get('window_profiles', {}).items()}

    def _sync(self, p):
        cfg = self._config()
        game, exe = self._app.find_game(cfg['game'])
        servers = self._app.read_json(ROOT / 'servers.json', {})['servers']
        results = []
        for key in dict.fromkeys(p['ids']):
            try:
                source = self._sources[key]
                pinganzhi_sync.safe_directory(source['directory'])
                meta_file = source['directory'] / 'account.json'
                if meta_file.is_symlink():
                    raise ValueError('账号资料不能是链接')
                source['meta'] = json.loads(meta_file.read_text(encoding='utf-8-sig'))
                if source['meta'].get('id') != key or source['meta'].get('recycled') or not source['meta'].get('ready'):
                    raise ValueError('来源账号已变化，请刷新列表')
                matches = [a for a in cfg['accounts']+cfg['pending'] if a.get('pinganzhi_source_id') == key
                           and (not a.get('pinganzhi_source_root') or
                                Path(a['pinganzhi_source_root']).resolve() == source['directory'].parent.resolve())]
                if len(matches) > 1:
                    raise ValueError('存在多个相同来源的角色，请先整理重复记录')
                old = matches[0] if matches else None
                if old and self._running(self._state(old['id'])):
                    raise ValueError('目标角色仍在运行，请先退出游戏再更新')
                if old:
                    pinganzhi_sync.ensure_source_idle(source['meta'])
                    folder = self._app.account_folder(self._app.DATA / 'profiles', old['id'])
                    try:
                        same = pinganzhi_sync.cache_digest(source['cache'], source['config_file']) == pinganzhi_sync.cache_digest(folder / 'AppData/Roaming/Netease/Mpay', folder / 'game/Documents/clientconfig')
                    except OSError:
                        same = False
                    if same:
                        results.append({'id':key,'role':old['id'],'skipped':True})
                        continue
                role, count = pinganzhi_sync.sync_account(self._app.prepare, self._app.DATA / 'profiles', game, source, servers)
                if old is None and role.get('short_id') and role.get('server_id'):
                    matches = [a for a in cfg['accounts']+cfg['pending'] if
                               a.get('short_id') == role['short_id'] and a.get('server_id') == role['server_id']]
                    if len(matches) > 1:
                        raise ValueError('角色身份对应多条记录，请先整理重复记录')
                    old = matches[0] if matches else None
                if old and self._running(self._state(old['id'])):
                    raise ValueError('目标角色仍在运行，请先退出游戏再更新')
                self._replace_role(cfg, old, role)
                cfg['pinganzhi_root'] = str(source['directory'].parent)
                self._save(cfg)
                self._note(f'已同步 {role["nickname"]} · {role["server"]}')
                results.append({'id': key, 'role': role['id']})
            except (OSError, ValueError, KeyError) as error:
                results.append({'id': key, 'error': str(error)})
        roots = {str(self._sources[r['id']]['directory'].parent) for r in results if not r.get('error')}
        for root in roots:
            try:
                pinganzhi_sync.merge_workspace(cfg, root, self._sources)
                self._save(cfg)
            except (OSError, ValueError, TypeError, KeyError) as error:
                results.append({'error':f'分组方案同步失败：{error}'})
        return results

    def _reset_legacy(self, p):
        import cache_import
        cfg = self._config()
        old = next(a for a in self._roles() if a['id'] == p['id'])
        if self._running(self._state(old['id'])):
            raise ValueError('请先正常退出旧游戏窗口')
        game, exe = self._app.find_game(cfg['game'])
        identity = {k: old[k] for k in ('nickname', 'server', 'server_id', 'short_id', 'server_known')}
        role = cache_import.fresh_role(self._app.prepare, self._app.DATA / 'profiles', game, identity,
                                      self._app.read_json(ROOT / 'servers.json', {})['servers'])
        self._replace_role(cfg, old, role)
        self._save(cfg)
        return role
