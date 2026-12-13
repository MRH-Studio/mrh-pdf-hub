#!/usr/bin/env bash
set -u
umask 077
dump_once() (
    set -euo pipefail
    destination=${BACKUP_DIR:-/backups}
    cd -- "$destination"
    available=$(df -Pk . | awk 'END {print $4}')
    previous=$(find . -maxdepth 1 -name 'mongo-*.archive.gz' -printf '%s\n' | sort -rn | head -1)
    required=$(( 262144 + ${previous:-0} / 512 ))
    (( available > required )) || { echo "Backup skipped: insufficient space" >&2; exit 1; }
    stamp=$(date -u +%Y%m%dT%H%M%S%NZ)
    tmp=$(mktemp .dump-XXXXXX)
    trap 'rm -f -- "$tmp" "$tmp.sha256"' EXIT
    uri=${BACKUP_MONGO_URI:-"mongodb://mrh_backup:${MONGO_BACKUP_PASSWORD:?Missing backup credential}@mongo:27017/?authSource=admin&replicaSet=rs0"}
    mongodump --uri="$uri" --oplog --gzip --archive="$tmp"
    test -s "$tmp"
    gzip -t "$tmp"
    mongorestore --archive="$tmp" --gzip --dryRun --verbose --uri="$uri" >/dev/null
    name="mongo-$stamp.archive.gz"
    sha256sum "$tmp" | awk -v name="$name" '{print $1 "  " name}' > "$tmp.sha256"
    mv -- "$tmp.sha256" "$name.sha256"
    mv -- "$tmp" "$name"
    mapfile -t dumps < <(find . -maxdepth 1 -type f -name 'mongo-*.archive.gz' -printf '%f\n' | sort -r)
    for old in "${dumps[@]:3}"; do rm -f -- "$old" "$old.sha256"; done
    echo "Completed $name"
)
if [[ ${1:-} == --once ]]; then
    dump_once
    exit $?
fi
while true; do
    # A fresh shell keeps errexit active throughout the dump even when the scheduler handles a failure.
    bash "$0" --once || echo "Logical dump failed at $(date -u +%FT%TZ)" >&2
    sleep 21600
done
