"""Vue 3 / WebView2 desktop shell. Existing Python launcher remains the backend."""
from pathlib import Path
import sys
import traceback
import logging
import os
import json

ROOT = Path(__file__).resolve().parent
if not __package__ and str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'vendor'))
BRAND = json.loads((ROOT / 'brand.json').read_text(encoding='utf-8'))


def _set_dawn_caption(view, enabled):
    """Keep native hit testing, Snap Layouts and the system caption buttons."""
    import ctypes
    if sys.getwindowsversion().build < 22000:
        return False
    try:
        hwnd = ctypes.c_void_p(view.native.Handle.ToInt64())
        from detached_windows import CAPTIONS
        skin = 'dawn' if enabled is True else enabled
        colors = CAPTIONS.get(skin, (None,None,None))
        for attr, rgb in zip((35,36,34),colors):
            # DWM COLORREF stores the RGB bytes in little-endian order.
            value = ctypes.c_uint32(int.from_bytes(bytes.fromhex(rgb[1:]),'little') if rgb else 0xffffffff)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) != 0:
                return False
        return True
    except (AttributeError, OSError):
        return False


def _release_resources(*callbacks):
    for callback in callbacks:
        try:
            callback()
        except Exception:
            logging.exception('退出清理失败，继续释放其他资源')


def main():
    from desktop_runtime import relaunch_if_needed
    if relaunch_if_needed(ROOT):
        return
    import single_instance
    global _instance
    _instance = single_instance.Instance()
    if _instance.duplicate:
        _instance.activate_existing(legacy_title=BRAND['name'])
        _instance.close()
        return
    import msvcrt
    diagnostics = os.environ.get('YYS_DESKTOP_DIAGNOSTICS') == '1'
    def stage(name):
        if diagnostics:
            try:
                (ROOT / 'desktop-stage.txt').write_text(name, encoding='utf-8')
            except OSError:
                logging.warning('无法写入启动诊断记录')
    stage('initializing')
    import ctypes
    # Opt into per-monitor rendering before CLR creates any native controls.
    # This affects this launcher process only, never the game's display settings.
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('XiNai.JiangshiYys.Launcher')
    stage('import-webview')
    import webview
    stage('webview-imported')
    from desktop_api import DesktopApi
    (ROOT / 'data').mkdir(exist_ok=True)
    lock = (ROOT / 'data/launcher.lock').open('a+b')
    try:
        if (ROOT / 'data/launcher.lock').stat().st_size == 0:
            lock.write(b'0')
            lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        _instance.activate_existing(legacy_title=BRAND['name'])
        lock.close()
        _instance.close()
        return
    entry = ROOT / 'frontend/dist/index.html'
    if not entry.is_file():
        raise RuntimeError('缺少前端构建文件 frontend/dist/index.html')
    stage('bridge')
    api = DesktopApi()
    from detached_windows import CAPTIONS
    # Seed the first frame without waiting for the full dashboard snapshot.
    skin, top = 'dawn', True
    try:
        prefs = api._config().get('ui_preferences') or {}
        if prefs.get('skin') in CAPTIONS:
            skin = prefs['skin']
        top = prefs.get('top_nav') is not False
    except Exception:
        # Keep configuration recovery reachable even if the file cannot load.
        stage('appearance-fallback')
    stage('create-window')
    from close_guard import CloseGuard, WindowSizeMemory
    width, height = 1480, 980
    available_width, available_height = 32768, 32768
    try:
        primary = __import__('window_layout').screens()[0]
        scale = ctypes.windll.user32.GetDpiForSystem() / 96
        available_width = max(800, int(primary['work'][2] / scale) - 24)
        available_height = max(540, int(primary['work'][3] / scale) - 24)
        width = min(width, available_width)
        height = min(height, available_height)
    except (AttributeError, OSError, IndexError):
        pass
    minimum = (min(1120,width), min(680,height))
    window_memory = WindowSizeMemory(ROOT / 'data/window-state.json', (width,height), (available_width,available_height), minimum)
    view = webview.create_window(BRAND['name'] + ' · v' + BRAND['version'], str(entry)+f'#skin={skin}&top={int(top)}', js_api=api,
                          **window_memory.options, min_size=minimum, background_color=CAPTIONS[skin][0],
                          text_select=False)
    def set_dawn_caption(enabled):
        return _set_dawn_caption(view, enabled)
    from detached_windows import DetachedWindows
    detached = DetachedWindows(view, api, BRAND, _set_dawn_caption)
    view.expose(set_dawn_caption, detached.detach_tab)
    view.events.before_show += lambda: _set_dawn_caption(view, skin)
    view.events.shown += lambda: _instance.attach(view)
    ui_scale=api._ui_scale
    view.events.loaded += lambda: ui_scale.attach(view)
    import threading
    def defer_close(callback):
        def run():
            import time
            time.sleep(0.05)  # Let FormClosing return before requesting browser UI.
            callback()
        threading.Thread(target=run, daemon=True).start()
    def request_close():
        try:
            handled = view.evaluate_js("Boolean(window.__requestLauncherClose && window.__requestLauncherClose())")
            if handled:
                return
        except Exception:
            pass
        if view.create_confirmation_dialog('关闭启动器', '界面尚未就绪，确认关闭启动器？'):
            api._allow_close = True
            view.destroy()
    from launcher_tray import NativeTray
    def tray_error(message):
        api._note('托盘：' + str(message))
    def tray_plan_result(result):
        if isinstance(result, dict) and result.get('ok') is False:
            tray_error(result.get('error') or '方案未能启动，请打开主窗口检查')
    def start_tray_plan(name):
        script = "window.__launchSavedPlanFromTray ? window.__launchSavedPlanFromTray(" + json.dumps(name, ensure_ascii=False) + ") : ({ok:false,error:'界面尚未就绪，请稍后再试'})"
        view.evaluate_js(script, callback=tray_plan_result)
    tray = NativeTray(view, ROOT / 'assets/app-icon.ico', BRAND['name'],
                      on_close=request_close, on_plan=start_tray_plan, on_error=tray_error)
    api._tray = tray
    view.events.shown += tray.attach
    close_guard = CloseGuard(lambda: api._allow_close, defer_close, request_close)
    def on_closing():
        accepted = close_guard()
        if accepted:
            _release_resources(detached.shutdown, tray.close, _instance.detach,
                               lambda: window_memory.capture(view))
        return accepted
    view.events.closing += on_closing
    view.events.maximized += window_memory.mark_maximized
    view.events.restored += window_memory.mark_restored
    def on_start():
        import time, json
        stage('gui-started')
        view.show()
        if not diagnostics:
            return
        for attempt in range(15):
            time.sleep(1)
            try:
                health = view.evaluate_js("({connected:!document.querySelector('.connecting'),layout:!!document.querySelector('.layout-card'),groups:document.querySelectorAll('.account-group').length,width:document.documentElement.clientWidth,dpr:window.devicePixelRatio,font:getComputedStyle(document.body).fontFamily,viewportHeight:innerHeight,pageHeight:document.documentElement.scrollHeight,layoutBottom:document.querySelector('.layout-card')?.getBoundingClientRect().bottom,controlsBottom:document.querySelector('.layout-footer')?.getBoundingClientRect().bottom,horizontalOverflow:document.documentElement.scrollWidth>innerWidth})")
                health['ui_scale']=ui_scale.status
                (ROOT / 'desktop-health.json').write_text(json.dumps(health), encoding='utf-8')
                if health.get('connected') and health.get('layout'):
                    break
            except Exception:
                pass
    view.events.loaded += lambda: stage('page-loaded')
    stage('starting-gui')
    try:
        webview.start(on_start, gui='edgechromium', http_server=True, debug=False, private_mode=True, icon=str(ROOT / 'assets/app-icon.ico'))
    finally:
        _release_resources(api._stop_assistant, tray.close, api.close_window_policy, api.close_group_frames,
                           lock.close, _instance.close)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        (ROOT / 'desktop-error.log').write_text(traceback.format_exc(), encoding='utf-8')
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, '界面未能打开，详情见 desktop-error.log。旧版仍可运行 launcher.pyw。', '启动失败', 0)
