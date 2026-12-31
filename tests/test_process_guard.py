"""Offline regression: one blocked role must not lock the launch queue."""
from _project import ROOT
import os
import ctypes
from unittest.mock import Mock, patch
import test_desktop_api as fixture
api=fixture.api
stamp=api._app.process_stamp
assert stamp(os.getpid())>0
k=Mock()
k.OpenProcess.side_effect=[None,123]
def times(handle,created,*args):
    created._obj.dwLowDateTime=42
    return True
def active(handle,code):
    code._obj.value=259
    return True
k.GetProcessTimes.side_effect=times
k.GetExitCodeProcess.side_effect=active
with patch.object(ctypes,'WinDLL',return_value=k),patch.object(ctypes,'get_last_error',return_value=5):
    assert stamp(100)==42
    k.CloseHandle.assert_called_once_with(123)
    k.OpenProcess.side_effect=[None,None]
    try:stamp(100)
    except OSError as e:assert '100' in str(e)
    else:raise AssertionError('unsafe permission bypass')
with patch.object(api,'_state',return_value={'pid':100,'stamp':42}),patch.object(api._app,'process_stamp',side_effect=PermissionError('blocked')):
    with patch('role_reader._process_snapshot',return_value='onmyoji.exe'):
        assert 'blocked' in api.launch_probe('a','load')['data']['process_error']
live,dead,unknown=Mock(),Mock(),Mock()
live.poll.return_value=None
dead.poll.return_value=0
unknown.poll.side_effect=OSError()
api._children=[live,dead,unknown]
api._regular_children=[dead]
api._reap_children()
assert api._children==[live,unknown] and not api._regular_children
print('PASS: process query fallback, fail closed, per-role errors and child handle retention')

from pathlib import Path
import sys, subprocess, desktop_api, role_reader
from contextlib import ExitStack

# Test borrowed handle against a benign subprocess, without opening the PID.
with subprocess.Popen([sys.executable,'-B','-c','import sys;sys.stdin.read()'],stdin=subprocess.PIPE) as child:
    try:
        assert stamp(child.pid,child_handle=child._handle)==stamp(child.pid)
        assert child.poll() is None
    finally:
        child.stdin.close()
        child.wait(timeout=8)
assert role_reader.confirmed_other_process(os.getpid())
app=api._app
game=fixture.root/'fixture-game'
folder=app.account_folder(app.DATA/'profiles','a')
folder.mkdir(parents=True,exist_ok=True)
statefile=folder/'running.json'
old={'pid':123,'stamp':222}
def query(pid,*,child_handle=None):
    if pid==123:raise PermissionError('access denied')
    if pid==321:
        if child_handle is not None:assert child_handle==789
        return 444
    return None
with ExitStack() as stack:
    def mock(obj,name,**kw):return stack.enter_context(patch.object(obj,name,**kw))
    mock(app,'process_stamp',side_effect=query)
    mock(app,'find_game',return_value=(game,game/'onmyoji.exe'))
    mock(api,'_layout',return_value=None)
    mock(app,'prepare',return_value=(folder,folder,{}))
    mock(desktop_api.threading,'Thread')
    spawn=mock(subprocess,'Popen',return_value=Mock(pid=321,_handle=789))
    entry=mock(role_reader,'_process_snapshot')
    for action,args in [('single_start',{'id':'a'}),('start_member',{'id':'a','ids':['a']}),('start',{'ids':['a'],'layout_ids':['a','b']})]:
        app.write_json(statefile,old)
        spawn.reset_mock()
        for name in ('onmyoji.exe','onmyoji_future.exe','client.exe','aclient.exe',None,''):
            entry.return_value=name
            res=api.command(action,args)
            message=res['data'][0]['error'] if action=='start' else res['error']
            assert '启动前核验旧游戏进程失败' in message,res
            spawn.assert_not_called()
            assert app.read_json(statefile,{})==old
        entry.return_value='unrelated.exe'
        res=api.command(action,args)
        assert res['ok'],res
        spawn.assert_called_once()
        assert app.read_json(statefile,{})=={'pid':321,'stamp':444}
print('PASS: real borrowed handle, old PID collision and inaccessible game across all three startup paths')
