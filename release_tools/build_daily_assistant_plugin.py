"""构建单独分发的离线助手插件，不携带账号或运行数据，不删除旧版本。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.4.45"
SKIP = {"__pycache__", ".git", "tests", "test", ".pytest_cache"}


def collect(base):
    for folder, directories, names in os.walk(base, followlinks=False):
        parent = Path(folder)
        directories[:] = [d for d in directories if d not in SKIP and not d.startswith(("pip-", "pip"))]
        for name in names:
            path = parent / name
            if path.suffix.lower() in {".pyc", ".pyo", ".log"}:
                continue
            if path.is_symlink() or path.is_junction():
                raise ValueError("插件源文件不允许链接：" + str(path))
            yield path, path.relative_to(base)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--assistant", type=Path, default=ROOT.parent / "yys-daily-assistant")
    parser.add_argument("--site-packages", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "plugin_packages")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or sys.maxsize <= 2**32:
        raise RuntimeError("请使用Python3.12 x64构建插件")
    assistant = args.assistant.resolve()
    vendor = (args.site_packages or assistant / ".venv" / "Lib" / "site-packages").resolve()
    if not vendor.is_dir():
        raise ValueError("找不到助手已验证的独立依赖目录")
    inputs = []
    for name in ("yys", "assets", "pages", "tasks"):
        inputs.extend((path, "payload/" + name + "/" + relative.as_posix()) for path, relative in collect(assistant / name))
    for name in ("tools/plugin_worker.py", "config.yaml", "defaults/daily_plan.yaml", "wgc_offset.json"):
        inputs.append((assistant / name, "payload/" + name))
    inputs.extend((path, "payload/vendor/" + relative.as_posix()) for path, relative in collect(vendor))
    if any(not p.is_file() for p, _name in inputs):
        raise ValueError("插件必要文件不完整")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    # 每次构建采用新文件名；历史包保留。
    from datetime import datetime
    name = f"daily_assistant-{VERSION}-{datetime.now():%Y%m%d-%H%M%S-%f}.zip"
    package = output / name
    hashes = {}
    with zipfile.ZipFile(package, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path, member in sorted(inputs, key=lambda item: item[1]):
            data = path.read_bytes()
            hashes[member] = hashlib.sha256(data).hexdigest()
            archive.writestr(member, data)
        manifest = {"schema_version": 1, "id": "daily_assistant", "name": "日常助手", "version": VERSION,
                    "entrypoint": "tools/plugin_worker.py", "python_requires": "3.12", "resolution": [960, 540], "files": hashes}
        archive.writestr("plugin.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    digest = hashlib.sha256()
    with package.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    catalog = {"schema_version": 1, "plugins": [{"id": "daily_assistant", "name": "日常助手", "version": VERSION,
                "description": "可选安装的图像识别与日常任务组件，独立运行，任务由你手动开始。",
                "package": name, "sha256": digest.hexdigest(), "size": package.stat().st_size}]}
    (output / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"package": str(package), "bytes": package.stat().st_size, "files": len(hashes),
                      "sha256": digest.hexdigest()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
