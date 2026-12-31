from _project import ROOT
import unittest
import json
from unittest.mock import Mock, patch
from pathlib import Path
from uuid import uuid4

from desktop_api import DesktopApi
from role_plans import RolePlans, evaluate


class PlanTests(unittest.TestCase):
    def setUp(self):
        root = ROOT / 'test-results' / 'login-plans' / uuid4().hex
        (root / 'data').mkdir(parents=True)
        self.api = a = DesktopApi(root)
        self.role = dict(id='r', confirmed=True, server_id=1, short_id=12345678, nickname='测试')
        a._config = lambda: dict(accounts=[self.role], pending=[], green_mode=False)
        self.state = dict(pid=12, stamp=133000000000000001)
        a._state = lambda rid: self.state
        a._app.process_stamp = lambda pid: self.state['stamp']
        self.job = dict(active=False)
        a._plugins = Mock()
        a._plan_workers['r']=Mock()
        a._plan_workers['r'].status.side_effect=lambda:dict(items=[dict(id='daily_assistant',enabled=True)],task=self.job)
        a._plan_workers['r'].start=a._plugins.start
        a._plugins.status.side_effect = lambda: dict(items=[dict(id='daily_assistant',enabled=True)], task=self.job)
        a._plugins.start.side_effect = self.start
        self.row = dict(id='12:133000000000000001', title='测试', **self.state)
        self.doc = dict(role=self.role.copy(), observations={'d3':dict(status='claimable'),'d6':dict(status='todo',detail='1/3')})
        for attr, value in [('role_reader.game_pids',[12]),('window_layout.running_game_windows',[self.row]),
                            ('bounty_transport.read_windows',[(self.row,self.doc,None)]),
                            ('role_reader.parse_identity',None),('window_layout.guarded_window',123)]:
            p = patch('desktop_api.'+attr, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        self.p = RolePlans(a)

    def start(self, plugin, job):
        self.job.update(active=True, started_at=5, role_id=job['role_id'], action=job['action'])
        return dict(task=self.job)

    def save(self, mode='auto'):
        self.p.request('save',dict(role='r',mode=mode,tasks=['d3','d6']))
        self.p.tick()
        if mode!='off':
            self.p.request('start',dict(role='r'))

    def test_restore_checked_rows_without_restart_of_tasks(self):
        self.save('check')
        rows = self.tick()['rows']
        restored = RolePlans(self.api)
        data = restored.request('load', {})
        self.assertEqual(data['results']['r']['rows'], rows)
        self.assertFalse(data['running'])
        self.assertFalse(restored.sessions)
        self.assertNotIn('rows', data['history'][0])
        with patch('role_plans.checklist.bucket', return_value='2099-01-01'):
            self.assertFalse(restored.request('load', {})['results'])
        self.role['short_id'] += 1
        self.assertFalse(restored.request('load', {})['results'])

    def test_restore_old_summary_with_embedded_separators(self):
        self.save('check')
        self.p.record('r','商店 · 每日礼包 已完成 · 地域鬼王 未完成')
        self.p.record('r','正在补做 1/1 · 地域鬼王')
        rows = RolePlans(self.api).request('load', {})['results']['r']['rows']
        self.assertEqual(rows['d3']['label'], '已完成')
        self.assertEqual(rows['d6']['label'], '未完成')

    def test_plan_log_reopens_and_follows_day_binding_and_cursor(self):
        from plugin_manager import PluginManager
        self.save('check')
        folder = self.p.log_folder
        folder.mkdir(parents=True, exist_ok=True)
        worker = PluginManager(self.api._root)
        worker._log_path = folder / 'manual.jsonl'
        worker._task.update(active=True,role_id='r')
        worker._log('manual')
        worker.plan_binding = self.p.binding(self.role)
        worker._log('first')
        restored = RolePlans(self.api)
        data = restored.request('detail', {'role':'r'})
        self.assertEqual([x['text'] for x in data['logs']], ['first'])
        worker._log('second')
        data = restored.request('detail', {'role':'r','after':1,'token':data['token']})
        self.assertEqual([x['text'] for x in data['logs']], ['second'])
        with patch('role_plans.checklist.bucket', return_value='2099-01-01'):
            self.assertEqual(restored.request('detail',{'role':'r'})['logs'], [])
        self.role['short_id'] += 1
        with self.assertRaises(ValueError):
            restored.request('detail',{'role':'r'})

    def test_error_context_survives_wait_clear_and_restart(self):
        from io import BytesIO
        from zipfile import ZipFile
        from plugin_manager import PluginManager
        from role_plans import write_error_bundle
        self.save('check')
        self.p.log_folder.mkdir(parents=True, exist_ok=True)
        worker = PluginManager(self.api._root)
        worker._log_path = self.p.log_folder / 'manual.jsonl'
        worker._task.update(active=True,role_id='r',phase='running')
        worker.plan_binding = self.p.binding(self.role)
        worker._process = proc = object()
        def send(kind, **fields):
            self.assertTrue(worker._runtime(proc, dict(version=1,event=kind,**fields)))
        send('plan', task='庭院事务', steps=[dict(index=1,label='进入事务')])
        send('step', index=1, total=1, label='进入事务',status='running')
        send('page',page='home',page_label='庭院')
        worker._log('点击事务 @ (690, 340)')
        send('action',action='打开事务')
        send('wait', targets=[dict(page='daily',label='事务页')],message='等事务')
        send('page',page=None,page_label='')
        send('wait',targets=[],message='')
        send('error',message='等待超时')
        worker._log('等待超时','错误')
        worker._log('任务失败','错误')
        logs = RolePlans(self.api).request('detail', {'role':'r'})['logs']
        logs.append(dict(role_id='other',text='其他角色的错误',level='错误',time='10:00:00'))
        buf = BytesIO()
        write_error_bundle(self.api._root,buf,'r',logs)
        with ZipFile(buf) as z:
            report = z.read('错误日志.txt').decode('utf-8-sig')
            self.assertEqual(report.count('运行现场'), 1)
            for text in ['第 1 步 · 进入事务','庭院 → 未识别页面','最近等待  事务页',
                         '最近操作  打开事务','(690, 340)','等待超时','任务失败']:
                self.assertIn(text,report)
            self.assertNotIn('其他角色',report)
            full = z.read('今日运行日志.txt').decode('utf-8-sig')
            self.assertNotIn('运行现场',full)
            self.assertNotIn('其他角色',full)

    def test_error_bundle_filters_missing_and_shared_screenshots(self):
        from io import BytesIO
        from zipfile import ZipFile
        from role_plans import write_error_bundle
        folder = self.p.log_folder
        folder.mkdir(parents=True, exist_ok=True)
        out = folder.parent / 'out'
        out.mkdir()
        for n in (1,2):
            (out/f'fail_test_{n}.png').write_bytes(bytes.fromhex('89504e470d0a1a0a'))
        (folder/'other.jsonl').write_text(json.dumps(dict(role_id='b',text='fail_test_2.png')))
        logs = [dict(time='10:00:00',level='错误',text=f'fail_test_{n}.png') for n in (1,1,2,3)]
        buf = BytesIO()
        self.assertEqual(write_error_bundle(self.api._root,buf,'r',logs),dict(included=1,skipped=2))
        with ZipFile(buf) as z:
            self.assertEqual(z.namelist(),['截图/fail_test_1.png','错误日志.txt','今日运行日志.txt'])
            self.assertIn('多个角色', z.read('错误日志.txt').decode('utf-8'))

    def test_launch_never_runs_plan(self):
        self.p.request('assign',dict(scheme='full',roles=['r'],mode='auto'))
        for planner in (self.p,RolePlans(self.api)):
            with patch.object(self.api,'_checklist_request') as read:
                self.assertFalse(planner.request('tick',{})['active'])
                planner.request('start',dict(role='r'))
                self.state['stamp']+=1
                self.assertFalse(planner.request('tick',{})['active'])
                planner.request('tick',{})
                read.assert_not_called()
        self.api._plugins.start.assert_not_called()

    def test_explicit_launch_waits_for_matching_window(self):
        self.p.request('assign',dict(scheme='light',roles=['r'],mode='auto'))
        self.api._state=lambda rid:{}
        self.api._start=Mock(return_value=[dict(starting=True)])
        self.p.request('launch',dict(role='r'))
        request=self.api._start.call_args.args[0]['request_id']
        self.api._launch_status['r']=dict(phase='starting',request_id=request)
        self.tick()
        self.api._plugins.start.assert_not_called()
        self.api._state=lambda rid:self.state
        self.api._launch_status['r']['phase']='ready'
        self.tick()
        self.tick()
        self.assertEqual(self.job['action'],'gift_claim')

    def test_replaced_launch_stops(self):
        self.p.request('assign',dict(scheme='light',roles=['r'],mode='auto'))
        self.api._state=lambda rid:{}
        self.api._start=Mock(return_value=[dict(starting=True)])
        self.p.request('launch',dict(role='r'))
        self.api._launch_status['r']=dict(phase='ready',request_id='another')
        self.assertTrue(self.tick()['finished'])
        self.api._plugins.start.assert_not_called()

    def test_cancel_before_detection(self):
        self.save()
        self.p.request('cancel',{})
        self.p.request('tick',{})
        self.api._plugins.start.assert_not_called()

    def tick(self):
        self.p.sessions['r']['due'] = 0
        self.p.tick()
        return self.p.sessions['r']

    def test_sequential_and_recheck(self):
        self.api._checklist_request=Mock(wraps=self.api._checklist_request)
        self.save()
        self.assertIn('补做',self.tick()['message'])
        self.assertEqual(self.job['action'],'gift_claim')
        self.tick()
        self.assertEqual(self.api._plugins.start.call_count,1)
        self.job.update(active=False,phase='success')
        self.doc['observations']['d3']['status']='done'
        self.tick()
        self.assertEqual(self.job['action'],'auto')
        self.assertEqual(self.api._checklist_request.call_count,1)
        self.tick()
        self.assertEqual(self.job['action'],'auto')
        self.job.update(active=False,phase='success')
        self.tick()
        self.assertIn('仍有未完成',self.tick()['message'])
        self.assertEqual(self.api._checklist_request.call_count,2)
        self.tick()
        self.assertEqual(self.api._plugins.start.call_count,2)

    def finish_job(self, phase='success'):
        self.job.update(active=False,phase=phase)
        return self.tick()

    def test_defer_error_until_other_tasks_and_retry_once(self):
        self.save()
        self.tick()
        self.finish_job('error')
        self.assertEqual(self.job['action'],'recover_home')
        self.finish_job()
        self.assertEqual(self.job['action'],'auto')
        self.doc['observations']['d6']['status']='done'
        self.finish_job()
        self.assertIn('正在重试',self.tick()['message'])
        self.assertEqual(self.job['action'],'gift_claim')
        self.finish_job('error')
        self.assertTrue(self.tick()['finished'])
        self.assertEqual(self.tick()['rows']['d3']['label'],'重试失败')
        self.assertEqual(self.api._plugins.start.call_count,4)
        restored=RolePlans(self.api).request('load',{})['results']['r']
        self.assertEqual(restored['rows']['d3']['label'],'重试失败')
        self.assertTrue(restored['failed'])
        self.assertFalse(restored['done'])

    def test_multiple_errors_retry_in_order_without_loop(self):
        self.save()
        self.tick()
        for action in ['gift_claim','auto']:
            self.assertEqual(self.job['action'],action)
            self.finish_job('error')
            self.assertEqual(self.job['action'],'recover_home')
            self.finish_job()
        self.tick()
        self.assertEqual(self.job['action'],'gift_claim')
        self.finish_job('error')
        self.assertEqual(self.job['action'],'recover_home')
        self.finish_job()
        self.assertEqual(self.job['action'],'auto')
        self.finish_job()
        final = self.tick()
        self.assertTrue(final['finished'])
        self.assertEqual(final['rows']['d3']['label'],'重试失败')
        self.assertEqual(final['rows']['d6']['label'],'复查失败')
        self.assertEqual(self.api._plugins.start.call_count,7)

    def test_completed_during_error_is_not_retried(self):
        self.save()
        self.tick()
        self.finish_job('error')
        self.finish_job()
        for row in self.doc['observations'].values():
            row['status']='done'
        self.finish_job()
        self.assertTrue(self.tick()['checked_ok'])
        self.assertEqual(self.api._plugins.start.call_count,3)

    def test_local_retry_success_is_saved(self):
        self.p.request('save',dict(role='r',mode='auto',tasks=['mail_claim']))
        self.p.request('start',dict(role='r'))
        self.tick()
        self.finish_job('error')
        self.finish_job()
        self.assertIn('正在重试',self.tick()['message'])
        self.finish_job()
        self.assertTrue(self.tick()['checked_ok'])
        self.assertEqual(self.tick()['rows']['mail_claim']['label'],'今日已运行')
        self.assertEqual(self.api._plugins.start.call_count,3)

    def test_recovery_error_preserves_game(self):
        self.save()
        self.tick()
        self.finish_job('error')
        self.assertTrue(self.finish_job('error')['finished'])
        self.assertIn('保留现场',self.tick()['message'])
        self.assertEqual(self.api._plugins.start.call_count,2)

    def test_other_job_cannot_trigger_retry(self):
        self.save()
        self.tick()
        self.job['started_at'] += 1
        self.assertTrue(self.finish_job('error')['finished'])
        self.assertEqual(self.api._plugins.start.call_count,1)

    def test_only_check_and_reload(self):
        self.save('check')
        self.assertEqual(self.tick()['rows']['d3']['label'],'未完成')
        self.api._plugins.start.assert_not_called()
        self.assertEqual(RolePlans(self.api).plans,self.p.plans)

    def test_independent_roster_and_home(self):
        self.assertFalse(self.p.request('load',{})['plans'])
        self.p.request('add',dict(roles=['r'],group='一队',scheme='basic'))
        self.p.request('move',dict(roles=['r'],group='二队'))
        self.assertNotIn('group',self.role)
        self.assertEqual(RolePlans(self.api).plans['r']['group'],'二队')
        self.api._plugin_summary=lambda:dict(items=[dict(id='daily_assistant',enabled=True,version='0.4.13')],task=self.job)
        self.p.request('daily',dict(role='r'))
        self.tick()
        self.assertEqual(self.job['action'],'enter_home')
        self.job.update(active=False,phase='success')
        self.tick()
        self.assertEqual(self.job['action'],'mail_claim')
        self.p.request('cancel',{})
        self.p.request('remove',dict(roles=['r']))
        self.assertFalse(RolePlans(self.api).plans)

    def prepare_batch(self):
        a=self.api
        a._roles=lambda:[dict(self.role,id=k,short_id=100+i) for i,k in enumerate('abc')]
        a._state=lambda rid:{}
        a._plugin_summary=lambda:dict(items=[dict(id='daily_assistant',enabled=True,version='0.4.15')],task=dict(active=False))
        for rid in 'abc':
            a._plan_workers[rid]=Mock()
            a._plan_workers[rid].status.return_value=dict(task=dict(active=False))
        a._single_start=Mock(return_value={'starting':True})
        self.p.request('assign',dict(scheme='basic',roles=list('abc'),mode='auto'))

    def test_batch_limit_failure_and_cancel(self):
        self.prepare_batch()
        response=self.p.request('batch',dict(roles=list('abca'),limit=1))
        self.assertEqual(response['running'],['a'])
        self.assertEqual(response['queued'],['b','c'])
        self.api._single_start.side_effect=[ValueError('启动失败'),{}]
        response=self.p.request('tick',{})
        self.assertTrue(response['results']['b']['failed'])
        self.assertEqual(response['running'],['c'])
        self.assertFalse(self.p.request('cancel',{})['active'])

    def test_batch_skips_completed_and_cancel_does_not_launch(self):
        self.prepare_batch()
        import task_checklist
        self.p.checks['a','1:100',task_checklist.bucket('daily')]=('today',
            {k:dict(label='已完成') for k in self.p.schemes['basic']['tasks']})
        response=self.p.request('batch',dict(roles=list('abc'),limit=1))
        self.assertEqual(response['running'],['b'])
        self.assertEqual(response['queued'],['c'])
        self.p.request('cancel',{})
        self.p.request('tick',{})
        self.api._single_start.assert_called_once()

    def test_close_only_owned_matching_window(self):
        import task_checklist
        self.api._launch_status['r']=dict(phase='ready',request_id='mine')
        session=dict(token=(12,self.state['stamp'],task_checklist.bucket('daily')),message='',close_after=True)
        with patch('window_layout.act') as close:
            self.p._close_completed('r',session)
            self.p._close_completed('r',dict(session,owned='other'))
            close.assert_not_called()
            self.p._close_completed('r',dict(session,owned='mine'))
            close.assert_called_once()
            self.assertTrue(close.call_args.kwargs['close'])

    def test_parallel_roles(self):
        a=self.api
        a._roles=lambda:[self.role,dict(self.role,id='b',short_id=777)]
        a._state=lambda rid: self.state if rid=='r' else dict(pid=34,stamp=200)
        a._app.process_stamp=lambda pid: self.state['stamp'] if pid==12 else 200
        a._plugin_summary=lambda:dict(items=[dict(id='daily_assistant',enabled=True,version='0.4.14')],task=dict(active=False))
        a._plugins.status.side_effect=lambda:dict(task=dict(active=False))
        b=a._plan_workers['b']=Mock()
        task=dict(active=False)
        b.status.side_effect=lambda:dict(task=task)
        b.start.side_effect=lambda *args: task.update(active=True,started_at=7) or dict(task=task)
        self.p.request('assign',dict(scheme='basic',roles=['r','b'],mode='auto'))
        self.p.request('daily',dict(role='r'))
        self.p.request('daily',dict(role='b'))
        self.p.tick()
        self.assertTrue(task['active'] and self.job['active'])
        self.assertEqual(b.start.call_args.args[1]['target']['pid'],34)
        self.assertEqual(a._plugins.start.call_args.args[1]['target']['pid'],12)
        with self.assertRaises(ValueError):
            self.p.request('daily',dict(role='b'))
        self.assertEqual(self.p.request('cancel',dict(role='b'))['running'],['r'])
        b.stop.assert_called_once()
        a._plan_workers['r'].stop.assert_not_called()

    def test_shared_scheme(self):
        self.api._roles=lambda:[self.role,dict(self.role,id='b',short_id=777)]
        self.p.request('assign',dict(scheme='basic',roles=['r','b'],mode='check'))
        self.p.request('scheme',dict(scheme='basic',name='基础修改',tasks=['d6']))
        reloaded=RolePlans(self.api)
        for plan in reloaded.plans.values():
            self.assertEqual(reloaded.schemes[plan['scheme']]['tasks'],['d6'])
        self.assertEqual(len(reloaded.plans),2)
        with self.assertRaises(ValueError):
            self.p.request('assign',dict(scheme='light',roles=['r','bad'],mode='auto'))
        self.assertEqual(self.p.plans,reloaded.plans)

    def test_original_login_plan(self):
        with self.p.database() as db:
            db.execute('INSERT INTO plans VALUES(?,?)', ('r',json.dumps(dict(
                mode='check', tasks=['d6','d3'], binding='1:12345678'))))
        planner=RolePlans(self.api)
        self.assertEqual(planner.plans['r']['mode'],'check')
        key=planner.plans['r']['scheme']
        self.assertEqual(planner.schemes[key]['tasks'],['d6','d3'])
        planner.request('scheme',dict(scheme=key,name='迁移测试',tasks=['d6']))
        self.assertEqual(RolePlans(self.api).schemes[key]['tasks'],['d6'])

    def test_local_history(self):
        self.p.request('assign',dict(scheme='light',roles=['r'],mode='auto'))
        self.doc['observations']['d3']['status']='done'
        self.p.request('start',dict(role='r'))
        self.tick()
        self.assertEqual(self.job['action'],'mail_claim')
        self.job.update(active=False,phase='success')
        self.tick()
        self.p=RolePlans(self.api)
        self.p.request('start',dict(role='r'))
        self.assertEqual(self.tick()['rows']['mail_claim']['label'],'今日已运行')
        self.assertEqual(self.api._plugins.start.call_count,1)

    def test_mismatch(self):
        self.doc['role']['short_id']+=1
        self.save()
        self.assertIn('等待',self.tick()['message'])
        self.api._plugins.start.assert_not_called()

    def test_stop(self):
        self.save()
        self.tick()
        self.job.update(active=False,phase='stopped')
        self.assertTrue(self.tick()['finished'])
        self.tick()
        self.assertEqual(self.api._plugins.start.call_count,1)

    def test_unknown_and_done(self):
        self.doc['observations']={'d3':dict(status='done')}
        self.save()
        for _ in range(4):
            self.tick()
        self.api._plugins.start.assert_not_called()

    def test_closed_day_and_invalid_task(self):
        self.assertEqual(evaluate(['guild_kirin'],{'guild_kirin':dict(status='todo')},5)[1],[])
        with self.assertRaises(ValueError):
            self.p.request('save',dict(role='r',mode='auto',tasks=['w8']))
        self.save('off')
        self.assertFalse(self.p.sessions)
