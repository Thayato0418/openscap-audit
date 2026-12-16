# Codex向け構築指示書｜RHEL 9 仮想マシン4台によるOpenSCAP監査システム

この文書を受け取ったCodexへ。あなたは新環境の構築担当です。仮想基盤上に新規VMを4台作り、OS導入、ネットワーク、監査処理、暗号化中継、中央DB、認証付きMac用Viewerの実装と動作確認まで行ってください。設計の説明だけで完了にしないでください。元の環境やソースコードへの接続は不要です。

**最初の作業**は、以下の設定欄と利用可能な仮想基盤の照合です。変更対象、足りない値、既に実行できる工程を日本語で簡潔に報告し、準備できた工程から実行してください。ユーザーが後から渡したIP等は設定に取り込み、その時点までの作業を引き継いでください。

## 1. 環境ごとの設定欄

この節のYAMLを作業ディレクトリの `inventory.yml` に取り込み、以後はそのファイルを唯一の設定元にします。未記入の `null` は未確定です。秘密情報はここに書きません。ユーザーはこの欄の編集、別ファイルの提供、チャットでの追記のいずれでも指定できます。

```yaml
project: openscap-audit
environment: validation
platform:
  provider: null              # 例 vSphere、Proxmox VE、KVM。実環境で判定
  connection_ref: null        # 承認済みの接続プロファイル名
  placement: null             # サイト、クラスタ、ホスト、プロジェクト、フォルダ等
  storage: null               # データストアまたはストレージプール
  network: null               # ポートグループ、仮想ネットワーク、VLAN等
  vm_name_prefix: ""          # 同名回避が必要なら仮想基盤上の表示名だけに付加
os:
  family: RHEL
  major: 9
  arch: null                  # x86_64 または aarch64
  image_ref: null             # 正規ISOまたは一般化済みテンプレートの識別子
  image_checksum: null        # ISOの場合は信頼済み配布元のSHA-256
  repo_source: null           # CDN、Satellite、内部ミラー、DVD等
  subscription_ref: null      # 必要な場合のみ組織の登録手段を参照
  timezone: Asia/Tokyo
network:
  domain: null                # VMのDNSサフィックス
  prefix_length: null         # IPv4のプレフィックス長
  gateway: null               # 閉域で不要なら none
  dns_servers: null           # 配列。閉域で不要と確認した場合は []
  ntp_servers: null           # 配列または組織標準の時刻同期設定
  addressing: static          # static または dhcp_reservation
  name_resolution: null       # dns または hosts
  ssh_sources: null           # Codex実行元・踏み台・管理端末の送信元CIDR配列
  viewer_sources: null        # DB側で観測する閲覧端末の送信元CIDR配列
access:
  admin_user: null            # OS管理用の一般ユーザー名
  ssh_public_key_ref: null    # 登録を許可された公開鍵の参照先
  jump_host_ref: null         # 踏み台が必要な場合のみ
  mac_build_ref: null         # 使用可能なMacまたは社内macOSビルド環境
  viewer_endpoint: null       # 未指定ならDBのFQDN。Macから解決可能にする
nodes:
  scap-target01: {role: target, ipv4: null, vcpu: 2, ram_gib: 4, disk_gib: 40, cron: "10 2 * * *"}
  scap-target02: {role: target, ipv4: null, vcpu: 2, ram_gib: 4, disk_gib: 40, cron: "20 2 * * *"}
  scap-relay:    {role: relay,  ipv4: null, vcpu: 2, ram_gib: 2, disk_gib: 40}
  scap-db:       {role: db,     ipv4: null, vcpu: 2, ram_gib: 4, disk_gib: 80}
audit:
  profile: xccdf_org.ssgproject.content_profile_cis_server_l1
  data_stream: /usr/share/xml/scap/ssg/content/ssg-rhel9-ds.xml
  collect_port: 8443
  viewer_port: 9443
  retry_cron: "3-58/5 * * * *"
  packet_limit_mib: 32
  policy_limit_mib: 128
  stale_hours: 26
  history_per_host: 30
  session_seconds: 900
viewer_accounts:
  admin01: {role: admin, nodes: [scap-target01]}
  admin02: {role: admin, nodes: [scap-target02]}
  soc01:   {role: super_admin, nodes: []}   # 全登録対象。roleで判定
operations:
  alert_destination_ref: null
  backup_destination_ref: null
  retention_days: null        # 保存期間が決まるまで自動削除しない
```

### 未確定値の扱い

- 読み取りを許可された基盤情報、既存の管理規約、IPAM、DNS、提供済みの回答を先に確認します。利用できる情報を再質問しません。仮想基盤の認証、配置先、IP、ネットワーク、利用可能な資源の割当を推測しません。
- IP未指定でも、基盤の確認、容量見積もり、IaC・OS自動導入ファイルの作成、アプリ実装、模擬データでの試験を進めます。配置先と資源の使用が確定していれば、仮想NIC未接続でのVM作成も可能です。割当が決まるまで実ネットワークへ接続しません。
- 不足情報は一度にまとめ、今の工程に必要な値と後で入力できる値を分けます。例として「4台分のIP、プレフィックス、ゲートウェイ、DNS、ドメイン、管理元とViewer接続元」を一括で聞きます。パスワードや秘密鍵の貼り付けは求めません。
- IPとFQDN、ファイアウォール、証明書SAN、Viewerのホスト一覧、接続先URL、テスト期待値、構成図は設定から生成します。旧環境のIP、NIC名、ユーザー名、証明書、秘密鍵、サブスクリプションIDは使いません。必須値が未確定、重複、範囲外、空の許可リストの場合、依存する変更は適用しません。
- VMは新規4台が対象です。既存VM・共有ネットワーク・DNSゾーン・既存FWルールを一括変更しません。同名VMがある場合は作業台帳と基盤固有IDを照合し、今回作成したVMだけ再利用します。無関係な既存VMの停止、削除、再インストールは行いません。

### 推奨する実行順序

| 段階 | 作業 | 次に進む条件 |
|---|---|---|
| A | 基盤調査・設定検証・資源の見積もり | 作成先と使用可能資源が確定 |
| B | 新規VM作成・OS導入・通信制御 | 4台を管理でき、相互の識別と時刻同期が正常 |
| C | コード配置・鍵生成・ポリシー登録 | 公開情報を両端で照合済み |
| D | db受信とrelay起動・手動検査 | 両targetの記録とルール件数をDBで照合済み |
| E | Viewer API・管理CLI・Macアプリ | 3ユーザーの担当範囲と権限外拒否を確認 |
| F | cron定期実行・障害試験・引き渡し | 第10節の試験結果と第12節の成果物を提出 |

依存しない開発や模擬試験は並行して進めます。たとえばMacの準備待ちでも、サーバー側のcron試験は進めてください。

## 2. 完成形と通信経路

検査対象は自分自身を検査します。検査対象から中央DBに直接送る経路は設けません。中継機に復号鍵を置かず、中央DBだけが監査結果を復号します。管理用SSH、機械間の相互TLS、閲覧者の認証をそれぞれ分離します。

```mermaid
flowchart LR
  subgraph V["新環境の RHEL 9 VM"]
    T1["scap-target01<br/>cron 02:10"]
    T2["scap-target02<br/>cron 02:20"]
    R["scap-relay<br/>ポリシー配布・暗号文キュー"]
    I["scap-db<br/>署名検証・復号・登録"]
    S[("SQLite<br/>audit.db")]
    A["scap-db 上の Viewer API<br/>認証・対象制限"]
    T1 -->|"mTLS 8443 GET / PUT"| R
    T2 -->|"mTLS 8443 GET / PUT"| R
    R -->|"mTLS 8443 PUT"| I
    I -->|"トランザクション"| S
    A -->|"読み取り専用"| S
  end
  M["管理Mac<br/>OpenSCAP Viewer"] -->|"HTTPS 9443 ログイン・Bearer"| A
  O["管理者・Codex"] -.->|"SSH 22 各VM"| V
```

図のDB受信、SQLite、Viewer APIはすべて同じ `scap-db` VM内に配置します。GETの応答でXMLがtargetに戻ります。矢印は接続を開始する方向です。

| 接続元 | 宛先 | 許可する通信 | 用途・条件 |
|---|---|---|---|
| 管理元・踏み台 | 4台 | TCP 22 | SSH公開鍵、管理元のみに限定 |
| 2台のtarget | relay | TCP 8443 | curlによる自機のポリシーGET、暗号文PUT。相互TLS |
| relay | db | TCP 8443 | 暗号文の転送PUT。相互TLS |
| 指定の閲覧端末 | db | TCP 9443 | Viewer専用HTTPS。サーバー証明書検証とユーザー認証 |
| 各VM | 承認済みの基盤サービス | 必要な宛先とポートのみ | DNS、NTP、OS登録、リポジトリ等。環境に合わせて確定 |

SQLiteのネットワーク公開、targetからdbの8443への直接接続、relayからViewer APIへのアクセスは許可しません。外部公開や全送信元へのポート開放で疎通問題を回避しません。複数NICやNATがあれば実際の送信元・受信NICを記録します。

## 3. 仮想基盤からの構築

### 3.1 作業の再現性と配置

1. 仮想基盤の種別と使用可能な公式API・CLI、既存の自動化方式を調べます。既存のIaC規約があれば従います。なければ基盤対応のIaCまたはCLIラッパーと、Ansible等の再実行可能なOS設定を作成します。別環境のMacに依存するパスやコマンドは組み込みません。
2. VM名、タグ、作成先、ネットワーク、ストレージ、イメージ、台数、予約容量、変更対象の一覧を適用前に出します。初期案は合計8 vCPU、14 GiB RAM、200 GiBの仮想ディスクです。ホスト空き容量、バックアップやスナップショットの余裕も確認します。
3. 同じRHEL 9マイナーバージョンとアーキテクチャで4台を最小構成から導入します。正規ISO＋Kickstart、または承認済みの一般化イメージを使います。ISOのチェックサム、起動方式、NIC・ディスクのドライバー、ゲストエージェントを基盤に合わせます。OS導入後はインストールメディアを外し、ディスク起動を確認します。
4. 各VMのID、MAC、ディスクID、NIC、IP、FQDN、作成日時を台帳に保存します。初回設定と再実行を区別し、既存の鍵・DB・パスワードを自動再生成しません。管理対象に差分がなければ2回目の適用でVM追加やサービス再起動が起きないようにします。
5. OS管理者は一般ユーザー＋公開鍵＋必要なsudo権限とします。初回のSSHホスト鍵は基盤コンソール等の信頼できる経路で照合します。接続を維持したまま別セッションで再接続を試験してから、管理経路の制限を確定します。

### 3.2 OS・ネットワークの検査

- 各VMに短縮名＋ドメインのFQDNを設定します。NetworkManagerの接続名とデバイス名を取得し、MACと基盤のポート割当を照合して対象NICを選びます。原則1台1NIC。追加NICを使う場合も全IPと経路の重複を確認し、複数の意図しないデフォルトルートを作りません。
- DNSを使わない構成では、4台の `/etc/hosts` に「IPv4 FQDN 短縮名」の管理ブロックを冪等に追加します。元のlocalhostや管理外エントリーは保持します。Mac側もViewer接続先を解決できるようにします。IPv4確認には `getent ahostsv4` を使います。
- VMごとのmachine-id、SSHホスト鍵の指紋、MAC、仮想基盤UUID、登録時のRHSM consumer IDが重複していないことを確認します。一般化はテンプレート作成時または新規VMの初回起動中に行います。運用中の既存ホストに一括で初期化コマンドを実行しません。
- Red Hat CDNまたはSatelliteを使う場合はVMごとに登録を確認します。登録表示だけで成功とせず、BaseOS・AppStreamのメタデータ取得と必要RPMの導入を試します。403やconsumer削除時は該当新規VMの登録状態と組織設定を調べます。閉域なら承認済みの内部ミラー等を使います。
- SELinuxはEnforcing、firewalld、chronyd、sshdを有効化。targetとrelayはcrondも有効化します。時刻を同期し、保存時刻はUTC、cronと画面は設定タイムゾーンに統一します。変更後に再起動して設定が残ることを確認します。

| 適用先 | 配置するパッケージ・機能 |
|---|---|
| 全VM | python3、openssl、curl、openssh-server、firewalld、chrony、util-linux、policycoreutils、CA証明書 |
| target 2台 | openscap-scanner、scap-security-guide、cronie |
| relay | cronie、HTTPS受信処理 |
| db | sqlite、acl、Pythonのsqlite3・ssl・hashlib.scrypt、HTTPS受信処理とViewer API |

実際のRHEL提供パッケージ名を確認し、既存のcurl実装が必要機能を備える場合はそのまま使います。FIPS等の制約で暗号方式が使えない場合は、制約を解除せず影響と代案を報告します。

各VMで次を確認し、結果は秘密情報を除いて台帳に記録します。登録方式に依存する確認は適用対象だけで行います。

```bash
hostname -f
cat /etc/redhat-release
uname -m
ip -br address
ip route
nmcli -f NAME,DEVICE,TYPE connection show --active
timedatectl
chronyc tracking
getenforce
sudo firewall-cmd --get-active-zones
sudo firewall-cmd --list-all-zones
sudo dnf repolist --enabled
sudo dnf makecache --refresh
openssl version
curl --version
```

firewalldでは実際のゾーンを調べ、送信元・宛先IP・TCPポートを絞ったルールを設定します。既存の広い許可、IPv6、別NIC、基盤側セキュリティグループも確認し、意図した送信元以外が通らないことをテストします。runtimeとpermanent双方を検証します。

## 4. ファイル配置・鍵の設計

同じホスト上で実行する権限と、別ホストに渡す情報を次の通り分けます。

| 場所 | 実行主体・アクセス範囲 |
|---|---|
| `/usr/local/lib/scaplab/` | root所有の収集コード。サービスは書き込み不可 |
| `/etc/scaplab/<短縮名>/` | 収集設定、TLS鍵、用途別の鍵、信頼済み相手の公開情報 |
| `/var/lib/scaplab/<短縮名>/` | targetはroot、relayとdbは各VMのログイン不可ユーザー `scaplab` が所有 |
| `/var/lib/scaplab/scap-db/audit.db` | 受信サービスのみ書き込み。Viewerは専用ACLで読み取りのみ |
| `/usr/local/lib/scapviewer/` | root所有のAPI・認証・集計コード |
| `/etc/scapviewer/` | root管理のアカウント台帳、Viewer専用TLS鍵と証明書 |
| `/usr/local/sbin/scapview-users` | 中央DB上の管理者用CLI。rootだけがアカウントを変更可能 |

秘密鍵は使用先で生成します。root専用なら0600、サービスが必要な場合はrootと専用グループのみ0640。設定ディレクトリ0750、キュー0700、作成時umask 0077を基本とします。ViewerのOSユーザー `scapview` は `scaplab` グループに加入させません。監査DBへの親ディレクトリ通過権とDB読み取り権だけを与え、復号鍵とキューの参照、DB書き込みができないことを実行ユーザーで検証します。

### 4.1 鍵の用途と配布先

| 生成元 | 秘密情報の用途 | 配布する公開情報 |
|---|---|---|
| 各target | 個別mTLSクライアント鍵、別の結果署名鍵 | クライアント証明書をrelayへ、署名検証公開鍵をdbへ |
| relay | target向けTLSサーバー認証、db向けmTLSクライアント認証 | サーバー証明書を各targetへ、クライアント証明書をdbへ |
| db | 収集TLSサーバー鍵、別の結果復号鍵、別のViewer TLSサーバー鍵 | 収集証明書をrelayへ、暗号化用公開証明書を各targetへ、Viewer用公開証明書をMacへ |

- 既存の内部PKIが使える場合はその規約で発行します。閉域検証でPKIがない場合は用途別に自己署名証明書を発行して相手を個別登録します。RSA 3072ビット、SHA-256、有効期限365日を初期案とし、TLSは1.2以上。接続に使うDNS名またはIPをSANに含め、用途に合うEKUを設定します。
- 初期の公開情報は検証済みSSH等で配布し、発行元と配布先でSHA-256指紋を照合します。相互TLSは信頼チェーンと登録済み証明書の対応を確認して送信元を特定します。URL上のホスト名だけで認可しません。curlの `-k`、証明書検証の無効化は不可です。
- 秘密鍵、平文の結果、パスワード、トークンをGit・IaC出力・構築ログ・納品ZIPに混入させません。必要な公開証明書のみ配布物に含めます。VMイメージにも生成済みの秘密鍵を焼き込みません。

## 5. 検査と暗号化の実装

### 5.1 ポリシーの初期登録

両targetで承認済みRPMに含まれるRHEL 9用データストリームを調べます。選択する基準は **CIS Red Hat Enterprise Linux 9 Level 1 Server** です。実際の版に指定IDが存在することを確認し、見つからない場合は自動で別基準へ切り替えません。

```bash
rpm -q openscap-scanner scap-security-guide
DS=/usr/share/xml/scap/ssg/content/ssg-rhel9-ds.xml
PROFILE=xccdf_org.ssgproject.content_profile_cis_server_l1
oscap info --profile "$PROFILE" "$DS"
sha256sum "$DS"
```

1. 元のXML、RPMの版、プロファイルID、SHA-256を記録し、2台で同じ基準を使うことを確認します。
2. 承認済みXMLをrelayへ配置します。targetごとにGET用パスを設けます。配布ファイルはroot管理でサービスから読み取り専用にします。
3. targetとdbに対象ごとの期待SHA-256とプロファイルIDを管理経路から配ります。検査時にrelayが返すハッシュだけで信頼を決定しません。
4. ポリシー更新時は検査の新規起動を止め、未送信分を取り込み、旧版を控え、新版を照合してから切り替えます。1台で試験後に残りへ展開し、旧版と新版の履歴を区別します。

### 5.2 収集用HTTP契約

| 待受 | メソッドとパス | 認証・正常応答 |
|---|---|---|
| relay:8443 | `GET /policy/{node}.xml` | 証明書に対応する自機のXMLだけ200 |
| relay:8443 | `PUT /put/{node}-{sha256}.bin` | 自機の暗号文を永続キューに保存後201、同一再送は200でも可 |
| db:8443 | `PUT /put/{node}-{sha256}.bin` | relay証明書のみ。署名・内容を検証し、コミット後201、同一再送は200 |

`node` はインベントリ登録済みの短縮名、`sha256` は最終パケット全体の小文字16進64桁です。完全一致でパスとメソッドを判定します。ファイル名に任意パスを受け付けず、クエリ指定や余分なパスを拒否します。PUTは単一のContent-Length必須、**1バイト以上32 MiB以下**とし、受信バイト数とダイジェストを照合します。Transfer-Encodingとの併用、過大データ、タイムアウト、欠損を拒否します。

### 5.3 targetの1回の処理

rootのcronから起動するスクリプトを実装します。手動起動も同じコードを通します。以下は既定値による処理の例です。実装ではポートとサイズ上限を設定から生成します。変数は台帳から生成したroot管理の設定と実行時の一時ディレクトリから取得し、エラー処理・ロック・後始末を実装してください。

```bash
# Bash。未定義変数は事前検査し、作業領域は /run 配下に0700で作成
set -euo pipefail
umask 077
opts=(-q -fsS --proto '=https' --connect-timeout 10 --max-time 180
      --cacert "$RELAY_TRUST" --cert "$CLIENT_CERT" --key "$CLIENT_KEY")
code=$(curl "${opts[@]}" --max-filesize 134217728 -o "$POLICY_FILE" \
  -w '%{http_code}' "https://${RELAY_FQDN}:8443/policy/${NODE}.xml")
[[ "$code" = 200 ]]
[[ "$(sha256sum "$POLICY_FILE" | cut -d' ' -f1)" = "$EXPECTED_SHA256" ]]
oscap info --profile "$PROFILE" "$POLICY_FILE" >/dev/null
rc=0
timeout 7200 oscap xccdf eval --profile "$PROFILE" \
  --results "$RESULT_FILE" "$POLICY_FILE" > /dev/null || rc=$?
[[ "$rc" = 0 || "$rc" = 2 ]]
[[ -s "$RESULT_FILE" ]]
```

- GETにはcurlを使います。リダイレクトに追従せず、承認済みサイズ上限を取得時と取得後に検証します。接続失敗、ハッシュ不一致、プロファイル不在では検査しません。古いXMLへの無断フォールバックもしません。
- 検査前にUUID v4の実行IDと開始時刻を採番します。終了コード0と2はXMLの内容を検証して登録対象とします。2は不合格・不明の判定を含み得ます。1、タイムアウト、破損XML、空結果は処理障害として通知します。自動修復オプションは使いません。
- 平文の作業領域は成功・失敗・シグナル時に片付けます。実行ログにXML本文を出しません。キューへ保存するのは暗号化済みの最終パケットだけです。

### 5.4 暗号文と署名の形式

別実装でも送受信できるよう、次の順序とバイト列で統一します。独自の暗号アルゴリズムは実装せずOpenSSLのCMS等を使います。

```text
meta       = JSON {node, run, profile, policy, started, finished, rc}
plaintext  = UTF8(compact_JSON(meta)) || LF || XCCDF結果XMLの元バイト列
ciphertext = CMS AuthEnvelopedData のDER形式の暗号文
signature  = RSA PKCS#1 v1.5 / SHA-256 で ciphertext 全体に署名
packet     = Base64(signature, 改行なし) || LF || ciphertext
filename   = node || "-" || lowercase_hex(SHA256(packet)) || ".bin"
```

`policy` は承認済みXMLのSHA-256、`run` はUUID文字列、`started` と `finished` はUTCのRFC 3339、`rc` は整数です。JSONは1行とし、最初のLFだけを境界として分割します。

結果はAES-256-GCMで暗号化し、セッション鍵をdb専用のRSA公開鍵でOAEP・SHA-256を使って包みます。暗号化後に各targetの署名鍵で署名します。実環境のOpenSSLで、模擬データの暗号化から復号・照合までを最初に試験してください。引数の例を示します。

```bash
openssl cms -encrypt -binary -outform DER -aes-256-gcm \
  -recip "$DB_ENCRYPTION_CERT" -keyopt rsa_padding_mode:oaep \
  -keyopt rsa_oaep_md:sha256 -in "$PLAIN" -out "$CIPHER"
openssl dgst -sha256 -sign "$NODE_SIGNING_KEY" -out "$SIGNATURE" "$CIPHER"
```

### 5.5 送信・中継・障害時の動作

1. targetは同じファイルシステム上の一時ファイルに書き、ファイル同期、原子的なrename、親ディレクトリ同期を経てキューに確定します。直後にcurlの `--upload-file` でrelayにPUTします。GETと同じ証明書検証、タイムアウト、HTTPコード照合を行います。
2. relayはクライアント証明書とnodeの一致、サイズ、パケットハッシュを確認します。復号せず同じ方法で保存してから応答します。targetはrelayの保存成功200または201を確認して自分のキューから削除します。この時点ではDB登録完了と記録しません。
3. relayは5分ごとに未送信分を走査し、relay用証明書でdbへ同一バイト列をPUTします。dbのコミット成功200または201を確認した場合だけ当該キューを削除します。
4. ネットワーク障害、受信側停止、タイムアウト、5xxでは暗号文を保持して再送します。継続する入力不正、署名拒否、同一IDの内容不一致は隔離し、原因とダイジェストを記録します。認証・証明書エラーは管理者に通知し、検証の無効化や自動廃棄をしません。
5. 再送時は再暗号化・再採番しません。1件の失敗が後続を止めないようにします。送信中の重複受信、応答喪失、プロセス異常終了でも同じパケットを安全に扱えることを試験します。

## 6. 中央DBでの検証と保存

### 6.1 受信処理

1. mTLSでrelayを確認後、URLのnodeに対応する登録済み署名検証公開鍵を選びます。パケット先頭の署名を厳密にBase64復元し、暗号文の署名を検証します。署名が正しい場合だけ、db秘密鍵でCMS復号し、認証タグの照合成功を確認します。
2. メタデータのnodeとURL、UUID、時刻の順序、rc、プロファイルID、ポリシーハッシュを照合します。XMLのDTD・外部実体・外部参照を無効にし、入力サイズと処理時間を制限します。XCCDFの名前空間を扱い、TestResultが1件、profileのidref一致、rule-resultが1件以上、各判定にIDと結果があることを確認します。
3. 受信時刻はdb側で計測します。元の結果XML、署名付きパケット、各SHA-256、ルール別判定を1トランザクションで登録します。SQLはプレースホルダーで実行します。検証失敗時に部分登録しません。

### 6.2 最小スキーマ

初回のみスキーマを作成し、後続の更新はバージョン付きマイグレーションとします。SQLiteファイルはローカル永続ディスクに置きます。

```sql
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS scans (
  run TEXT PRIMARY KEY NOT NULL,
  node TEXT NOT NULL,
  started TEXT NOT NULL,
  finished TEXT NOT NULL,
  received TEXT NOT NULL,
  profile TEXT NOT NULL,
  policy_sha256 TEXT NOT NULL,
  rc INTEGER NOT NULL CHECK(rc IN (0,2)),
  xml_sha256 TEXT NOT NULL,
  packet_sha256 TEXT NOT NULL,
  xml BLOB NOT NULL,
  signed_packet BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS rules (
  run TEXT NOT NULL REFERENCES scans(run),
  rule TEXT NOT NULL,
  result TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS rules_run ON rules(run);
CREATE INDEX IF NOT EXISTS scans_recent ON scans(node, finished DESC, received DESC, run DESC);
```

各接続で必要なPRAGMAとロック待ち時間を設定します。実行IDが既存ならパケットSHA-256を比較します。一致は登録済みとして成功、不一致は409として拒否します。ルール行を二重登録しません。複数インスタンスの同じルールIDは元XMLの件数を維持します。

ViewerはSQLiteの `mode=ro` と `PRAGMA query_only=ON` を使用します。稼働中に更新を反映できる読み方にし、DBを静的ファイルとして配布しません。DB本体には復号後のXMLが残ります。ディスクとバックアップの暗号化、保存期間、閲覧可能なOS管理者を明記します。

## 7. 実行スケジュールとサービス

| VM | 起動方式・実行ユーザー | 処理 |
|---|---|---|
| scap-target01 | cron、root、毎日02:10 | GET、検査、暗号化、署名、キュー、即時PUT |
| scap-target02 | cron、root、毎日02:20 | 同上 |
| 各target | cron、root、毎時03分から5分ごと | 残存キューの再送 |
| scap-relay | systemd、scaplab | `scaplab-scap-relay.service` で8443待受 |
| scap-relay | cron、scaplab、毎時03分から5分ごと | dbへ転送 |
| scap-db | systemd、scaplab | `scaplab-scap-db.service` で8443待受 |
| scap-db | systemd、scapview | `scap-viewer.service` で9443待受 |

- `/etc/cron.d/scaplab-<短縮名>` にユーザー欄付きで出力します。SHELL、PATH、実行ファイルの絶対パス、ログ出力先、末尾改行、所有者root・0644を確認します。検査・手動実行・再送は同一ホストの `flock -n` で競合を防ぎ、ロックによる未実行を記録します。
- 待受は対象の内部IPへ限定し、起動順はnetwork-online後、自動起動、失敗時再起動、UMask=0077、NoNewPrivileges、書き込み先限定とします。SELinux拒否は監査ログと必要なラベルを調査します。永続設定で対処し、無効化しません。
- 先にDBとrelayを起動し手動で2台分の実データを通します。成功後に定期検査を有効化します。OS再起動後にサービスとcronの動作を再確認します。

## 8. Viewerの認証と権限

### 8.1 権限表

| ユーザー | ロール | 閲覧・履歴・検索・CSV | 監査結果の変更 | Viewerユーザー管理 |
|---|---|---|---|---|
| admin01 | Admin | scap-target01のみ | 不可 | 不可 |
| admin02 | Admin | scap-target02のみ | 不可 | 不可 |
| soc01 | Super Admin | 登録済みの全対象 | 不可 | 不可 |
| OS管理者 | dbのsudo | Viewerの利用には別途Viewerアカウントが必要 | Viewer経由では不可 | db上のCLIのみ |

**Super AdminはSOC向けの全体閲覧者です。** ユーザー管理やOS管理の権限を付与しません。OS管理者はサーバーの権限で直接DBを扱えるため、運用者の管理経路は別に統制します。

Adminの許可集合は有効な登録対象と本人の割当の積集合です。空集合、未定義ロール、未登録ユーザー、無効ユーザーは拒否します。明示的に `super_admin` のときだけ全登録対象を許可します。ブラウザーやアプリが送るロール、任意のnode指定は信用しません。

### 8.2 ログインとセッション

- HTTPSでユーザーIDとパスワードを受け、サーバー側で検証します。Viewer用の認証情報をOS、SSH、mTLSと共有しません。既定パスワードは設けません。承認済みシークレット管理または管理者の非表示入力で、各ユーザー固有の15〜128文字を設定します。
- 検証環境はscrypt（N=131072、r=8、p=1、個別のランダムな16バイト以上のソルト、出力32バイト）を基準にします。使用可否とメモリ消費を実機で測定し、比較は定時間で行います。未登録IDも同様の計算を行い、失敗メッセージは共通にします。
- 同一IDで5分間に5回、または送信元で5分間に30回失敗した場合は一時制限し、429と再試行目安を返します。試験には専用のテストIDを使い、本利用者をロックしません。
- 暗号学的乱数32バイト以上の不透明なBearerトークンを発行します。サーバーはそのダイジェスト、ユーザーID、期限、アカウントの改訂IDを保持します。有効期限は発行から15分、延長なし。ログアウトで失効させ、無効化・パスワード変更・担当変更時は旧セッションを次のAPI要求から拒否します。
- メモリ上のセッションを使う場合は単一プロセスで管理し、再起動時は再ログインとします。並行処理ではロックと同時実行数制限を設けます。複数ワーカー構成ではセッションと試行回数の状態を共有します。
- 認証台帳は監査DBと分離します。例として `/etc/scapviewer/accounts.json` をroot:scapview 0640で管理し、管理CLIから排他制御・原子的置換で更新します。APIサービスは読み取りのみです。

### 8.3 API契約

| メソッド・パス | 要求 | 正常応答 |
|---|---|---|
| `POST /v1/login` | JSONのuser、passwordだけ | 200、token、expires_in、user、role、nodes |
| `GET /v1/session` | Bearer | 200、本人のuser、role、nodes |
| `GET /v1/results` | Bearer | 200、本人情報と許可範囲のaudit |
| `POST /v1/export` | Bearer | 200、CSV保存直前の権限再確認。保存完了を意味しない |
| `POST /v1/logout` | Bearer | 200、当該トークン失効 |

認証後は `Authorization: Bearer <token>` を使用します。未認証・期限切れは401、認証済みの権限外・未対応の対象指定や管理要求は403、形式違反は400、内部処理不能は503とします。レスポンスに `Cache-Control: no-store` を指定します。認証情報をURLやログに残しません。アカウント変更用のHTTP APIは実装しません。

`audit.inventory` は許可対象の短縮名からIPへの対応表、`audit.scans` は各対象の直近30回、`audit.metadata` は当該結果に現れるルールIDをポリシーSHA-256ごとにまとめたタイトル・重要度・CCEです。scansの各要素にはrun、node、開始・終了・受信、profile、policy_sha256、xml_sha256、rc、順位、ルールIDと判定の配列を含めます。XML本文、署名付きパケット、認証台帳、担当外の件数や名前は返しません。

SQLでは許可対象を先に絞り、対象別の順位を計算します。次は2台分の例です。`IN` のプレースホルダー数だけを許可件数に合わせ、値はバインドします。許可対象が空ならSQLを実行しません。ルールやメタデータもこの検索で許可された実行IDだけから取得します。

```sql
WITH recent AS (
  SELECT run,node,started,finished,received,profile,policy_sha256,xml_sha256,rc,
         ROW_NUMBER() OVER (
           PARTITION BY node ORDER BY finished DESC,received DESC,run DESC
         ) AS position
  FROM scans WHERE node IN (?,?)
)
SELECT * FROM recent WHERE position <= ? ORDER BY node,position;
```

### 8.4 サーバー管理者用CLI

次の操作を実装し、管理者向け手順書に記載します。以下は操作仕様です。ACCOUNT_IDには操作対象のユーザーIDを設定し、各行を個別に扱います。試験のために実利用者を無効化しないでください。

```bash
sudo /usr/local/sbin/scapview-users list
sudo /usr/local/sbin/scapview-users set admin01 admin scap-target01
sudo /usr/local/sbin/scapview-users set admin02 admin scap-target02
sudo /usr/local/sbin/scapview-users set soc01 super_admin
sudo /usr/local/sbin/scapview-users password "$ACCOUNT_ID"
sudo /usr/local/sbin/scapview-users disable "$ACCOUNT_ID"
```

パスワードは引数にせず非表示で2回入力させます。listにハッシュやソルトを表示しません。setは指定した権限を設定して有効化し、passwordは無効状態を維持します。初期構築の再実行で既存アカウントを上書きしません。初期パスワードが未設定なら無効状態を維持し、管理者が端末から設定できる手段を用意します。

## 9. Mac用Viewer

1. Swift、AppKit、WKWebView等で日本語GUIの `OpenSCAP Viewer.app` を作成します。接続先は設定から生成し、公開証明書または内部CAを正しく検証します。閉域の自己署名方式では専用証明書の一致、期限とSANの検証を行います。証明書更新時の再配布手順を用意します。
2. 起動時はユーザーID・パスワード入力だけを表示します。ロール選択欄は置きません。ログイン直後と「DBから更新」で認証済みAPIからデータを取得します。SSH、sudo、SQLiteファイルの直接コピーは使いません。
3. 右上にID・ロール・更新・ログアウトを表示します。担当対象だけのサーバーカード、IP、検査日時、合格率、合格・不合格・エラー件数、重要度「高」の不合格件数、未着・遅延表示を実装します。未登録の結果は「未受信」と表示し、合格率0%と区別します。
4. 初期表示は最新の不合格です。合格・全件・未判定の切替、サーバー・重要度での絞り込み、タイトル・ID・CCE検索、並べ替え、ページ送り、詳細、各対象の直近30回の履歴と前回差分を用意します。前回比較は同一対象で直前のprofileとポリシーハッシュが両方一致するときだけです。
5. 合格率は `100 × pass / (pass + fail)` で小数1桁、分母0は「—」。error、unknown、notcheckedはエラー・未判定にまとめ、notapplicable、notselectedは別に集計します。その他の値も元の判定を保持します。
6. CSVは認可済みで現在の条件に合う全ページを対象とし、履歴画面では履歴を出力します。UTF-8、列名付き、引用符・改行のエスケープ、表計算での数式解釈対策、保存権限0600を実装します。保存前に再認証状態を確認し、保存先選択中に失効・交代した場合は中止します。保存後のCSVが平文であることを明示します。
7. トークンはアプリのメモリ内だけに保持し、WebViewやローカルストレージへ渡しません。非永続セッションを使い、リダイレクト、外部ページ遷移、任意スクリプト読み込みを禁止します。取得結果は文字列として安全に描画します。
8. 30秒ごとにセッションを再確認します。ログアウト、期限切れ、無効化、利用者交代、セッション確認不能時は旧データ、検索語、詳細画面、CSV候補を破棄し、遅延応答で復活しないようにします。終了時はログアウトを試みます。
9. インフラ内にMacがない場合も、Swiftソース、ビルドスクリプト、新環境の接続設定、公開証明書、Mac側の起動・試験手順を納品します。API試験とGUIの模擬試験を可能な範囲で先行し、macOS上でのビルドや接続確認が済んでいない場合は明示します。別方式のViewerへ無断で変更しません。

## 10. 試験と合格条件

以下をチェックリストとして使います。各項目に「合格・不合格・未実施・対象外」、実施日時、対象、期待値、実測値、証跡の保存先を付けてください。失敗時は原因を切り分け、修正して再試験します。異常系は新規検証VMか隔離したテスト用データで行い、実利用者や既存システムに影響を与えません。

| ID | 試験 | 合格条件 |
|---|---|---|
| T01 | 基盤とOS | 新規4台。割当、ホスト名、IPv4、経路、時刻、識別子、リポジトリ、再起動後の状態が設計どおり |
| T02 | 通信制御 | 許可した経路だけが接続可能。targetからdbの8443、許可外端末から9443は接続不可 |
| T03 | mTLSと配布 | 両targetで自機XML取得成功。証明書なし・別対象のXML要求・他機名でのPUTは拒否 |
| T04 | 検査前の照合 | テスト用のハッシュ不一致ではoscapが起動せず、エラーが記録される |
| T05 | 実検査 | 2台で実際にoscapを実行。0と2の処理を確認。異常終了の模擬試験で成功扱いにならない |
| T06 | 暗号化と署名 | 模擬データの復号結果が元と一致。改変・署名不一致・未登録対象は登録されず、relayに平文・復号鍵がない |
| T07 | 中継停止と復旧 | テスト中の一時停止時にtargetが保持し、復旧後は再検査なしで到達 |
| T08 | DB受信停止と復旧 | relayに暗号文が残り、復旧後の再送でコミット。200/201確認後のみキューが消える |
| T09 | 冪等性 | 同じパケットを再送しても検査・ルール件数が不変。同一runで異なる正規テストパケットは拒否 |
| T10 | DB照合 | 両実行IDについて、node、profile、ポリシーSHA-256、XMLのSHA-256、各判定件数が送信側と一致 |
| T11 | OS権限 | scapviewはDB読み取り成功、DB書き込み・復号鍵読み取り・アカウント変更は不可 |
| T12 | 未認証・失効 | 未認証、ログアウト後、期限切れ、無効化後、権限変更後の旧トークンは401。模擬時計で期限も試験 |
| T13 | 3人の権限 | admin01は01だけ、admin02は02だけ、soc01は両方。API生応答・一覧・履歴・詳細・CSVで担当外情報なし |
| T14 | 権限外操作 | 任意node追加とユーザー管理要求は全員拒否。ログイン試行制限もテスト用台帳で確認 |
| T15 | GUIとCSV | soc01からadmin02への切替、保存先選択中の失効、検索・絞込・全ページのCSV行数、アプリ再起動後の未ログインを確認 |
| T16 | cronと復旧 | 手動実行のほか、実際にcrondから2台の検査・転送が始まり、DBに到着することを確認。ロック時の二重起動なし |
| T17 | 再適用 | 構築処理を再実行してもVM、鍵、アカウント、cron、FW、DB行の重複や消失なし |
| T18 | バックアップと復元 | 隔離先で復元したDBの整合性と件数が一致。実稼働DBを上書きしない |

翌日の定刻を待てない場合は、新規VM上で一時的に近い時刻に変更してcron経由の実行を試し、終了後に元の時刻へ戻します。復元を確認し「短縮試験」と「本来の定刻実績」を区別します。記録にはrunとダイジェストを用い、認証情報や結果全文を出しません。

DB照合に使う読み取り専用SQL例です。全対象の実行状況を確認するのはサーバー管理者に限定します。未着の検出はこの結果とインベントリの差分から行います。

```sql
WITH latest AS (
  SELECT node,run,finished,received,rc,profile,policy_sha256,xml_sha256,
         ROW_NUMBER() OVER (
           PARTITION BY node ORDER BY finished DESC,received DESC,run DESC
         ) AS rn
  FROM scans
)
SELECT s.node,s.run,s.finished,s.received,s.rc,s.profile,s.policy_sha256,s.xml_sha256,
       COUNT(r.rule) AS total,
       SUM(CASE WHEN r.result='pass' THEN 1 ELSE 0 END) AS passed,
       SUM(CASE WHEN r.result='fail' THEN 1 ELSE 0 END) AS failed
FROM latest s LEFT JOIN rules r ON r.run=s.run
WHERE s.rn=1
GROUP BY s.node,s.run
ORDER BY s.node;
```

## 11. 運用・復旧の設計

- ログはjournald等に集約します。収集側は対象名、実行ID、処理段階、判定コード、ハッシュ、再送回数を記録します。Viewer側は日時、送信元、ユーザーID、ログイン・取得・出力認可・ログアウト、結果を記録します。Authorizationヘッダー、パスワード、平文XMLは記録しません。
- 未着、最終検査終了から26時間超、キュー最古時刻と件数、ディスク使用率、証明書期限、サービス停止、認証失敗を可視化します。初期警告値は滞留15分、ディスク80%、証明書残り30日です。通知先が未指定ならローカルの確認コマンドとログを用意し、外部に送信しません。
- 最初の実データで1件の保存サイズと処理時間を計測します。1日あたりの件数・保存日数・XMLと暗号文の両方・索引・バックアップを含めて容量を再見積もりします。Viewerの30回表示上限でDBの履歴を削除しません。
- SQLiteのオンラインバックアップ機能等で整合したコピーを作り、暗号化し、復元試験を行います。鍵は組織の鍵管理方法で別保管します。復号・署名鍵の更新では未処理パケットと旧履歴の検証に必要な旧鍵を考慮し、切替前にキューを確認します。
- 失敗時は新規の検査起動を止め、キューとDBを保全し、直前の正常設定・コードへ戻します。証明書・ポリシー・設定の組を揃えて復旧し、手動試験後に再開します。VMの削除、ディスク初期化、既存DBの巻き戻しは自動実行しません。
- これは閉域の検証環境です。中央DBとrelayは各1台で単一障害点です。署名は侵害済みtargetが生成する虚偽の結果を排除できません。本番化時は冗長化、組織の認証基盤、監査証跡の別保管、復旧目標、負荷試験について残課題を提示します。

## 12. 納品物と完了報告

作業ディレクトリに以下を揃えます。名称は基盤の規約に合わせて変更しても構いません。秘密情報、実データ、状態ファイルは配布物から除外します。

```text
openscap-audit/
  README.md                  再構築の入口、前提、実行順序、確認方法
  inventory.example.yml      未記入用の設定ひな形
  inventory.yml              実環境用。アクセス制限し、配布対象外
  infra/                     VM定義、OS自動導入、配置計画、差分確認
  deploy/                    ネットワーク、パッケージ、公開情報配布、サービス、cron
  collector/                 target、relay、dbのコードとDBマイグレーション
  viewer/server/             API、認証処理、管理CLI、systemd
  viewer/mac/                GUIソース、ビルド手順、公開証明書、配布物
  tests/                     模擬データ、単体・結合・権限・復旧試験
  docs/architecture.md       全体構成図、IP台帳、通信表、鍵の配布表
  docs/operations.md         日常確認、ユーザー管理、対象追加、鍵・ポリシー更新
  docs/recovery.md           障害別の切り分け、バックアップ、復元、切り戻し
  evidence/acceptance.md     T01〜T18の結果と未実施理由
```

最終報告は日本語で、次の順にまとめます。

1. 実際に構築したVM、基盤ID、FQDN、IP、OSバージョン、稼働中サービス、構成図。
2. 2台それぞれの最新検査日時、実行ID、合格・不合格・エラー件数、DB到着時刻。監査の不合格と構築の失敗を区別します。
3. Viewerの起動先、3ユーザーの権限確認結果、管理者用CLI、次回のcron実行予定。
4. テストの合否、実機と模擬の区別、再現可能な確認コマンド、成果物の絶対パス。
5. 未確定事項、当初案からの変更、未実施工程と理由、再開に必要な最小限の入力。秘密情報は記載しません。

**完了の判断**は、2台の実検査が暗号化中継を経てDBに格納され、権限ごとの結果をViewerで確認でき、再送と重複防止が実証されたことです。不足環境で検証できない項目が残れば「一部完了」とし、実装済み・検証済み・未実施を分けてください。

## 13. 実装時の参照先

導入先のRHEL、OpenSSL、curlのバージョンとローカルのマニュアルを優先し、環境固有の差異を記録します。

- プロファイルの確認と検査方法は [Red Hat Enterprise Linux 9 セキュリティ強化ガイド](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/9/html/security_hardening/scanning-the-system-for-configuration-compliance-and-vulnerabilities_security-hardening) を参照します。
- `xccdf eval` の終了コードは [oscap(8)](https://manpages.debian.org/testing/openscap-scanner/oscap.8.en.html) と対象VMの `man oscap` で確認します。
- クライアント証明書、サーバー検証、PUTの指定は [curl マニュアル](https://curl.se/docs/manpage.html)、暗号化と復号は [OpenSSL CMS](https://docs.openssl.org/3.0/man1/openssl-cms/) を参照します。
- パスワードの保存方式は [OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)、各要求の認可とテストは [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) を参照します。
