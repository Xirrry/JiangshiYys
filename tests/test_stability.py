"""Offline source checks. No package generation or live WebView required."""
from _project import ROOT
import ast
import json
from pathlib import Path
import runpy
from unittest.mock import Mock, patch
from threading import RLock
from types import SimpleNamespace

from detached_windows import DetachedWindows



def manifest(script, key):
    tree = ast.parse((ROOT / 'release_tools' / script).read_text(encoding='utf-8'))
    return set(ast.literal_eval(next(node.value for node in tree.body
                                    if isinstance(node, ast.Assign) and node.targets[0].id == key)))


source = manifest('build_release.py', 'APP_FILES')
core = manifest('compile_core.py', 'FILES')
assert not {name for name in core - source if not name.startswith('proxy-engine-experiment/')}
modules = {p.relative_to(ROOT).as_posix() for p in (ROOT / 'src').glob('*.py')}
assert modules and modules <= source and modules <= core
assert all((ROOT / name).is_file() and not Path(name).name.startswith('test_') for name in source)
assert all((ROOT / name).is_file() for name in core)
dist = ROOT / 'frontend/dist'
graph = json.loads((dist / '.vite/manifest.json').read_text(encoding='utf-8'))
assets = {asset for row in graph.values()
          for asset in [row['file'], *row.get('css', []), *row.get('assets', [])]}
assert all(asset.startswith('assets/') and '..' not in Path(asset).parts
           and (dist / asset).is_file() for asset in assets)
assert (ROOT / 'frontend/src/user_manual.html').read_text(encoding='utf-8') in (ROOT / 'manual/用户使用手册.html').read_text(encoding='utf-8')

release = runpy.run_path(str(ROOT / 'app.pyw'))['_release_resources']
broken, healthy = Mock(), Mock()
broken._destroy.side_effect = RuntimeError('fixture')
host = SimpleNamespace(lock=RLock(), tabs={'a': broken, 'b': healthy})
with patch('logging.exception') as report:
    DetachedWindows.shutdown(host)
    assert host.stopping
    healthy._destroy.assert_called_once()
    release(broken._destroy, healthy.close)
    healthy.close.assert_called_once()
    assert report.call_count == 2
import window_policy as policy
assert policy._blocked_hit(2, True, False)
assert not policy._blocked_hit(2, False, True)
for hit in range(10, 18):
    assert policy._blocked_hit(hit, False, True)
    assert policy._blocked_hit(hit, True, False) == (hit not in (11, 15, 17))
for hit in (1, 8, 9, 20):
    assert not policy._blocked_hit(hit, True, True)

backend = Mock()
state = {'pid': 123, 'stamp': 456}
controller = policy.Controller(lambda pid: 456, backend=backend, start=False)
row = dict(id='a', state=state, lock_size=True, lock_position=True, background_saving=True)
backend.priority.return_value = 32
backend.foreground_pid.return_value = 555
backend.change_priority.return_value = True
controller.update([row])
anchor = (5, 10, 960, 570)
backend.normal_rect.return_value = anchor
controller.tick()
backend.change_priority.assert_called_once_with(state, 32, policy.BELOW_NORMAL)
backend.priority.return_value = policy.BELOW_NORMAL
backend.normal_rect.return_value = None
controller.tick()
backend.place.assert_not_called()
backend.normal_rect.return_value = (50, 20, 800, 500)
controller.tick()
assert tuple(backend.place.call_args.args[1]) == anchor
assert not controller.set_geometry('a', anchor, dict(pid=123, stamp=789))
assert controller.set_geometry('a', backend.normal_rect.return_value, state)
controller.tick()
backend.place.assert_called_once()
assert controller.close()
backend.change_priority.assert_called_with(state, policy.BELOW_NORMAL, 32)
print('PASS: simulated policy, source inventory, manual equality, shutdown failure isolation, assets:', len(assets))
