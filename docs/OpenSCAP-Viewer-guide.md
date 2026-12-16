# OpenSCAP Viewer 2.0 運用手順

対象は管理Macと、RHEL 9の仮想マシン4台で構成した検証環境です。

## 閲覧する

1. 管理Macで「OpenSCAP Viewer.app」を開き、Viewer用のユーザーIDとパスワードを入力します。macOSでローカルネットワークへの接続を求められた場合は、このアプリに許可します。
2. 右上のIDとロール、上部のサーバー名を確認します。ログイン時に最新データを取得します。再取得は「DBから更新」または ⌘R です。
3. 「監査結果」は初期状態で最新の不合格だけを表示します。全判定が必要な場合は「すべて」を選びます。「検査履歴」では対象ごとに最大30回分を参照できます。
4. 「CSV出力」または ⌘S で絞り込みに一致した全ページの行を保存できます。ファイルは平文です。閲覧者の交代前に「ログアウト」または ⌘L を押してください。

| ユーザーID | ロール | 閲覧・CSV出力の範囲 |
|---|---|---|
| admin01 | Admin | scap-target01 |
| admin02 | Admin | scap-target02 |
| soc01 | Super Admin | 登録済みの全対象。現在はscap-target01とscap-target02 |

両ロールとも監査記録の編集、削除、アカウントの管理はできません。Adminの担当は中央DB側で指定します。将来監査対象を増やす際は、サーバー側の authlib.py の INVENTORY も更新します。

## 認証と接続

- 閲覧は管理Mac（192.0.2.1）から scap-db（192.0.2.134）の HTTPS 9443 に接続します。DB自身からの動作確認も許可しています。収集用の相互TLS 8443、仮想マシンの管理用SSH 22は独立しています。
- Viewerは専用のサーバー証明書を照合します。ログイン後のBearerトークンは15分で失効します。アプリはパスワード、トークン、取得した監査結果をファイルに保存しません。旧版の自動キャッシュは読み込みません。利用者が保存したCSVや過去のコピーは、Viewerのログアウト後も残ります。
- パスワードは個別のソルト付きscryptでハッシュ化します。5分以内に同一IDで5回、または同一送信元で30回ログインに失敗すると一時的に認証を制限します。5分待ってから再試行してください。
- APIはロールと割り当てを照合し、SQLで対象を制限します。サービス用OSユーザー scapview は監査DBを読み取れます。復号用の秘密鍵にはアクセスできません。SQLite自体にユーザー別の行制限はありません。SSH・sudo権限、管理MacのOSログイン、CSV保存先は別途管理してください。
- 無効化やパスワード変更後、以前のトークンはAPIで拒否されます。アプリは通常30秒ごとにセッションを再確認します。表示済みの情報や書き出し済みのファイルを遠隔で消去する機能はありません。

## アカウント管理

サーバー管理者がMacから次のコマンドで一覧を確認します。

```bash
ssh -t scap-db 'sudo /usr/local/sbin/scapview-users list'
```

変更が必要なときだけ、SSHで scap-db に入り、該当する行を個別に実行します。以下の admin03 と soc02 は操作例です。パスワードはターミナルの入力欄で15〜128文字を2回入力します。利用者ごとに別の値を使います。

| 操作 | scap-db でのコマンド例 |
|---|---|
| 担当管理者を登録 | `sudo /usr/local/sbin/scapview-users set admin03 admin scap-target01` |
| 全体閲覧者を登録 | `sudo /usr/local/sbin/scapview-users set soc02 super_admin` |
| パスワード再設定 | `sudo /usr/local/sbin/scapview-users password admin03` |
| 無効化 | `sudo /usr/local/sbin/scapview-users disable admin03` |

既存IDに対する `set` は権限とパスワードを再設定し、有効化します。無効のままパスワードだけ変える場合は `password` を使用します。

## 障害時の確認

```bash
ssh scap-db 'systemctl is-active scap-viewer && systemctl is-enabled scap-viewer'
ssh -t scap-db 'sudo journalctl -u scap-viewer --since today --no-pager -n 50'
ssh scap-db 'openssl x509 -inform DER -in /usr/local/lib/scapviewer/viewer.der -noout -dates -fingerprint -sha256'
```

ログの read は取得、export はCSV保存前の権限確認です。export の成功はローカルへの保存完了を保証しません。401は未認証・期限切れなど、403は許可されない要求、429は試行回数制限、503はサービス内部のエラーです。

公開証明書は環境ごとに取得し、期限前に更新してください。証明書の切り替え時には対応するDERファイルでMacアプリを再ビルドし、再配布します。手順は[トップページ](../README.md)を参照してください。
