#!/usr/bin/python3
"""OpenSCAP lab. Run as lab.py ROLE scan|send|serve. Python 3.9+."""
import base64
import contextlib
import datetime
import hashlib
import http.server
import json
import os
from pathlib import Path
import re
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET

LIMIT = 32 * 1024 * 1024
NAME = re.compile(r'(scap-target[0-9]{2})-([0-9a-f]{64})\.bin')
HOST = {'scap-relay': 'scap-relay.lab.test', 'scap-db': 'scap-db.lab.test'}


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(value):
    if not value:
        raise ValueError("invalid input")


def crypto(*args, data):
    return subprocess.run(['openssl', *args], input=data, capture_output=True,
                          check=True, timeout=60).stdout


def queue(directory, name, body):
    check(0 < len(body) <= LIMIT)
    dest = directory / name
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(tmp, dest)
            fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            tmp.unlink(missing_ok=True)


class Lab:
    def __init__(self, role, etc=Path('/etc/scaplab'), state=Path('/var/lib/scaplab')):
        check(role in HOST or re.fullmatch('scap-target[0-9]{2}', role))
        self.role = role
        self.cfg = etc / role
        self.state = state / role
        self.pub = self.cfg / 'peers'
        self.next = 'scap-db' if role == 'scap-relay' else 'scap-relay'

    def curl(self, path, *args):
        peer = self.next
        cmd = ['curl', '-q', '-fsS', '--noproxy', '*', '--proto', '=https',
               '--connect-timeout', '10', '--max-time', '180',
               '--cacert', self.pub / (peer + '.crt'),
               '--cert', self.cfg / 'tls.crt', '--key', self.cfg / 'tls.key',
               '--max-filesize', '134217728', '-H', 'Expect:', '--write-out', '%{http_code}', *args,
               'https://' + HOST[peer] + ':8443' + path]
        return subprocess.check_output(cmd, text=True)

    def seal(self, plain):
        encrypted = crypto('cms', '-encrypt', '-binary', '-outform', 'DER',
                           '-aes-256-gcm', '-recip', self.pub / 'db.crt',
                           '-keyopt', 'rsa_padding_mode:oaep',
                           '-keyopt', 'rsa_oaep_md:sha256', data=plain)
        sig = crypto('dgst', '-sha256', '-sign', self.cfg / 'sign.key', data=encrypted)
        return base64.b64encode(sig) + b'\n' + encrypted

    def scan(self):
        node = self.role
        check(node.startswith('scap-target'))
        profile = (self.cfg / 'profile').read_text().strip()
        pin = (self.cfg / 'sha256').read_text().strip()
        with tempfile.TemporaryDirectory(dir='/run') as td:
            policy, result = Path(td) / 'policy.xml', Path(td) / 'result.xml'
            check(self.curl('/policy/' + node + '.xml', '-o', policy) == '200')
            if sha(policy.read_bytes()) != pin:
                raise ValueError('policy SHA-256 mismatch')
            run = str(uuid.uuid4())
            meta = dict(node=node, run=run, profile=profile, policy=pin, started=now())
            rc = subprocess.run(['oscap', 'xccdf', 'eval', '--profile', profile,
                                 '--results', result, policy],
                                stdout=subprocess.DEVNULL, timeout=7200).returncode
            if rc not in (0, 2) or not result.is_file() or result.stat().st_size == 0:
                raise RuntimeError('oscap failed, rc=' + str(rc))
            meta.update(rc=rc, finished=now())
            body = self.seal(json.dumps(meta).encode() + b'\n' + result.read_bytes())
            name = node + '-' + sha(body) + '.bin'
            queue(self.state, name, body)
            print(now(), 'queued', run, 'rc', rc, name, flush=True)
        self.send()

    def send(self):
        check(self.role != 'scap-db')
        failed = False
        for f in sorted(self.state.glob('scap-target*.bin')):
            try:
                check(NAME.fullmatch(f.name) and sha(f.read_bytes()) == f.stem.rsplit('-', 1)[1])
                code = self.curl('/put/' + f.name, '-o', '/dev/null', '-T', f)
                check(code in ('200', '201'))
                f.unlink(missing_ok=True)
                print(now(), 'delivered to', self.next, f.name, flush=True)
            except Exception as e:
                failed = True
                print(now(), 'retained', f.name, type(e).__name__, str(e), file=sys.stderr)
        if failed:
            raise SystemExit(1)

    def ingest(self, node, body):
        # Verify the node signature over ciphertext before decrypting it.
        sig, enc = body.split(b'\n', 1)
        check(len(sig) < 1024)
        with tempfile.NamedTemporaryFile() as tmp:
            tmp.write(base64.b64decode(sig, validate=True))
            tmp.flush()
            crypto('dgst', '-sha256', '-verify', self.pub / (node + '.pub'),
                   '-signature', tmp.name, data=enc)
        plain = crypto('cms', '-decrypt', '-binary', '-inform', 'DER',
                       '-recip', self.cfg / 'db.crt', '-inkey', self.cfg / 'db.key', data=enc)
        head, xml = plain.split(b'\n', 1)
        m = json.loads(head)
        check(m['node'] == node and m['rc'] in (0, 2)
              and str(uuid.UUID(m['run'])) == m['run']
              and m['profile'] == (self.pub / (node + '.profile')).read_text().strip()
              and m['policy'] == (self.pub / (node + '.sha256')).read_text().strip())
        check(b'<!DOCTYPE' not in xml and b'\0' not in xml)
        root = ET.fromstring(xml)
        tests = root.findall('.//{*}TestResult')
        check(len(tests) == 1)
        test = tests[0]
        profile = test.find('{*}profile')
        check(profile is not None and profile.get('idref') == m['profile'])
        rows = [(m['run'], r.attrib['idref'], r.findtext('{*}result'))
                for r in test.findall('{*}rule-result')]
        check(rows and all(row[2] for row in rows))
        with contextlib.closing(sqlite3.connect(self.state / 'audit.db', timeout=30)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS scans(
                run TEXT PRIMARY KEY, node TEXT, started TEXT, finished TEXT, received TEXT,
                profile TEXT, policy_sha256 TEXT, rc INTEGER, xml_sha256 TEXT,
                packet_sha256 TEXT, xml BLOB, signed_packet BLOB)''')
            db.execute('''CREATE TABLE IF NOT EXISTS rules(
                run TEXT NOT NULL, rule TEXT NOT NULL, result TEXT NOT NULL)''')
            db.execute('CREATE INDEX IF NOT EXISTS rules_run ON rules(run)')
            cur = db.execute('''INSERT INTO scans VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                              ON CONFLICT(run) DO NOTHING''',
                             (m['run'], node, m['started'], m['finished'], now(),
                              m['profile'], m['policy'], m['rc'], sha(xml), sha(body), xml, body))
            if cur.rowcount:
                db.executemany('INSERT INTO rules VALUES(?,?,?)', rows)
            else:
                check(db.execute('SELECT packet_sha256 FROM scans WHERE run=?',
                                 (m['run'],)).fetchone()[0] == sha(body))
        print(now(), 'committed', node, m['run'], sha(body), flush=True)

    def server(self, address=None):
        check(self.role in HOST)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(self.cfg / 'tls.crt', self.cfg / 'tls.key')
        ctx.verify_mode = ssl.CERT_REQUIRED
        pattern = 'scap-target[0-9][0-9].crt' if self.role == 'scap-relay' else 'scap-relay.crt'
        peers = {}
        for file in self.pub.glob(pattern):
            ctx.load_verify_locations(cafile=str(file))
            peers[ssl.PEM_cert_to_DER_cert(file.read_text())] = file.stem
        check(peers)
        srv = http.server.HTTPServer(address or (HOST[self.role], 8443), Handler)
        srv.lab, srv.ctx, srv.peers = self, ctx, peers
        return srv


class Handler(http.server.BaseHTTPRequestHandler):
    # Serial processing for a small private lab only.
    def setup(self):
        self.request.settimeout(40)
        self.request = self.server.ctx.wrap_socket(self.request, server_side=True)
        super().setup()
        self.peer = self.server.peers.get(self.connection.getpeercert(binary_form=True))
        self.lab = self.server.lab

    def log_message(self, fmt, *args):
        print(now(), self.client_address[0], repr(fmt % args), flush=True)

    def reply(self, code, data=b''):
        self.send_response(code)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if (self.lab.role != 'scap-relay' or not self.peer or
                self.path != '/policy/' + self.peer + '.xml'):
            return self.reply(403)
        self.reply(200, (self.lab.pub / (self.peer + '.xml')).read_bytes())

    def do_PUT(self):
        match = re.fullmatch('/put/(' + NAME.pattern + ')', self.path)
        if not match or not self.peer:
            return self.reply(403)
        name, node, digest = match.groups()
        if self.peer != (node if self.lab.role == 'scap-relay' else 'scap-relay'):
            return self.reply(403)
        try:
            check('Transfer-Encoding' not in self.headers
                  and len(self.headers.get_all('Content-Length', [])) == 1)
            length = int(self.headers['Content-Length'])
            check(0 < length <= LIMIT)
            body = self.rfile.read(length)
            check(len(body) == length and sha(body) == digest)
            if self.lab.role == 'scap-relay':
                queue(self.lab.state, name, body)
            else:
                self.lab.ingest(node, body)
        except Exception as exc:
            self.log_message('rejected %s %s', name, type(exc).__name__)
            return self.reply(500 if isinstance(exc, (OSError, sqlite3.Error)) else 400)
        self.reply(201)


if __name__ == '__main__':
    os.umask(0o077)
    _, role, action = sys.argv
    lab = Lab(role)
    if action == 'serve':
        with lab.server() as httpd:
            httpd.serve_forever()
    elif action == 'scan':
        lab.scan()
    elif action == 'send':
        lab.send()
    else:
        raise SystemExit('use serve, scan or send')
