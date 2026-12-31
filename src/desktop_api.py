"""Vue desktop bridge. Existing profiles stay on disk; only explicit actions write."""
import copy
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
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
import launch_wait
import window_policy
import usage_metrics
import disk_cleanup
import config_recovery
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
import plugin_manager
from close_guard import UniformUiScale

ROOT = Path(__file__).resolve().parents[1]


class DesktopApi:
    def __init__(self, data_root=None):
        loader = importlib.machinery.SourceFileLoader('desktop_business', str(ROOT / 'launcher.pyw'))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        self._app = importlib.util.module_from_spec(spec)
        loader.exec_module(self._app)
        self._root = Path(data_root or ROOT)
        self._app.DATA = self._root / 'data'
        self._app.CONFIG = self._app.DATA / 'accounts.json'
        self._configuration = config_recovery.Store(self._app.CONFIG)
        self._tray = None
        self._lock = threading.RLock()
        self._logs = []
        self._sources = {}
        self._backed_up = False
        self._children = []
        self._group_frames=None
        self._window_inventory={}
        self._monitor = usage_metrics.Monitor()
        self._sample_lock = threading.Lock()
        self._sample_history = []
        self._sample_meta = {}
        self._meta_time = 0
        self._disk_scan = threading.Lock()
        self._disk_review = None
        self._role_activity=None
        self._observed_role_processes={}
        self._requested_exits = {}
        self._exit_notices = {}
        self._regular_children=[]
        self._regular_cancel=threading.Event()
        self._regular_status={'active':False,'done':0,'total':0,'results':[]}
        self._launch_status = {}
        self._window_policy = None
        self._policy_stopping = False
        self._policy_identities = {}
        self._policy_plans = {}
        self._cleanup_plans = {}
        self._device_sessions = {}
        self._device_checks = {}
        self._mail_reading = False
        self._bounty_reading = False
        self._bounty_store = None
        self._shop_reading = False
        self._shop_store = None
        self._plugins = None
        self._assistant_runtime = None
        self._plan_workers = {}
        self._plan_targets = {}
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
        cfg = self._configuration.load({'game': 'D:/Game/yys', 'accounts': [], 'pending': []})
        cfg.setdefault('pending', [])
        # Fail closed for new installations and older configurations.
        cfg['green_mode'] = cfg.get('green_mode') is not False
        return cfg

    def _green_mode_enabled(self):
        return self._config().get('green_mode') is not False

    def _require_data_access(self):
        if self._green_mode_enabled():
            raise ValueError('绿玩模式已关闭读取和注入功能，可在工具与设置的使用模式中切换')

    def _image_sharing(self, p):
        import image_sharing
        if p.get('name') not in image_sharing.NAMES or type(p.get('enabled')) is not bool:
            raise ValueError('图片共享选项无效')
        cfg = self._config()
        options = cfg.get('image_sharing')
        if not isinstance(options, dict):
            options = {}
        options[p['name']] = p['enabled']
        cfg['image_sharing'] = options
        self._save(cfg)
        return options

    def _set_green_mode(self, p):
        enabled = p.get('enabled')
        if type(enabled) is not bool:
            raise ValueError('绿玩模式开关必须为布尔值')
        cfg = self._config()
        if enabled and cfg['green_mode'] is False:
            if self._plans_busy():
                raise ValueError('请先停止日常和专项任务再切换使用模式')
            if self._device_checks:
                raise ValueError('请等待状态核验结束后再启用绿玩模式')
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
        self._configuration.save(cfg)
        self._backed_up = True

    def _assert_configuration_ready(self):
        status = self._configuration.status(include_backups=False)
        if status['needed']:
            raise ValueError('主配置需要恢复，请先在“配置与恢复”中选择可用备份')

    def _publish_tray(self, cfg, recovery):
        tray = self._tray
        if tray is None:
            return
        plans = cfg.get('layout_plans', {})
        names = list(dict.fromkeys(n for n in cfg.get('plan_order', []) if n in plans))
        names.extend(n for n in plans if n not in names)
        try:
            tray.update(plans=[{'name': name} for name in names],
                        available=not recovery['needed'] and not self._updating)
        except Exception as error:
            self._note('托盘方案暂未更新：' + str(error))

    def _check_configuration_restore_idle(self):
        if self._updating:
            raise ValueError('请先完成或取消软件更新，再恢复配置')
        if self._regular_status.get('active') or any(x.get('phase') in ('starting', 'queued', 'requesting') for x in self._launch_status.values()):
            raise ValueError('请先等启动操作结束，再恢复配置')
        job = getattr(self, '_data_read_job', None)
        if self._mail_reading or self._bounty_reading or self._shop_reading or getattr(self, '_read_entry_count', 0) or (job and job.get('state') == 'running'):
            raise ValueError('请等待读取结束，再恢复配置')
        if self._plans_busy():
            raise ValueError('请先停止一键日常及排队任务，再恢复配置')
        if self._plugins is not None and self._plugins.status().get('task', {}).get('active'):
            raise ValueError('请先停止日常助手任务，再恢复配置')
        if any(route.get('active') for route in self._proxy_routes().values()):
            raise ValueError('请先关闭代理会话，再恢复配置')
        base = self._app.DATA / 'profiles'
        uncertain = False
        if base.exists():
            if base.is_symlink() or base.is_junction():
                raise ValueError('角色目录是链接，无法安全确认运行状态，请先检查目录')
            for profile in base.iterdir():
                if profile.is_symlink() or profile.is_junction():
                    uncertain = True
                    continue
                if not profile.is_dir():
                    continue
                record = profile / 'running.json'
                if record.is_symlink() or record.is_junction():
                    uncertain = True
                    continue
                try:
                    state = self._app.read_json(record, {})
                    if not isinstance(state, dict):
                        uncertain = True
                        continue
                    if self._role_process_identity(state):
                        if self._app.process_stamp(state['pid']) == state['stamp']:
                            raise RuntimeError('请先关闭本工具启动的游戏窗口，再恢复配置')
                    elif state.get('pid'):
                        uncertain = True
                except (OSError, ValueError):
                    uncertain = True
        # A lost running.json is not evidence that its game has exited.
        # Enumerate process metadata even when every saved state looks empty.
        if role_reader.game_pids():
            raise ValueError('有角色状态无法确认，请先退出游戏后再恢复配置' if uncertain else '仍检测到游戏客户端进程，请先退出后再恢复配置')

    def configuration(self, action='status', payload=None):
        p = payload or {}
        try:
            with self._lock:
                if action == 'status':
                    return {'ok': True, 'data': self._configuration.status()}
                if action != 'restore' or p.get('confirm') is not True:
                    raise ValueError('请核对备份后确认恢复')
                self._check_configuration_restore_idle()
                result = self._configuration.restore(p.get('id'), p.get('revision'))
                self._sources = {}
                self._launch_status = {}
                preserved = result.get('preserved')
                self._note('主配置已恢复' + ('，原损坏文件保留为：' + preserved if preserved else '。'))
                cfg = self._config()
                status = self._configuration.status(include_backups=False)
                self._publish_tray(cfg, status)
                return {'ok': True, 'data': {**result, 'status': status}}
        except Exception as error:
            return {'ok': False, 'error': str(error)}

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

    def _expect_exit(self, state):
        identity = self._role_process_identity(state)
        if identity:
            now = time.monotonic()
            self._requested_exits = {k:v for k,v in self._requested_exits.items() if v > now}
            self._requested_exits[identity] = now + 30

    def _classify_exit(self, key, identity):
        if self._requested_exits.pop(identity, 0) > time.monotonic():
            return
        child = next((c for c in reversed(self._children) if c.pid == identity[0]), None)
        try:
            code = child.poll() if child else None
        except OSError:
            code = None
        if code == 0:
            return
        reason = '游戏异常退出' if isinstance(code, int) else '游戏窗口已退出，原因未确认'
        self._exit_notices[key] = (identity, reason)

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
                self._exit_notices.pop(key, None)
                self._observed_role_processes[key] = identity
            elif confirmed and previous == identity:
                self._observed_role_processes.pop(key, None)
                self._classify_exit(key, identity)
                self._role_activity[key] = {'pid': identity[0], 'stamp': identity[1],
                                            'last_closed_at': int(time.time())}
                changed = True
            saved = self._role_activity.get(key, {})
            closed_at = saved.get('last_closed_at') if confirmed and not running and self._role_process_identity(saved) == identity else None
            states[key] = {'running': running, 'pid': state.get('pid'),
                           'stamp': str(state['stamp']) if state.get('stamp') else None,
                           'last_closed_at': closed_at}
            notice = self._exit_notices.get(key)
            if closed_at and notice and notice[0] == identity:
                states[key]['exit_notice'] = notice[1]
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

    def _plugin_service(self):
        if getattr(self, '_plugins', None) is None:
            self._plugins = plugin_manager.PluginManager(self._root, catalog_root=ROOT / 'plugin_packages')
        return self._plugins

    def _plugin_summary(self):
        """导航只读摘要；插件损坏不能阻断角色列表或启动器首页。"""
        try:
            data = self._plugin_service().status(summary=True)
            return {'items': copy.deepcopy(data.get('items', [])),
                    'task': copy.deepcopy(data.get('task', {'active': False}))}
        except Exception as exc:
            return {'items': [], 'task': {'active': False}, 'error': str(exc)}

    def _assistant_service(self):
        from assistant_runtime import AssistantRuntime
        with self._lock:
            self._require_data_access()
            if self._assistant_runtime is None:
                self._assistant_runtime = AssistantRuntime(self)
                self._planner = self._assistant_runtime.daily
            return self._assistant_runtime

    def plugins(self, action='status', payload=None):
        if action == 'console':
            try:
                runtime = self._assistant_service()
                return dict(ok=True, data=runtime.request(payload or {}))
            except Exception as exc:
                return dict(ok=False, error=str(exc))
        return self._plugin_request(action, payload)

    def _plan_worker(self, rid):
        with self._lock:
            if rid not in self._plan_workers:
                self._plan_workers[rid] = plugin_manager.PluginManager(self._root, catalog_root=ROOT / 'plugin_packages')
            return self._plan_workers[rid]

    def _plans_busy(self):
        runtime = getattr(self, '_assistant_runtime', None)
        return (bool(runtime and runtime.active()) or any(w.status()['task']['active'] for w in list(getattr(self,'_plan_workers',{}).values()))
                or any(not s.get('finished') for s in list(getattr(getattr(self,'_planner',None),'sessions',{}).values())))

    def _start_login_task(self, rid, action, pid, stamp, binding):
        return self._plugin_request('start', {'role_id': rid, 'action': action}, (pid, stamp, binding))

    def _plugin_request(self, action, payload, expected=None):
        """可选组件独立安装；网页只提交角色ID和固定动作，不接受脚本或任意路径。"""
        try:
            if payload is not None and not isinstance(payload, dict):
                raise ValueError('插件参数不正确')
            p = payload or {}
            with self._lock:
                manager = self._plugin_service()
                if action in ('install','import_package','enable','disable'):
                    if self._plans_busy():
                        raise ValueError('请先停止日常和专项任务')
                    self._plan_workers.clear()
                    self._plan_targets.clear()
            plugin_id = p.get('id', 'daily_assistant')
            if action == 'status':
                data = manager.status(p.get('after', 0))
            elif action == 'workspace_ui':
                data = manager.workspace_ui()
            elif action == 'stop':
                data = manager.stop(plugin_id)
            elif self._updating:
                raise ValueError('正在更新启动器，请稍后管理插件')
            elif action == 'task_library':
                if p.get('op') == 'import':
                    import webview
                    window = webview.windows[0]
                    files = window.create_file_dialog(webview.FileDialog.OPEN,
                        file_types=('自定义任务 (*.yystask)',), allow_multiple=False)
                    if files:
                        info = manager.task_library('inspect', source=files[0])
                        prompt = (f"{info['name']}  v{info['version']}  作者 {info['author'] or '未填写'}\n"
                                  f"{info['nodes']} 个节点，{info['pages']} 个自定义页面\n"
                                  "运行时可能点击、拖拽或消耗资源。请仅导入可信来源。导入不会自动运行。")
                        if window.create_confirmation_dialog('导入自定义任务', prompt):
                            manager.task_library('install', source=files[0], digest=info['digest'])
                elif p.get('op') != 'list':
                    raise ValueError('不支持的任务库操作')
                data = manager.task_library('list')
            elif action == 'install':
                data = manager.install(plugin_id)
            elif action == 'import_package':
                if plugin_id != 'daily_assistant':
                    raise ValueError('不支持的插件标识')
                import webview
                files = webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,
                                                            file_types=('日常助手安装包 (*.zip)',), allow_multiple=False)
                if not files:
                    data = {**manager.status(), 'cancelled': True}
                else:
                    # The native file dialog can stay open while another window starts a task.
                    with self._lock:
                        if self._updating or self._plans_busy():
                            raise ValueError('请先结束更新、日常和专项任务')
                        self._plan_workers.clear()
                        self._plan_targets.clear()
                        data = manager.install(plugin_id, source=files[0])
            elif action == 'enable':
                data = manager.enable(plugin_id)
            elif action == 'disable':
                data = manager.disable(plugin_id)
            elif action == 'start':
                if p.get('action') in ('team_battle','team_battle_watch'):
                    raise ValueError('请从专项任务编排协战')
                if p.get('action') not in plugin_manager.ACTIONS or (p.get('action') == 'recover_home' and not expected):
                    raise ValueError('不支持的助手任务')
                key = p.get('role_id')
                self._ids([key])
                role = next(r for r in self._roles() if r['id'] == key)
                state = self._state(key)
                if expected and (not role.get('confirmed') or
                                 (state.get('pid'), state.get('stamp'),
                                  f"{role.get('server_id')}:{role.get('short_id')}") != expected):
                    raise ValueError('角色或窗口已变化，已取消自动执行')
                if not self._running(state):
                    raise ValueError('请先启动所选角色的游戏窗口')
                hwnd = window_layout.guarded_window(state, self._app.process_stamp)
                label = str(role.get('nickname') or role.get('name') or key)
                if role.get('server'):
                    label += ' · ' + str(role['server'])
                job = {'role_id': key, 'action': p.get('action'),
                       'target': {'hwnd': int(hwnd), 'pid': state['pid'], 'stamp': str(state['stamp']), 'label': label}}
                if job['action'] in ('realm_all', 'realm_4', 'realm_2', 'realm_9_refresh') and p.get('realm_random_opponent') is True:
                    job['realm_random_opponent'] = True
                if job['action'] == 'guild_raid' and p.get('guild_random_opponent') is True:
                    job['guild_random_opponent'] = True
                if job['action'] == 'six':
                    rounds = p.get('six_rounds', 1)
                    if type(rounds) is not int or not 1 <= rounds <= 100:
                        raise ValueError('六道轮数须为 1 到 100 的整数')
                    job['six_rounds'] = rounds
                    job['six_mark_mobs'] = p.get('six_mark_mobs') is True
                manual_ids = {key}
                tokens = {(state['pid'],state['stamp'])}
                if job['action']=='pact':
                    peer = p.get('member_id')
                    rounds = p.get('pact_rounds',1)
                    if expected or type(rounds) is not int or not 1<=rounds<=99:
                        raise ValueError('请手动选择组队契灵，场数为 1 到 99')
                    self._ids([peer])
                    mate = next(r for r in self._roles() if r['id']==peer)
                    other = self._state(peer)
                    if not self._running(other) or peer==key or other['pid']==state['pid']:
                        raise ValueError('需要两个不同的已运行游戏窗口')
                    peer_hwnd = window_layout.guarded_window(other,self._app.process_stamp)
                    manual_ids.add(peer)
                    tokens.add((other['pid'],other['stamp']))
                    job['member'] = {'hwnd':int(peer_hwnd),'pid':other['pid'],'stamp':str(other['stamp']),
                                     'label':str(mate.get('nickname') or mate.get('name') or peer)}
                    job['pact_rounds'] = rounds
                with self._lock:
                    token = (state['pid'],state['stamp'])
                    runtime = getattr(self, '_assistant_runtime', None)
                    if runtime and any(runtime.occupies(rid,self._state(rid)) for rid in manual_ids):
                        raise ValueError('该窗口正在执行专项任务')
                    for rid,worker in self._plan_workers.items():
                        if (rid in manual_ids or self._plan_targets.get(rid) in tokens) and worker.status()['task']['active']:
                            raise ValueError('该窗口正在执行一键日常')
                    if expected:
                        manual=manager.status()['task']
                        if manual['active'] and (manual.get('role_id')==key or getattr(self,'_manual_target',None)==token
                                                 or token in getattr(self,'_manual_tokens',set())):
                            raise ValueError('该窗口正在执行手动任务')
                        manager=self._plan_worker(key)
                        manager.plan_binding=expected[2]
                        self._plan_targets[key]=token
                    else:
                        if any(not s.get('finished') and (rid in manual_ids or tuple(s.get('token',())[:2]) in tokens)
                               for rid,s in list(getattr(getattr(self,'_planner',None),'sessions',{}).items())):
                            raise ValueError('该窗口正在执行一键日常')
                    data = manager.start(plugin_id, job)
                    if not expected:
                        self._manual_target=token
                        self._manual_tokens=tokens
            else:
                raise ValueError('不支持的插件操作')
            return {'ok': True, 'data': data}
        except Exception as error:
            return {'ok': False, 'error': str(error)}

    def _reap_children(self):
        # Keep live handles and collect exit codes only after exit classification.
        for children in (self._children, self._regular_children):
            live = []
            for child in children:
                try:
                    if child.poll() is not None:
                        continue
                except OSError:
                    pass
                live.append(child)
            children[:] = live

    def snapshot(self):
        with self._lock:
            cfg = self._config()
            recovery = self._configuration.status(include_backups=False)
            self._publish_tray(cfg, recovery)
            tracked = {a['id']: self._state(a['id']) for a in cfg['accounts'] + cfg['pending']}
            states = self._observe_role_activity(tracked)
            self._reap_children()
            self._update_window_policy(cfg, tracked)
            devices = self._device_summaries(tracked, cfg['accounts'] + cfg['pending'], states)
            routes = self._proxy_routes()
            bound = {a['id'] for a in cfg['accounts']+cfg['pending'] if a.get('proxy_id')}
            for key, route in routes.items():
                if key in bound and not route.get('active') and not states.get(key,{}).get('running'):
                    if route.get('phase')=='failed':
                        self._launch_status[key]={**self._launch_status.get(key,{}),'phase':'failed','error':route.get('message') or '代理组件异常，角色已关闭，请检查代理后重试'}
                    elif route.get('phase')=='cancelled':
                        self._launch_status[key]={**self._launch_status.get(key,{}),'phase':'cancelled','error':''}
            return {'config': cfg, 'configuration': recovery, 'ui_scale': self._ui_scale.status, 'states': states, 'devices': devices, 'screens': window_layout.screens(), 'logs': list(self._logs), 'plugins': self._plugin_summary(),
                    'proxies': self._proxies.public(), 'proxy_engine': {'ready': True, 'backend': cfg.get('proxy_backend','builtin'), 'laoyu_port': cfg.get('laoyu_port',22999), 'laoyu_hidden': self._proxies.hidden_laoyu(cfg.get('laoyu_port',22999)), 'mode': 'tcp', 'capacity': None if cfg.get('proxy_backend')=='laoyu' else 1, 'message': '由老鱼专业版执行代理，线路和进程绑定在启动前确认' if cfg.get('proxy_backend')=='laoyu' else '内置 TCP 代理：同时支持 1 个代理角色，DNS 接管未启用', 'trial': self._proxy_trial_status(), 'routes': routes}, 'launches': copy.deepcopy(self._launch_status), 'updates': self._updates.status(), 'version': 'v'+self._updates.brand['version'], 'source_root': str(pinganzhi_sync.default_root())}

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
        if self._plans_busy():
            raise ValueError('请先结束助手任务，再更新启动器')
        if getattr(self, '_plugins', None) is not None and self._plugins.status()['task']['active']:
            raise ValueError('请先停止日常助手任务，再更新启动器')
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
                self._assert_configuration_ready()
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
                states = {r['id']:{'pid':r['pid'], 'stamp':int(r['stamp'])} for r in rows}
                frame, errors, before = self._measure_layout(states, action == 'apply')
                opts={k:settings[k] for k in ('columns','width','height','gap','padding','new_row','aspect','auto_columns')}
                shrunk=False
                try:rects=window_groups.plan_blocks(groups,target['work'],frame=frame,**opts)
                except window_groups.LayoutSpaceError:
                    rects=window_groups.plan_blocks(groups,target['work'],frame=frame,shrink=True,**opts);shrunk=True
                if action=='preview':return {'ok':True,'data':{'rects':rects,'shrink':shrunk,'count':len(rows),'screen':target['id'],'windows':self._ordered_windows(rows)}}
                if shrunk and p.get('allow_shrink') is not True:raise window_groups.LayoutSpaceError('窗口空间不足，请先确认缩小后整理，或切换屏幕')
                ordered=[r for _,members in groups for r in members]
                self._window_inventory={r['id']:r for r in rows}
                targets = [r for r in ordered if r['id'] not in errors]
                results = []
                if targets:
                    moved=self.running_windows('place',{'windows':targets,'rects':rects})
                    if not moved['ok']:raise ValueError(moved['error'])
                    results=moved['data']['results']
                results.extend({'id':k,'ok':False,'error':v} for k,v in errors.items())
                self._note('已按方案顺序整理 '+str(sum(r['ok'] for r in results))+' 个窗口')
                return {'ok':True,'data':{'results':results,'shrink':shrunk,'before':before}}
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

    def _check_recycle_idle(self):
        if (self._updating or self._regular_status.get('active') or self._plans_busy()
                or any(r.get('phase') in ('starting','queued','requesting') for r in self._launch_status.values())
                or role_reader.game_pids()):
            raise ValueError('请先退出游戏，并等待启动任务或更新结束')

    def disk_cleanup(self, action, key, confirm=False):
        if not self._disk_scan.acquire(blocking=False):
            return {'ok': False, 'error': '请等待当前磁盘操作完成'}
        try:
            if action not in ('locate','recycle','recycle_batch') or (action != 'locate' and confirm is not True):
                raise ValueError('请先确认要回收的文件')
            with self._lock:
                self._assert_configuration_ready()
                review = self._disk_review
                if review is None:
                    raise ValueError('请先统计磁盘空间')
                cfg = self._config()
                if action == 'recycle_batch':
                    # The UI submits bounded chunks to allow cancellation and progress.
                    if (not isinstance(key, list) or not 1 <= len(key) <= 20
                            or any(not isinstance(k,str) or k not in review.entries for k in key)
                            or len(set(key)) != len(key) or time.monotonic() > review.expires):
                        raise ValueError('所选文件无效或已过期，请重新统计')
                    self._check_recycle_idle()
                    results = []
                    stopped = ''
                    for k in key:
                        try:
                            path = review.check(k, self._app, cfg, usage_metrics._installed_version)
                        except (OSError,ValueError) as exc:
                            results.append(dict(key=k,status='skipped',error=str(exc)))
                            continue
                        try:
                            self._check_recycle_idle()
                        except (OSError,ValueError) as exc:
                            stopped = str(exc)
                            break
                        try:
                            disk_cleanup.recycle(path)
                        except (OSError,RuntimeError) as exc:
                            results.append(dict(key=k,status='failed',error=str(exc)))
                        else:
                            review.entries.pop(k)
                            results.append(dict(key=k,status='done'))
                    return {'ok':True,'results':results,'stopped':stopped}
                path = review.check(key, self._app, cfg, usage_metrics._installed_version)
                if action == 'locate':
                    disk_cleanup.locate(path)
                else:
                    self._check_recycle_idle()
                    disk_cleanup.recycle(path)
                    review.entries.pop(key)
            return {'ok': True}
        except Exception as error:
            return {'ok': False, 'error': str(error)}
        finally:
            self._disk_scan.release()

    def _performance_sample(self, detail, since):
        # All WebViews share one process counter baseline. Do not sample twice
        # when the status strip and the monitor request the same interval.
        with self._sample_lock:
            now = time.monotonic_ns() // 1000000
            history = self._sample_history
            if not history or now - history[-1]['time'] >= 1450:
                windows = window_layout.running_game_windows(role_reader.game_pids(), self._app.process_stamp)
                rows = self._monitor.sample(windows)
                self._sample_windows = windows
                self._sample_rows = rows
                history[:] = [point for point in history if now - point['time'] <= 60000]
                history.append({'time':now, 'values':{row['id']:[row['cpu'],row['memory']] for row in rows}})
            if not detail:
                return {'rows':self._sample_rows}
            if now-self._meta_time >= 15000 or self._sample_meta.keys() != history[-1]['values'].keys():
                with self._lock:
                    info = self._switcher_rows(self._sample_windows)
                self._sample_meta = {row['id']:row for row in info}
                self._meta_time = now
            return {'rows':[{**row, **self._sample_meta.get(row['id'], {})} for row in self._sample_rows],
                    'history':[point for point in history if point['time'] > since]}

    def usage_metrics(self, action, since=0):
        try:
            if action in ('windows','monitor'):
                data = self._performance_sample(action=='monitor', since)
            elif action == 'disk':
                if not self._disk_scan.acquire(blocking=False):
                    raise ValueError('已有磁盘统计正在进行，请稍后再试')
                try:
                    with self._lock:
                        self._assert_configuration_ready()
                        cfg = self._config()
                    self._disk_review = None
                    review = disk_cleanup.Review(self._app, cfg)
                    data = usage_metrics.disk_report(self._app, cfg, review)
                    data['cleanup'] = sorted(review.rows, key=lambda r: -r['size'])
                    data['review_ms'] = max(0, int((review.expires - time.monotonic()) * 1000))
                    self._disk_review = review
                finally:
                    self._disk_scan.release()
            else:
                raise ValueError('不支持的统计类型')
            return {'ok': True, 'data': data}
        except Exception as error:
            return {'ok': False, 'error': str(error)}

    def _switcher_rows(self, rows):
        if not rows:
            return []
        cfg = self._config()
        roles = cfg['accounts'] + cfg['pending']
        states = {role['id']: self._state(role['id']) for role in roles}
        by_process = {self._role_process_identity(states[r['id']]): (i, r)
                      for i, r in enumerate(roles)}
        plans = window_groups.group_rows(rows, cfg.get('layout_plans', {}),
                                         cfg.get('plan_order', []), states)
        groups = list(dict.fromkeys(['未分组', *cfg.get('groups', [])]))
        result = []
        for name, members in plans:
            for row in members:
                pid, stamp = row['pid'], int(row['stamp'])
                index, role = by_process.get((pid, stamp), (len(roles), {}))
                group = role.get('group') or '未分组'
                if group not in groups:
                    groups.append(group)
                result.append(dict(id=row['id'], plan=name, group=group,
                    groupIndex=groups.index(group), roleIndex=index,
                    label=role.get('display_name') or role.get('nickname') or role.get('name') or row['title'] or str(pid),
                    server=role.get('display_server') or role.get('server') or '', pid=pid,
                    started=stamp // 10000 - 11644473600000))
        return result

    def running_windows(self, action='list', payload=None):
        p=payload or {}
        try:
            with self._lock:
                if self._updating:raise ValueError('正在安装更新，请稍后再试')
                # Reuse the verified inventory while dragging; act() still checks the
                # process creation stamp immediately before every native move.
                selected=p.get('windows',[])
                cache=self._window_inventory
                if action in ('place','switch_focus','restore','minimize','request_close') and isinstance(selected,list) and selected and all(isinstance(w,dict) and w.get('id') in cache for w in selected):
                    rows=list(cache.values())
                else:
                    rows=window_layout.running_game_windows(role_reader.game_pids(),self._app.process_stamp)
                    self._window_inventory={row['id']:row for row in rows}
                if action=='switcher':return {'ok':True,'data':self._switcher_rows(rows)}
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
                            if window_layout.terminate_tracked(states[key]):
                                self._expect_exit(states[key])
                                for role_id, tracked_state in tracked.items():
                                    if self._role_process_identity(tracked_state) == self._role_process_identity(states[key]):
                                        self._launch_status[role_id] = {**self._launch_status.get(role_id, {}), 'phase':'cancelled','error':''}
                            results.append({'id':key,'ok':True})
                        except Exception as error:results.append({'id':key,'ok':False,'error':str(error)})
                    self._observe_role_activity(tracked)
                    return {'ok':True,'data':{'results':results}}
                if action=='place':
                    rects=p.get('rects',{})
                    for key in ids:
                        r=rects.get(key)
                        if not isinstance(r,list) or len(r)!=4 or any(type(v) is not int for v in r) or not 160<=r[2]<=16384 or not 90<=r[3]<=16384:raise ValueError('窗口位置或尺寸无效')
                        if not any(r[0]>=m['work'][0] and r[1]>=m['work'][1] and r[0]+r[2]<=m['work'][0]+m['work'][2] and r[1]+r[3]<=m['work'][1]+m['work'][3] for m in screens):raise ValueError('窗口超出屏幕工作区，请调整位置')
                    _, errors = self._batch_place(states, rects, p.get('stack') is True)
                    results = [{'id':k, 'ok':False, 'error':errors[k]} if k in errors
                               else {'id':k, 'ok':True} for k in ids]
                    return {'ok':True,'data':{'results':results}}
                if action in ('minimize', 'restore', 'request_close'):
                    if len(ids)!=1:raise ValueError('请只选择一个窗口')
                    state=states[ids[0]]
                    stamp=self._app.process_stamp
                    if action=='restore':
                        window_layout.restore_tracked(state, stamp)
                    else:
                        window_layout.control_tracked(state, stamp, action)
                    return {'ok':True,'data':{}}
                if action=='switch_focus':
                    if len(ids)!=1:raise ValueError('请只选择一个窗口')
                    state=states[ids[0]]
                    try:
                        self._focus_window(state)
                    except window_layout.ForegroundDenied:
                        window_layout.raise_tracked(state, self._app.process_stamp)
                        return {'ok':True,'data':{'focused':False}}
                    return {'ok':True,'data':{'focused':True}}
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
                frame, errors, before = self._measure_layout(states, action == 'apply')
                profiles=p.get('profiles',{}) if opts['mode']=='自定义坐标' else {}
                rects=window_layout.profile_rectangles(ids,screen['work'],profiles,frame=frame,**opts)
                if action=='preview':return {'ok':True,'data':{'work':screen['work'],'rects':rects,'frame':frame}}
                targets = {k:states[k] for k in ids if k not in errors}
                _, failures = self._batch_place(targets, rects, opts['mode'] in ('错落排列','反向错落'))
                errors.update(failures)
                results = [{'id':k, 'ok':False, 'error':errors[k]} if k in errors
                           else {'id':k, 'ok':True} for k in ids]
                return {'ok':True,'data':{'results':results,'before':before}}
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
        return self._checklist_request(action, payload)

    def role_plans(self, action='load', payload=None):
        try:
            service = self._assistant_service()
            with service.lock:
                if service.closed.is_set():
                    raise ValueError('启动器正在退出')
                result = service.daily.request('load' if action == 'tick' else action, payload or {})
                if result.get('active'):
                    service.ensure()
                return {'ok': True, 'data': result}
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}

    def _checklist_request(self, action, payload, expected=None):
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
                        if expected and self._mail_bound_role(doc,row['pid'],int(row['stamp'])) != expected:
                            raise ValueError('当前登录角色与计划不符，等待重新核对')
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
                        accepted=store.save(doc)
                        result={'title':row['title'],'count':len(doc.get('observations',{})),'missing':len(task_checklist.SUPPORTED)-len(doc.get('observations',{})),'warning':doc.get('_support_refresh_warning','')}
                        if expected:
                            result['observations']={k:doc['observations'][k] for k in accepted}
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

    def export_role_log(self, payload):
        if isinstance(payload, dict) and payload.get('kind') == 'zip':
            from role_plans import write_error_bundle
            rid = payload.get('role')
            if payload.get('special'):
                result = self.plugins('console', {'op':'logs','run':rid})
                if result['ok']:
                    result['data'] = {'logs':result['data']}
            else:
                result = self.role_plans('detail', {'role': rid})
            if not result['ok']:
                return result
            logs = result['data']['logs']
            if not logs:
                return {'ok': False, 'error': '暂无对应任务日志'}
            def write(target):
                return write_error_bundle(self._root, target, rid, logs)
            return self._save_export(dict(payload, content=''), ('zip',), write)
        return self._save_export(payload, ('txt',))

    def blue_export(self, payload):
        return self._save_export(payload, ('json', 'csv', 'png'))

    def _save_export(self, payload, formats, writer=None):
        try:
            import base64
            import webview
            kind = payload.get('kind')
            if kind not in formats:
                raise ValueError('导出格式无效')
            content = payload.get('content')
            if not isinstance(content, str) or len(content) > 24 * 1024 * 1024:
                raise ValueError('导出内容过大')
            raw = base64.b64decode(content, validate=True) if kind == 'png' else content.encode('utf-8-sig' if kind in ('csv', 'txt') else 'utf-8')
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
            if writer:
                if target.suffix.lower() != '.zip':
                    raise ValueError('请将错误包保存为 .zip 文件')
                return {'ok': True, 'data': dict(cancelled=False, **writer(target))}
            target.write_bytes(raw)
            return {'ok': True, 'data': {'cancelled': False}}
        except Exception as error:
            return {'ok': False, 'error': str(error)}

    def choose_folder(self):
        import webview
        result = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)
        return result[0] if result else None

    def command(self, action, payload=None):
        operations = {'image_sharing': self._image_sharing, 'green_mode': self._set_green_mode, 'game': self._game, 'device_profile': self._device_profile, 'device_check': self._device_check, 'detect_game': self._detect_game, 'delete_removed': self._delete_removed, 'inspect_removed': self._inspect_removed, 'game_preferences': self._game_preferences, 'group': self._group, 'save_plan': self._save_plan,
                      'delete_plan': self._delete_plan, 'copy_plan': self._copy_plan, 'window': self._window, 'preview': self._preview,
                      'arrange': self._arrange, 'restore': self._restore, 'close': self._close,
                      'start': self._start, 'add': self._add, 'read': self._read, 'confirm': self._confirm,
                      'scan_sync': self._scan_sync, 'sync': self._sync, 'reset_legacy': self._reset_legacy, 'role_meta': self._role_meta,
                      'remove_roles': self._remove_roles, 'restore_role': self._restore_role, 'single_start': self._single_start, 'plan_order': self._plan_order, 'finish_close': self._finish_close, 'role_view': self._role_view, 'close_plan': self._close_plan, 'start_member': self._start_member, 'member_view': self._member_view, 'nav_visibility': self._nav_visibility, 'sidebar_collapsed': self._sidebar_collapsed, 'appearance': self._appearance, 'proxy_save': self._proxy_save, 'proxy_delete': self._proxy_delete, 'laoyu_restore': self._laoyu_restore, 'proxy_test': self._proxy_test, 'proxy_bind': self._proxy_bind, 'proxy_trial_start': self._proxy_trial_start, 'proxy_backend': self._proxy_backend, 'laoyu_probe': self._laoyu_probe, 'laoyu_sync': self._laoyu_sync, 'proxy_dns_test': self._proxy_dns_test, 'launch_preflight': self._launch_preflight}
        try:
            if self._updating:
                raise ValueError('正在准备更新，请完成或取消更新后再操作。')
            if action not in operations:
                raise ValueError('不支持的操作')
            if action == 'finish_close':
                # The scheduler takes the assistant lock before the desktop lock.
                self._stop_assistant()
            if action == 'device_check':
                # The handler validates mode and reserves its session under the lock.
                return {'ok': True, 'data': self._device_check(payload or {})}
            with self._lock:
                if action != 'finish_close':
                    self._assert_configuration_ready()
                if action in ('read', 'confirm', 'device_profile') or action.startswith(('proxy_', 'laoyu_')):
                    self._require_data_access()
                return {'ok': True, 'data': operations[action](payload or {})}
        except Exception as error:
            return {'ok': False, 'error': str(error)}

    def _device_session_alive(self, key):
        session = self._device_sessions.get(key)
        return session is not None and not session.process_ended()

    def _device_summaries(self, tracked, roles, states):
        for key, session in list(self._device_sessions.items()):
            if self._device_checks.get(key) is not session and session.process_ended():
                session.release_handles()
                self._device_sessions.pop(key, None)
        summaries = {}
        for role in roles:
            key = role['id']
            profile = role.get('device_identity')
            state = tracked.get(key,{})
            session = self._device_sessions.get(key)
            phase = 'off'
            if isinstance(profile,dict) and profile.get('enabled') is True:
                if session and session.pid==state.get('pid') and session.stamp==state.get('stamp'):
                    phase = 'loaded'
                elif states[key]['running']:
                    phase = 'unverified'
                else:
                    phase = 'configured'
            summaries[key] = {'phase':phase,'pid':state.get('pid'),'stamp':str(state.get('stamp') or '')}
        return summaries

    def _device_check(self, p):
        with self._lock:
            self._assert_configuration_ready()
            self._require_data_access()
            if p.get('id') in self._device_checks:
                raise ValueError('该角色正在核验，请稍后再试')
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
            self._device_checks[key] = session
        try:
            # On demand only, outside the main UI/config lock; no polling thread injection.
            status = session.read_status()
        except (OSError,ValueError):
            return {'phase':'check_failed','pid':state.get('pid'),'stamp':str(state.get('stamp') or ''),'error':'当前窗口状态核验失败，不能确认组件仍在启用。'}
        finally:
            with self._lock:
                self._device_checks.pop(key, None)
                if self._device_sessions.get(key) is not session:
                    session.release_handles()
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
            self._device_sessions.pop(key, None)
            if self._device_checks.get(key) is not old:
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

    def _layout(self, p, *, frame_states=None):
        ids = self._ids(p.get('ids', []))
        settings = dict(p.get('settings') or {})
        profiles = p['profiles'] if 'profiles' in p else self._config().get('window_profiles', {})
        screens = window_layout.screens()
        screen = window_layout.resolve_screen(screens, p.get('screen'), p.get('screen_hardware_id', ''))
        if not screen:
            raise ValueError('没有可用显示器')
        frame = (0, 0)
        samples = frame_states if frame_states is not None else (self._state(k) for k in ids)
        for state in samples:
            try:
                frame = window_layout.border(state, self._app.process_stamp)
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
            'windows': {key: value for key, value in p.get('profiles', {}).items() if key in p['ids']}, 'screen_device': p.get('screen'), 'screen_hardware_id': p.get('screen_hardware_id') or '', 'auto': bool(p.get('auto')), 'launch_delay': self._launch_delay(p.get('launch_delay', 0)), 'game_preferences':game_preferences.overrides(p.get('game_preferences'))}
        if 'smart_limits' in p:
            limits = p['smart_limits']
            if not isinstance(limits, dict):
                raise ValueError('智能启动参数无效')
            cpu, memory, parallel = limits.get('cpu'), limits.get('memory'), limits.get('parallel')
            if (type(cpu) is not int or not 1 <= cpu <= 100 or type(memory) not in (int,float)
                    or not 0 <= memory <= 256 or type(parallel) is not int or not 0 <= parallel <= 100):
                raise ValueError('CPU 上限需为 1～100%，预留内存为 0～256 GiB，同时加载为 0～100 个')
            saved['smart_limits'] = dict(cpu=cpu, memory=memory, parallel=parallel)
        if 'window_policy' in p:
            saved['window_policy'] = self._plan_policy(p['window_policy'])
        if 'smart_launch' in p:
            saved['smart_launch'] = p['smart_launch'] is True
        if old_name and old_name != name:
            cfg['layout_plans'] = {name if key == old_name else key: saved if key == old_name else value
                                   for key, value in plans.items()}
            cfg['plan_order'] = list(dict.fromkeys(name if key == old_name else key
                for key in cfg.get('plan_order', list(plans)) if key in plans))
        else:
            plans[name] = saved
        self._save(cfg)
        for key, (identity, owner, policy) in list(getattr(self, '_policy_plans', {}).items()):
            if owner == (old_name or name):
                if key in saved['roles']:
                    self._policy_plans[key] = identity, name, saved.get('window_policy', policy)
                else:
                    self._policy_plans.pop(key)
        if getattr(self, '_policy_plans', None) or getattr(self, '_window_policy', None):
            self._update_window_policy(cfg)
        self._note(f'已保存排列方案：{name}')
        return name

    @staticmethod
    def _normalize_window_policy(value):
        if value is None:
            value = {}
        allowed = ('background_saving', 'lock_position', 'lock_size')
        if not isinstance(value, dict) or any(type(value.get(k, False)) is not bool for k in allowed):
            raise ValueError('运行窗口设置必须为布尔开关')
        return {k: value.get(k, False) for k in allowed}

    def _plan_policy(self, value):
        normalized = self._normalize_window_policy(value)
        return {k:v for k,v in normalized.items() if k in (value or {})}

    def _bind_plan_policy(self, key, state, options):
        identity = self._role_process_identity(state)
        if identity and 'policy_plan' in options:
            self._policy_plans[key] = (identity, options['policy_plan'],
                                       self._plan_policy(options.get('window_policy')))

    def _update_window_policy(self, cfg=None, tracked=None):
        if self._policy_stopping:
            return
        cfg = self._config() if cfg is None else cfg
        roles = cfg['accounts'] + cfg.get('pending', [])
        tracked = tracked if tracked is not None else {r['id']: self._state(r['id']) for r in roles}
        rows, identities = [], {}
        for role in roles:
            state = tracked.get(role['id'], {})
            identity = self._role_process_identity(state)
            if identity:
                identities.setdefault(identity, []).append(role['id'])
            try:
                options = self._normalize_window_policy(role.get('window_policy'))
                binding = self._policy_plans.get(role['id'])
                if binding and binding[0] == identity:
                    options.update(binding[2])
                elif binding:
                    self._policy_plans.pop(role['id'], None)
            except ValueError:
                continue
            if identity and any(options.values()):
                rows.append({'id': role['id'], 'state': dict(state), **options})
        self._policy_identities = identities
        if rows and self._window_policy is None:
            self._window_policy = window_policy.Controller(self._app.process_stamp,
                on_error=lambda *error: self._note('运行窗口设置：' + str(error[-1])))
        if self._window_policy is not None:
            self._window_policy.update(rows)

    def close_window_policy(self):
        self._policy_stopping = True
        controller = self._window_policy
        if controller is not None:
            controller.close()
            self._window_policy = None

    def _place_window(self, state, rectangle, *, on_move=None):
        controller = self._window_policy
        ids = self._policy_identities.get(self._role_process_identity(state), [])
        if controller is None or not ids:
            return window_layout.act(state, self._app.process_stamp, rectangle=rectangle, on_move=on_move)
        with controller.suspend_geometry(ids):
            result = window_layout.act(state, self._app.process_stamp, rectangle=rectangle, on_move=on_move)
            for key in ids:
                controller.set_geometry(key, result, expected_state=state)
            return result

    def _copy_plan(self, p):
        cfg = self._config()
        plans = cfg.setdefault('layout_plans', {})
        name, new_name = p.get('name'), p.get('new_name')
        if not isinstance(name, str) or name not in plans:
            raise ValueError('原方案已不存在，请刷新后重试')
        if not isinstance(new_name, str) or not new_name.strip() or len(new_name.strip()) > 60 or any(ord(c) < 32 for c in new_name):
            raise ValueError('方案名称需为 1 至 60 个字，不能包含控制字符')
        new_name = new_name.strip()
        if new_name in plans:
            raise ValueError('已有同名方案，请使用其他名称')
        plans[new_name] = copy.deepcopy(plans[name])
        order = list(dict.fromkeys(n for n in cfg.get('plan_order', []) if n in plans))
        order.extend(n for n in plans if n not in order and n != new_name)
        order.insert(order.index(name) + 1, new_name)
        cfg['plan_order'] = order
        self._save(cfg)
        self._note('已复制方案：' + name + ' → ' + new_name)
        return new_name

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
        for key, binding in list(self._policy_plans.items()):
            if binding[1] == p['name']:
                self._policy_plans.pop(key)
        self._update_window_policy(cfg)

    def _window(self, p):
        self._layout(p)
        cfg = self._config()
        known = {a['id'] for a in self._roles()}
        profiles = {key: {k: int(v) for k, v in value.items() if k in ('x', 'y', 'width', 'height')}
                    for key, value in p.get('profiles', {}).items() if key in known}
        cfg['window_profiles'] = profiles
        self._save(cfg)

    @staticmethod
    def _window_jobs(states, operation):
        # Workers only access native window APIs. The caller owns the desktop
        # lock, policy updates, configuration writes and ordered stacking.
        def run(key):
            try:
                return operation(key, states[key]), None
            except (OSError, ValueError, TimeoutError) as error:
                return None, str(error)
        if len(states) < 2:
            return {key: run(key) for key in states}
        with ThreadPoolExecutor(max_workers=min(8, len(states)), thread_name_prefix='arrange') as pool:
            return dict(zip(states, pool.map(run, states)))

    def _batch_place(self, states, rects, stack):
        stamp = self._app.process_stamp
        bindings = {k:self._policy_identities.get(self._role_process_identity(s), [])
                    for k, s in states.items()}
        controller = self._window_policy if any(bindings.values()) else None
        moved, errors = {}, {}
        # Gate automatic corrections once. An empty id list prevents a failed
        # move from discarding its previous geometry on context exit.
        with controller.suspend_geometry([]) if controller else nullcontext():
            jobs = self._window_jobs(states, lambda k, s: window_layout.act(s, stamp, rectangle=rects[k]))
            for key, (actual, error) in jobs.items():
                if error is not None:
                    errors[key] = error
                    continue
                state = states[key]
                moved[key] = actual
                if controller:
                    for role in bindings[key]:
                        controller.set_geometry(role, actual, expected_state=state)
        if stack:
            for key in moved:
                try:
                    window_layout.raise_tracked(states[key], stamp)
                except (OSError, ValueError) as error:
                    errors[key] = '位置已调整，层叠顺序未确认：' + str(error)
        return moved, errors

    def _measure_layout(self, states, apply):
        ready, errors = self._restore_for_layout(states) if apply else (states, {})
        before = {}
        frame = (0, 0)
        for key, state in ready.items():
            try:
                # Use the same verified normal rectangle for frame and undo.
                sample = window_layout.border(state, self._app.process_stamp,
                    capture=lambda rect: before.update({key: rect}) if apply else None)
                frame = (max(frame[0], sample[0]), max(frame[1], sample[1]))
            except (OSError, ValueError) as error:
                if apply:
                    errors[key] = str(error)
        return frame, errors, before

    def _restore_for_layout(self, states):
        restored = self._window_jobs(states, lambda k, s: window_layout.restore_tracked(
            s, self._app.process_stamp, normalize=True, timeout=1.2))
        errors = {k: err for k, (_, err) in restored.items() if err is not None}
        # Prefer an already normal window for frame measurement. A recently
        # restored window may still have transitional compositor margins.
        ready = {k:states[k] for k in sorted(states, key=lambda k: bool(restored[k][0]))
                 if k not in errors}
        return ready, errors

    def _arrange(self, p, *, only=None):
        states, seen = {}, set()
        for key in self._ids(p.get('ids', [])):
            if only is not None and key not in only:
                continue
            state = self._state(key)
            identity = self._role_process_identity(state)
            if identity and self._running(state):
                if identity in seen:
                    raise ValueError('多个角色关联了同一个游戏进程，请刷新运行状态后重试')
                seen.add(identity)
                states[key] = state
        if not states:
            raise ValueError('所选角色没有可确认的运行中游戏进程，请检查角色运行状态')
        samples, errors = self._restore_for_layout(states)
        # Frame sampling order never changes role slots or stacking order.
        ids, rects, _, _ = self._layout(p, frame_states=samples.values())
        ready = {k: states[k] for k in ids if k in states and k not in errors}
        stack = p.get('settings', {}).get('mode') in ('错落排列','反向错落')
        moved, failures = self._batch_place(ready, rects, stack)
        errors.update(failures)
        cfg = self._config()
        names = {r['id']:r.get('name') or r['id'] for r in cfg.get('accounts', [])}
        issues = [f'{names.get(k, k)}：{v}' for k, v in errors.items()]
        if issues:
            self._note('排列异常：' + '；'.join(issues))
        if not moved:
            raise ValueError(issues[0] if issues else '没有可排列的游戏窗口')
        cfg.setdefault('last_window_positions', {}).update(moved)
        self._save(cfg)
        self._note(f'已排列 {len(moved)} 个游戏窗口')
        if p.get('details') is True:
            return {'count':len(moved), 'skipped':len(ids)-len(states), 'issues':issues}
        return len(moved)

    def _restore(self, p):
        count = 0
        for key, rect in self._config().get('last_window_positions', {}).items():
            if key not in {a['id'] for a in self._roles()}:
                continue
            try:
                self._place_window(self._state(key), rect)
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
                        self._expect_exit(self._state(key))
                        self._launch_status[key]={**self._launch_status.get(key,{}),'phase':'cancelled','error':''}
                    if not self._running(self._state(key)):
                        count += 1
                        continue
                if p.get('force'):
                    closing = self._state(key)
                    if window_layout.terminate_tracked(closing):
                        self._expect_exit(closing)
                        count += 1
                        self._launch_status[key]={**self._launch_status.get(key,{}),'phase':'cancelled','error':''}
                else:
                    closing = self._state(key)
                    window_layout.act(closing, self._app.process_stamp, close=True)
                    self._expect_exit(closing)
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
        row = {**current, 'phase':phase,'error':error, 'stage':phase}
        if phase == 'failed' and options.get('smart_launch') is True:
            immediate = error.startswith('游戏启动后立即退出')
            row.update(retryable=immediate or error.startswith('游戏进程已退出'),
                       immediate_exit=immediate, retried=bool(options.get('retry_of')))
        if expected:
            row['request_id']=expected
        self._launch_status[key]=row
        return True

    def _title_later(self, key, options):
        with self._lock:
            initial_state = self._state(key)
            identity = self._role_process_identity(initial_state)
        began = time.monotonic()
        deadline = began + launch_wait.HARD_LIMIT
        move_sent = False

        def mark_move_sent():
            # A successful asynchronous SetWindowPos is the handoff point.
            # Later verification/stacking failures must not replay this move.
            nonlocal move_sent
            move_sent = True

        attempts, previous_cpu, last_error, last_stage, last_log = 0, None, '', '', -10.0
        while time.monotonic() < deadline:
            with self._lock:
                current = self._launch_status.get(key,{})
                if current.get('request_id') != options.get('request_id') or current.get('phase') == 'cancelled':
                    return
                role = next((a for a in self._roles() if a['id'] == key), None)
                if role is None:
                    return
                role = copy.deepcopy(role)
                state = self._state(key)
                if identity is None or self._role_process_identity(state) != identity:
                    return
            elapsed = time.monotonic() - began
            cpu, progressing = None, False
            try:
                sample = launch_wait.process_sample(state)
                if not sample['alive']:
                    raise ValueError('游戏进程已退出，请检查客户端后重试')
                cpu = sample.get('cpu_seconds')
                progressing = cpu is not None and previous_cpu is not None and cpu > previous_cpu
                previous_cpu = cpu
            except OSError:
                # Missing CPU telemetry is not evidence that a live process is stuck.
                if not self._running(state):
                    with self._lock:
                        self._launch_result(key, 'failed', '游戏进程已退出或无法确认，请检查后重试', options)
                    return
            except ValueError as error:
                with self._lock:
                    self._launch_result(key, 'failed', str(error), options)
                return
            stage = 'waiting_window'
            attempts += 1
            try:
                window_layout.guarded_window(state, self._app.process_stamp)
                stage = 'configuring_window'
                server = role.get('display_server') or role.get('server')
                title = (role.get('display_name') or role.get('nickname') or role.get('name','阴阳师')) + (' · '+server if server else '')
                window_layout.act(state, self._app.process_stamp, title=title)
                should_place = options.get('single') or (options.get('auto') and
                    (role.get('confirmed') or self._has_display_name(role)))
                if should_place and not move_sent:
                    with self._lock:
                        current = self._launch_status.get(key, {})
                        if (current.get('request_id') != options.get('request_id')
                                or current.get('phase') == 'cancelled'
                                or self._role_process_identity(self._state(key)) != identity):
                            return
                        # Compute all slots, but only move this launch's window.
                        _, rects, _, _ = self._layout({**options,'ids':options.get('layout_ids',options['ids'])})
                    try:
                        self._place_window(state, rects[key], on_move=mark_move_sent)
                        move_sent = True
                        if options.get('settings',{}).get('mode') in ('错落排列','反向错落'):
                            window_layout.raise_tracked(state, self._app.process_stamp)
                    except (OSError, ValueError, TimeoutError) as error:
                        if not move_sent:
                            raise
                        # Require a live tracked window before reporting ready.
                        window_layout.guarded_window(state, self._app.process_stamp)
                        self._note(f'启动后自动排列：{title} · {error}，未重复移动')
                with self._lock:
                    current = self._launch_status.get(key,{})
                    if current.get('request_id') != options.get('request_id') or current.get('phase') == 'cancelled':
                        return
                    if self._role_process_identity(self._state(key)) != identity:
                        return
                    try:
                        self._activate_device(key, role)
                    except Exception:
                        self._close({'ids':[key],'force':True})
                        self._launch_result(key,'failed','设备实验初始化失败，已关闭该角色；可关闭实验设置后重试',options)
                        return
                    self._launch_status[key].update(elapsed=round(time.monotonic()-began,1), cpu_seconds=cpu, attempts=attempts)
                    self._launch_result(key,'ready','',options)
                    self._bind_plan_policy(key, state, options)
                    self._update_window_policy()
                    self._note('窗口已就绪：' + title + ' · ' + str(round(time.monotonic()-began,1)) + 's' + ((' · CPU ' + str(round(cpu,2)) + 's') if cpu is not None else ''))
                return
            except (OSError, ValueError, TimeoutError) as error:
                last_error = str(error)
            with self._lock:
                current = self._launch_status.get(key,{})
                if current.get('request_id') != options.get('request_id') or current.get('phase') == 'cancelled':
                    return
                elapsed = time.monotonic() - began
                current.update(stage=stage, elapsed=round(elapsed,1), cpu_seconds=cpu, attempts=attempts, last_error=last_error)
                if stage != last_stage or elapsed - last_log >= 10:
                    self._note('启动等待：' + key + ' · ' + ('等待窗口' if stage == 'waiting_window' else '设置窗口') + ' · ' + str(round(elapsed,1)) + 's' + ((' · CPU ' + str(round(cpu,2)) + 's') if cpu is not None else '') + ' · ' + last_error)
                    last_stage, last_log = stage, elapsed
            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(min(remaining, launch_wait.interval(elapsed, progressing, stage == 'configuring_window')))
        with self._lock:
            self._launch_result(key,'failed','等待游戏窗口或配置超时（120s）：' + last_error,options)

    def _stop_assistant(self):
        runtime = getattr(self, '_assistant_runtime', None)
        if runtime is not None:
            runtime.shutdown()

    def _finish_close(self, p):
        import webview
        for worker in getattr(self,'_plan_workers',{}).values():
            worker.stop('daily_assistant')
        if getattr(self, '_plugins', None) is not None:
            self._plugins.stop('daily_assistant')
        self.close_window_policy()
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
            # A minimized role must be visible again before layout measurements.
            # Restore it without activating it, retaining batch focus behavior.
            window_layout.restore_tracked(state, self._app.process_stamp)
            window_layout.act(state, self._app.process_stamp)
            outcome = {'focused': False, 'reused': True}
        self._launch_status[key] = {'phase': 'ready', 'error': '',
                                   **({'request_id': options['request_id']} if options.get('request_id') else {})}
        if 'policy_plan' in options:
            self._bind_plan_policy(key, state, options)
            self._update_window_policy()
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
                   **({'request_id':p['request_id']} if p.get('request_id') else {}),
                   'settings': {'width': 960, 'height': 540, 'columns': 1, 'gap': 0,
                                'padding': 8, 'aspect': True, 'mode': '网格排列'}}
        result = self._start(options)[0]
        if result.get('error'):
            raise ValueError(result['error'])
        return result

    def _retryable_launch(self, key, token):
        row = self._launch_status.get(key, {})
        if (not token or row.get('request_id') != token or row.get('phase') != 'failed'
                or not row.get('retryable') or row.get('retried')):
            return False
        role = next((r for r in self._roles() if r['id'] == key), None)
        if not role or role.get('proxy_id') or (device_identity.normalize(role.get('device_identity')) or {}).get('enabled'):
            return False
        state = self._app.read_json(self._app.account_folder(self._app.DATA/'profiles', key)/'running.json', {})
        if not isinstance(state, dict):
            return False
        if not state:
            return row.get('immediate_exit') is True
        identity = self._role_process_identity(state)
        return bool(identity and self._app.process_stamp(identity[0]) is None)

    def launch_probe(self, key, mode='status', token=None):
        try:
            with self._lock:
                self._assert_configuration_ready()
                if self._updating:
                    raise ValueError('正在安装更新')
                key = self._ids([key])[0]
                if mode == 'status':
                    return {'ok': True, 'data': dict(self._launch_status.get(key, {}))}
                if mode == 'retry':
                    return {'ok': True, 'data': {'allowed': self._retryable_launch(key, token)}}
                if mode != 'load':
                    raise ValueError('无效的队列操作')
                identity = self._role_process_identity(self._state(key))
                if identity:
                    try:
                        stamp = self._app.saved_game_stamp(identity[0])
                    except OSError as error:
                        # A role-specific failure must not abort the entire smart queue.
                        return {'ok': True, 'data': {'process_error': str(error)}}
                    if stamp == identity[1]:
                        return {'ok': True, 'data': {'running': True}}
            return {'ok': True, 'data': launch_wait.system_load()}
        except Exception as error:
            return {'ok': False, 'error': str(error)}


    def _start(self, p):
        request_id = p.get('request_id')
        if request_id is not None and (not isinstance(request_id,str) or not 1<=len(request_id)<=80):
            raise ValueError('启动请求标识无效')
        if 'arrange_reused' in p and type(p['arrange_reused']) is not bool:
            raise ValueError('自动排列参数无效')
        ids = self._ids(p['ids'])
        if 'retry_of' in p and (len(ids) != 1 or not self._retryable_launch(ids[0], p['retry_of'])):
            raise ValueError('原启动状态已变化，已跳过自动重试')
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
        arranged_reused = False
        if existing and p.get('auto') and p.get('arrange_reused', True):
            # A reused-only scheme has no new-window callback to arrange it.
            # Keep every member's original slot when only some are running.
            self._arrange({**p, 'ids': p.get('layout_ids', ids)})
            arranged_reused = True
        ids = [key for key in ids if key not in existing]
        if not ids:
            return result
        if request_id is None:
            request_id = 'local-' + uuid.uuid4().hex
            p = {**p, 'request_id': request_id}
        members = p.get('layout_ids', ids)
        pending = [key for key in members if not self._running(self._state(key))]
        self._launch_preflight({'ids': pending})
        # The first queue item can be a new process. Later reused members
        # have no startup callback, so capture them before launching anything.
        reused = set(members).difference(pending, ids) if (
            not arranged_reused and p.get('auto') and p.get('arrange_reused', True)) else set()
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
                    if not arranged_reused and p.get('auto') and p.get('arrange_reused', True):
                        self._arrange({**p, 'ids': p.get('layout_ids', p['ids'])})
                        arranged_reused = True
                    continue
                launch_config = self._config()
                preferences = game_preferences.resolve(launch_config, key, p.get('game_preferences'))
                self._launch_status[key] = {'phase':'starting','error':'',**({'request_id':request_id} if request_id else {})}
                if role.get('proxy_id'):
                    provider = self._config().get('proxy_backend','builtin')
                    ticket = self._laoyu_start(key, role['proxy_id'], preferences) if provider=='laoyu' else self._proxy_trial_start({'role_id': key, 'proxy_id': role['proxy_id'], 'game_preferences':preferences})
                    threading.Thread(target=self._watch_proxy_start,
                                     args=(key, ticket, copy.deepcopy(p), provider), daemon=True).start()
                    result.append({'id': key, 'proxy': True, 'starting': True})
                    continue
                child, profile = self._app.launch(game, exe, key, preferences)
                options = launch_config.get('image_sharing')
                if isinstance(options, dict):
                    for name, label in [('announce','公告图片'),('face_big','大表情'),('headicon','头像'),('face_package','表情包')]:
                        if options.get(name) is True and not (profile / 'game' / 'Documents' / name).is_junction():
                            self._note(f'{role.get("display_name") or role.get("nickname") or role.get("name","新角色")}：{label}存在冲突或无法共享，保留原缓存')
                self._observe_role_activity({key:self._state(key)})
                self._children.append(child)
                threading.Thread(target=self._title_later, args=(key, copy.deepcopy(p)), daemon=True).start()
                self._note(f'已启动 {role.get("display_name") or role.get("nickname") or role.get("name", "新角色")}，PID {child.pid}')
                result.append({'id': key, 'pid': child.pid, 'pending': not role.get('confirmed')})
            except (OSError, ValueError, RuntimeError) as error:
                self._launch_result(key,'failed',str(error),p)
                result.append({'id': key, 'error': str(error)})
        if reused and not arranged_reused:
            try:
                self._arrange({**p, 'ids': members}, only=reused)
            except (OSError, ValueError) as error:
                self._note('复用窗口自动排列未完成：' + str(error))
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
        allowed = ('blue', 'checklist', 'bounty', 'shop', 'switcher', 'monitor', 'disk', 'assistant')
        hidden = p.get('hidden') if isinstance(p, dict) else None
        if not isinstance(hidden, list) or any(not isinstance(key, str) or key not in allowed for key in hidden):
            raise ValueError('请选择有效的小工具入口')
        hidden = [key for key in allowed if key in hidden]
        cfg = self._config()
        if not isinstance(cfg.get('ui_preferences'), dict):
            cfg['ui_preferences'] = {}
        cfg['ui_preferences']['hidden_nav_items'] = hidden
        self._save(cfg)
        return hidden

    def _appearance(self, p):
        skin, top = p.get('skin'), p.get('top_nav')
        if skin not in ('dawn', 'paper', 'bamboo', 'mist', 'ink') or type(top) is not bool:
            raise ValueError('无效的外观设置')
        cfg = self._config()
        cfg.setdefault('ui_preferences', {}).update(skin=skin, top_nav=top)
        self._save(cfg)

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
        child = subprocess.Popen([sys.executable,str(ROOT/'src/laoyu_controller.py'),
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
            if not (ROOT/'src/laoyu_controller.py').is_file():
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
        policy = self._normalize_window_policy(p['window_policy']) if 'window_policy' in p else None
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
                if policy is not None:
                    role['window_policy'] = policy
                if 'proxy_id' in p:
                    if role.get('proxy_id', '') != proxy_id:
                        self._clear_proxy_feedback(role['id'])
                    role['proxy_id'] = proxy_id
        if group != '未分组' and group not in cfg.setdefault('groups', []):
            cfg['groups'].append(group)
        self._save(cfg)
        if policy is not None:
            self._update_window_policy(cfg)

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
            if 'window_policy' in old:
                new['window_policy'] = copy.deepcopy(old['window_policy'])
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
