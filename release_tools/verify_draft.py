"""Check the exact ZIP and stage an unpublished experimental GitHub release."""
from pathlib import Path
import hashlib
import http.client
import json
import os
import re
import stat
import sys
import urllib.parse
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
import app_updates

REPO = 'Xirrry/JiangshiYys'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(report):
    brand = json.loads((ROOT / 'brand.json').read_text('utf8'))
    version = brand['version']
    require(re.fullmatch(r'\d+\.\d+(?:\.\d+)?', version) and
            brand['release_channel'] == 'experimental' and brand['local_build'] is False,
            'Only non-local experimental builds are allowed')
    tag = f'v{version}-experimental'
    stem = f'JiangshiYys-{version}-experimental-win-x64'
    archive = Path(report['zip']).resolve()
    require(archive.is_relative_to(ROOT / 'releases') and archive.name == stem + '.zip'
            and report['version'] == version and report['binary_smoke'] == 'passed',
            'Unexpected build report')
    checksum = archive.with_name('SHA256SUMS.txt')
    sha = digest(archive.read_bytes())
    require(sha == report['sha256'] and checksum.read_text('ascii').strip() == sha + '  ' + archive.name,
            'Archive digest mismatch')
    asset = dict(name=archive.name, size=archive.stat().st_size, digest='sha256:' + sha,
                 browser_download_url=f'https://github.com/{REPO}/releases/download/{tag}/{archive.name}')
    candidate = dict(tag_name=tag, prerelease=True, assets=[asset])
    require(app_updates.select_release([candidate], '9.61', True), 'Update client rejected package')
    require(not app_updates.select_release([dict(candidate, draft=True)], '9.61', True),
            'Draft must be invisible to updater')
    with zipfile.ZipFile(archive) as z:
        entries = z.infolist()
        require(len(entries) <= 20000 and sum(i.file_size for i in entries) <= 700 * 1024**2,
                'Update extraction limits exceeded')
        seen = set()
        for item in entries:
            parts = item.filename.split('/')
            require(parts[0] == stem and len(parts) > 1 and not stat.S_ISLNK(item.external_attr >> 16)
                    and all(p not in ('', '.', '..') and p.rstrip(' .') == p and ':' not in p and chr(92) not in p for p in parts)
                    and item.filename.casefold() not in seen, 'Invalid ZIP path: ' + item.filename)
            seen.add(item.filename.casefold())
            require(parts[1].lower() not in {'data', 'plugins', 'test-results', '_updates', 'update-downloads', '.git'}
                    and not item.filename.lower().endswith(('.key','.pem','.pfx','.log','.db','.sqlite','.env')),
                    'Unexpected private file: ' + item.filename)
        manifest = json.loads(z.read(stem + '/release-manifest.json'))
        files = manifest['files']
        require(manifest['version'] == version and len(files) + 1 == len(entries), 'Manifest mismatch')
        require({'僵尸痒痒鼠.exe','ApplyUpdate.exe','runtime/pythonw.exe','runtime/python312.zip',
                 'frontend/dist/index.html','yys_core.pyd','plugin_packages/catalog.json'} <= files.keys(),
                'Missing component')
        require(json.loads(z.read(stem + '/brand.json')) == brand, 'Brand mismatch')
        for name, expected in files.items():
            data = z.read(stem + '/' + name)
            require(len(data) == expected['bytes'] and digest(data) == expected['sha256'], name)
    print(f'Validated {len(files)} files; {archive.name} sha256={sha}', flush=True)
    return tag, archive, checksum


def api(method, route, data=None, upload=False):
    host = 'uploads.github.com' if upload else 'api.github.com'
    headers = {'User-Agent':'JiangshiYys-draft', 'Authorization':'Bearer ' + os.environ['GH_TOKEN'],
               'Content-Type':'application/octet-stream' if upload else 'application/json'}
    connection = http.client.HTTPSConnection(host, timeout=180)
    try:
        connection.request(method, '/repos/' + REPO + route, body=data, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        if response.status not in (200, 201):
            raise RuntimeError(f'{method} {route} failed ({response.status}): {raw[:400]!r}')
        return json.loads(raw)
    finally:
        connection.close()


def create(tag, archive, checksum):
    sha = os.environ['GITHUB_SHA']
    require(os.environ['GITHUB_REPOSITORY'] == REPO and os.environ['GITHUB_REF'] == 'refs/heads/main'
            and api('GET','/commits/main')['sha'] == sha, 'main changed; refusing stale draft')
    require(not any(r['tag_name'] == tag for r in api('GET','/releases?per_page=100')),
            'Release or draft already exists; nothing overwritten')
    notes = (ROOT / 'release_tools' / (tag.split('-')[0].replace('v','release-v',1) + '.md')).read_text('utf8')
    notes = notes.split('\n# ',1)[0].strip()
    body = dict(tag_name=tag, target_commitish=sha, name='僵尸痒痒鼠 ' + tag,
                body=notes + '\n\nSHA-256\n\n' + checksum.read_text('ascii'), draft=True, prerelease=True)
    release = api('POST','/releases',json.dumps(body).encode())
    require(release['draft'] is True and release['prerelease'] is True, 'Expected a draft')
    route = '/releases/' + str(release['id'])
    print('Draft ID:', release['id'], flush=True)
    for path in (archive, checksum):
        data = path.read_bytes()
        result = api('POST', route + '/assets?name=' + urllib.parse.quote(path.name), data, True)
        require(result['state'] == 'uploaded' and result['size'] == len(data)
                and result['digest'] == 'sha256:' + digest(data), 'GitHub upload mismatch')
    final = api('GET',route)
    require(final['draft'] is True and final['target_commitish'] == sha and
            {a['name'] for a in final['assets']} == {archive.name,checksum.name}, 'Check draft manually')
    print('Verified unpublished draft:',final['html_url'])


if __name__ == '__main__':
    verified = verify(json.loads((ROOT/'release_tools/latest-binary-release.json').read_text('utf8')))
    if sys.argv[1:] == ['--draft']:
        create(*verified)
