"""可选离线插件：校验安装、独立依赖、受控子进程和增量日志。保留全部历史文件。"""
from __future__ import annotations

from collections import deque
from copy import deepcopy
from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import threading
import time
from uuid import uuid4
import zipfile

ROOT = Path(__file__).resolve().parent
PLUGIN_ID = "daily_assistant"
ACTIONS = {"daily_claim", "mail_claim", "gift_claim", "team_stamina", "check", "auto", "finish", "kirin", "snapshot", "daily_plan","enter_home","recover_home",
           "realm_4", "realm_2", "realm_all", "realm_9_refresh", "guild_raid", "six", "pact", "team_battle", "team_battle_watch"}
RUNTIME_EVENT_LIMIT = 200
RUNTIME_STEP_LIMIT = 100
RUNTIME_POSITION_LIMIT = 100000
RUNTIME_PAYLOAD_LIMIT = 65536
_BOOTSTRAP = """import os,sys,runpy
from pathlib import Path
entry=Path(sys.argv[1]).resolve();root=entry.parent.parent;vendor=root/'vendor'
sys.path[:0]=[str(root),str(vendor),str(vendor/'win32'),str(vendor/'win32/lib'),str(vendor/'Pythonwin')]
handles=[]
for path in [vendor/'pywin32_system32',vendor/'numpy.libs',vendor/'shapely.libs',vendor/'onnxruntime/capi']:
 if path.is_dir() and hasattr(os,'add_dll_directory'):handles.append(os.add_dll_directory(str(path)))
sys.argv=[str(entry),*sys.argv[2:]]
runpy.run_path(str(entry),run_name='__main__')
"""


# Windows CNG BCRYPT_RSAPUBLIC_BLOB. The matching private key stays on the build machine.
PUBLISHER_KEY = 'UlNBMQAMAAADAAAAgAEAAAAAAAAAAAAAAQABxfRl9chZ1YUGBIY/HhuW/61uup4vAk/M9c87ZW7CjxjWGmuWOIBPk+YueNak2GAeHJQPb+OU1gGGEyjxm0fOdbLxdwgiNeQPnUYrK2Tq4Ex0dIM3Y/Kup9+yQ6cRLI9Bjhi5U/RSuj5FnerwAsaCQ9A6w3Ii9dqM5krMKE6K/t8p2dQki8612LQUoUtrL//N9cjGD7+yCqxLRJdn7uQSTtbExuJUaF89XD1KtgFDcCb+GjAXOaFToAtR0HQL/7MnPKlvQ2wmuuvNO/NMiWyafN5GQ6X4rkN+zkiOEPr6t6CwuRk9HLoteQXIocQgkK7fUKDUOxlT8GkA5Q9hUsv9b9Vh6c+qPdQ8cMgmA46ZzU7lMfS5EzFrVZcuqnBKhDqZSiTDVxi9D0kjF85cE048NKHAQwFs8Z/lxFyrIT2dqNyG42ZsFmz7K3F0L2TQALg7IUwN/Yzgtd0QJe49DuW/hfL6xg6oJJta+mGza8SrnJxjLjp1YyZ6vusyyukYhySt'
HOST_API = 1
LEGACY_HASHES = {
    "68fc38f00f0a05e7a97cce8997749825ef7e72c19a93361231e1d1a27a4747aa": "0.4.44",
    "18904de7c7cb29bcb7fea854f954dac891dc5049d7b3618891639a15b97fe7c7": "0.4.45",
}


def supports(item, feature):
    if feature == "custom_workflow":
        return feature in (item.get("capabilities") or [])
    if item.get("capabilities") is not None:
        return feature in item["capabilities"]
    return tuple(map(int, item["version"].split("."))) >= ((0, 4, 44) if feature == "special" else (0, 4, 45))


def verify_manifest(manifest):
    import base64
    import ctypes as c
    signature = base64.b64decode(manifest.get("signature", ""), validate=True)
    if len(signature) != 384:
        raise ValueError("缺少有效的发布签名，旧版仅支持已核准的原包")
    unsigned = {k: v for k, v in manifest.items() if k != "signature"}
    digest = hashlib.sha256(json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("ascii")).digest()
    blob = base64.b64decode(PUBLISHER_KEY)
    api = c.WinDLL("bcrypt.dll", winmode=0x800)
    alg, key = c.c_void_p(), c.c_void_p()
    try:
        if (api.BCryptOpenAlgorithmProvider(c.byref(alg), "RSA", None, 0) or
                api.BCryptImportKeyPair(alg, None, "RSAPUBLICBLOB", c.byref(key), blob, len(blob), 0)):
            raise ValueError("无法加载发布公钥")
        padding = c.c_wchar_p("SHA256")
        if api.BCryptVerifySignature(key, c.byref(padding), digest, len(digest), signature, len(signature), 2):
            raise ValueError("助手发布签名校验失败")
    finally:
        if key.value:
            api.BCryptDestroyKey(key)
        if alg.value:
            api.BCryptCloseAlgorithmProvider(alg, 0)
    if manifest.get("host_api") != HOST_API or manifest.get("workspace_api") != 1:
        raise ValueError("助手接口不兼容，当前启动器支持 API 1，请升级启动器或选择兼容包")
    caps = manifest.get("capabilities")
    if not isinstance(caps, list) or not all(isinstance(x, str) for x in caps):
        raise ValueError("插件能力声明无效")
    if not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,8}){1,3}", manifest.get("version", "")):
        raise ValueError("插件版本格式无效")


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_member(name):
    if not isinstance(name, str) or not name or "\\" in name or ":" in name or "\x00" in name:
        raise ValueError("插件包包含不安全的文件路径")
    path = PurePosixPath(name)
    reserved = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
    if path.is_absolute() or any(p in {"", ".", ".."} or p.endswith((" ", ".")) or
                                 p.split(".")[0].lower() in reserved for p in name.split("/")):
        raise ValueError("插件包包含不安全的文件路径")
    return path


def _empty_execution():
    return {"version": 1, "available": False, "task": "", "steps": [], "current_step": None,
            "stage": "idle", "actual_page": None, "page_label": "", "skin": None,
            "waiting_for": [], "last_action": "", "message": "", "last_error": "", "updated_at": None}


def _runtime_text(value, limit, *, empty=False):
    return (type(value) is str and len(value) <= limit and (empty or bool(value.strip()))
            and not any(ord(char) < 32 and char not in "\n\r\t" for char in value))


def _valid_runtime(payload):
    """只接收版本一的有限JSON数据，不根据日志猜测执行状态。"""
    if type(payload) is not dict or type(payload.get("version")) is not int or payload["version"] != 1:
        return False
    event = payload.get("event")
    fields = {
        "plan": ({"task", "steps"}, set()),
        "step": ({"index", "total", "label", "status"}, set()),
        "page": ({"page", "page_label"}, {"skin", "score"}),
        "wait": ({"targets", "message"}, set()),
        "action": ({"action"}, {"page", "element"}),
        "phase": ({"label", "message"}, set()),
        "error": ({"message"}, set()),
        "finish": ({"outcome", "message"}, set()),
    }
    if type(event) is not str or event not in fields:
        return False
    required, optional = fields[event]
    if not required.issubset(payload) or set(payload) - required - optional - {"event", "version"}:
        return False
    try:
        if len(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")) > RUNTIME_PAYLOAD_LIMIT:
            return False
    except (TypeError, ValueError, RecursionError, UnicodeError):
        return False
    text = _runtime_text
    if event == "plan":
        steps = payload["steps"]
        if (not text(payload["task"], 160) or type(steps) is not list or len(steps) > RUNTIME_STEP_LIMIT):
            return False
        indices = set()
        for step in steps:
            if (type(step) is not dict or set(step) != {"index", "label"}
                    or type(step["index"]) is not int or not 1 <= step["index"] <= RUNTIME_POSITION_LIMIT
                    or step["index"] in indices or not text(step["label"], 160)):
                return False
            indices.add(step["index"])
        return True
    if event == "step":
        return (type(payload["index"]) is int and type(payload["total"]) is int
                and 1 <= payload["index"] <= payload["total"] <= RUNTIME_POSITION_LIMIT
                and text(payload["label"], 160) and type(payload["status"]) is str
                and payload["status"] in {"running", "success", "skipped", "failed"})
    if event == "page":
        score = payload.get("score")
        return ((payload["page"] is None or text(payload["page"], 128))
                and text(payload["page_label"], 160, empty=True)
                and (payload.get("skin") is None or text(payload["skin"], 128, empty=True))
                and (score is None or (type(score) in {int, float} and 0 <= score <= 1 and math.isfinite(score))))
    if event == "wait":
        targets = payload["targets"]
        return (type(targets) is list and len(targets) <= 20 and text(payload["message"], 1000, empty=True)
                and all(type(target) is dict and set(target) == {"page", "label"}
                        and text(target["page"], 128) and text(target["label"], 160) for target in targets))
    if event == "action":
        return (text(payload["action"], 500)
                and all(payload.get(key) is None or text(payload[key], 128) for key in ("page", "element")))
    if event == "phase":
        return text(payload["label"], 160) and text(payload["message"], 1000, empty=True)
    if event == "error":
        return text(payload["message"], 1000)
    return (type(payload["outcome"]) is str and payload["outcome"] in {"success", "error", "stopped"}
            and text(payload["message"], 1000, empty=True))


def _reduce_runtime(execution, payload, stamp, *, stopping=False):
    """合并已校验的事件；步骤、页面与等待各自来自真实事件。"""
    current = deepcopy(execution)
    event = payload["event"]
    before = current["page_label"] or "未识别页面"
    label = ""
    if event == "plan":
        current.update(task=payload["task"], steps=[{**step, "status": "pending"} for step in payload["steps"]],
                       current_step=None, stage="planned", waiting_for=[], last_action="", last_error="")
        label = payload["task"]
        message = "任务：" + label
    elif event == "step":
        step = {key: payload[key] for key in ("index", "label", "status")}
        rows = [row for row in current["steps"] if row["index"] != step["index"]] + [step]
        # 显示数量有界，但合法长流程的当前节点仍须接收并保留；循环回前面的
        # 节点时也不能因按序号裁剪而把当前节点裁掉。
        current["steps"] = sorted(rows[-RUNTIME_STEP_LIMIT:], key=lambda row: row["index"])
        current.update(current_step=step["index"], stage="error" if step["status"] == "failed" else "running",
                       waiting_for=[])
        label = step["label"]
        statuses = {"running": "执行中", "success": "成功", "skipped": "已跳过", "failed": "失败"}
        message = f"第 {step['index']}/{payload['total']} 步：{label}（{statuses[step['status']]}）"
    elif event == "page":
        page = payload["page"]
        label = payload["page_label"] or (page if page is not None else "未识别页面")
        current.update(actual_page=page, page_label=label, skin=payload.get("skin") if page is not None else None)
        message = "当前页面：" + label
    elif event == "wait":
        current["waiting_for"] = deepcopy(payload["targets"])
        current["stage"] = "waiting" if payload["targets"] else "running"
        label = "、".join(target["label"] for target in payload["targets"])
        message = payload["message"] or ("等待：" + label if label else "页面等待已结束")
    elif event == "action":
        current.update(last_action=payload["action"], waiting_for=[], stage="action")
        message = payload["action"]
    elif event == "phase":
        label = payload["label"]
        current.update(task=label, steps=[], current_step=None, waiting_for=[], last_action="", stage="phase")
        message = payload["message"] or label
    elif event == "error":
        message = payload["message"]
        current.update(last_error=message, waiting_for=[], stage="error")
    else:
        outcome = payload["outcome"]
        label = {"success": "当前阶段完成", "error": "任务失败", "stopped": "任务已停止"}[outcome]
        message = payload["message"] or label
        current.update(stage=outcome, waiting_for=[])
        if outcome == "error":
            current["last_error"] = current["last_error"] or message
    if stopping:
        current.update(stage="stopping", waiting_for=[])
    current.update(version=1, available=True, message=message, updated_at=stamp)
    row = {"time": stamp, "event": event, "message": message, "from_page": before,
           "to_page": current["page_label"] or "未识别页面", "step": current["current_step"], "label": label}
    return current, row


def _failure_context(execution, events, last_click):
    """只取本次子进程的已校验事件。超时清空等待状态后仍能回看最近目标。"""
    lines = []
    if execution.get("task"):
        lines.append("任务  " + execution["task"])
    index = execution.get("current_step")
    for step in execution.get("steps", []):
        if step["index"] == index:
            lines.append(f"步骤  第 {index} 步 · {step['label']}")
            break
    pages = []
    wait = action = ""
    for event in reversed(events):
        kind = event["event"]
        if kind == "plan":
            break
        if kind == "page" and len(pages) < 6:
            if not pages or pages[-1] != event["to_page"]:
                pages.append(event["to_page"])
        if kind == "wait" and event["label"] and not wait:
            wait = event["label"]
        if kind == "action" and not action:
            action = event["message"]
    if pages:
        lines.append("页面变化  " + " → ".join(reversed(pages)))
    elif execution.get("page_label"):
        lines.append("最近页面  " + execution["page_label"])
    if execution.get("skin"):
        lines.append("皮肤  " + execution["skin"])
    if wait:
        lines.append("最近等待  " + wait)
    if action:
        lines.append("最近操作  " + action)
    if last_click:
        lines.append("最近点击记录  " + last_click)
    return "\n".join(lines)[:4096]


def plan_log_path(folder, role, binding, day):
    scope = hashlib.sha256(json.dumps([role, binding]).encode()).hexdigest()
    return folder / f"daily-{day}-{scope}.jsonl"


class PluginManager:
    def __init__(self, root, catalog_root=None, python=None):
        self.root = Path(root).resolve()
        self.catalog_root = Path(catalog_root or (self.root / "plugin_packages")).resolve()
        executable = Path(python or sys.executable)
        console = executable.with_name("python.exe")
        self.python = str(console if executable.name.lower() == "pythonw.exe" and console.is_file() else executable)
        self._lock = threading.RLock()
        self._process = None
        self._install_thread = None
        self._installing = False
        self._phase = ""
        self._message = ""
        self._logs = deque(maxlen=1500)
        self._seq = 0
        self._task = {"active": False, "phase": "idle", "role_id": "", "action": "", "page": "", "started_at": None,
                      "execution": _empty_execution()}
        self._runtime_events = deque(maxlen=RUNTIME_EVENT_LIMIT)
        self._runtime_seq = 0
        self._log_path = None
        self.plan_binding = None
        self._last_plan_click = ""
        self._state_path = self.root / "data" / "plugins.json"
        self._state = self._read_state()

    def _read_state(self):
        self._inside(self._state_path)
        if not self._state_path.exists():
            return {}
        data = json.loads(self._state_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("plugins"), dict):
            raise ValueError("插件状态文件无效，请先保留该文件并检查配置")
        return data["plugins"]

    def _save(self, state):
        self._inside(self._state_path)
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._state_path.with_name("plugins-" + uuid4().hex + ".tmp")
        temporary.write_text(json.dumps({"schema_version": 1, "plugins": state}, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self._state_path)
        self._state = state

    def _catalog(self, plugin_id):
        if plugin_id != PLUGIN_ID:
            raise ValueError("不支持的插件标识")
        path = self.catalog_root / "catalog.json"
        if not path.is_file():
            return dict(id=PLUGIN_ID, package="unbundled.zip", version="", sha256=None)
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema_version") != 1:
            raise ValueError("不支持的插件目录版本")
        item = next((p for p in data.get("plugins", []) if p.get("id") == plugin_id), None)
        if item is None or not re.fullmatch(r"[0-9a-f]{64}", str(item.get("sha256", ""))):
            raise ValueError("插件清单缺少有效的安装包校验值")
        safe_member(item["package"])
        if len(PurePosixPath(item["package"]).parts) != 1:
            raise ValueError("插件安装包应位于目录清单旁")
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", str(item.get("version", ""))):
            raise ValueError("插件版本格式无效")
        return item

    def _installed(self, plugin_id):
        record = self._state.get(plugin_id)
        if not record:
            return None, None
        relative = record.get("path", "")
        safe_member(relative)
        self._inside(self.root / relative)
        folder = (self.root / relative).resolve()
        base = (self.root / "plugins" / plugin_id).resolve()
        if not folder.is_relative_to(base) or not (folder / "payload" / "tools" / "plugin_worker.py").is_file():
            raise ValueError("已安装插件文件缺失或目录不正确，请重新安装")
        return record, folder / "payload"

    def _inside(self, path):
        path = Path(path)
        if not path.resolve().is_relative_to(self.root):
            raise ValueError("插件目录不能指向启动器目录以外")
        current = self.root
        for part in path.relative_to(self.root).parts:
            current = current / part
            if current.is_symlink() or current.is_junction():
                raise ValueError("插件目录不允许符号链接或目录联接")
        return path

    def _log(self, text, level="信息"):
        with self._lock:
            self._seq += 1
            row = {"seq": self._seq, "time": datetime.now().strftime("%H:%M:%S"), "level": level, "text": str(text)[:20000]}
            if self._task.get("active"):
                row["role_id"] = self._task.get("role_id")
                # Legacy plugins report settled rounds in two fixed messages. Display only.
                pattern = {"six": r"已返回净佛刹，完成 (\d{1,3})/(\d{1,3}) 轮",
                           "pact": r"双方结算完成，已打 (\d{1,3})/(\d{1,3}) 场"}.get(self._task.get("action"))
                match = re.match(pattern, row["text"]) if pattern else None
                if match and 0 < int(match[1]) <= int(match[2]) <= 100:
                    self._task["settled"] = dict(done=int(match[1]), total=int(match[2]))
            self._logs.append(row)
            if self._log_path is not None:
                try:
                    path = self._log_path
                    if self.plan_binding:
                        now = datetime.now(timezone(timedelta(hours=8)))
                        path = plan_log_path(path.parent, self._task['role_id'], self.plan_binding, now.date().isoformat())
                        self._inside(path)
                        row = dict(row, time=now.strftime('%H:%M:%S'))
                        if level == "错误" or "fail_" in row["text"]:
                            context = _failure_context(self._task.get("execution") or {},
                                                       self._runtime_events, self._last_plan_click)
                            if context:
                                row["diagnostic"] = context
                        elif re.search(r"@\s*[(（]\s*\d+\s*[,，]\s*\d+\s*[)）]", row["text"]):
                            self._last_plan_click = row["time"] + "  " + row["text"][:500]
                    with path.open("a", encoding="utf-8") as stream:
                        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                except OSError:
                    pass

    def _worker_log(self, proc, text, level="信息"):
        with self._lock:
            if self._process is proc:
                self._log(text, level)

    def _runtime(self, proc, payload):
        with self._lock:
            if self._process is not proc or not _valid_runtime(payload):
                return False
            stamp = datetime.now().isoformat(timespec="milliseconds")
            execution, row = _reduce_runtime(self._task.get("execution") or _empty_execution(), payload,
                                             stamp, stopping=self._task["phase"] == "stopping")
            self._task["execution"] = execution
            if payload["event"] == "page":
                self._task["page"] = execution["page_label"]
            self._runtime_seq += 1
            self._runtime_events.append({"seq": self._runtime_seq, **row})
            return True

    def task_snapshot(self):
        """Fast status for the scheduler. Avoid reading the catalog and logs every tick."""
        with self._lock:
            return deepcopy(self._task)

    def status(self, after=0, *, summary=False):
        if type(after) is not int or after < 0:
            raise ValueError("日志游标无效")
        with self._lock:
            item = self._catalog(PLUGIN_ID)
            error = ""
            try:
                record, _payload = self._installed(PLUGIN_ID)
            except ValueError as exc:
                record, error = None, str(exc)
            installed = record is not None
            enabled = installed and record.get("enabled") is True
            package = self.catalog_root / item["package"]
            phase = self._phase or ("ready" if enabled else "disabled" if installed else "not_installed")
            message = self._message or error or ("已安装，可在日常助手中手动运行或分配方案" if enabled else "已停用，数据与版本保留" if installed else "未安装，不会加载助手或OCR依赖")
            public = {"id": PLUGIN_ID, "name": item.get("name", "日常助手"), "description": item.get("description", ""),
                      "version": record["version"] if installed else item["version"], "installed": installed,
                      "enabled": enabled, "available": bool(item["sha256"]) and package.is_file(),
                      "workflow_parameters": True,
                      "installed_at": record.get("installed_at") if installed else None,
                      "capabilities": record.get("capabilities") if installed else None, "phase": "error" if error else phase, "message": message}
            if summary:
                # Navigation does not consume log history or runtime events.
                return {"items": [public], "task": deepcopy(self._task)}
            # 前端重连到新进程时允许游标归零。
            cursor = 0 if after > self._seq else after
            return {"items": [public], "task": deepcopy(self._task),
                    "logs": [dict(row) for row in self._logs if row["seq"] > cursor], "cursor": self._seq,
                    "runtime_events": deepcopy(list(self._runtime_events))}

    def task_library(self, op, **params):
        with self._lock:
            record, payload = self._installed(PLUGIN_ID)
            if self._installing or not record or not record.get("enabled") or not supports(record, "custom_workflow"):
                raise ValueError("请先启用支持自定义任务的日常助手")
        command = dict(action="task_library", op=op, **params)
        proc = subprocess.run(self._command(payload), cwd=payload, env=self._environment(),
                              input=json.dumps(command) + "\n", text=True, encoding="utf-8", errors="replace",
                              capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        message = "任务库检查失败"
        for line in proc.stdout.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("kind") == "library" and proc.returncode == 0:
                return event["payload"]
            if event.get("kind") == "log":
                message = str(event["payload"].get("text", message))
        raise ValueError(message[:300])

    def workspace_ui(self):
        with self._lock:
            record, payload = self._installed(PLUGIN_ID)
            if not record or not record.get("enabled") or not record.get("workspace_api"):
                return None
            manifest = json.loads((payload.parent / "plugin.json").read_bytes())
            verify_manifest(manifest)
            if manifest["version"] != record["version"] or manifest["id"] != PLUGIN_ID:
                raise ValueError("助手页面与安装记录不匹配")
            result = {}
            for ext in ("js", "css"):
                name = "frontend/dist/assistant." + ext
                path = payload / name
                self._inside(path)
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() != manifest["files"]["payload/" + name]:
                    raise ValueError("助手页面文件校验失败")
                result[ext] = data.decode("utf-8")
            return result

    def install(self, plugin_id, source=None):
        with self._lock:
            item = self._catalog(plugin_id)
            if self._installing or self._task["active"]:
                raise ValueError("请先结束当前插件操作")
            package = Path(source) if source is not None else self.catalog_root / item["package"]
            if not package.is_file() or (source is None and not item["sha256"]):
                raise ValueError("未找到安装包，请导入兼容的日常助手离线插件包")
            self._installing, self._phase, self._message = True, "installing", "正在校验并安装插件，请稍候"
            self._install_thread = threading.Thread(target=self._install, args=(item, package, source is not None), name="可选插件安装", daemon=True)
            self._install_thread.start()
        return self.status()

    def _install(self, item, package, imported=False):
        try:
            if package.stat().st_size > 512 * 1024 * 1024:
                raise ValueError("插件包超出大小限制")
            with package.open("rb") as stream, zipfile.ZipFile(stream) as archive:
                stream.seek(0)
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if not imported and digest != item["sha256"]:
                    raise ValueError("插件安装包校验不一致")
                infos = archive.infolist()
                if len(infos) > 50000 or sum(info.file_size for info in infos) > 1024 * 1024 * 1024:
                    raise ValueError("插件安装包超出大小限制")
                names = set()
                files = {}
                for info in infos:
                    safe_member(info.filename.rstrip("/") if info.is_dir() else info.filename)
                    if stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 1:
                        raise ValueError("插件包不允许链接或加密文件")
                    if info.is_dir():
                        continue
                    folded = info.filename.casefold()
                    if folded in names:
                        raise ValueError("插件包包含重复文件路径")
                    names.add(folded)
                    files[info.filename] = info
                if "plugin.json" not in files or files["plugin.json"].file_size > 8 * 1024 * 1024:
                    raise ValueError("插件包缺少有效清单")
                manifest = json.loads(archive.read("plugin.json"))
                signed = "signature" in manifest or "host_api" in manifest
                if signed:
                    verify_manifest(manifest)
                    if imported:
                        item = dict(item, version=manifest["version"])
                    if not {"payload/frontend/dist/assistant.js", "payload/frontend/dist/assistant.css"} <= files.keys():
                        raise ValueError("缺少助手页面")
                elif digest != item["sha256"]:
                    if digest not in LEGACY_HASHES:
                        raise ValueError("未签名的旧版安装包校验失败")
                    item = dict(item, version=LEGACY_HASHES[digest])
                if (manifest.get("schema_version") != 1 or manifest.get("id") != item["id"] or
                        manifest.get("version") != item["version"] or manifest.get("entrypoint") != "tools/plugin_worker.py" or
                        manifest.get("python_requires") != "3.12" or manifest.get("resolution") != [960, 540]):
                    raise ValueError("插件清单与当前安装项不匹配")
                declared = manifest.get("files")
                if not isinstance(declared, dict) or set(files) != {"plugin.json", *declared}:
                    raise ValueError("插件文件列表与清单不一致")
                for name, digest in declared.items():
                    safe_member(name)
                    if not name.startswith("payload/") or not re.fullmatch(r"[0-9a-f]{64}", str(digest)):
                        raise ValueError("插件文件清单不正确")
                if "payload/tools/plugin_worker.py" not in declared:
                    raise ValueError("插件缺少受控工作进程入口")
                folder = self.root / "plugins" / item["id"] / "versions" / (item["version"] + "-" + uuid4().hex)
                self._inside(folder)
                folder.mkdir(parents=True, exist_ok=False)
                for name, info in files.items():
                    destination = folder.joinpath(*PurePosixPath(name).parts)
                    self._inside(destination)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    digest = hashlib.sha256()
                    with archive.open(info) as src, destination.open("xb") as dst:
                        while block := src.read(1024 * 1024):
                            digest.update(block)
                            dst.write(block)
                    if name != "plugin.json" and digest.hexdigest() != declared[name]:
                        raise ValueError("插件文件校验失败：" + name)
            with self._lock:
                self._message = "文件已校验，正在检查插件独立运行环境"
            self._probe(folder / "payload")
            with self._lock:
                state = deepcopy(self._state)
                state[item["id"]] = {"version": item["version"], "enabled": True,
                                      "path": folder.relative_to(self.root).as_posix(), "installed_at": datetime.now().isoformat()}
                if signed:
                    state[item["id"]].update(workspace_api=1, capabilities=manifest["capabilities"])
                self._save(state)
                self._phase, self._message = "ready", "安装完成，默认手动运行"
                self._log("日常助手安装完成；历史版本和用户数据均保留")
        except Exception as exc:
            with self._lock:
                self._phase, self._message = "error", "安装失败：" + str(exc)
                self._log(self._message, "错误")
        finally:
            with self._lock:
                self._installing = False

    def _environment(self):
        storage = self._inside(self.root / "data" / "plugin-data" / PLUGIN_ID)
        return {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
                "YYS_ASSISTANT_DATA_ROOT": str(storage)}

    def _command(self, payload, probe=False):
        return [self.python, "-X", "utf8", "-u", "-B", "-c", _BOOTSTRAP,
                str(payload / "tools" / "plugin_worker.py"), *(["--probe"] if probe else [])]

    def _probe(self, payload):
        if sys.version_info[:2] != (3, 12) or sys.maxsize <= 2**32:
            raise ValueError("插件需要启动器的 Python 3.12 x64 运行时")
        result = subprocess.run(self._command(payload, True), env=self._environment(), cwd=payload,
                                capture_output=True, encoding="utf-8", errors="replace", timeout=90,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        records = []
        for line in result.stdout.splitlines():
            try:
                records.append(json.loads(line))
            except ValueError:
                continue
        if result.returncode or not any(r.get("kind") == "ready" and r.get("payload", {}).get("ok") is True for r in records if isinstance(r, dict)):
            raise ValueError("插件运行环境检查失败：" + (result.stderr or result.stdout)[-2500:])

    def enable(self, plugin_id):
        return self._enabled(plugin_id, True)

    def disable(self, plugin_id):
        return self._enabled(plugin_id, False)

    def _enabled(self, plugin_id, enabled):
        with self._lock:
            self._catalog(plugin_id)
            record, _payload = self._installed(plugin_id)
            if record is None:
                raise ValueError("请先安装插件")
            if self._installing or self._task["active"]:
                raise ValueError("请先停止插件任务")
            state = deepcopy(self._state)
            state[plugin_id]["enabled"] = enabled
            self._save(state)
            self._phase, self._message = "", ""
        return self.status()

    def start(self, plugin_id, job):
        with self._lock:
            self._catalog(plugin_id)
            record, payload = self._installed(plugin_id)
            if record is None or record.get("enabled") is not True:
                raise ValueError("请先安装并启用日常助手")
            if self._task["active"] or self._installing:
                raise ValueError("已有插件操作正在运行")
            if not isinstance(job, dict) or job.get("action") not in ACTIONS | {"custom_workflow"} or not isinstance(job.get("target"), dict):
                raise ValueError("插件任务参数不正确")
            if job["action"] == "custom_workflow":
                if not supports(record, "custom_workflow") or not re.fullmatch("[a-f0-9]{64}", job.get("digest", "")):
                    raise ValueError("自定义任务编号无效或插件不支持")
            if job["action"] in {"team_battle", "team_battle_watch"} and not supports(record, "team_battle"):
                raise ValueError("同心队协战需要 0.4.45 或更高版本插件")
            folder = self.root / "data" / "plugin-data" / plugin_id / "logs"
            self._inside(folder)
            folder.mkdir(parents=True, exist_ok=True)
            self._log_path = folder / (datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:8] + ".jsonl")
            proc = subprocess.Popen(self._command(payload), cwd=payload, env=self._environment(),
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    encoding="utf-8", errors="replace", bufsize=1,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self._process = proc
            self._task = {"active": True, "phase": "running", "role_id": job.get("role_id", ""),
                          "action": job["action"], "page": "", "started_at": time.time(),
                          "execution": _empty_execution()}
            self._runtime_events.clear()
            self._last_plan_click = ""
            self._runtime_seq = 0
            try:
                proc.stdin.write(json.dumps(job, ensure_ascii=False) + "\n")
                proc.stdin.flush()
            except Exception:
                self._terminate_owned(proc)
                if proc.poll() is not None:
                    self._process, self._task["active"] = None, False
                    self._task["phase"] = "error"
                raise
            threading.Thread(target=self._read_worker, args=(proc,), name="日常助手日志", daemon=True).start()
        return self.status()

    def _read_worker(self, proc):
        outcome = None
        try:
            for line in proc.stdout:
                with self._lock:
                    if self._process is not proc:
                        continue
                if len(line) > 262144:
                    continue
                try:
                    event = json.loads(line)
                except RecursionError:
                    # 单条结构过深的无效消息不能终止读取或改变正在执行的任务。
                    continue
                except ValueError:
                    self._worker_log(proc, line.strip(), "提示")
                    continue
                if not isinstance(event, dict):
                    continue
                kind, value = event.get("kind"), event.get("payload")
                with self._lock:
                    if self._process is not proc:
                        continue
                    if kind == "runtime":
                        self._runtime(proc, value)
                    elif kind == "log" and isinstance(value, dict):
                        self._log(value.get("text", ""), value.get("level", "信息"))
                    elif kind == "page" and (value is None or _runtime_text(value, 160, empty=True)):
                        self._task["page"] = value or ""
                    elif kind == "target_size" and isinstance(value, dict):
                        self._log("任务使用的游戏客户区：" + "×".join(map(str, value.get("size", []))))
                    elif kind == "done" and isinstance(value, str) and value in {"success", "error", "stopped"}:
                        outcome = value
            code = proc.wait()
            if outcome is None or (code and outcome == "success"):
                outcome = "error"
                self._worker_log(proc, "插件进程提前退出，请查看上方运行日志", "错误")
        except Exception as exc:
            outcome = "error"
            self._worker_log(proc, "读取插件状态失败：" + str(exc), "错误")
        finally:
            if proc.poll() is None:
                self._terminate_owned(proc)
            for stream in (proc.stdin, proc.stdout):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
            with self._lock:
                if self._process is proc:
                    if proc.poll() is not None:
                        self._process = None
                        self._task.update(active=False, phase=outcome or "error")
                        execution = self._task.get("execution")
                        if execution is not None and execution["available"]:
                            execution.update(stage=outcome or "error", waiting_for=[],
                                             updated_at=datetime.now().isoformat(timespec="milliseconds"))
                            if outcome == "error" and not execution["last_error"]:
                                execution["last_error"] = "插件进程未正常完成，请查看运行日志"
                    else:
                        self._task.update(active=True, phase="stopping")
                        execution = self._task.get("execution")
                        if execution is not None:
                            execution.update(stage="stopping", waiting_for=[], message="正在停止任务",
                                             updated_at=datetime.now().isoformat(timespec="milliseconds"))
                        self._log("插件进程尚未结束，已禁止开始第二个任务", "错误")

    def _terminate_owned(self, proc):
        """只清理由本管理器创建的助手进程，绝不按PID终止游戏。"""
        try:
            if proc.poll() is None:
                try:
                    proc.stdin.write('{"command":"stop"}\n')
                    proc.stdin.flush()
                except (OSError, ValueError, AttributeError):
                    pass
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired) as exc:
            self._worker_log(proc, "结束助手进程时出现问题：" + str(exc), "错误")

    def _stop_watchdog(self, proc):
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self._worker_log(proc, "助手未及时响应停止，正在结束插件工作进程；游戏窗口保留", "提示")
            self._terminate_owned(proc)
        except OSError:
            pass

    def stop(self, plugin_id):
        with self._lock:
            self._catalog(plugin_id)
            proc = self._process
            if proc is not None and proc.poll() is None:
                if self._task["phase"] == "stopping":
                    return self.status()
                # Mark the request before touching a pipe that may already be closed.
                self._task["phase"] = "stopping"
                execution = self._task.get("execution")
                if execution is not None:
                    execution.update(stage="stopping", waiting_for=[], message="正在停止任务")
                try:
                    proc.stdin.write('{"command":"stop"}\n')
                    proc.stdin.flush()
                except (OSError, ValueError):
                    self._log("助手控制管道已关闭，等待工作进程退出", "提示")
                else:
                    self._log("已请求停止助手任务；游戏窗口保持运行", "提示")
                threading.Thread(target=self._stop_watchdog, args=(proc,), name="插件停止检查", daemon=True).start()
        return self.status()
