from html import escape
from pathlib import Path
import xml.etree.ElementTree as ET
import re, math
W=1840;H=1220
out=Path('docs/OpenSCAP-architecture')
s=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W*2}" height="{H*2}" viewBox="0 0 {W} {H}">','<title>OpenSCAP 監査システム構成図</title>','<desc>2台のRHEL 9.9が配布サーバーからポリシーを取得して検査。署名した暗号文を中継し中央DBで復号・保存。管理MacのOpenSCAP ViewerからHTTPSでログインし、権限に応じた監査情報を取得する。</desc>']
navy='#112B44';textcol='#203C54';muted='#50667B';gray='#74899B';border='#CEDBE4';bg='#F3F7FA';white='#FFFFFF';teal='#00776D';blue='#1557B2';violet='#6744AA';tint='#E5F6F1';pale='#EAF2FE';purple='#F2EEFD'
mx=ET.Element('mxfile',host='app.diagrams.net')
graph=ET.SubElement(ET.SubElement(mx,'diagram',id='scap',name='OpenSCAP'), 'mxGraphModel',page='1',pageScale='1',pageWidth=str(W),pageHeight=str(H),grid='1',gridSize='10',background=bg)
root=ET.SubElement(graph,'root')
ET.SubElement(root,'mxCell',id='0')
ET.SubElement(root,'mxCell',id='1',parent='0')
def mxshape(x,y,w,h,style,value=''):
 c=ET.SubElement(root,'mxCell',id=str(len(root)),parent='1',vertex='1',style=style,value=value)
 ET.SubElement(c,'mxGeometry',x=str(x),y=str(y),width=str(w),height=str(h),**{'as':'geometry'})
def rect(x,y,w,h,fill,stroke='none',r=12,sw=2,edit=True):
 s.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
 if edit:mxshape(x,y,w,h,f'rounded=1;absoluteArcSize=1;arcSize={r*2};strokeWidth={sw};strokeColor={stroke};fillColor={fill};')
def t(x,y,v,sz=22,col=navy,b=False,anchor='start'):
 font='Arial, Helvetica, sans-serif' if v.isascii() else "Hiragino Sans, Yu Gothic, Meiryo, sans-serif"
 s.append(f'<text x="{x}" y="{y}" font-family="{font}" font-weight="{700 if b else 400}" text-anchor="{anchor}" font-size="{sz}" fill="{col}">{escape(v)}</text>')
 w=round(sum(.61 if ord(a)<128 else 1.03 for a in v)*sz+12)
 a={'start':'left','middle':'center','end':'right'}[anchor]
 left={'start':x-2,'middle':x-w/2,'end':x-w+2}[anchor]
 mxshape(left,y-sz*1.08,w,sz*1.42,f'text;strokeColor=none;fillColor=none;align={a};verticalAlign=middle;whiteSpace=nowrap;overflow=visible;fontFamily=Helvetica;fontSize={sz};fontColor={col};fontStyle={1 if b else 0};',v)
def path(d,c,w=3,fill='none',dash=''):
 s.append(f'<path d="{d}" stroke="{c}" stroke-width="{w}" stroke-linejoin="round" stroke-linecap="round" fill="{fill}" stroke-dasharray="{dash or "none"}"/>')
def mxedge(x,y,X,Y,c,width,arrow,dash=False):
 style=f'edgeStyle=none;endArrow={"block" if arrow else "none"};endFill=1;endSize=5;strokeColor={c};strokeWidth={width};dashed={int(bool(dash))};'
 cell=ET.SubElement(root,'mxCell',id=str(len(root)),parent='1',edge='1',style=style)
 g=ET.SubElement(cell,'mxGeometry',relative='1',**{'as':'geometry'})
 for a,b,k in [(x,y,'sourcePoint'),(X,Y,'targetPoint')]:
  ET.SubElement(g,'mxPoint',x=str(a),y=str(b),**{'as':k})
def line(x,y,X,Y,c=border,w=1.7):
 path(f'M{x} {y}L{X} {Y}',c,w);mxedge(x,y,X,Y,c,w,False)
def arrow(x,y,X,Y,c,w=4,dash=''):
 l=math.hypot(X-x,Y-y);u=(X-x)/l;v=(Y-y)/l
 path(f'M{x} {y}L{X-10*u} {Y-10*v}',c,w,'none',dash)
 path(f'M{X} {Y}l{-15*u+8*v} {-15*v-8*u}l{-16*v} {16*u}Z',c,1.5,c)
 mxedge(x,y,X,Y,c,w,True,dash)
def icon(x,y,typ,color,back):
 rect(x,y,58,58,back,r=13)
 start=len(s)
 if typ=='rack':
  for dy in (14,32):
   rect(x+12,y+dy,34,12,'none',color,3,2.5,False)
   path(f'M{x+18} {y+dy+6}h1m7 0h13',color,2.5)
 elif typ=='relay':
  path(f'M{x+12} {y+21}h33l-8 -8M{x+45} {y+21}l-8 8 M{x+46} {y+37}h-33l8 8M{x+13} {y+37}l8 -8',color,3.5)
 elif typ=='db':
  s.append(f'<ellipse cx="{x+29}" cy="{y+17}" rx="16" ry="6.5" fill="none" stroke="{color}" stroke-width="2.8"/>')
  path(f'M{x+13} {y+17}v23c0 9 32 9 32 0v-23 M{x+13} {y+28}c0 9 32 9 32 0',color,2.8)
 elif typ=='shield':
  path(f'M{x+29} {y+9}l16 6v13q0 12 -16 21q-16 -9 -16 -21v-13Z M{x+20} {y+28}l6 6 12 -12',color,3.1)
 elif typ=='monitor':
  rect(x+10,y+12,38,27,'none',color,3,2.6,False)
  path(f'M{x+29} {y+40}v6m-9 0h18M{x+18} {y+31}l7 -7 6 3 9 -8',color,2.7)
 import base64
 xml=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} 58 58">'+''.join(s[start:])+'</svg>'
 mxshape(x,y,58,58,'shape=image;aspect=fixed;image=data:image/svg+xml,'+base64.b64encode(xml.encode()).decode()+';')
def centered(x,y,v,sz=20,col=muted,b=False):t(x,y,v,sz,col,b,'middle')
def blockhead(x,y,tag,ip,typ,c,fill):
 icon(x,y,typ,c,fill)
 t(x+76,y+23,tag,29,navy,True)
 t(x+76,y+56,ip,23,muted)
def bullet(x,y,v,c):
 rect(x,y-13,9,9,c,r=4)
 t(x+21,y,v,21,textcol)
rect(0,0,W,H,white,r=0,edit=False)
# identity
icon(48,33,'shield',white,teal)
t(128,77,'OpenSCAP  監査システム構成図',42,navy,True)
t(1790,53,'RHEL 9',23,navy,True,'end')
t(1790,85,'構成例  ／  時刻は日本時間',19,muted,False,'end')
rect(40,122,1760,680,bg,border,22)
rect(40,122,1760,78,navy,r=20)
rect(40,164,1760,36,navy,r=0)
t(74,171,'RHEL 9.9  仮想マシン × 4',26,white,True)
t(502,171,'ens160    /    192.0.2.0/24    /    lab.test',24,'#D1E1EF')
t(1762,171,'収集用 HTTPS  ·  相互TLS認証  /  TCP 8443',23,white,True,'end')
# targets
x=74
t(x,248,'検査対象',25,navy,True)
t(516,248,'cron  /  毎日',20,muted,False,'end')
for i,y in enumerate((269,432)):
 rect(x,y,442,143,white,border,14)
 blockhead(97,y+20,'scap-target0'+str(i+1),'192.0.2.13'+str(i+1),'rack',blue,pale)
 t(97,y+118,'OpenSCAP 検査',21,textcol,True)
 rect(359,y+89,132,40,pale,r=8)
 centered(425,y+117,['02:10','02:20'][i],24,blue,True)
 # data flow
 centered(640,y+30,'curl GET の応答',19,teal,True)
 arrow(751,y+45,530,y+45,teal,4)
 centered(640,y+73,'ポリシー XML',18,teal)
 centered(640,y+110,'暗号文を PUT',20,blue,True)
 arrow(530,y+125,751,y+125,blue,4)
rect(74,597,442,174,'#E6EEF8',r=14)
t(96,634,'2台共通の処理',22,blue,True)
t(96,670,'SHA-256 で照合し、CIS 基準で検査',20,navy)
t(96,704,'DB公開鍵で暗号化し、端末の秘密鍵で署名',19,navy)
t(96,738,'未送信の結果は5分ごとに再送',20,navy)
# relay
t(765,248,'ポリシー配布・結果中継',25,navy,True)
rect(765,269,414,502,white,border,14)
blockhead(789,292,'scap-relay','192.0.2.133','relay',teal,tint)
line(789,374,1155,374)
t(790,417,'ポリシー配布',23,teal,True)
t(790,457,'CIS RHEL 9 Level 1 Server',23,navy,True)
t(790,495,'検査対象からの GET に応答',21,textcol)
line(789,533,1155,533)
t(790,580,'暗号化した結果の中継',23,blue,True)
bullet(792,626,'署名付きの暗号文を一時保存',blue)
bullet(792,670,'5分ごとに転送を試行',blue)
bullet(792,714,'DBの保存を確認後に削除',blue)
# database
t(1403,248,'中央DB・監査記録',25,navy,True)
rect(1403,269,363,502,white,border,14)
blockhead(1426,292,'scap-db','192.0.2.134','db',navy,'#E7EEF4')
line(1426,374,1742,374)
t(1426,417,'受信・検証',23,navy,True)
bullet(1428,458,'送信元の署名を検証',navy)
bullet(1428,501,'DBの秘密鍵で復号',navy)
bullet(1428,544,'実行IDで重複を防止',navy)
rect(1426,578,317,165,'#EDF3F7',r=12)
t(1447,618,'SQLite  /  audit.db',24,navy,True)
line(1446,637,1723,637)
t(1447,676,'scans',21,navy,True); t(1532,676,'検査記録・XML',20,textcol)
t(1447,715,'rules',21,navy,True); t(1532,715,'ルール別の判定',20,textcol)
centered(1291,461,'HTTPS PUT',22,blue,True)
arrow(1192,481,1390,481,blue,4.5)
centered(1291,518,'暗号文を転送',20,blue,True)
centered(1291,557,'中継側で復号しない',18,muted)
# Management and viewer connections
arrow(112,944,112,809,muted,3,'8 8')
t(139,859,'4台の管理・ファイル配布',22,navy,True)
t(139,898,'SSH / SCP   ·   TCP 22',21,muted)
t(615,859,'ログイン後にトークンを発行',22,navy,True)
t(615,898,'監査DBへのアクセスは読み取り専用',20,muted)
arrow(1435,944,1435,810,violet,4)
arrow(1733,810,1733,944,violet,4)
t(1409,859,'Viewer API  /  Bearer',22,violet,True,'end')
t(1409,898,'HTTPS  /  TCP 9443',21,violet,False,'end')
centered(1584,856,'DB側で対象を制限',20,violet,True)
centered(1584,896,'許可した結果を返す',19,violet)
# Mac
rect(40,951,1760,204,'#F7F5FD','#DCD6F0',20)
icon(74,987,'monitor',violet,'#E9E2F8')
t(150,1009,'管理・閲覧用 Mac',26,navy,True)
t(150,1043,'192.0.2.1',23,muted)
t(76,1103,'アカウント管理はDBの sudo で実施',21,textcol)
line(511,983,511,1122,'#D4CCE8')
icon(555,989,'shield',white,teal)
t(632,1011,'OpenSCAP Viewer',29,navy,True)
t(632,1045,'ユーザーID・パスワードでログイン',20,muted)
t(555,1103,'合格率・不合格一覧・履歴比較・CSV出力',22,textcol)
line(1111,983,1111,1122,'#D4CCE8')
t(1150,1007,'Admin は担当先、Super Admin は全体',24,violet,True)
t(1150,1053,'admin01 → target01　／　admin02 → target02',22,navy)
t(1150,1101,'soc01 → 両方を閲覧・CSV出力',21,textcol)
t(48,1196,'Viewerは各対象の直近30回を取得。セッションは15分間有効。閲覧用の通信は管理Macからのみ許可。',18,muted)
t(1790,1196,'OpenSCAP   /   RHEL 9.9',19,muted,True,'end')
s.append('</svg>')
out.with_suffix('.svg').write_text('\n'.join(s))
ET.ElementTree(mx).write(out.with_suffix('.drawio'),encoding='utf-8',xml_declaration=True)
