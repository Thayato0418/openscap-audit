#!/bin/bash
# Run from the extracted kit directory. Keep "public/" for the initial exchange.
set -euo pipefail
umask 077
mode=${1:?prepare|activate|cron}
role=${2:?scap-target01|scap-target02|scap-relay|scap-db}
[[ "$role" =~ ^(scap-target[0-9][0-9]|scap-relay|scap-db)$ ]] || exit 2
[[ $EUID == 0 ]] || { echo 'Run with sudo'; exit 2; }
cfg=/etc/scaplab/$role
state=/var/lib/scaplab/$role
base=/usr/local/lib/scaplab
pub=$PWD/public
app="$base/lab.py"
group=root
owner=root
if [[ $role != scap-target* ]]; then
    group=scaplab
    owner=scaplab
fi
make_cert() {
    local stem=$1 usage=$2
    openssl req -x509 -newkey rsa:3072 -sha256 -nodes -days 365 -subj "/CN=$role.lab.test" \
        -addext 'basicConstraints=critical,CA:FALSE' \
        -addext 'keyUsage=critical,digitalSignature,keyEncipherment' \
        -addext "extendedKeyUsage=$usage" -addext "subjectAltName=DNS:$role.lab.test" \
        -keyout "$cfg/$stem.key" -out "$cfg/$stem.crt"
}
publish() { install -m 0644 "$cfg/$1" "$pub/$2"; }
peer() { install -m 0640 -g "$group" "$pub/$1" "$cfg/peers/$1"; }
case "$mode" in
prepare)
    [[ ! -e $cfg ]] || { echo "Already exists: $cfg. Keys not overwritten."; exit 1; }
    if [[ $role == scap-target* ]]; then
        ds=${3:?data-stream XML path}
        profile=${4:?full profile ID}
        [[ $profile == xccdf_* ]]
        oscap info --profile "$profile" "$ds" >/dev/null
    else
        if id scaplab >/dev/null 2>&1; then
            echo "Existing account scaplab. Use a clean lab VM."; exit 1
        else
            useradd --system --user-group --no-create-home --shell /usr/sbin/nologin scaplab
        fi
    fi
    install -d -m 0755 /etc/scaplab /var/lib/scaplab "$base" "$pub"
    install -d -m 0750 -g "$group" "$cfg" "$cfg/peers"
    install -d -m 0700 -o "$owner" -g "$group" "$state"
    install -m 0755 lab.py "$app"
    case "$role" in
    scap-target*)
        make_cert tls clientAuth
        openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$cfg/sign.key"
        openssl pkey -in "$cfg/sign.key" -pubout -out "$cfg/sign.pub"
        printf '%s\n' "$profile" > "$cfg/profile"
        sha256sum "$ds" | cut -d' ' -f1 > "$cfg/sha256"
        publish sign.pub "$role.pub"
        publish profile "$role.profile"
        publish sha256 "$role.sha256"
        install -m 0644 "$ds" "$pub/$role.xml"
        ;;
    scap-relay) make_cert tls serverAuth,clientAuth ;;
    scap-db)
        make_cert tls serverAuth
        openssl req -x509 -newkey rsa:3072 -sha256 -nodes -days 365 -subj '/CN=scaplab-encryption' \
            -addext 'basicConstraints=critical,CA:FALSE' -addext 'keyUsage=critical,keyEncipherment' \
            -keyout "$cfg/db.key" -out "$cfg/db.crt"
        publish db.crt db.crt
        ;;
    esac
    publish tls.crt "$role.crt"
    chgrp "$group" "$cfg"/*.key "$cfg"/*.crt
    chmod 0640 "$cfg"/*.key "$cfg"/*.crt
    sha256sum "$pub"/"$role".*
    if [[ $role == scap-db ]]; then sha256sum "$pub/db.crt"; fi
    ;;
activate)
    pub=$PWD/incoming
    [[ -s "$cfg/tls.key" && -d "$pub" ]] || { echo "Missing preparation or incoming/"; exit 1; }
    case "$role" in
    scap-target*) peer scap-relay.crt; peer db.crt ;;
    scap-relay|scap-db)
        if [[ $role == scap-relay ]]; then
            peer scap-db.crt
            found=0
            for f in "$pub"/scap-target[0-9][0-9].crt; do
                [[ -f "$f" ]] || continue
                n=$(basename "$f" .crt)
                [[ $(sha256sum "$pub/$n.xml" | cut -d' ' -f1) == "$(cat "$pub/$n.sha256")" ]]
                peer "$n.crt"; peer "$n.xml"
                found=1
            done
        else
            peer scap-relay.crt
            found=0
            for f in "$pub"/scap-target[0-9][0-9].pub; do
                [[ -f "$f" ]] || continue
                n=$(basename "$f" .pub)
                peer "$n.pub"; peer "$n.profile"; peer "$n.sha256"
                found=1
            done
        fi
        [[ $found == 1 ]] || { echo "Missing node files"; exit 1; }
        unit=scaplab-$role.service
        cat >"/etc/systemd/system/$unit" <<EOF
[Unit]
Description=OpenSCAP lab $role
After=network-online.target
Wants=network-online.target
[Service]
User=scaplab
Group=scaplab
UMask=0077
ExecStart=/usr/bin/python3 -I -B $app $role serve
Restart=on-failure
RestartSec=10
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$state
[Install]
WantedBy=multi-user.target
EOF
        chmod 0644 "/etc/systemd/system/$unit"
        systemctl daemon-reload
        systemctl enable "$unit"
        systemctl restart "$unit"
        ;;
    esac
    ;;
cron)
    [[ -e $cfg/tls.key && $role != scap-db ]]
    file=/etc/cron.d/scaplab-$role
    # cron entries share the same lock, including manual retries through flock.
    run="/usr/bin/flock -n $state/job.lock /usr/bin/python3 -I -B $app $role"
    {
        echo 'SHELL=/bin/bash'
        echo 'PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
        if [[ $role == scap-target* ]]; then
            minute=$(( (10#${role#scap-target} * 10) % 60 ))
            echo "$minute 2 * * * root set -o pipefail; $run scan 2>&1 | /usr/bin/logger -t scaplab-$role"
        fi
        echo "3-58/5 * * * * $owner set -o pipefail; $run send 2>&1 | /usr/bin/logger -t scaplab-$role"
    } > "$file"
    chmod 0644 "$file"
    cat "$file"
    ;;
*) exit 2 ;;
esac
