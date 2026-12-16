import datetime, hashlib, sqlite3
import xml.etree.ElementTree as ET

def extract(db, nodes):
    if not nodes:
        raise ValueError('no scope')
    placeholders=','.join('?' for node in nodes)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA query_only=ON')
    db.execute('BEGIN')
    records = db.execute(f"""
    WITH recent AS (
      SELECT run,node,started,finished,received,profile,policy_sha256,rc,xml_sha256,
             ROW_NUMBER() OVER (PARTITION BY node ORDER BY finished DESC,received DESC,run DESC) AS position
      FROM scans WHERE node IN ({placeholders})
    ) SELECT * FROM recent WHERE position<=30 ORDER BY node,position
    """,tuple(nodes)).fetchall()
    scans,meta=[],{}
    for r in records:
        item=dict(r)
        run=r['run']
        rows=[list(v) for v in db.execute("SELECT rule,result FROM rules WHERE run=? ORDER BY rowid",(run,))]
        if not rows:
            raise ValueError('empty scan')
        item['rules']=rows
        scans.append(item)
        key=r['policy_sha256']
        keep=meta.setdefault(key,{})
        needed={row[0] for row in rows} - set(keep)
        if needed or r['position']==1:
            raw=db.execute('SELECT xml FROM scans WHERE run=?',(run,)).fetchone()[0]
            if isinstance(raw,str):raw=raw.encode()
            if hashlib.sha256(raw).hexdigest()!=r['xml_sha256']:
                raise ValueError('XML checksum mismatch')
            if b'<!DOCTYPE' in raw or b'\0' in raw:
                raise ValueError('bad xml')
            root=ET.fromstring(raw)
            for rule in root.findall('.//{*}Rule'):
                rid=rule.get('id')
                if rid not in needed:continue
                title=rule.find('{*}title')
                label=' '.join(''.join(title.itertext()).split()) if title is not None else ''
                ids=[i.text for i in rule.findall('{*}ident') if i.text and i.text.startswith('CCE-')]
                keep[rid]=[label[:300],rule.get('severity','unknown'),','.join(ids)[:100]]
            for rr in root.findall('.//{*}rule-result'):
                rid=rr.get('idref')
                if rid in needed:
                    entry=keep.setdefault(rid,['','unknown',''])
                    if entry[1]=='unknown':entry[1]=rr.get('severity','unknown')
            del root, raw
    db.rollback()
    return dict(version=1,asof=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),scans=scans,metadata=meta)
