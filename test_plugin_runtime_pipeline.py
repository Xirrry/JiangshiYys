"""源任务事件经真实插件读取器归并；只用合成帧和内存进程。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
from uuid import uuid4

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "yys-daily-assistant"))

from plugin_manager import PluginManager, _valid_runtime
from test_plugin_worker_lifecycle import FakeProcess, event
from yys.engine import Step, TaskRunner
from yys.pages import Page, Element
from yys.replay import ReplayDevice
from yys.run_state import RunState
from yys.vision import Match
from yys.workflow import FlowDocument, FlowNode, WorkflowRunner


class RuntimePipelineTests(unittest.TestCase):
    def setUp(self):
        self.root = ROOT / "test-results" / "runtime-pipeline-tests" / uuid4().hex
        catalog = self.root / "plugin_packages"
        catalog.mkdir(parents=True, exist_ok=True)
        (catalog / "catalog.json").write_text(json.dumps({"schema_version": 1, "plugins": [{
            "id": "daily_assistant", "name": "运行状态测试", "version": "0.3.0",
            "package": "offline.zip", "sha256": "0" * 64}]}), encoding="utf-8")
        self.manager = PluginManager(self.root)

    def test_navigation_events_preserve_the_plan_and_only_observation_changes_page(self):
        frames = [np.full((540, 960, 3), value, dtype=np.uint8) for value in (1, 2)]
        device = ReplayDevice(frames)
        device.on_click = lambda x, y: 1
        registry = Mock()
        registry.current_skin = "测试庭院"
        registry.pages = {
            "home": Page("home", {"go": Element("go", click_region=(90, 90, 20, 20))},
                         links={"daily": ["go"]}),
            "daily": Page("daily", {}),
        }
        registry.detect.side_effect = lambda frame: ("home" if int(frame[0, 0, 0]) == 1 else "daily", {})
        registry.locate.return_value = Match(100, 100, 20, 20, 1.0)
        records = []
        runner = TaskRunner(device, registry=registry, out_dir=self.root / "frames",
                            interval=.001, log=lambda _: None, on_runtime=records.append)
        runner._gap = lambda: None
        report = runner.run({"name": "claim_daily", "steps": [
            Step(goto="daily", timeout=.5), Step(expect="daily", timeout=.5)]})
        self.assertTrue(report.ok, report.error)
        self.assertEqual(device.clicks, [(100, 100)])
        self.assertTrue(records)
        for record in records:
            self.assertTrue(_valid_runtime(record), record)

        proc = FakeProcess([*(event("runtime", record) for record in records), event("done", "success")],
                           returncode=0)
        self.manager._process = proc
        self.manager._task.update(active=True, phase="running")
        self.manager._read_worker(proc)
        status = self.manager.status()
        execution = status["task"]["execution"]
        self.assertEqual(status["task"]["phase"], "success")
        self.assertEqual(execution["actual_page"], "daily")
        self.assertEqual(execution["page_label"], "庭院事务页")
        self.assertEqual(execution["skin"], "测试庭院")
        self.assertEqual([row["status"] for row in execution["steps"]], ["success", "success"])
        self.assertEqual(execution["waiting_for"], [])
        action = next(row for row in status["runtime_events"] if row["event"] == "action")
        self.assertEqual(action["from_page"], "庭院")
        self.assertEqual(action["to_page"], "庭院")
        self.assertEqual(status["cursor"], 0)

    def test_long_real_error_is_bounded_but_still_reaches_the_status_panel(self):
        records = []
        state = RunState(records.append)
        state.emit("error", message="明确的任务失败原因。" * 300)
        self.assertEqual(len(records), 1)
        self.assertTrue(_valid_runtime(records[0]))
        self.assertEqual(len(records[0]["message"]), 1000)
        proc = FakeProcess(returncode=0)
        self.manager._process = proc
        self.manager._task.update(active=True, phase="running")
        self.assertTrue(self.manager._runtime(proc, records[0]))
        self.assertEqual(self.manager.status()["task"]["execution"]["last_error"], records[0]["message"])

    def test_editable_flow_waits_for_unknown_frame_and_emits_the_same_protocol(self):
        device = ReplayDevice([np.full((540, 960, 3), value, np.uint8) for value in (0, 1, 2)])
        registry = Mock()
        registry.current_skin = None
        registry.profiles = []
        registry.pages = {
            "home": Page("home", {"go": Element("go", click_region=(90, 90, 20, 20))}),
            "daily": Page("daily", {}),
        }
        registry.detect.side_effect = lambda frame: ({0: None, 1: "home", 2: "daily"}[int(frame[0, 0, 0])], {})
        registry.locate.return_value = Match(100, 100, 20, 20, 1.0)
        records, clock = [], [0.0]
        runner = TaskRunner(device, registry=registry, out_dir=self.root / "flow-frames",
                            interval=.001, log=lambda _: None, on_runtime=records.append)
        def sleep(seconds):
            clock[0] += seconds
            if clock[0] >= .1 and device.index == 0:
                device.index = 1
        runner.sleep = sleep
        device.on_click = lambda x, y: 2
        doc = FlowDocument("runtime_pipeline", "用户任务", start_id="condition", nodes=[
            FlowNode("condition", "确认庭院", "if_page", page="home", true_id="open", false_id="wrong"),
            FlowNode("open", "打开事务", "click", page="home", element="go", next_id="wait"),
            FlowNode("wait", "确认已进入事务", "wait_page", page="daily", next_id="end"),
            FlowNode("end", "完成", "end"),
            FlowNode("wrong", "不应执行的分支", "end"),
        ])
        report = WorkflowRunner(runner, clock=lambda: clock[0]).run(doc)
        self.assertTrue(report.ok, report.error)
        self.assertEqual(device.clicks, [(100, 100)])
        self.assertFalse(any(row["event"] == "node_start" and row["node_id"] == "wrong" for row in report.trace))
        for record in records:
            self.assertTrue(_valid_runtime(record), record)
        proc = FakeProcess([*(event("runtime", record) for record in records), event("done", "success")],
                           returncode=0)
        self.manager._process = proc
        self.manager._task.update(active=True, phase="running")
        self.manager._read_worker(proc)
        execution = self.manager.status()["task"]["execution"]
        self.assertEqual(execution["actual_page"], "daily")
        self.assertEqual(execution["waiting_for"], [])
        self.assertEqual([row["status"] for row in execution["steps"]],
                         ["success", "success", "success", "success", "pending"])


if __name__ == "__main__":
    unittest.main()
