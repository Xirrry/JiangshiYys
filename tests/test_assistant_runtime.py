"""Queue regression tests with synthetic PID creation times and no game processes."""
from _project import ROOT
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import assistant_runtime as ar
from plugin_manager import PluginManager
from task_checklist import bucket


def row(key, members, actions=('six',)):
    return dict(id=key, members=[dict(key=x, name=x) for x in members],
                tasks=[dict(action=x, rounds=3) for x in actions])


class FakeWorker:
    def __init__(self, *args, **kwargs):
        self.task = dict(active=False)
    def start(self, plugin, job):
        self.job = job
        self.task.update(active=True,action=job['action'])
    def stop(self, plugin):
        self.task.update(active=False,phase='stopped')
    def task_snapshot(self):
        return self.task


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        manager = PluginManager(root)
        items = [dict(id='daily_assistant',enabled=True,version='0.4.45')]
        self.states = {x:dict(pid=n,stamp=100+n) for n,x in enumerate('abcd',1)}
        self.api = SimpleNamespace(_root=root,_lock=threading.RLock(),_updating=False,
            _plugin_service=lambda:manager, _plugin_summary=lambda:dict(items=items,task={'active':False}),
            _require_data_access=lambda:None,_roles=lambda:[dict(id=k) for k in self.states],
            _state=lambda k:self.states[k],_running=lambda s:bool(s.get('pid')),
            _launch_status={},_plan_workers={},_plan_targets={},_single_start=Mock(return_value={}),
            _app=SimpleNamespace(process_stamp=lambda pid:pid+100),_note=Mock())
        self.runtime=rt=ar.AssistantRuntime(self.api)
        self.api._assistant_runtime=rt
        self.addCleanup(rt.shutdown)
        self.addCleanup(patch.stopall)
        patch.object(ar.plugin_manager,'PluginManager',FakeWorker).start()
        patch.object(ar.window_layout,'guarded_window',lambda s,fn:s['pid']+50).start()
        patch.object(ar.window_layout,'window_for',lambda pid:pid+50).start()
        rt.ensure=Mock()
        self.rt=rt
        self.ext='window:7:107:57'
        rt.inventory=Mock(return_value={self.ext:{}})

    def queue(self,*rows):
        self.rt.request(dict(op='save',revision=0,workspace=dict(rows=list(rows),boards=[],templates=[])))
        self.rt.request(dict(op='start',revision=1,ids=[r['id'] for r in rows]))
        return list(self.rt.jobs.values())

    def test_realm_random_is_opt_in(self):
        for action in ('realm_2','realm_all','realm_4','realm_9_refresh'):
            self.assertEqual(ar.options(dict(action=action),False),dict(action=action))
            self.assertEqual(ar.options(dict(action=action,realm_random_opponent=True,
                                             guild_random_opponent=True),False),
                             dict(action=action,realm_random_opponent=True))

    def test_guild_random_per_role(self):
        rows=[row(i,['role:'+i],['guild_raid']) for i in ('a','b')]
        rows[0]['tasks'][0]['guild_random_opponent']=True
        for job in self.queue(*rows):
            self.rt.advance(job)
        self.assertIs(self.rt.workers['a'].job['guild_random_opponent'],True)
        self.assertNotIn('guild_random_opponent',self.rt.workers['b'].job)

    def test_parameter_queue_is_per_role_and_copied(self):
        self.api._plugin_summary()['items'][0]['capabilities']=['custom_workflow','workflow_parameters','special']
        package=self.api._root/'data'/'plugin-data'/ar.PLUGIN/'custom_tasks'/('a'*64)/'package.yystask'
        package.parent.mkdir(parents=True)
        package.write_bytes(b'offline stub')
        rows=[row(i,['role:'+i],['custom_parameters']) for i in ('a','b')]
        for r,n in zip(rows,[3,7]):
            r['tasks'][0].update(digest='a'*64,parameters={'repeat.count':n})
        jobs=self.queue(*rows)
        self.rt.workspace['rows'][0]['tasks'][0]['parameters']['repeat.count']=6
        for j in jobs:
            self.rt.advance(j)
        for key,count in [('a',3),('b',7)]:
            self.assertEqual(self.rt.workers[key].job['action'],'custom_workflow')
            self.assertEqual(self.rt.workers[key].job['parameters'],{'repeat.count':count})

    def test_no_parameter_loss_or_unknown_nested_parameters(self):
        for action,value in [('custom_workflow',3),('custom_parameters',{}),('custom_parameters',[3])]:
            with self.assertRaises(ValueError):
                ar.options(dict(action=action,digest='a'*64,parameters={'repeat.count':value}),False)

    def test_only_daily_capped_and_pair_waits_for_both(self):
        rt=self.rt
        rt.daily.limit=1
        rt.daily.sessions['a']=dict(token=(1,101,'today'))
        jobs=self.queue(row('x',['role:b']),row('y',['role:c']),row('z',['role:a',self.ext],['pact']))
        for j in jobs:rt.advance(j)
        self.assertEqual([j['state'] for j in jobs],['running','running','queued'])
        self.assertFalse(rt.occupies('a',self.states['a']))
        rt.daily.sessions.clear()
        rt.advance(jobs[2])
        self.assertEqual(rt.workers['z'].job['member']['hwnd'],57)
        self.assertTrue(rt.occupies('a',self.states['a']))
        self.assertTrue(rt.occupies('other',dict(pid=7,stamp=107)))

    def test_exit_stops_active_and_queued_jobs(self):
        from desktop_api import DesktopApi
        j,k=self.queue(row('x',['role:a']),row('y',['role:b']))
        self.rt.advance(j)
        DesktopApi._stop_assistant(self.api)
        self.assertFalse(self.rt.workers['x'].task['active'])
        self.assertEqual((j['state'],k['state']),('stopped','stopped'))
        with self.assertRaises(ValueError):
            self.rt.request(dict(op='start',revision=1,ids=['y']))

    def test_reverse_conflict_and_cancellation(self):
        j,=self.queue(row('a',['role:a']))
        self.rt.advance(j)
        daily=self.rt.daily
        daily.sessions['a']=dict(day=bucket('daily'),queued=True,close_after=False)
        daily._pump()
        self.assertTrue(daily.sessions['a']['queued'])
        self.rt.stop(j)
        self.assertTrue(self.rt.occupies('a',self.states['a']))
        self.rt.advance(j)
        self.assertFalse(self.rt.occupies('a',self.states['a']))

    def test_auto_login_precedes_task(self):
        self.states['a']={}
        j,=self.queue(row('x',['role:a']))
        self.rt.advance(j)
        token=self.api._single_start.call_args.args[0]['request_id']
        self.api._launch_status['a']=dict(request_id=token,phase='ready')
        self.states['a']=dict(pid=1,stamp=101)
        self.rt.advance(j)
        self.assertEqual(j['action'],'enter_home')
        self.rt.workers['x'].task.update(active=False,phase='success')
        self.rt.advance(j)
        self.assertEqual(j['action'],'six')
        self.assertEqual(j['index'],0)

    def test_window_replaced_during_execution(self):
        j,=self.queue(row('x',[self.ext]))
        self.rt.advance(j)
        self.api._app.process_stamp=lambda p:999
        self.rt.advance(j)
        self.assertEqual(j['state'],'stopping')
        self.rt.advance(j)
        self.assertEqual(j['state'],'stopped')
        self.api._single_start.assert_not_called()

    def test_stale_external_never_launches(self):
        j,=self.queue(row('x',[self.ext]))
        self.rt.inventory.return_value={}
        with self.assertRaises(ValueError):self.rt.advance(j)
        self.api._single_start.assert_not_called()
        self.assertFalse(self.rt.workers)

    def test_failed_task_does_not_advance(self):
        j,=self.queue(row('x',['role:a'],['six','realm_all']))
        self.rt.advance(j)
        self.rt.workers['x'].task.update(active=False,phase='error')
        self.rt.advance(j)
        self.assertEqual((j['state'],j['index']),('error',0))

    def test_queue_progresses_without_view(self):
        del self.rt.ensure
        j,=self.queue(row('x',['role:a'],['six','guild_raid']))
        try:
            for action in ['six','guild_raid']:
                for _ in range(60):
                    w=self.rt.workers.get('x')
                    if w and w.task['action']==action:break
                    time.sleep(.05)
                else:self.fail(str(j))
                w.task.update(active=False,phase='success')
            self.rt.thread.join(4)
            self.assertEqual(j['state'],'done')
        finally:self.rt.shutdown()

    def test_restore_does_not_relaunch(self):
        j,=self.queue(row('x',['role:a']))
        restored=ar.AssistantRuntime(self.api)
        self.assertEqual(restored.request({})['jobs']['x']['state'],'stopped')
        self.assertIsNone(restored.thread)

    def test_invalid_params(self):
        for action in ('pact','six'):
            for n in (0,True,101):
                with self.assertRaises(ValueError):ar.options(dict(action=action,rounds=n),action=='pact')
        with self.assertRaises(ValueError):ar.options(dict(action='pact'),False)
        with self.assertRaises(ValueError):ar.options(dict(action='team_battle',floor=11),False)
        with self.assertRaises(ValueError):ar.options(dict(action='enter_home'),False)

    def test_progress_and_log_separation(self):
        a,b=self.queue(row('x',['role:a']),row('y',['role:b']))
        for job in [a,b]:
            w=PluginManager(self.api._root)
            w.plan_binding='special'
            w._task.update(active=True,role_id=job['run'],action='six')
            w._log_path=self.rt.daily.log_folder/'unused'
            w._log_path.parent.mkdir(exist_ok=True)
            w._log('已返回净佛刹，完成 2/3 轮，本轮耗时 42 秒')
            self.assertEqual(w.task_snapshot()['settled']['done'],2)
            logs=self.rt.request(dict(op='logs',run=job['run']))
            self.assertEqual([l['role_id'] for l in logs],[job['run']])

    def test_conflicting_revision_and_mutation(self):
        self.queue(row('x',['role:a']))
        for revision in (0,1):
            with self.assertRaises(ValueError):
                self.rt.request(dict(op='save',revision=revision,workspace=dict(rows=[],boards=[],templates=[])))


if __name__=='__main__':
    unittest.main()
