#!/bin/bash
# Existing addresses only. No changes to IPs, interfaces, routes, DNS or SSH.
set -euo pipefail
role=${1:?scap-target01 scap-target02 scap-relay scap-db}
case "$role" in
    scap-target01) address=192.0.2.131 ;;
    scap-target02) address=192.0.2.132 ;;
    scap-relay) address=192.0.2.133 ;;
    scap-db) address=192.0.2.134 ;;
    *) exit 2 ;;
esac
nic=$(ip -o -4 addr show | awk -v ip="$address" 'split($4,p,"/") && p[1]==ip {print $2}')
[[ -n "$nic" && "$nic" != *$'\n'* ]] || { echo "Expected exactly one NIC with $address"; exit 1; }
if ! firewall-cmd --state >/dev/null; then
    echo 'Check firewalld from the console before continuing.'; exit 1
fi
zone=$(firewall-cmd --get-zone-of-interface="$nic" 2>/dev/null || true)
if [[ -z "$zone" || $zone == "no zone" ]]; then
    zone=$(firewall-cmd --get-default-zone)
fi
echo "$role -> $address on $nic, zone $zone"
mapping='192.0.2.131 scap-target01.lab.test scap-target01
192.0.2.132 scap-target02.lab.test scap-target02
192.0.2.133 scap-relay.lab.test scap-relay
192.0.2.134 scap-db.lab.test scap-db'
extra=""
while read -r ip fqdn short; do
    for name in "$fqdn" "$short"; do
        if ! awk -v name="$name" -v ip="$ip" '{sub(/#.*/,"");for(i=2;i<=NF;i++) if($i==name && $1!=ip) exit 1}' /etc/hosts; then
            echo "Conflicting entry for $name in /etc/hosts. Review it first."; exit 1
        fi
    done
    if ! awk -v name="$fqdn" -v ip="$ip" '$1==ip {sub(/#.*/,"");for(i=2;i<=NF;i++) if($i==name) ok=1} END {exit !ok}' /etc/hosts; then
        extra+="$ip $fqdn $short"$'\n'
    fi
done <<< "$mapping"
if [[ -n "$extra" ]]; then
    cp -p /etc/hosts "/etc/hosts.scaplab.$(date +%Y%m%d%H%M%S)"
    printf '\n# OpenSCAP lab\n%s' "$extra" >> /etc/hosts
fi
if [[ $(hostname -s) != "$role" ]]; then hostnamectl set-hostname "$role.lab.test"; fi
allow_source() {
    local rule="rule family=\"ipv4\" source address=\"$1/32\" destination address=\"$address/32\" port port=\"8443\" protocol=\"tcp\" accept"
    firewall-cmd --permanent --zone="$zone" --add-rich-rule="$rule"
    firewall-cmd --zone="$zone" --add-rich-rule="$rule"
}
if [[ $role == scap-relay ]]; then
    allow_source 192.0.2.131
    allow_source 192.0.2.132
elif [[ $role == scap-db ]]; then
    allow_source 192.0.2.133
fi
hostname -f
getent hosts scap-relay.lab.test scap-db.lab.test
firewall-cmd --zone="$zone" --list-all
