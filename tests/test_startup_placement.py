"""Run the startup loop against a simulated window, never a live desktop."""
from _project import ROOT
import threading
from ctypes import wintypes as W
from types import SimpleNamespace
from unittest.mock import patch
import desktop_api as desktop
import window_layout as layout


def exercise(mode):
    api = object.__new__(desktop.DesktopApi)
    api._lock = threading.RLock()
    api._app = SimpleNamespace(process_stamp=lambda pid: 10)
    api._window_policy = None
    api._policy_identities = {}
    api._launch_status = {'a': {'phase':'starting','request_id':'req'}}
    api._state = lambda key: {'pid':1, 'stamp':10}
    api._roles = lambda: [{'id':'a','name':'A','confirmed':True}]
    api._layout = lambda opts: (['a'], {'a':(100,20,640,360)}, None, None)
    api._activate_device = api._bind_plan_policy = api._update_window_policy = lambda *a: None
    notes = []
    api._note = notes.append
    moves, titles, reads = [], [], []
    lookups = []
    def find(pid):
        lookups.append(pid)
        if mode=='waiting' and len(lookups)==1:
            return None
        return 101
    def move(hwnd, after, x, y, w, h, flags):
        moves.append((x,y,w,h))
        return True
    def bounds(hwnd, u):
        x = 0
        if moves:
            reads.append(1)
            x = 100
            if len(moves)==1 and mode=='drag' and len(reads)>1:
                x = 400
            if len(moves)==1 and mode=='ignored':
                x = 0
        return (W.RECT(x,20,x+640,380),)*2
    def client(hwnd, rect):
        rect._obj.right,rect._obj.bottom = 640,360
        return True
    def title(*args):
        titles.append(1)
        if mode=='title' and len(titles)==1:
            raise OSError('标题暂不可用')
    def stack(*args):
        if mode=='stack' and len(moves)==1:
            raise OSError('层叠暂不可用')
    u = SimpleNamespace(GetWindowThreadProcessId=lambda h,p:setattr(p._obj,'value',1),
                        IsIconic=lambda h:False, IsZoomed=lambda h:False,
                        SetWindowPos=move, GetClientRect=client)
    with patch.multiple(layout, api=lambda:u, window_for=find, _set_title=title,
                        visible_bounds=bounds, raise_tracked=stack), patch.object(
            desktop.launch_wait,'process_sample',return_value={'alive':True}), patch.object(
            desktop.launch_wait,'interval',return_value=.005), patch.object(desktop.launch_wait,'HARD_LIMIT',3):
        api._title_later('a',{'ids':['a'],'request_id':'req','auto':True,
                              'settings':{'mode':'错落排列'}})
    print(mode, len(moves), api._launch_status['a']['phase'])
    assert moves == [(100,20,640,360)]
    assert api._launch_status['a']['phase']=='ready'
    assert len(titles)==(2 if mode=='title' else 1)
    if mode in ('drag','ignored','stack'):
        assert any('自动排列' in note for note in notes)


if __name__=='__main__':
    for mode in ('drag','ignored','stack','title','waiting','normal'):
        exercise(mode)
