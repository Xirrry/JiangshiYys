"""为源码界面建立应用私有的CLR宿主；不改系统Python、ACL或.NET配置。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
CLR_CONFIG = '''<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <runtime>
    <loadFromRemoteSources enabled="true" />
  </runtime>
</configuration>
'''


def runtime_configured(executable):
    path = Path(executable).with_name(Path(executable).name + ".config")
    try:
        root = ET.fromstring(path.read_text(encoding="utf-8-sig"))
        value = root.find("./runtime/loadFromRemoteSources") if root.tag == "configuration" else None
        return value is not None and value.get("enabled", "").lower() == "true"
    except (OSError, ET.ParseError, UnicodeError):
        return False


def get_current_integrity_rid():
    """只读当前进程完整性；管理员标记不能代替实际的完整性级别。"""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    token = wintypes.HANDLE()
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    security = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    security.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                         ctypes.POINTER(wintypes.HANDLE)]
    security.OpenProcessToken.restype = wintypes.BOOL
    security.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    security.GetTokenInformation.restype = wintypes.BOOL
    security.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    security.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    security.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    security.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
    try:
        if not security.OpenProcessToken(kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
            return None
        needed = wintypes.DWORD()
        security.GetTokenInformation(token, 25, None, 0, ctypes.byref(needed))
        if not needed.value:
            return None
        data = ctypes.create_string_buffer(needed.value)
        if not security.GetTokenInformation(token, 25, data, len(data), ctypes.byref(needed)):
            return None
        # TOKEN_MANDATORY_LABEL 开头的 SID_AND_ATTRIBUTES 首字段为 SID 指针。
        sid = ctypes.cast(data, ctypes.POINTER(ctypes.c_void_p))[0]
        if not sid:
            return None
        count = int(security.GetSidSubAuthorityCount(sid)[0])
        if not 1 <= count <= 15:
            return None
        return int(security.GetSidSubAuthority(sid, count - 1)[0])
    except (OSError, ValueError):
        return None
    finally:
        if token:
            kernel.CloseHandle(token)


def runtime_cache_root():
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        raise ValueError("无法定位本机应用数据目录，无法创建桌面运行时")
    # 项目目录可能继承 Low 标签；在其中放置 EXE 会让启动器和采集进程降为 Low。
    # 使用应用的正常本机缓存目录，不调整任何目录标签或进程令牌。
    return Path(local) / "JiangshiYys" / "desktop-runtime"


def _write(path, data):
    if path.is_file() and path.read_bytes() == data:
        return
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def prepare_private_runtime(root, base_prefix=None, *, cache_root=None):
    if sys.version_info[:2] != (3, 12) or sys.maxsize <= 2**32:
        raise ValueError("源码启动器需要 Python 3.12 x64，请用该版本运行启动.bat")
    root = Path(root).resolve()
    base = Path(base_prefix or sys.base_prefix).resolve()
    required = ("python.exe", "pythonw.exe", "python312.dll")
    if any(not (base / name).is_file() for name in required):
        raise ValueError("Python 3.12运行时文件不完整，无法创建启动器私有宿主")
    search = [path for path in (base / "python312.zip", base / "Lib", base / "DLLs") if path.exists()]
    if not any(p.name in {"Lib", "python312.zip"} for p in search):
        raise ValueError("找不到Python标准库，请使用完整的Python3.12运行环境")
    digest = hashlib.sha256(str(base).encode("utf-8") + CLR_CONFIG.encode("utf-8"))
    for name in required:
        digest.update((base / name).read_bytes())
    cache = Path(cache_root if cache_root is not None else runtime_cache_root()).absolute()
    application = hashlib.sha256(os.path.normcase(str(root)).encode("utf-8")).hexdigest()[:16]
    folder = cache / application / ("cp312-x64-" + digest.hexdigest()[:16])
    parents = [folder, *folder.parents]
    if (not folder.resolve().is_relative_to(cache.resolve()) or
            any(p.is_symlink() or p.is_junction() for p in parents)):
        raise ValueError("私有运行时目录不允许链接到其他位置")
    folder.mkdir(parents=True, exist_ok=True)
    # 只更新本程序自己的已知文件，不删除任何历史宿主目录。
    names = (*required, "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll")
    for name in names:
        source, destination = base / name, folder / name
        if not source.is_file():
            continue
        data = source.read_bytes()
        if not destination.is_file() or destination.read_bytes() != data:
            _write(destination, data)
    paths = [*search, root, root / "vendor"]
    path_data = ("\n".join(str(p) for p in paths) + "\n").encode("utf-8")
    _write(folder / "python312._pth", path_data)
    for name in ("python.exe.config", "pythonw.exe.config"):
        _write(folder / name, CLR_CONFIG.encode("utf-8"))
    _write(folder / "host.json", json.dumps({"base_prefix": str(base), "application_root": str(root),
                                            "python": "3.12-x64"}, ensure_ascii=False, indent=2).encode("utf-8"))
    return folder / "python.exe"


def relaunch_if_needed(root):
    integrity = get_current_integrity_rid()
    if integrity is not None and integrity < 0x2000:
        raise ValueError("当前启动器以低完整性运行，Windows 会拒绝后台采集。"
                         "请退出后从正常安装的 Python 运行启动.bat，重新建立桌面宿主。")
    if runtime_configured(sys.executable):
        return False
    root = Path(root).resolve()
    script = root / "app.pyw"
    if not script.is_file():
        raise ValueError("便携运行时缺少应用级CLR配置，请重新解压包含runtime配置的完整安装包")
    if os.environ.get("YYS_DESKTOP_RUNTIME_RELAUNCH") == str(root):
        raise ValueError("私有CLR宿主配置未生效，详情见desktop-error.log")
    host = prepare_private_runtime(root)
    environment = dict(os.environ)
    environment["YYS_DESKTOP_RUNTIME_RELAUNCH"] = str(root)
    environment["PYTHONUTF8"] = "1"
    for key, directory in (("TCL_LIBRARY", "tcl8.6"), ("TK_LIBRARY", "tk8.6")):
        path = Path(sys.base_prefix) / "tcl" / directory
        if path.is_dir():
            environment[key] = str(path)
    subprocess.Popen([str(host.with_name("pythonw.exe")), "-B", str(script), *sys.argv[1:]],
                     cwd=root, env=environment, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return True
