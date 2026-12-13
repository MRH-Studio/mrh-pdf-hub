#!/usr/bin/env bash
# Exercise the production activation and rollback transitions with local Compose stand-ins.
set -euo pipefail
script=$(realpath deploy/activate.sh)
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
for scenario in update-failure bootstrap-failure snapshot-failure success; do
    release="$scratch/$scenario"
    mkdir -p "$release/deploy"
    touch "$release/images.yml" "$release/deploy/public_smoke.py"
    active="$release/current"
    oldids=existing
    if [[ $scenario == bootstrap-failure ]]; then oldids=; fi
    sha=fixture
    candidate_cmd() {
        echo "candidate:$1" >> "$release/trace"
        if [[ $scenario == snapshot-failure && $1 == run ]]; then return 1; fi
        if [[ $scenario == *-failure && $1 == exec ]]; then return 1; fi
        return 0
    }
    previous_cmd() { echo "previous:$1" >> "$release/trace"; }
    export -f candidate_cmd previous_cmd
    export script release active oldids sha scenario
    set +e
    bash -Eeuo pipefail -c 'candidate=(candidate_cmd); previous=(previous_cmd); source "$script"'
    status=$?
    set -e
    case $scenario in
        success) [[ $status == 0 && $(readlink "$active") == "$release/images.yml" ]] ;;
        bootstrap-failure) [[ $status == 1 && ! -L $active ]]; grep -qx candidate:down "$release/trace" ;;
        *) [[ $status == 1 && ! -L $active ]]; grep -qx previous:up "$release/trace"; grep -qx previous:exec "$release/trace" ;;
    esac
done
echo "Update, bootstrap, backup failure and successful activation checks passed"
