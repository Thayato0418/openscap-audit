#!/usr/bin/python3 -I
import os, sys, pathlib, getpass, secrets, fcntl
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from authlib import CONFIG, USERS, NAME, INVENTORY, save_users, load_users, make_entry, derive, scope

def ask(name,role,nodes,users):
    if not sys.stdin.isatty():raise SystemExit('A local terminal is required.')
    print('\n'+name+'  /  '+role+'  /  '+', '.join(nodes or INVENTORY),flush=True)
    while True:
        pw=getpass.getpass('新しいパスワード（15〜128文字）: ')
        if not 15<=len(pw)<=128 or not pw.strip():
            print('15〜128文字で入力してください。')
            continue
        if pw!=getpass.getpass('もう一度入力: '):
            print('一致しません。再入力してください。')
            continue
        if any(u!=name and derive(pw,r['salt'])==r['password'] for u,r in users.items()):
            print('アカウントごとに別のパスワードを設定してください。')
            continue
        return make_entry(pw,role,nodes),pw

def main():
    if os.geteuid()!=0:raise SystemExit('sudo required')
    os.umask(0o077)
    lock=open(CONFIG/'users.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX)
    users=load_users() if USERS.exists() else {}
    args=sys.argv[1:]
    if args==['list']:
        for u,r in sorted(users.items()):
            print(u,r['role'],'enabled' if r['enabled'] else 'disabled',','.join(scope(r)))
        return
    if args==['init']:
        if not USERS.exists():save_users({})
        return
    if args==['setup']:
        for u,role,nodes in [('admin01','admin',['scap-target01']),('admin02','admin',['scap-target02']),('soc01','super_admin',[])]:
            if u not in users:
                users[u],pw=ask(u,role,nodes,users)
                save_users(users)
                from validate import validate
                validate(u,pw,scope(users[u]),role)
                del pw
                print(u+' 登録済み',flush=True)
        return
    if len(args)>=2 and NAME.fullmatch(args[1]):
        u=args[1]
        if args[0]=='disable' and len(args)==2 and u in users:
            users[u].update(enabled=False,rev=secrets.token_hex(16))
            save_users(users)
            return
        if args[0]=='password' and len(args)==2 and u in users:
            current=users[u]
            users[u],_=ask(u,current['role'],current['nodes'],users)
            users[u]['enabled']=current['enabled']
            save_users(users)
            return
        if args[0]=='set' and len(args)>=3:
            role=args[2];nodes=args[3:]
            if (role=='admin' and nodes and set(nodes).issubset(INVENTORY)) or (role=='super_admin' and not nodes):
                users[u],_=ask(u,role,nodes,users)
                save_users(users)
                return
    raise SystemExit('Usage: scapview-users list | disable NAME | password NAME | set NAME admin NODE... | set NAME super_admin')
if __name__=='__main__':main()
