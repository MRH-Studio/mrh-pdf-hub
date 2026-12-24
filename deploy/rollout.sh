#!/usr/bin/env bash
# Run only on the production runner after the hosted main-commit gates.
set -Eeuo pipefail
umask 077
root=/home/mrh123/apps/mrh-pdf-hub
data=/home/mrh123/data/Project-2
project=mrh-pdf-hub
history="$root/.mrh-releases"
sha=${1:?verified main SHA required}
[[ $sha =~ ^[0-9a-f]{40}$ && $(git rev-parse HEAD) == "$sha" ]]
[[ $(realpath -m "$root") == "$root" && $(realpath -m "$data") == "$data" ]]
mkdir -p "$root"
[[ $(realpath -m "$history") == "$history" && ! -L "$root/.mrh-deploy.lock" ]]
exec 9>"$root/.mrh-deploy.lock"
flock -n 9 || { echo "Another PDF Hub deployment is active"; exit 1; }
mkdir -p "$history"
release=$(mktemp -d "$history/${sha:0:12}.XXXXXXXX")
git archive "$sha" | tar -x -C "$release"
cd "$release"
# The runner service environment must never override the VPS configuration.
unset DATA_KEY REDIS_PASSWORD NVIDIA_BASE_URL
unset TRUST_TUNNEL_CLIENT_IP COMPOSE_PROFILES COMPOSE_FILE COMPOSE_ENV_FILES
docker version >/dev/null
docker compose version
test "$(uname -m)" = x86_64
python3 -m deploy.preflight --stage
# Keep the active and previous good revisions, including across failed attempts.
cleanup_images() {
    python3 -m deploy.image_cleanup "$history" || echo "::warning::Unused PDF Hub tag cleanup deferred"
}
trap cleanup_images EXIT
if docker image inspect "mrh-pdf-hub:$sha" >/dev/null 2>&1; then
    echo "Using production image built on the self-hosted runner"
else
    bash deploy/import-images.sh
fi
[[ $(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "mrh-pdf-hub:$sha") == "$sha" ]]
current_main=$(curl -fsS -H "Authorization: Bearer $GH_TOKEN" "$GITHUB_API_URL/repos/$GITHUB_REPOSITORY/commits/main" | python3 -c 'import json,sys; print(json.load(sys.stdin)["sha"])')
[[ $current_main == "$sha" ]] || { echo "Main changed before Atlas initialization"; exit 1; }
python3 -m deploy.preflight --initialize
python3 -m deploy.preflight --stage
for kind in container network volume; do
    count=$(docker "$kind" ls -q | wc -l)
    echo "$count existing Docker $kind objects"
done
echo "$(ss -Hltn | wc -l) listening TCP endpoints; production uses one validated loopback port"
oldids=$(docker ps -aq --filter "label=com.docker.compose.project=$project")
python3 deploy/init_env.py --production "$root" "$data" "${oldids:+installed}"
compose=(docker compose -p "$project" --project-directory "$root" --env-file "$root/.env" --profile production)
source "$release/deploy/image-overrides.sh"
current_services=("${services[@]}")
printf '%s\n' "$sha" > "$release/revision"
write_images "$sha" > "$release/images.yml"
candidate=("${compose[@]}" -f "$release/compose.yaml" -f "$release/images.yml")
"${candidate[@]}" config --format json 2>/dev/null | python3 -m deploy.production_config "$release"
active="$history/active.yml"
previous_source="$root"
if [[ -L $active ]]; then
    previous_file=$(realpath -e "$active")
    [[ $previous_file == "$history/"*/images.yml ]]
    previous_source=$(dirname "$previous_file")
    test -n "$oldids"
fi
if [[ -n $oldids ]]; then
    printf '%s\n' "$previous_source" > "$release/previous-source"
    source "$previous_source/deploy/image-overrides.sh"
    previous_services=("${services[@]}")
    [[ $(wc -w <<< "$oldids") -eq ${#previous_services[@]} ]]
    previous=("${compose[@]}" -f "$previous_source/compose.yaml")
    if [[ -f "$previous_source/compose.low-memory.yaml" ]]; then
        previous+=(-f "$previous_source/compose.low-memory.yaml")
    fi
    if [[ -f "$previous_source/compose.compact.yaml" ]]; then
        previous+=(-f "$previous_source/compose.compact.yaml")
    fi
    if [[ -f "$previous_source/compose.production.yaml" ]]; then
        previous+=(-f "$previous_source/compose.production.yaml")
    fi
    previous+=(-f "$release/previous.yml")
    previous_sha=$(cat "$previous_source/revision")
    write_images "$previous_sha" > "$release/previous.yml"
    previous_image=$(docker image inspect --format '{{.Id}}' "mrh-pdf-hub:$previous_sha")
    if [[ ! -f "$previous_source/compose.production.yaml" ]]; then
        "${previous[@]}" config --format json 2>/dev/null | python3 -m deploy.production_config "$previous_source"
    fi
    for svc in "${previous_services[@]}"; do
        id=$("${previous[@]}" ps -a -q "$svc")
        [[ -n $id && $(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$id") == "$root" ]]
        docker inspect -f '{{json .Mounts}}' "$id" | python3 -c 'import json,sys
from pathlib import Path
data, proxy = map(Path, sys.argv[1:])
for mount in json.load(sys.stdin):
    src = Path(mount["Source"])
    if mount["Type"] != "bind" or not (((src == data or data in src.parents) and ".." not in src.parts) or (src == proxy and not mount["RW"])):
        sys.exit("Unexpected existing project mount")' "$data" "$previous_source/deploy/nginx.conf"
        [[ $(docker inspect -f '{{.Image}}' "$id") == "$previous_image" ]]
    done
    if [[ -f "$previous_source/compose.production.yaml" ]]; then
        "${previous[@]}" exec -T api cat /srv/mrh/app/migrate.py | cmp -s - app/migrate.py || { echo "Migration change requires staged compatibility review"; exit 1; }
    else
        "${previous[@]}" exec -T app cat /srv/mrh/app/migrate.py | cmp -s - app/migrate.py || { echo "Migration change requires staged compatibility review"; exit 1; }
    fi
fi
# The scanned image sees only Project-2. prepare.sh creates missing directories
# and rejects mismatched ownership instead of changing existing permissions.
mkdir -p "$data"
[[ $(realpath -e "$data") == "$data" ]]
docker run -i --rm --memory 32m --memory-swap 32m --read-only --network none --user 0:0 --cap-drop ALL \
    --cap-add DAC_OVERRIDE --cap-add CHOWN --cap-add FOWNER --security-opt no-new-privileges \
    --mount "type=bind,src=$data,dst=$data" \
    "mrh-pdf-hub:$sha" bash -s < deploy/prepare.sh
current_main=$(curl -fsS -H "Authorization: Bearer $GH_TOKEN" "$GITHUB_API_URL/repos/$GITHUB_REPOSITORY/commits/main" | python3 -c 'import json,sys; print(json.load(sys.stdin)["sha"])')
[[ $current_main == "$sha" ]] || { echo "Main changed during build"; exit 1; }
unset GH_TOKEN
check_stability() {
    python3 -m deploy.memory_check "$@"
}
if [[ -f "$previous_source/compose.production.yaml" ]]; then
    source "$previous_source/deploy/activate.sh"
else
    source "$release/deploy/activate.sh"
fi
