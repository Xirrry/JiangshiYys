"""Owned Python fixtures only: real Windows job and native routing, no driver/network."""
import _winapi
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import subprocess
import sys
import time
import uuid
from trial_job import OwnedJob
from game_tcp_trial import kernel, stamp, alive, load_core

HERE=Path(__file__).resolve().parent
out=HERE/'test-results'/uuid.uuid4().hex
out.mkdir(parents=True)
child_pid_file=out/'child.json'
script=out/'owned_parent.py'
script.write_text("import subprocess,sys,time,json\nfrom pathlib import Path\np=subprocess.Popen([sys.executable,'-c','import time;time.sleep(120)'])\nPath(sys.argv[1]).write_text(json.dumps({'pid':p.pid}))\ntime.sleep(120)\n",encoding='utf-8')
k=kernel(); core,_=load_core()
job=OwnedJob('Local\\YysFixture-'+uuid.uuid4().hex,create=True)
hp=ht=child_handle=None
try:
    args=[sys.executable,str(script),str(child_pid_file)]
    hp,ht,pid,_=_winapi.CreateProcess(sys.executable,subprocess.list2cmdline(args),None,None,False,4,None,str(HERE),subprocess.STARTUPINFO())
    job.assign(W.HANDLE(hp))
    config=core.ProxyBridge_AddProxyConfig(1,b'127.0.0.1',1080,b'',b'',False)
    assert core.Yys_SetPidRoute(pid,stamp(k,W.HANDLE(hp)),config)
    assert core.Yys_SetJobRoute(job.handle,pid,config)
    assert not core.Yys_SetJobRoute(job.handle,__import__('os').getpid(),config)
    assert k.ResumeThread(W.HANDLE(ht))!=0xffffffff
    deadline=time.monotonic()+10
    while not child_pid_file.exists() and time.monotonic()<deadline:time.sleep(.05)
    child_pid=json.loads(child_pid_file.read_text())['pid']
    child_handle=k.OpenProcess(0x100000|0x1000,False,child_pid)
    assert child_handle and job.contains(child_handle)
    assert job.count()==2
    assert core.Yys_IsJobMember(child_pid)
    core.Yys_MatchPidRoute.argtypes=[W.DWORD,W.BOOL,W.BOOL,C.POINTER(W.UINT)]
    core.Yys_MatchPidRoute.restype=C.c_int
    target=W.UINT()
    assert core.Yys_MatchPidRoute(child_pid,False,False,C.byref(target))==0 and target.value==config
    assert core.Yys_MatchPidRoute(child_pid,True,False,C.byref(target))==2
    assert core.Yys_MatchPidRoute(child_pid,False,True,C.byref(target))==2
    assert core.Yys_MatchPidRoute(__import__('os').getpid(),False,False,C.byref(target))==-1
    # Native duplicate retains ownership when the controller's handle closes.
    job.close()
    assert alive(k,W.HANDLE(hp)) and alive(k,child_handle)
    # Releasing the final native job handle must kill only the owned family.
    core.Yys_ClearJobRoute()
    assert k.WaitForSingleObject(W.HANDLE(hp),5000)==0
    assert k.WaitForSingleObject(child_handle,5000)==0
    core.Yys_RemovePidRoute(pid)
    print('PASS: suspended assignment; child inherits private job; child TCP selects exact proxy; UDP/IPv6 block; unrelated same-executable PID unmanaged; final-handle close stops owned parent and child. No network or driver.')
finally:
    if job.handle:
        job.stop_and_wait({},lambda:None);job.close()
    core.Yys_ClearJobRoute()
    if hp and alive(k,W.HANDLE(hp)):
        k.TerminateProcess(W.HANDLE(hp),1);k.WaitForSingleObject(W.HANDLE(hp),5000)
    if child_handle:k.CloseHandle(child_handle)
    if ht:_winapi.CloseHandle(ht)
    if hp:_winapi.CloseHandle(hp)
