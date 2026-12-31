"""Exercise the real polling loop against fake HWNDs only."""
from _project import ROOT
from ctypes import wintypes as W
from types import SimpleNamespace
from unittest.mock import patch
import time
import desktop_api
import window_layout as layout


def exercise(count, stuck=(), ignored=(), offline=(), minimized=False, from_maximized=False):
    ids = list(map(str, range(1, count+1)))
    targets = {k: (int(k)*10, 0, 960, 570) for k in ids}
    current = {int(k): (0, 0, 960, 570) for k in ids}
    calls = dict.fromkeys(current, 0)
    icons = set(current) if minimized else set()
    zoomed = set()
    def show(hwnd, mode):
        assert mode == 4
        if hwnd in icons:
            icons.discard(hwnd)
            if from_maximized:
                zoomed.add(hwnd)
        else:
            zoomed.discard(hwnd)
        return True
    raised = []
    cfg = {}
    api = object.__new__(desktop_api.DesktopApi)
    api._app = SimpleNamespace(process_stamp=lambda pid: pid*10)
    api._policy_identities = {}
    api._window_policy = None
    api._ids = lambda keys: keys
    api._state = lambda k: {} if k in offline else dict(pid=int(k), stamp=int(k)*10)
    api._config = lambda: cfg
    api._layout = lambda p, *, frame_states: (ids, targets, None, None)
    api._save = api._note = lambda *args: None

    def move(hwnd, after, x, y, w, h, flags):
        calls[hwnd] += 1
        if hwnd not in stuck and (hwnd not in ignored or calls[hwnd] > 1):
            current[hwnd] = (x, y, w, h)
        return True

    def bounds(hwnd, u):
        x, y, w, h = current[hwnd]
        return (W.RECT(x,y,x+w,y+h),)*2

    def client(hwnd, ref):
        ref._obj.right, ref._obj.bottom = 960, 540
        return True

    u = SimpleNamespace(GetWindowThreadProcessId=lambda h, p: setattr(p._obj,'value',h),
                        IsIconic=icons.__contains__, IsZoomed=zoomed.__contains__,
                        ShowWindowAsync=show,
                        GetWindowRect=client, GetClientRect=client, SetWindowPos=move)
    with patch.multiple(layout, api=lambda: u, window_for=lambda pid: pid,
                        visible_bounds=bounds, raise_tracked=lambda s, fn: raised.append(s['pid'])):
        start = time.perf_counter()
        n = api._arrange({'ids':ids,'settings':{'mode':'错落排列'}})
        print(count, 'windows', n, 'placed', round(time.perf_counter()-start,3), 's')
    successful = {k:r for k,r in targets.items() if int(k) not in stuck and k not in offline}
    assert n == len(successful) and cfg['last_window_positions'] == successful
    assert raised == list(map(int, successful))
    assert all(c <= 2 for c in calls.values())


def check_policy():
    from window_policy import Controller
    api = object.__new__(desktop_api.DesktopApi)
    api._app = SimpleNamespace(process_stamp=lambda pid: pid*10)
    states = {k:dict(pid=int(k),stamp=int(k)*10) for k in ('1','2','3')}
    api._policy_identities = {(s['pid'],s['stamp']):[k] for k,s in states.items()}
    policy = api._window_policy = Controller(api._app.process_stamp, start=False)
    policy.update([dict(id=k, state=s, lock_position=True) for k,s in states.items()])
    old = (0,0,960,570)
    for k in states:
        policy.set_geometry(k, old)
    target = (30,40,960,570)
    def act(state, stamp, rectangle):
        if state['pid']==2:
            raise ValueError('窗口身份已变化')
        return rectangle
    with patch.object(layout,'act',act):
        moved, errors = api._batch_place(states, dict.fromkeys(states,target), False)
    assert list(moved)==['1','3'] and list(errors)==['2']
    assert policy._geometry['2']=={'identity':(2,20),'rectangle':old}
    assert policy._geometry['1']=={'identity':(1,10),'rectangle':target}
    print('PASS: retain previous lock on failure and update successful locks')


if __name__ == '__main__':
    check_policy()
    exercise(12)
    exercise(12, minimized=True)
    exercise(3, minimized=True, from_maximized=True)
    exercise(12, stuck=(1,2,3), offline=('5',))
    exercise(3, ignored=(1,))
