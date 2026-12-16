import sys, pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import ssl, socket, json, sqlite3, contextlib, http.server, gzip, re
from authlib import CONFIG, TTL, NAME, INVENTORY, scope, Sessions, Rejected
from auditdata import extract
DB='file:/var/lib/scaplab/scap-db/audit.db?mode=ro'
ADDRESS='192.0.2.134'
MAC='192.0.2.1'
def report(record):
    allowed=scope(record)
    with contextlib.closing(sqlite3.connect(DB,uri=True,timeout=5)) as db:
        obj=extract(db,allowed)
    obj['inventory']={n:INVENTORY[n] for n in allowed}
    return obj
def identity(user,record):
    return dict(user=user,role=record['role'],nodes=scope(record))
class API(http.server.HTTPServer):
    def verify_request(self,request,address):
        return address[0] in self.clients
    def get_request(self):
        conn,peer=self.socket.accept()
        if peer[0] not in self.clients:
            conn.close()
            raise OSError('client not allowed')
        conn.settimeout(8)
        try: return self.context.wrap_socket(conn,server_side=True),peer
        except Exception:
            conn.close()
            raise
    def handle_error(self,request,client_address):
        print('viewer connection failed',client_address[0],flush=True)
class Handler(http.server.BaseHTTPRequestHandler):
    server_version='AuditViewer'
    sys_version=''
    def log_message(self,*args): pass
    def reply(self,status,obj):
        body=json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()
        pack=len(body)>4096 and 'gzip' in self.headers.get('Accept-Encoding','')
        if pack:body=gzip.compress(body,compresslevel=4)
        self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        if pack:self.send_header('Content-Encoding','gzip')
        if status==429:self.send_header('Retry-After','300')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def serve(self):
        status=200
        user='-'
        action='invalid'
        addr=self.client_address[0]
        auth=self.server.auth
        try:
            if 'Transfer-Encoding' in self.headers or 'Origin' in self.headers:raise Rejected(403)
            if self.path=='/v1/login' and self.command=='POST':
                action='login'
                if self.headers.get_content_type()!='application/json':raise Rejected(415)
                lengths=self.headers.get_all('Content-Length',[])
                if len(lengths)!=1 or not re.fullmatch('[0-9]{1,4}',lengths[0]) or not 1<=int(lengths[0])<=2048:raise Rejected(400)
                try:
                    obj=json.loads(self.rfile.read(int(lengths[0])).decode('utf8'))
                    if not isinstance(obj,dict) or set(obj)!={'user','password'}:raise ValueError()
                    u,pw=obj['user'],obj['password']
                    if not isinstance(u,str) or not NAME.fullmatch(u) or not isinstance(pw,str) or len(pw)>128:raise ValueError()
                    pw.encode()
                except (ValueError,UnicodeError,RecursionError):raise Rejected(400)
                user=u
                token,record=auth.login(u,pw,addr)
                response=dict(identity(user,record),token=token,expires_in=TTL)
            else:
                path=(self.command,self.path)
                action={('GET','/v1/results'):'read',('POST','/v1/logout'):'logout',('GET','/v1/session'):'session',('POST','/v1/export'):'export'}.get(path,'invalid')
                headers=self.headers.get_all('Authorization',[])
                if len(headers)!=1:raise Rejected(401)
                user,record=auth.authenticate(headers[0],remove=action=='logout')
                if action=='invalid':raise Rejected(403)
                response=identity(user,record)
                if action=='read':
                    response['audit']=report(record)
                    auth.authenticate(headers[0])
        except Rejected as ex:
            status=ex.status
            response={'error':'request denied'}
        except Exception as ex:
            print('viewer failure',type(ex).__name__,flush=True)
            status=503
            response={'error':'unavailable'}
        if action!='session' or status!=200:
            print('viewer',action,user,addr,status,flush=True)
        self.reply(status,response)
    do_GET=do_POST=serve
def server(addr,clients,cert,key):
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert,key)
    httpd=API(addr,Handler)
    httpd.context=context
    httpd.clients=clients
    httpd.auth=Sessions()
    return httpd
if __name__=='__main__':
    with server((ADDRESS,9443),{ADDRESS,MAC},CONFIG/'viewer.crt',CONFIG/'viewer.key') as httpd:
        httpd.serve_forever()
