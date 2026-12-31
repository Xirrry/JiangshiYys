"""Read-only profile sizes and operating system process counters."""
import ctypes as C
from ctypes import wintypes as W
import os
import hashlib
import re
import zipfile
import image_sharing
from collections import defaultdict
import stat
import threading
import time
from pathlib import Path


def linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400)


_CATEGORIES = {
    'log': 'logs', 'precloudcache': 'patches', 'local_shader_cache': 'shaders',
    'headicon': 'images', 'face_big': 'images', 'face_package': 'images',
    'announce': 'images', 'efl_share_image': 'images',
}


_VERSION = r'[0-9]{1,8}(?:\.[0-9]{1,8}){2}'
_PATCH = re.compile(rf'patch_({_VERSION})_{_VERSION}_({_VERSION})_dxt_v1\.zip', re.I)


def _installed_version(app, game):
    if game:
        try:
            docs = game / 'Documents'
            path = docs / 'clientconfig'
            if linked(docs.lstat()) or linked(path.lstat()) or path.stat().st_size > 8*1024*1024:
                return None
            value = app.game_config(path)[0].get('last_patch_version')
            if isinstance(value, str) and re.fullmatch(_VERSION, value):
                return value
        except (OSError, ValueError, AttributeError, RecursionError):
            pass
    return None


def _patch_report(groups, version, review=None):
    # Filename versions are hints only. Never install, link or remove a patch.
    def number(v):
        return tuple(map(int, v.split('.')))

    packages = {}
    matches = defaultdict(list)
    duplicate = unchecked = 0
    for (relative, length), candidates in groups.items():
        row = packages.setdefault(relative, dict(name=relative.name, count=0, size=0,
                                                  duplicate=0, variants=0, unchecked=0))
        row['count'] += len(candidates)
        row['size'] += length * len(candidates)
        before = unchecked
        seen = {}
        for path, original in candidates:
            def unchanged(s):
                return (not linked(s) and s.st_nlink == 1 and s.st_size == length
                        and s.st_mtime_ns == original.st_mtime_ns and os.path.samestat(s, original))
            try:
                if not unchanged(path.lstat()):
                    unchecked += 1
                    continue
                with path.open('rb') as stream:
                    if not unchanged(os.fstat(stream.fileno())) or not zipfile.is_zipfile(stream):
                        unchecked += 1
                        continue
                    stream.seek(0)
                    digest = hashlib.file_digest(stream, 'sha256').digest()
                if not unchanged(path.lstat()):
                    unchecked += 1
                    continue
                if digest in seen:
                    duplicate += length
                    row['duplicate'] += length
                    if review is not None and len(relative.parts) == 2:
                        matches[relative].append((path, original, seen[digest], digest))
                else:
                    seen[digest] = (path, (original.st_dev, original.st_ino, original.st_size,
                                           original.st_mtime_ns, original.st_ctime_ns))
            except OSError:
                unchecked += 1
        row['variants'] += len(seen)
        row['unchecked'] += unchecked - before
    for relative, row in packages.items():
        match = _PATCH.fullmatch(row['name'])
        row['status'] = '版本待确认'
        if match:
            start, target = match.groups()
            row.update(start=start, target=target)
            if version and number(start) < number(target):
                if number(target) <= number(version):
                    row['status'] = '目标版本不高于当前'
                elif number(start) == number(version):
                    row['status'] = '起始版本匹配'
                else:
                    row['status'] = '起始版本不符'
        if row['variants'] > 1:
            row['status'] = '同名内容不同'
        elif row['unchecked']:
            row['status'] = '校验未完成'
        elif review is not None and match and version and number(start) < number(target) < number(version):
            for path, info, keeper, digest in matches[relative]:
                review.add(path, info, keeper, digest, version)
    return duplicate, unchecked, sorted(packages.values(), key=lambda r: -r['size'])


def disk_report(app, cfg, review=None):
    base = app.DATA / 'profiles'
    if base.exists() and linked(base.lstat()):
        raise ValueError('角色目录为链接，已停止统计')
    try:
        game = app.find_game(cfg.get('game'))[0] if cfg.get('game') else None
    except (OSError, ValueError):
        game = None
    allowed = {Path(x) for x in app.SHARED} | {Path('Documents') / x for x in app.DOCUMENT_RESOURCES}
    shared, hard, rows, labels = {}, {}, [], {}
    skipped = 0
    cutoff = time.time() - 7 * 86400
    candidates = defaultdict(list)
    image_links = dict.fromkeys(image_sharing.NAMES, 0)
    pools = base.parent / 'shared-images'
    temporary = dict(count=0, size=0)
    totals = dict(logs=0, old_logs=0, patches=0, images=0, shaders=0, other=0)

    def measure(root, details=None):
        nonlocal skipped
        total = 0
        documents = root / 'game' / 'Documents'
        pending = [(root, 'other')]
        while pending:
            path, category = pending.pop()
            try:
                info = path.lstat()
                if linked(info):
                    if details is not None and path.is_junction():
                        if (path.parent == documents and path.name in image_links
                            and image_sharing.owned_key(path, pools, path.name)):
                            image_links[path.name] += 1
                            continue
                        if path.parent == root / 'image-originals' and '.link-' in path.name:
                            name = path.name.split('.link-')[0]
                            if name in image_links and image_sharing.owned_key(path, pools, name):
                                continue
                    if details is not None and game and path.is_relative_to(root / 'game'):
                        rel = path.relative_to(root / 'game')
                        if rel in allowed:
                            source = game / rel
                            if source.is_dir() and source.resolve() == path.resolve():
                                target = source.resolve()
                                labels[target] = rel.as_posix()
                                shared[target] = shared.get(target, 0) + 1
                                continue
                    skipped += 1
                elif stat.S_ISDIR(info.st_mode):
                    if details is not None and path == root / 'image-originals':
                        category = 'images'
                    if details is not None and path.parent == documents:
                        category = _CATEGORIES.get(path.name.lower(), 'other')
                    with os.scandir(path) as items:
                        pending.extend((Path(entry.path), category) for entry in items)
                elif stat.S_ISREG(info.st_mode):
                    if info.st_nlink > 1:
                        hard[(info.st_dev, info.st_ino)] = info.st_size
                    else:
                        total += info.st_size
                        if details is not None:
                            details[category] += info.st_size
                            if category == 'logs' and info.st_mtime < cutoff:
                                details['old_logs'] += info.st_size
                                if review is not None and path.parent == documents / 'log':
                                    review.add(path, info)
                            if category == 'patches' and path.suffix.lower() == '.zip':
                                candidates[path.relative_to(documents), info.st_size].append((path, info))
                            elif category == 'patches' and path.suffix.lower() == '.tmp':
                                temporary['count'] += 1
                                temporary['size'] += info.st_size
            except (OSError, RuntimeError):
                skipped += 1
        return total

    for role in cfg['accounts'] + cfg.get('pending', []):
        root = app.account_folder(base, role['id'])
        before = skipped
        details = dict.fromkeys(totals, 0)
        size = measure(root, details)
        for key in totals:
            totals[key] += details[key]
        rows.append(dict(id=role['id'], name=role.get('display_name') or role.get('nickname') or role.get('name') or '未命名',
                         server=role.get('display_server') or role.get('server') or '',
                         size=size, partial=skipped != before, **details))
    version = _installed_version(app, game)
    duplicate, unchecked, packages = _patch_report(candidates, version, review)
    redundant = 0
    if game and review and isinstance(cfg.get('image_sharing'), dict):
        redundant = review.scan_images(game, cfg['image_sharing'])
    image_bytes = measure(pools) if os.path.lexists(pools) else 0
    resources = saved = 0
    details = []
    for source, count in shared.items():
        size = measure(source)
        resources += size
        saved += size * count
        details.append(dict(name=labels[source], count=count, size=size, saved=size * count))
    return dict(rows=sorted(rows, key=lambda r: -r['size']), private=sum(r['size'] for r in rows),
                shared=resources + image_bytes + sum(hard.values()), saved=saved, skipped=skipped,
                shared_rows=sorted(details, key=lambda r: -r["size"]), hard_bytes=sum(hard.values()),
                image_links=image_links, image_bytes=image_bytes,
                totals=totals, duplicate=duplicate, unchecked=unchecked,
                patches=dict(version=version, packages=packages, temporary=temporary),
                redundant_images=redundant, potential=duplicate + totals['old_logs'] + redundant)


class Counters(C.Structure):
    _fields_ = [('cb', W.DWORD), ('faults', W.DWORD), ('peak', C.c_size_t),
                ('working', C.c_size_t), ('rest', C.c_size_t * 6)]


def read_counters(pid, stamp):
    k = C.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    k.OpenProcess.restype = W.HANDLE
    k.GetProcessTimes.argtypes = [W.HANDLE] + [C.POINTER(W.FILETIME)] * 4
    k.K32GetProcessMemoryInfo.argtypes = [W.HANDLE, C.POINTER(Counters), W.DWORD]
    k.CloseHandle.argtypes = [W.HANDLE]
    handle = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise C.WinError(C.get_last_error())
    try:
        times = [W.FILETIME() for _ in range(4)]
        if not k.GetProcessTimes(handle, *(C.byref(t) for t in times)):
            raise C.WinError(C.get_last_error())
        ticks = [(t.dwHighDateTime << 32) | t.dwLowDateTime for t in times]
        if ticks[0] != stamp or ticks[1]:
            raise ValueError('窗口进程已变化')
        mem = Counters()
        mem.cb = C.sizeof(mem)
        working = mem.working if k.K32GetProcessMemoryInfo(handle, C.byref(mem), mem.cb) else None
        return (ticks[2] + ticks[3]) / 10000000, working
    finally:
        k.CloseHandle(handle)


class Monitor:
    def __init__(self):
        self.previous = {}
        self.high_since = {}
        self.lock = threading.Lock()

    def sample(self, windows):
        with self.lock:
            current, rows, high = {}, [], {}
            for w in windows:
                pid, stamp = w['pid'], int(w['stamp'])
                key = (pid, stamp)
                cpu = memory = None
                try:
                    seconds, memory = read_counters(pid, stamp)
                    now = time.monotonic()
                    current[key] = now, seconds
                    if key in self.previous:
                        last, prior = self.previous[key]
                        if .25 <= now-last <= 8 and seconds >= prior:
                            cpu = round(min(100, (seconds-prior)*100/(now-last)/(os.cpu_count() or 1)), 1)
                except (OSError, ValueError):
                    pass
                alerts = []
                if key in current:
                    continuous = key in self.previous and now - self.previous[key][0] <= 8
                    for label, value, limit in [('CPU 偏高', cpu, 25), ('内存偏高', memory, 4*1024**3)]:
                        if value is None or value < limit:
                            continue
                        marker = key, label
                        high[marker] = self.high_since.get(marker, now) if continuous else now
                        if now - high[marker] >= 30:
                            alerts.append(label)
                rows.append(dict(alerts=alerts,id=w['id'], pid=pid, title=w.get('title') or '游戏窗口',
                                 cpu=cpu, memory=memory))
            self.high_since = high
            self.previous = current
            return rows
