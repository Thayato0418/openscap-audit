> この手順は収集部分の構成例です。事前にルートのREADMEに従ってローカル用ファイルを生成してください。

# RHEL 9で作るOpenSCAP監査環境

検査対象2台がそれぞれ自分の設定を検査し、中央DBに結果を集める検証環境です。各節のコマンドは指定したVMの一般ユーザーで実行します。管理MacのコマンドだけはMacのターミナルで実行します。

## 1. 仮想マシンを4台用意する

| 仮想マシン名・短縮名 | ホスト名（FQDN） | 管理・監査用IP | 役割 | vCPU / メモリ / ディスクの目安 |
|---|---|---|---|---|
| scap-target01 | scap-target01.lab.test | 192.0.2.131 | 検査対象1 | 2 / 2 GB / 25 GB |
| scap-target02 | scap-target02.lab.test | 192.0.2.132 | 検査対象2 | 2 / 2 GB / 25 GB |
| scap-relay | scap-relay.lab.test | 192.0.2.133 | XML配布、暗号文の受信・再送 | 1 / 2 GB / 25 GB |
| scap-db | scap-db.lab.test | 192.0.2.134 | 署名検証、復号、SQLiteへの登録 | 2 / 2 GB / 40 GB |

- 4台とも同じRHEL 9のマイナーバージョンとCPUアーキテクチャで最小インストールを選びます。Apple SiliconでARM仮想化を使う場合はaarch64、Intelの仮想化ならx86_64のRHEL用ISOを使います。仮想化ソフトがゲストOSを起動できることを確認してください。
- 別々に新規インストールすると各VMの鍵・machine-id・登録情報を分けられます。登録済みVMや鍵生成後のVMの単純な複製は避けてください。
- 設定済みの4台は手順2から進めます。SSHユーザーは scapadmin、Mac上の鍵は ~/.ssh/id_ed25519 を使います。VM同士も表のアドレスで通信できることが前提です。DHCPを使っている場合は、再起動後も同じIPになるように予約を確認します。
- メモリが限られる場合は最初に target01・relay・db の3台だけを使えます。手順5の台数を1にし、target02の作業を省きます。後でtarget02に手順2〜4を行い、手順5と6を2台指定でやり直します。既存VMでprepareを再実行する必要はありません。

## 2. 全VMの準備

RHELのインストールを終えて再起動し、ゲストのコンソールから確認します。

```bash
cat /etc/redhat-release
uname -m
sudo subscription-manager identity
sudo dnf repolist
```

Red Hat CDNを使い、まだ登録していない場合は `sudo subscription-manager register` で対話的に登録します。組織でSatelliteやミラーを利用している場合はその登録方式を使います。BaseOSとAppStreamが利用できることを確認します。

```bash
sudo dnf install -y python3 openssl openssh-server firewalld chrony cronie util-linux hostname
command -v curl || sudo dnf install -y curl
sudo systemctl enable --now chronyd
sudo timedatectl set-timezone Asia/Tokyo
timedatectl
getenforce
ip -br address
ip route
nmcli device status
```

時計が同期し、SELinuxがEnforcingの状態で進めます。各VMのIPが表と一致することを確認します。

### スクリプトを各VMに渡す

Macで生成した local/collector/ に移動します。付属の設定を -F で指定するため、Macの既存の ~/.ssh/config は変更されません。各VMで `sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` を実行して、SSH初回接続時の鍵の指紋と照合します。次をMacで実行します。

```bash
for h in scap-target01 scap-target02 scap-relay scap-db; do
  echo "=== $h ==="
  ssh -F ./ssh_config "$h" 'hostname -s; ip -br -4 a; mkdir -p ~/scaplab/incoming' || break
  scp -F ./ssh_config network.sh setup.sh lab.py test_lab.py report.sql "$h:scaplab/" || break
done
```

4台にコピーできたら手順3へ進みます。秘密鍵はMac上に残します。

## 3. 各VMのホスト名とネットワークを設定する

IPは設定済みです。各VMで `cd ~/scaplab` を実行し、`sudo firewall-cmd --state` で running を確認します。停止中の場合はVMコンソールからSSHの許可設定を確認してから `sudo systemctl enable --now firewalld` を実行します。

ens160 と ens256 がどちらも public ゾーンの場合も、宛先IPを限定して設定します。scap-target01 と scap-target02 で `ip -4 route get 192.0.2.133` を実行し、src が順に 192.0.2.131 と 192.0.2.132 であることを確認します。scap-relay で `ip -4 route get 192.0.2.134` を実行し、src が 192.0.2.133 であることを確認します。

以下のうち、該当する1行だけをそのVMで実行します。ホスト名、名前解決、firewalldをすでに手動で設定済みなら、確認だけで手順4に進めます。

```bash
sudo bash network.sh scap-target01
sudo bash network.sh scap-target02
sudo bash network.sh scap-relay
sudo bash network.sh scap-db
```

network.sh は指定された役割のIPが実際に付いていることを確認し、既存のNIC・IP・ルート・SSH設定を維持します。必要に応じてホスト名と /etc/hosts を設定し、relayとdbで該当NICのfirewalldゾーンに送信元と宛先の両方を絞ったTCP 8443番の許可を追加します。古いIPと名前が /etc/hosts に残っている場合は、競合する行を確認してから再実行します。既存の広い許可ルールは自動で削除しないので、次の想定と照合してください。

| 接続元 | 宛先 | ポート | 用途 |
|---|---|---|---|
| 管理Mac | 4台 | TCP 22 | SSH、初期ファイル交換 |
| 検査対象2台 | scap-relay | TCP 8443 | ポリシーGET、暗号化結果PUT |
| scap-relay | scap-db | TCP 8443 | 暗号化結果PUT |

SQLiteはscap-db内のローカルファイルです。DBポートを開放する必要はありません。各VMで次を確認し、SSHホスト鍵の指紋を控えます。

```bash
hostname -f
getent hosts scap-relay.lab.test scap-db.lab.test
ip -br a
ip route
sudo firewall-cmd --get-active-zones
sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

## 4. 各VMで鍵を生成し、検査基準を選ぶ

各VMの ~/scaplab で、そのVMに該当するブロックを1回だけ実行します。秘密鍵は /etc/scaplab/ の役割別ディレクトリに保持します。生成された public/ のファイルのSHA-256値を手順5で使います。

### scap-db

```bash
cd ~/scaplab
sudo dnf install -y sqlite
sudo bash setup.sh prepare scap-db
```

db.key が復号専用の秘密鍵です。db.crt が検査対象に配る暗号化用の公開証明書です。TLS用の鍵とは分けています。

### scap-relay

```bash
cd ~/scaplab
sudo bash setup.sh prepare scap-relay
```

### scap-target01 と scap-target02

```bash
cd ~/scaplab
sudo dnf install -y openscap-scanner scap-security-guide
rpm -q openscap-scanner scap-security-guide
DS=/usr/share/xml/scap/ssg/content/ssg-rhel9-ds.xml
oscap info "$DS"
PROFILE=xccdf_org.ssgproject.content_profile_e8
oscap info --profile "$PROFILE" "$DS"
```

ここでは動作確認用にEssential Eightを例示します。目的の基準が決まっていれば `oscap info` の一覧から完全なプロファイルIDを指定してください。対象間の比較には同じプロファイル、同じデータストリームのSHA-256を使います。利用できるプロファイルはパッケージの版に依存します。

```bash
ROLE=$(hostname -s)
sudo bash setup.sh prepare "$ROLE" "$DS" "$PROFILE"
cat "public/$ROLE.sha256"
```

初回は信頼できるRHELパッケージに含まれるXMLを配布元に登録します。以降、検査のたびにcurlで取得したXMLを検査対象の承認済みSHA-256と照合します。自動修復は行いません。外部のOVALデータは自動取得しないため、この例だけで最新の脆弱性監査を網羅することはできません。

## 5. 管理Macで公開ファイルを交換する

Macのターミナルで、生成した **exchange.sh があるフォルダ** に移動します。全VMで同じ一般ユーザーを使う想定です。SSH初回接続時の指紋を各VMで確認した値と照合してください。

```bash
bash exchange.sh 2
```

引数は検査対象の台数です。SSH接続には手順2と同じ ssh_config を使います。スクリプトはSCPで各VMの public/ を集め、SHA-256一覧を表示します。手順4のコンソール出力と照合して一致したときだけ yes を入力します。秘密鍵を public/ や共有フォルダに入れないでください。送付先は各VMの ~/scaplab/incoming/ です。

| 送付先 | 登録するファイル |
|---|---|
| 各検査対象 | scap-relay.crt、db.crt |
| scap-relay | scap-db.crt、各対象のTLS証明書、ポリシーXML、SHA-256 |
| scap-db | scap-relay.crt、各対象の署名検証用公開鍵、プロファイルID、SHA-256 |

## 6. サービスを起動する

各VMで `cd ~/scaplab` を実行してから次の順に進めます。

**scap-db**

```bash
sudo bash setup.sh activate scap-db
sudo systemctl status scaplab-scap-db --no-pager
sudo ss -lntp | grep 8443
```

**scap-relay**

```bash
sudo bash setup.sh activate scap-relay
sudo systemctl status scaplab-scap-relay --no-pager
sudo ss -lntp | grep 8443
```

**各検査対象**

```bash
ROLE=$(hostname -s)
sudo bash setup.sh activate "$ROLE"
sudo curl -q -fsS --noproxy '*' \
  --cacert "/etc/scaplab/$ROLE/peers/scap-relay.crt" \
  --cert "/etc/scaplab/$ROLE/tls.crt" --key "/etc/scaplab/$ROLE/tls.key" \
  "https://scap-relay.lab.test:8443/policy/$ROLE.xml" | sha256sum
sudo cat "/etc/scaplab/$ROLE/sha256"
```

2つのSHA-256が同じことを確認します。証明書エラーが出たら名前解決・時刻・公開証明書の配布先を確認してください。証明書検証は有効なままにします。

## 7. 手動で1回検査し、中央DBまで確認する

**各検査対象** で1台ずつ実行します。

```bash
ROLE=$(hostname -s)
sudo /usr/bin/python3 -I -B /usr/local/lib/scaplab/lab.py "$ROLE" scan
```

内部では次の処理を行います。

1. curlでポリシーをGETし、SHA-256を照合します。不一致なら停止します。
2. `oscap xccdf eval --profile "$PROFILE" --results result.xml policy.xml` を実行します。終了コード0と2を結果として扱います。2はfailまたはunknownを含む場合です。1などの実行エラーや空の結果は送信しません。
3. UUID、端末名、時刻、プロファイル、ポリシーのSHA-256、終了コードとXCCDF XMLをまとめます。OpenSSL CMSでAES-256-GCMにより暗号化し、共通鍵をDB用のRSA公開鍵で保護します。さらに検査対象固有の秘密鍵で暗号文に署名します。
4. 暗号文をローカルに保存してから `curl -T` でPUTします。scap-relayがディスクへ保存して成功を返した時点で、対象側の暗号文を削除します。`delivered to scap-relay` は中継先での受領を表します。

**scap-relay** で一時ファイルを見てから転送します。cron有効化前なら、2台検査後に .bin が2つあるのが目安です。

```bash
sudo ls -lh /var/lib/scaplab/scap-relay/
sudo -u scaplab /usr/bin/python3 -I -B /usr/local/lib/scaplab/lab.py scap-relay send
sudo ls -lh /var/lib/scaplab/scap-relay/
```

**scap-db** で署名検証、復号、プロファイル照合、DB登録を確認します。DBは最初の正常な結果で作られます。サービスがDBの保存を確定してからHTTP 201を返し、受信側が転送済みの暗号文を削除します。

```bash
cd ~/scaplab
sudo journalctl -u scaplab-scap-db -n 20 --no-pager
DB=/var/lib/scaplab/scap-db/audit.db
sudo -u scaplab sqlite3 -readonly "$DB" < report.sql
sudo -u scaplab sqlite3 -readonly "$DB" \
  'SELECT node, count(*), max(finished) FROM scans GROUP BY node;'
```

**合格条件** は両方のホスト名が表示され、最初の検査なら各1件、ルール別の集計も表示されることです。ルールのfailは検査対象に改善点があることを示します。判定内容はerror、unknown、notchecked、notapplicableも含めて確認します。ほぼ全件がnotapplicableの場合、OSとプロファイルの適合性を再確認してください。

report.sqlはUTCで最終検査時刻と受信時刻を表示します。MISSINGは未受信、LATEは最終検査から26時間超、CLOCK? は検査時刻が5分超未来、RECENTはそれ以外です。3台構成では2台目のMISSINGが想定されます。scansに元のXMLと署名付き暗号文、rulesに個々のルールIDと判定を保存します。

## 8. 障害時の動作を試す

cronを登録する前に専用の検証環境で行います。

1. scap-dbで `sudo systemctl stop scaplab-scap-db` を実行します。
2. scap-target01で手順7のscanを実行します。scap-relayでsendを実行すると失敗し、.binが残ります。
3. scap-dbで `sudo systemctl start scaplab-scap-db` を実行し、scap-relayで再度sendします。DB件数が1増え、対応する.binが消えれば正常です。
4. 必要なら別途、展開先で `python3 -B test_lab.py` を実行します。ローカルの一時鍵と模擬XCCDFだけで、相互TLS、署名検証、改ざん拒否、重複防止、SQLite登録をテストします。意図した拒否テストで400と403が出ます。最後にOKが表示されることを確認します。

## 9. cronを有効にする

**検査対象2台とscap-relay** の3台で実行します。scap-dbはsystemdサービスの待ち受けだけで動作します。

```bash
cd ~/scaplab
ROLE=$(hostname -s)
sudo systemctl enable --now crond
sudo bash setup.sh cron "$ROLE"
sudo cat "/etc/cron.d/scaplab-$ROLE"
```

- scap-target01は毎日02時10分、scap-target02は02時20分に検査します。時刻はVMの現地時刻です。
- 検査対象の未送信分と受信サーバの転送分は毎時03、08、13分以降5分間隔で再試行します。flockで同じVMでの処理の重複を防ぎます。手動試験はcronの時刻と重ならないようにします。
- GET失敗、検査失敗、暗号化失敗では新しい暗号文はできません。再送対象がないため、原因を修正後にscanを手動で実行します。電源OFFやMacのスリープ中に逃した定時検査も同様です。

ログ確認は各VMで行います。

```bash
ROLE=$(hostname -s)
sudo journalctl -t "scaplab-$ROLE" --since today --no-pager
sudo journalctl -u "scaplab-$ROLE" --since today --no-pager
sudo ls -lh "/var/lib/scaplab/$ROLE/"
```

最初のjournalctlはcron出力用、2つ目はrelay・dbのサービス用です。HTTP 400なら署名・鍵・プロファイル・XML、403なら送信元証明書とパス、500なら空き容量・所有者・DB状態を確認します。SELinuxの拒否は `sudo ausearch -m AVC -ts recent` で確認します。

## 10. 検証範囲と運用上の注意

- GETとPUTは自己署名の相手証明書を個別登録する相互TLS構成です。検査対象の署名鍵、DBの復号鍵、各VMのTLS鍵を分離します。TLS証明書の有効期間は365日です。鍵の更新・失効や保管は別途管理してください。
- 受信サーバが転送を止めた場合、中央DBでは未着になります。定期的にreport.sqlを確認し、未着・送信待ち・空き容量を監視してください。署名は端末の鍵で作られたことを示します。侵害された端末が虚偽の結果を生成するリスクは残ります。
- 1回の送信上限は32 MiBです。検査中は /run に作る専用一時ディレクトリとメモリに平文が存在します。DBには復号したXMLが残るので、DBとバックアップへのアクセス制限・保存期間・ディスク暗号化を決めてください。
- 検査基準の更新時は未送信分を先に取り込み、cronを一時停止します。新しいXMLとSHA-256、プロファイルIDを承認し、各検査対象の /etc/scaplab/ホスト短縮名/ の sha256 と profile、public/ 内の対応する .xml .sha256 .profile を更新します。手順5〜7をやり直してからcronを戻します。秘密鍵は維持します。
- このサンプルのHTTPサーバは閉じた検証環境向けの逐次処理です。本番公開は避け、運用時は本番用Webサーバ、受信量制限、監視・通知、改ざん耐性のある長期保存を設計してください。
- 作成時はMacのローカル環境で模擬XMLとOpenSSLを使って相互TLS・中継先とDBの受信処理・改ざん拒否・再送時の重複防止を確認しました。実際のRHEL 9、OpenSCAP、curl、cron、firewalld、systemdの組合せは手順6〜9で確認してください。

### 参照資料

- [Red Hat のRHEL 9設定監査とプロファイル選択](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/9/html/security_hardening/scanning-the-system-for-configuration-compliance-and-vulnerabilities_security-hardening)
- [oscap xccdf eval の終了コード](https://manpages.debian.org/testing/openscap-scanner/oscap.8.en.html)
- [curlのTLS証明書とアップロード](https://curl.se/docs/manpage.html)
- [OpenSSL CMSの暗号化](https://docs.openssl.org/3.0/man1/openssl-cms/)
- [PythonのHTTPサーバの適用範囲](https://docs.python.org/3/library/http.server.html)
