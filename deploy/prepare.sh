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
        chmod 700 "$path"
        chown "$owner" "$path"
    else
        test "$(stat -c %u "$path")" = "${owner%:*}" || { echo "Review existing ownership: $path"; exit 1; }
    fi
}
move_legacy() {
    old="$root/$1"; target="$root/$2"
    if [[ -d "$old" && ! -e "$target" ]]; then
        mkdir -p "$(dirname "$target")"
        mv "$old" "$target"
    elif [[ -d "$old" && -d "$target" ]]; then
        cp -r --no-preserve=all "$old"/. "$target"/
        chown -R 10001:10001 "$target"
        chmod -R u+rwX,go-rwx "$target"
        rm -rf -- "$old"
    fi
}
for dir in uploads images pdfs receipts settings; do make_private "$dir" 10001:10001; done
move_legacy PDF pdfs
move_legacy Users uploads/users
move_legacy Payments receipts/payments
move_legacy Receipts receipts
move_legacy Support uploads/support
move_legacy Branding images/branding
move_legacy Workflows settings/workflows
move_legacy Config settings/config
rm -rf -- "$root/Logs" "$root/Database" "$root/Backups"
