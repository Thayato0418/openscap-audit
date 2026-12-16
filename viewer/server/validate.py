import ssl, http.client, json
HOST='192.0.2.134'
PORT=9443
CERT='/etc/scapviewer/viewer.crt'
def call(method,url,body=None,token=None):
    ctx=ssl.create_default_context(cafile=CERT)
    conn=http.client.HTTPSConnection(HOST,PORT,timeout=20,context=ctx)
    h={'Content-Type':'application/json'}
    if token:h['Authorization']='Bearer '+token
    conn.request(method,url,json.dumps(body).encode() if body else None,h)
    r=conn.getresponse()
    data=json.loads(r.read())
    conn.close()
    return r.status,data
def validate(name,pw,expected,role):
    status,response=call('POST','/v1/login',dict(user=name,password=pw))
    assert status==200 and response['role']==role and response['nodes']==expected
    token=response['token']
    rc,data=call('GET','/v1/results',token=token)
    assert rc==200,rc
    obj=data['audit']
    got=sorted({r['node'] for r in obj['scans']})
    assert got==expected and sorted(obj['inventory'])==expected
    assert all(r['rules'] for r in obj['scans'])
    assert call('GET','/v1/results?node=scap-target02',token=token)[0]==403
    assert call('POST','/v1/users',token=token)[0]==403
    assert call('POST','/v1/export',token=token)[0]==200
    assert call('POST','/v1/logout',token=token)[0]==200
    assert call('GET','/v1/results',token=token)[0]==401
    print('PASS',name,role,','.join(got),'scope/export/denial/logout',flush=True)
if __name__=='__main__':
    assert call('GET','/v1/results')[0]==401
    print('PASS anonymous denied',flush=True)
