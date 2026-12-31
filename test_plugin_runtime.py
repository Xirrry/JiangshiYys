"""结构化运行事件归并回归；只使用内存进程，不连接游戏、不清理文件。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from plugin_manager import PluginManager, RUNTIME_EVENT_LIMIT, RUNTIME_STEP_LIMIT, _empty_execution
from test_plugin_worker_lifecycle import FakeProcess, event


class PluginRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run_root = ROOT / "test-results" / "plugin-runtime-tests" / uuid4().hex

    def setUp(self):
        self.root = self.run_root / self._testMethodName
        catalog = self.root / "plugin_packages"
        catalog.mkdir(parents=True, exist_ok=True)
        (catalog / "catalog.json").write_text(json.dumps({"schema_version": 1, "plugins": [{
            "id": "daily_assistant", "name": "离线状态测试", "version": "0.2.0",
            "package": "offline.zip", "sha256": "0" * 64}]}), encoding="utf-8")
        payload = self.root / "plugins" / "daily_assistant" / "versions" / "offline" / "payload"
        (payload / "tools").mkdir(parents=True, exist_ok=True)
        (payload / "tools" / "plugin_worker.py").write_text("raise AssertionError('no execution')\n", encoding="utf-8")
        (self.root / "data").mkdir(parents=True, exist_ok=True)
        (self.root / "data" / "plugins.json").write_text(json.dumps({"schema_version": 1, "plugins": {
            "daily_assistant": {"version": "0.2.0", "enabled": True,
                                "path": payload.parent.relative_to(self.root).as_posix()}}}), encoding="utf-8")
        self.manager = PluginManager(self.root)
        self.proc = FakeProcess(returncode=0)
        self.manager._process = self.proc
        self.manager._task.update(active=True, phase="running")

    def send(self, kind, **fields):
        payload = {"version": 1, "event": kind, **fields}
        self.assertTrue(self.manager._runtime(self.proc, payload), payload)
        return payload

    def execution(self):
        return self.manager.status()["task"]["execution"]

    def plan(self):
        self.send("plan", task="领取邮件", steps=[{"index": 1, "label": "打开邮箱"},
                                                {"index": 2, "label": "领取奖励"}])

    def waiting(self):
        self.send("wait", targets=[{"page": "user.custom.mail", "label": "自定义邮箱页"}], message="等待邮箱")

    def test_old_worker_keeps_unavailable_and_log_cursor(self):
        self.proc.stdout.lines = [event("log", {"text": "旧版工作进程", "level": "信息"}),
                                  event("page", "庭院"), event("done", "success")]
        self.manager._read_worker(self.proc)
        status = self.manager.status()
        self.assertFalse(status["task"]["execution"]["available"])
        self.assertEqual(status["task"]["page"], "庭院")
        self.assertEqual(status["runtime_events"], [])
        self.assertEqual(status["cursor"], 1)
        self.assertEqual(status["task"]["phase"], "success")

    def test_custom_page_and_unknown_frame_clear_actual_page_and_skin(self):
        self.send("page", page="user.skin page.123", page_label="用户采集的庭院", skin="自定义皮肤", score=.95)
        self.send("action", action="点击导航", page="next.page", element="next.button")
        self.assertEqual(self.execution()["actual_page"], "user.skin page.123")
        self.send("page", page=None, page_label="未识别页面", skin=None)
        execution = self.execution()
        self.assertIsNone(execution["actual_page"])
        self.assertIsNone(execution["skin"])
        self.assertEqual(execution["page_label"], "未识别页面")
        row = self.manager.status()["runtime_events"][-1]
        self.assertEqual(row["from_page"], "用户采集的庭院")
        self.assertEqual(row["to_page"], "未识别页面")

    def test_waiting_is_cleared_by_step_action_and_finish(self):
        self.plan()
        for kind, fields in [("step", {"index": 1, "total": 2, "label": "打开邮箱", "status": "running"}),
                             ("action", {"action": "点击领取"}),
                             ("finish", {"outcome": "success", "message": "当前阶段完成"})]:
            with self.subTest(kind=kind):
                self.waiting()
                self.send(kind, **fields)
                self.assertEqual(self.execution()["waiting_for"], [])
        self.assertTrue(self.manager.status()["task"]["active"])
        self.assertEqual(self.manager.status()["task"]["phase"], "running")

    def test_new_phase_and_new_plan_do_not_leave_old_steps_highlighted(self):
        self.plan()
        self.send("step", index=2, total=2, label="领取奖励", status="success")
        self.waiting()
        self.send("phase", label="归位阶段", message="进入图鉴后返回")
        execution = self.execution()
        self.assertEqual(execution["steps"], [])
        self.assertIsNone(execution["current_step"])
        self.assertEqual(execution["waiting_for"], [])
        self.assertEqual(execution["task"], "归位阶段")
        self.send("plan", task="下一阶段", steps=[{"index": 1, "label": "下一步"}])
        self.assertEqual(self.execution()["steps"], [{"index": 1, "label": "下一步", "status": "pending"}])

    def test_step_status_updates_without_duplicate_rows(self):
        self.plan()
        self.send("step", index=1, total=2, label="打开邮箱", status="running")
        self.send("step", index=1, total=2, label="打开邮箱", status="success")
        self.send("step", index=2, total=2, label="领取奖励", status="skipped")
        execution = self.execution()
        self.assertEqual(len(execution["steps"]), 2)
        self.assertEqual([row["status"] for row in execution["steps"]], ["success", "skipped"])
        self.assertEqual(execution["current_step"], 2)

    def test_long_flow_keeps_a_bounded_list_and_its_current_node(self):
        self.send("plan", task="长流程", steps=[{"index": i, "label": f"节点{i}"}
                                                  for i in range(1, RUNTIME_STEP_LIMIT + 1)])
        for index in range(101, 205):
            self.send("step", index=index, total=1000, label=f"节点{index}", status="running")
        self.send("step", index=1, total=1000, label="循环回首节点", status="running")
        execution = self.execution()
        self.assertEqual(len(execution["steps"]), RUNTIME_STEP_LIMIT)
        self.assertEqual(execution["current_step"], 1)
        self.assertTrue(any(row["index"] == 1 and row["label"] == "循环回首节点"
                            for row in execution["steps"]))

    def test_finish_during_stop_does_not_claim_the_process_has_stopped(self):
        self.proc.returncode = None
        with patch("plugin_manager.threading.Thread"):
            self.manager.stop("daily_assistant")
        self.send("finish", outcome="success", message="当前阶段完成")
        status = self.manager.status()
        self.assertTrue(status["task"]["active"])
        self.assertEqual(status["task"]["phase"], "stopping")
        self.assertEqual(status["task"]["execution"]["stage"], "stopping")

    def test_stopping_is_not_changed_back_to_running(self):
        self.proc.returncode = None
        with patch("plugin_manager.threading.Thread"):
            self.manager.stop("daily_assistant")
        self.send("phase", label="清理阶段", message="正在清理")
        self.waiting()
        self.send("step", index=1, total=1, label="清理", status="running")
        status = self.manager.status()
        self.assertTrue(status["task"]["active"])
        self.assertEqual(status["task"]["phase"], "stopping")
        self.assertEqual(status["task"]["execution"]["stage"], "stopping")
        self.assertEqual(status["task"]["execution"]["waiting_for"], [])

    def test_finish_and_error_do_not_claim_the_worker_has_exited(self):
        self.waiting()
        self.send("error", message="目标窗口已退出")
        self.send("finish", outcome="error", message="任务失败")
        status = self.manager.status()
        self.assertTrue(status["task"]["active"])
        self.assertEqual(status["task"]["phase"], "running")
        self.assertEqual(status["task"]["execution"]["last_error"], "目标窗口已退出")
        self.assertEqual(status["task"]["execution"]["stage"], "error")
        self.assertEqual(status["task"]["execution"]["waiting_for"], [])

    def test_history_reconnect_is_bounded_and_independent_of_logs(self):
        self.manager._log("普通日志")
        cursor = self.manager.status()["cursor"]
        for index in range(RUNTIME_EVENT_LIMIT + 5):
            self.send("page", page=f"custom.{index}", page_label=f"页面{index}")
        status = self.manager.status(after=cursor)
        self.assertEqual(status["cursor"], cursor)
        self.assertEqual(status["logs"], [])
        self.assertEqual(len(status["runtime_events"]), RUNTIME_EVENT_LIMIT)
        self.assertEqual(status["runtime_events"][0]["seq"], 6)
        self.assertEqual(status["runtime_events"][-1]["seq"], RUNTIME_EVENT_LIMIT + 5)
        self.assertEqual(status["runtime_events"], self.manager.status(after=99999)["runtime_events"])
        self.assertNotIn("runtime_events", status["task"])
        self.assertNotIn("runtime_events", status["task"]["execution"])

    def test_status_and_input_are_detached_snapshots(self):
        payload = self.send("plan", task="邮件", steps=[{"index": 1, "label": "领取"}])
        payload["steps"][0]["label"] = "外部修改"
        first = self.manager.status()
        first["task"]["execution"]["steps"][0]["label"] = "修改快照"
        first["runtime_events"][0]["message"] = "修改历史"
        second = self.manager.status()
        self.assertEqual(second["task"]["execution"]["steps"][0]["label"], "领取")
        self.assertEqual(second["runtime_events"][0]["message"], "任务：邮件")

    def test_rejected_payloads_do_not_change_state_or_cursor(self):
        self.plan()
        invalid = [None, [], {}, {"version": True, "event": "error", "message": "错误"},
                   {"version": 2, "event": "error", "message": "错误"},
                   {"version": 1, "event": "arbitrary", "message": "错误"},
                   {"version": 1, "event": "error", "message": "错误", "extra": "未知字段"},
                   {"version": 1, "event": "error", "message": "x" * 1001},
                   {"version": 1, "event": "error", "message": "x\x00y"},
                   {"version": 1, "event": "plan", "task": "x", "steps": [{"index": 1, "label": "x"}] * 2},
                   {"version": 1, "event": "plan", "task": "x", "steps": [{"index": i + 1, "label": "x"} for i in range(RUNTIME_STEP_LIMIT + 1)]},
                   {"version": 1, "event": "step", "index": True, "total": 1, "label": "x", "status": "running"},
                   {"version": 1, "event": "step", "index": 2, "total": 1, "label": "x", "status": "running"},
                   {"version": 1, "event": "page", "page": ["home"], "page_label": "庭院"},
                   {"version": 1, "event": "page", "page": "x" * 129, "page_label": "庭院"},
                   {"version": 1, "event": "page", "page": "home", "page_label": "庭院", "score": float("nan")},
                   {"version": 1, "event": "page", "page": "home", "page_label": "庭院", "score": 10 ** 400},
                   {"version": 1, "event": "page", "page": "home", "page_label": "庭院", "score": True},
                   {"version": 1, "event": "wait", "targets": [{"page": "home"}], "message": "等待"},
                   {"version": 1, "event": "finish", "outcome": {}, "message": "完成"}]
        before = self.manager.status()
        for payload in invalid:
            with self.subTest(payload_type=type(payload).__name__):
                self.assertFalse(self.manager._runtime(self.proc, payload))
                self.assertEqual(self.manager.status(), before)

    def test_combined_payload_size_is_bounded(self):
        payload = {"version": 1, "event": "plan", "task": "大计划",
                   "steps": [{"index": i + 1, "label": "😀" * 160} for i in range(RUNTIME_STEP_LIMIT)]}
        self.assertFalse(self.manager._runtime(self.proc, payload))
        self.assertFalse(self.execution()["available"])

    def test_old_process_cannot_pollute_any_current_state_or_logs(self):
        self.plan()
        before = self.manager.status()
        old = FakeProcess([event("runtime", {"version": 1, "event": "page", "page": "old", "page_label": "旧页面"}),
                           event("page", "旧页面"), event("log", {"text": "旧进程日志"}),
                           "旧进程非JSON输出\n", event("done", "error")], returncode=0)
        self.assertFalse(self.manager._runtime(old, {"version": 1, "event": "error", "message": "旧错误"}))
        self.manager._read_worker(old)
        self.assertEqual(self.manager.status(), before)
        self.assertIs(self.manager._process, self.proc)

    def test_new_start_resets_execution_and_history_but_not_log_cursor(self):
        self.plan()
        self.manager._log("保留普通日志")
        cursor = self.manager.status()["cursor"]
        self.manager._process = None
        self.manager._task.update(active=False, phase="success")
        replacement = FakeProcess(returncode=0)
        job = {"role_id": "offline", "action": "mail_claim", "target": {"hwnd": 1, "pid": 2}}
        with patch("plugin_manager.subprocess.Popen", return_value=replacement), patch("plugin_manager.threading.Thread"):
            status = self.manager.start("daily_assistant", job)
        self.assertEqual(status["task"]["execution"], _empty_execution())
        self.assertEqual(status["runtime_events"], [])
        self.assertEqual(status["cursor"], cursor)
        self.proc = replacement
        self.send("phase", label="新任务", message="启动")
        self.assertEqual(self.manager.status()["runtime_events"][0]["seq"], 1)

    def test_runtime_success_cannot_hide_nonzero_process_exit(self):
        self.proc.returncode = 9
        self.proc.stdout.lines = [event("runtime", {"version": 1, "event": "finish", "outcome": "success", "message": "当前阶段完成"}),
                                  event("done", "success")]
        self.manager._read_worker(self.proc)
        status = self.manager.status()
        self.assertFalse(status["task"]["active"])
        self.assertEqual(status["task"]["phase"], "error")
        self.assertEqual(status["task"]["execution"]["stage"], "error")
        self.assertTrue(status["task"]["execution"]["last_error"])

    def test_deeply_nested_message_is_ignored_before_valid_state_and_completion(self):
        deep = '[' * 10000 + '0' + ']' * 10000 + '\n'
        self.proc.stdout.lines = [deep,
            event("runtime", {"version": 1, "event": "phase", "label": "正常阶段", "message": "继续执行"}),
            event("done", "success")]
        self.manager._read_worker(self.proc)
        status = self.manager.status()
        self.assertEqual(status["task"]["phase"], "success")
        self.assertEqual(status["task"]["execution"]["task"], "正常阶段")
        self.assertEqual(status["cursor"], 0)

    def test_resistant_worker_clears_waiting_while_still_stopping(self):
        resistant = FakeProcess(error=OSError("离线读取失败"), resistant=True)
        self.proc = resistant
        self.manager._process = resistant
        self.waiting()
        self.manager._read_worker(resistant)
        status = self.manager.status()
        self.assertTrue(status["task"]["active"])
        self.assertEqual(status["task"]["phase"], "stopping")
        self.assertEqual(status["task"]["execution"]["stage"], "stopping")
        self.assertEqual(status["task"]["execution"]["waiting_for"], [])


if __name__ == "__main__":
    unittest.main()
