#!/usr/bin/env bash
# Sourced by rollout.sh while its namespace lock is held.
check_stack() {
    "$@" up -d --no-build --wait --wait-timeout 300 || return 1
    "$@" exec -T app python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4)" || return 1
    echo "PDF Hub application ready"
    "$@" exec -T app python - < "$release/deploy/public_smoke.py" || return 1
    check_stability "$@" || return 1
}
recover() {
    trap - ERR INT TERM HUP
    set +e
    if [[ -n $oldids ]]; then
        echo "Restoring previous PDF Hub images"
        check_stack "${previous[@]}" || echo "::error::Previous application needs operator inspection"
    else
        "${candidate[@]}" down --timeout 30 || echo "::error::First-install rollback needs operator inspection"
    fi
    exit 1
}
trap recover ERR INT TERM HUP
if [[ -n $oldids ]]; then
    "${previous[@]}" stop
fi
python3 -m deploy.preflight
check_stack "${candidate[@]}"
ln -s "$release/images.yml" "$release/active.next"
mv -Tf "$release/active.next" "$active"
trap - ERR INT TERM HUP
echo "Healthy MRH PDF Hub deployment: $sha"
