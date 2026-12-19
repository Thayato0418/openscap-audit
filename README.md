# OpenSCAP Audit

RHEL 9の検査対象2台でCIS Level 1 Serverの設定監査を行い、署名付きの暗号文を中継し、中央DBに検査履歴を蓄積する検証用システムです。MacのViewerで担当範囲の検索、履歴比較、CSV出力ができます。

![RHEL 9の監査構成例](docs/OpenSCAP-architecture.png)

## どこから始めるか

| 目的 | 参照先 |
|---|---|
| Oracle Linux 9の子VM 3台をCodex CLIで構築する | [第1フェーズの構築指示書（UTM・KVM・cronの実機試験）](docs/OpenSCAP-Phase1-OracleLinux9.md) |
| RHEL 9の4台構成を別環境のCodexに依頼する | [コピーして使える依頼文](docs/OpenSCAP-Codex-prompt.md) |
| 構築前に環境設定・設計・受入試験を確認する | [詳細設計・構築指示書](docs/OpenSCAP-Codex-build.md) |
| 既存のRHEL 9 VMで手動構築する | [収集手順](collector/README.md) と下記の環境設定 |
| Viewerの権限や運用を確認する | [Viewer運用手順](docs/OpenSCAP-Viewer-guide.md) |
| 構成図を編集する | [draw.io](docs/OpenSCAP-architecture.drawio) / [SVG](docs/OpenSCAP-architecture.svg) |

このリポジトリには検証用の収集処理、閲覧API、Macアプリのソース、テスト、手順書が入っています。構築指示書には仮想基盤による自動化や追加の受入条件も含みます。実際のVM作成コードは基盤ごとに用意してください。

## 構成

| ホスト | 役割 |
|---|---|
| scap-target01 / 02 | 02:10 / 02:20 JSTにcronで起動。相互TLSでXMLを取得し、ハッシュ照合、OpenSCAP検査、暗号化、署名、PUTを実施 |
| scap-relay | TCP 8443でポリシー配布と受信。暗号文を保持して5分ごとに転送 |
| scap-db | TCP 8443で署名検証・復号・SQLite登録。TCP 9443で認証付きViewer APIを提供 |
| 管理Mac | SSHによる管理とViewerからのHTTPS接続 |

Adminは担当対象だけ、Super Adminは全対象を閲覧・CSV出力できます。例ではadmin01が01、admin02が02、soc01が両方を担当します。アカウント変更は中央DBの管理者CLIに限定します。

## 環境設定

図とソースの `192.0.2.0/24` は例示用です。実機設定、証明書、パスワード、監査結果は同梱していません。以下は4台と管理Macを使う構成です。リポジトリのルートで実行します。

1. `cp environment.example.json environment.local.json` で設定を複製します。
2. 4台のIP、DBから見たMacの送信元、ドメイン、DBのNIC、SSHユーザー、Mac上の鍵のパスを編集します。秘密鍵の中身は記入しません。DBのfirewalldゾーンは `public` を想定しています。
3. `python3 tools/configure.py` を実行します。VMには接続せず、環境別のコピーをGit管理外の `local/` に作ります。すでに存在するときは上書きしません。再生成時は証明書などを残したまま既存ディレクトリをリポジトリ外の保護された場所に退避してください。
4. 生成された `local/collector/README.md` に従い、OS準備から鍵交換・手動検査・DB登録・cron設定まで進めます。初回SSH接続時は各VMのコンソールで確認したホスト鍵と照合します。

通常の手動構築では `policy_sha256` は空欄のままです。各targetで承認済みXMLを検証してハッシュを登録します。両台で同じ承認済みハッシュを事前指定した場合のみ、補助用の `local/tools/OpenSCAP-setup.command` を有効にします。これは公開ファイルの交換とDB受信開始が完了した後に、relay起動・実検査・cron設定を行うスクリプトです。手動構築と重複実行しないでください。

## Viewerの導入

2台の結果がDBに届いたことを確認後、scap-dbに `acl`、`sqlite`、OpenSSL 3、scrypt対応のPython 3を用意します。管理Macから以下を実行します。

```bash
cfg=local/collector/ssh_config
ssh -F "$cfg" scap-db 'mkdir -p ~/scaplab/viewer-v2'
scp -F "$cfg" local/viewer/server/* scap-db:scaplab/viewer-v2/
bash local/tools/setup-viewer.command
```

管理者がターミナルで初期パスワードを設定します。サーバーが表示する証明書のSHA-256指紋を控え、次の出力と照合してください。

```bash
scp -F local/collector/ssh_config scap-db:/usr/local/lib/scapviewer/viewer.der local/viewer/mac/viewer.der
openssl x509 -inform DER -in local/viewer/mac/viewer.der -noout -fingerprint -sha256 -dates
```

一致したらSwiftのビルド環境があるMacでアプリを作成します。

```bash
bash local/viewer/build.sh
open "local/viewer/stage/OpenSCAP Viewer.app"
```

## ローカル試験

Python 3、OpenSSL 3、scryptを使い、一時的な鍵と模擬データで試験します。ループバック通信が必要です。実機のDBやアカウントには接続しません。

```bash
python3 -B collector/test_lab.py
python3 -B viewer/tests/check.py
```

Macでは必要に応じてGUIを試験できます。テストウィンドウが自動で開閉するので、実際のパスワードは入力しないでください。

```bash
mkdir -p viewer/qa
swiftc -D QA viewer/mac/Main.swift -o viewer/qa/ViewerTest
python3 -B viewer/tests/check.py --gui
```

## 運用上の注意

閉域の小規模検証用です。外部公開は想定していません。DBには復号済みXMLが保存され、書き出したCSVはログアウト後も残ります。バックアップやアクセス権限は別途管理してください。構成を共有するときはGitの追跡対象だけを渡し、生成済みの `local/` や実環境設定を含めないでください。
