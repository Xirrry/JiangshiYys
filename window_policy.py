"""Optional policies for tracked game windows; never reads game memory.

The controller receives copied launcher state and performs native work on its
own worker, outside the desktop bridge lock. Only CPU priority is changed by
background saving. Window locking applies only to normal windows.
"""
from contextlib import contextmanager
import copy
import ctypes as C
from ctypes import wintypes as W
import math
import threading

import window_layout


DEFAULTS = {'background_saving': False, 'lock_position': False, 'lock_size': False}
BELOW_NORMAL = 0x4000
NORMAL = 0x20
# Do not lower realtime tasks or raise an already-low process.
LOWERABLE = {NORMAL, 0x8000, 0x80}


def normalize(value=None):
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise ValueError('窗口策略格式无效')
    result = {key: value.get(key, default) for key, default in DEFAULTS.items()}
    if any(type(flag) is not bool for flag in result.values()):
        raise ValueError('窗口策略开关必须为布尔值')
    return result


def _identity(state):
    if not isinstance(state, dict):
        raise ValueError('窗口进程信息无效')
    result = []
    for key in ('pid', 'stamp'):
        value = state.get(key)
        if isinstance(value, str) and value.isdecimal():
            value = int(value)
        if type(value) is not int or value <= 0:
            raise ValueError('窗口进程身份无效')
        result.append(value)
    return tuple(result)


def _rectangle(value):
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError('窗口锁定坐标无效')
    if any(type(v) is not int for v in value) or min(value[2:]) <= 0:
        raise ValueError('窗口锁定坐标无效')
    return tuple(value)


class ProcessIdentityError(ValueError):
    """The process ended or the PID now refers to a different process."""


class NativeBackend:
    """Minimum-access Win32 operations, with creation time checked on the handle."""

    def __init__(self, stamp_fn, *, kernel=None, user=None):
        self.stamp_fn = stamp_fn
        self.kernel = kernel or C.WinDLL('kernel32', use_last_error=True)
        self.user = user or window_layout.api()
        signatures = (
            ('OpenProcess', [W.DWORD, W.BOOL, W.DWORD], W.HANDLE),
            ('GetProcessTimes', [W.HANDLE] + [C.POINTER(W.FILETIME)] * 4, W.BOOL),
            ('WaitForSingleObject', [W.HANDLE, W.DWORD], W.DWORD),
            ('GetPriorityClass', [W.HANDLE], W.DWORD),
            ('SetPriorityClass', [W.HANDLE, W.DWORD], W.BOOL),
            ('CloseHandle', [W.HANDLE], W.BOOL),
        )
        for name, arguments, result in signatures:
            function = getattr(self.kernel, name)
            function.argtypes, function.restype = arguments, result
        self.user.GetForegroundWindow.argtypes = []
        self.user.GetForegroundWindow.restype = W.HWND

    def _verify(self, handle, expected_stamp):
        state = self.kernel.WaitForSingleObject(handle, 0)
        if state == 0:
            raise ProcessIdentityError('角色进程已退出，停止窗口策略')
        if state != 258:
            raise OSError('无法确认角色进程状态')
        times = [W.FILETIME() for _ in range(4)]
        if not self.kernel.GetProcessTimes(handle, *(C.byref(item) for item in times)):
            raise C.WinError(C.get_last_error())
        actual = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        if actual != expected_stamp:
            raise ProcessIdentityError('角色进程身份已变化，停止窗口策略')

    @contextmanager
    def _process(self, state, *, write=False):
        pid, stamp = _identity(state)
        # QUERY_LIMITED_INFORMATION | SYNCHRONIZE; no VM access or quotas.
        access = 0x1000 | 0x100000 | (0x200 if write else 0)
        handle = self.kernel.OpenProcess(access, False, pid)
        if not handle:
            if C.get_last_error() == 87:
                raise ProcessIdentityError('角色进程已退出，停止窗口策略')
            raise OSError('无法访问角色进程以调整后台优先级')
        try:
            self._verify(handle, stamp)
            yield handle
        finally:
            self.kernel.CloseHandle(handle)

    def foreground_pid(self):
        hwnd = self.user.GetForegroundWindow()
        if not hwnd:
            return None
        owner = W.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, C.byref(owner))
        return int(owner.value) or None

    def priority(self, state):
        with self._process(state) as handle:
            value = self.kernel.GetPriorityClass(handle)
            if not value:
                raise C.WinError(C.get_last_error())
            self._verify(handle, _identity(state)[1])
            return int(value)

    def change_priority(self, state, expected, desired):
        # Both the comparison and mutation use the same verified handle.
        with self._process(state, write=True) as handle:
            current = self.kernel.GetPriorityClass(handle)
            if not current:
                raise C.WinError(C.get_last_error())
            if int(current) != expected:
                return False
            self._verify(handle, _identity(state)[1])
            if not self.kernel.SetPriorityClass(handle, desired):
                raise C.WinError(C.get_last_error())
            return True

    def normal_rect(self, state):
        hwnd = window_layout.guarded_window(state, self.stamp_fn)
        window_layout._verify_tracked_window(hwnd, state, self.stamp_fn, self.user)
        if self.user.IsIconic(hwnd) or self.user.IsZoomed(hwnd):
            return None
        _, rectangle = window_layout.visible_bounds(hwnd, self.user)
        window_layout._verify_tracked_window(hwnd, state, self.stamp_fn, self.user)
        if self.user.IsIconic(hwnd) or self.user.IsZoomed(hwnd):
            return None
        return _rectangle((rectangle.left, rectangle.top,
                           rectangle.right - rectangle.left, rectangle.bottom - rectangle.top))

    def place(self, state, rectangle):
        return window_layout.act(state, self.stamp_fn, rectangle=rectangle,
                                 normal_only=True, timeout=.8)


def _blocked_hit(hit, position, size):
    # HTCAPTION, HTLEFT..HTBOTTOMRIGHT, HTGROWBOX. Left/top resize
    # moves the origin too. Right and bottom can resize with position fixed.
    if hit == 2:
        return position
    if hit == 4 or 10 <= hit <= 17:
        return size or (position and hit in (10, 12, 13, 14, 16))
    return False


class _FrameGuard:
    """Reject only the start of native frame drags, outside the game process."""
    def __init__(self, stamp_fn, report):
        self.stamp_fn, self.report = stamp_fn, report
        self.targets = {}
        self.thread = None
        self.tid = None
        self.user = u = C.WinDLL('user32', use_last_error=True)
        self.callback_type = C.WINFUNCTYPE(C.c_ssize_t, C.c_int, W.WPARAM, W.LPARAM)
        for name, args, result in (
            ('WindowFromPoint', [W.POINT], W.HWND),
            ('GetWindowThreadProcessId', [W.HWND, C.POINTER(W.DWORD)], W.DWORD),
            ('IsZoomed', [W.HWND], W.BOOL), ('IsIconic', [W.HWND], W.BOOL),
            ('SendMessageTimeoutW', [W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT,
                                     W.UINT, C.POINTER(C.c_size_t)], C.c_ssize_t),
            ('SetWindowsHookExW', [C.c_int, self.callback_type, W.HINSTANCE, W.DWORD], W.HANDLE),
            ('CallNextHookEx', [W.HANDLE, C.c_int, W.WPARAM, W.LPARAM], C.c_ssize_t),
            ('UnhookWindowsHookEx', [W.HANDLE], W.BOOL),
            ('PostThreadMessageW', [W.DWORD, W.UINT, W.WPARAM, W.LPARAM], W.BOOL),
        ):
            fn = getattr(u, name)
            fn.argtypes, fn.restype = args, result

    def blocked(self, pt):
        u = self.user
        hwnd = u.WindowFromPoint(pt)
        target = self.targets.get(hwnd)
        if not target or u.IsIconic(hwnd) or u.IsZoomed(hwnd):
            return False
        pid, stamp, position, size = target
        owner = W.DWORD()
        u.GetWindowThreadProcessId(hwnd, C.byref(owner))
        if owner.value != pid:
            return False
        # Ask the actual frame so title buttons and game content pass through.
        result = C.c_size_t()
        point = (pt.x & 65535) | ((pt.y & 65535) << 16)
        if not u.SendMessageTimeoutW(hwnd, 0x84, 0, point, 0x22, 25, C.byref(result)):
            return False
        return (_blocked_hit(result.value, position, size)
                and self.targets.get(hwnd) == target and self.stamp_fn(pid) == stamp)

    def update(self, targets):
        self.targets = targets
        if not targets:
            if self.tid:
                self.user.PostThreadMessageW(self.tid, 0, 0, 0)
        elif not self.thread or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._pump, name='window-frame-lock', daemon=True)
            self.thread.start()

    def _pump(self):
        u = self.user
        @self.callback_type
        def check(code, event, data):
            if code == 0 and event == 0x201 and self.targets:
                try:
                    if self.blocked(W.POINT.from_address(data)):
                        return 1
                except Exception:
                    pass
            return u.CallNextHookEx(None, code, event, data)

        msg = W.MSG()
        u.PeekMessageW(C.byref(msg), None, 0, 0, 0)
        self.tid = threading.get_native_id()
        handle = u.SetWindowsHookExW(14, check, None, 0)
        try:
            if not handle:
                self.report('', 'frame', '无法启用拖动拦截，已保留位置和大小复位')
                return
            while self.targets and u.GetMessageW(C.byref(msg), None, 0, 0) > 0:
                u.DispatchMessageW(C.byref(msg))
        finally:
            if handle:
                u.UnhookWindowsHookEx(handle)
            self.tid = None



class Controller:
    """Manage opt-in policies without performing native work in update().

    update(rows): rows contain id, state={pid,stamp}, and the three bool flags.
    suspend_geometry(ids): wrap explicit placement/drag operations in this
      context; set_geometry() on success records the new intended rectangle.
      A successful context without an explicit rectangle recaptures it later.
    close(): restore CPU priorities even if a window correction is still ending.

    backend and start=False support isolated deterministic tests. A backend has
    foreground_pid(), priority(state), change_priority(state,expected,desired),
    normal_rect(state), and place(state,rect), each with bounded native work.
    """

    def __init__(self, stamp_fn, *, interval=1.0, backend=None, on_error=None, start=True):
        if isinstance(interval, bool) or not isinstance(interval, (int, float)) or not math.isfinite(interval) or not .1 <= interval <= 10:
            raise ValueError('窗口策略检查间隔无效')
        self.stamp_fn, self.interval = stamp_fn, interval
        self._backend = backend
        self.on_error = on_error
        self._state_lock = threading.RLock()
        self._priority_lock = threading.RLock()
        self._geometry_gate = threading.RLock()
        self._targets, self._geometry, self._revisions = {}, {}, {}
        self._records, self._priorities, self._errors = {}, {}, {}
        self._wake, self._stop = threading.Event(), threading.Event()
        self._guard = _FrameGuard(stamp_fn, self._report) if start and (backend is None or isinstance(backend, NativeBackend)) else None
        self._thread = None
        if start:
            self._thread = threading.Thread(target=self._run, name='tracked-window-policy', daemon=True)
            self._thread.start()

    @property
    def backend(self):
        if self._backend is None:
            self._backend = NativeBackend(self.stamp_fn)
        return self._backend

    def update(self, rows):
        if not isinstance(rows, (list, tuple)):
            raise ValueError('窗口策略列表无效')
        targets, seen = {}, set()
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id']:
                raise ValueError('窗口策略角色无效')
            key = row['id']
            if key in seen:
                raise ValueError('窗口策略角色不能重复')
            seen.add(key)
            options = normalize(row)
            if any(options.values()):
                pid, stamp = _identity(row.get('state'))
                targets[key] = {'id': key, 'state': {'pid': pid, 'stamp': stamp}, **options}
        with self._state_lock:
            if self._stop.is_set():
                return False
            if targets == self._targets:
                return False
            for key, row in targets.items():
                previous = self._targets.get(key)
                if previous and any(previous[flag] != row[flag] for flag in ('lock_position', 'lock_size')):
                    self._revisions[key] = self._revisions.get(key, 0) + 1
                    self._geometry.pop(key, None)
            self._targets = targets
            if self._guard:
                allowed = {(*_identity(r['state']), r['lock_position'], r['lock_size'])
                           for r in targets.values()}
                self._guard.update({h: t for h, t in self._guard.targets.items() if t in allowed})
            for key in list(self._geometry):
                if key not in targets or self._geometry[key]['identity'] != _identity(targets[key]['state']):
                    self._geometry.pop(key, None)
            self._wake.set()
        return True

    def set_geometry(self, key, rectangle, expected_state=None):
        rectangle = _rectangle(rectangle)
        expected = _identity(expected_state) if expected_state is not None else None
        with self._state_lock:
            if key not in self._targets or self._stop.is_set():
                return False
            identity = _identity(self._targets[key]['state'])
            if expected is not None and expected != identity:
                return False
            self._revisions[key] = self._revisions.get(key, 0) + 1
            self._geometry[key] = {'identity': identity, 'rectangle': rectangle}
            self._wake.set()
        return True

    @contextmanager
    def suspend_geometry(self, ids):
        keys = list(ids)
        # At most the current bounded correction completes before yielding.
        # This gate never holds the desktop API's global configuration lock.
        with self._geometry_gate:
            with self._state_lock:
                before = {key: self._revisions.get(key, 0) for key in keys}
                identities = {key: _identity(self._targets[key]['state']) if key in self._targets else None for key in keys}
            succeeded = False
            try:
                yield
                succeeded = True
            finally:
                if succeeded:
                    with self._state_lock:
                        for key in keys:
                            current = _identity(self._targets[key]['state']) if key in self._targets else None
                            if current != identities[key]:
                                continue
                            if self._revisions.get(key, 0) == before[key]:
                                self._revisions[key] = before[key] + 1
                                self._geometry.pop(key, None)
                        self._wake.set()

    def _report(self, key, action, error):
        message = str(error) or type(error).__name__
        marker = (key, action)
        with self._state_lock:
            if self._errors.get(marker) == message:
                return
            self._errors[marker] = message
        if self.on_error:
            try:
                self.on_error(key, message)
            except Exception:
                pass

    def _clear_error(self, key, action):
        with self._state_lock:
            self._errors.pop((key, action), None)

    def _restore_priority(self, token):
        if token.get('original') is not None:
            # An external priority change must never be replaced with a stale one.
            self.backend.change_priority(token['state'], BELOW_NORMAL, token['original'])
            token['original'] = None

    def _priority(self, key, row, foreground):
        with self._priority_lock:
            if self._stop.is_set():
                return
            with self._state_lock:
                if self._targets.get(row['id']) != row:
                    return
            token = self._priorities.setdefault(key, {'state': row['state'], 'original': None, 'external': False})
            current = self.backend.priority(row['state'])
            if token['original'] is not None and current != BELOW_NORMAL:
                token['original'], token['external'] = None, True
            # An unavailable foreground (including desktop transitions) must
            # not leave a possibly interactive process at our lowered class.
            if not row['background_saving'] or foreground is None or foreground == row['state']['pid']:
                self._restore_priority(token)
                if not row['background_saving']:
                    self._priorities.pop(key, None)
            elif foreground is not None and not token['external'] and token['original'] is None and current in LOWERABLE:
                if self.backend.change_priority(row['state'], current, BELOW_NORMAL):
                    token['original'] = current
                else:
                    token['external'] = True

    def _restore_removed(self, wanted):
        failures = []
        with self._priority_lock:
            for key, token in list(self._priorities.items()):
                if key in wanted:
                    continue
                try:
                    self._restore_priority(token)
                except ProcessIdentityError:
                    pass
                except Exception as error:
                    failures.append((key[0], error))
                    continue
                self._priorities.pop(key, None)
        for key, error in failures:
            self._report(key, 'priority', error)
        return not failures

    def _lock_window(self, identity, row):
        with self._geometry_gate:
            if self._stop.is_set():
                return
            # A copied row may have been removed or changed while priority ran.
            with self._state_lock:
                if self._targets.get(row['id']) != row:
                    return
                revision = self._revisions.get(row['id'], 0)
                explicit = copy.deepcopy(self._geometry.get(row['id']))
            record = self._records.setdefault(identity, {'revision': revision, 'position': None, 'size': None})
            if record['revision'] != revision:
                record.update(revision=revision, position=None, size=None)
            if not row['lock_position']:
                record['position'] = None
            if not row['lock_size']:
                record['size'] = None
            if not row['lock_position'] and not row['lock_size']:
                return
            current = self.backend.normal_rect(row['state'])
            if current is None:
                return
            current = _rectangle(current)
            anchor = explicit['rectangle'] if explicit and explicit['identity'] == _identity(row['state']) else current
            if row['lock_position'] and record['position'] is None:
                record['position'] = anchor[:2]
            if row['lock_size'] and record['size'] is None:
                record['size'] = anchor[2:]
            desired = (record['position'] or current[:2]) + (record['size'] or current[2:])
            if desired != current:
                with self._state_lock:
                    if self._targets.get(row['id']) != row or self._stop.is_set():
                        return
                self.backend.place(row['state'], desired)

    def tick(self):
        """Run one bounded round; normally called only by the worker thread."""
        with self._state_lock:
            rows = copy.deepcopy(list(self._targets.values()))
        wanted = {(row['id'], *_identity(row['state'])) for row in rows}
        self._restore_removed(wanted)
        self._records = {key: value for key, value in self._records.items() if key in wanted}
        if self._guard and not self._stop.is_set():
            frames = {}
            for row in rows:
                if row['lock_position'] or row['lock_size']:
                    try:
                        hwnd = window_layout.guarded_window(row['state'], self.stamp_fn)
                        frames[hwnd] = (*_identity(row['state']), row['lock_position'], row['lock_size'])
                    except (ValueError, OSError):
                        continue
            with self._state_lock:
                if not self._stop.is_set() and rows == list(self._targets.values()):
                    self._guard.update(frames)
        if not rows or self._stop.is_set():
            return
        foreground = None
        if any(row['background_saving'] for row in rows):
            try:
                foreground = self.backend.foreground_pid()
                self._clear_error('', 'foreground')
            except Exception as error:
                self._report('', 'foreground', error)
        for row in rows:
            if self._stop.is_set():
                break
            key = (row['id'], *_identity(row['state']))
            try:
                if row['background_saving'] or key in self._priorities:
                    self._priority(key, row, foreground)
                self._clear_error(row['id'], 'priority')
            except Exception as error:
                self._report(row['id'], 'priority', error)
            try:
                self._lock_window(key, row)
                self._clear_error(row['id'], 'geometry')
            except Exception as error:
                self._report(row['id'], 'geometry', error)

    def _run(self):
        try:
            while not self._stop.is_set():
                self._wake.wait(self.interval)
                self._wake.clear()
                try:
                    self.tick()
                except Exception as error:
                    self._report('', 'worker', error)
        finally:
            self._restore_removed(set())

    def close(self, timeout=2.0):
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or not 0 <= timeout <= 10:
            raise ValueError('窗口策略关闭等待时间无效')
        with self._state_lock:
            self._stop.set()
            if self._guard:
                self._guard.update({})
        if self._guard and self._guard.thread:
            self._guard.thread.join(min(timeout, .5))
        self._wake.set()
        # Restoration has its own lock and can complete while a geometry call
        # winds down. The stopped worker cannot lower a process again afterward.
        restored = self._restore_removed(set())
        if self._thread and threading.current_thread() is not self._thread:
            self._thread.join(timeout)
        return restored and (self._thread is None or not self._thread.is_alive())
