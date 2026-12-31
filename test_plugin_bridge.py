"""插件桌面桥接离线回归；角色配置独立保存，屏幕、进程和游戏操作均替身。"""
import builtins
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import desktop_api
from plugin_manager import PluginManager


class PluginBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run_root = ROOT / "test-results" / "plugin-tests" / uuid4().hex / "bridge"

    def setUp(self):
        self.root = self.run_root / self._testMethodName
        (self.root / "data").mkdir(parents=True, exist_ok=True)
        self.role = {"id": "offline_role", "nickname": "测试昵称", "server": "黄金爪", "confirmed": True}
        (self.root / "data" / "accounts.json").write_text(
            json.dumps({"accounts": [self.role], "pending": [], "green_mode": True}, ensure_ascii=False),
            encoding="utf-8")
        self.popen = self.start_patch("subprocess.Popen")
        self.screens = self.start_patch("desktop_api.window_layout.screens", return_value=[])
        self.game_pids = self.start_patch("desktop_api.role_reader.game_pids", return_value=set())
        self.guard = self.start_patch("desktop_api.window_layout.guarded_window", return_value=113355)
        self.api = desktop_api.DesktopApi(self.root)
        self.manager = Mock(spec=PluginManager)
        self.status = {"items": [], "task": {"active": False, "phase": "idle"}, "logs": [], "cursor": 0}
        for method in ("status", "install", "enable", "disable", "stop", "start"):
            getattr(self.manager, method).return_value = self.status
        self.api._plugins = self.manager
        self.stamp = 133333333333333337  # 大于 JS 安全整数，桥接必须转为十进制字符串。
        self.state = {"pid": 4321, "stamp": self.stamp, "hwnd": 9876}
        self.write_state(self.state)
        self.process_stamp = self.start_patch.object(self.api._app, "process_stamp", return_value=self.stamp)
        self.dialog = Mock(return_value=None)
        self.webview = SimpleNamespace(windows=[SimpleNamespace(create_file_dialog=self.dialog)],
                                       FileDialog=SimpleNamespace(OPEN="offline_open_dialog"))
        self.start_patch.dict(sys.modules, {"webview": self.webview})

    class _PatchHelper:
        def __init__(self, case):
            self.case = case

        def __call__(self, target, *args, **kwargs):
            return self.start(patch(target, *args, **kwargs))

        def object(self, target, attribute, *args, **kwargs):
            return self.start(patch.object(target, attribute, *args, **kwargs))

        def dict(self, target, values):
            return self.start(patch.dict(target, values))

        def start(self, patcher):
            result = patcher.start()
            self.case.addCleanup(patcher.stop)
            return result

    @property
    def start_patch(self):
        return self._PatchHelper(self)

    def write_state(self, state):
        profile = self.api._app.account_folder(self.root / "data" / "profiles", self.role["id"])
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "running.json").write_text(json.dumps(state), encoding="utf-8")

    def assert_no_game_actions(self):
        self.popen.assert_not_called()
        self.screens.assert_not_called()
        self.game_pids.assert_not_called()

    def snapshot_offline(self):
        # 保留真实角色配置及状态汇总；其余环境信息与所有进程查询使用替身。
        with patch.object(self.api, "_device_summaries", return_value={}), \
                patch.object(self.api, "_proxy_routes", return_value={}), \
                patch.object(self.api, "_proxy_trial_status", return_value={"active": False, "phase": "idle"}), \
                patch.object(self.api._proxies, "public", return_value=[]), \
                patch.object(self.api._proxies, "hidden_laoyu", return_value=0), \
                patch.object(self.api._updates, "status", return_value={"phase": "idle"}), \
                patch("desktop_api.pinganzhi_sync.default_root", return_value=self.root / "offline-source"):
            return self.api.snapshot()

    def assert_existing_role_state(self, snapshot):
        self.assertEqual(snapshot["config"]["accounts"], [self.role])
        self.assertEqual(snapshot["states"][self.role["id"]], {
            "running": True, "pid": self.state["pid"], "stamp": str(self.stamp), "last_closed_at": None,
        })
        self.guard.assert_not_called()
        self.game_pids.assert_not_called()
        self.popen.assert_not_called()

    def test_pact_resolves_both_windows_and_blocks_busy_or_duplicate_member(self):
        peer = dict(self.role, id="peer", nickname="队员")
        other = dict(self.state, pid=5678)
        self.start_patch.object(self.api, "_roles", return_value=[self.role, peer])
        self.start_patch.object(self.api, "_state", side_effect=lambda key: other if key=="peer" else self.state)
        self.guard.side_effect = [113355, 113356]
        params = dict(role_id=self.role["id"], action="pact", member_id="peer", pact_rounds=2,
                      member={"pid":9999})
        result = self.api.plugins("start", params)
        self.assertTrue(result["ok"], result)
        job = self.manager.start.call_args.args[1]
        self.assertEqual(job["pact_rounds"], 2)
        self.assertEqual(job["member"], dict(pid=5678, hwnd=113356, stamp=str(self.stamp), label="队员"))
        self.guard.side_effect = None
        self.manager.start.reset_mock()
        self.api._plan_workers["other"] = self.manager
        self.api._plan_targets["other"] = (5678, self.stamp)
        self.status["task"]["active"] = True
        self.assertFalse(self.api.plugins("start", params)["ok"])
        self.status["task"]["active"] = False
        other["pid"] = self.state["pid"]
        self.assertFalse(self.api.plugins("start", params)["ok"])
        self.manager.start.assert_not_called()

    def test_status_forwards_incremental_cursor_without_window_or_process_operations(self):
        result = self.api.plugins("status", {"after": 42})
        self.assertTrue(result["ok"], result)
        self.assertIs(result["data"], self.status)
        self.manager.status.assert_called_once_with(42)
        self.guard.assert_not_called()
        self.process_stamp.assert_not_called()
        self.assert_no_game_actions()

    def test_install_enable_disable_stop_dispatch_only_fixed_plugin_id(self):
        for action in ("install", "enable", "disable", "stop"):
            with self.subTest(action=action):
                self.manager.reset_mock()
                result = self.api.plugins(action, {"id": "daily_assistant", "path": "ignored.zip",
                                                   "source": "ignored-source.zip", "target": {"pid": 99999}})
                self.assertTrue(result["ok"], result)
                getattr(self.manager, action).assert_called_once_with("daily_assistant")
                self.guard.assert_not_called()
        self.assert_no_game_actions()

    def test_import_cancel_never_installs_any_frontend_supplied_path(self):
        self.dialog.return_value = None
        result = self.api.plugins("import_package", {"path": "untrusted.zip", "source": "untrusted-source.zip"})
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["data"]["cancelled"])
        self.manager.install.assert_not_called()
        self.manager.status.assert_called_once_with()
        self.dialog.assert_called_once()
        self.assertFalse(self.dialog.call_args.kwargs["allow_multiple"])
        self.assert_no_game_actions()

    def test_import_selected_package_uses_only_native_dialog_path(self):
        selected = self.root / "native-picked-package.zip"
        selected.write_bytes(b"offline fixture; manager is mocked")
        self.dialog.return_value = (str(selected),)
        result = self.api.plugins("import_package", {"path": "untrusted.zip", "source": "untrusted.zip"})
        self.assertTrue(result["ok"], result)
        self.manager.install.assert_called_once_with("daily_assistant", source=str(selected))
        self.assertTrue(selected.is_file())
        self.assert_no_game_actions()

    def test_start_builds_target_from_local_role_running_state_and_guarded_window(self):
        for action in ("mail_claim", "snapshot", "daily_plan"):
            with self.subTest(action=action):
                self.manager.start.reset_mock()
                self.process_stamp.reset_mock()
                self.guard.reset_mock()
                result = self.api.plugins("start", {"role_id": self.role["id"], "action": action})
                self.assertTrue(result["ok"], result)
                self.process_stamp.assert_called_once_with(self.state["pid"])
                self.guard.assert_called_once_with(self.state, self.api._app.process_stamp)
                self.manager.start.assert_called_once_with("daily_assistant", {
                    "role_id": "offline_role", "action": action,
                    "target": {"hwnd": 113355, "pid": 4321, "stamp": str(self.stamp), "label": "测试昵称 · 黄金爪"},
                })
                self.assertIsInstance(self.manager.start.call_args.args[1]["target"]["stamp"], str)
        self.assert_no_game_actions()

    def test_start_ignores_frontend_target_executable_path_script_and_label(self):
        for action in ("mail_claim", "snapshot"):
            with self.subTest(action=action):
                self.manager.start.reset_mock()
                result = self.api.plugins("start", {
                    "role_id": self.role["id"], "action": action, "path": "untrusted.py",
                    "script": "untrusted-code", "python": "untrusted.exe", "label": "伪造角色",
                    "output_dir": "untrusted-output", "screenshot_path": "untrusted.png",
                    "plan": {"tasks": ["untrusted_task"]}, "config_path": "untrusted.yaml", "tasks": ["arbitrary.py"],
                    "target": {"hwnd": 999, "pid": 888, "stamp": "123", "label": "伪造窗口"},
                })
                self.assertTrue(result["ok"], result)
                job = self.manager.start.call_args.args[1]
                self.assertEqual(set(job), {"role_id", "action", "target"})
                self.assertEqual(job["action"], action)
                self.assertEqual(job["target"], {"hwnd": 113355, "pid": 4321, "stamp": str(self.stamp),
                                                 "label": "测试昵称 · 黄金爪"})
        self.assert_no_game_actions()

    def test_unknown_role_cannot_use_frontend_window_target(self):
        result = self.api.plugins("start", {"role_id": "unknown_role", "action": "mail_claim",
                                            "target": {"hwnd": 113355, "pid": 4321, "stamp": str(self.stamp)}})
        self.assertFalse(result["ok"])
        self.manager.start.assert_not_called()
        self.guard.assert_not_called()
        self.process_stamp.assert_not_called()
        self.assert_no_game_actions()

    def test_exited_or_reused_pid_is_rejected_before_worker_start(self):
        for action in ("mail_claim", "snapshot", "daily_plan"):
            for actual_stamp in (None, self.stamp + 1):
                with self.subTest(action=action, actual_stamp=actual_stamp):
                    self.process_stamp.return_value = actual_stamp
                    result = self.api.plugins("start", {"role_id": self.role["id"], "action": action})
                    self.assertFalse(result["ok"])
                    self.manager.start.assert_not_called()
                    self.guard.assert_not_called()
        self.assert_no_game_actions()

    def test_missing_running_state_is_rejected(self):
        self.write_state({})
        result = self.api.plugins("start", {"role_id": self.role["id"], "action": "mail_claim"})
        self.assertFalse(result["ok"])
        self.manager.start.assert_not_called()
        self.guard.assert_not_called()
        self.assert_no_game_actions()

    def test_guard_failure_prevents_worker_start_after_running_check(self):
        self.guard.side_effect = ValueError("窗口身份已变化")
        for action in ("mail_claim", "snapshot", "daily_plan"):
            with self.subTest(action=action):
                result = self.api.plugins("start", {"role_id": self.role["id"], "action": action})
                self.assertFalse(result["ok"])
                self.assertIn("窗口身份已变化", result["error"])
                self.manager.start.assert_not_called()
        self.assert_no_game_actions()

    def test_unknown_task_action_is_rejected_before_manager_start(self):
        for action in ("run_script", "shell", "", None):
            with self.subTest(action=action):
                result = self.api.plugins("start", {"role_id": self.role["id"], "action": action})
                self.assertFalse(result["ok"], result)
                self.manager.start.assert_not_called()
        self.assert_no_game_actions()

    def test_updating_allows_status_and_stop_but_refuses_start(self):
        self.api._updating = True
        self.assertTrue(self.api.plugins("status")["ok"])
        self.assertTrue(self.api.plugins("stop")["ok"])
        self.manager.stop.assert_called_once_with("daily_assistant")
        result = self.api.plugins("start", {"role_id": self.role["id"], "action": "mail_claim"})
        self.assertFalse(result["ok"])
        self.manager.start.assert_not_called()
        self.guard.assert_not_called()
        self.assert_no_game_actions()

    def test_updating_refuses_install_enable_disable_and_import_dialog(self):
        self.api._updating = True
        for action in ("install", "enable", "disable", "import_package"):
            with self.subTest(action=action):
                result = self.api.plugins(action)
                self.assertFalse(result["ok"])
        self.manager.install.assert_not_called()
        self.manager.enable.assert_not_called()
        self.manager.disable.assert_not_called()
        self.dialog.assert_not_called()
        self.assert_no_game_actions()

    def test_invalid_payload_and_unknown_bridge_action_are_rejected(self):
        for action, payload in (("start", []), ("install", "untrusted.zip"), ("run_script", {})):
            with self.subTest(action=action, payload=payload):
                result = self.api.plugins(action, payload)
                self.assertFalse(result["ok"])
        self.manager.start.assert_not_called()
        self.manager.install.assert_not_called()
        self.assert_no_game_actions()

    def test_manager_is_created_lazily_without_launching_worker(self):
        self.api._plugins = None
        with patch("desktop_api.plugin_manager.PluginManager", return_value=self.manager) as factory:
            result = self.api.plugins("status")
        self.assertTrue(result["ok"], result)
        factory.assert_called_once_with(self.root, catalog_root=desktop_api.ROOT / "plugin_packages")
        self.assertIs(self.api._plugins, self.manager)
        self.manager.status.assert_called_once_with(0)
        self.manager.start.assert_not_called()
        self.assert_no_game_actions()

    def test_snapshot_exposes_installed_enabled_flags_and_task_without_plugin_log_history(self):
        public_item = {"id": "daily_assistant", "name": "日常助手", "installed": True,
                       "enabled": True, "version": "0.2.0", "phase": "ready", "message": "等待手动开始"}
        task = {"active": True, "phase": "running", "role_id": self.role["id"],
                "action": "mail_claim", "page": "庭院"}
        self.manager.status.return_value = {
            "items": [public_item], "task": task, "cursor": 1500,
            "logs": [{"seq": index, "text": "SECRET_PLUGIN_LOG"} for index in range(1500)],
        }
        snapshot = self.snapshot_offline()
        summary = snapshot["plugins"]
        self.assertEqual(set(summary), {"items", "task"})
        self.assertEqual(summary["items"], [public_item])
        self.assertEqual(summary["task"], task)
        self.assertNotIn("logs", summary)
        self.assertNotIn("cursor", summary)
        self.assertNotIn("SECRET_PLUGIN_LOG", json.dumps(snapshot, ensure_ascii=False))
        self.assert_existing_role_state(snapshot)
        self.manager.install.assert_not_called()
        self.manager.start.assert_not_called()

    def test_snapshot_reflects_installed_but_disabled_plugin(self):
        self.manager.status.return_value = {"items": [{"id": "daily_assistant", "installed": True,
                                                       "enabled": False, "phase": "disabled"}],
                                            "task": {"active": False}, "logs": [], "cursor": 0}
        snapshot = self.snapshot_offline()
        item = snapshot["plugins"]["items"][0]
        self.assertTrue(item["installed"])
        self.assertFalse(item["enabled"])
        self.assertFalse(snapshot["plugins"]["task"]["active"])
        self.assert_existing_role_state(snapshot)

    def test_uninstalled_snapshot_creates_manager_once_without_install_start_or_ocr_import(self):
        self.api._plugins = None
        self.manager.status.return_value = {"items": [{"id": "daily_assistant", "installed": False,
                                                       "enabled": False, "phase": "not_installed"}],
                                            "task": {"active": False}, "logs": [], "cursor": 0}
        original_import = builtins.__import__

        def import_without_ocr(name, *args, **kwargs):
            if name.split(".")[0] in {"yys", "numpy", "cv2", "onnxruntime", "rapidocr", "rapidocr_onnxruntime"}:
                raise AssertionError("未安装插件的状态快照不能导入 OCR 或助手依赖")
            return original_import(name, *args, **kwargs)

        with patch("desktop_api.plugin_manager.PluginManager", return_value=self.manager) as factory, \
                patch("builtins.__import__", side_effect=import_without_ocr):
            first = self.snapshot_offline()
            second = self.snapshot_offline()
        factory.assert_called_once_with(self.root, catalog_root=desktop_api.ROOT / "plugin_packages")
        self.assertIs(self.api._plugins, self.manager)
        for snapshot in (first, second):
            item = snapshot["plugins"]["items"][0]
            self.assertFalse(item["installed"])
            self.assertFalse(item["enabled"])
            self.assert_existing_role_state(snapshot)
        self.manager.install.assert_not_called()
        self.manager.enable.assert_not_called()
        self.manager.start.assert_not_called()
        self.dialog.assert_not_called()

    def test_plugin_status_error_does_not_break_launcher_snapshot_or_existing_roles(self):
        self.manager.status.side_effect = ValueError("插件状态文件损坏")
        snapshot = self.snapshot_offline()
        self.assertEqual(snapshot["plugins"]["items"], [])
        self.assertEqual(snapshot["plugins"]["task"], {"active": False})
        self.assertIn("插件状态文件损坏", snapshot["plugins"]["error"])
        self.assertNotIn("logs", snapshot["plugins"])
        self.assertNotIn("cursor", snapshot["plugins"])
        self.assert_existing_role_state(snapshot)
        self.manager.install.assert_not_called()
        self.manager.start.assert_not_called()

    def test_plugin_manager_creation_error_keeps_launcher_snapshot_available(self):
        self.api._plugins = None
        with patch("desktop_api.plugin_manager.PluginManager", side_effect=OSError("插件目录暂不可用")):
            snapshot = self.snapshot_offline()
        self.assertEqual(snapshot["plugins"]["items"], [])
        self.assertEqual(snapshot["plugins"]["task"], {"active": False})
        self.assertIn("插件目录暂不可用", snapshot["plugins"]["error"])
        self.assert_existing_role_state(snapshot)
        self.manager.install.assert_not_called()
        self.manager.start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
