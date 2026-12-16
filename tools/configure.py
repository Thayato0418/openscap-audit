"""Render a new, untracked lab deployment. Does not contact any server."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil

root = Path(__file__).resolve().parents[1]
output = root / 'local'
os.umask(0o077)
sample = json.loads((root / 'environment.example.json').read_text())
config = json.loads((root / 'environment.local.json').read_text())
if set(config) != set(sample) or not all(isinstance(x, str) for x in config.values()):
    raise SystemExit('Check fields against environment.example.json')
nodes = ('scap-target01', 'scap-target02', 'scap-relay', 'scap-db', 'viewer_source')
addresses = [ipaddress.IPv4Address(config[k]) for k in nodes]
if len(set(addresses)) != len(nodes) or any(
        a.is_multicast or a.is_unspecified or a.is_loopback or
        a in ipaddress.ip_network('192.0.2.0/24') for a in addresses):
    raise SystemExit('Set five distinct host addresses. Documentation addresses are not deployable.')
for key, pattern in {
    'domain': r'[a-zA-Z0-9][a-zA-Z0-9.-]{0,251}[a-zA-Z0-9]',
    'db_interface': r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}',
    'ssh_user': r'[a-z_][a-z0-9_-]{0,31}',
    'ssh_identity': r'(?:~/|/)[a-zA-Z0-9_./-]+',
    'policy_sha256': r'(?:[0-9a-f]{64})?',
}.items():
    if not re.fullmatch(pattern, config[key]):
        raise SystemExit('Invalid field: ' + key)

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def replace_file(path, pairs):
    text = path.read_text()
    for old, new in pairs:
        text = text.replace(old, new)
    path.write_text(text)

output.mkdir(mode=0o700, exist_ok=False)
for folder, globs in {
    'collector': ['*.sh', '*.py', '*.sql', 'ssh_config.example', 'README.md'],
    'viewer/server': ['*.sh', '*.py', '*.service'],
    'viewer/mac': ['*.swift', '*.icns', '*.plist', '*.html'],
    'viewer': ['build.sh'],
    'tools': ['*.command'],
}.items():
    dest = output / folder
    dest.mkdir(parents=True, exist_ok=True)
    for pattern in globs:
        for src in (root / folder).glob(pattern):
            if src.is_symlink() or not src.is_file():
                raise SystemExit('Unexpected file: ' + str(src))
            file = dest / src.name
            shutil.copyfile(src, file)
            if src.suffix == '.icns':
                continue
            text = file.read_text()
            text = re.sub(r'192[.]0[.]2[.][0-9]+', lambda m: config[next(
                k for k in nodes if sample[k] == m[0])], text)
            text = text.replace('lab.test', config['domain']).replace('ens160', config['db_interface'])
            if src.name in ('ssh_config.example', 'README.md'):
                text = text.replace(sample['ssh_identity'], config['ssh_identity'])
                text = text.replace('scapadmin', config['ssh_user'])
            file.write_text(text)
            if src.suffix in ('.sh', '.command'):
                file.chmod(0o700)
collector = output / 'collector'
(collector / 'ssh_config.example').rename(collector / 'ssh_config')
server = output / 'viewer/server'
manifest = server / 'SHA256SUMS'
manifest.write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(server.iterdir())))
replace_file(output / 'tools/setup-viewer.command',
             [('VIEWER_MANIFEST_SHA256', digest(manifest))])
setup = output / 'tools/OpenSCAP-setup.command'
if not config['policy_sha256']:
    setup.rename(setup.with_suffix('.disabled'))
else:
    text = setup.read_text().replace('EXPECTED_POLICY_SHA256', config['policy_sha256'])
    for name, remote in [('setup.sh', 'setup.sh'), ('lab.py', '/usr/local/lib/scaplab/lab.py')]:
        text = re.sub(r'[0-9a-f]{64}  ' + re.escape(remote), digest(collector / name) + '  ' + remote, text)
    setup.write_text(text)
print('Generated:', output)
