"""Recycle only explicitly selected scan entries. No paths accepted from the UI."""
import ctypes as C
import hashlib
import image_sharing
import os
from pathlib import Path
import re
import stat
import subprocess
import time
import uuid

_LOG = re.compile(r'log(?:_inst[0-9]+)?(?:_old_[0-9]+)?\.txt', re.I)


def _plain(s):
    return not (stat.S_ISLNK(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 0x400)


def _version(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _verify(base, path, version):
    if not path.is_relative_to(base):
        raise ValueError('文件不在角色目录内')
    for parent in (base.parent, base, *reversed(path.parents[:4])):
        s = parent.lstat()
        if not _plain(s) or not stat.S_ISDIR(s.st_mode):
            raise ValueError('角色目录已变更或包含链接')
    s = path.lstat()
    if not _plain(s) or not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or _version(s) != version:
        raise ValueError('文件已变化，请重新统计')


def _digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').digest()


class Review:
    def __init__(self, app, cfg):
        self.base = app.DATA / 'profiles'
        self.roles = {app.account_folder(self.base, r['id']):r['id']
                      for r in cfg['accounts'] + cfg.get('pending', [])}
        self.entries = {}
        self.images = {}
        self.rows = []
        self.expires = time.monotonic() + 1800

    def add(self, path, info, keeper=None, digest=None, installed=None):
        if info.st_size <= 0 or path.parents[3] not in self.roles:
            return
        patch = keeper is not None
        if not patch and not _LOG.fullmatch(path.name):
            return
        rid = self.roles[path.parents[3]]
        key = uuid.uuid4().hex
        self.entries[key] = path, _version(info), keeper, digest, installed
        self.rows.append(dict(key=key, role=rid, file=path.name, kind='patch' if patch else 'log',
                              size=info.st_size, modified=int(info.st_mtime)))

    def _image_roots(self, profile, pool, name):
        if profile not in self.roles or name not in image_sharing.NAMES:
            raise ValueError('角色或图片类型已变化')
        docs = profile/'game'/'Documents'
        source = profile/'image-originals'/name
        target = pool/name
        for parent in (self.base.parent, self.base, profile, profile/'game', docs, source.parent,
                       source, pool.parent, pool, target):
            info = parent.lstat()
            if not _plain(info) or not stat.S_ISDIR(info.st_mode):
                raise ValueError('图片缓存路径发生变化')
        if image_sharing.owned_key(docs/name, pool.parent, name) != pool.name:
            raise ValueError('角色已断开共享')
        return source, target

    def scan_images(self, game, enabled):
        pool = image_sharing.pool_path(self.base, game)
        total = 0
        for profile, rid in self.roles.items():
            for name in image_sharing.NAMES:
                if enabled.get(name) is not True:
                    continue
                try:
                    source, target = self._image_roots(profile, pool, name)
                    local = image_sharing._inventory(source, name)
                except (ValueError, OSError):
                    continue
                for rel, info in local.items():
                    try:
                        other = target/rel
                        for part in rel.parents:
                            folder = (target/part).lstat()
                            if not _plain(folder) or not stat.S_ISDIR(folder.st_mode):
                                raise ValueError('共享图片目录存在链接')
                        keep = other.lstat()
                        if (not _plain(keep) or not stat.S_ISREG(keep.st_mode) or keep.st_nlink != 1
                                or info.st_size != keep.st_size or os.path.samestat(info, keep)):
                            continue
                        data = image_sharing._read(source/rel, info)
                        if image_sharing._read(other, keep) != data:
                            continue
                    except (ValueError, OSError):
                        continue
                    key = uuid.uuid4().hex
                    self.images[key] = profile, name, rel, pool, _version(keep)
                    self.entries[key] = source/rel, _version(info), None, hashlib.sha256(data).digest(), None
                    self.rows.append(dict(key=key, role=rid, file=str(Path(name)/rel), kind='image',
                                          size=info.st_size, modified=int(info.st_mtime)))
                    total += info.st_size
        return total

    def _check_image(self, key, app, cfg, roles):
        profile, name, rel, pool, keep = self.images[key]
        options = cfg.get('image_sharing')
        if (profile not in roles or not isinstance(options, dict) or options.get(name) is not True
                or image_sharing.pool_path(self.base, app.find_game(cfg['game'])[0]) != pool):
            raise ValueError('共享配置已变更，请重新统计')
        path, version, _, digest, _ = self.entries[key]
        source, target = self._image_roots(profile, pool, name)
        if source/rel != path or rel.is_absolute() or '..' in rel.parts:
            raise ValueError('图片路径已变化')
        for parent, file, stamp in ((target, target/rel, keep), (source, path, version)):
            _verify(parent, file, stamp)
            if _digest(file) != digest:
                raise ValueError('图片内容已变化')
            _verify(parent, file, stamp)
        self._image_roots(profile, pool, name)
        return path

    def check(self, key, app, cfg, version_fn):
        if not isinstance(key, str) or key not in self.entries or time.monotonic() > self.expires:
            raise ValueError('清理列表已过期，请重新统计')
        path, info, keeper, digest, installed = self.entries[key]
        roles = {app.account_folder(self.base, r['id']) for r in cfg['accounts']+cfg.get('pending', [])}
        if key in self.images:
            return self._check_image(key, app, cfg, roles)
        folder = 'PreCloudCache' if keeper else 'log'
        for item, stamp in ([(path, info), keeper] if keeper else [(path, info)]):
            root = item.parents[3]
            if root not in roles or item.parent != root/'game'/'Documents'/folder:
                raise ValueError('角色或缓存位置已变更')
            _verify(self.base, item, stamp)
        if keeper:
            game = app.find_game(cfg['game'])[0]
            if not installed or version_fn(app, game) != installed:
                raise ValueError('游戏版本已变化，请重新统计')
            if keeper[0] == path or _digest(keeper[0]) != digest or _digest(path) != digest:
                raise ValueError('补丁副本已变化，请重新统计')
            _verify(self.base, *keeper)
        elif not _LOG.fullmatch(path.name) or info[3] / 1e9 >= time.time()-7*86400:
            raise ValueError('仅处理超过 7 天的游戏日志')
        _verify(self.base, path, info)
        return path


def locate(path):
    subprocess.Popen([str(Path(os.environ['SystemRoot'])/'explorer.exe'), '/select,', str(path)])


def recycle(path):
    # IFileOperation on a dedicated STA. Never fall back to permanent deletion.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(_recycle_sta, path).result()


def _recycle_sta(path):
    ole = C.OleDLL('ole32')
    shell = C.OleDLL('shell32')
    ptr = C.c_void_p
    def guid(value):
        return C.create_string_buffer(uuid.UUID(value).bytes_le, 16)

    def call(obj, slot, args=(), values=()):
        address = C.cast(obj, C.POINTER(C.POINTER(ptr)))[0][slot]
        hr = C.WINFUNCTYPE(C.c_long, ptr, *args)(address)(obj, *values)
        if hr < 0:
            raise OSError('系统回收操作未完成，请检查回收站及文件占用')

    operation, item = ptr(), ptr()
    ole.CoInitializeEx(None, 2)
    try:
        ole.CoCreateInstance(guid('3AD05575-8857-4850-9277-11B85BDB8E09'), None, 1,
                             guid('947AAB5F-0A5C-4C13-B4D6-4BF7836FC9F8'), C.byref(operation))
        shell.SHCreateItemFromParsingName(C.c_wchar_p(str(path)), None,
                                         guid('43826D1E-E718-42EE-BC55-A1E261C37BFE'), C.byref(item))
        # RECYCLEONDELETE | EARLYFAILURE | NOERRORUI | SILENT | NOCONNECTEDELEMENTS
        call(operation, 5, (C.c_uint,), (0x80000 | 0x100000 | 0x400 | 4 | 0x2000,))
        call(operation, 18, (ptr, ptr), (item, None))
        call(operation, 21)
        aborted = C.c_int()
        call(operation, 22, (ptr,), (C.byref(aborted),))
        if aborted.value or os.path.lexists(path):
            raise OSError('系统未完成回收，请检查回收站及文件占用')
    finally:
        for obj in (item, operation):
            if obj.value:
                call(obj, 2)
        C.WinDLL('ole32').CoUninitialize()
