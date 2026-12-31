"""Focused store/bridge checks; retain test data, never recursively delete."""
import copy
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
import mystery_shop
from desktop_api import DesktopApi

folder = Path(tempfile.mkdtemp(prefix='shop-test-', dir=ROOT / 'test-results'))
app = SimpleNamespace(process_stamp=lambda pid: 10)
store = mystery_shop.ShopStore(folder, app)
document = {'role': {'name': '测试角色', 'server_id': 10001, 'short_id': 1}, 'seconds_left': 60,
            'shops': [{'key': 'shop', 'goods': [{'name': '三星太鼓', 'remaining': 2}]}]}
store.save(document, 100)
changed = copy.deepcopy(document)
changed['shops'][0]['goods'][0]['remaining'] = 1
store.save(changed, 110)
assert len(store.load()['roles']) == 1
assert store.load()['roles']['10001:1']['shops'][0]['goods'][0]['remaining'] == 1
second = copy.deepcopy(document)
second['role']['short_id'] = 2
store.save(second)
for invalid in ({**document, 'shops': []}, {**document, 'role': {}}, {**document, 'seconds_left': None}):
    try:
        store.save(invalid)
        raise AssertionError('invalid document accepted')
    except ValueError:
        pass
assert len(mystery_shop.ShopStore(folder, app).load()['roles']) == 2
window = {'id': '1:10', 'pid': 1, 'stamp': '10', 'title': '窗口'}
with patch.object(store, 'windows', return_value=[window]), patch.object(mystery_shop.bounty_transport, 'read', side_effect=ValueError('未加载')):
    result = store.read('1:10')
    assert result['successes'] == 0 and len(result['roles']) == 2 and len(result['errors']) == 1
    try:
        store.read('1:old')
        raise AssertionError('stale target accepted')
    except ValueError:
        pass
api = DesktopApi.__new__(DesktopApi)
api._lock = threading.RLock()
api._updating = api._mail_reading = api._bounty_reading = api._shop_reading = False
api._shop_store = store
with patch.object(store, 'read', return_value=store.load()) as read:
    api._mail_reading = True
    assert api.mystery_shop('read')['ok'] is False and not read.called
    api._mail_reading = False
    assert api.mystery_shop('read', {'target': 'all'})['ok'] is True
    assert api._shop_reading is False
with patch.object(store, 'read', side_effect=ValueError('失败')):
    assert api.mystery_shop('read')['ok'] is False and api._shop_reading is False
api._shop_reading = True
try:
    api._check_update_idle()
    raise AssertionError('update allowed during shop read')
except ValueError:
    pass
print('PASS: persistence, deduplication, empty/invalid rejection, failed reads retain data, stale target rejection, mutual exclusion and lock release')
