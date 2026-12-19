#!/usr/bin/env bash
# Sourced by rollout.sh while its namespace lock is held.
check_stack() {
    "$@" up -d --pull never --no-build --wait --wait-timeout 300 || return 1
    "$@" exec -T proxy wget -qO /dev/null http://127.0.0.1:8080/health/ready || return 1
    echo "PDF Hub proxy and local API ready"
    "$@" exec -T api python - < "$release/deploy/public_smoke.py" || return 1
    check_stability "$@" || return 1
}
recover() {
    trap - ERR INT TERM HUP
    set +e
    if [[ -n $oldids ]]; then
        echo "Restoring previous PDF Hub images"
        check_stack "${previous[@]}" || echo "::error::Previous stack needs operator inspection"
    else
        "${candidate[@]}" down --timeout 30 || echo "::error::First-install rollback needs operator inspection"
    fi
    exit 1
}
trap recover ERR INT TERM HUP
if [[ -n $oldids ]]; then
    "${previous[@]}" stop proxy api backup
fi
# Run the scoped, checksum-verified snapshot before migration. A unique subdirectory
# preserves all earlier deployment archives and scheduled backups.
"${candidate[@]}" run --rm --pull never --no-deps -T -e "BACKUP_DIR=/backups/deployments/${release##*/}" backup predeploy
check_stack "${candidate[@]}"
ln -s "$release/images.yml" "$release/active.next"
mv -Tf "$release/active.next" "$active"
trap - ERR INT TERM HUP
echo "Healthy MRH PDF Hub deployment: $sha"
