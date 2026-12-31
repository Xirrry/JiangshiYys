"""Windows tray shortcuts for the launcher, using the existing WinForms runtime.

Configuration updates only replace an in-memory menu snapshot. Native UI work
is marshalled onto the launcher's own UI thread; actions run on worker threads.
Importing this module does not initialize CLR, create a window or show an icon.
"""
import ctypes as C
from ctypes import wintypes as W
import os
import json
import threading


# Surface, text, accent, danger, hover, danger hover and divider.
_TRAY_PALETTES = {
    'paper': 'fffbf4 42372d 406451 a6442f e6eee1 fbe7e0 dfd0bb',
    'dawn': 'fcfafc 242431 86533f ad453f f0e9f0 fae6e5 e1dbe3',
    'bamboo': 'fafbf8 383d36 627460 a65e54 dfe6dc f7e5df d5d9cf',
    'mist': 'fafafa 363d43 526e84 a56060 e0e5e9 f5e6e6 d4d8dc',
    'ink': '292c2e dfe5e1 a2cbbd f0a39c 3c4445 503535 414648',
}


class NativeTray:
    def __init__(self, view, icon_path, brand, *, on_close, on_plan,
                 on_error=None, backend=None, dispatch=None):
        self.view = view
        self.icon_path = str(icon_path)
        self.brand = str(brand)
        self.on_close, self.on_plan, self.on_error = on_close, on_plan, on_error
        self._backend = backend
        self._dispatch = dispatch or self._thread
        self._lock = threading.RLock()
        self._plans, self._available = (), False
        self._tools = ()
        self._skin = 'paper'
        self._attached, self._closed = False, False

    @staticmethod
    def _thread(callback):
        threading.Thread(target=callback, name='launcher-tray-action', daemon=True).start()

    @property
    def backend(self):
        with self._lock:
            if self._backend is None:
                if self._closed:
                    raise ValueError('托盘已经关闭')
                self._backend = _WinFormsTray(self.view, self._report, self.open_tool)
            return self._backend

    def _report(self, error):
        if self.on_error:
            try:
                self.on_error(str(error))
            except Exception:
                pass

    def update(self, plans, available=True):
        """Cache only: safe while DesktopApi holds its configuration lock."""
        if not isinstance(plans, (tuple, list)) or type(available) is not bool:
            raise ValueError('托盘方案列表无效')
        names, seen = [], set()
        for row in plans:
            name = row.get('name') if isinstance(row, dict) else row
            if not isinstance(name, str) or not name.strip() or name in seen:
                continue
            if any(ord(c) < 32 for c in name):
                continue
            names.append(name)
            seen.add(name)
        with self._lock:
            if self._closed:
                return False
            self._plans, self._available = tuple(names), available
        return True

    def update_tools(self, rows, skin=None):
        with self._lock:
            if not self._closed:
                self._tools = tuple(rows)
                if skin in _TRAY_PALETTES:
                    self._skin = skin

    def open_tool(self, key):
        def run():
            if any(row[0] == key for row in self._snapshot()['tools']):
                self.view.run_js('window.__openTrayTool?.(' + json.dumps(key) + ')')
        return self._action(run)

    def _snapshot(self):
        with self._lock:
            available = self._available and not self._closed
            return {'plans': self._plans, 'available': available, 'skin': self._skin,
                    'tools': self._tools if available else ()}

    def attach(self):
        with self._lock:
            if self._closed or self._attached:
                return False
            self._attached = True
        try:
            self.backend.attach(self.brand, self.icon_path, self._snapshot,
                                self.show, self.hide, self.request_close, self.launch)
            return True
        except Exception as error:
            with self._lock:
                self._attached = False
            self._report(error)
            return False

    def _action(self, callback):
        with self._lock:
            if self._closed:
                return False
        def run():
            with self._lock:
                if self._closed:
                    return
            try:
                callback()
            except Exception as error:
                self._report(error)
        self._dispatch(run)
        return True

    def show(self):
        return self._action(lambda: self.backend.show())

    def hide(self):
        return self._action(lambda: self.backend.hide())

    def launch(self, name):
        def run():
            # Validate again on the worker: a menu may be open while plans change.
            self.backend.show()
            current = self._snapshot()
            if not current['available'] or name not in current['plans']:
                raise ValueError('方案已变化或当前不可启动，请打开主窗口检查')
            self.on_plan(name)
        return self._action(run)

    def request_close(self):
        def run():
            self.backend.show()
            self.on_close()
        return self._action(run)

    def close(self):
        """Idempotent; accepted native closing disposes the icon on the UI thread."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            backend = self._backend
        if backend is not None:
            try:
                backend.close()
            except Exception as error:
                self._report(error)


class _WinFormsTray:
    def __init__(self, view, report, on_tool=None):
        self._on_tool = on_tool
        self._tool_handlers = []
        self._tool_rows = None
        self._style_tool = None
        self.view, self.report = view, report
        self._icon = self._menu = self._plans_item = self._image = None
        self._handlers, self._plan_handlers = [], []
        self._art = []
        self._style_handlers = []
        self._native = None
        self._disposed = False
        self._dispose_requested = False
        self._pending = set()
        self._pending_lock = threading.Lock()

    def _marshal(self, callback, *, wait=False):
        from System import Action
        native = self._native or self.view.native
        if native is None or native.IsDisposed:
            return False
        if not native.InvokeRequired:
            callback()
            return True
        done = threading.Event()
        holder = []
        def run():
            try:
                callback()
            except Exception as error:
                self.report(error)
            finally:
                done.set()
                with self._pending_lock:
                    if holder:
                        self._pending.discard(holder[0])
        action = Action(run)
        holder.append(action)
        with self._pending_lock:
            self._pending.add(action)
        try:
            native.BeginInvoke(action)
        except Exception:
            with self._pending_lock:
                self._pending.discard(action)
            raise
        # Only shutdown uses a bounded wait. update() never reaches this method.
        return done.wait(.75) if wait else True

    def attach(self, brand, icon_path, snapshot, on_show, on_hide, on_close, on_plan):
        self._native = self.view.native
        if not self._marshal(lambda: self._create(brand, icon_path, snapshot,
                                                  on_show, on_hide, on_close, on_plan)):
            raise ValueError('启动器窗口尚未就绪，暂未创建托盘')

    def _style_menu(self, show, hide, close, skin):
        from System.Drawing import Bitmap, Color, Graphics, Pen, SolidBrush, Size
        from System.Drawing.Drawing2D import SmoothingMode, LineCap, LineJoin
        from System.Windows.Forms import (ToolStripProfessionalRenderer, Padding,
                                         SystemInformation, ToolStripItemImageScaling)
        if SystemInformation.HighContrast:
            return None
        paper, ink, green, red, selected, warning, line = (
            Color.FromArgb(*bytes.fromhex(code)) for code in _TRAY_PALETTES[skin].split()
        )
        scale = max(1, self._native.DeviceDpi / 96)
        def px(n):
            return round(n * scale)

        def glyph(color, *paths):
            image = Bitmap(px(26), px(32))
            self._art.append(image)
            g = Graphics.FromImage(image)
            pen = Pen(color, 1.45)
            try:
                g.SmoothingMode = SmoothingMode.AntiAlias
                g.ScaleTransform(float(scale), float(scale))
                g.TranslateTransform(4.0, 7.0)
                pen.StartCap = pen.EndCap = LineCap.Round
                pen.LineJoin = LineJoin.Round
                for path in paths:
                    for a, b in zip(path, path[1:]):
                        g.DrawLine(pen, *a, *b)
            finally:
                pen.Dispose()
                g.Dispose()
            return image

        window = glyph(ink, [(2,3),(16,3),(16,15),(2,15),(2,3)], [(2,7),(16,7)])
        down = glyph(ink, [(9,2),(9,11)], [(5,7),(9,11),(13,7)], [(3,15),(15,15)])
        play = glyph(green, [(5,3),(15,9),(5,15),(5,3)])
        power = glyph(red, [(9,2),(9,8)], [(5,5),(3,8),(3,11),(5,14),(8,16),
                                           (10,16),(13,14),(15,11),(15,8),(13,5)])
        renderer = ToolStripProfessionalRenderer()
        renderer.RoundedEdges = False
        def brush(color):
            fill = SolidBrush(color)
            self._art.append(fill)
            return fill
        base, hover, danger = map(brush, [paper, selected, warning])
        edge = Pen(line)
        self._art.append(edge)

        def surface(sender, e):
            e.Graphics.FillRectangle(base, e.AffectedBounds)
        def border(sender, e):
            e.Graphics.DrawRectangle(edge, 0, 0, e.ToolStrip.Width-1, e.ToolStrip.Height-1)
        def separator(sender, e):
            y = e.Item.Height // 2
            e.Graphics.FillRectangle(base, 0, 0, e.Item.Width, e.Item.Height)
            e.Graphics.DrawLine(edge, px(10), y, e.Item.Width-px(10), y)
        def background(sender, e):
            item = e.Item
            e.Graphics.FillRectangle(base, 0, 0, item.Width, item.Height)
            if item.Enabled and (item.Selected or item.Pressed):
                e.Graphics.FillRectangle(danger if item == close else hover,
                                         px(4), 1, item.Owner.Width-px(8)-item.Bounds.X, item.Height-2)
        for event, callback in [('RenderToolStripBackground',surface),
                                ('RenderImageMargin',surface),
                                ('RenderToolStripBorder',border),
                                ('RenderSeparator',separator),
                                ('RenderMenuItemBackground',background)]:
            getattr(renderer, event).__iadd__(callback)
            self._style_handlers.append((renderer, event, callback))
        for menu in (self._menu, self._plans_item.DropDown, self._tools_item.DropDown):
            menu.Renderer = renderer
            menu.BackColor = paper
            menu.ShowItemToolTips = True
            menu.ImageScalingSize = Size(px(26), px(32))
            menu.MinimumSize = Size(px(165), 0) if menu == self._menu else Size.Empty
            menu.Padding = Padding(1, px(6), 1, px(6))
        def decorate(item, image=None, color=ink):
            # WinForms offsets text with vertical padding. Size rows via the icon canvas.
            item.Padding = Padding(0, 0, px(40), 0)
            item.ForeColor = color
            if image is not None:
                item.ImageScaling = getattr(ToolStripItemImageScaling, 'None')
                item.Image = image
        decorate(show, window)
        decorate(hide, down)
        decorate(self._plans_item, play, green)
        tool = glyph(ink, [(3,3),(8,3),(8,8),(3,8),(3,3)], [(11,3),(16,3),(16,8),(11,8),(11,3)],
                     [(3,11),(8,11),(8,16),(3,16),(3,11)], [(11,11),(16,11),(16,16),(11,16),(11,11)])
        active = glyph(green, [(3,9),(7,13),(15,5)])
        self._style_tool = lambda item, opened: decorate(item, active if opened else tool, green if opened else ink)
        decorate(self._tools_item, tool)
        decorate(close, power, red)
        return lambda item: decorate(item, play)

    def _create(self, brand, icon_path, snapshot, on_show, on_hide, on_close, on_plan):
        if self._dispose_requested or self._icon is not None:
            return
        import clr
        clr.AddReference('System.Windows.Forms')
        clr.AddReference('System.Drawing')
        from System.Drawing import Icon
        from System.Windows.Forms import NotifyIcon, ContextMenuStrip, ToolStripMenuItem, ToolStripSeparator

        self._image = Icon(icon_path)
        self._menu = ContextMenuStrip()
        self._icon = NotifyIcon()
        self._icon.Text = brand[:63]
        self._icon.Icon = self._image
        self._icon.ContextMenuStrip = self._menu
        show = ToolStripMenuItem('显示主窗口')
        hide = ToolStripMenuItem('隐藏到托盘')
        self._plans_item = ToolStripMenuItem('启动方案')
        self._tools_item = ToolStripMenuItem('小工具')
        self._tools_separator = ToolStripSeparator()
        close = ToolStripMenuItem('退出')
        for item, callback in ((show, on_show), (hide, on_hide), (close, on_close)):
            handler = lambda sender, args, callback=callback: callback()
            item.Click += handler
            self._handlers.append((item, 'Click', handler))
        for item in (show, hide, self._plans_item, self._tools_separator, self._tools_item, ToolStripSeparator(), close):
            self._menu.Items.Add(item)
        style_plan = current_skin = None

        def populate(sender=None, args=None):
            nonlocal style_plan, current_skin
            data = snapshot()
            children = list(self._plans_item.DropDownItems)
            self._plans_item.DropDownItems.Clear()
            for child in children:
                child.Dispose()
            self._plan_handlers.clear()
            skin = data.get('skin', 'paper')
            if skin != current_skin:
                self._populate_tools(())
                for target, event, handler in self._style_handlers:
                    getattr(target, event).__isub__(handler)
                self._style_handlers.clear()
                for item in (show, hide, self._plans_item, self._tools_item, close):
                    item.Image = None
                for resource in self._art:
                    resource.Dispose()
                self._art.clear()
                self._style_tool = style_plan = None
                try:
                    style_plan = self._style_menu(show, hide, close, skin)
                    current_skin = skin
                except Exception as error:
                    self.report(error)
            self._populate_tools(data.get('tools', ()))
            self._plans_item.Enabled = bool(data['available'] and data['plans'])
            if not data['plans']:
                item = ToolStripMenuItem('暂无已保存方案')
                item.Enabled = False
                self._plans_item.DropDownItems.Add(item)
            else:
                for name in data['plans']:
                    # WinForms treats '&' as a mnemonic; preserve the actual name.
                    label = name if len(name) <= 24 else name[:16] + '…' + name[-6:]
                    item = ToolStripMenuItem(label.replace('&', '&&'))
                    item.ToolTipText = name
                    if style_plan:
                        style_plan(item)
                    handler = lambda sender, args, name=name: on_plan(name)
                    item.Click += handler
                    self._plan_handlers.append((item, handler))
                    self._plans_item.DropDownItems.Add(item)

        self._populate = populate
        self._menu.Opening += populate
        self._handlers.append((self._menu, 'Opening', populate))
        double = lambda sender, args: on_show()
        self._icon.DoubleClick += double
        self._handlers.append((self._icon, 'DoubleClick', double))
        disposed = lambda sender, args: self._dispose_ui()
        self._native.Disposed += disposed
        self._handlers.append((self._native, 'Disposed', disposed))
        populate()
        self._icon.Visible = True

    def _populate_tools(self, rows):
        from System.Windows.Forms import ToolStripMenuItem
        if rows == self._tool_rows:
            return
        for parent, item, handler in self._tool_handlers:
            item.Click -= handler
            parent.Remove(item)
            item.Dispose()
        self._tool_handlers.clear()
        self._tools_separator.Available = bool(rows)
        self._tools_item.Available = any(not row[2] for row in rows)
        for key, label, pinned, opened in rows:
            item = ToolStripMenuItem(label)
            item.ToolTipText = '唤起已打开的窗口' if opened else '打开独立窗口'
            if self._style_tool:
                self._style_tool(item, opened)
            else:
                item.Checked = opened
            handler = lambda sender, args, key=key: self._on_tool(key)
            item.Click += handler
            if pinned:
                parent = self._menu.Items
                parent.Insert(parent.IndexOf(self._tools_item), item)
            else:
                parent = self._tools_item.DropDownItems
                parent.Add(item)
            self._tool_handlers.append((parent, item, handler))
        self._tool_rows = rows

    def _show_ui(self):
        # Restore the launcher's previous maximized state instead of forcing Normal.
        if self._dispose_requested:
            return
        native = self._native
        if native is None or native.IsDisposed:
            return
        hwnd = int(native.Handle.ToInt64())
        user = C.WinDLL('user32', use_last_error=True)
        user.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
        user.IsIconic.argtypes = [W.HWND]
        user.ShowWindow.argtypes = [W.HWND, C.c_int]
        user.SetForegroundWindow.argtypes = [W.HWND]
        owner = W.DWORD()
        user.GetWindowThreadProcessId(hwnd, C.byref(owner))
        if owner.value != os.getpid():
            raise ValueError('托盘主窗口身份已变化')
        minimized = bool(user.IsIconic(hwnd))
        # Keep WinForms' managed visibility state in sync with the native show.
        # Otherwise Hide() can be a no-op after restoring an initially hidden form.
        native.Show()
        user.ShowWindow(hwnd, 9 if minimized else 5)
        user.SetForegroundWindow(hwnd)

    def show(self):
        if not self._marshal(self._show_ui):
            raise ValueError('主窗口已经关闭')

    def hide(self):
        def hide_ui():
            if self._dispose_requested:
                return
            native = self._native
            if native is None or native.IsDisposed:
                return
            hwnd = int(native.Handle.ToInt64())
            user = C.WinDLL('user32', use_last_error=True)
            user.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
            user.ShowWindow.argtypes = [W.HWND, C.c_int]
            owner = W.DWORD()
            user.GetWindowThreadProcessId(hwnd, C.byref(owner))
            if owner.value != os.getpid():
                raise ValueError('托盘主窗口身份已变化')
            native.Hide()
            # Other activation paths may previously have shown the native HWND
            # without updating WinForms.Visible. Hide both views of that state.
            user.ShowWindow(hwnd, 0)
        if not self._marshal(hide_ui):
            raise ValueError('主窗口已经关闭')

    def _dispose_ui(self):
        if self._disposed:
            return
        self._disposed = True
        for target, event, handler in self._handlers + self._style_handlers:
            try:
                getattr(target, event).__isub__(handler)
            except Exception:
                pass
        self._handlers.clear()
        self._style_handlers.clear()
        self._tool_handlers.clear()
        self._style_tool = None
        self._plan_handlers.clear()
        for target in (self._icon, self._menu, self._image):
            if target is not None:
                try:
                    if target is self._icon:
                        target.Visible = False
                    target.Dispose()
                except Exception as error:
                    self.report(error)
        self._icon = self._menu = self._plans_item = self._image = None
        for resource in self._art:
            resource.Dispose()
        self._art.clear()

    def close(self):
        self._dispose_requested = True
        if self._disposed:
            return
        # Normal shutdown calls this from accepted FormClosing, on its UI thread.
        # The fallback covers exceptions before/after the message loop exits.
        if not self._marshal(self._dispose_ui, wait=True):
            self._dispose_ui()
