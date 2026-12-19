# Codexへの構築依頼｜第1段階　Oracle Linux 9の子VM 3台で監査結果を収集する

[親VM・Codex CLI・KVM子VM 3台の構成図](OpenSCAP-UTM.png)（IPは例示）

あなたが現在動いているLinuxの親VMを構築管理サーバーとして使い、その中にKVM/libvirtで子VMを3台作成してください。監査対象でOpenSCAPを実行し、収集サーバーを経由して中央DBに結果が保存されるところまで実装・実機検証してください。作業計画の提示だけで終了せず、許可された範囲で構築を進めてください。

**この依頼は第1段階です。** 既存の構成図やリポジトリにあるRHEL 9の4台構成は参考です。今回は下記の3台だけを作成します。親VMは3台に含めません。監査対象2台目、Mac用Viewer、閲覧API、ユーザー管理、TCP 9443の開放は次の段階に残してください。

## 0. 着手時の判定と変更範囲（実機検証反映版）

まずこの指示書を最後まで読み、以下の条件で実行してください。第6節の試験は新規環境か、利用者が再試験を指定した環境だけで実施してください。

- 新規構築では、以下の修正を構築スクリプト、cronの生成元、試験コード、手順書に組み込んでから実行する。手修正を前提にしない。ビルドは親で単一のロックを取り、取得できなければ重複起動せず進行中のログを報告する。
- 既存環境では、最初に読み取り専用で構築プロセス、virsh、/root/scap1/complete、各VMのUUID、cron、DBを確認する。構築済みなら差分と再現用コードを整備し、明示的な反映指示がない限り稼働中の設定変更・再起動・障害試験を行わない。構築途中なら継続可能な工程を特定し、他の実行と競合させない。
- 親の ~/scap-work/ol9-kvm/ が実機に使った版。phase1/ は別作業で作った候補版なので差分を確認し、無条件に上書きしない。openscap-audit/ は取得済みソース。非公開リポジトリに接続できない場合は検証済みのローカルコピーを活用し、由来とコミットを記録する。
- 検証環境はMac mini M4 → UTM（Apple Virtualization）→ scap-host（OL10 ARM64、6 vCPU、10 GiB）→ KVM子VM。親の192.0.2.2、専用NAT scap1の198.51.100.0/24、GW .1、target .10、relay .11、DB .12 は文書用の例。実際の設定には使用しない。新規環境は第2節に従う。
- Codex CLIは公式の同一バージョンの一式を使用し、codex-code-mode-host と codex-exec-server の配置を確認する。ログイン確認に加え実際に uname -m を実行する。Codexの権限制限とホスト側の権限・通信障害を区別する。認証情報のコピーやサンドボックス解除を前提にしない。

## 1. 作成する子VM

| ホスト名 | OS | vCPU | メモリ | 仮想ディスク上限 | 役割 |
|---|---|---:|---:|---:|---|
| scap-target01 | Oracle Linux 9 Minimal | 2 | 2 GiB | 25 GiB | ポリシー取得、検査、暗号化、署名、送信 |
| scap-relay | Oracle Linux 9 Minimal | 1 | 2 GiB | 20 GiB | ポリシー配布、暗号文の一時保管、再送 |
| scap-db | Oracle Linux 9 Minimal | 2 | 2 GiB | 40 GiB | 署名検証、復号、SQLite保存、管理者向け集計 |

合計5 vCPU、6 GiB RAM、仮想ディスク上限85 GiBです。qcow2の可変容量を使い、親OS、ISO、ログ、DBの増加分も見積もってください。物理ホスト側の実容量と親VM内の仮想空き容量を区別してください。

## 2. 事前確認と構築の範囲

1. 親VMでOS、CPUアーキテクチャ、空きメモリ、ストレージ、既存経路、仮想ネットワーク、管理権限を調査してください。/dev/kvm の有無と利用可否を調べ、KVM関連ツールの導入後に virt-host-validate qemu と virsh -c qemu:///system list --all を確認してください。
2. 親でKVMが使用できない場合は、外側の仮想化設定に必要な対応を報告し、VM作成に依存しないコード整備・模擬試験を進めてください。既存のMac上のVM、物理サーバー、コンテナを代用しないでください。
3. ゲストには親のアーキテクチャに適合するOracle Linux **9** の正規イメージを使います。aarch64の親ならArm版、x86_64の親ならx86_64版です。親VMの導入に使ったOracle Linux 10のISOは子VMに使いません。入手元とチェックサムを確認し、利用できない場合は必要な媒体を具体的に報告してください。
4. 私が指定済みのIPがあれば優先します。未指定の場合は親内部だけで使う、既存経路と重ならない専用NATネットワークを選んでください。DHCP予約などで各IPを固定し、短縮名とFQDNで名前解決できるようにしてください。図のIP、NIC名、SSH設定をそのまま適用しないでください。
5. 既存のVM、ディスク、ネットワーク、SSH経路は維持してください。今回新規作成した資源をIDで管理し、再実行時にVM・鍵・cron・DBを作り直さないでください。初期化や既存データの削除は行わないでください。
6. 3台を1台ずつ自動導入してください。固有のMAC、machine-id、SSHホスト鍵を確認し、署名済みRPMの取得、時刻同期、Asia/Tokyo、SELinux Enforcing、firewalld、管理用SSHを設定してください。

7. ARM64ではOracle公式OL9 Minimalベースのqcow2、cloud-init、UEFI、virt-installを優先。公式SHA-256と照合してから独立した仮想ディスクを作る。OL10ではxorrisoを利用し、同一ホストのDNF処理を直列化する。署名確認を維持する。子のSSHホスト鍵は専用経路で取得・固定する。
8. /var/lib/libvirt/images が専用領域ならマウントとUUIDを確認し、未マウント時はルート領域に作成しない。新規構築時のみ空きの実バイト数で85 GiB＋10％（93.5 GiB）を判定する。95 GiB未満は注意表示。外側のMacの実空きは別に確認し、最大使用時の不足とDB増加を報告する。

## 3. 既存のソースを活用する

非公開リポジトリ https://github.com/Thayato0418/openscap-audit.git を取得してください。取得済みなら作業中の変更を保護して再利用してください。認証情報をチャットに貼るよう要求しないでください。

README.md、docs/OpenSCAP-Codex-build.md、collector/README.md、collector/lab.py、collector/setup.sh を確認してください。今回の台数、OS、対象範囲はこの依頼を優先してください。リポジトリを取得できない間も本書で進められる事前確認や実装を進めてください。

- VM作成とOS導入は、親VM内のLinuxで実行できるvirt-install、Kickstart、cloud-init等を使って自動化してください。
- tools/configure.py は2台目のIPとviewer_sourceを要求します。第1段階用に生成処理を分けるか、対象リストを可変化してください。ダミーのIPで穴埋めしないでください。
- collector/network.sh、report.sql、SSH設定、公開情報の交換、検査後の件数確認から第1段階の対象外ホストを除いてください。collector/exchange.sh は1台指定の処理を参考にし、Linux親で動くようにしてください。Mac用の.commandは使用しません。
- 従来の4台構成も残せるようにし、今回の変更はローカルで管理してください。GitHubへのpushは行いません。

## 4. 検査とデータの流れ

### scap-target01

- openscap-scanner、scap-security-guide、curl、openssl、cronie等を導入し、Oracle Linux 9用のデータストリームを確認してください。候補は /usr/share/xml/scap/ssg/content/ssg-ol9-ds.xml です。rpm -ql scap-security-guide と oscap info で実際のファイル、対応OS、利用可能なプロファイルIDを確認してください。
- 第一候補はCIS Oracle Linux 9 Level 1 Serverです。実在する場合のみ使います。見つからなければ、OL9のstandardプロファイルがある場合に限り、**収集経路の動作試験用**として使用して構いません。CIS未検証と明記し、CIS用の定期実行は有効にしないでください。どちらもなければ一覧を報告してください。RHEL用XMLへの自動切替は行いません。
- 承認したXMLをrelayに配置し、期待SHA-256とプロファイルIDを独立した管理経路からtargetとdbへ登録してください。
- 毎日02:10 JSTにrootのcronから起動します。curlで https://<relayのFQDN>:8443/policy/scap-target01.xml をGETし、相互TLS、HTTP 200、SHA-256、プロファイルを検証します。不一致なら検査を中止してください。
- oscap xccdf eval --profile "$PROFILE" --results "$RESULT" "$POLICY" で設定を検査します。自動修復は禁止します。終了コード0と2は有効な結果XMLを確認して収集し、その他の終了コードや空結果は実行障害として記録してください。
- 実行IDはUUIDで採番し、ホスト名、開始・終了時刻、プロファイル、ポリシーハッシュ、終了コードを結果XMLに添付してください。既存のlab.pyと互換性のある形式で、DB公開証明書によるCMS暗号化（AES-256-GCM、RSA-OAEP/SHA-256）を行い、その暗号文をtarget固有の署名秘密鍵で署名してください。
- 署名付き暗号文を永続キューに確定後、curlでrelayにPUTします。失敗時は保持して5分ごとに再送します。平文は権限を制限した一時領域にだけ置き、終了時に片付けてください。

### scap-relay

- targetからのHTTPS 8443だけを収集用に許可します。クライアント証明書で本人を識別し、その対象専用のポリシーGETと結果PUTを許可します。
- PUT /put/scap-target01-<パケット全体のSHA-256>.bin を受け付けます。サイズ、送信元、ファイル名、ダイジェストを検証し、暗号文を永続保存した後に200または201を返します。targetはこの応答後に自分のキューから当該ファイルを削除します。
- DB復号秘密鍵は置きません。同じパケットを5分ごとにdbのHTTPS 8443へ相互TLSでPUTします。DBコミット済みの応答を受けた後にだけrelayのキューから削除してください。

### scap-db

- relayからの相互TLS接続だけを収集用に許可します。targetの公開鍵で暗号文の署名を検証してからDB専用の秘密鍵で復号します。送信元、実行ID、プロファイル、ポリシーハッシュ、XML構造とルール結果を検証してください。
- /var/lib/scaplab/scap-db/audit.db にSQLiteで保存します。既存のscansとrulesのスキーマを維持し、原本XML、署名付きパケット、各SHA-256、実行情報、ルールIDと判定を同一トランザクションで登録してください。
- 同一実行IDかつ同一パケットの再送は登録済みとして正常応答し、二重登録を防ぎます。同一IDで内容が異なる場合は拒否します。コミット前に成功応答を返さないでください。
- 最新の検査日時、実行ID、プロファイル、合格・不合格・エラー・不明・未検査・対象外件数、不合格ルール一覧を表示する読み取り専用の管理者向けSQLを用意してください。

## 5. 共通の運用条件

- 許可する管理接続は親から各子VMのSSH 22です。収集経路はtarget → relay → dbに限定します。targetからdbへ直接送信しません。SQLiteはネットワークに公開しません。
- TLS鍵、署名鍵、復号鍵は用途ごとに発行し、秘密鍵は各生成元に保持します。接続先名と証明書SANを一致させ、curl -k等の検証無効化は使いません。
- relayとdbの待受は専用の非特権OSユーザーとsystemdで常駐させます。cronはflockで多重起動を防止します。日時はUTC保存、JST表示です。
- 実行IDとパケットハッシュでログを追跡できるようにします。秘密情報や監査XML本文を構築ログ、チャット、Gitに残さないでください。

## 6. cron生成と自動転送の受入条件

### 恒久設定

- setup.sh の cron 生成処理に反映し、実機と生成結果を比較する。/etc/cron.d/scaplab-scap-target01 と /etc/cron.d/scaplab-scap-relay は root:root、0644、末尾改行あり、restorecon 適用。crondを有効化して起動する。専用ユーザーはnologinを維持し、ログイン用ホームの作成を前提にしない。
- scan は新規GET・照合・監査・暗号化・署名・PUTを実行する。send はキューの転送だけを行う。両者を混同しない。対象とrelayの両方で send を毎時03、08、…、58分に登録する。ロックは役割ごとに共用する。
- **relayのcronに必ずHOMEを明示する。** 過去に「ERROR chdir failed (/home/scaplab)」で送信前に失敗した。/var/lib/scaplab/scap-relay はscaplab所有、0700とし、実行ユーザーでcd・書き込み・ロック取得ができることを検証する。次の内容を生成する。

```cron
SHELL=/bin/bash
HOME=/var/lib/scaplab/scap-relay
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
3-58/5 * * * * scaplab set -o pipefail; /usr/bin/flock -n /var/lib/scaplab/scap-relay/job.lock /usr/bin/python3 -I -B /usr/local/lib/scaplab/lab.py scap-relay send 2>&1 | /usr/bin/logger -t scaplab-scap-relay
```

対象の恒久設定例。最後のscan行はoscap infoでOL9 CIS Level 1 Serverの存在を確認し、そのプロファイルを実際に選択した場合に限り生成する。standard のときは行ごと省く。

```cron
SHELL=/bin/bash
HOME=/var/lib/scaplab/scap-target01
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
3-58/5 * * * * root set -o pipefail; /usr/bin/flock -n /var/lib/scaplab/scap-target01/job.lock /usr/bin/python3 -I -B /usr/local/lib/scaplab/lab.py scap-target01 send 2>&1 | /usr/bin/logger -t scaplab-scap-target01
10 2 * * * root set -o pipefail; /usr/bin/flock -n /var/lib/scaplab/scap-target01/job.lock /usr/bin/python3 -I -B /usr/local/lib/scaplab/lab.py scap-target01 scan 2>&1 | /usr/bin/logger -t scaplab-scap-target01
```

### 実際のcronによる確認

1. check.sh や retry-check.sh の手動実行とは別に自動試験を実装する。開始前にDBの既存UUIDとキュー、時刻同期を記録する。新規ラボに限り、専用の一時cronファイルで10分間隔のscanを最大2回だけ実行する。期限と実行回数を制限し、失敗・中断・再起動時も残留しないようにする。既存のscanと二重登録しない。恒久設定は変更しない。
2. この試験中は scan、send、check.sh の手動起動を禁止。次の実際のcron周期まで待ち、各実行を以下の証拠で照合する。監査時間によっては次の5分枠にずれる。CMD/CMDENDやsystemdのStartedだけで成功にしない。
   - target の /var/log/cron または journalctl -u crond でscan起動。実行UUID、ポリシーSHA-256、XMLのSHA-256、暗号文のSHA-256を記録する。
   - relay の journalctl -u scaplab-scap-relay で対象からのGET 200とPUT 201を確認。journalctl -t scaplab-scap-relay でcronによる delivered to scap-db を確認する。
   - DB の journalctl -u scaplab-scap-db で同一暗号文のPUT 201とcommitted、SQLiteで同一UUID・packet_sha256が1件、送信キューが解消したことを確認。UTC時刻をJSTに統一する。実行前の古い登録を合格に使わない。
3. 障害試験ではDB受信停止中の実際のsend周期で暗号文が残ることを確認し、サービス復旧後に手動送信せず次のsendで登録・削除されることを確認する。復旧用タイマーと終了時処理を用意する。同一パケットの重複試験は自動試験と分離する。
4. 失敗時は最初に journalctl -t CROND、/var/log/cron、HOME、所有権、SELinux、flock競合を確認する。未送信の暗号文は消さない。手動転送で成功しても自動試験の合格扱いは禁止。
5. 一時設定だけを撤去し、全cronと再起動後のサービスを再確認する。利用者が既に設定した10分間隔のscanは勝手に削除せず、残存と容量リスクを報告する。10分間隔は1日144回。SQLiteの実測サイズと空き容量から増加量を見積もる。履歴削除は行わない。

### 完了条件と報告

次を実施し、合格・不合格・未実施を証拠とともに日本語で報告してください。

1. 3台が同時起動し、OS、CPU種別、固有ID、SSH、名前解決、時刻同期、通信制限が正しい。
2. 実際にtargetでOpenSCAPを実行し、GETから暗号化、PUT、中継、復号、SQLite登録まで1件以上が到達する。実行IDと判定別件数が送信側とDBで一致する。
3. DB受信サービスを一時停止した試験でrelayに暗号文が残り、再開後に再検査なしで到達する。同じパケットの再送でDB件数が増えない。
4. 証明書なし、ポリシーハッシュ不一致、署名不一致の試験で不正な結果を登録しない。異常試験には隔離したテストデータを使用する。
5. cronの短縮試験と再起動後のサービス確認を行う。試験用の時刻設定は元に戻し、CISが使えない場合は新規の日次監査を有効化しない。利用者設定の扱いは第6節に従う。
6. 親VMで再実行できる単一の構築コマンド、設定例、3台の構成図、実IPとFQDNの一覧、手動検査・DB照会・再送・ログ確認コマンド、試験結果を保存し、パスを提示する。

構築に必要な権限、ISO、認証、容量等に不足があれば、依存しない作業を進めた上で、人の対応が必要な点だけをまとめて知らせてください。実機試験と模擬試験は区別してください。

参考資料　[Oracle Linux 9でのXCCDFプロファイル確認と検査](https://docs.oracle.com/en/operating-systems/oracle-linux/9/oscap/oscap-CheckingComplianceWithOSCAP.html)

成果物には親VM・Codex・KVM・子VMの構成図、再現用一括コマンド、実機試験のJST時系列、プロファイルと未評価範囲、cronの最終設定、DBの確認用SQLを含める。手動、実cron、模擬の結果を分け、外部ELSA OVALを取得しなかった場合はその旨も明記する。
