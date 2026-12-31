"""Launcher-owned daily and special queues. No plugin imports in the launcher process."""
import json
from collections import deque
import re
import sqlite3
import subprocess
import threading
import time
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from uuid import uuid4

import plugin_manager
import role_reader
import window_layout
from role_plans import RolePlans

PLUGIN = 'daily_assistant'
ACTIONS = {'realm_all', 'realm_4', 'realm_2', 'realm_9_refresh', 'guild_raid', 'six', 'pact',
           'team_battle', 'team_battle_watch', 'custom_workflow', 'custom_parameters'}
LIVE = {'queued', 'starting', 'running', 'stopping'}


def now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')


def options(task, pair):
    action = task['action']
    if action not in ACTIONS or (action == 'pact') != pair:
        raise ValueError('成员人数与任务类型不匹配')
    result = dict(action=action)
    if action in ('custom_workflow', 'custom_parameters'):
        if not isinstance(task.get('digest'), str) or not re.fullmatch('[0-9a-f]{64}', task['digest']):
            raise ValueError('自定义任务编号无效')
        result['digest'] = task['digest']
        if action == 'custom_parameters':
            values = task.get('parameters')
            if (not isinstance(values, dict) or not 1 <= len(values) <= 48
                    or any(not re.fullmatch('[a-z][a-z0-9_]{0,63}\\.[a-z_]{1,24}', k)
                           or type(v) not in (bool, int, float, str) or len(str(v)) > 48 for k, v in values.items())
                    or len(json.dumps(values, allow_nan=False)) > 12000):
                raise ValueError('任务参数格式有误，请重新编排')
            result.update(action='custom_workflow', parameters=deepcopy(values))
        elif 'parameters' in task:
            raise ValueError('请选择支持自定义参数的任务')
    if action in ('realm_all', 'realm_4', 'realm_2', 'realm_9_refresh') and task.get('realm_random_opponent') is True:
        result['realm_random_opponent'] = True
    if action == 'guild_raid' and task.get('guild_random_opponent') is True:
        result['guild_random_opponent'] = True
    if action in ('six', 'pact'):
        n = task.get('rounds', 1)
        if type(n) is not int or not 1 <= n <= (99 if pair else 100):
            raise ValueError('挑战次数无效')
        result[action + '_rounds'] = n
        if not pair:
            result['six_mark_mobs'] = task.get('mark') is True
    if action == 'team_battle':
        floor = task.get('floor', 1)
        kind = task.get('kind', 'fire')
        if kind not in ('fire', 'wind', 'water', 'thunder') or type(floor) is not int or not 1 <= floor <= 10:
            raise ValueError('觉醒副本或层数无效')
        result.update(awakening=kind, team_floor=floor, team_assist=task.get('assist') is True)
    return result


class AssistantRuntime:
    def __init__(self, api):
        self.api = api
        self.daily = RolePlans(api)
        self.lock = threading.RLock()
        self.closed = threading.Event()
        self.thread = None
        self.preview_lock = threading.Lock()
        self.jobs = {}
        self.workers = {}
        self.path = api._root / 'data' / 'plugin-data' / PLUGIN / 'console.sqlite3'
        self.workspace = dict(rows=[], templates=[], boards=[])
        self.revision = 0
        self.loaded = False

    def db(self):
        self.api._plugin_service()._inside(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.path, isolation_level=None)

    def load(self):
        if self.loaded:
            return
        with closing(self.db()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS workspace(id INTEGER PRIMARY KEY, revision INTEGER, content TEXT);
                CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, stamp TEXT, entry TEXT);
            """)
            row = db.execute('SELECT revision,content FROM workspace WHERE id=1').fetchone()
            if row:
                self.revision, self.workspace = row[0], json.loads(row[1])
            for raw, in db.execute('SELECT entry FROM events WHERE stamp>=? ORDER BY id DESC', (now()[:10],)):
                entry = json.loads(raw)
                if entry['id'] in self.jobs:
                    continue
                if entry['state'] in LIVE:
                    entry.update(state='stopped', message='上次执行中断，请核对窗口后手动重试')
                self.jobs[entry['id']] = entry
        self.loaded = True

    def save(self, payload):
        if payload.get('revision') != self.revision:
            raise ValueError('配置已变化，请刷新后重试')
        data = payload['workspace']
        raw = json.dumps(data, ensure_ascii=False, allow_nan=False)
        if len(raw) > 4000000 or not all(isinstance(data.get(k), list) for k in self.workspace):
            raise ValueError('控制台配置无效')
        seen, rows = set(), {}
        for row in data['rows']:
            key = row['id']
            if not re.fullmatch('[a-zA-Z0-9_-]{1,64}', key) or key in rows:
                raise ValueError('成员编号无效')
            rows[key] = row
            members = row['members']
            if len(members) not in (1, 2) or not isinstance(row['tasks'], list):
                raise ValueError('请选择角色或队伍')
            for member in members:
                identity = member['key']
                if not isinstance(identity, str) or not identity or identity in seen:
                    raise ValueError('窗口或角色已添加')
                seen.add(identity)
            for task in row['tasks']:
                options(task, len(members) == 2)
        changed = {r['id'] for r in self.workspace['rows'] if rows.get(r['id']) != r}
        if any(self.jobs.get(k, {}).get('state') in LIVE for k in changed):
            raise ValueError('请先停止正在运行或排队的成员')
        with closing(self.db()) as db:
            db.execute('INSERT OR REPLACE INTO workspace VALUES(1,?,?)', (self.revision+1, raw))
        self.workspace = deepcopy(data)
        self.revision += 1
        for k in changed:
            self.jobs.pop(k, None)

    def event(self, job, state, text):
        job.update(state=state, message=str(text)[:500], time=now())
        entry = self.public(job)
        try:
            with closing(self.db()) as db:
                db.execute('INSERT INTO events(stamp,entry) VALUES(?,?)', (entry['time'], json.dumps(entry)))
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.api._note('专项记录写入失败：'+str(exc))

    @staticmethod
    def public(job):
        return {k:v for k,v in job.items() if k in ('settled','id','run','time','name','state','message','index','action','day','signature')}

    def inventory(self):
        api = self.api
        roles = {r['id']:api._state(r['id']) for r in api._roles()}
        tracked = {(s.get('pid'), str(s.get('stamp'))):k for k,s in roles.items()}
        rows = window_layout.running_game_windows(role_reader.game_pids(), api._app.process_stamp)
        result = {}
        for r in rows:
            hwnd = window_layout.window_for(r['pid'])
            if not hwnd:
                continue
            role = tracked.get((r['pid'], str(r['stamp'])))
            key = 'role:'+role if role else 'window:'+r['id']+':'+str(hwnd)
            result[key] = dict(key=key, pid=r['pid'], stamp=str(r['stamp']), hwnd=str(hwnd),
                               title=r['title'], external=not role)
        return result

    def preview(self, key, focus=False):
        api = self.api
        row = self.inventory().get(key)
        if not row:
            raise ValueError('窗口已关闭或身份发生变化，请刷新')
        state = dict(pid=row['pid'], stamp=int(row['stamp']))
        if focus:
            return api._focus_window(state)
        if not self.preview_lock.acquire(False):
            raise ValueError('正在读取预览，请稍后再试')
        try:
            m = api._plugin_service()
            record, payload = m._installed(PLUGIN)
            if not record or not record.get('enabled') or not plugin_manager.supports(record, 'preview'):
                raise ValueError('窗口预览需要启用 0.4.45 及以上插件')
            p = subprocess.run(m._command(payload), cwd=payload, env=m._environment(),
                               input=json.dumps(dict(action='preview', target=row)), text=True,
                               capture_output=True, encoding='utf-8', errors='replace', timeout=20,
                               creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            for line in p.stdout.splitlines():
                if line.startswith('{'):
                    event = json.loads(line)
                    if event.get('kind') == 'preview':
                        return 'data:image/jpeg;base64,'+event['payload']
            raise ValueError('窗口预览失败，请确认窗口未最小化且可正常采集')
        finally:
            self.preview_lock.release()

    def active(self):
        return [j for j in list(self.jobs.values()) if j['state'] in LIVE]

    def occupies(self, rid, state):
        token = (state.get('pid'), str(state.get('stamp')))
        return any(j.get('reserved') and ('role:'+rid in j['keys'] or token in j['tokens'])
                   for j in self.active())

    def enqueue(self, ids):
        api = self.api
        info = api._plugin_summary()['items']
        item = next((x for x in info if x['id']==PLUGIN and x['enabled']), None)
        if not item:
            raise ValueError('请先安装并启用日常助手')
        if not ids or len(set(ids)) != len(ids):
            raise ValueError('请选择要运行的成员')
        rows = {r['id']:r for r in self.workspace['rows']}
        pending = []
        for key in ids:
            row = rows.get(key)
            if not row or not row['tasks'] or self.jobs.get(key,{}).get('state') in LIVE:
                raise ValueError('成员未编排、已移除或正在执行')
            keys = [m['key'] for m in row['members']]
            queue = [options(t,len(keys)==2) for t in row['tasks']]
            for step in queue:
                if step['action'] == 'custom_workflow':
                    if 'parameters' in step and 'workflow_parameters' not in (item.get('capabilities') or []):
                        raise ValueError('请更新日常助手以支持任务参数')
                    package = self.api._root / 'data' / 'plugin-data' / PLUGIN / 'custom_tasks' / step['digest'] / 'package.yystask'
                    if not plugin_manager.supports(item, 'custom_workflow') or not package.is_file():
                        raise ValueError('请先导入对应版本的自定义任务并启用兼容插件')
            if not plugin_manager.supports(item, 'special') or (
                    not plugin_manager.supports(item, 'team_battle') and any(t['action'].startswith('team_') for t in queue)):
                raise ValueError('请更新日常助手，协战需要 0.4.45 或更高版本')
            pending.append(dict(id=key, run='special-'+uuid4().hex, name=' ＋ '.join(m['name'] for m in row['members']),
                                keys=keys, queue=queue, tokens=set(), pinned={}, launches={}, login=[],
                                day=now()[:10], index=0, action=queue[0]['action'], reserved=False,
                                signature=self.signature(row)))
        for job in pending:
            self.event(job,'queued','等待窗口空闲')
            self.jobs[job['id']] = job

    @staticmethod
    def signature(row):
        import hashlib
        return hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()

    def prepare(self, j):
        api = self.api
        roles = {r['id']:r for r in api._roles()}
        targets = []
        wait = False
        manual = api._plugin_service().task_snapshot()
        manual_tokens = getattr(api, '_manual_tokens', set()) if manual['active'] else set()
        if manual['active'] and not manual_tokens:
            return None
        for key in j['keys']:
            if key.startswith('window:'):
                _,pid,stamp,hwnd = key.split(':')
                state = dict(pid=int(pid),stamp=int(stamp))
                if key not in j['pinned'] and key not in self.inventory():
                    raise ValueError('外部窗口已失效，请重新绑定')
                label = '外部窗口 '+pid
                rid = None
            else:
                rid = key.removeprefix('role:')
                if not key.startswith('role:') or rid not in roles:
                    raise ValueError('角色已变化，请重新添加')
                role = roles[rid]
                label = str(role.get('nickname') or role.get('name') or rid)
                state = api._state(rid)
                session = self.daily.sessions.get(rid, {})
                if session and not session.get('finished') and not session.get('queued'):
                    wait = True
                if rid in j['launches']:
                    token, deadline = j['launches'][rid]
                    status = api._launch_status.get(rid,{})
                    if status.get('request_id')!=token or status.get('phase') in ('failed','cancelled') or time.monotonic()>=deadline:
                        raise ValueError(status.get('error') or '启动超时或启动请求已变化')
                    if status.get('phase')!='ready':
                        return None
                    del j['launches'][rid]
                    j['login'].append(key)
                if not api._running(state):
                    if key in j['pinned'] or key in j['login']:
                        raise ValueError('游戏已关闭，请核对后重新启动')
                    if api._launch_status.get(rid,{}).get('phase')=='starting':
                        wait=True
                    targets.append(None)
                    continue
            handle = int(window_layout.guarded_window(state,api._app.process_stamp))
            if not rid and handle != int(hwnd):
                raise ValueError('外部窗口句柄已变化，请重新绑定')
            target = dict(pid=state['pid'],stamp=str(state['stamp']),hwnd=handle,label=label)
            token = (target['pid'],target['stamp'])
            if key in j['pinned'] and j['pinned'][key] != (*token,handle):
                raise ValueError('执行目标已变化，已停止后续任务')
            j['pinned'][key] = (*token,handle)
            if (state['pid'], state['stamp']) in manual_tokens:
                wait = True
            if any(worker.task_snapshot()['active'] and tuple(map(str, api._plan_targets.get(k, ()))) == tuple(map(str,token))
                   for k,worker in api._plan_workers.items() if k not in self.daily.sessions or self.daily.sessions[k].get('finished')):
                wait = True
            if any(not s.get('finished') and not s.get('queued') and
                   tuple(map(str,s.get('token',())[:2]))==tuple(map(str,token)) for s in self.daily.sessions.values()):
                wait=True
            if any(o is not j and o.get('reserved') and token in o['tokens'] for o in self.active()):
                wait=True
            targets.append(target)
        tokens={(t['pid'],t['stamp']) for t in targets if t}
        if len(tokens)!=sum(t is not None for t in targets):
            raise ValueError('队长和队员不能使用同一个窗口')
        if wait:
            return None
        j.update(reserved=True,tokens=tokens)
        for key, target in zip(j['keys'],targets):
            if target is not None:
                continue
            rid=key[5:]
            request=uuid4().hex
            result=api._single_start(dict(id=rid,request_id=request))
            if result.get('needs_rebind') or result.get('existing'):
                raise ValueError('登录状态已变化，请核对后重新执行')
            j['launches'][rid]=(request,time.monotonic()+180)
            self.event(j,'starting','等待启动器登录')
            return None
        return targets

    def advance(self, j):
        api = self.api
        key = j['id']
        worker = self.workers.get(key)
        if worker:
            task = worker.task_snapshot()
            if task.get('settled'):
                j['settled'] = task['settled']
            if task['active']:
                if j['state']!='stopping':
                    for pid, stamp, hwnd in j['pinned'].values():
                        if str(api._app.process_stamp(pid)) != stamp or window_layout.window_for(pid) != hwnd:
                            self.event(j,'stopping','窗口已关闭或变化，停止操作')
                            worker.stop(PLUGIN)
                            break
                return
            del self.workers[key]
            if j['state']=='stopping' or task['phase']=='stopped':
                self.event(j,'stopped','已停止，保留游戏窗口')
                return
            if task['phase']!='success':
                self.event(j,'error',(task.get('execution') or {}).get('last_error') or '执行失败，请查看日志')
                return
            if task['action']=='enter_home':
                j['login'].pop(0)
            else:
                j['index']+=1
                if j['index']==len(j['queue']):
                    self.event(j,'done','已完成全部任务')
                    return
                j.pop('settled',None)
        with api._lock:
            if self.closed.is_set() or api._updating:
                return
            api._require_data_access()
            targets = self.prepare(j)
            if not targets:
                return
            opts=j['queue'][j['index']]
            target=targets[0]
            if j['login']:
                target=targets[j['keys'].index(j['login'][0])]
                opts=dict(action='enter_home')
            job=dict(opts, role_id=j['run'],target=target)
            if opts['action']=='pact':
                job['member']=targets[1]
            manager=api._plugin_service()
            worker=plugin_manager.PluginManager(api._root,catalog_root=manager.catalog_root)
            worker.plan_binding='special'
            self.workers[key]=worker
            worker.start(PLUGIN,job)
            j['action']=job['action']
            self.event(j,'running','正在执行')

    def stop(self, j):
        worker=self.workers.get(j['id'])
        if worker:
            self.event(j,'stopping','正在停止')
            worker.stop(PLUGIN)
        else:
            self.event(j,'stopped','已取消后续任务')

    def ensure(self):
        with self.lock:
            if self.closed.is_set() or self.thread:
                return
            self.thread=threading.Thread(target=self.loop,daemon=True,name='assistant-queues')
            self.thread.start()

    def loop(self):
        while not self.closed.wait(.55):
            with self.lock:
                active=self.active()
                daily_active=any(not s.get('finished') for s in self.daily.sessions.values())
                if not active and not daily_active:
                    self.thread=None
                    return
                if daily_active:
                    try:
                        with self.daily.lock:
                            self.daily.tick()
                            self.daily._pump()
                    except Exception as exc:
                        self.api._note('日常调度异常：'+str(exc))
                for job in active:
                    try:
                        self.advance(job)
                    except Exception as exc:
                        worker=self.workers.get(job['id'])
                        if worker and worker.task_snapshot()['active']:
                            try:
                                self.stop(job)
                            except Exception as stop_error:
                                self.api._note('停止专项失败：'+str(stop_error))
                        else:
                            self.workers.pop(job['id'],None)
                            self.event(job,'error',exc)

    def shutdown(self):
        self.closed.set()
        with self.lock:
            for j in self.active():
                try:
                    self.stop(j)
                    self.event(j,'stopped','启动器退出，已取消后续任务')
                except Exception as exc:
                    self.api._note('退出时停止专项失败：'+str(exc))

    def request(self,p):
        op=p.get('op','load')
        if self.closed.is_set():
            raise ValueError('启动器正在退出')
        if op=='preview' or op=='focus':
            return self.preview(p['key'],op=='focus')
        if op=='windows':
            return list(self.inventory().values())
        with self.lock:
            if self.closed.is_set():
                raise ValueError('启动器正在退出')
            self.load()
            if op=='save':
                self.save(p)
            elif op=='start':
                if p.get('revision')!=self.revision:
                    raise ValueError('配置已变化，请刷新')
                with self.api._lock:
                    if self.api._updating or self.api._plugin_service()._installing:
                        raise ValueError('请等待启动器或插件更新结束')
                    self.enqueue(p['ids'])
                self.ensure()
            elif op=='stop':
                for j in self.active():
                    if j['id'] in p['ids']:
                        self.stop(j)
            elif op=='logs':
                with closing(self.db()) as db:
                    row=db.execute("SELECT entry FROM events WHERE json_extract(entry,'$.run')=? ORDER BY id DESC LIMIT 1",(p['run'],)).fetchone()
                if not row:
                    raise ValueError('没有该次运行记录')
                entry=json.loads(row[0])
                logs=deque(maxlen=3000)
                for day in dict.fromkeys((entry['day'],entry['time'][:10],now()[:10])):
                    path=plugin_manager.plan_log_path(self.daily.log_folder,entry['run'],'special',day)
                    self.api._plugin_service()._inside(path)
                    if path.is_file():
                        with path.open(encoding='utf-8') as f:
                            for line in f:
                                try:
                                    item=json.loads(line)
                                except ValueError:
                                    continue
                                if item.get('role_id')==entry['run']:
                                    logs.append(item)
                return list(logs)
            elif op=='history':
                with closing(self.db()) as db:
                    return [json.loads(r[0]) for r in db.execute('SELECT entry FROM events ORDER BY id DESC LIMIT 300')]
            elif op!='load':
                raise ValueError('未知的专项操作')
            jobs={}
            for row in self.workspace['rows']:
                j=self.jobs.get(row['id'])
                if j and j['signature']==self.signature(row):
                    state=self.public(j)
                    worker=self.workers.get(j['id'])
                    if worker:
                        task=worker.task_snapshot()
                        state['execution']=task.get('execution')
                    jobs[j['id']]=state
            return dict(workspace=deepcopy(self.workspace),revision=self.revision,jobs=jobs)
