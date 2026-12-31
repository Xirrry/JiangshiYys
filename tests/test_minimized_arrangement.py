"""Minimized windows keep their original slots. No native windows or user files."""
from _project import ROOT
from types import SimpleNamespace
from unittest.mock import patch, Mock
import threading
import desktop_api as d
import window_layout as w

api = object.__new__(d.DesktopApi)
api._lock = threading.RLock()
api._updating = False
api._window_policy = None
api._policy_identities = {}
api._children = []
api._launch_status = {}
api._window_inventory = {}
api._ids = lambda ids: ids
roles = [dict(id=k,name=k,confirmed=True) for k in 'abc']
cfg = {'game':'fake','accounts':roles}
api._roles = lambda: roles
api._config = lambda: cfg
api._note = api._save = api._observe_role_activity = api._launch_preflight = lambda *args: None
states = {'a':{}, 'b':dict(pid=2,stamp=20), 'c':dict(pid=3,stamp=30)}
api._state = lambda k: states[k]
def launch(*args):
    states['a'] = dict(pid=1,stamp=10)
    return SimpleNamespace(pid=1), None
api._app = SimpleNamespace(process_stamp=lambda pid:pid*10,find_game=lambda g:(g,g),launch=launch)
screen = dict(id='screen',work=(0,0,1920,1080),primary=True)
opts = dict(width=320,height=180,columns=3,gap=0,padding=0,aspect=False)
p = dict(ids=['a'],layout_ids=list('abc'),auto=True,screen='screen',settings=opts,arrange_reused=True)
icons = {2}
moves = {}
def restore(s, stamp, **kwargs):
    if s['pid'] in icons:
        icons.remove(s['pid'])
        return True
    return False
def border(s, stamp, *, capture=None):
    assert s['pid'] not in icons
    if capture: capture([10,20,322,212])
    return (2,32)
def act(s, stamp, rectangle=None, **kwargs):
    if rectangle is not None:
        assert s['pid'] not in icons and s['pid'] not in moves
        moves[s['pid']] = tuple(rectangle)
    return rectangle

original = threading.Thread
with patch.multiple(w, screens=lambda:[screen],restore_tracked=restore,border=border,act=act), patch.object(
        d.threading,'Thread',side_effect=lambda *a, **kw: Mock() if kw.get('target')==api._title_later else original(*a,**kw)):
    assert api._start(p)[0]['pid']==1
    assert moves=={2:(322,0,322,212),3:(644,0,322,212)},moves
    for k in 'bc':
        assert api._start({**p,'ids':[k],'arrange_reused':False})[0]['existing']
    print('PASS: first member new, later minimized and running members get their own slots once')
    moves.clear()
    icons.update([1])
    with patch.object(w,'border',side_effect=lambda s,fn:(16,50) if s['pid']==1 else (2,32)):
        assert api._arrange({**p,'ids':list('abc')})==3
        assert moves[1]==(0,0,322,212) and moves[2]==(322,0,322,212)
    print('PASS: recently restored first member does not shift other slots')
    rows=[dict(id=k,stamp=str(s['stamp']),pid=s['pid']) for k,s in states.items()]
    with patch.object(w,'running_game_windows',return_value=rows),patch.object(d.role_reader,'game_pids',return_value=[]):
        moves.clear()
        icons.update([1,2,3])
        result=api.running_windows('apply',{**p,'windows':rows})
        assert result['ok'] and len(moves)==3 and moves[3]==(644,0,322,212), result
        assert result["data"]["before"]["b"]==[10,20,322,212]
        moves.clear()
        def slow(s,stamp,**kwargs):
            if s['pid']==2:raise ValueError('恢复超时')
            return False
        with patch.object(w,'restore_tracked',slow):
            result=api.running_windows('apply',{**p,'windows':rows})
            assert [x['ok'] for x in result['data']['results']]==[True,False,True]
            assert moves[3]==(644,0,322,212)
    print('PASS: all minimized measured after restore, failed restore isolated')
