#!/usr/bin/env bash
set -euo pipefail
umask 077
root=${1:?Storage mount required}
test "$(id -u)" -eq 0 || { echo "Run the storage preparation with sudo"; exit 1; }
test "$(realpath -m "$root")" = "$root" || { echo "Review the resolved Project-2 path"; exit 1; }
mkdir -p "$root"
chmod 711 "$root"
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
    [[ -d "$old" ]] || return 0
    test "$(realpath -m "$old")" = "$old"
    test "$(realpath -m "$target")" = "$target"
    # Preserve originals and never overwrite existing destination files.
    mkdir -p "$target"
    if [[ -n $(find "$old" "$target" -type l -print -quit) ]]; then
        echo "Review symbolic links before migrating $1"; exit 1
    fi
    cp -rn --no-preserve=all "$old"/. "$target"/
    chown -R 10001:10001 "$target"
    chmod -R u+rwX,go-rwx "$target"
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
# Legacy Logs, Database and Backups are retained for operator review.
