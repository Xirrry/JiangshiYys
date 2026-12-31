"""插件安装离线回归；包、注册信息及失败现场永久保留，不连接游戏或网络。"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import stat
import sys
import threading
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4
import warnings
import zipfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from plugin_manager import PluginManager


PLUGIN_ID = "daily_assistant"


def digest(content):
    return hashlib.sha256(content).hexdigest()


class PluginManagerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 不使用 TemporaryDirectory 或自动清理，保留每次测试的所有版本及输入包。
        cls.run_root = ROOT / "test-results" / "plugin-tests" / uuid4().hex

    def setUp(self):
        self.root = self.run_root / self._testMethodName
        self.catalog_root = self.root / "plugin_packages"
        self.catalog_root.mkdir(parents=True, exist_ok=True)
        self.process = self.start_patch("subprocess.Popen")
        self.managers = []
        self.make_package()
        self.manager = self.new_manager()

    def start_patch(self, target, *args, **kwargs):
        patcher = patch(target, *args, **kwargs)
        result = patcher.start()
        self.addCleanup(patcher.stop)
        return result

    def new_manager(self):
        manager = PluginManager(self.root, catalog_root=self.catalog_root, python=sys.executable)
        manager._probe = Mock(return_value=None)
        self.managers.append(manager)
        return manager

    def make_package(self, version="0.2.0", *, additions=None, unlisted=None, bad_file_hash=False,
                     manifest_changes=None, symlink=None, package_hash=None):
        files = {
            "payload/yys/__init__.py": b'"""Offline test package only."""\n',
            "payload/tools/plugin_worker.py": b'raise RuntimeError("test payload must never be executed")\n',
            "payload/vendor/offline_dependency_marker.txt": b"dependencies are checked by a mocked probe\n",
        }
        files.update(additions or {})
        if symlink is not None:
            files[symlink] = b"../outside.txt"
        manifest = {
            "schema_version": 1, "id": PLUGIN_ID, "version": version,
            "entrypoint": "tools/plugin_worker.py", "python_requires": "3.12", "resolution": [960, 540],
            "files": {name: digest(content) for name, content in files.items()},
        }
        if bad_file_hash:
            manifest["files"]["payload/yys/__init__.py"] = "0" * 64
        manifest.update(manifest_changes or {})
        path = self.catalog_root / f"{PLUGIN_ID}-{version}.zip"
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("plugin.json", json.dumps(manifest, ensure_ascii=False))
            for name, content in files.items():
                if name == symlink:
                    info = zipfile.ZipInfo(name)
                    info.create_system = 3
                    info.external_attr = (stat.S_IFLNK | 0o777) << 16
                    archive.writestr(info, content)
                else:
                    archive.writestr(name, content)
            for name, content in (unlisted or {}).items():
                archive.writestr(name, content)
        catalog = {"schema_version": 1, "plugins": [{
            "id": PLUGIN_ID, "name": "日常助手测试插件", "description": "仅用于离线安装测试",
            "version": version, "package": path.name,
            "sha256": package_hash if package_hash is not None else digest(path.read_bytes()),
        }]}
        (self.catalog_root / "catalog.json").write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def item(self, manager=None):
        status = (manager or self.manager).status()
        items = status["items"]
        if isinstance(items, dict):
            return items[PLUGIN_ID]
        return next(item for item in items if item["id"] == PLUGIN_ID)

    def wait_finished(self, manager=None, timeout=5):
        manager = manager or self.manager
        thread = manager._install_thread
        if thread is not None:
            thread.join(timeout)
            self.assertFalse(thread.is_alive(), f"离线插件安装没有在 {timeout} 秒内结束")
        return manager.status()

    def install_ok(self, manager=None, source=None):
        manager = manager or self.manager
        manager.install(PLUGIN_ID, source=source)
        status = self.wait_finished(manager)
        item = self.item(manager)
        self.assertTrue(item["installed"], status)
        self.assertTrue(item["enabled"], status)
        manager._probe.assert_called_once()
        payload = Path(manager._probe.call_args.args[0])
        self.assertTrue(payload.is_dir())
        self.assertTrue((payload / "tools" / "plugin_worker.py").is_file())
        return payload

    def assert_rejected(self, manager=None, source=None):
        manager = manager or self.manager
        caught = None
        try:
            manager.install(PLUGIN_ID, source=source)
        except (ValueError, RuntimeError, OSError) as exc:
            caught = exc
        status = self.wait_finished(manager)
        self.assertFalse(self.item(manager)["installed"], status)
        self.assertFalse(self.item(manager)["enabled"], status)
        manager._probe.assert_not_called()
        self.process.assert_not_called()
        self.assertTrue(caught is not None or status.get("logs") or status.get("task"), "拒绝安装需要提供错误信息")
        return status

    def test_catalog_is_uninstalled_disabled_and_never_executed_automatically(self):
        status = self.manager.status()
        self.assertTrue({"items", "task", "logs", "cursor"}.issubset(status))
        item = self.item()
        self.assertFalse(item["installed"])
        self.assertFalse(item["enabled"])
        self.manager._probe.assert_not_called()
        self.process.assert_not_called()

    def test_default_catalog_is_resolved_under_user_data_root(self):
        manager = PluginManager(self.root, python=sys.executable)
        manager._probe = Mock(return_value=None)
        self.assertEqual(manager.status()["items"][0]["id"], PLUGIN_ID)
        self.assertFalse(self.item(manager)["installed"])
        manager._probe.assert_not_called()
        self.process.assert_not_called()

    def test_install_valid_package_commits_after_probe_enables_but_does_not_run(self):
        package = self.catalog_root / f"{PLUGIN_ID}-0.2.0.zip"
        original = package.read_bytes()
        payload = self.install_ok()
        self.assertEqual((payload / "yys" / "__init__.py").read_bytes(),
                         b'"""Offline test package only."""\n')
        self.assertEqual(package.read_bytes(), original)
        self.process.assert_not_called()
        state = self.manager.status()
        self.assertTrue(state["logs"])
        self.assertEqual(self.manager.status(after=state["cursor"])["logs"], [])

    def test_install_with_explicit_source_keeps_original_archive(self):
        source = self.root / "imports" / "user-selected.zip"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes((self.catalog_root / f"{PLUGIN_ID}-0.2.0.zip").read_bytes())
        before = source.read_bytes()
        self.install_ok(source=source)
        self.assertEqual(source.read_bytes(), before)
        self.process.assert_not_called()

    def test_installation_does_not_become_active_before_health_probe_finishes(self):
        entered = threading.Event()
        release = threading.Event()

        def probe(payload):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("离线测试没有释放健康检查")

        self.manager._probe.side_effect = probe
        try:
            self.manager.install(PLUGIN_ID)
            self.assertTrue(entered.wait(1))
            self.assertFalse(self.item()["installed"])
            self.assertFalse(self.item()["enabled"])
        finally:
            release.set()
        self.wait_finished()
        self.assertTrue(self.item()["installed"])
        self.process.assert_not_called()

    def test_failed_health_probe_leaves_plugin_uninstalled_and_source_intact(self):
        package = self.catalog_root / f"{PLUGIN_ID}-0.2.0.zip"
        before = package.read_bytes()
        self.manager._probe.side_effect = RuntimeError("缺少离线依赖 numpy")
        self.manager.install(PLUGIN_ID)
        status = self.wait_finished()
        self.assertFalse(self.item()["installed"], status)
        self.assertFalse(self.item()["enabled"], status)
        self.assertIn("numpy", str(status))
        self.assertEqual(package.read_bytes(), before)
        failed_payload = Path(self.manager._probe.call_args.args[0])
        self.assertTrue(failed_payload.is_dir(), "失败现场需保留")
        self.assertTrue((failed_payload / "tools" / "plugin_worker.py").is_file())
        self.process.assert_not_called()

    def test_second_install_is_rejected_while_probe_is_running(self):
        entered = threading.Event()
        release = threading.Event()

        def probe(payload):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("离线测试没有释放健康检查")

        self.manager._probe.side_effect = probe
        try:
            self.manager.install(PLUGIN_ID)
            self.assertTrue(entered.wait(1))
            with self.assertRaises(ValueError):
                self.manager.install(PLUGIN_ID)
        finally:
            release.set()
        self.wait_finished()
        self.manager._probe.assert_called_once()
        self.assertTrue(self.item()["installed"])
        self.process.assert_not_called()

    def test_enabling_and_disabling_persist_without_execution(self):
        self.install_ok()
        self.manager.disable(PLUGIN_ID)
        self.assertFalse(self.item()["enabled"])
        reopened = self.new_manager()
        self.assertTrue(self.item(reopened)["installed"])
        self.assertFalse(self.item(reopened)["enabled"])
        reopened.enable(PLUGIN_ID)
        again = self.new_manager()
        self.assertTrue(self.item(again)["enabled"])
        self.assertTrue(self.item(again)["installed"])
        self.process.assert_not_called()
        reopened._probe.assert_not_called()
        again._probe.assert_not_called()

    def test_upgrade_preserves_previous_version_and_source_archives(self):
        old_package = self.make_package("0.1.0")
        old_manager = self.new_manager()
        old_payload = self.install_ok(old_manager)
        retained = {path: path.read_bytes() for path in old_payload.rglob("*") if path.is_file()}
        old_archive = old_package.read_bytes()
        new_package = self.make_package("0.2.0")
        manager = self.new_manager()
        new_payload = self.install_ok(manager)
        self.assertNotEqual(old_payload, new_payload)
        for path, content in retained.items():
            self.assertEqual(path.read_bytes(), content)
        self.assertEqual(old_package.read_bytes(), old_archive)
        self.assertTrue(new_package.is_file())
        self.process.assert_not_called()

    def test_failed_upgrade_preserves_registered_old_version_and_all_old_files(self):
        self.make_package("0.1.0")
        old_manager = self.new_manager()
        old_payload = self.install_ok(old_manager)
        old_manager.disable(PLUGIN_ID)
        old_item = deepcopy(self.item(old_manager))
        registry_path = self.root / "data" / "plugins.json"
        old_registry = registry_path.read_bytes()
        old_files = {path: path.read_bytes() for path in old_payload.rglob("*") if path.is_file()}
        self.make_package("0.2.0")
        manager = self.new_manager()
        manager._probe.side_effect = RuntimeError("新版依赖检查失败")
        manager.install(PLUGIN_ID)
        status = self.wait_finished(manager)
        item = self.item(manager)
        self.assertTrue(item["installed"], status)
        self.assertFalse(item["enabled"], status)
        self.assertEqual(item["version"], old_item["version"])
        self.assertEqual(registry_path.read_bytes(), old_registry)
        for path, content in old_files.items():
            self.assertEqual(path.read_bytes(), content)
        reopened = self.new_manager()
        self.assertFalse(self.item(reopened)["enabled"])
        self.assertTrue(self.item(reopened)["installed"])
        self.process.assert_not_called()

    def test_package_hash_mismatch_rejects_before_probe(self):
        self.make_package(package_hash="0" * 64)
        self.assert_rejected(self.new_manager())

    def test_manifest_file_hash_mismatch_rejects_before_probe(self):
        self.make_package(bad_file_hash=True)
        self.assert_rejected(self.new_manager())

    def test_zip_slip_path_is_rejected(self):
        self.make_package(additions={"payload/../../escape.txt": b"must not escape"})
        self.assert_rejected(self.new_manager())
        self.assertFalse((self.root / "escape.txt").exists())

    def test_absolute_archive_path_is_rejected(self):
        # 即便校验有缺陷，这个绝对目标也限定在本测试目录内。
        destination = self.root / "absolute-leak.txt"
        self.make_package(additions={destination.as_posix(): b"must not be extracted"})
        self.assert_rejected(self.new_manager())
        self.assertFalse(destination.exists())

    def test_windows_backslash_archive_path_is_rejected(self):
        self.make_package(additions={"payload\\tools\\backdoor.py": b"must not be extracted"})
        self.assert_rejected(self.new_manager())

    def test_unlisted_archive_member_is_rejected(self):
        self.make_package(unlisted={"payload/unlisted.py": b"not covered by the manifest"})
        self.assert_rejected(self.new_manager())

    def test_symbolic_link_archive_member_is_rejected(self):
        self.make_package(symlink="payload/vendor/link.txt")
        self.assert_rejected(self.new_manager())

    def test_duplicate_archive_member_is_rejected(self):
        package = self.catalog_root / f"{PLUGIN_ID}-0.2.0.zip"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(package, "a") as archive:
                archive.writestr("payload/yys/__init__.py", b"replacement not in manifest")
        catalog_path = self.catalog_root / "catalog.json"
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        catalog["plugins"][0]["sha256"] = digest(package.read_bytes())
        catalog_path.write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
        self.assert_rejected(self.new_manager())

    def test_manifest_identity_version_and_entrypoint_must_match_catalog(self):
        for changes in ({"id": "different_plugin"}, {"version": "9.9.9"},
                        {"entrypoint": "../outside.py"}, {"schema_version": 99}):
            with self.subTest(changes=changes):
                # 同目录保留每一份输入，管理器失败现场不会清理。
                source = self.make_package(manifest_changes=changes)
                saved = self.root / f"rejected-{uuid4().hex}.zip"
                saved.write_bytes(source.read_bytes())
                self.assert_rejected(self.new_manager(), source=saved)

    def test_unknown_plugin_id_is_rejected_without_execution(self):
        for operation in (lambda: self.manager.install("unknown_plugin"),
                          lambda: self.manager.enable("unknown_plugin"),
                          lambda: self.manager.disable("unknown_plugin")):
            with self.subTest(operation=operation):
                with self.assertRaises((ValueError, RuntimeError)):
                    operation()
        self.manager._probe.assert_not_called()
        self.process.assert_not_called()

    def test_disabled_plugin_cannot_start_worker(self):
        self.install_ok()
        self.manager.disable(PLUGIN_ID)
        job = {"role_id": "offline_role", "action": "mail_claim",
               "target": {"hwnd": 123, "pid": 456, "label": "离线测试", "stamp": "123456789012345678"}}
        with self.assertRaises((ValueError, RuntimeError)):
            self.manager.start(PLUGIN_ID, job)
        self.process.assert_not_called()

    def test_snapshot_action_starts_only_the_owned_worker_with_fixed_job(self):
        payload = self.install_ok()
        job = {"role_id": "offline_role", "action": "snapshot",
               "target": {"hwnd": 123, "pid": 456, "label": "离线测试", "stamp": "123456789012345678"}}
        # 管道、子进程和读日志线程均为替身，不读取真实窗口。
        with patch("plugin_manager.threading.Thread") as reader:
            status = self.manager.start(PLUGIN_ID, job)
        self.assertTrue(status["task"]["active"])
        self.assertEqual(status["task"]["action"], "snapshot")
        self.process.assert_called_once()
        self.assertEqual(self.process.call_args.args[0], self.manager._command(payload))
        self.assertEqual(self.process.call_args.kwargs["cwd"], payload)
        worker = self.process.return_value
        sent = json.loads(worker.stdin.write.call_args.args[0])
        self.assertEqual(sent, job)
        worker.stdin.flush.assert_called_once_with()
        reader.assert_called_once_with(target=self.manager._read_worker, args=(worker,),
                                       name="日常助手日志", daemon=True)
        reader.return_value.start.assert_called_once_with()

    def test_uninstalled_plugin_cannot_be_enabled_or_started(self):
        with self.assertRaises((ValueError, RuntimeError)):
            self.manager.enable(PLUGIN_ID)
        with self.assertRaises((ValueError, RuntimeError)):
            self.manager.start(PLUGIN_ID, {"role_id": "offline_role", "action": "mail_claim",
                                           "target": {"hwnd": 123, "pid": 456, "label": "测试", "stamp": "1"}})
        self.process.assert_not_called()


if __name__ == "__main__":
    unittest.main()
