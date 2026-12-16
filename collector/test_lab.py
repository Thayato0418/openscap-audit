"""Local smoke test with synthetic XCCDF, actual TLS/crypto/SQLite. No root needed."""
import http.client
import os
from pathlib import Path
import shutil
import sqlite3
import ssl
import subprocess
import tempfile
import threading
import uuid
import json
from lab import Lab, HOST, sha, now

os.umask(0o077)
with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    labs = {r: Lab(r, root/'cfg', root/'state') for r in ['scap-target01', 'scap-target02', 'scap-relay', 'scap-db']}
    a, b, relay, db = labs.values()
    policy = b'<mock-policy/>'
    profile = 'xccdf_org.ssgproject.content_profile_e8'
    for r, l in labs.items():
        l.pub.mkdir(parents=True)
        l.state.mkdir(parents=True)
        usage = 'clientAuth' if r.startswith('scap-target') else ('serverAuth' if r=='scap-db' else 'serverAuth,clientAuth')
        def cmd(*args):
            subprocess.run(['openssl', *args], cwd=l.cfg, check=True, stderr=subprocess.DEVNULL)
        cmd('req','-x509','-newkey','rsa:3072','-nodes','-days','1','-subj',f'/CN={r}.lab.test',
            '-addext','basicConstraints=critical,CA:FALSE','-addext','keyUsage=critical,digitalSignature,keyEncipherment',
            '-addext','extendedKeyUsage='+usage,'-addext',f'subjectAltName=DNS:{r}.lab.test',
            '-keyout','tls.key','-out','tls.crt')
        if r.startswith('scap-target'):
            cmd('genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072','-out','sign.key')
            cmd('pkey','-in','sign.key','-pubout','-out','sign.pub')
            (l.cfg/'profile').write_text(profile)
            (l.cfg/'sha256').write_text(sha(policy))
        if r=='scap-db':
            cmd('req','-x509','-newkey','rsa:3072','-nodes','-days','1','-subj','/CN=scaplab-encryption',
                '-addext','basicConstraints=critical,CA:FALSE','-addext','keyUsage=critical,keyEncipherment',
                '-keyout','db.key','-out','db.crt')
    for n in (a,b):
        for file, suffix in [('sign.pub','.pub'),('profile','.profile'),('sha256','.sha256')]:
            shutil.copy(n.cfg/file, db.pub/(n.role+suffix))
        shutil.copy(n.cfg/'tls.crt', relay.pub/(n.role+'.crt'))
        (relay.pub/(n.role+'.xml')).write_bytes(policy)
        shutil.copy(db.cfg/'db.crt', n.pub/'db.crt')
        shutil.copy(relay.cfg/'tls.crt', n.pub/'scap-relay.crt')
    shutil.copy(db.cfg/'tls.crt', relay.pub/'scap-db.crt')
    shutil.copy(relay.cfg/'tls.crt', db.pub/'scap-relay.crt')
    servers = {}
    for l in [db,relay]:
        srv = l.server(('127.0.0.1',0))
        servers[l.role]=srv
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    def request(src,method,path,data=None):
        peer = src.next
        ctx = ssl.create_default_context(cafile=str(src.pub/(peer+'.crt')))
        ctx.load_cert_chain(src.cfg/'tls.crt',src.cfg/'tls.key')
        conn = http.client.HTTPSConnection(HOST[peer],servers[peer].server_port,context=ctx,timeout=10)
        import socket
        conn._create_connection = lambda addr,*a,**kw: socket.create_connection(('127.0.0.1',addr[1]),10)
        conn.request(method,path,data)
        res = conn.getresponse()
        value = res.status,res.read()
        conn.close()
        return value
    def packet(n, run):
        meta = dict(node=n.role,run=run,started=now(),finished=now(),rc=2,profile=profile,policy=sha(policy))
        xml = f'<Benchmark xmlns="http://checklists.nist.gov/xccdf/1.2"><TestResult><profile idref="{profile}"/><rule-result idref="r1"><result>fail</result></rule-result></TestResult></Benchmark>'
        return n.seal(json.dumps(meta).encode()+b'\n'+xml.encode())
    def put(src,node,p):
        return request(src,'PUT','/put/'+node.role+'-'+sha(p)+'.bin',p)[0]
    for n in [a,b]:
        assert request(n,'GET','/policy/'+n.role+'.xml')==(200,policy)
        run = str(uuid.uuid4())
        body = packet(n,run)
        assert put(n,n,body)==201
        assert (relay.state/(n.role+'-'+sha(body)+'.bin')).read_bytes()==body
        assert put(relay,n,body)==201
        assert put(relay,n,body)==201
        assert put(relay,n,body[:-1]+bytes([body[-1]^1]))==400
        assert put(relay,n,packet(n,run))==400
    assert put(a,b,body)==403
    assert put(relay,a,body)==400
    assert request(a,'GET','/policy/scap-target02.xml')[0]==403
    with sqlite3.connect(db.state/'audit.db') as con:
        assert con.execute('select count(*) from scans').fetchone()==(2,)
        assert con.execute("select count(*) from rules where result='fail'").fetchone()==(2,)
    for srv in servers.values():
        srv.shutdown()
        srv.server_close()
    print('OK: two nodes, mTLS GET/PUT, cryptography, duplicate and conflict handling, integrity, SQLite')
