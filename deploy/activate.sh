#!/usr/bin/env bash
# Sourced by rollout.sh while its namespace lock is held.
check_stack() {
    "$@" up -d --no-build --wait --wait-timeout 300 || return 1
    "$@" exec -T app python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4)" || return 1
    python3 -m deploy.production_guard --verify-running || return 1
    echo "PDF Hub application ready"
    "$@" exec -T app python - < "$release/deploy/public_smoke.py" || return 1
    check_stability "$@" || return 1
}
recover() {
    trap - ERR INT TERM HUP
    set +e
    # Remove only the candidate app; leave legacy services and volumes intact.
    if [[ ${candidate_started:-0} == 1 ]]; then
        echo "::group::Application failure diagnostics"
        "${candidate[@]}" ps -a || true
        "${candidate[@]}" logs --no-color --tail 150 app || true
        cid=$("${candidate[@]}" ps -aq app)
        if [[ -n "$cid" ]]; then
            docker inspect --format '{{json .State}}' "$cid" || true
        fi
        echo "::endgroup::"
        "${candidate[@]}" rm -sf app || echo "::error::Candidate cleanup failed"
    fi
    if [[ -n $oldids ]]; then
        echo "Restoring previously running PDF Hub services"
        if [[ ${#previous[@]} -gt 0 && ${candidate_started:-0} == 1 ]]; then
            "${previous[@]}" up -d --no-build --wait --wait-timeout 300 || echo "::error::Previous application needs operator inspection"
        else
            docker start $oldids || echo "::error::Previous application needs operator inspection"
        fi
    fi
    exit 1
}
trap recover ERR INT TERM HUP
if [[ -n $oldids ]]; then
    docker stop $oldids
fi
python3 -m deploy.preflight
candidate_started=1
check_stack "${candidate[@]}"
ln -s "$release/images.yml" "$release/active.next"
mv -Tf "$release/active.next" "$active"
trap - ERR INT TERM HUP
echo "Healthy MRH PDF Hub deployment: $sha"
