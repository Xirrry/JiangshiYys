"""Local launcher configuration validation, backups and explicit recovery.

Reading status never writes or restores anything. Broken configurations remain
on disk, and mutations stay blocked until a user chooses a verified backup.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import stat
import threading
import time
import uuid


MAX_CONFIG_BYTES = 16 * 1024 * 1024
MAX_BACKUPS = 100


class ConfigError(ValueError):
    pass


def validate(value, *, default=False):
    if not isinstance(value, dict):
        raise ConfigError('配置内容必须是对象')
    result = copy.deepcopy(value)
    if default:
        result.setdefault('accounts', [])
    if 'accounts' not in result:
        raise ConfigError('配置缺少角色列表')
    result.setdefault('pending', [])
    seen = set()
    for key in ('accounts', 'pending'):
        if not isinstance(result[key], list):
            raise ConfigError('角色列表格式无效')
        for role in result[key]:
            if not isinstance(role, dict):
                raise ConfigError('角色条目格式无效')
            identity = role.get('id')
            if not isinstance(identity, str) or not identity or len(identity) > 256 or any(ord(c) < 32 for c in identity):
                raise ConfigError('角色编号格式无效')
            if identity in seen:
                raise ConfigError('配置中存在重复角色编号')
            seen.add(identity)
    for key in ('layout_plans', 'window_profiles', 'ui_preferences', 'unified_layout'):
        if key in result and not isinstance(result[key], dict):
            raise ConfigError('配置中的方案或界面设置格式无效')
    for key in ('groups', 'plan_order'):
        if key in result and (not isinstance(result[key], list) or any(not isinstance(x, str) for x in result[key])):
            raise ConfigError('配置中的分组或顺序格式无效')
    for name, plan in result.get('layout_plans', {}).items():
        if not isinstance(name, str) or not isinstance(plan, dict):
            raise ConfigError('方案条目格式无效')
        for key in ('settings', 'windows'):
            if key in plan and not isinstance(plan[key], dict):
                raise ConfigError('方案窗口设置格式无效')
        if 'roles' in plan and (not isinstance(plan['roles'], list) or any(not isinstance(x, str) for x in plan['roles'])):
            raise ConfigError('方案角色列表格式无效')
    return result


def _version(info):
    # Windows path stat and descriptor stat can report different creation-time
    # fields after rename. File identity, size, last-write time and the content
    # digest are the stable comparison, not those mismatched ctime variants.
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


def _no_links(path):
    # Do not silently resolve a linked directory into a different user-data tree.
    for item in (path, *path.parents):
        if item.is_symlink() or item.is_junction():
            raise ConfigError('配置路径包含链接，已停止操作')


def _regular(path):
    _no_links(path)
    info = path.stat(follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ConfigError('配置文件不是独立普通文件，已停止操作')
    return info


def _read(path):
    before = _regular(path)
    if before.st_size > MAX_CONFIG_BYTES:
        raise ConfigError('配置文件超过 16 MiB，已停止读取')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOINHERIT', 0) | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if _version(before) != _version(opened) or opened.st_nlink != 1:
            raise ConfigError('配置文件已变化，请刷新后重试')
        raw = stream.read(MAX_CONFIG_BYTES + 1)
        after = os.fstat(stream.fileno())
    final = _regular(path)
    if len(raw) > MAX_CONFIG_BYTES or _version(before) != _version(after) or _version(after) != _version(final):
        raise ConfigError('配置文件已变化，请刷新后重试')
    digest = hashlib.sha256(raw).hexdigest()
    revision = hashlib.sha256((digest + ':' + ':'.join(map(str, _version(final)))).encode('ascii')).hexdigest()
    return raw, revision, final


def _object_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ConfigError('配置包含重复字段')
        value[key] = item
    return value


def _decode(raw):
    try:
        value = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_object_pairs,
                           parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except (ValueError, UnicodeError, RecursionError) as error:
        raise ConfigError('配置不是可用的 UTF-8 JSON 文件') from error
    return validate(value)


def _encode(value):
    result = validate(value)
    try:
        raw = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False).encode('utf-8')
    except (TypeError, ValueError, UnicodeError, RecursionError) as error:
        raise ConfigError('配置包含无法保存的数据') from error
    if len(raw) > MAX_CONFIG_BYTES:
        raise ConfigError('配置文件超过 16 MiB，未保存')
    return raw


class Store:
    def __init__(self, config_path):
        self.path = Path(config_path).absolute()
        self.directory = self.path.parent
        self.last_good = self.path.with_name(self.path.stem + '.last-good.json')
        self._default = {'accounts': [], 'pending': []}
        self._lock = threading.RLock()
        self._blocked = False
        self._backup_cache = {}
        self._choices = {}

    def _inspect(self):
        try:
            raw, revision, info = _read(self.path)
        except FileNotFoundError:
            return {'raw': None, 'revision': 'missing', 'config': None,
                    'message': '主配置文件缺失', 'can_restore': True, 'exists': False}
        except (OSError, ValueError) as error:
            detail = error.strerror or '文件读取失败' if isinstance(error, OSError) else str(error)
            return {'raw': None, 'revision': 'unavailable', 'config': None,
                    'message': '主配置无法安全读取：' + detail, 'can_restore': False, 'exists': True}
        try:
            cfg = _decode(raw)
        except (ValueError, RecursionError) as error:
            return {'raw': raw, 'revision': revision, 'config': None,
                    'message': '主配置损坏：' + str(error), 'can_restore': True, 'exists': True}
        return {'raw': raw, 'revision': revision, 'config': cfg,
                'message': '', 'can_restore': False, 'exists': True}

    def _candidate_paths(self):
        _no_links(self.directory)
        if not self.directory.exists():
            return []
        prefix = self.path.stem
        choices = []
        for path in self.directory.iterdir():
            name = path.name
            allowed = (name == self.last_good.name
                       or name.startswith(prefix + '.before-vue-') and name.endswith('.json')
                       or name.startswith(prefix + '.before-') and name.endswith('.json')
                       or name == self.path.name + '.bak')
            if not allowed:
                continue
            try:
                info = _regular(path)
            except (OSError, ValueError):
                continue
            choices.append((info.st_mtime_ns, path, info))
        return sorted(choices, key=lambda x: (x[0], x[1].name), reverse=True)

    def _backups(self):
        rows, choices = [], {}
        for _, path, info in self._candidate_paths():
            version = _version(info)
            cached = self._backup_cache.get(path.name)
            if cached and cached['version'] == version:
                entry = cached['entry']
            else:
                try:
                    raw, revision, actual = _read(path)
                    config = _decode(raw)
                    identity = hashlib.sha256((path.name + ':' + revision).encode('utf-8')).hexdigest()
                    entry = {'id': identity, 'label': path.name, 'time': int(actual.st_mtime),
                             'accounts': len(config['accounts']) + len(config.get('pending', [])),
                             'plans': len(config.get('layout_plans', {})), 'bytes': len(raw),
                             '_path': path, '_revision': revision}
                except (OSError, ValueError, RecursionError):
                    entry = None
                self._backup_cache[path.name] = {'version': version, 'entry': entry}
            if entry:
                choices[entry['id']] = entry
                rows.append({k: v for k, v in entry.items() if not k.startswith('_')})
            if len(rows) >= MAX_BACKUPS:
                break
        self._choices = choices
        return rows

    def _needed(self, observed):
        if observed['config'] is not None:
            return False
        if observed['exists']:
            return True
        # A genuinely new installation is different from a deleted configuration.
        return bool(self._candidate_paths())

    def load(self, default):
        with self._lock:
            self._default = validate(default, default=True)
            observed = self._inspect()
            self._blocked = self._needed(observed)
            if observed['config'] is not None:
                return copy.deepcopy(observed['config'])
            return copy.deepcopy(self._default)

    def status(self, *, include_backups=True):
        with self._lock:
            observed = self._inspect()
            needed = self._needed(observed)
            self._blocked = self._blocked or needed
            result = {'needed': needed, 'message': observed['message'] if needed else '',
                      'revision': observed['revision'], 'can_restore': needed and observed['can_restore'],
                      'backups': self._backups() if include_backups else [],
                      'backups_loaded': bool(include_backups)}
            return result

    def _prepare_directory(self):
        _no_links(self.directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        _no_links(self.directory)

    def _assert_revision(self, expected):
        observed = self._inspect()
        if observed['revision'] != expected:
            raise ConfigError('配置文件已变化，请刷新后重新选择备份')
        return observed

    def _atomic_write(self, path, raw, *, check=None):
        self._prepare_directory()
        _no_links(path)
        if os.path.lexists(path):
            _regular(path)
        temporary = path.with_name('.' + path.name + '.write-' + uuid.uuid4().hex + '.tmp')
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOINHERIT', 0)
        fd = os.open(temporary, flags, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        _no_links(path)
        if os.path.lexists(path):
            _regular(path)
        if check:
            check()
        # Failed writes retain the uniquely named temporary file for inspection.
        os.replace(temporary, path)

    def save(self, value):
        raw = _encode(value)
        with self._lock:
            observed = self._inspect()
            if self._blocked or self._needed(observed):
                self._blocked = True
                raise ConfigError('主配置需要恢复，已阻止保存，避免覆盖原文件')
            expected = observed['revision']
            backup = observed['raw'] if observed['config'] is not None else raw
            self._atomic_write(self.last_good, backup)
            self._atomic_write(self.path, raw, check=lambda: self._assert_revision(expected))
            self._blocked = False

    def restore(self, backup_id, revision):
        if not isinstance(backup_id, str) or not isinstance(revision, str):
            raise ConfigError('请先刷新并选择可用备份')
        with self._lock:
            observed = self._inspect()
            if not self._needed(observed):
                raise ConfigError('当前配置可用，无需恢复')
            if observed['revision'] != revision:
                raise ConfigError('配置文件已变化，请刷新后重新选择备份')
            if not observed['can_restore']:
                raise ConfigError('主配置无法安全保留，请先检查配置文件位置和权限')
            selected = self._choices.get(backup_id)
            if selected is None:
                raise ConfigError('备份列表已变化，请刷新后重新选择')
            source = selected['_path']
            raw, actual_revision, _ = _read(source)
            if actual_revision != selected['_revision']:
                raise ConfigError('所选备份已变化，请刷新后重试')
            _decode(raw)
            self._assert_revision(revision)
            preserved = None
            if observed['raw'] is not None:
                preserved = self.path.with_name(self.path.stem + '.corrupt-' + str(time.time_ns()) + '-' + uuid.uuid4().hex + '.json')
                # Unique exclusive creation; never overwrite an older damaged copy.
                self._prepare_directory()
                fd = os.open(preserved, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(observed['raw'])
                    stream.flush()
                    os.fsync(stream.fileno())
            def still_selected():
                self._assert_revision(revision)
                _, current_revision, _ = _read(source)
                if current_revision != actual_revision:
                    raise ConfigError('所选备份已变化，请刷新后重试')
            self._atomic_write(self.path, raw, check=still_selected)
            self._blocked = False
            self._backup_cache.clear()
            self._choices.clear()
            return {'restored': True, 'preserved': preserved.name if preserved else None}
