"""Bounded startup observation using process metadata, never game memory."""
import ctypes as C
from ctypes import wintypes as W
import math

HARD_LIMIT = 120.0


def process_sample(state):
    pid, stamp = state.get('pid'), state.get('stamp')
    if type(pid) is not int or pid <= 0 or type(stamp) is not int or stamp <= 0:
        raise ValueError('启动进程身份无效')
    k = C.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    k.OpenProcess.restype = W.HANDLE
    k.GetProcessTimes.argtypes = [W.HANDLE] + [C.POINTER(W.FILETIME)] * 4
    k.GetProcessTimes.restype = W.BOOL
    k.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
    k.WaitForSingleObject.restype = W.DWORD
    k.CloseHandle.argtypes = [W.HANDLE]
    handle = k.OpenProcess(0x1000 | 0x100000, False, pid)
    if not handle:
        if C.get_last_error() == 87:
            return {'alive': False, 'cpu_seconds': None}
        raise OSError('无法查询启动进程状态')
    try:
        times = [W.FILETIME() for _ in range(4)]
        if not k.GetProcessTimes(handle, *(C.byref(t) for t in times)):
            raise C.WinError(C.get_last_error())
        ticks = lambda t: (t.dwHighDateTime << 32) | t.dwLowDateTime
        if ticks(times[0]) != stamp:
            raise ValueError('启动进程已变化，本次等待停止')
        wait = k.WaitForSingleObject(handle, 0)
        if wait == 0xffffffff:
            raise C.WinError(C.get_last_error())
        return {'alive': wait != 0, 'cpu_seconds': (ticks(times[2]) + ticks(times[3])) / 10_000_000}
    finally:
        k.CloseHandle(handle)


def interval(elapsed, progressing=False, configuring=False):
    """Fast discovery first; back off quiet waits without treating zero CPU as failure."""
    if not isinstance(elapsed, (int, float)) or not math.isfinite(elapsed) or elapsed < 0:
        raise ValueError('启动等待时间无效')
    if configuring:
        return .5
    if elapsed < 3:
        return .2
    return .5 if progressing or elapsed < 15 else 1.0


class _MemoryStatus(C.Structure):
    _fields_ = [('length', W.DWORD), ('load', W.DWORD), ('total', C.c_ulonglong),
                ('available', C.c_ulonglong), ('rest', C.c_ulonglong * 5)]


def system_load():
    """Short, on-demand system sample. Never hold the desktop lock while waiting."""
    import time
    k = C.WinDLL('kernel32', use_last_error=True)
    k.GetSystemTimes.argtypes = [C.POINTER(W.FILETIME)] * 3
    k.GlobalMemoryStatusEx.argtypes = [C.POINTER(_MemoryStatus)]

    def counters():
        times = [W.FILETIME() for _ in range(3)]
        if not k.GetSystemTimes(*(C.byref(t) for t in times)):
            raise C.WinError(C.get_last_error())
        return [(t.dwHighDateTime << 32) | t.dwLowDateTime for t in times]

    before = counters()
    time.sleep(.25)
    idle, kernel, user = [b-a for a,b in zip(before, counters())]
    mem = _MemoryStatus()
    mem.length = C.sizeof(mem)
    if not k.GlobalMemoryStatusEx(C.byref(mem)):
        raise C.WinError(C.get_last_error())
    total = kernel + user
    if total <= 0 or idle < 0 or idle > total:
        raise ValueError('系统负载采样异常，请稍后重试')
    return dict(cpu=round((total-idle)*100/total, 1), available_mb=mem.available//1048576)
