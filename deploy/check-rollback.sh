#!/usr/bin/env bash
# Exercise the production activation and rollback transitions with local Compose stand-ins.
set -euo pipefail
script=$(realpath deploy/activate.sh)
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
for scenario in update-failure stability-failure bootstrap-failure preflight-failure success; do
    release="$scratch/$scenario"
    mkdir -p "$release/deploy"
    touch "$release/images.yml" "$release/deploy/public_smoke.py"
    active="$release/current"
    oldids=existing
    if [[ $scenario == bootstrap-failure ]]; then oldids=; fi
    sha=fixture
    candidate_cmd() {
        [[ " $* " != *" --pull "* ]] || return 2
        echo "candidate:$1" >> "$release/trace"
        if [[ $scenario != stability-failure && $scenario == *-failure && $1 == exec ]]; then return 1; fi
        return 0
    }
    previous_cmd() { echo "previous:$1" >> "$release/trace"; }
    check_stability() { [[ $scenario != stability-failure || $1 == previous_cmd ]]; }
    python3() { [[ $scenario != preflight-failure ]]; }
    docker() {
        echo "docker:$1" >> "$release/trace"
        return 0
    }
    export -f candidate_cmd previous_cmd check_stability python3 docker
    export script release active oldids sha scenario
    set +e
    bash -Eeuo pipefail -c 'candidate=(candidate_cmd); previous=(previous_cmd); source "$script"'
    status=$?
    set -e
    case $scenario in
        success) [[ $status == 0 && $(readlink "$active") == "$release/images.yml" ]] ;;
        bootstrap-failure) [[ $status == 1 && ! -L $active ]]; grep -qx candidate:rm "$release/trace" ;;
        preflight-failure) [[ $status == 1 && ! -L $active ]]; grep -qx docker:start "$release/trace" ;;
        *) [[ $status == 1 && ! -L $active ]]; grep -qx previous:up "$release/trace"; grep -qx candidate:rm "$release/trace" ;;
    esac
done
echo "Update, bootstrap, preflight failure and successful activation checks passed"
