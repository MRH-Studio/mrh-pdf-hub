#!/usr/bin/env bash
# Update an existing installation. State services stay running throughout.
set -euo pipefail
umask 077
root=$(realpath -e "$1")
sha=$2
[[ $root == "$1" && $root == "$HOME"/* && $sha =~ ^[0-9a-f]{40}$ ]]
[[ $(realpath -e "$HOME/data/Project-2") == /home/mrh123/data/Project-2 ]]
[[ $root != "$HOME/data" && $root != "$HOME/data/"* && "$root/" != */Project-1/* ]]
test -f "$root/.env"
cd "$root"
exec 9>"$root/.mrh-deploy.lock"
flock -n 9 || { echo "Another rollout is active" >&2; exit 1; }
base=(docker compose -p mrh-pdf-hub --project-directory "$root" --env-file "$root/.env" -f "$root/compose.yaml")
services=(engine api worker housekeeping)
for service in "${services[@]}" mongo redis proxy; do
    id=$("${base[@]}" ps -q "$service")
    test -n "$id"
    [[ $(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$id") == "$root" ]]
done
history="$root/.mrh-releases"
[[ $(realpath -m "$history") == "$history" ]]
mkdir -p "$history"
release=$(mktemp -d "$history/${sha:0:12}.XXXXXXXX")
tar -xf "$3" -C "$release"
# Existing Compose/environment and migration semantics are the rollback contract.
cmp -s "$root/compose.yaml" "$release/compose.yaml" || { echo "Infrastructure change requires separate review" >&2; exit 1; }
"${base[@]}" exec -T api cat /srv/mrh/app/migrate.py | cmp -s - "$release/app/migrate.py" || { echo "Migration change requires a staged compatibility review" >&2; exit 1; }
candidate="$release/app.yml"
previous="$release/previous.yml"
echo 'services:' > "$previous"
echo 'services:' > "$candidate"
for service in "${services[@]}"; do
    old=$(docker inspect -f '{{.Image}}' "$("${base[@]}" ps -q "$service")")
    tag="mrh-rollback-$service:${release##*/}"
    docker tag "$old" "$tag"
    printf '  %s:\n    image: %s\n' "$service" "$tag" >> "$previous"
    target=server
    if [[ $service == engine ]]; then target=engine; fi
    printf '  %s:\n    image: mrh-app-%s:%s\n' "$service" "$target" "${release##*/}" >> "$candidate"
done
for target in server engine; do
    docker build --target "$target" -t "mrh-app-$target:${release##*/}" "$release"
done
activate() {
    "${base[@]}" -f "$1" up -d --no-deps --no-build --wait --wait-timeout 300 "${services[@]}" || return 1
    "${base[@]}" exec -T proxy nginx -s reload || return 1
    for _ in {1..20}; do
        if "${base[@]}" exec -T proxy wget -qO /dev/null http://127.0.0.1:8080/health/ready &&
           "${base[@]}" exec -T worker python -c 'from app.store import queue; assert queue.ping()' &&
           "${base[@]}" exec -T engine test -S /ipc/engine.sock; then return 0; fi
        sleep 2
    done
    return 1
}
rollback() {
    trap - INT TERM HUP
    echo "Restoring previous application images" >&2
    if activate "$previous"; then
        ln -sfn "$previous" "$history/active.next" && mv -Tf "$history/active.next" "$history/active.yml"
    else
        echo "Rollback requires operator attention. Previous image references are in $previous" >&2
    fi
    exit 1
}
trap rollback INT TERM HUP
if ! activate "$candidate"; then rollback; fi
ln -sfn "$candidate" "$history/active.next" && mv -Tf "$history/active.next" "$history/active.yml" || rollback
trap - INT TERM HUP
echo "Active MRH application revision: $sha"
