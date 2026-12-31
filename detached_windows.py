"""Secondary views reuse the main process and its data services."""
import ctypes
import json
import logging
from uuid import UUID
from threading import RLock, Thread
from close_guard import UniformUiScale

PAGES = {
    'windows': ('运行窗口', 'running_windows group_frames regular_launch scheme_layout usage_metrics snapshot'),
    'blue': ('资源记录', 'blue_mail blue_records blue_export'),
    'checklist': ('日常清单', 'task_checklist data_read_job'),
    'bounty': ('每日悬赏', 'bounty_tasks snapshot'),
    'shop': ('神秘商店', 'mystery_shop'),
    'assistant': ('日常助手', 'plugins role_plans export_role_log'),
    'switcher': ('窗口速切', ''),
    'disk': ('磁盘管理', 'disk_cleanup'),
    'monitor': ('多开监控', ''),
}


class ToolPreferences:
    """Local UI state only, independent of account data and webview storage."""
    def __init__(self, scale_path):
        self.path = scale_path.with_name('tool-windows.json') if scale_path else None
        self.lock = RLock()
        self.data = {}
        if self.path:
            try:
                data = json.loads(self.path.read_text(encoding='utf8'))
                if isinstance(data, dict):
                    self.data = data
            except (OSError, ValueError):
                pass

    def get(self, key):
        value = self.data.get(key)
        return value if isinstance(value, dict) else {}

    def save(self, key, value):
        with self.lock:
            updated = {**self.data, key: value}
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temp = self.path.with_suffix('.json.tmp')
                temp.write_text(json.dumps(updated), encoding='utf8')
                temp.replace(self.path)
            self.data = updated

    def customize(self, payload):
        order, pinned = payload.get('order'), payload.get('pinned')
        tools = set(PAGES) - {'windows'}
        if (not isinstance(order, list) or not isinstance(pinned, list)
                or set(order) != tools or len(order) != len(tools)
                or not set(pinned) <= tools or len(set(pinned)) != len(pinned)):
            raise ValueError('小工具设置无效')
        self.save('navigation', {'order':order, 'pinned':pinned})


def _set_taskbar_id(hwnd, app_id):
    """Override the process grouping for this HWND only, on its UI thread."""
    ptr = ctypes.c_void_p
    # IID_IPropertyStore and PKEY_AppUserModel_ID (System.AppUserModel.ID).
    iid = ctypes.create_string_buffer(UUID('886d8eeb-8cf2-4446-8d02-cdba1dbdcf99').bytes_le)
    key = ctypes.create_string_buffer(UUID('9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3').bytes_le + (5).to_bytes(4,'little'))
    store = ptr()
    ctypes.oledll.shell32.SHGetPropertyStoreForWindow(hwnd, iid, ctypes.byref(store))
    table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ptr))).contents
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong,ptr)(table[2])
    try:
        # PROPVARIANT: VT_LPWSTR borrows this buffer only for SetValue.
        value = ctypes.create_string_buffer(24)
        if app_id:
            text = ctypes.create_unicode_buffer(app_id)
            ctypes.c_ushort.from_buffer(value).value = 31
            ptr.from_buffer(value,8).value = ctypes.addressof(text)
        set_value = ctypes.WINFUNCTYPE(ctypes.HRESULT,ptr,ptr,ptr)(table[6])
        set_value(store,key,value)
    finally:
        release(store)


class _SwitchEdge:
    """Clip to a narrow handle instead of moving the window onto another monitor."""
    def __init__(self, frame):
        from System.Windows.Forms import Timer
        self.frame = frame
        self.form = frame.form
        self.side = ''
        self.outside = 0
        self.timer = Timer()
        self.timer.Interval = 140
        self.timer.Tick += self.tick
        self.form.Resize += self.reveal
        self.configure()

    def configure(self):
        opts = self.frame.tab._opts
        self.form.Opacity = opts['opacity']/100
        if hasattr(self.frame,'caption'):
            self.frame.caption.refresh()
        if opts['edge']:
            self.timer.Start()
        else:
            self.timer.Stop()
            self.reveal()

    def reveal(self, *_):
        self.outside = 0
        if self.side:
            self.side = ''
            self.form.Region = None
            self.form.TopMost = self.frame.tab._pin
            self.notify()

    def notify(self):
        self.frame.caption.position()
        browser = self.form.webview.CoreWebView2
        if browser is not None:
            browser.ExecuteScriptAsync('window.__switchEdge?.('+json.dumps(self.side)+')')

    def tick(self, *_):
        from System.Drawing import Rectangle, Region
        from System.Windows.Forms import Screen
        f = self.form
        if f.IsDisposed or not f.Visible or str(f.WindowState)!='Normal':
            return
        b = f.Bounds
        area = Screen.FromRectangle(b).WorkingArea
        point = self.frame._pointer()
        margin = round(22*f.DeviceDpi/96)
        left = abs(b.Left-area.Left)<=margin
        right = abs(b.Right-area.Right)<=margin
        if not (left or right) or self.frame.moving or self.frame.tab._interacting:
            self.reveal()
            return
        if self.side:
            if b.Contains(point) and (point.X-b.Left if self.side=='left' else b.Right-point.X)<=margin:
                self.reveal()
            return
        if b.Contains(point) or self.frame._pressed():
            self.outside = 0
            return
        self.outside += 1
        if self.outside < 5:
            return
        width = round(13*f.DeviceDpi/96)
        f.Left = area.Left if left else area.Right-b.Width
        self.side = 'left' if left else 'right'
        f.Region = Region(Rectangle(0 if left else b.Width-width, 0, width, b.Height))
        f.TopMost = True
        self.notify()

    def dispose(self):
        self.timer.Stop()
        self.timer.Tick -= self.tick
        self.timer.Dispose()
        self.form.Resize -= self.reveal


# RGB values match the five application backgrounds.
CAPTIONS = {
    'dawn': ('#f6f1f7', '#242431', '#dbdae0'),
    'paper': ('#f6f2ea', '#43372e', '#ded4c6'),
    'bamboo': ('#f0f1ec', '#383d36', '#d5d9cf'),
    'mist': ('#f0f1f2', '#363d43', '#d4d8dc'),
    'ink': ('#222527', '#c9cecc', '#414648'),
}


class _CaptionTools:
    """Owned non-activating strip next to the real DWM caption buttons."""
    def __init__(self, frame):
        from System.Drawing import Color
        from System.Windows.Forms import Form, FormBorderStyle, FormStartPosition, ToolTip, Button, FlatStyle
        self.frame = frame
        self.owner = frame.form
        self.tools = Form()
        f = self.tools
        f.FormBorderStyle = getattr(FormBorderStyle, 'None')
        f.ShowInTaskbar = False
        f.StartPosition = FormStartPosition.Manual
        f.Owner = self.owner
        self.tip = ToolTip()
        self.buttons = []
        self.scale = 0
        for name in (['收回主窗口', '置顶窗口'] if frame.tab._key=='windows' else ['置顶窗口']):
            b = Button()
            b.Text = ''
            b.AccessibleName = name
            b.TabStop = False
            b.FlatStyle = FlatStyle.Flat
            b.FlatAppearance.BorderSize = 0
            b.UseVisualStyleBackColor = False
            b.Paint += self.paint
            b.Click += self.click
            self.tip.SetToolTip(b,name)
            f.Controls.Add(b)
            self.buttons.append(b)
        self.pin = self.buttons[-1]
        self.hwnd = ctypes.c_void_p(f.Handle.ToInt64())
        u = frame.user
        u.SetWindowLongW(self.hwnd,-20,u.GetWindowLongW(self.hwnd,-20)|0x08000080)
        # Avoid an independent border, shadow or rounded corners on this strip.
        for attr,val in [(2,1),(33,1),(34,0xfffffffe)]:
            v=ctypes.c_uint32(val)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(self.hwnd,attr,ctypes.byref(v),4)
        self.owner.LocationChanged += self.position
        self.owner.SizeChanged += self.position
        self.owner.VisibleChanged += self.position
        self.owner.DpiChanged += self.position
        self.refresh()

    def refresh(self):
        from System.Drawing import ColorTranslator, SystemColors
        import sys
        bg,fg,_ = CAPTIONS.get(self.frame.tab._skin,CAPTIONS['dawn'])
        native = sys.getwindowsversion().build < 22000
        self.tools.BackColor = SystemColors.ActiveCaption if native else ColorTranslator.FromHtml(bg)
        self.tools.ForeColor = SystemColors.ActiveCaptionText if native else ColorTranslator.FromHtml(fg)
        self.tools.Opacity = self.owner.Opacity
        for b in self.buttons:
            b.BackColor = self.tools.BackColor
            b.ForeColor = self.tools.ForeColor
            b.FlatAppearance.MouseOverBackColor = ColorTranslator.FromHtml('#42494b' if self.frame.tab._skin=='ink' else '#dedfe1')
            b.Invalidate()
        label = '取消置顶' if self.frame.tab._pin else '置顶窗口'
        self.pin.AccessibleName = label
        self.tip.SetToolTip(self.pin,label)
        self.position()

    def position(self,*_):
        from ctypes.wintypes import RECT
        f = self.owner
        if self.tools.IsDisposed or f.IsDisposed:
            return
        if not f.Visible or str(f.WindowState)=='Minimized' or (self.frame.edge and self.frame.edge.side):
            self.frame.user.ShowWindow(self.hwnd,0)
            return
        u = self.frame.user
        hwnd = self.frame.hwnd
        scale = f.DeviceDpi/96
        r = RECT()
        ok = ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd,5,ctypes.byref(r),ctypes.sizeof(r))
        left = r.left if not ok and 0 < r.left < f.Width else f.Width-round(146*scale)
        bottom = f.PointToScreen(f.ClientRectangle.Location).Y
        height = max(16,min(round(29*scale), bottom-f.Top-2))
        width = min(round(43*scale),max(20,(left-round(44*scale))//len(self.buttons)))
        x,y = f.Left+left-width*len(self.buttons),bottom-height
        self.tools.SetBounds(x,y,width*len(self.buttons),height)
        for i,b in enumerate(self.buttons):
            b.SetBounds(i*width,0,width,height)
        if not u.IsWindowVisible(self.hwnd):
            u.ShowWindow(self.hwnd,4)  # SW_SHOWNOACTIVATE

    def paint(self,b,e):
        from System.Drawing import Pen, SolidBrush, PointF
        from System.Drawing.Drawing2D import SmoothingMode
        from System import Array
        g=e.Graphics
        g.SmoothingMode=SmoothingMode.AntiAlias
        s=self.owner.DeviceDpi/96
        g.TranslateTransform(b.Width/2,b.Height/2)
        g.ScaleTransform(s,s)
        pen=Pen(b.ForeColor,1.15)
        try:
            if b==self.pin:
                if not self.frame.tab._pin:
                    g.RotateTransform(40.0)
                pts=Array[PointF]([PointF(x,y) for x,y in [(-3,-6),(3,-6),(2,-5),(2,-1),(5,2),(-5,2),(-2,-1),(-2,-5)]])
                if self.frame.tab._pin:
                    brush=SolidBrush(b.ForeColor)
                    try:g.FillPolygon(brush,pts)
                    finally:brush.Dispose()
                g.DrawPolygon(pen,pts)
                g.DrawLine(pen,0,2,0,7)
            else:
                g.DrawRectangle(pen,-6,-3,9,9)
                g.DrawLine(pen,-1,1,6,-6)
                g.DrawLine(pen,1,-6,6,-6)
                g.DrawLine(pen,6,-6,6,-1)
        finally:
            pen.Dispose()

    def click(self,b,*_):
        if b==self.pin:
            self.frame.tab._pin=not self.frame.tab._pin
            self.owner.TopMost=self.frame.tab._pin
            self.refresh()
        else:
            self.frame.tab._dock=True
            self.frame.tab._request_close()

    def dispose(self):
        self.owner.LocationChanged -= self.position
        self.owner.SizeChanged -= self.position
        self.owner.VisibleChanged -= self.position
        self.owner.DpiChanged -= self.position
        self.tip.Dispose()
        self.tools.Dispose()



class _TabFrame:
    """All methods run on the WinForms UI thread. Coordinates here are physical."""

    def __init__(self, tab, zone):
        self.tab = tab
        self.form = tab._view.native
        self.main = tab._host.main.native
        self.user = ctypes.WinDLL('user32')
        self.hover = False
        self.timer = None
        self.zone = zone
        self.moving = False
        self.icon = None
        self.hwnd = ctypes.c_void_p(self.form.Handle.ToInt64())
        if tab._key != 'windows':
            self._taskbar()
            self.form.HandleCreated += self._taskbar
            self.form.Disposed += self._release_icon
        self.form.HandleCreated += self._style
        self.form.FormClosed += self.dispose
        self.form.Move += self._moving
        self.edge = _SwitchEdge(self) if tab._key=='switcher' else None
        self.caption = _CaptionTools(self)
        self.form.ResizeBegin += self._begin
        self.form.ResizeEnd += self._end
        if zone:
            self._tear_off()

    def _taskbar(self, *_):
        try:
            from System.Drawing import Icon
            path = self.tab._host.api._root / 'assets' / ('tool-' + self.tab._key + '.ico')
            if self.tab._key=='assistant':
                path = path.with_name('app-icon.ico')
            if self.icon is None:
                self.icon = Icon(str(path))
            self.form.Icon = self.icon
            _set_taskbar_id(self.hwnd, 'XiNai.JiangshiYys.Tool.' + self.tab._key)
        except Exception:
            logging.exception('无法设置小工具任务栏图标')

    def _release_icon(self, *_):
        self.form.Disposed -= self._release_icon
        if self.icon is not None:
            self.icon.Dispose()
            self.icon = None

    def _style(self,*_):
        self.hwnd = ctypes.c_void_p(self.form.Handle.ToInt64())
        self.tab._host.caption(self.tab._view,self.tab._skin)
        self.caption.tools.Owner = self.form
        self.caption.refresh()

    def _begin(self,*_):
        self.moving = True
        self.start_location = self.form.Location
        if self.tab._key=='windows':
            self.zone = None
            def locate():
                try:
                    self.zone = self.tab._host.main.evaluate_js('window.__tabDropZone?.() || null')
                except Exception:
                    self.zone = None
            Thread(target=locate,daemon=True).start()

    def _end(self,*_):
        if not self.moving:return
        self.moving = False
        self._highlight(False)
        if self.tab._key=='windows' and self.start_location!=self.form.Location and self._over_nav(self._pointer()):
            self.tab._dock=True
            self.tab._request_close()

    def _pointer(self):
        from System.Windows.Forms import Cursor
        return Cursor.Position

    def _pressed(self):
        return bool(self.user.GetAsyncKeyState(1) & 0x8000)

    def _over_nav(self, point):
        if not self.zone or not self.main.Visible or str(self.main.WindowState)=='Minimized':
            return False
        browser = self.main.webview
        size = browser.ClientSize
        p = browser.PointToClient(point)
        left, top, right, bottom = self.zone
        return left*size.Width <= p.X < right*size.Width and top*size.Height <= p.Y < bottom*size.Height

    def _highlight(self, active):
        if self.hover == active:
            return
        self.hover = active
        for form,fn in ((self.main,'__showTabTarget'),(self.form,'__showDockTarget')):
            if not form.IsDisposed and form.webview.CoreWebView2 is not None:
                form.webview.CoreWebView2.ExecuteScriptAsync(f'window.{fn}?.({json.dumps(active)})')

    def _tear_off(self):
        from System.Windows.Forms import Timer
        # A Windows move loop during creation can block WebView2 initialization.
        # Only track the initiating gesture, without polling once released.
        if self._pressed():
            self.timer = Timer()
            self.timer.Interval = 15
            self.timer.Tick += self._tick
            self.timer.Start()
            self._tick()
        elif self._over_nav(self._pointer()):
            self._return_to_main()

    def _tick(self, *_):
        from System.Drawing import Point
        from System.Windows.Forms import Screen
        if self.tab._accepted or self.form.IsDisposed:
            self._stop()
            return
        point = self._pointer()
        held = self._pressed()
        cancel = bool(self.user.GetAsyncKeyState(0x1B) & 0x8000)
        dock = self._over_nav(point)
        if cancel or not held:
            self._stop()
            if cancel or dock:
                self._return_to_main()
                return
        else:
            self._highlight(dock)
        # Keep the grab point near the left of the title strip, clear of its tools.
        x = point.X - round(134*self.form._scale)
        y = point.Y - round(16*self.form._scale)
        if not held:
            area = Screen.FromPoint(point).WorkingArea
            # Avoid snapping a dropped window back to the centre of the screen.
            x = max(area.Left, min(x, area.Right - round(210*self.form._scale)))
            y = max(area.Top, min(y, area.Bottom - round(48*self.form._scale)))
        if x != self.form.Left or y != self.form.Top:
            self.form.Location = Point(x,y)

    def _return_to_main(self):
        # No edits are possible during the initial drag. Use the original state
        # even if the page is still loading when the user cancels the tear-off.
        self.tab._dock = True
        self.tab._destroy()

    def _moving(self, *_):
        if self.moving:
            self._highlight(self._over_nav(self._pointer()))

    def move(self, zone):
        if self.moving or self.timer or self.form.IsDisposed or not self._pressed():
            return
        self.zone = zone
        self.moving = True
        point = self._pointer()
        start = self.form.Location
        try:
            self.user.ReleaseCapture()
            pos = (point.X & 0xffff) | ((point.Y & 0xffff) << 16)
            self.user.SendMessageW(self.hwnd, 0xA1, 2, pos)  # WM_NCLBUTTONDOWN, HTCAPTION
        finally:
            self.moving = False
            self._highlight(False)
        if (not self.tab._accepted and self.form.Location != start
                and self._over_nav(self._pointer())):
            self.tab._dock = True
            self.tab._request_close()

    def _stop(self):
        if self.timer is not None:
            self.timer.Stop()
            self.timer.Tick -= self._tick
            self.timer.Dispose()
            self.timer = None
        self._highlight(False)

    def dispose(self, *_):
        self.form.ResizeBegin -= self._begin
        self.form.ResizeEnd -= self._end
        self.caption.dispose()
        if self.edge:
            self.edge.dispose()
        if self.tab._key != 'windows':
            self.form.HandleCreated -= self._taskbar
            if self.form.IsHandleCreated:
                try:
                    _set_taskbar_id(self.hwnd, None)
                except OSError:
                    logging.exception('无法清除小工具任务栏标识')
        try:
            from System.Windows.Forms import Screen
            bounds = self.form.Bounds if str(self.form.WindowState)=='Normal' else self.form.RestoreBounds
            screen = Screen.FromRectangle(bounds)
            area = screen.WorkingArea
            if bounds.Width > 0 and bounds.Height > 0 and bounds.IntersectsWith(area):
                self.tab._host.preferences.save(self.tab._key, {
                    'screen':screen.DeviceName, 'x':bounds.X-area.X, 'y':bounds.Y-area.Y,
                    'width':bounds.Width, 'height':bounds.Height, 'pinned':self.tab._pin,
                    **self.tab._opts})
        except Exception:
            logging.exception('无法记录独立窗口位置')
        self._stop()
        self.form.HandleCreated -= self._style
        self.form.Move -= self._moving
        self.form.FormClosed -= self.dispose


class Tab:
    def __init__(self, host, key, payload):
        self._host = host
        self._key = key
        self._state = payload.get('state')
        self._skin = payload.get('skin')
        self._saved = host.preferences.get(key)
        self._pin = self._saved.get('pinned',key=='switcher') is True
        self._opts = {}
        self._interacting = False
        if key=='switcher':
            self._options(self._saved)
        self._zone = payload.get('dragZone') if key=='windows' else None
        self._frame = None
        self._view = None
        self._closing = self._accepted = self._dock = False
        self._scale = UniformUiScale(preferences_file=host.api._ui_scale.file)
        # Only expose the APIs used by this page. In particular no launcher exit.
        for name in PAGES[key][1].split():
            setattr(self, name, getattr(host.api, name))

    def _options(self, opts):
        opacity = opts.get('opacity',100)
        self._opts = {'opacity':max(55,min(100,opacity)) if type(opacity) is int else 100,
                      'edge':opts.get('edge') is True,
                      'group': 'role' if opts.get('group')=='role' else 'plan'}

    def _create(self):
        import webview
        from System.Windows.Forms import Cursor, Screen
        from System import Action
        point = Cursor.Position
        saved = self._saved
        restore = not self._zone and all(type(saved.get(k)) is int for k in ('x','y','width','height'))
        screen = Screen.FromPoint(point)
        if restore:
            screen = next((s for s in Screen.AllScreens if s.DeviceName==saved.get('screen')), screen)
        rect = screen.WorkingArea
        scale = ctypes.windll.user32.GetDpiForSystem() / 96
        w, h = min(1140, int(rect.Width/scale)), min(790, int(rect.Height/scale))
        if self._key=='switcher':
            w,h = min(w,308),min(h,482)
        grip = 134 if self._zone else w/2
        x = max(rect.Left, min(point.X - grip*scale, rect.Right - w*scale))
        y = max(rect.Top, min(point.Y - 18*scale, rect.Bottom - h*scale))
        minimum = (min(880,w), min(610,h))
        if self._key=='switcher':
            minimum = (min(264,w), min(300,h))
        if restore:
            width = min(rect.Width, max(round(minimum[0]*scale),saved['width']))
            height = min(rect.Height, max(round(minimum[1]*scale),saved['height']))
            x = rect.Left + max(0,min(saved['x'],rect.Width-width))
            y = rect.Top + max(0,min(saved['y'],rect.Height-height))
            w,h = round(width/scale),round(height/scale)
        skin = self._skin if self._skin in CAPTIONS else 'dawn'
        base = self._host.main.real_url.split('#',1)[0].split('?',1)[0]
        url = base + '?detached=' + self._key + '#skin=' + skin
        view = webview.create_window(PAGES[self._key][0], url,
            js_api=self, width=w, height=h, min_size=minimum, on_top=self._pin,
            x=round(x/scale), y=round(y/scale), background_color=CAPTIONS[skin][0], hidden=True)
        self._view = view
        view.events.closing += self._request_close
        view.events.closed += self._closed
        view.events.loaded += self._apply
        view.events.maximized += self._maximized
        view.events.restored += self._restored
        def install():
            if not view.native.IsDisposed:
                self._host.caption(view, self._skin)
                self._frame = _TabFrame(self,self._zone)
                if restore:
                    view.native.SetBounds(x,y,width,height)
                if not self._accepted and not self._host.stopping:
                    view.native.Show()
                    view.native.Activate()
        view.native.Invoke(Action(install))
        if view.events.closed.is_set():
            self._closed()
        elif self._host.stopping or self._accepted:
            self._destroy()
        elif view.events.loaded.is_set():
            self._apply()

    def _maximized(self):
        if not self._accepted and self._view.events.loaded.is_set():
            self._view.run_js('window.__setTabMaximized?.(true)')

    def _restored(self):
        if not self._accepted and self._view.events.loaded.is_set():
            self._view.run_js('window.__setTabMaximized?.(false)')

    def _apply(self):
        if not self._accepted:
            self._host.caption(self._view, self._skin)
            if self._frame and not self._view.native.IsDisposed:
                from System import Action
                self._view.native.BeginInvoke(Action(self._frame.caption.refresh))
            self._scale.preferences = dict(self._host.api._ui_scale.preferences)
            self._scale.attach(self._view)

    def _activate(self):
        if self._view is None:
            return
        if self._frame and self._frame.edge:
            from System import Action
            self._view.native.Invoke(Action(lambda:self._frame.edge.reveal()))
        if str(self._view.native.WindowState)=='Minimized':
            self._view.restore()
        self._view.show()

    def _destroy(self):
        self._accepted = True
        if self._view and not self._view.events.closed.is_set():
            self._view.destroy()

    def _closed(self):
        with self._host.lock:
            if self._host.tabs.get(self._key) is not self:
                return
            del self._host.tabs[self._key]
        if not self._host.stopping:
            if self._dock:
                if str(self._host.main.native.WindowState)=='Minimized':
                    self._host.main.restore()
                self._host.main.show()
            args = json.dumps([self._key, self._dock, self._state])
            self._host.main.run_js('window.__onDetachedClosed?.(...'+args+')')

    def _request_close(self):
        if self._accepted or self._host.stopping:
            return True
        # FormClosing runs on the UI thread. Return before calling JS/Invoke.
        if not self._closing:
            self._closing = True
            Thread(target=self._collect, daemon=True).start()
        return False

    def _collect(self):
        try:
            result = self._view.evaluate_js('window.__captureTab?.() || null')
            if result and not result.get('ok'):
                self._dock = False
                return
            if result:
                self._state = result['state']
            self._destroy()
        except Exception:
            # A failed renderer must not leave an unclosable window.
            self._destroy()
        finally:
            self._closing = False

    def detached_window(self, action, payload=None):
        try:
            if action == 'context':
                form = self._view.native if self._view else None
                return {'ok':True,'data':{'nativeCaption':True,'skin':self._skin,'state':self._state,
                        'pinned':self._pin, 'options':self._opts,
                        'maximized':bool(form and str(form.WindowState)=='Maximized')}}
            if self._key=='assistant' and action=='assistant_context':
                return {'ok':True,'data':self._host.main.evaluate_js('window.__assistantContext?.()')}
            if self._key=='assistant' and action=='assistant_settings':
                if str(self._host.main.native.WindowState)=='Minimized':
                    self._host.main.restore()
                self._host.main.show()
                self._host.main.run_js('window.__assistantSettings?.()')
                return {'ok':True}
            if self._key=='disk':
                api = self._host.api
                if action=='disk_scan':
                    return api.usage_metrics('disk')
                if action=='disk_prefs':
                    with api._lock:
                        return {'ok': True, 'data': api._config().get('image_sharing') or {}}
                if action=='disk_sharing':
                    return api.command('image_sharing', payload)
            if self._key=='monitor' and action=='sample':
                return self._host.api.usage_metrics('monitor', (payload or {}).get('since',0))
            if self._key=='windows' and action=='monitor':
                if 'monitor' in self._host.api._config().get('ui_preferences',{}).get('hidden_nav_items',[]):
                    raise ValueError('请先在外观设置中显示「多开监控」')
                self._host.main.run_js('window.__openTrayTool?.("monitor")')
                return {'ok':True}
            if self._key=='switcher' and action=='switch':
                op = payload.get('op')
                if op not in ('switcher','focus','minimize','restore','request_close'):
                    raise ValueError('不支持的速切操作')
                return self._host.api.running_windows('switch_focus' if op=='focus' else op,
                                                      {'windows':[{'id':payload.get('id')}]})
            if self._key=='switcher' and action=='switch_settings':
                from System import Action
                self._options(payload)
                self._view.native.Invoke(Action(lambda:self._frame.edge.configure()))
            elif self._key=='switcher' and action=='interacting':
                self._interacting = payload.get('active') is True
            elif action == 'pin':
                from System import Action
                value = payload.get('enabled') is True
                self._view.native.Invoke(Action(lambda: setattr(self._view.native,'TopMost',value)))
                self._pin = value
                self._view.native.Invoke(Action(self._frame.caption.refresh))
            elif action == 'move' and self._frame:
                from System import Action
                zone = self._host.main.evaluate_js('window.__tabDropZone?.() || null') if self._key=='windows' else None
                self._view.native.BeginInvoke(Action(lambda: self._frame.move(zone)))
            elif action == 'minimize':
                self._view.minimize()
            elif action == 'maximize':
                if str(self._view.native.WindowState)=='Maximized':
                    self._view.restore()
                else:
                    self._view.maximize()
            elif action == 'close':
                self._request_close()
            elif action == 'dock' and self._key=='windows':
                self._dock = True
                self._request_close()
            elif action == 'launch' and self._key=='bounty':
                role = json.dumps(str(payload['id']))
                return self._host.main.evaluate_js('window.__launchDetachedRole('+role+')')
            else:
                raise ValueError('不支持的窗口操作')
            return {'ok':True}
        except Exception as exc:
            return {'ok':False,'error':str(exc)}


class DetachedWindows:
    def __init__(self, view, api, brand, caption):
        self.main, self.api, self.brand, self.caption = view, api, brand, caption
        self.lock, self.tabs, self.stopping = RLock(), {}, False
        self.preferences = ToolPreferences(api._ui_scale.file)

    def detach_tab(self, action, key='', payload=None):
        payload = payload or {}
        try:
            if self.stopping:
                raise ValueError('启动器正在退出')
            if action=='open':
                if key not in PAGES:
                    raise ValueError('此页不支持独立窗口')
                if key!='windows':
                    if key=='assistant' and not any(item.get('id')=='daily_assistant' and item.get('installed') and item.get('enabled')
                                                    for item in self.api._plugin_summary()['items']):
                        raise ValueError('请先在设置中启用日常助手')
                    if key not in ('switcher','monitor','disk','assistant'):
                        self.api._require_data_access()
                    if key in self.api._config().get('ui_preferences',{}).get('hidden_nav_items',[]):
                        raise ValueError('页面已隐藏')
            with self.lock:
                tab = self.tabs.get(key)
                create = action=='open' and tab is None
                if create:
                    tab = self.tabs[key] = Tab(self,key,payload)
                current = list(self.tabs.values())
            if create:
                try:
                    tab._create()
                except Exception:
                    with self.lock:
                        self.tabs.pop(key,None)
                    tab._destroy()
                    raise
            elif action in ('focus','open'):
                if not tab:
                    raise ValueError('独立窗口已关闭')
                tab._activate()
            elif action=='close':
                if tab:
                    if payload.get('force'):
                        tab._destroy()
                    else:
                        tab._dock = bool(payload.get('dock'))
                        tab._request_close()
            elif action=='sync':
                for item in current:
                    item._skin = payload['skin']
                    if item._view and item._view.events.loaded.is_set() and not item._accepted:
                        item._apply()
                        item._view.run_js('window.__syncDetachedSkin?.('+json.dumps(item._skin)+')')
            elif action=='customize':
                self.preferences.customize(payload)
            elif action=='tray':
                rows = []
                seen = set()
                for row in payload.get('items', []):
                    key = row['id']
                    if key in seen or key not in PAGES or key == 'windows':
                        raise ValueError('托盘工具无效')
                    seen.add(key)
                    rows.append((key, PAGES[key][0], row.get('pinned') is True, row.get('open') is True))
                if self.api._tray is not None:
                    self.api._tray.update_tools(rows, payload.get("skin"))
            elif action!='list':
                raise ValueError('不支持的标签操作')
            with self.lock:
                return {'ok':True,'data':{'pages':list(self.tabs),'navigation':self.preferences.get('navigation')}}
        except Exception as exc:
            return {'ok':False,'error':str(exc)}

    def shutdown(self):
        with self.lock:
            self.stopping = True
            tabs = list(self.tabs.values())
        for tab in tabs:
            try:
                tab._destroy()
            except Exception:
                logging.exception('关闭独立窗口失败，将继续关闭其他窗口')
