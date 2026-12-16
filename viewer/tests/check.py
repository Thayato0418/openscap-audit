import tempfile,sys,os,hashlib,json,sqlite3,secrets,ssl,threading,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import api,validate,authlib
from authlib import Sessions,Rejected,scope
with tempfile.TemporaryDirectory() as td:
    path=Path(td)
    users={}
    creds={}
    for name,role,nodes in [('admin01','admin',['scap-target01']),('admin02','admin',['scap-target02']),('soc01','super_admin',[])]:
        creds[name]=secrets.token_hex(18)
        users[name]=authlib.make_entry(creds[name],role,nodes)
    clock=[1]
    session=Sessions(lambda:users,lambda:clock[0])
    def denied(code,func):
        try:func()
        except Rejected as e:assert e.status==code
        else:raise AssertionError()
    for n in range(5):denied(401,lambda:session.login('admin01','invalid','local'))
    denied(429,lambda:session.login('admin01',creds['admin01'],'local'))
    clock[0]+=301
    token,_=session.login('admin01',creds['admin01'],'local')
    clock[0]+=901
    denied(401,lambda:session.authenticate('Bearer '+token))
    token,_=session.login('admin01',creds['admin01'],'local')
    users['admin01']['enabled']=False
    denied(401,lambda:session.authenticate('Bearer '+token))
    users['admin01']['enabled']=True
    print('PASS timeout, disable, login throttling')
    db=sqlite3.connect(path/'test.db')
    db.executescript('CREATE TABLE scans(run,node,started,finished,received,profile,policy_sha256,rc,xml_sha256,xml);CREATE TABLE rules(run,rule,result);')
    for i,h in enumerate(authlib.INVENTORY):
        xml=f'<Benchmark><Rule id="test{i}"><title>Test {i}</title></Rule></Benchmark>'.encode()
        db.execute('insert into scans values(?,?,?,?,?,?,?,?,?,?)',(str(i),h,'2026-12-16T13:00:00Z','2026-12-16T13:05:00Z','2026-12-16T13:06:00Z','xccdf_org.ssgproject.content_profile_cis_server_l1','e',2,hashlib.sha256(xml).hexdigest(),xml))
        db.execute('insert into rules values(?,?,?)',(str(i),'test'+str(i),'fail'))
    db.commit()
    db.close()
    api.DB='file:'+str(path/'test.db')+'?mode=ro'
    subprocess.run(['openssl','req','-x509','-newkey','rsa:3072','-nodes','-sha256','-days','1','-subj','/CN=scap-db.lab.test','-addext','subjectAltName=IP:127.0.0.1','-addext','basicConstraints=critical,CA:FALSE','-addext','extendedKeyUsage=serverAuth','-keyout',str(path/'tls.key'),'-out',str(path/'tls.crt')],check=True,stderr=subprocess.DEVNULL)
    srv=api.server(('127.0.0.1',0),{'127.0.0.1'},path/'tls.crt',path/'tls.key')
    srv.auth=Sessions(lambda:users)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    validate.HOST='127.0.0.1'
    validate.PORT=srv.server_port
    validate.CERT=str(path/'tls.crt')
    assert validate.call('GET','/v1/results')[0]==401
    for user,r in users.items():
        validate.validate(user,creds[user],scope(r),r['role'])
    if '--gui' in sys.argv:
        import shutil
        base=Path(__file__).resolve().parent.parent
        qa=base/'qa'
        shutil.copy(base/'mac/viewer.html',path/'viewer.html')
        (path/'viewer.der').write_bytes(ssl.PEM_cert_to_DER_cert((path/'tls.crt').read_text()))
        for name in ['gate','admin01','admin02','soc01','switch']:
            script=""
            def signin(u):
                return "$('uid').value='"+u+"';$('password').value='"+creds[u]+"';$('signin').click();"
            if name=='switch':
                script=signin('soc01')+"setTimeout(()=>{$('signout').click()},900);setTimeout(()=>{if(!$('gate').hidden && !$('main').textContent && !scans.length){"+signin('admin02')+"}},1350)"
            elif name!='gate':
                script=signin(name)
            (path/'test.js').write_text(script)
            test="""(()=>{const res=[$('feedback').textContent,$('account').textContent,$('role').textContent,hosts.join(','),$('gate').hidden,matched.length,$('password').value.length];if(data){$('historyTab').click();res.push(historyRows.length);$('csv').click();$('auditTab').click()}return res.join('|')})()"""
            proc=subprocess.run([str(qa/'ViewerTest'),str(srv.server_port),str(path),str(qa/(name+'.png')),test],stdout=subprocess.PIPE,timeout=18,text=True,check=True)
            print(name,proc.stdout)
            if name=='gate':
                assert '||||false|0|0' in proc.stdout
            else:
                who='admin02' if name=='switch' else name
                nodes=scope(users[who])
                assert '|'+who+'|'+('Super Admin' if who=='soc01' else 'Admin')+'|'+','.join(nodes)+'|true|'+str(len(nodes))+'|0|'+str(len(nodes)) in proc.stdout
                assert 'CSV rows '+str(len(nodes)) in proc.stdout
    srv.shutdown()
    srv.server_close()
