#!/usr/bin/env bash
# Run only on the production runner after the hosted main-commit gates.
set -Eeuo pipefail
umask 077
root=${MRH_STATE_DIR:?}
data=${MRH_DATA_DIR:?}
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
# Preserve all revision images for explicit operator cleanup.
if docker image inspect "mrh-pdf-hub:$sha" >/dev/null 2>&1; then
    echo "Using production image built on the self-hosted runner"
else
    echo "Required locally built image missing"; exit 1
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
oldids=$(docker ps -q --filter "label=com.docker.compose.project=$project")
oldapp=$(docker ps -q --filter "label=com.docker.compose.project=$project" --filter "label=com.docker.compose.service=app")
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
fi
previous=()
if [[ -n $oldapp && -f "$previous_source/compose.yaml" && -f "$previous_source/images.yml" ]]; then
    previous=("${compose[@]}" -f "$previous_source/compose.yaml" -f "$previous_source/images.yml")
fi
if [[ -n $oldapp && ${#previous[@]} == 0 ]]; then
    echo "Running app has no recoverable release configuration; refusing replacement"; exit 1
fi
if [[ -n $oldids ]]; then
    printf '%s\n' "$previous_source" > "$release/previous-source"
    previous_sha=$(cat "$previous_source/revision")
    previous_image=$(docker image inspect --format '{{.Id}}' "mrh-pdf-hub:$previous_sha")
    docker run --rm --network none --entrypoint cat "$previous_image" /srv/mrh/app/migrate.py |
        cmp -s - app/migrate.py ||
        { echo "Migration change requires staged compatibility review"; exit 1; }
fi
# Recheck immediately before the first storage-preparation container.
python3 -m deploy.production_guard
# The scanned image sees only Project-2. prepare.sh creates missing directories
# and rejects mismatched ownership instead of changing existing permissions.
mkdir -p "$data"
[[ $(realpath -e "$data") == "$data" ]]
docker run -i --rm --memory 32m --memory-swap 32m --read-only --network none --user 0:0 --cap-drop ALL \
    --cap-add DAC_OVERRIDE --cap-add CHOWN --cap-add FOWNER --security-opt no-new-privileges \
    --mount "type=bind,src=$data,dst=/data/mrh" \
    "mrh-pdf-hub:$sha" bash -s -- /data/mrh < deploy/prepare.sh
docker run -i --rm --memory 48m --read-only --network none --cap-drop ALL \
    --security-opt no-new-privileges --mount "type=bind,src=$data,dst=/data/mrh" \
    "mrh-pdf-hub:$sha" python - < deploy/check_storage.py
current_main=$(curl -fsS -H "Authorization: Bearer $GH_TOKEN" "$GITHUB_API_URL/repos/$GITHUB_REPOSITORY/commits/main" | python3 -c 'import json,sys; print(json.load(sys.stdin)["sha"])')
[[ $current_main == "$sha" ]] || { echo "Main changed during build"; exit 1; }
unset GH_TOKEN
check_stability() {
    python3 -m deploy.memory_check "$@"
}
source "$release/deploy/activate.sh"
