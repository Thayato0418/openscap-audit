#!/bin/bash
set -eu
[[ -f "$(dirname "$0")/../collector/ssh_config" ]] || { echo "Run tools/configure.py first and use local/tools"; exit 1; }
cd "$(dirname "$0")"
umask 077
echo 'OpenSCAP Viewer 認証設定（scap-db）'
echo '最初に OS管理者 の sudo 認証を行い、その後に各Viewerアカウント専用のパスワードを入力してください。'
echo '15～128文字。アカウントごとに異なるパスワードを設定してください。'
echo start > deploy-status
trap 'code=$?; echo "exit=$code" >> deploy-status' EXIT
ssh -F ../collector/ssh_config -tt -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=30 scap-db '
set -e
cd ~/scaplab/viewer-v2
echo "VIEWER_MANIFEST_SHA256  SHA256SUMS" | sha256sum -c -
sha256sum -c SHA256SUMS
sudo /bin/bash ./deploy.sh
'
echo '完了しました。このウインドウは閉じて構いません。'
