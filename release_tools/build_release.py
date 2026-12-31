"""Allowlist-only portable release. Never deletes or cleans an existing directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
VERSION=json.loads((ROOT/'brand.json').read_text(encoding='utf-8'))['version']
APP_FILES=['app.pyw','launcher.pyw','src/desktop_api.py','desktop_runtime.py','plugin_manager.py','src/cache_import.py','src/close_guard.py','src/detached_windows.py',
           'src/single_instance.py','src/device_identity.py','src/app_updates.py','src/launch_wait.py','src/window_policy.py','src/config_recovery.py','src/launcher_tray.py','src/usage_metrics.py','src/image_sharing.py','src/disk_cleanup.py',
           'src/weekly_shops.py','src/blue_tickets.py','src/mail_reader.py','src/role_plans.py','src/assistant_runtime.py','src/task_checklist.py','src/shop_checklist.py',
           'src/game_preferences.py','src/game_discovery.py','src/profile_cleanup.py','src/laoyu_controller.py','src/laoyu_support.py','src/launcher_workspace.py',
           'src/pinganzhi_sync.py','src/proxy_dns.py','src/proxy_support.py','src/role_reader.py','src/server_merges.py','servers.json','server-merges.json','manual/官方合区关系说明.md','src/window_layout.py','src/window_groups.py','src/mystery_shop.py','src/bounty_tasks.py','src/bounty_transport.py',
           'brand.json','manual/用户使用手册.md','manual/用户使用手册.html','manual/运行环境说明.md','manual/发布说明.md','manual/第三方组件说明.md']
SKIP_DIRS={'__pycache__','test','tests','site-packages','idlelib','ensurepip','venv','node_modules','.git'}

def copy_file(src,dst):
    if src.is_symlink() or src.is_junction() or not src.is_file():raise RuntimeError(f'Unsafe/missing source: {src}')
    dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)

def copy_tree(src,dst,*,metadata=False):
    for folder,dirs,files in os.walk(src,followlinks=False):
        base=Path(folder)
        dirs[:]=[d for d in dirs if d not in SKIP_DIRS and not (base/d).is_symlink() and not (base/d).is_junction()]
        for name in files:
            if (base/name).is_symlink() or name.lower() in {'.env', '.ds_store', 'thumbs.db', 'desktop.ini'}:
                continue
            path=base/name;rel=path.relative_to(src)
            if path.suffix.lower() in {'.pyc','.pyo','.log','.tmp','.bak','.old','.dmp'}:continue
            if metadata and any(p.endswith('.dist-info') for p in rel.parts):
                if name not in {'METADATA','WHEEL','top_level.txt'} and 'licenses' not in rel.parts:continue
            copy_file(path,dst/rel)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--third-party',type=Path,required=True);args=parser.parse_args()
    batch=ROOT/'releases'/('v'+VERSION+'-'+time.strftime('%Y%m%d-%H%M%S'))
    batch.mkdir(parents=True,exist_ok=False)
    package=batch/('JiangshiYys-'+VERSION+'-win-x64');package.mkdir()
    for name in APP_FILES:
        destination = Path(name).name if name.startswith('manual/') else name
        copy_file(ROOT/name, package/destination)
    # 主程序只带可选组件清单，助手ZIP独立分发，由用户选择安装。
    copy_file(ROOT/'plugin_packages/catalog.json',package/'plugin_packages/catalog.json')
    copy_file(ROOT/'manual/插件说明.md',package/'插件说明.md')
    for name in ('shop-reader/shop_agent.dll','mail-reader/mail_agent.dll','bounty-reader/bounty_agent.dll',
                 'checklist-reader/checklist_agent.dll','IdentityView.dll','MinHook-LICENSE.txt'):
        copy_file(ROOT/'hardware'/name,package/'hardware'/name)
    # Only assets referenced by the current index, never stale hashed bundles.
    entry=ROOT/'frontend/dist/index.html';copy_file(entry,package/'frontend/dist/index.html')
    manifest=json.loads((entry.parent/'.vite/manifest.json').read_text(encoding='utf-8'))
    assets=set()
    for row in manifest.values():
        assets.add(row['file']);assets.update(row.get('css',[]));assets.update(row.get('assets',[]))
    for asset in assets:
        if not asset.startswith('assets/') or '..' in Path(asset).parts:raise RuntimeError('Invalid frontend asset')
        copy_file(entry.parent/asset,package/'frontend/dist'/asset)
    copy_tree(ROOT/'assets',package/'assets')
    copy_file(ROOT/'release_tools/native-build/僵尸痒痒鼠.exe',package/'僵尸痒痒鼠.exe')
    copy_tree(ROOT/'vendor',package/'vendor',metadata=True)
    runtime=package/'runtime';python_root=Path(sys.base_prefix)
    if sys.version_info[:2]!=(3,12) or sys.maxsize<2**32:raise RuntimeError('Build requires CPython 3.12 x64')
    for name in ['python.exe','pythonw.exe','python3.dll','python312.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt']:
        copy_file(python_root/name,runtime/name)
    for name in ['Lib','DLLs','tcl']:copy_tree(python_root/name,runtime/name)
    # Isolated search path: no developer Python, user site-packages, or PYTHONPATH.
    (runtime/'python312._pth').write_text('.\nDLLs\nLib\n../src\n..\n../vendor\n',encoding='utf-8')
    from desktop_runtime import CLR_CONFIG
    for name in ('python.exe.config','pythonw.exe.config'):
        (runtime/name).write_text(CLR_CONFIG,encoding='utf-8')
    engine=package/'proxy-engine-experiment'
    for name in ['game_tcp_trial.py','trial_job.py','dns_bridge.py','ProxyBridge-LICENSE.txt','source-manifest.json']:
        copy_file(ROOT/'proxy-engine-experiment'/name,engine/name)
    for name in ['YysProxyCore.dll','WinDivert.dll','WinDivert64.sys']:
        copy_file(ROOT/'proxy-engine-experiment/bin'/name,engine/'bin'/name)
    copy_tree(ROOT/'proxy-engine-experiment/src',engine/'src')
    copy_tree(ROOT/'proxy-engine-experiment/windivert/include',engine/'windivert/include')
    copy_file(ROOT/'proxy-engine-experiment/windivert/x64/WinDivert.lib',engine/'windivert/x64/WinDivert.lib')
    copy_file(ROOT/'proxy-engine-experiment/windivert/LICENSE',engine/'windivert/LICENSE')
    # Portable rebuild script: run from an x64 Visual Studio developer command prompt.
    sources=' '.join('"%~dp0src\\'+p.name+'"' for p in sorted((engine/'src').glob('*.c')))
    build='@echo off\ncl /nologo /utf-8 /O2 /D_CRT_SECURE_NO_WARNINGS /D_WINSOCK_DEPRECATED_NO_WARNINGS /DPROXYBRIDGE_EXPORTS /LD /I"%~dp0windivert\\include" '+sources+' /link /DYNAMICBASE /NXCOMPAT /LIBPATH:"%~dp0windivert\\x64" WinDivert.lib ws2_32.lib iphlpapi.lib advapi32.lib /OUT:"%~dp0bin\\YysProxyCore.dll"\nexit /b %errorlevel%\n'
    (engine/'build-native.cmd').write_text(build,encoding='utf-8',newline='\r\n')
    notices=package/'third-party'
    for name in ['WebView2-LICENSE.txt','WebView2-NOTICE.txt','WinDivert-v2.2.2-source.zip']:
        copy_file(args.third_party/name,notices/name)
    if (args.third_party/'proxy_tools-LICENSE.txt').is_file():copy_file(args.third_party/'proxy_tools-LICENSE.txt',notices/'proxy_tools-LICENSE.txt')
    copy_file(ROOT/'frontend/node_modules/vue/LICENSE',notices/'Vue-LICENSE.txt')
    # Include readable frontend sources corresponding to this build, without development dependencies.
    copy_tree(ROOT/'frontend/src',package/'source/frontend/src')
    for name in ['package.json','package-lock.json','vite.config.js','skin-colors.js','index.html']:
        copy_file(ROOT/'frontend'/name,package/'source/frontend'/name)
    copy_tree(ROOT/'release_tools/native-source',package/'source/native-entry')
    start='@echo off\r\ncd /d "%~dp0"\r\nstart "" "%~dp0僵尸痒痒鼠.exe"\r\n'
    (package/'启动.bat').write_bytes(start.encode('gbk'))
    (package/'打开离线手册.bat').write_bytes('@echo off\r\nstart "" "%~dp0用户使用手册.html"\r\n'.encode('gbk'))
    # Smoke checks run in a separate copy so a distributable never gains runtime state.
    smoke=batch/'smoke-test';smoke.mkdir()
    shutil.copytree(package,smoke/'app');testroot=smoke/'app'
    script="import sys,ctypes; from pathlib import Path; import ssl,tkinter,webview,clr; import desktop_api,laoyu_controller; a=desktop_api.DesktopApi(); s=a.snapshot(); assert not s['config']['accounts'] and not s['config']['pending'] and not s['proxies']; assert Path(sys.executable).parent==Path.cwd()/'runtime'; ctypes.CDLL(str(Path.cwd()/'proxy-engine-experiment/bin/YysProxyCore.dll')); print('PASS: isolated runtime, WebView2/CLR imports, empty user data, backend snapshot, native DLL load (no driver started)')"
    if subprocess.run([str(testroot/'僵尸痒痒鼠.exe'),'--check'],cwd=testroot).returncode:raise RuntimeError('Native EXE prerequisite check failed')
    completed=subprocess.run([str(testroot/'runtime/python.exe'),'-B','-c',script],cwd=testroot,capture_output=True,text=True,encoding='utf-8')
    (batch/'runtime-smoke.txt').write_text(completed.stdout+completed.stderr,encoding='utf-8')
    if completed.returncode:raise RuntimeError('Portable runtime smoke failed; inspect runtime-smoke.txt')
    # Enforce exclusion even if a future copy rule changes.
    files=sorted(p for p in package.rglob('*') if p.is_file())
    for p in files:
        rel=p.relative_to(package)
        if any(part in {'data','sessions','tickets','test-results','experiments','node_modules','__pycache__'} for part in rel.parts):raise RuntimeError(f'Runtime/private data in package: {rel}')
        if any(k in p.name for k in ['before-','desktop-error','desktop-health','latest-game','proxy-trial-ui','laoyu-requests']):raise RuntimeError(f'Private artifact: {rel}')
    manifest={str(p.relative_to(package)).replace('\\','/'):{'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in files}
    (package/'release-manifest.json').write_text(json.dumps({'version':VERSION,'python':sys.version.split()[0],'files':manifest},ensure_ascii=False,indent=2),encoding='utf-8')
    archive=batch/(package.name+'.zip')
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(package.rglob('*')):
            if p.is_file():z.write(p,p.relative_to(batch))
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    (batch/'SHA256SUMS.txt').write_text(f'{digest}  {archive.name}\n',encoding='ascii')
    report={'version':VERSION,'package':str(package),'zip':str(archive),'sha256':digest,'zip_bytes':archive.stat().st_size,'files':len(manifest)+1,'user_data_included':False,'runtime_smoke':'passed','ui_smoke':'pending','cross_machine_game_test':'pending','public_upload':'not performed'}
    (batch/'release-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
