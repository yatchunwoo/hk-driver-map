"""Sign the unsigned iPhone app from GitHub and, with --upload, send it to TestFlight. Runs on the owner's computer: the keys in ios/signing/ never leave it.
python ios/release.py unsigned-app.zip path/to/rcodesign.exe [--upload]   (or just: --status)"""
import base64, json, pathlib, plistlib, shutil, subprocess, sys, time, urllib.request, urllib.error, zipfile
HERE = pathlib.Path(__file__).resolve().parent; KEYS = HERE / 'signing'; OUT = HERE / 'build' / 'release'
KEY_ID, ISSUER, APP = 'D47V94BGFS', '0f3f613b-fd58-4b01-90fe-06a4cf787690', '6848510117'

def token():
    b = lambda x: base64.urlsafe_b64encode(x).rstrip(b'=')
    now = int(time.time())
    m = b(json.dumps({'alg': 'ES256', 'kid': KEY_ID, 'typ': 'JWT'}).encode()) + b'.' + b(json.dumps({'iss': ISSUER, 'iat': now - 30, 'exp': now + 900, 'aud': 'appstoreconnect-v1'}).encode())
    d = subprocess.run(['openssl', 'dgst', '-sha256', '-sign', str(KEYS / f'AuthKey_{KEY_ID}.p8')], input=m, capture_output=True, check=True).stdout
    n = d[3]; r, s = d[4:4 + n], d[6 + n:6 + n + d[5 + n]]  # DER -> plain r|s
    return (m + b'.' + b(b''.join(int.from_bytes(x, 'big').to_bytes(32, 'big') for x in (r, s)))).decode()

def api(method, path, body=None):
    q = urllib.request.Request('https://api.appstoreconnect.apple.com' + path, method=method, data=json.dumps(body).encode() if body else None, headers={'Authorization': 'Bearer ' + token(), 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(q, timeout=60) as r: t = r.read(); return json.loads(t) if t else {}
    except urllib.error.HTTPError as e: sys.exit(f'{method} {path}: {e.code} {e.read().decode()[:1500]}')

def status():
    for b in api('GET', f'/v1/builds?filter[app]={APP}&limit=5&sort=-uploadedDate')['data']: print('build', b['id'], {k: b['attributes'][k] for k in ('version', 'uploadedDate', 'processingState', 'expired')})
    for b in api('GET', f'/v1/apps/{APP}/buildUploads?limit=5')['data']: print('upload', b['id'], json.dumps(b['attributes'], ensure_ascii=False))

def sign(src, tool):
    tool = str(pathlib.Path(tool).resolve()); shutil.rmtree(OUT, ignore_errors=True); (OUT / 'Payload').mkdir(parents=True)
    with zipfile.ZipFile(src) as z:
        links = [i.filename for i in z.infolist() if i.external_attr >> 28 == 0xA]; assert not links, links
        z.extractall(OUT / 'Payload', [i for i in z.namelist() if not i.startswith('__MACOSX')])
    app = OUT / 'Payload' / 'HKDriverMap.app'
    info = plistlib.loads((app / 'Info.plist').read_bytes()); assert info['CFBundleIdentifier'] == 'com.hkdrivermap.app'
    shutil.copy(KEYS / 'profile.mobileprovision', app / 'embedded.mobileprovision')
    p = subprocess.run(['openssl', 'smime', '-inform', 'der', '-verify', '-noverify', '-in', str(KEYS / 'profile.mobileprovision')], capture_output=True, check=True).stdout
    team = '898RT44GG8'; allowed = plistlib.loads(p)['Entitlements']
    ent = {k: allowed[k] for k in ('application-identifier', 'com.apple.developer.team-identifier', 'get-task-allow', 'beta-reports-active') if k in allowed}
    (OUT / 'ent.plist').write_bytes(plistlib.dumps(ent)); print('entitlements', ent)
    subprocess.run([tool, 'sign', '--pem-file', str(KEYS / 'dist.key'), '--pem-file', str(KEYS / 'dist.pem'), '--team-name', team, '--entitlements-xml-file', 'ent.plist', str(app)], check=True, cwd=OUT)  # relative: the tool reads the ":" of "C:" as a separator
    got = subprocess.run([tool, 'extract', 'blobs', str(app / 'HKDriverMap')], capture_output=True, text=True).stdout; assert 'Entitlements' in got and b'898RT44GG8.com.hkdrivermap.app</string>' in (app / 'HKDriverMap').read_bytes(), 'entitlements missing'
    ipa = OUT / 'HKDriverMap.ipa'
    with zipfile.ZipFile(ipa, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted((OUT / 'Payload').rglob('*')):
            if f.is_file():
                i = zipfile.ZipInfo(f.relative_to(OUT).as_posix(), time.localtime()[:6]); i.create_system = 3; i.compress_type = zipfile.ZIP_DEFLATED
                i.external_attr = (0o100755 if f.name == 'HKDriverMap' else 0o100644) << 16; z.writestr(i, f.read_bytes())
    print(ipa, ipa.stat().st_size, info['CFBundleShortVersionString'], info['CFBundleVersion']); return ipa, info

def upload(ipa, info):
    u = api('POST', '/v1/buildUploads', {'data': {'type': 'buildUploads', 'attributes': {'cfBundleShortVersionString': info['CFBundleShortVersionString'], 'cfBundleVersion': info['CFBundleVersion'], 'platform': 'IOS'}, 'relationships': {'app': {'data': {'type': 'apps', 'id': APP}}}}})['data']['id']
    f = api('POST', '/v1/buildUploadFiles', {'data': {'type': 'buildUploadFiles', 'attributes': {'assetType': 'ASSET', 'fileName': ipa.name, 'fileSize': ipa.stat().st_size, 'uti': 'com.apple.ipa'}, 'relationships': {'buildUpload': {'data': {'type': 'buildUploads', 'id': u}}}}})['data']
    data = ipa.read_bytes()
    for o in f['attributes']['uploadOperations']:
        q = urllib.request.Request(o['url'], method=o['method'], data=data[o['offset']:o['offset'] + o['length']], headers={h['name']: h['value'] for h in o['requestHeaders']})
        with urllib.request.urlopen(q, timeout=300) as r: print('part', o['offset'], r.status)
    api('PATCH', f"/v1/buildUploadFiles/{f['id']}", {'data': {'type': 'buildUploadFiles', 'id': f['id'], 'attributes': {'uploaded': True}}}); print('uploaded', u)

if sys.argv[1:] == ['--status']: status()
else:
    got = sign(sys.argv[1], sys.argv[2])
    if '--upload' in sys.argv: upload(*got)
