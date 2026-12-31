"""Manually started plans, pinned to one running role and game day."""
import json
import re
import zipfile
import sqlite3
import threading
import time
from uuid import uuid4
from datetime import datetime

import task_checklist as checklist
from plugin_manager import plan_log_path

LOCAL = {'mail_claim': '领取邮件', 'daily_claim': '庭院事务', 'team_stamina': '同心队一键预存'}
ACTIONS = {'d3': 'gift_claim', 'd6': 'auto', 'guild_kirin': 'kirin', **{k:k for k in LOCAL}}
CATALOG = {t['id']: dict(id=t['id'], name=t['name'], auto=t['id'] in ACTIONS)
           for t in checklist.CATALOG if t['period'] == 'daily' and not t.get('monitor')
           and not t.get('lifetime') and t['id'] in checklist.SUPPORTED}
CATALOG.update({k:dict(id=k, name=v, auto=True, local=True) for k,v in LOCAL.items()})


def evaluate(tasks, observations, weekday):
    labels, pending = {}, []
    for key in tasks:
        item = observations.get(key) or {}
        status = item.get('status')
        if (key == 'guild_kirin' and weekday > 3) or (key == 'd7' and weekday < 4):
            label = '今日未开放'
        elif status == 'done' or (status == 'claimable' and key != 'd3'):
            label = '已完成'
        elif status in ('todo', 'claimable'):
            label = '未完成'
            if key in ACTIONS:
                pending.append(key)
        else:
            label = '待确认'
        labels[key] = dict(label=label, detail=str(item.get('detail') or '')[:180])
    return labels, pending


def legacy_rows(message):
    # 旧记录只存整行摘要，项目名本身也可能包含「 · 」。
    rows = {}
    remaining = message
    while remaining:
        for key, item in CATALOG.items():
            prefix = item['name'] + ' '
            if remaining.startswith(prefix):
                label, _, remaining = remaining[len(prefix):].partition(' · ')
                if label not in ('今日已运行', '今日未运行', '今日未开放', '已完成', '未完成', '待确认'):
                    return {}
                rows[key] = dict(label=label, detail='仅依据本机方案记录' if key in LOCAL else '')
                break
        else:
            return {}
    return rows


# 旧版按任务保存，只有启动时间、角色、动作都匹配时才回读。
LEGACY_NAMES = {'mail_claim':'邮件领取', 'daily_claim':'一键事务', 'd3':'每日礼包',
                'team_stamina':'同心队补给', 'd6':'按声望挑战', 'guild_kirin':'麒麟挑战'}


def legacy_action(message):
    if message == '登录并等待进入庭院':
        return '登录并进入庭院'
    if message.startswith('正在补做 '):
        return next((name for key,name in LEGACY_NAMES.items()
                     if message.endswith(' · '+CATALOG[key]['name'])), None)


FAIL_IMAGE = re.compile(r'(?<![\w.])fail_[a-zA-Z0-9_-]+_\d+\.png(?![\w.])')


def write_error_bundle(root, target, rid, logs):
    folder = root / 'data' / 'plugin-data' / 'daily_assistant'
    output = folder / 'out'
    if folder.resolve() != root.resolve() / 'data' / 'plugin-data' / 'daily_assistant' or output.resolve() != folder.resolve() / 'out':
        raise ValueError('截图目录不能指向其他位置')
    errors, lines, names = [], [], set()
    previous_context = None
    for row in logs:
        if row.get('role_id', rid) != rid:
            continue
        line = f"[{row['time']}] [{row['level']}] {row['text']}"
        lines.append(line)
        found = FAIL_IMAGE.findall(row['text'])
        if row['level'] == '错误' or found:
            context = row.get('diagnostic')
            if isinstance(context, str) and context and context != previous_context:
                errors.extend(['', f"【{row['time']} 运行现场】", *context[:4096].splitlines(), ''])
                previous_context = context
            errors.append(line)
            names.update(found)
        else:
            previous_context = None

    # 旧版按秒命名，并发失败时可能有两个角色引用同一文件。
    conflicts = set()
    if names:
        for source in (folder / 'logs').glob('*.jsonl'):
            if source.is_symlink():
                continue
            with source.open(encoding='utf-8', errors='replace') as stream:
                for line in stream:
                    if 'fail_' not in line:
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict) and row.get('role_id') != rid:
                        conflicts.update(names.intersection(FAIL_IMAGE.findall(str(row.get('text','')))))
    included = 0
    notes = []
    with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(names):
            path = output / name
            if name in conflicts:
                notes.append('多个角色引用同名截图，已跳过 '+name)
                continue
            try:
                if path.is_symlink() or not path.is_file() or path.resolve().parent != output.resolve():
                    raise ValueError()
                with path.open('rb') as stream:
                    if stream.read(8) != b'\x89PNG\r\n\x1a\n':
                        raise ValueError()
                archive.write(path, '截图/'+name, compress_type=zipfile.ZIP_STORED)
                included += 1
            except (FileNotFoundError, PermissionError, ValueError):
                notes.append('截图缺失或不可用 '+name)
        if not names:
            notes.append('日志中没有关联的失败截图')
        archive.writestr('错误日志.txt', '\r\n'.join([*notes, '', *errors]).encode('utf-8-sig'))
        archive.writestr('今日运行日志.txt', '\r\n'.join(lines).encode('utf-8-sig'))
    return dict(included=included, skipped=len(names)-included)


class RolePlans:
    def __init__(self, api):
        self.api = api
        self.path = api._root / 'data' / 'login-plans.sqlite3'
        self.lock = threading.Lock()
        self.sessions = {}
        self.limit = 3
        self.plans = {}
        self.schemes = {
            'basic': dict(name='基础日常', tasks=['mail_claim','daily_claim','d3']),
            'full': dict(name='完整日常', tasks=['mail_claim','daily_claim','d3','team_stamina','d6','guild_kirin']),
            'light': dict(name='小号日常', tasks=['d3','mail_claim']),
        }
        self.history = []
        self.checks = {}
        self.log_folder = api._root / 'data' / 'plugin-data' / 'daily_assistant' / 'logs'
        self.old_starts = {}
        self.log_cache = {}
        if self.path.exists():
            with self.database() as db:
                for key, config in db.execute('SELECT id, config FROM schemes'):
                    self.schemes[key] = json.loads(config)
                day = checklist.bucket('daily')
                for binding, saved_day, raw in db.execute(
                        'SELECT binding, day, entry FROM history WHERE day=? OR rowid IN '
                        '(SELECT rowid FROM history ORDER BY rowid DESC LIMIT 200) ORDER BY rowid DESC', (day,)):
                    entry = json.loads(raw)
                    rows = entry.pop('rows', None)
                    if len(self.history) < 200:
                        self.history.append(entry)
                    key = (entry['role'], binding, saved_day)
                    if saved_day == day and (action := legacy_action(entry['message'])):
                        self.old_starts.setdefault(key, {})[entry['time'][-8:].replace(':','')] = action
                    if saved_day == day and key not in self.checks:
                        if rows is None:
                            rows = legacy_rows(entry['message'])
                        if rows:
                            self.checks[key] = (entry['time'], rows)
                names = {r['id']:r.get('nickname') or r.get('name') or r['id'] for r in api._roles()}
                for rid, config in db.execute('SELECT role, config FROM plans'):
                    plan = json.loads(config)
                    if 'scheme' not in plan:
                        key = 'legacy_'+rid
                        self.schemes[key] = dict(name='原计划 · '+names.get(rid,rid),tasks=plan.pop('tasks'))
                        plan['scheme'] = key
                    self.plans[rid] = plan

    def database(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path)
        db.execute('CREATE TABLE IF NOT EXISTS plans(role TEXT PRIMARY KEY, config TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS schemes(id TEXT PRIMARY KEY, config TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS history(binding TEXT, day TEXT, task TEXT, success INTEGER, entry TEXT)')
        return db

    def record(self, rid, message, task='', success=False, *, rows=None):
        plan = self.plans[rid]
        day = self.sessions[rid]['token'][2]
        entry = dict(role=rid, time=datetime.now(checklist.TZ).strftime('%m-%d %H:%M:%S'),
                     scheme=self.schemes[plan['scheme']]['name'], message=message)
        stored = entry if rows is None else dict(entry, rows=rows)
        with self.database() as db:
            db.execute('INSERT INTO history VALUES(?,?,?,?,?)',
                       (plan['binding'],day,task,success,json.dumps(stored)))
        if rows is not None:
            self.checks[rid, plan['binding'], day] = (entry['time'], rows)
        self.history = [entry, *self.history[:199]]

    def edit(self, action, p):
        roles = {r['id']:r for r in self.api._roles()}
        schemes, plans = self.schemes.copy(), self.plans.copy()
        key = p.get('scheme')
        if key and key not in schemes:
            raise ValueError('方案已变化，请刷新')
        if action in ('scheme','save'):
            tasks = p.get('tasks')
            if not isinstance(tasks,list) or any(k not in CATALOG for k in tasks):
                raise ValueError('日常项目无效')
            if not tasks and (action == 'scheme' or p.get('mode') != 'off'):
                raise ValueError('请先选择日常项目')
            if action == 'save':
                key = 'legacy_'+str(p.get('role'))
                name = '原计划 · '+str(p.get('role'))
            else:
                key = key or uuid4().hex
                name = str(p.get('name') or '').strip()
                if not name or len(name)>32 or any(k!=key and s['name']==name for k,s in schemes.items()):
                    raise ValueError('请填写不重复的方案名称，最多 32 字')
            schemes[key] = dict(name=name, tasks=list(dict.fromkeys(tasks)))
        if action in ('move','remove'):
            ids = p.get('roles')
            group = str(p.get('group','')).strip()[:32]
            if not isinstance(ids,list) or not ids or (action=='move' and not group):
                raise ValueError('请选择角色和分组')
            for rid in ids:
                if rid not in plans or (rid in self.sessions and not self.sessions[rid].get('finished')):
                    raise ValueError('角色不在名单或正在执行')
                if action=='move':
                    plans[rid]=dict(plans[rid],group=group)
                else:
                    plans.pop(rid)
        if action in ('assign','save','add'):
            ids = [p.get('role')] if action=='save' else p.get('roles')
            mode = 'auto' if action=='add' else p.get('mode')
            if not isinstance(ids,list) or not ids or key not in schemes or mode not in ('off','check','auto'):
                raise ValueError('请选择方案、角色和执行方式')
            for rid in ids:
                if rid not in roles or not self.binding(roles[rid]):
                    raise ValueError('请先在角色管理中确认所选角色身份')
                group = plans.get(rid,{}).get('group','未分组')
                if action=='add':
                    if rid in plans:
                        raise ValueError('角色已添加')
                    group = str(p.get('group','')).strip()[:32] or '未分组'
                plans[rid] = dict(binding=self.binding(roles[rid]), mode=mode, scheme=key,group=group)
        changed = [rid for rid,plan in plans.items() if plan!=self.plans.get(rid) or
                   schemes[plan['scheme']]['tasks']!=self.schemes[plan['scheme']]['tasks']]
        if any(rid in self.sessions and not self.sessions[rid].get('finished') for rid in changed):
            raise ValueError('关联角色正在执行，请先停止任务或等待本轮结束')
        with self.database() as db:
            for rid in self.plans.keys()-plans.keys():
                db.execute('DELETE FROM plans WHERE role=?',(rid,))
            db.executemany('INSERT OR REPLACE INTO schemes VALUES(?,?)',[(k,json.dumps(v)) for k,v in schemes.items()])
            db.executemany('INSERT OR REPLACE INTO plans VALUES(?,?)',[(k,json.dumps(v)) for k,v in plans.items()])
        self.plans, self.schemes = plans, schemes
        for rid in set(changed) | (self.sessions.keys()-plans.keys()):
            self.sessions.pop(rid,None)

    @staticmethod
    def binding(role):
        if not role.get('confirmed') or not role.get('server_id') or not role.get('short_id'):
            return ''
        return f"{role['server_id']}:{role['short_id']}"

    def daily_logs(self, rid, payload):
        binding = self.plans[rid]['binding']
        role = next((r for r in self.api._roles() if r['id'] == rid), {})
        if not binding or self.binding(role) != binding:
            raise ValueError('角色绑定已变化，请重新分配方案')
        day = checklist.bucket('daily')
        key = (rid, binding, day)
        if key not in self.log_cache:
            cache = dict(rows=[], offset=0, token=uuid4().hex)
            for stamp, action in sorted(self.old_starts.get(key, {}).items()):
                if not stamp.isdigit():
                    continue
                prefix = day.replace('-', '') + '-' + stamp + '-'
                for path in sorted(self.log_folder.glob(prefix+'????????.jsonl')):
                    self._append_logs(path, rid, cache, action)
            cache['offset'] = 0
            self.log_cache[key] = cache
        cache = self.log_cache[key]
        path = plan_log_path(self.log_folder, rid, binding, day)
        self._append_logs(path, rid, cache)
        cursor = payload.get('after', 0)
        if payload.get('token') != cache['token'] or type(cursor) is not int or not 0 <= cursor <= len(cache['rows']):
            cursor = 0
        return dict(logs=cache['rows'][cursor:], token=cache['token'], after=cursor)

    @staticmethod
    def _append_logs(path, rid, cache, legacy=None):
        if path.is_symlink():
            return
        try:
            with path.open('rb') as stream:
                if not legacy:
                    stream.seek(cache['offset'])
                for i, line in enumerate(stream):
                    if not line.endswith(b'\n'):
                        break
                    if not legacy:
                        cache['offset'] += len(line)
                    try:
                        row = json.loads(line)
                    except (ValueError, UnicodeError):
                        if legacy and not i:
                            return
                        continue
                    if not isinstance(row, dict) or row.get('role_id') != rid:
                        if legacy and not i:
                            return
                        continue
                    if legacy and not i and not str(row.get('text')).startswith('开始：'+legacy+'；'):
                        return
                    entry = dict(seq=len(cache['rows'])+1, role_id=rid,
                        time=row.get('time',''), level=row.get('level','信息'), text=row.get('text',''))
                    if isinstance(row.get('diagnostic'), str):
                        entry['diagnostic'] = row['diagnostic'][:4096]
                    cache['rows'].append(entry)
        except FileNotFoundError:
            return

    def results(self, day):
        # 历史检测只用于展示，不能创建会话或触发补做。
        results = {}
        for role in self.api._roles():
            rid = role['id']
            plan = self.plans.get(rid)
            if not plan or not plan.get('binding') or plan['binding'] != self.binding(role):
                continue
            saved = self.checks.get((rid, plan['binding'], day))
            if saved:
                stamp, rows = saved
                current = {k: rows[k] for k in self.schemes[plan['scheme']]['tasks'] if k in rows}
                if current:
                    failed = any(row['label'].endswith('失败') for row in current.values())
                    results[rid] = dict(message='最近检测 · '+stamp, rows=current, current='', ran=[], failed=failed)
            session = self.sessions.get(rid)
            if session and session.get('day', day) != day and session.get('finished'):
                session = None
            if session and session.get('token', (None,None,day))[2] == day:
                results[rid] = dict(message=session['message'],
                    rows=session.get('rows', results.get(rid, {}).get('rows', {})),
                    current=session.get('key') if session.get('job') and not session.get('recovering') else '',
                    ran=list(session['attempts']))
            if rid not in results:
                continue
            result = results[rid]
            result['checked'] = saved[0] if saved else ''
            result['done'] = self._complete(rid, result['rows'])
            if session and session.get('finished') and session.get('message') != '已停止本轮日常':
                result['failed'] = not session.get('checked_ok') or not result['done']
                if result['failed']:
                    result['done'] = False
        return results

    def _complete(self, rid, rows):
        tasks = self.schemes[self.plans[rid]['scheme']]['tasks']
        return bool(tasks) and all(rows.get(k, {}).get('label') in ('已完成','今日已运行','今日未开放') for k in tasks)

    def _begin(self, action, rid):
        plan = self.plans.get(rid)
        role = next((r for r in self.api._roles() if r['id']==rid), None)
        if not role or not plan or (action!='daily' and plan['mode']=='off') or not self.binding(role) or self.binding(role)!=plan['binding']:
            raise ValueError('请先给已确认的角色分配有效方案')
        runtime = getattr(self.api, '_assistant_runtime', None)
        if runtime and runtime.occupies(rid,self.api._state(rid)):
            raise ValueError('该窗口正在执行专项任务')
        manual=self.api._plugin_summary()['task']
        if (rid in self.sessions and not self.sessions[rid].get('finished') or
                manual.get('active') and manual.get('role_id')==rid or
                self.api._plan_worker(rid).status()['task'].get('active')):
            raise ValueError('该角色已有任务正在运行')
        if action=='daily':
            item=next((i for i in self.api._plugin_summary()['items'] if i['id']=='daily_assistant' and i.get('enabled')), {})
            if tuple(map(int,item.get('version','0').split('.'))) < (0,4,13):
                raise ValueError('请先在管理插件中更新日常助手至 0.4.13 或更高版本')
        state = self.api._state(rid)
        if self.api._running(state):
            token = (state['pid'],state['stamp'],checklist.bucket('daily'))
            if any(s.get('token')==token and not s.get('finished') for s in self.sessions.values()):
                raise ValueError('该窗口已被其他任务使用')
            self.sessions[rid] = dict(token=token, due=0, attempts=set(), failures=0, message='等待检测')
        elif action in ('launch','daily'):
            with self.api._lock:
                self.api._require_data_access()
                if self.api._updating or self.api._launch_status.get(rid,{}).get('phase')=='starting':
                    raise ValueError('正在更新或启动中，请稍后再试')
                request_id = uuid4().hex
                result = self.api._single_start(dict(id=rid,request_id=request_id))
                if result.get('needs_rebind'):
                    raise ValueError('请先在角色管理重新绑定角色')
                self.sessions[rid] = dict(launch=request_id, owned=request_id if not result.get('existing') else None, deadline=time.monotonic()+180,
                    due=0, attempts=set(), failures=0, message='正在启动游戏，等待窗口就绪')
        else:
            raise ValueError('该角色尚未运行，请手动登录后再开始')
        if action=='daily':
            self.sessions[rid].update(daily=True,enter=True,message='等待登录并进入庭院')

    def _enqueue(self, action, payload):
        ids = [payload.get('role')] if action == 'daily' else payload.get('roles')
        if not isinstance(ids, list) or not ids or any(not isinstance(r, str) or r not in self.plans for r in ids):
            raise ValueError('请选择日常名单中的角色')
        limit = payload.get('limit', self.limit)
        if type(limit) is not int or not 1 <= limit <= 36:
            raise ValueError('并发数应为 1 到 36')
        busy = {rid for rid,s in self.sessions.items() if not s.get('finished')}
        if busy and limit != self.limit:
            raise ValueError('本轮执行中无法修改并发数')
        if action == 'daily' and ids[0] in busy:
            raise ValueError('该角色已在队列中')
        day = checklist.bucket('daily')
        results = self.results(day)
        added = []
        for rid in dict.fromkeys(ids):
            if rid in busy:
                continue
            if action == 'batch' and payload.get('skip_done', True) and results.get(rid, {}).get('done'):
                continue
            added.append(rid)
        if not added:
            raise ValueError('所选角色均已完成或已在队列中')
        self.limit = limit
        for rid in added:
            self.sessions.pop(rid, None)
            self.sessions[rid] = dict(queued=True, attempts=set(), day=day, message='等待空位',
                                      close_after=payload.get('close_after') is True)
        self._pump()

    def _pump(self):
        day = checklist.bucket('daily')
        free = self.limit - sum(not s.get('finished') and not s.get('queued') for s in self.sessions.values())
        for rid, waiting in list(self.sessions.items()):
            if not waiting.get('queued') or waiting.get('finished'):
                continue
            if waiting['day'] != day:
                waiting.update(finished=True, queued=False, message='已跨天，取消排队')
                continue
            if free <= 0:
                continue
            runtime = getattr(self.api, '_assistant_runtime', None)
            if runtime and runtime.occupies(rid,self.api._state(rid)):
                waiting['message']='等待专项任务释放窗口'
                continue
            self.sessions.pop(rid)
            try:
                self._begin('daily', rid)
            except Exception as exc:
                waiting.update(finished=True, queued=False, message='启动失败 · '+str(exc))
                self.sessions[rid] = waiting
                continue
            self.sessions[rid].update(day=day, close_after=waiting['close_after'])
            free -= 1

    def _close_completed(self, rid, s):
        if not s.get('close_after') or not s.get('owned'):
            return
        api = self.api
        with api._lock:
            state = api._state(rid)
            status = api._launch_status.get(rid, {})
            if (status.get('request_id') != s['owned'] or status.get('phase') != 'ready'
                    or s['token'] != (state.get('pid'), state.get('stamp'), checklist.bucket('daily'))):
                return
            try:
                import window_layout
                window_layout.act(state, api._app.process_stamp, close=True)
                s['message'] += '，已请求关闭游戏'
            except (ValueError, OSError):
                s['message'] += '，未能关闭游戏'

    def request(self, action, payload):
        with self.lock:
            if action == 'tick':
                self.tick()
                self._pump()
            elif action=='detail':
                rid=payload.get('role')
                if rid not in self.plans:
                    raise ValueError('角色不在日常名单')
                return self.daily_logs(rid, payload)
            elif action in ('save','scheme','assign','add','move','remove'):
                self.edit(action,payload)
            elif action in ('start','launch'):
                self._begin(action, payload.get('role'))
            elif action in ('daily','batch'):
                self._enqueue(action, payload)
            elif action == 'cancel':
                for rid,s in self.sessions.items():
                    if not s.get('finished') and payload.get('role') in (None,rid):
                        if s.get('queued'):
                            s.update(finished=True,queued=False,message='已停止本轮日常')
                            continue
                        worker=self.api._plan_worker(rid)
                        if worker.status()['task'].get('active'):
                            worker.stop('daily_assistant')
                        s.update(finished=True,message='已停止本轮日常',job=None)
            elif action != 'load':
                raise ValueError('无效操作')
            day = checklist.bucket('daily')
            return dict(day=day, active=next((k for k,v in self.sessions.items() if not v.get('finished')),None),
                        limit=self.limit,
                        queued=[k for k,v in self.sessions.items() if v.get('queued') and not v.get('finished')],
                        running=[k for k,v in self.sessions.items() if not v.get('finished') and not v.get('queued')],
                        plans=self.plans.copy(), schemes=self.schemes.copy(), history=self.history,
                        catalog=sorted(CATALOG.values(), key=lambda x: not x['auto']),
                        results=self.results(day))

    def tick(self):
        api = self.api
        if api._updating or not any(not s.get('finished') for s in self.sessions.values()):
            return
        now = time.monotonic()
        day = checklist.bucket('daily')
        roles = {r['id']: r for r in api._roles()}
        waiting = []
        for rid,s in self.sessions.items():
            if s.get('finished') or s.get('queued'):
                continue
            if s.get('day', day) != day:
                s.update(finished=True,message='已跨天，本轮结束')
                continue
            plan = self.plans[rid]
            state = api._state(rid)
            if s.get('launch'):
                status = api._launch_status.get(rid,{})
                if (status.get('request_id')!=s['launch'] or status.get('phase') in ('failed','cancelled')
                        or now >= s['deadline']):
                    s.update(finished=True,message=status.get('error') or '启动已取消、超时或被替换')
                    continue
                if status.get('phase')!='ready':
                    continue
                s.update(launch=None,token=(state.get('pid'),state.get('stamp'),day),
                         due=now+5,message='等待登录并核对角色')
            if (rid not in roles or not api._running(state) or
                    s['token'] != (state.get('pid'),state.get('stamp'),day)):
                s.update(finished=True,job=None,message='角色、窗口或日期已变化，请重新开始')
                continue
            if not plan['binding'] or self.binding(roles[rid]) != plan['binding']:
                s.update(message='角色绑定已变化，请重新保存计划', finished=True)
            if not s.get('finished') and now >= s['due']:
                waiting.append((rid, s))
        if not waiting:
            return
        for rid,s in waiting:
            try:
                info=api._plan_worker(rid).status()
                if not info['task'].get('active'):
                    self._advance(rid,s,info,day,time.monotonic())
            except Exception as error:
                s.update(finished=True,message='本角色执行失败 · '+str(error))

    def _advance(self,rid,s,info,day,now):
        api=self.api
        job=info['task']
        plan = self.plans[rid]
        tasks = self.schemes[plan['scheme']]['tasks']
        if s.get('enter'):
            if s.get('login_job'):
                if (job.get('started_at'),job.get('role_id'),job.get('action'))!=s['login_job'] or job.get('phase')!='success':
                    s.update(finished=True,message='未确认进入庭院，本轮结束')
                    self.record(rid,s['message'])
                    return
                s.update(enter=False,message='已进入庭院，检测日常进度')
                self.record(rid,s['message'])
            else:
                with api._lock:
                    api._require_data_access()
                    reply=api._start_login_task(rid,'enter_home',*s['token'][:2],plan['binding'])
                if not reply['ok']:
                    s.update(finished=True,message=reply['error'])
                else:
                    s.update(login_job=(reply['data']['task']['started_at'],rid,'enter_home'),message='登录并等待进入庭院')
                self.record(rid,s['message'])
                return
        if s.get('job'):
            key = s['key']
            name = CATALOG[key]['name']
            phase = job.get('phase')
            if (job.get('started_at'), job.get('role_id'), job.get('action')) != s['job'] or phase not in ('success','error'):
                s.update(finished=True, message='任务已停止或被接管，本轮结束', job=None)
                self.record(rid, name+' · '+s['message'])
                return
            s.update(job=None, finished=True)
            if s.pop('recovering', False):
                if phase != 'success':
                    s['message'] = '未能安全返回庭院，已保留现场，本轮结束'
                    s['rows'][key] = dict(label='执行失败', detail=s['message'])
                    self.record(rid, name+' · '+s['message'], rows=s['rows'])
                    return
                self.record(rid, '已安全返回庭院，继续本轮日常')
            elif phase == 'error':
                s.setdefault('errors', set()).add(key)
                retry = s.get('retrying', False)
                s['rows'][key] = dict(label='重试失败' if retry else '等待重试',
                                      detail='已重试一次' if retry else '首轮失败，复查后按需重试一次')
                self.record(rid, name+(' · 重试失败' if retry else ' · 执行失败，已排到本轮末尾'))
                if s['queue'] or not retry:
                    self._dispatch(rid, s, info, recover=True)
                    return
            else:
                self.record(rid, name+(' · 重试成功' if s.get('retrying') else ' · 助手执行成功'), key, True)
                if 'errors' in s:
                    s['errors'].discard(key)
                s['rows'][key] = dict(label='等待复查', detail='助手执行成功')
            if s['queue']:
                self._dispatch(rid, s, info)
                return
            s.update(finished=False, due=now+2, message='等待统一复查')
            return

        pid, stamp, _ = s['token']
        response = api._checklist_request('read', {'target': f'{pid}:{stamp}'}, expected=rid)
        result = (response.get('data', {}).get('results') or [{}])[0]
        observations = result.get('observations', {})
        if not observations:
            s['failures'] += 1
            reason = result.get('error') or response.get('error') or '未读到所选项目'
            s.update(due=now+min(60, 5*s['failures']), message='等待登录或有效数据 · '+reason)
            if (now>=s['deadline'] if 'deadline' in s else s['failures']>=3):
                s.update(finished=True,message='未确认角色进度，本轮结束 · '+reason)
            elif 'deadline' in s:
                s['due']=now+5
            return

        rows, pending = evaluate(tasks, observations, datetime.now(checklist.TZ).weekday())
        if any(k in LOCAL for k in tasks):
            with self.database() as db:
                ran = {r[0] for r in db.execute('SELECT task FROM history WHERE binding=? AND day=? AND success=1',
                                               (plan['binding'],day))}
            for k in tasks:
                if k in LOCAL:
                    rows[k] = dict(label='今日已运行' if k in ran else '今日未运行', detail='仅依据本机方案记录')
                    if k not in ran:
                        pending.append(k)
            pending.sort(key=tasks.index)
        missing = any(row['label'] == '待确认' and k not in observations for k, row in rows.items())
        errors = s.get('errors', set())
        retry_queue = [] if s.get('retrying') else [k for k in pending if k in errors]
        for key in tasks:
            if key in s.get('retried', ()) and key in pending and key not in errors:
                rows[key] = dict(label='复查失败', detail='重试已执行，清单仍显示未完成')
                errors.add(key)
                continue
            if key not in errors:
                continue
            if rows[key]['label'] in ('已完成','今日已运行','今日未开放'):
                errors.discard(key)
                self.record(rid, CATALOG[key]['name']+' · 复查为'+rows[key]['label']+'，无需重试')
            elif key not in retry_queue:
                rows[key] = dict(label='重试失败' if s.get('retrying') and key in s['retried'] else '执行失败',
                                 detail='复查结果为'+rows[key]['label']+'，本轮不再执行')
            else:
                rows[key] = dict(label='等待重试', detail='首轮失败，准备重试一次')
        s.update(rows=rows.copy(), failures=0, finished=True, message='检测完成，有待确认项' if missing else '检测完成')
        # 待重试是运行中状态，关闭启动器后不再有队列，恢复时应显示上次失败。
        saved = {k: dict(label='执行失败', detail='首轮未完成，尚未确认重试结果')
                 if k in retry_queue else v for k,v in rows.items()}
        self.record(rid, ' · '.join(CATALOG[k]['name']+' '+v['label'] for k,v in rows.items()), rows=saved)
        s['checked_ok'] = self._complete(rid, rows)
        if not s.get('daily') and plan['mode'] != 'auto':
            return
        if retry_queue:
            s.update(queue=retry_queue, retrying=True, retried=set())
            self._dispatch(rid, s, info)
            return
        if s['attempts']:
            s['message'] = ('复查仍有未完成项，本轮不重复执行' if pending else
                            '复查完成，有待确认项' if missing else '本轮复查完成')
            if errors:
                s['message'] = '复查后仍有失败项 · '+'、'.join(CATALOG[k]['name'] for k in tasks if k in errors)
        if s['checked_ok']:
            self._close_completed(rid, s)
        if not s['attempts'] and pending:
            s['queue'] = pending
            self._dispatch(rid, s, info)

    def _dispatch(self, rid, s, info, *, recover=False):
        api = self.api
        pid, stamp, day = s['token']
        plan = self.plans[rid]
        if not any(i['id'] == 'daily_assistant' and i.get('enabled') for i in info['items']):
            s['message'] = '已检测，请启用日常助手后重新检测'
            return
        key = s['key'] if recover else s['queue'][0]
        action = 'recover_home' if recover else ACTIONS[key]
        if recover:
            version = next(i.get('version') for i in info['items'] if i['id']=='daily_assistant')
            if version and tuple(map(int, version.split('.'))) < (0,4,19):
                s['message'] = '请更新日常助手至 0.4.19 以启用失败恢复，本轮已停止'
                s['rows'][key] = dict(label='执行失败', detail=s['message'])
                self.record(rid, s['message'], rows=s['rows'])
                return
        with api._lock:
            api._require_data_access()
            if api._updating or checklist.bucket('daily') != day:
                s['message'] = '正在更新或日期已变化，本轮结束'
                return
            response = api._start_login_task(rid, action, pid, stamp, plan['binding'])
        if not response['ok']:
            s['message'] = '启动失败 · '+response['error']
            self.record(rid, s['message'])
            return
        started = response['data']['task']['started_at']
        if recover:
            s.update(finished=False, recovering=True, job=(started, rid, action),
                     message='检查能否安全返回庭院 · '+CATALOG[key]['name'])
            self.record(rid, s['message'])
            return
        s['queue'].pop(0)
        s['attempts'].add(key)
        if s.get('retrying'):
            s['retried'].add(key)
        index = len(s.get('retried', s['attempts']))
        prefix = '正在重试' if s.get('retrying') else '正在补做'
        s.update(finished=False, key=key, job=(started, rid, action),
                 message=f"{prefix} {index}/{index+len(s['queue'])} · "+CATALOG[key]['name'])
        self.record(rid, s['message'])
