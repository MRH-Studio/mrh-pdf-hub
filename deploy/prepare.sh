#!/usr/bin/env bash
set -euo pipefail
umask 077
root=/home/mrh123/data/Project-2
test "$(id -u)" -eq 0 || { echo "Run the storage preparation with sudo"; exit 1; }
test "$(realpath -m "$root")" = "$root" || { echo "Review the resolved Project-2 path"; exit 1; }
mkdir -p "$root"
make_private() {
    path="$root/$1"; owner="$2"
    test "$(realpath -m "$path")" = "$path" || exit 1
    if [[ ! -d "$path" ]]; then
        mkdir -p "$path"
        chown "$owner" "$path"
        chmod 700 "$path"
    else
        test "$(stat -c %u "$path")" = "${owner%:*}" || { echo "Review existing ownership: $path"; exit 1; }
    fi
}
make_private Database/MongoDB 999:999
make_private Database/Redis 999:999
for dir in Users PDF Payments Receipts Workflows Support Branding Config Logs Backups/MongoDB; do make_private "$dir" 10001:10001; done
for dir in PDF/Guest PDF/Users Payments/payment-qr Support/Attachments Config/ipc Logs/Application Logs/Security Logs/Workers; do make_private "$dir" 10001:10001; done
key="$root/Config/mongo-keyfile"
if [[ ! -e "$key" ]]; then openssl rand -base64 550 > "$key"; chown 999:999 "$key"; chmod 400 "$key"; fi
