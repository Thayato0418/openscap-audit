#!/bin/bash
# Start locally in macOS Terminal. SSH and sudo read directly from the terminal.
set -eu
[[ -f "$(dirname "$0")/../collector/ssh_config" ]] || { echo "Run tools/configure.py first and use local/tools"; exit 1; }
umask 077
base=$(cd "$(dirname "$0")" && pwd)
state="$base/../work/scap-status"
if [[ ! -d "$base/../work" ]]; then state=$(mktemp -d); fi
mkdir -p "$state"
step=0
progress() {
  printf '%s %s\n' "$(date +%T)" "$1" >> "$state/progress"
  printf '\n%s\n' "$1"
}
trap 'code=$?; if [[ $code != 0 ]]; then progress "STOP step=$step code=$code"; fi' EXIT
run_stage() {
  step=$1
  host=$2
  progress "[$step/5] $host  $3"
  cmd=$(cat)
  ssh -F "$(dirname "$0")/../collector/ssh_config" -t -o StrictHostKeyChecking=yes -o ConnectTimeout=10 -o ServerAliveInterval=25 -o BatchMode=yes "$host" "set -euo pipefail
ROLE=\$(hostname -s)
[[ \$ROLE == $host ]] || exit 10
cd ~/scaplab
echo '22945c25d6cfd8684e7edfeaf71df25c374bcbc26e0f778b9de76f25977a0317  setup.sh' | sha256sum -c -
echo '772ac119e97496babab254f0866d939d726892b416de619705e54899934a2a27  /usr/local/lib/scaplab/lab.py' | sha256sum -c -
APP=/usr/local/lib/scaplab/lab.py
DIR=/etc/scaplab/\$ROLE
STATE=/var/lib/scaplab/\$ROLE
$cmd" </dev/tty
  progress "OK $host step=$step"
}
echo 'OpenSCAP 検証と定期実行の設定。各VMの sudo 認証はこの画面で行います。'
progress 'START'
run_stage 1 scap-relay '配布と受信の開始' <<'REMOTE'
sudo bash ./setup.sh activate "$ROLE"
for i in {1..15}; do
    if ss -lnt | grep -F '192.0.2.133:8443'; then break; fi
    sleep 1
done
systemctl is-active scaplab-scap-relay
ss -lnt | grep -F '192.0.2.133:8443'
REMOTE
for n in 2 3; do
  if [[ $n == 2 ]]; then t=scap-target01; else t=scap-target02; fi
  run_stage "$n" "$t" 'ポリシー検証、CIS検査、暗号化送信、cron登録' <<'REMOTE'
sudo bash ./setup.sh activate "$ROLE"
test "$(sudo cat "$DIR/sha256")" = EXPECTED_POLICY_SHA256
test "$(sudo cat "$DIR/profile")" = xccdf_org.ssgproject.content_profile_cis_server_l1
echo 'OpenSCAP 実行中。検査には数分かかる場合があります。'
sudo /usr/bin/flock -n "$STATE/job.lock" /usr/bin/python3 -I -B "$APP" "$ROLE" scan
if [[ ! -e "/etc/cron.d/scaplab-$ROLE" ]]; then sudo bash ./setup.sh cron "$ROLE"; fi
systemctl is-active crond
REMOTE
done
run_stage 4 scap-relay '暗号文の転送、DBの応答確認、cron登録' <<'REMOTE'
sudo -u scaplab /usr/bin/flock -n "$STATE/job.lock" /usr/bin/python3 -I -B "$APP" "$ROLE" send
if [[ ! -e "/etc/cron.d/scaplab-$ROLE" ]]; then sudo bash ./setup.sh cron "$ROLE"; fi
systemctl is-active crond
REMOTE
run_stage 5 scap-db 'SQLiteの保存確認' <<'REMOTE'
sudo -u scaplab sqlite3 -readonly -header -column "$STATE/audit.db" "SELECT s.node,s.finished,s.rc,r.result,count(*) AS rules FROM scans s JOIN rules r ON r.run=s.run WHERE s.run=(SELECT b.run FROM scans b WHERE b.node=s.node ORDER BY b.received DESC LIMIT 1) GROUP BY s.node,r.result ORDER BY s.node,r.result;"
count=$(sudo -u scaplab sqlite3 -readonly "$STATE/audit.db" "SELECT count(DISTINCT node) FROM scans WHERE node IN ('scap-target01','scap-target02') AND julianday(received)>julianday('now','-2 hours') AND length(xml)>0 AND EXISTS (SELECT 1 FROM rules WHERE rules.run=scans.run);")
[[ "$count" == 2 ]]
REMOTE
progress 'DONE 2件のホストの検査結果を確認しました。'
