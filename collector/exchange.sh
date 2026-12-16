#!/bin/bash
# Run only on the admin Mac, from the extracted kit. Requires SSH to each VM.
set -euo pipefail
umask 077
count=${1:-2}
[[ $count =~ ^[12]$ && -f ./ssh_config && $# -le 1 ]] || { echo 'Usage: bash exchange.sh 2'; exit 2; }
tmp=$(mktemp -d ./public-keys.XXXXXXXX)
echo "Collecting public files in $tmp"
get_public() {
    echo "From $1"
    scp -F ./ssh_config -r "$1:scaplab/public" "$tmp/$1"
    (cd "$tmp/$1" && shasum -a 256 ./*)
}
get_public scap-db
get_public scap-relay
get_public scap-target01
if [[ $count == 2 ]]; then get_public scap-target02; fi
echo 'Compare SHA-256 values with each VM console before proceeding.'
read -r -p 'All public files verified? Type yes to distribute: ' reply
[[ $reply == yes ]] || exit 1
mkdir "$tmp/to-nodes" "$tmp/to-scap-relay" "$tmp/to-scap-db"
cp "$tmp/scap-db/db.crt" "$tmp/scap-relay/scap-relay.crt" "$tmp/to-nodes/"
cp "$tmp/scap-db/scap-db.crt" "$tmp/to-scap-relay/"
cp "$tmp/scap-relay/scap-relay.crt" "$tmp/to-scap-db/"
for n in "$tmp"/scap-target*; do
    cp "$n"/*.crt "$n"/*.xml "$n"/*.sha256 "$tmp/to-scap-relay/"
    cp "$n"/*.pub "$n"/*.profile "$n"/*.sha256 "$tmp/to-scap-db/"
done
send_files() {
    scp -F ./ssh_config "$tmp/$1/"* "$2:scaplab/incoming/"
}
send_files to-scap-db scap-db
send_files to-scap-relay scap-relay
send_files to-nodes scap-target01
if [[ $count == 2 ]]; then send_files to-nodes scap-target02; fi
echo 'Distribution completed. Run setup.sh activate on each VM.'
