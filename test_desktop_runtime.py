"""私有桌面运行时离线回归；只复制假文件，Popen 全部 mock，不启动 GUI/CLR。"""
from pathlib import Path
import hashlib
import os
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import desktop_runtime


class DesktopRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 所有假运行时及旧版本永久保留，不使用自动清理目录。
        cls.run_root = ROOT / "test-results" / "desktop-runtime-tests" / uuid4().hex

    def setUp(self):
        self.root = self.run_root / self._testMethodName / "启动器目录"
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "vendor").mkdir(exist_ok=True)
        self.cache = self.root.parent / "用户本地运行时缓存"
        self.base = self.make_base(self.root.parent / "原始 Python", optional=True, tcl=True)
        self.popen = self.start_patch("desktop_runtime.subprocess.Popen")
        self.real_cache_root = desktop_runtime.runtime_cache_root
        self.cache_location = self.start_patch("desktop_runtime.runtime_cache_root", return_value=self.cache)
        self.integrity = self.start_patch("desktop_runtime.get_current_integrity_rid", return_value=0x3000)

    def start_patch(self, target, *args, **kwargs):
        patcher = patch(target, *args, **kwargs)
        result = patcher.start()
        self.addCleanup(patcher.stop)
        return result

    def make_base(self, path, *, optional=True, tcl=False, omit=()):
        path.mkdir(parents=True, exist_ok=True)
        names = ["python.exe", "pythonw.exe", "python312.dll"]
        if optional:
            names += ["python3.dll", "vcruntime140.dll", "vcruntime140_1.dll", "python312.zip"]
        for name in names:
            if name not in omit:
                (path / name).write_bytes(("offline fixture: " + name).encode())
        for folder in ("Lib", "DLLs"):
            (path / folder).mkdir(exist_ok=True)
            (path / folder / "offline-marker.txt").write_text(folder, encoding="utf-8")
        if tcl:
            for name in ("tcl8.6", "tk8.6"):
                directory = path / "tcl" / name
                directory.mkdir(parents=True, exist_ok=True)
                (directory / "offline-marker.txt").write_text(name, encoding="utf-8")
        return path

    def configured(self, executable, text=None):
        path = executable.with_name(executable.name + ".config")
        path.write_text(desktop_runtime.CLR_CONFIG if text is None else text, encoding="utf-8")
        return path

    def source_snapshot(self, base=None):
        return {path: path.read_bytes() for path in (base or self.base).rglob("*") if path.is_file()}

    def assert_source_unchanged(self, snapshot):
        for path, content in snapshot.items():
            self.assertEqual(path.read_bytes(), content)
        self.assertFalse((self.base / "python.exe.config").exists())
        self.assertFalse((self.base / "pythonw.exe.config").exists())

    def pth_paths(self, private_python):
        lines = (private_python.parent / "python312._pth").read_text(encoding="utf-8-sig").splitlines()
        paths = set()
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#") or line == "import site":
                continue
            value = Path(line)
            paths.add(value.resolve() if value.is_absolute() else (private_python.parent / value).resolve())
        return paths

    def app_cache(self, root=None, cache=None):
        application_root = Path(root or self.root).resolve()
        application_key = hashlib.sha256(os.path.normcase(str(application_root)).encode("utf-8")).hexdigest()[:16]
        return Path(cache or self.cache).resolve() / application_key

    def prepare_relaunch(self, *, app=True, base=None, args=None):
        base = base or self.base
        if app:
            (self.root / "app.pyw").write_text(
                'raise RuntimeError("test app must never be executed")\n', encoding="utf-8")
        self.start_patch("desktop_runtime.sys.executable", str(base / "python.exe"))
        self.start_patch("desktop_runtime.sys.base_prefix", str(base))
        self.start_patch("desktop_runtime.sys.argv", ["original-app.pyw", *(args or [])])

    def test_clr_config_is_well_formed_xml_with_runtime_remote_sources_enabled(self):
        tree = ET.fromstring(desktop_runtime.CLR_CONFIG)
        self.assertEqual(tree.tag, "configuration")
        option = tree.find("./runtime/loadFromRemoteSources")
        self.assertIsNotNone(option)
        self.assertEqual(option.get("enabled"), "true")

    def test_runtime_configured_accepts_actual_xml_setting(self):
        self.configured(self.base / "python.exe", '''<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <runtime>
    <loadFromRemoteSources enabled="true" />
  </runtime>
</configuration>''')
        self.assertTrue(desktop_runtime.runtime_configured(self.base / "python.exe"))
        self.popen.assert_not_called()

    def test_runtime_configured_rejects_missing_malformed_disabled_or_commented_setting(self):
        executable = self.base / "python.exe"
        self.assertFalse(desktop_runtime.runtime_configured(executable))
        invalid = [
            "<configuration><runtime>",
            '<configuration><runtime><loadFromRemoteSources enabled="false"/></runtime></configuration>',
            '<configuration><!-- <runtime><loadFromRemoteSources enabled="true"/></runtime> --></configuration>',
            '<configuration><loadFromRemoteSources enabled="true"/></configuration>',
            '<configuration><appSettings><add key="loadFromRemoteSources" value="true"/></appSettings></configuration>',
            '<configuration><runtime><loadFromRemoteSources/></runtime></configuration>',
        ]
        for text in invalid:
            with self.subTest(text=text):
                self.configured(executable, text)
                self.assertFalse(desktop_runtime.runtime_configured(executable))
        self.popen.assert_not_called()

    def test_runtime_configured_checks_the_selected_executable_config(self):
        self.configured(self.base / "pythonw.exe")
        self.assertTrue(desktop_runtime.runtime_configured(self.base / "pythonw.exe"))
        self.assertFalse(desktop_runtime.runtime_configured(self.base / "python.exe"))

    def test_private_runtime_copies_required_optional_files_and_keeps_original_unchanged(self):
        snapshot = self.source_snapshot()
        private = desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base)
        self.assertIsInstance(private, Path)
        self.assertEqual(private.name, "python.exe")
        self.assertTrue(private.is_file())
        self.assertEqual(private.parent.parent, self.app_cache())
        self.assertFalse(private.is_relative_to(self.root))
        self.assertNotEqual(private.parent, self.base)
        for name in ("python.exe", "pythonw.exe", "python312.dll", "python3.dll",
                     "vcruntime140.dll", "vcruntime140_1.dll"):
            self.assertEqual((private.parent / name).read_bytes(), (self.base / name).read_bytes())
        self.assert_source_unchanged(snapshot)
        self.popen.assert_not_called()

    def test_private_runtime_configures_both_console_and_windowed_executables(self):
        private = desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base)
        self.assertTrue(desktop_runtime.runtime_configured(private))
        self.assertTrue(desktop_runtime.runtime_configured(private.with_name("pythonw.exe")))

    def test_private_runtime_pth_references_original_stdlib_and_launcher_vendor(self):
        private = desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base)
        paths = self.pth_paths(private)
        self.assertTrue({(self.base / "Lib").resolve(), (self.base / "DLLs").resolve(),
                         (self.base / "python312.zip").resolve(), self.root.resolve(),
                         (self.root / "vendor").resolve()}.issubset(paths), paths)

    def test_default_runtime_cache_uses_current_user_local_appdata(self):
        local_appdata = self.root.parent / "LocalAppData"
        with patch.dict(desktop_runtime.os.environ, {"LOCALAPPDATA": str(local_appdata)}):
            self.assertEqual(self.real_cache_root(), local_appdata / "JiangshiYys" / "desktop-runtime")
        self.popen.assert_not_called()

    def test_explicit_cache_directory_keeps_runtime_outside_application_and_base(self):
        cache = self.root.parent / "显式指定的缓存"
        snapshot = self.source_snapshot()
        private = desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base, cache_root=cache)
        self.assertEqual(private.parent.parent, self.app_cache(cache=cache))
        self.assertFalse(private.is_relative_to(self.root))
        self.assertFalse(private.is_relative_to(self.base))
        self.cache_location.assert_not_called()
        self.assert_source_unchanged(snapshot)
        self.popen.assert_not_called()

    def test_different_applications_do_not_overwrite_shared_runtime_search_paths_or_metadata(self):
        other = self.root.parent / "另一个启动器"
        (other / "vendor").mkdir(parents=True)
        first = desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base)
        original_pth = (first.parent / "python312._pth").read_bytes()
        original_metadata = (first.parent / "host.json").read_bytes()
        second = desktop_runtime.prepare_private_runtime(other, base_prefix=self.base)
        self.assertNotEqual(first.parent, second.parent)
        self.assertEqual(first.parent.parent, self.app_cache())
        self.assertEqual(second.parent.parent, self.app_cache(root=other))
        self.assertEqual(first.parent.name, second.parent.name)
        self.assertEqual((first.parent / "python312._pth").read_bytes(), original_pth)
        self.assertEqual((first.parent / "host.json").read_bytes(), original_metadata)
        first_paths, second_paths = self.pth_paths(first), self.pth_paths(second)
        self.assertIn(self.root.resolve(), first_paths)
        self.assertNotIn(other.resolve(), first_paths)
        self.assertIn(other.resolve(), second_paths)
        self.assertNotIn(self.root.resolve(), second_paths)
        self.popen.assert_not_called()

    def test_missing_optional_runtime_files_are_allowed(self):
        minimal = self.make_base(self.root.parent / "minimal-base", optional=False)
        private = desktop_runtime.prepare_private_runtime(self.root, base_prefix=minimal)
        self.assertTrue(private.is_file())
        self.assertTrue(desktop_runtime.runtime_configured(private))
        self.assertEqual((private.parent / "python312.dll").read_bytes(), (minimal / "python312.dll").read_bytes())

    def test_same_source_runtime_reuses_stable_private_directory_and_preserves_older_directory(self):
        old = self.root / ".desktop-runtime" / "old-runtime-fixture"
        old.mkdir(parents=True, exist_ok=True)
        marker = old / "retained.txt"
        marker.write_bytes(b"old runtime must be retained")
        first = desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base)
        second = desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base)
        self.assertEqual(first, second)
        self.assertEqual(marker.read_bytes(), b"old runtime must be retained")

    def test_changed_source_runtime_gets_new_fingerprint_and_keeps_previous_host(self):
        first = desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base)
        previous_dll = (first.parent / "python312.dll").read_bytes()
        (self.base / "python312.dll").write_bytes(b"new offline CPython fixture version")
        second = desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base)
        self.assertNotEqual(first.parent, second.parent)
        self.assertEqual((first.parent / "python312.dll").read_bytes(), previous_dll)
        self.assertEqual((second.parent / "python312.dll").read_bytes(), b"new offline CPython fixture version")
        self.assertTrue(desktop_runtime.runtime_configured(first))

    def test_reusing_private_runtime_repairs_invalid_private_config_without_changing_base(self):
        snapshot = self.source_snapshot()
        first = desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base)
        self.configured(first, '<configuration><runtime><loadFromRemoteSources enabled="false"/></runtime></configuration>')
        self.assertFalse(desktop_runtime.runtime_configured(first))
        second = desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base)
        self.assertTrue(desktop_runtime.runtime_configured(second))
        self.assert_source_unchanged(snapshot)

    def test_default_base_prefix_uses_current_interpreter_base(self):
        with patch("desktop_runtime.sys.base_prefix", str(self.base)):
            private = desktop_runtime.prepare_private_runtime(self.root)
        self.assertEqual(private.read_bytes(), (self.base / "python.exe").read_bytes())

    def test_missing_required_runtime_files_are_rejected_without_starting_process(self):
        for name in ("python.exe", "pythonw.exe", "python312.dll"):
            with self.subTest(missing=name):
                base = self.make_base(self.root.parent / ("missing-" + name), omit=(name,))
                with self.assertRaises((ValueError, FileNotFoundError)):
                    desktop_runtime.prepare_private_runtime(self.root, base_prefix=base)
        self.popen.assert_not_called()

    def test_runtime_without_any_standard_library_is_rejected(self):
        bare = self.root.parent / "base-without-stdlib"
        bare.mkdir(parents=True, exist_ok=True)
        for name in ("python.exe", "pythonw.exe", "python312.dll"):
            (bare / name).write_bytes(b"offline executable or DLL fixture")
        with self.assertRaises(ValueError):
            desktop_runtime.prepare_private_runtime(self.root, base_prefix=bare)
        self.popen.assert_not_called()

    def test_python_version_other_than_312_is_rejected(self):
        with patch("desktop_runtime.sys.version_info", (3, 11, 9)):
            with self.assertRaises(ValueError):
                desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base)
        self.popen.assert_not_called()

    def test_32_bit_runtime_is_rejected(self):
        with patch("desktop_runtime.sys.maxsize", 2**31 - 1):
            with self.assertRaises(ValueError):
                desktop_runtime.prepare_private_runtime(self.root, base_prefix=self.base)
        self.popen.assert_not_called()

    def test_configured_current_runtime_does_not_relaunch_or_copy_runtime(self):
        self.prepare_relaunch()
        self.configured(self.base / "python.exe")
        with patch("desktop_runtime.prepare_private_runtime") as prepare:
            result = desktop_runtime.relaunch_if_needed(self.root)
        self.assertFalse(result)
        prepare.assert_not_called()
        self.popen.assert_not_called()

    def test_low_integrity_configured_runtime_is_rejected_before_relaunch_or_copy(self):
        self.prepare_relaunch()
        self.configured(self.base / "python.exe")
        for rid in (0, 0x1000):
            with self.subTest(integrity_rid=rid):
                self.integrity.return_value = rid
                with patch("desktop_runtime.prepare_private_runtime") as prepare, \
                        patch("desktop_runtime.runtime_configured", return_value=True) as configured:
                    with self.assertRaises(ValueError) as raised:
                        desktop_runtime.relaunch_if_needed(self.root)
                self.assertIn("低完整性", str(raised.exception))
                self.assertIn("启动.bat", str(raised.exception))
                configured.assert_not_called()
                prepare.assert_not_called()
        self.popen.assert_not_called()

    def test_medium_integrity_configured_runtime_keeps_normal_startup_path(self):
        self.prepare_relaunch()
        self.configured(self.base / "python.exe")
        self.integrity.return_value = 0x2000
        with patch("desktop_runtime.prepare_private_runtime") as prepare:
            self.assertFalse(desktop_runtime.relaunch_if_needed(self.root))
        prepare.assert_not_called()
        self.popen.assert_not_called()

    def test_unknown_integrity_does_not_falsely_reject_configured_runtime(self):
        self.prepare_relaunch()
        self.configured(self.base / "python.exe")
        self.integrity.return_value = None
        with patch("desktop_runtime.prepare_private_runtime") as prepare:
            self.assertFalse(desktop_runtime.relaunch_if_needed(self.root))
        prepare.assert_not_called()
        self.popen.assert_not_called()

    def test_configured_compiled_package_does_not_need_app_source(self):
        self.prepare_relaunch(app=False)
        self.configured(self.base / "python.exe")
        self.assertFalse(desktop_runtime.relaunch_if_needed(self.root))
        self.popen.assert_not_called()

    def test_relaunch_uses_private_pythonw_app_path_arguments_cwd_and_hidden_window(self):
        self.prepare_relaunch(args=["--offline-flag", "测试参数"])
        result = desktop_runtime.relaunch_if_needed(self.root)
        self.assertTrue(result)
        self.popen.assert_called_once()
        args, kwargs = self.popen.call_args
        command = args[0]
        executable = Path(command[0])
        self.assertEqual(executable.name, "pythonw.exe")
        self.assertEqual(executable.parent.parent, self.app_cache())
        self.assertFalse(executable.is_relative_to(self.root))
        self.assertEqual(command[1:], ["-B", str(self.root / "app.pyw"), "--offline-flag", "测试参数"])
        self.assertEqual(Path(kwargs["cwd"]), self.root)
        expected = getattr(desktop_runtime.subprocess, "CREATE_NO_WINDOW", 0)
        self.assertEqual(kwargs.get("creationflags", 0) & expected, expected)
        self.assertTrue(desktop_runtime.runtime_configured(executable))
        self.assertTrue(desktop_runtime.runtime_configured(executable.with_name("python.exe")))

    def test_relaunch_sets_tcl_tk_only_in_child_environment(self):
        self.prepare_relaunch()
        original = {"TCL_LIBRARY": "existing-user-tcl", "TK_LIBRARY": "existing-user-tk",
                    "DESKTOP_RUNTIME_TEST_MARKER": "preserved"}
        with patch.dict(desktop_runtime.os.environ, original):
            self.assertTrue(desktop_runtime.relaunch_if_needed(self.root))
            environment = self.popen.call_args.kwargs["env"]
            self.assertEqual(Path(environment["TCL_LIBRARY"]), self.base / "tcl" / "tcl8.6")
            self.assertEqual(Path(environment["TK_LIBRARY"]), self.base / "tcl" / "tk8.6")
            self.assertEqual(environment["DESKTOP_RUNTIME_TEST_MARKER"], "preserved")
            self.assertEqual(environment["YYS_DESKTOP_RUNTIME_RELAUNCH"], str(self.root))
            self.assertEqual(environment["PYTHONUTF8"], "1")
            for name, value in original.items():
                self.assertEqual(desktop_runtime.os.environ[name], value)

    def test_missing_tcl_tk_folders_preserve_inherited_child_environment(self):
        minimal = self.make_base(self.root.parent / "base-without-tcl", optional=False, tcl=False)
        self.prepare_relaunch(base=minimal)
        original = {"TCL_LIBRARY": "existing-user-tcl", "TK_LIBRARY": "existing-user-tk"}
        with patch.dict(desktop_runtime.os.environ, original):
            self.assertTrue(desktop_runtime.relaunch_if_needed(self.root))
            environment = self.popen.call_args.kwargs["env"]
            for name, value in original.items():
                self.assertEqual(environment[name], value)
                self.assertEqual(desktop_runtime.os.environ[name], value)

    def test_unconfigured_compiled_package_has_clear_error_without_source_relaunch(self):
        self.prepare_relaunch(app=False)
        with patch("desktop_runtime.prepare_private_runtime") as prepare:
            with self.assertRaisesRegex(ValueError, "配置|运行时|编译"):
                desktop_runtime.relaunch_if_needed(self.root)
        prepare.assert_not_called()
        self.popen.assert_not_called()

    def test_unconfigured_child_relaunch_guard_prevents_infinite_process_chain(self):
        self.prepare_relaunch()
        with patch.dict(desktop_runtime.os.environ, {"YYS_DESKTOP_RUNTIME_RELAUNCH": str(self.root)}):
            with patch("desktop_runtime.prepare_private_runtime") as prepare:
                with self.assertRaisesRegex(ValueError, "配置|宿主|CLR"):
                    desktop_runtime.relaunch_if_needed(self.root)
        prepare.assert_not_called()
        self.popen.assert_not_called()

    def test_failed_process_creation_is_not_reported_as_successful_relaunch(self):
        self.prepare_relaunch()
        self.popen.side_effect = OSError("离线测试进程创建失败")
        with self.assertRaisesRegex(OSError, "进程创建失败"):
            desktop_runtime.relaunch_if_needed(self.root)
        self.popen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
