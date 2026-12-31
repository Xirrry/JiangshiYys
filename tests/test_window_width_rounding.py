"""Replay the three 962 -> 960 reports with a virtual clock and fake HWND."""
from _project import ROOT
from ctypes import wintypes as W
from types import SimpleNamespace
from unittest.mock import patch
import window_layout as layout


def replay(x, y, delta=-2, dx=0, dh=0, strict=False, transient=False, accepted=True):
    target = (x, y, 962, 572)
    clock = [0.]
    moves = []
    def bounds(hwnd, u):
        if not moves:
            return (W.RECT(40, 80, 520, 380),)*2
        width = 962 if transient and clock[0] >= .06 else 962 + delta
        return (W.RECT(x+dx, y, x+dx+width, y+572+dh),)*2
    def client(hwnd, ref):
        ref._obj.right, ref._obj.bottom = 958, 540
        return True
    u = SimpleNamespace(GetWindowThreadProcessId=lambda h,p:setattr(p._obj,'value',1),
                        IsIconic=lambda h:False, IsZoomed=lambda h:False,
                        SetWindowPos=lambda *args:moves.append(args) or True, GetClientRect=client)
    timer = SimpleNamespace(monotonic=lambda:clock[0], sleep=lambda dt:clock.__setitem__(0,clock[0]+dt))
    with patch.multiple(layout, api=lambda:u, window_for=lambda pid:101, visible_bounds=bounds, time=timer):
        try:
            actual = layout.act({'pid':1,'stamp':10}, lambda pid:10, rectangle=target, normal_only=strict)
        except layout.WindowTimeoutError as error:
            assert not accepted and error.stage=='placement', str(error)
        else:
            assert accepted and actual==(x,y,962 if transient else 962+delta,572)
            assert clock[0] < .16
    assert len(moves)==1


for pos in [(0,0),(0,572),(962,572)]:
    replay(*pos)
replay(0,0,delta=-1)
replay(0,0,transient=True)
for kwargs in [dict(dx=1),dict(delta=-3),dict(delta=2),dict(dh=-1),dict(strict=True)]:
    replay(0,0,accepted=False,**kwargs)
print('PASS: stable 1-2px width shortfall, exact coordinates/height, transient recovery, strict locks')
