"""Opt-in launcher-owned image caches. Private originals are retained for rollback."""
import hashlib
import os
from pathlib import Path
import stat
import uuid

NAMES = ('announce', 'face_big', 'headicon', 'face_package')


def _linked(s):
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, 'st_file_attributes', 0) & 0x400)


def _directory(path):
    path.mkdir(exist_ok=True)
    s = path.lstat()
    if _linked(s) or not stat.S_ISDIR(s.st_mode):
        raise ValueError('图片缓存路径不是普通目录')
    return path


def _inventory(root, name):
    result = {}
    stack = [root]
    while stack:
        parent = stack.pop()
        for f in parent.iterdir():
            s = f.lstat()
            if _linked(s):
                raise ValueError('目录包含链接')
            if stat.S_ISDIR(s.st_mode) and (
                    (name == 'face_big' and parent == root and f.name.isdecimal())
                    or (name == 'face_package' and len(f.relative_to(root).parts) <= 2 and f.name.isdecimal())
                    ):
                stack.append(f)
                continue
            if (not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_size > 16 * 1024**2
                    or f.suffix.lower() not in ('.png', '.jpg', '.jpeg')):
                raise ValueError('目录包含非预期文件')
            result[f.relative_to(root)] = s
    return result


def _read(path, expected):
    with path.open('rb') as f:
        if not os.path.samestat(os.fstat(f.fileno()), expected):
            raise ValueError('图片已变化')
        data = f.read(expected.st_size + 1)
    if len(data) != expected.st_size or not data.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff')):
        raise ValueError('图片格式异常')
    return data


def _merge(source, target, name, staging):
    local = _inventory(source, name)
    existing = _inventory(target, name)
    for rel in local.keys() & existing.keys():
        if _read(source / rel, local[rel]) != _read(target / rel, existing[rel]):
            raise ValueError('同名图片内容不同')
    for rel in local.keys() - existing.keys():
        data = _read(source / rel, local[rel])
        dest = target / rel
        parent = target
        for component in rel.parts[:-1]:
            parent = _directory(parent / component)
        temp = staging / (uuid.uuid4().hex + '.part')
        with temp.open('xb') as f:
            f.write(data)
        # Windows rename never overwrites an existing destination. Leave an
        # interrupted staging file outside the shared game directory.
        temp.rename(dest)


def pool_path(base, game):
    key = hashlib.sha256(os.path.normcase(str(game.resolve())).encode()).hexdigest()[:24]
    return base.parent / 'shared-images' / key


def owned_key(link, pools, name):
    # Inspect the junction itself, including a target that is no longer present.
    if not link.is_junction():
        return False
    target = Path(os.readlink(link).removeprefix('\\\\?\\'))
    key = target.parent.name
    if (len(key) == 24 and all(c in '0123456789abcdef' for c in key)
            and target == pools / key / name):
        return key


def _switch(profile, pool, name, enabled):
    import _winapi
    dest = profile / 'game' / 'Documents' / name
    backup = profile / 'image-originals'
    private = backup / name
    exists = os.path.lexists(dest)
    if not enabled and not os.path.lexists(backup) and not (exists and dest.is_junction()):
        return
    _directory(backup)
    target = pool / name
    if exists and _linked(dest.lstat()):
        old = owned_key(dest, pool.parent, name)
        if not old:
            raise ValueError('已有外部链接')
        if enabled and old == pool.name and target.is_dir() and not _linked(target.lstat()):
            return
        # Move only the junction entry. Never remove or move shared files.
        dest.rename(backup / (name + '.link-' + old))
        exists = False
    if not exists and os.path.lexists(private):
        _directory(private)
        private.rename(dest)
        exists = True
    if not enabled:
        return
    if exists and os.path.lexists(private):
        raise ValueError('存在待恢复的原缓存')
    _directory(target)
    parked = backup / (name + '.link-' + pool.name)
    if os.path.lexists(parked) and owned_key(parked, pool.parent, name) != pool.name:
        raise ValueError('原链接已变化')
    if exists:
        _merge(_directory(dest), target, name, backup)
        dest.rename(private)
    try:
        if os.path.lexists(parked):
            parked.rename(dest)
        else:
            _winapi.CreateJunction(str(target), str(dest))
    except OSError:
        if exists and not os.path.lexists(dest):
            private.rename(dest)
        raise


def apply(profile, game, options):
    profile = Path(profile).absolute()
    options = options if isinstance(options, dict) else {}
    if not any(options.get(n) is True for n in NAMES) and not os.path.lexists(profile / 'image-originals'):
        return {}
    for folder in (profile.parent, profile, profile / 'game', profile / 'game' / 'Documents'):
        if _linked(folder.lstat()):
            raise ValueError('图片缓存上级路径包含链接')
    pool = pool_path(profile.parent, game)
    issues = {}
    for name in NAMES:
        enabled = options.get(name) is True
        try:
            if enabled:
                _directory(pool.parent)
                _directory(pool)
            _switch(profile, pool, name, enabled)
        except (OSError, ValueError, RuntimeError) as error:
            dest = profile / 'game' / 'Documents' / name
            if dest.is_junction() and owned_key(dest, pool.parent, name):
                raise ValueError('无法切换共享图片目录，请检查文件占用后重试') from error
            issues[name] = str(error) if isinstance(error, ValueError) else '缓存目录暂不可用'
    return issues
