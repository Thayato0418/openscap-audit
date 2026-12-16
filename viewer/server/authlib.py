import os, time, hashlib, json, hmac, secrets, re, tempfile, grp
from pathlib import Path
from collections import defaultdict, deque
CONFIG=Path('/etc/scapviewer')
USERS=CONFIG/'accounts.json'
INVENTORY={'scap-target01':'192.0.2.131','scap-target02':'192.0.2.132'}
TTL=900
NAME=re.compile('[a-z][a-z0-9_-]{1,31}')
def scope(entry):
    if entry.get('role')=='super_admin': return list(INVENTORY)
    if entry.get('role')=='admin':
        return [n for n in INVENTORY if n in entry.get('nodes',[])]
    return []
def load_users():
    return json.loads(USERS.read_text())
def derive(pw,salt):
    return hashlib.scrypt(pw.encode('utf-8'),salt=bytes.fromhex(salt),n=131072,r=8,p=1,maxmem=256*1024**2,dklen=32).hex()
def make_entry(pw,role,nodes):
    if role not in ('admin','super_admin') or not set(nodes).issubset(INVENTORY) or (role=='admin')!=bool(nodes):
        raise ValueError('invalid role or assignment')
    if not isinstance(pw,str) or not 15<=len(pw)<=128 or not pw.strip():
        raise ValueError('password length')
    salt=secrets.token_hex(16)
    return dict(role=role,nodes=nodes,salt=salt,password=derive(pw,salt),enabled=True,rev=secrets.token_hex(16))
def save_users(users):
    with tempfile.NamedTemporaryFile(mode='w',dir=CONFIG,delete=False) as stream:
        json.dump(users,stream)
        stream.flush()
        os.fchown(stream.fileno(),0,grp.getgrnam('scapview').gr_gid)
        os.fchmod(stream.fileno(),0o640)
        os.fsync(stream.fileno())
    os.replace(stream.name,USERS)
class Rejected(Exception):
    def __init__(self,status): self.status=status
class Sessions:
    # Service serializes all requests, no shared state across processes.
    def __init__(self,read=load_users,clock=time.monotonic):
        self.read=read
        self.clock=clock
        self.tokens={}
        self.tries=defaultdict(deque)
        self.dummy=secrets.token_hex(16)
    def login(self,user,pw,ip):
        now=self.clock()
        for key,q in list(self.tries.items()):
            while q and q[0]<=now-300:q.popleft()
            if not q:del self.tries[key]
        if len(self.tries[('ip',ip)])>=30 or len(self.tries[('user',user)])>=5:
            raise Rejected(429)
        record=self.read().get(user) or {}
        match=hmac.compare_digest(derive(pw,record.get('salt',self.dummy)),record.get('password','0'*64))
        if not (match and record.get('enabled') and scope(record)):
            for k in [('ip',ip),('user',user)]:self.tries[k].append(now)
            raise Rejected(401)
        self.tries.pop(('user',user),None)
        token=secrets.token_urlsafe(32)
        self.tokens={k:v for k,v in self.tokens.items() if v[1]>now}
        if len(self.tokens)>=512: self.tokens.pop(next(iter(self.tokens)))
        self.tokens[hashlib.sha256(token.encode()).digest()]=(user,now+TTL,record['rev'])
        return token,record
    def authenticate(self,header,remove=False):
        if not re.fullmatch(r'Bearer [A-Za-z0-9_-]{43}',header):raise Rejected(401)
        key=hashlib.sha256(header[7:].encode()).digest()
        info=self.tokens.get(key)
        if not info: raise Rejected(401)
        user,until,rev=info
        record=self.read().get(user) or {}
        if until<=self.clock() or not record.get('enabled') or rev!=record.get('rev') or not scope(record):
            self.tokens.pop(key,None)
            raise Rejected(401)
        if remove:self.tokens.pop(key,None)
        return user,record
