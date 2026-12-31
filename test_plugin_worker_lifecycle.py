"""插件工作进程生命周期回归；所有进程和管道都是内存替身。"""
import json
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from plugin_manager import PluginManager


class FakeInput:
    def __init__(self, operations, broken=False):
        self.operations = operations
        self.broken = broken
        self.closed = False

    def write(self, text):
        self.operations.append(("write", text))
        if self.broken:
            raise BrokenPipeError("离线测试写管道失败")
        return len(text)

    def flush(self):
        self.operations.append(("flush", None))

    def close(self):
        self.closed = True
        self.operations.append(("close_stdin", None))


class FakeOutput:
    def __init__(self, operations, lines=(), error=None):
        self.operations = operations
        self.lines = lines
        self.error = error
        self.closed = False

    def __iter__(self):
        yield from self.lines
        if self.error is not None:
            raise self.error

    def close(self):
        self.closed = True
        self.operations.append(("close_stdout", None))


class FakeProcess:
    def __init__(self, lines=(), *, error=None, returncode=None, resistant=False,
                 broken_stdin=False, wait_gate=None):
        self.operations = []
        self.returncode = returncode
        self.resistant = resistant
        self.wait_gate = wait_gate
        self.stdin = FakeInput(self.operations, broken=broken_stdin)
        self.stdout = FakeOutput(self.operations, lines, error)

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.operations.append(("wait", timeout))
        if self.returncode is not None:
            return self.returncode
        if self.wait_gate is not None:
            entered, release = self.wait_gate
            self.wait_gate = None
            entered.set()
            if not release.wait(2):
                raise OSError("离线测试没有释放停止等待")
        if timeout is None:
            raise OSError("离线测试进程尚未退出")
        raise subprocess.TimeoutExpired("offline_plugin_worker", timeout)

    def terminate(self):
        self.operations.append(("terminate", None))
        if not self.resistant:
            self.returncode = -15

    def kill(self):
        self.operations.append(("kill", None))
        if not self.resistant:
            self.returncode = -9


def event(kind, payload):
    return json.dumps({"kind": kind, "payload": payload}, ensure_ascii=False) + "\n"


class PluginWorkerLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run_root = ROOT / "test-results" / "plugin-tests" / uuid4().hex / "worker-lifecycle"

    def setUp(self):
        self.root = self.run_root / self._testMethodName
        catalog = self.root / "plugin_packages"
        catalog.mkdir(parents=True, exist_ok=True)
        (catalog / "catalog.json").write_text(json.dumps({"schema_version": 1, "plugins": [{
            "id": "daily_assistant", "name": "离线进程测试", "description": "测试替身",
            "version": "0.2.0", "package": "offline.zip", "sha256": "0" * 64,
        }]}), encoding="utf-8")
        payload = self.root / "plugins" / "daily_assistant" / "versions" / "0.2.0-offline" / "payload"
        (payload / "tools").mkdir(parents=True, exist_ok=True)
        (payload / "tools" / "plugin_worker.py").write_text(
            'raise RuntimeError("offline lifecycle fixture must never be executed")\n', encoding="utf-8")
        (self.root / "data").mkdir(parents=True, exist_ok=True)
        (self.root / "data" / "plugins.json").write_text(json.dumps({"schema_version": 1, "plugins": {
            "daily_assistant": {"version": "0.2.0", "enabled": True,
                                "path": payload.parent.relative_to(self.root).as_posix()},
        }}), encoding="utf-8")
        self.manager = PluginManager(self.root, python=sys.executable)
        self.job = {"role_id": "offline_role", "action": "mail_claim",
                    "target": {"hwnd": 123, "pid": 456, "label": "离线窗口", "stamp": "133333333333333337"}}
        patcher = patch("plugin_manager.subprocess.Popen")
        self.popen = patcher.start()
        self.addCleanup(patcher.stop)

    def attach(self, proc):
        self.manager._process = proc
        self.manager._task = {"active": True, "phase": "running", "role_id": "offline_role",
                              "action": "mail_claim", "page": "", "started_at": None}

    def assert_replacement_allowed(self):
        next_proc = FakeProcess([event("done", "success")], returncode=0)
        self.popen.return_value = next_proc
        # 不启动真实日志线程；随后直接回放这个内存进程的输出。
        with patch("plugin_manager.threading.Thread"):
            result = self.manager.start("daily_assistant", self.job)
        self.assertTrue(result["task"]["active"])
        self.popen.assert_called_once()
        self.manager._read_worker(next_proc)
        self.assertFalse(self.manager.status()["task"]["active"])

    def test_stop_broken_pipe_is_idempotent(self):
        proc = FakeProcess(broken_stdin=True)
        self.attach(proc)
        with patch("plugin_manager.threading.Thread") as thread:
            for _ in range(2):
                self.assertEqual(self.manager.stop("daily_assistant")["task"]["phase"], "stopping")
            thread.assert_called_once()
            thread.return_value.start.assert_called_once()
        self.assertEqual(sum(op == "write" for op, _ in proc.operations), 1)

    def test_bad_done_payload_does_not_discard_still_alive_owned_process(self):
        proc = FakeProcess([event("done", {})], error=OSError("读取输出失败"), resistant=True)
        self.attach(proc)
        self.manager._read_worker(proc)
        state = self.manager.status()
        self.assertTrue(state["task"]["active"])
        self.assertEqual(state["task"]["phase"], "stopping")
        self.assertIs(self.manager._process, proc)
        self.assertIn(("terminate", None), proc.operations)
        self.assertIn(("kill", None), proc.operations)
        with self.assertRaises(ValueError):
            self.manager.start("daily_assistant", self.job)
        self.popen.assert_not_called()

    def test_stop_broken_pipe_is_idempotent(self):
        proc = FakeProcess(broken_stdin=True)
        self.attach(proc)
        with patch("plugin_manager.threading.Thread") as thread:
            for _ in range(2):
                self.assertEqual(self.manager.stop("daily_assistant")["task"]["phase"], "stopping")
            thread.assert_called_once()
            thread.return_value.start.assert_called_once()
        self.assertEqual(sum(op == "write" for op, _ in proc.operations), 1)

    def test_bad_done_payload_after_real_exit_is_error_instead_of_success(self):
        proc = FakeProcess([event("done", {})], returncode=0)
        self.attach(proc)
        self.manager._read_worker(proc)
        self.assertIsNone(self.manager._process)
        self.assertEqual(self.manager.status()["task"]["phase"], "error")
        self.assertFalse(self.manager.status()["task"]["active"])
        self.assertNotIn(("terminate", None), proc.operations)
        self.assertTrue(proc.stdin.closed)
        self.assertTrue(proc.stdout.closed)

    def test_stdout_failure_stops_waits_terminates_then_allows_replacement(self):
        proc = FakeProcess(error=OSError("读取输出失败"))
        self.attach(proc)
        self.manager._read_worker(proc)
        stop_index = next(i for i, row in enumerate(proc.operations)
                          if row[0] == "write" and json.loads(row[1]).get("command") == "stop")
        first_wait = proc.operations.index(("wait", 1))
        terminate_index = proc.operations.index(("terminate", None))
        final_wait = proc.operations.index(("wait", 3))
        self.assertLess(stop_index, first_wait)
        self.assertLess(first_wait, terminate_index)
        self.assertLess(terminate_index, final_wait)
        self.assertIsNotNone(proc.poll())
        self.assertIsNone(self.manager._process)
        self.assertFalse(self.manager.status()["task"]["active"])
        self.assertEqual(self.manager.status()["task"]["phase"], "error")
        self.assert_replacement_allowed()

    def test_active_flag_remains_set_until_cleanup_has_confirmed_exit(self):
        entered, release = threading.Event(), threading.Event()
        proc = FakeProcess(error=OSError("读取输出失败"), wait_gate=(entered, release))
        self.attach(proc)
        errors = []

        def read():
            try:
                self.manager._read_worker(proc)
            except BaseException as exc:
                errors.append(exc)

        thread = threading.Thread(target=read, daemon=True)
        thread.start()
        try:
            self.assertTrue(entered.wait(1))
            self.assertTrue(self.manager.status()["task"]["active"])
            self.assertIs(self.manager._process, proc)
            with self.assertRaises(ValueError):
                self.manager.start("daily_assistant", self.job)
            self.popen.assert_not_called()
        finally:
            release.set()
            thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertIsNotNone(proc.poll())
        self.assertFalse(self.manager.status()["task"]["active"])
        self.assert_replacement_allowed()

    def test_success_requires_valid_done_and_zero_process_exit(self):
        proc = FakeProcess([event("log", {"text": "离线执行完成", "level": "信息"}),
                            event("done", "success")], returncode=0)
        self.attach(proc)
        self.manager._read_worker(proc)
        state = self.manager.status()
        self.assertEqual(state["task"]["phase"], "success")
        self.assertFalse(state["task"]["active"])
        self.assertIsNone(self.manager._process)
        self.assertTrue(proc.stdin.closed)
        self.assertTrue(proc.stdout.closed)
        self.assertFalse(any(row[0] in {"terminate", "kill"} for row in proc.operations))

    def test_nonzero_exit_overrides_success_event(self):
        proc = FakeProcess([event("done", "success")], returncode=5)
        self.attach(proc)
        self.manager._read_worker(proc)
        self.assertEqual(self.manager.status()["task"]["phase"], "error")
        self.assertFalse(self.manager.status()["task"]["active"])

    def test_eof_without_done_is_error(self):
        proc = FakeProcess(["plain diagnostic output\n"], returncode=0)
        self.attach(proc)
        self.manager._read_worker(proc)
        self.assertEqual(self.manager.status()["task"]["phase"], "error")
        self.assertFalse(self.manager.status()["task"]["active"])
        self.assertTrue(any("plain diagnostic output" in row["text"] for row in self.manager.status()["logs"]))

    def test_initial_job_pipe_failure_terminates_owned_worker_before_retry(self):
        proc = FakeProcess(broken_stdin=True)
        self.popen.return_value = proc
        with self.assertRaises(BrokenPipeError):
            self.manager.start("daily_assistant", self.job)
        self.assertIn(("terminate", None), proc.operations)
        self.assertIn(("wait", 3), proc.operations)
        self.assertIsNotNone(proc.poll())
        self.assertIsNone(self.manager._process)
        self.assertFalse(self.manager.status()["task"]["active"])
        self.popen.reset_mock()
        self.assert_replacement_allowed()


if __name__ == "__main__":
    unittest.main()
