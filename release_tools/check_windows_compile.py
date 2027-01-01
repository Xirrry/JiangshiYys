"""Compile Windows components in a fresh scratch directory. No release or upload."""
from pathlib import Path
import os
import struct
import subprocess
import sys
import tempfile

from build_binary_release import compile_native
from compile_core import compile_core


def check_image(path, *, dll):
    with path.open('rb') as stream:
        if stream.read(2) != b'MZ':
            raise ValueError(f'Missing DOS header: {path.name}')
        stream.seek(60)
        stream.seek(int.from_bytes(stream.read(4), 'little'))
        signature, machine, flags, magic = struct.unpack('<4sH16xHH', stream.read(26))
    if (signature != b'PE\0\0' or machine != 0x8664 or magic != 0x20B
            or not flags & 2 or bool(flags & 0x2000) != dll):
        raise ValueError(f'Expected an x64 PE image of the correct type: {path.name}')
    print(f'Validated x64 {path.name} ({path.stat().st_size} bytes)', flush=True)


def check_import(binary):
    # Only the directory containing the PYD is added. The generated Python
    # sources are one level up and must not mask a failed extension import.
    probe = """
from pathlib import Path
import sys
binary = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(binary.parent))
# Nuitka creates a virtual __init__.py path after import. Check the
# extension loader and its actual origin before importing the package.
from importlib.machinery import ExtensionFileLoader
from importlib.util import find_spec
spec = find_spec('yys_core')
if not spec or not isinstance(spec.loader, ExtensionFileLoader) or not Path(spec.origin).samefile(binary):
    raise RuntimeError('Core did not resolve to the expected extension')
import yys_core
if not callable(yys_core.main):
    raise RuntimeError('Unexpected core module or missing entry point')
from yys_core.window_layout import rectangles
if rectangles(['a'], (0, 0, 1920, 1080), width=640, height=360,
              columns=1, padding=0)['a'] != (0, 0, 640, 360):
    raise RuntimeError('Compiled geometry check failed')
print('Compiled core loaded; geometry check passed')
"""
    subprocess.run([sys.executable, '-I', '-B', '-c', probe, str(binary)],
                   cwd=binary.parent, check=True, timeout=60)


def main():
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 12) or sys.maxsize <= 2**32:
        raise RuntimeError('Expected Windows x64 and CPython 3.12 x64')
    work = Path(tempfile.mkdtemp(prefix='yys-compile-', dir=os.environ.get('RUNNER_TEMP')))
    try:
        compile_native(work, work)
    except RuntimeError:
        for log in work.glob('*.log'):
            print(log.read_text(encoding='utf-8', errors='replace')[-4000:])
        raise
    for name in ('僵尸痒痒鼠.exe', 'ApplyUpdate.exe'):
        check_image(work / name, dll=False)
    result = compile_core(work / 'core', isolated=True)
    binary = Path(result['binary'])
    check_image(binary, dll=True)
    check_import(binary)
    print(f"Checked {result['modules']} core modules and both EXEs.")


if __name__ == '__main__':
    main()
