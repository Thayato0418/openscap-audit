#!/bin/bash
set -euo pipefail
umask 077
[[ $(hostname -s) == scap-db && $EUID == 0 ]]
cd "$(dirname "$0")"
app=/usr/local/lib/scapviewer
config=/etc/scapviewer
state=/var/lib/scaplab/scap-db
[[ -s "$state/audit.db" ]]
[[ $(firewall-cmd --get-zone-of-interface=ens160) == public ]]
if ! id scapview >/dev/null 2>&1; then
  useradd --system --user-group --no-create-home --shell /usr/sbin/nologin scapview
elif [[ ! -f "$app/api.py" ]]; then
  echo 'Unexpected existing user: scapview'; exit 1
fi
install -d -m 0755 "$app"
install -d -m 0750 -g scapview "$config"
install -m 0644 api.py auditdata.py authlib.py validate.py "$app/"
install -m 0755 manage.py "$app/"
install -m 0644 scap-viewer.service /etc/systemd/system/
if [[ ! -e /usr/local/sbin/scapview-users ]]; then ln -s "$app/manage.py" /usr/local/sbin/scapview-users; fi
if [[ ! -s "$config/viewer.key" ]]; then
  openssl req -x509 -newkey rsa:3072 -nodes -days 365 -sha256 -subj '/CN=scap-db.lab.test' \
    -addext 'basicConstraints=critical,CA:FALSE' -addext 'keyUsage=critical,digitalSignature,keyEncipherment' \
    -addext 'extendedKeyUsage=serverAuth' -addext 'subjectAltName=DNS:scap-db.lab.test,IP:192.0.2.134' \
    -keyout "$config/viewer.key" -out "$config/viewer.crt"
fi
chgrp scapview "$config"/viewer.{key,crt}
chmod 0640 "$config"/viewer.{key,crt}
openssl x509 -in "$config/viewer.crt" -outform der -out "$app/viewer.der"
chmod 0644 "$app/viewer.der"
openssl x509 -in "$config/viewer.crt" -noout -fingerprint -sha256
setfacl -m u:scapview:--x "$state"
setfacl -m u:scapview:r-- "$state/audit.db"
runuser -u scapview -- test -r "$state/audit.db"
if runuser -u scapview -- test -w "$state/audit.db"; then exit 2; fi
if runuser -u scapview -- test -r /etc/scaplab/scap-db/db.key; then exit 2; fi
/usr/bin/python3 -I -B "$app/manage.py" init
restorecon -R "$app" "$config" /etc/systemd/system/scap-viewer.service
systemctl daemon-reload
systemctl enable scap-viewer.service
systemctl restart scap-viewer.service
for i in {1..10}; do
    if ss -lnt | grep -F '192.0.2.134:9443'; then break; fi
    sleep 1
done
systemctl is-active scap-viewer.service
/usr/bin/python3 -I -B "$app/validate.py"
rule='rule family="ipv4" source address="192.0.2.1/32" destination address="192.0.2.134/32" port port="9443" protocol="tcp" accept'
firewall-cmd --zone=public --permanent --add-rich-rule="$rule"
firewall-cmd --zone=public --add-rich-rule="$rule"
echo 'OpenSCAP Viewer 3名のアカウントを設定します。入力内容は画面に表示されません。'
/usr/bin/python3 -I -B "$app/manage.py" setup
/usr/bin/python3 -I -B "$app/manage.py" list
