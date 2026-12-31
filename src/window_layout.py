"""Pure geometry and guarded Windows window operations; no global process closing."""
import ctypes as C
from ctypes import wintypes as W
import math
import time


def rectangles(keys, work, width=640, height=360, columns=3, gap=8, padding=8,
               aspect=True, mode='网格排列', frame=(0, 0)):
    if not keys:
        return {}
    x, y, total_w, total_h = map(int, work)
    width, height, columns, gap, padding = map(int, (width, height, columns, gap, padding))
    if min(width, height, columns, total_w, total_h) <= 0 or min(gap, padding) < 0:
        raise ValueError('尺寸、列数必须大于零，间距和留白不能为负')
    if width < 160 or height < 90:
        raise ValueError('游戏画面尺寸至少为 160 × 90')
    cols = min(columns, len(keys))
    rows = math.ceil(len(keys) / cols)
    fw, fh = frame
    if mode in ('错落排列','反向错落'):
        offset = 28
        max_w = total_w - padding * 2 - offset * (len(keys) - 1)
        max_h = total_h - padding * 2 - offset * (len(keys) - 1)
    else:
        max_w = (total_w - padding * 2 - gap * (cols - 1)) // cols
        max_h = (total_h - padding * 2 - gap * (rows - 1)) // rows
    available_w, available_h = max_w - fw, max_h - fh
    if available_w < 160 or available_h < 90:
        raise ValueError('当前屏幕空间不足，请减少窗口数、间距或留白')
    if aspect:
        units = math.floor(min(width / 16, height / 9, available_w / 16, available_h / 9))
        cw, ch = units * 16, units * 9
    else:
        cw, ch = min(width, available_w), min(height, available_h)
    outer_w, outer_h = cw + fw, ch + fh
    origin_x=origin_y=0
    if mode in ('错落排列','反向错落'):
        origin_x=max(0,(total_w-padding*2-outer_w-28*(len(keys)-1))//3)
        origin_y=max(0,(total_h-padding*2-outer_h-28*(len(keys)-1))//3)
    result = {}
    for i, key in enumerate(keys):
        dx, dy = (i * 28, i * 28) if mode in ('错落排列','反向错落') else ((i % cols) * (outer_w + gap), (i // cols) * (outer_h + gap))
        if mode=='反向错落':dy=(len(keys)-1-i)*28
        result[key] = (x + padding + origin_x + dx, y + padding + origin_y + dy, outer_w, outer_h)
    return result


def api():
    u = C.WinDLL('user32', use_last_error=True)
    u.IsWindowVisible.argtypes = [W.HWND]
    u.IsIconic.argtypes = [W.HWND]
    u.IsIconic.restype = W.BOOL
    u.IsZoomed.argtypes = [W.HWND]
    u.IsZoomed.restype = W.BOOL
    u.ShowWindowAsync.argtypes = [W.HWND, C.c_int]
    u.ShowWindowAsync.restype = W.BOOL
    u.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
    u.GetWindowTextLengthW.argtypes = [W.HWND]
    u.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
    u.GetWindowRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
    u.GetClientRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
    u.SendMessageTimeoutW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM,
                                      W.UINT, W.UINT, C.POINTER(C.c_size_t)]
    u.SendMessageTimeoutW.restype = C.c_ssize_t
    u.SetWindowPos.argtypes = [W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT]
    u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    return u


def visible_bounds(hwnd, u=None):
    """DWM visible frame in the caller's physical-pixel coordinate space.

    GetWindowRect includes invisible resize borders. Fall back conservatively on
    legacy/non-per-monitor-DPI callers instead of mixing virtualized coordinates.
    """
    u=u or api();outer=W.RECT()
    if not u.GetWindowRect(hwnd,C.byref(outer)):raise C.WinError(C.get_last_error())
    try:
        context=u.GetThreadDpiAwarenessContext;context.argtypes=[];context.restype=W.HANDLE
        awareness=u.GetAwarenessFromDpiAwarenessContext;awareness.argtypes=[W.HANDLE];awareness.restype=C.c_int
        if awareness(context())!=2:return outer,outer
        dwm=C.WinDLL('dwmapi',use_last_error=True)
        query=dwm.DwmGetWindowAttribute;query.argtypes=[W.HWND,W.DWORD,C.c_void_p,W.DWORD];query.restype=C.c_long
        visible=W.RECT()
        if query(hwnd,9,C.byref(visible),C.sizeof(visible))!=0:return outer,outer
        margins=(visible.left-outer.left,visible.top-outer.top,outer.right-visible.right,outer.bottom-visible.bottom)
        if visible.right<=visible.left or visible.bottom<=visible.top or any(v<0 or v>64 for v in margins):return outer,outer
        return outer,visible
    except (AttributeError,OSError):return outer,outer


def outer_for_visible(rectangle, outer, visible):
    x,y,width,height=map(int,rectangle)
    left,top=visible.left-outer.left,visible.top-outer.top
    right,bottom=outer.right-visible.right,outer.bottom-visible.bottom
    return (x-left,y-top,width+left+right,height+top+bottom)


def diagonal_rectangles(keys, work, profiles, frame=(0, 0), **settings):
    """Explicit work-area-relative origin; offsets stay exact even when windows shrink."""
    x,y,w,h=map(int,work)
    padding=int(settings.get('padding',8))
    sx,sy=(int(settings.get(k,0)) for k in ('start_x','start_y'))
    ox,oy=(int(settings.get(k,100)) for k in ('offset_x','offset_y'))
    if min(padding,sx,sy,ox,oy)<0 or max(sx,sy,ox,oy)>16384:
        raise ValueError('起始位置和偏移必须为 0 至 16384 的整数')
    if len(keys)>1 and ox==0 and oy==0:
        raise ValueError('横向和纵向偏移不能同时为零')
    fw,fh=frame
    mw=w-padding*2-sx-ox*(len(keys)-1)-fw
    mh=h-padding*2-sy-oy*(len(keys)-1)-fh
    if mw<160 or mh<90:
        raise ValueError('对角线排列超出目标屏幕，请减小起始位置、偏移或窗口数量')
    result={}
    for i,key in enumerate(keys):
        item=profiles.get(key,{})
        cw,ch=(int(item.get(k,settings.get(k,v))) for k,v in [('width',960),('height',540)])
        if cw<160 or ch<90:raise ValueError('游戏画面尺寸至少为 160 × 90')
        if settings.get('aspect',True):
            unit=math.floor(min(cw/16,ch/9,mw/16,mh/9));cw,ch=unit*16,unit*9
        else:cw,ch=min(cw,mw),min(ch,mh)
        row=len(keys)-1-i if settings.get('mode')=='反向错落' else i
        result[key]=(x+padding+sx+i*ox,y+padding+sy+row*oy,cw+fw,ch+fh)
    return result


def profile_rectangles(keys, work, profiles, frame=(0, 0), **settings):
    """One shared calculation for preview and apply; heterogeneous rows never overlap."""
    if not keys:
        return {}
    if settings.get('mode') in ('错落排列','反向错落'):
        return diagonal_rectangles(keys, work, profiles, frame=frame, **settings)
    x, y, w, h = map(int, work)
    columns, gap, padding = (int(settings.get(k, v)) for k, v in [('columns', 3), ('gap', 8), ('padding', 8)])
    if columns < 1 or min(gap, padding) < 0:
        raise ValueError('列数至少为 1，间距和留白不能为负')
    if settings.get('auto_columns') and settings.get('mode', '网格排列') == '网格排列':
        candidates = []
        for count in range(1, min(len(keys), 50) + 1):
            try:
                result = profile_rectangles(keys, work, profiles, frame=frame,
                                            **{**settings, 'auto_columns': False, 'columns': count})
            except ValueError:
                continue
            area = sum((r[2]-frame[0])*(r[3]-frame[1]) for r in result.values())
            empty = math.ceil(len(keys)/count)*count-len(keys)
            candidates.append(((area, -empty, count), result))
        if not candidates:
            raise ValueError('当前屏幕空间不足，请减少窗口数、间距或留白')
        return max(candidates, key=lambda item: item[0])[1]
    cols = min(columns, len(keys))
    rows = math.ceil(len(keys)/cols)
    mode = settings.get('mode', '网格排列')
    offset = max(24, gap*2)
    custom = mode == '自定义坐标'
    if custom:
        mw, mh = w, h
    elif mode in ('错落排列','反向错落'):
        mw, mh = w-padding*2-offset*(len(keys)-1), h-padding*2-offset*(len(keys)-1)
    else:
        mw, mh = (w-padding*2-gap*(cols-1))//cols, (h-padding*2-gap*(rows-1))//rows
    fw, fh = frame
    sizes = []
    for key in keys:
        item = profiles.get(key, {})
        cw, ch = int(item.get('width', settings.get('width', 640))), int(item.get('height', settings.get('height', 360)))
        if cw < 160 or ch < 90 or mw-fw < 160 or mh-fh < 90:
            raise ValueError('窗口最小画面为 160 × 90；请调整尺寸、列数或窗口数量')
        if settings.get('aspect', True):
            units = math.floor(min(cw/16, ch/9, (mw-fw)/16, (mh-fh)/9))
            cw, ch = units*16, units*9
        else:
            cw, ch = min(cw, mw-fw), min(ch, mh-fh)
        sizes.append((cw+fw, ch+fh))
    col_width = [max([sizes[i][0] for i in range(c, len(keys), cols)]) for c in range(cols)]
    row_height = [max(v[1] for v in sizes[r*cols:(r+1)*cols]) for r in range(rows)]
    origin_x=origin_y=0
    if mode in ('错落排列','反向错落'):
        extent_w=max(i*offset+size[0] for i,size in enumerate(sizes))
        extent_h=max(((len(keys)-1-i) if mode=='反向错落' else i)*offset+size[1] for i,size in enumerate(sizes))
        origin_x=max(0,(w-padding*2-extent_w)//3);origin_y=max(0,(h-padding*2-extent_h)//3)
    result = {}
    for i, key in enumerate(keys):
        item = profiles.get(key, {})
        dx = padding+sum(col_width[:i % cols])+gap*(i % cols)
        dy = padding+sum(row_height[:i//cols])+gap*(i//cols)
        if mode in ('错落排列','反向错落'):
            dx=padding+origin_x+i*offset
            dy=padding+origin_y+((len(keys)-1-i) if mode=='反向错落' else i)*offset
        px, py = x+dx, y+dy
        if custom:
            px, py = int(item.get('x', px)), int(item.get('y', py))
        ow, oh = sizes[i]
        if px < x or py < y or px+ow > x+w or py+oh > y+h:
            raise ValueError(f'第 {i+1} 个窗口超出目标屏幕，请修改坐标或尺寸')
        result[key] = (px, py, ow, oh)
    return result


class _DisplayDevice(C.Structure):
    _fields_ = [('cb', W.DWORD), ('DeviceName', W.WCHAR * 32),
                ('DeviceString', W.WCHAR * 128), ('StateFlags', W.DWORD),
                ('DeviceID', W.WCHAR * 128), ('DeviceKey', W.WCHAR * 128)]


def monitor_identity(device_name, u=None):
    """Read the OS monitor interface path; never guess among mirrored targets."""
    u = u or api()
    try:
        enum = u.EnumDisplayDevicesW
        enum.argtypes = [W.LPCWSTR, W.DWORD, C.POINTER(_DisplayDevice), W.DWORD]
        enum.restype = W.BOOL
        monitors = []
        for index in range(32):
            item = _DisplayDevice(); item.cb = C.sizeof(item)
            # EDD_GET_DEVICE_INTERFACE_NAME returns GUID_DEVINTERFACE_MONITOR.
            if not enum(device_name, index, C.byref(item), 1):
                break
            if item.StateFlags & 1:
                monitors.append((item.DeviceID.strip().casefold(), item.DeviceString.strip()))
        if len(monitors) == 1:
            identity, name = monitors[0]
            return {'hardware_id': identity, 'name': name}
    except (AttributeError, OSError, ValueError):
        pass
    return {'hardware_id': '', 'name': ''}


def resolve_screen(rows, screen_id, hardware_id=''):
    """Match a saved target without mistaking a reused DISPLAY number for it.

    Old plans without an interface path keep their existing display-id behavior.
    Once a path is saved, a missing/ambiguous target requires explicit reselection.
    """
    if screen_id is None:
        screen_id = ''
    if not isinstance(screen_id, str) or not isinstance(hardware_id, str):
        raise ValueError('目标屏幕标识无效')
    identity = hardware_id.strip().casefold()
    if identity:
        matches = [row for row in rows if str(row.get('hardware_id') or '').strip().casefold() == identity]
        if len(matches) > 1:
            raise ValueError('目标显示器标识不唯一，请重新选择目标屏幕')
        if not matches:
            raise ValueError('原目标显示器未连接或标识已变化，请重新选择目标屏幕')
        return matches[0]
    matches = [row for row in rows if row.get('id') == screen_id]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError('目标屏幕编号不唯一，请重新选择')
    primary = [row for row in rows if row.get('primary')]
    if len(primary) == 1:
        return primary[0]
    if rows:
        return rows[0]
    raise ValueError('未找到可用显示器')


def screens():
    class Info(C.Structure):
        _fields_ = [('size', W.DWORD), ('monitor', W.RECT), ('work', W.RECT),
                    ('flags', W.DWORD), ('device', W.WCHAR * 32)]
    u = api()
    u.GetMonitorInfoW.argtypes = [W.HMONITOR, C.POINTER(Info)]
    callback_type = C.WINFUNCTYPE(W.BOOL, W.HMONITOR, W.HDC, C.POINTER(W.RECT), W.LPARAM)
    result = []
    @callback_type
    def callback(monitor, dc, rect, data):
        info = Info()
        info.size = C.sizeof(info)
        if u.GetMonitorInfoW(monitor, C.byref(info)):
            w = info.work
            result.append({'id': info.device, 'work': (w.left, w.top, w.right-w.left, w.bottom-w.top),
                           'primary': bool(info.flags & 1), **monitor_identity(info.device, u)})
        return True
    u.EnumDisplayMonitors(None, None, callback, 0)
    return sorted(result, key=lambda s: not s['primary'])


def window_for(pid):
    u = api()
    result = []
    callback_type = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    @callback_type
    def callback(hwnd, data):
        owner = W.DWORD()
        u.GetWindowThreadProcessId(hwnd, C.byref(owner))
        if owner.value == pid and u.IsWindowVisible(hwnd) and u.GetWindowTextLengthW(hwnd) > 0:
            rect = W.RECT()
            u.GetWindowRect(hwnd, C.byref(rect))
            result.append(((rect.right-rect.left)*(rect.bottom-rect.top), hwnd))
        return True
    u.EnumWindows(callback, 0)
    return max(result)[1] if result else None


def guarded_window(state, stamp_fn):
    if not state.get('pid') or not state.get('stamp') or stamp_fn(state['pid']) != state['stamp']:
        raise ValueError('此角色没有仍在运行的已跟踪进程')
    hwnd = window_for(state['pid'])
    if not hwnd:
        raise ValueError('游戏窗口尚未出现')
    return hwnd


def _verify_tracked_window(hwnd, state, stamp_fn, u):
    owner = W.DWORD()
    u.GetWindowThreadProcessId(hwnd, C.byref(owner))
    if owner.value != state['pid'] or stamp_fn(state['pid']) != state['stamp']:
        raise ValueError('窗口身份已变化，本次操作停止')


class ForegroundDenied(ValueError):
    """Windows declined foreground activation for an otherwise valid window."""


def control_tracked(state, stamp_fn, action):
    """Request a single verified window action without terminating the process."""
    hwnd = guarded_window(state, stamp_fn)
    u = api()
    _verify_tracked_window(hwnd, state, stamp_fn, u)
    if action == 'minimize':
        if not u.ShowWindowAsync(hwnd, 6):
            raise ValueError('窗口未能最小化')
    elif action == 'request_close':
        u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
        if not u.PostMessageW(hwnd, 0x10, 0, 0):
            raise ValueError('窗口未能接收关闭请求')
    else:
        raise ValueError('不支持的窗口操作')


def restore_tracked(state, stamp_fn, *, normalize=False, timeout=.6):
    """Restore only this tracked window, without activation, before placement.

    ShowWindowAsync only queues the restoration. Wait for two valid, matching
    outer/client samples before allowing layout to use the restored geometry.
    Ordinary windows take no state-changing action and do not wait.
    """
    if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout) or not 0 < timeout <= 5):
        raise ValueError('窗口恢复等待时间无效')
    hwnd = guarded_window(state, stamp_fn)
    u = api()
    _verify_tracked_window(hwnd, state, stamp_fn, u)
    was_minimized = bool(u.IsIconic(hwnd))
    if not was_minimized and not (normalize and u.IsZoomed(hwnd)):
        return False
    _verify_tracked_window(hwnd, state, stamp_fn, u)
    # SW_SHOWNOACTIVATE restores normal bounds without stealing foreground input.
    if not u.ShowWindowAsync(hwnd, 4):
        raise OSError('无法恢复游戏窗口，请稍后重试')
    deadline = time.monotonic() + timeout
    previous = None
    normalized_after_minimize = False
    while True:
        _verify_tracked_window(hwnd, state, stamp_fn, u)
        # A window minimized from maximized can first return to maximized even
        # with SW_SHOWNOACTIVATE. Once that restoration has completed, request
        # normal bounds once more; retain the same deadline and never refocus.
        if (was_minimized and normalize and not normalized_after_minimize
                and not u.IsIconic(hwnd) and u.IsZoomed(hwnd)):
            _verify_tracked_window(hwnd, state, stamp_fn, u)
            if time.monotonic() >= deadline:
                raise ValueError('游戏窗口恢复尚未完成，请稍后重试')
            if not u.ShowWindowAsync(hwnd, 4):
                raise OSError('无法恢复游戏窗口，请稍后重试')
            normalized_after_minimize = True
            previous = None
        sample = None
        if not u.IsIconic(hwnd) and not (normalize and u.IsZoomed(hwnd)):
            outer, client = W.RECT(), W.RECT()
            if u.GetWindowRect(hwnd, C.byref(outer)) and u.GetClientRect(hwnd, C.byref(client)):
                width, height = outer.right - outer.left, outer.bottom - outer.top
                cw, ch = client.right - client.left, client.bottom - client.top
                if width >= cw > 0 and height >= ch > 0:
                    sample = (outer.left, outer.top, outer.right, outer.bottom,
                              client.left, client.top, client.right, client.bottom)
        _verify_tracked_window(hwnd, state, stamp_fn, u)
        if u.IsIconic(hwnd) or (normalize and u.IsZoomed(hwnd)):
            sample = None
        if sample is not None and sample == previous:
            return True
        previous = sample
        now = time.monotonic()
        if now >= deadline:
            raise ValueError('游戏窗口恢复尚未完成，请稍后重试')
        time.sleep(min(.02, deadline - now))


class WindowTimeoutError(TimeoutError):
    def __init__(self, message, stage):
        super().__init__(message)
        self.stage = stage


def _require_normal(hwnd, u):
    if u.IsIconic(hwnd) or u.IsZoomed(hwnd):
        raise ValueError('窗口已最小化或最大化，暂停锁定调整')


def _remaining_ms(deadline, operation):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise WindowTimeoutError(operation + '超时，请检查窗口是否响应',
                                 'title' if operation == '修改窗口标题' else 'placement')
    return max(1, math.ceil(remaining * 1000))


def _set_title(hwnd, state, stamp_fn, u, title, deadline):
    if not isinstance(title, str) or '\0' in title:
        raise ValueError('窗口标题无效')
    _verify_tracked_window(hwnd, state, stamp_fn, u)
    buffer = C.create_unicode_buffer(title)
    result = C.c_size_t()
    C.set_last_error(0)
    # WM_SETTEXT is system-marshalled across processes. Never use an unbounded
    # SetWindowText while holding the bridge lock, nor NOTIMEOUTIFNOTHUNG.
    sent = u.SendMessageTimeoutW(hwnd, 0x000c, 0, C.addressof(buffer),
                                 0x0001 | 0x0002 | 0x0020,
                                 _remaining_ms(deadline, '修改窗口标题'), C.byref(result))
    error = C.get_last_error()
    _verify_tracked_window(hwnd, state, stamp_fn, u)
    if not sent:
        if error not in (0, 1460):
            raise C.WinError(error)
        raise WindowTimeoutError('修改窗口标题超时或窗口未响应，请稍后重试', 'title')
    if not result.value:
        raise OSError('游戏窗口拒绝修改标题')


def _place_visible(hwnd, state, stamp_fn, u, rectangle, deadline, normal_only=False, on_move=None):
    target = tuple(map(int, rectangle))
    if len(target) != 4 or min(target[2:]) <= 0 or any(not -(2**31) <= v < 2**31 for v in target):
        raise ValueError('窗口坐标或尺寸无效')
    outer, visible = visible_bounds(hwnd, u)
    initial = (visible.left, visible.top, visible.right-visible.left, visible.bottom-visible.top)
    native = outer_for_visible(target, outer, visible)
    _verify_tracked_window(hwnd, state, stamp_fn, u)
    _remaining_ms(deadline, '调整窗口位置')
    if normal_only:
        _require_normal(hwnd, u)
    # SWP_ASYNCWINDOWPOS prevents a different input queue from blocking us.
    if not u.SetWindowPos(hwnd, None, *native, 0x4000 | 0x0010 | 0x0004):
        raise C.WinError(C.get_last_error())
    if on_move is not None:
        on_move()
    previous = None
    corrected = False
    reached = False
    narrow_since = None
    retry_at = time.monotonic() + .16
    while True:
        _verify_tracked_window(hwnd, state, stamp_fn, u)
        outer, visible = visible_bounds(hwnd, u)
        actual = (visible.left, visible.top, visible.right-visible.left, visible.bottom-visible.top)
        client = W.RECT()
        normal = not u.IsIconic(hwnd) and not u.IsZoomed(hwnd)
        if normal_only and not normal:
            _require_normal(hwnd, u)
        valid = (normal and u.GetClientRect(hwnd, C.byref(client))
                 and client.right > client.left and client.bottom > client.top)
        _verify_tracked_window(hwnd, state, stamp_fn, u)
        if valid and actual == target and previous == actual:
            return actual
        # A DPI transition can change the invisible DWM borders after the first
        # move. Correct only those margins once; never chase arbitrary game sizes.
        current_margins = (visible.left-outer.left, visible.top-outer.top,
                           outer.right-visible.right, outer.bottom-visible.bottom)
        requested_margins = (target[0]-native[0], target[1]-native[1],
                             native[0]+native[2]-target[0]-target[2],
                             native[1]+native[3]-target[1]-target[3])
        # A queued request may have been ignored during restore. Retry once
        # only if nothing moved, within the original deadline. Never retry
        # policy corrections or chase a size constrained by the game.
        # Startup yields to manual movement. Only compensate DPI while the
        # native rectangle is still exactly the one we requested.
        reached = reached or actual == target
        native_now = (outer.left, outer.top, outer.right-outer.left, outer.bottom-outer.top)
        # A restored game may settle 1-2 px narrower than the requested
        # visible frame. Allow only inward rounding after a stable interval.
        # Never relax position, height, overlap or policy corrections.
        narrow = (valid and not normal_only and actual[:2] == target[:2]
                  and actual[3] == target[3] and 0 < target[2] - actual[2] <= 2)
        if not narrow:
            narrow_since = None
        elif previous != actual or narrow_since is None:
            narrow_since = time.monotonic()
        elif time.monotonic() - narrow_since >= .08:
            return actual
        if on_move is not None and reached and valid and actual != target and not narrow:
            raise WindowTimeoutError('窗口到位后位置或尺寸已变化，保留当前位置', 'placement')
        unchanged = (on_move is None and not normal_only and not narrow and actual == initial
                     and time.monotonic() >= retry_at)
        if (valid and previous == actual and actual != target and not corrected
                and (on_move is None or native_now == native)
                and (current_margins != requested_margins or unchanged)):
            _remaining_ms(deadline, '调整窗口位置')
            _verify_tracked_window(hwnd, state, stamp_fn, u)
            native = outer_for_visible(target, outer, visible)
            if normal_only:
                _require_normal(hwnd, u)
            if not u.SetWindowPos(hwnd, None, *native, 0x4000 | 0x0010 | 0x0004):
                raise C.WinError(C.get_last_error())
            corrected = True
            narrow_since = None
            previous = None
        else:
            previous = actual if valid else None
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            if valid and actual != target:
                raise WindowTimeoutError(f'窗口未到位，目标 {target}，实际 {actual}', 'placement')
            raise WindowTimeoutError('窗口状态或尺寸未稳定，请稍后重试', 'placement')
        time.sleep(min(.02, remaining))


def act(state, stamp_fn, *, rectangle=None, title=None, close=False, focus=False, timeout=.8, normal_only=False, on_move=None):
    if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout) or not 0 < timeout <= 5):
        raise ValueError('窗口操作等待时间无效')
    if type(normal_only) is not bool:
        raise ValueError('窗口正常状态限制参数无效')
    deadline = time.monotonic() + timeout
    if rectangle is not None and not normal_only:
        restore_tracked(state, stamp_fn, normalize=True, timeout=min(.6, timeout))
    hwnd = guarded_window(state, stamp_fn)
    u = api()
    _verify_tracked_window(hwnd, state, stamp_fn, u)
    if normal_only:
        _require_normal(hwnd, u)
        if focus:
            raise ValueError('锁定调整不能同时切换前台窗口')
    if focus:
        u.IsIconic.argtypes = [W.HWND]
        u.IsIconic.restype = W.BOOL
        u.ShowWindow.argtypes = [W.HWND, C.c_int]
        u.SetForegroundWindow.argtypes = [W.HWND]
        u.SetForegroundWindow.restype = W.BOOL
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)
        if not u.SetForegroundWindow(hwnd):
            u.GetForegroundWindow.restype = W.HWND
            if u.GetForegroundWindow() != hwnd:
                raise ForegroundDenied('窗口已找到，但系统暂不允许置前，请点击游戏任务栏图标')
    if title is not None:
        _set_title(hwnd, state, stamp_fn, u, title, deadline)
    if rectangle is not None:
        _place_visible(hwnd, state, stamp_fn, u, rectangle, deadline, normal_only=normal_only, on_move=on_move)
    if close and not u.PostMessageW(hwnd, 0x10, 0, 0):
        raise C.WinError(C.get_last_error())
    _verify_tracked_window(hwnd, state, stamp_fn, u)
    _, rect = visible_bounds(hwnd, u)
    return (rect.left, rect.top, rect.right-rect.left, rect.bottom-rect.top)


def border(state, stamp_fn, *, capture=None):
    # Preview and validation must stay read-only. A minimized/maximized sample
    # is not a normal window frame and must never enter the layout calculation.
    hwnd = guarded_window(state, stamp_fn)
    u = api()
    _verify_tracked_window(hwnd, state, stamp_fn, u)
    if u.IsIconic(hwnd) or u.IsZoomed(hwnd):
        raise ValueError('窗口尚未恢复为普通状态，暂不读取边框尺寸')
    client = W.RECT()
    if not u.GetClientRect(hwnd, C.byref(client)):
        raise OSError('无法读取游戏窗口客户区尺寸')
    _, visible = visible_bounds(hwnd, u)
    width, height = visible.right - visible.left, visible.bottom - visible.top
    cw, ch = client.right - client.left, client.bottom - client.top
    _verify_tracked_window(hwnd, state, stamp_fn, u)
    if u.IsIconic(hwnd) or u.IsZoomed(hwnd):
        raise ValueError('窗口状态已变化，暂不读取边框尺寸')
    if not (width >= cw > 0 and height >= ch > 0):
        raise ValueError('窗口尺寸尚未稳定，暂不读取边框尺寸')
    if capture is not None:
        capture([visible.left, visible.top, width, height])
    return (width - cw, height - ch)



def terminate_tracked(state):
    """Verify creation time on the very handle being terminated, preventing PID reuse."""
    pid, stamp = state.get('pid'), state.get('stamp')
    if not isinstance(pid, int) or pid <= 0 or not isinstance(stamp, int) or stamp <= 0:
        raise ValueError('没有可验证的已跟踪游戏进程')
    k = C.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    k.OpenProcess.restype = W.HANDLE
    k.GetProcessTimes.argtypes = [W.HANDLE] + [C.POINTER(W.FILETIME)] * 4
    k.GetProcessTimes.restype = W.BOOL
    k.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
    k.WaitForSingleObject.restype = W.DWORD
    k.TerminateProcess.argtypes = [W.HANDLE, W.UINT]
    k.TerminateProcess.restype = W.BOOL
    k.CloseHandle.argtypes = [W.HANDLE]
    handle = k.OpenProcess(0x100000 | 0x1000 | 0x0001, False, pid)
    if not handle:
        if C.get_last_error() == 87:
            return False
        raise C.WinError(C.get_last_error())
    try:
        if k.WaitForSingleObject(handle, 0) == 0:
            return False
        times = [W.FILETIME() for _ in range(4)]
        if not k.GetProcessTimes(handle, *(C.byref(t) for t in times)):
            raise C.WinError(C.get_last_error())
        actual = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        if actual != stamp:
            raise ValueError('进程身份已变化，已拒绝强制关闭')
        if not k.TerminateProcess(handle, 1):
            raise C.WinError(C.get_last_error())
        if k.WaitForSingleObject(handle, 5000) != 0:
            raise OSError('游戏进程尚未退出，请稍后重试')
        return True
    finally:
        k.CloseHandle(handle)


def running_game_windows(pids, stamp_fn):
    """Read-only inventory of supported native game windows, including minimized ones."""
    from pathlib import Path
    k=C.WinDLL('kernel32',use_last_error=True)
    k.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];k.OpenProcess.restype=W.HANDLE
    k.QueryFullProcessImageNameW.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
    k.CloseHandle.argtypes=[W.HANDLE]
    u=api();rows=[]
    for pid in sorted(pids):
        try:
            stamp=stamp_fn(pid)
            if not stamp:continue
            h=k.OpenProcess(0x1000,False,pid)
            if not h:continue
            try:
                path=C.create_unicode_buffer(32768);length=W.DWORD(len(path))
                if not k.QueryFullProcessImageNameW(h,0,path,C.byref(length)):continue
                if Path(path.value).name.lower() not in {'onmyoji.exe','onmyoji_future.exe'}:continue
            finally:k.CloseHandle(h)
            hwnd=window_for(pid)
            if not hwnd or stamp_fn(pid)!=stamp:continue
            title=C.create_unicode_buffer(u.GetWindowTextLengthW(hwnd)+1);u.GetWindowTextW(hwnd,title,len(title))
            _,rect=visible_bounds(hwnd,u)
            rows.append({'id':str(pid)+':'+str(stamp),'pid':pid,'stamp':str(stamp),'title':title.value,'rect':[rect.left,rect.top,rect.right-rect.left,rect.bottom-rect.top]})
        except (OSError,ValueError):continue
    return rows


def raise_tracked(state, stamp_fn):
    """Put a verified game atop normal windows without taking input focus."""
    hwnd=guarded_window(state,stamp_fn);u=api();owner=W.DWORD()
    u.GetWindowThreadProcessId(hwnd,C.byref(owner))
    if owner.value!=state['pid'] or stamp_fn(state['pid'])!=state['stamp']:raise ValueError('窗口身份已变化')
    if not u.SetWindowPos(hwnd,None,0,0,0,0,0x4000|0x0010|0x0001|0x0002):raise C.WinError(C.get_last_error())
