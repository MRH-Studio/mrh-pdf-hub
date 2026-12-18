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
[[ $(realpath -e "$root") == "$root" && $(realpath -e "$data") == "$data" ]]
[[ $(realpath -e "$root/.env") == "$root/.env" && -r "$root/.env" ]]
[[ $(stat -c %a "$root/.env") =~ ^[46]00$ ]]
[[ $(realpath -m "$history") == "$history" && ! -L "$root/.mrh-deploy.lock" ]]
exec 9>"$root/.mrh-deploy.lock"
flock -n 9 || { echo "Another PDF Hub deployment is active"; exit 1; }
mkdir -p "$history"
release=$(mktemp -d "$history/${sha:0:12}.XXXXXXXX")
git archive "$sha" | tar -x -C "$release"
cd "$release"
docker version >/dev/null
docker compose version
test "$(uname -m)" = x86_64
docker_root=$(docker info --format '{{.DockerRootDir}}')
cpu=$(nproc)
ram=$(awk '/MemAvailable:/ {print $2}' /proc/meminfo)
disk=$(df -Pk "$docker_root" | awk 'END {print $4}')
echo "Available CPU threads: $cpu; memory: $ram KiB; Docker filesystem: $disk KiB"
((cpu >= 2 && ram >= 2097152 && disk >= 8388608)) || { echo "Insufficient capacity for image build and service activation"; exit 1; }
for kind in container network volume; do
    count=$(docker "$kind" ls -q | wc -l)
    echo "$count existing Docker $kind objects"
done
echo "$(ss -Hltn | wc -l) listening TCP endpoints; production publishes zero ports"
oldids=$(docker ps -aq --filter "label=com.docker.compose.project=$project")
for net in private ingress outbound; do
    id=$(docker network ls --filter "name=^${project}_${net}$" --format '{{.ID}}')
    if [[ -n $id ]]; then
        [[ -n $oldids ]] || { echo "Existing project network without an installed stack"; exit 1; }
        [[ $(docker network inspect -f '{{index .Labels "com.docker.compose.project"}}' "$id") == "$project" ]]
    fi
done
compose=(docker compose -p "$project" --project-directory "$root" --env-file "$root/.env" --profile production)
services=(migrate api worker housekeeping engine redis proxy tunnel backup)
declare -A targets=([migrate]=server [api]=server [worker]=server [housekeeping]=server [engine]=engine [redis]=redis-service [proxy]=proxy-service [tunnel]=tunnel-service [backup]=backup)
write_images() {
    local source=$1 mode=$2 svc image
    echo 'services:'
    for svc in "${services[@]}"; do
        if [[ $mode == candidate ]]; then image="mrh-pdf-hub-${targets[$svc]}:${release##*/}"
        else image="mrh-pdf-hub-previous-$svc:${release##*/}"; fi
        printf '  %s:\n    image: %s\n' "$svc" "$image"
        if [[ $svc == proxy ]]; then
            printf '    volumes:\n      - %s/deploy/nginx.conf:/etc/nginx/conf.d/default.conf:ro\n' "$source"
        fi
    done
}
write_images "$release" candidate > "$release/images.yml"
candidate=("${compose[@]}" -f "$release/compose.yaml" -f "$release/images.yml")
"${candidate[@]}" config --format json | python3 deploy/production_config.py "$release"
active="$history/active.yml"
previous_source="$root"
if [[ -L $active ]]; then
    previous_file=$(realpath -e "$active")
    [[ $previous_file == "$history/"*/images.yml ]]
    previous_source=$(dirname "$previous_file")
    test -n "$oldids"
fi
if [[ -n $oldids ]]; then
    [[ $(wc -w <<< "$oldids") -eq ${#services[@]} ]]
    printf '%s\n' "$previous_source" > "$release/previous-source"
    previous=("${compose[@]}" -f "$previous_source/compose.yaml" -f "$release/previous.yml")
    write_images "$previous_source" previous > "$release/previous.yml"
    "${previous[@]}" config --format json | python3 deploy/production_config.py "$previous_source"
    for svc in "${services[@]}"; do
        id=$("${previous[@]}" ps -a -q "$svc")
        [[ -n $id && $(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$id") == "$root" ]]
        docker inspect -f '{{json .Mounts}}' "$id" | python3 -c 'import json,sys
from pathlib import Path
data, proxy = map(Path, sys.argv[1:])
for mount in json.load(sys.stdin):
    src = Path(mount["Source"])
    if mount["Type"] != "bind" or not (src.is_relative_to(data) or (src == proxy and not mount["RW"])):
        sys.exit("Unexpected existing project mount")' "$data" "$previous_source/deploy/nginx.conf"
        docker tag "$(docker inspect -f '{{.Image}}' "$id")" "mrh-pdf-hub-previous-$svc:${release##*/}"
    done
    "${previous[@]}" exec -T api cat /srv/mrh/app/migrate.py | cmp -s - app/migrate.py || { echo "Migration change requires staged compatibility review"; exit 1; }
fi
for target in server engine backup redis-service proxy-service tunnel-service; do
    tag="mrh-pdf-hub-$target:${release##*/}"
    docker build --pull --target "$target" -t "$tag" .
    trivy image --image-src docker --no-progress --scanners vuln --severity HIGH,CRITICAL --exit-code 1 "$tag"
done
# Storage is prepared once by its owner. Inspect existing ownership through a single
# read-only bind before Compose has an opportunity to create missing directories.
docker run --rm --read-only --network none --user 0:0 --cap-drop ALL --cap-add DAC_OVERRIDE \
    --security-opt no-new-privileges --mount "type=bind,src=$data,dst=$data,readonly" \
    "mrh-pdf-hub-server:${release##*/}" python -c 'from pathlib import Path
import sys
root = Path(sys.argv[1])
for name in ("Database/Redis Users PDF Payments Receipts Workflows Support Branding Config Logs "
             "Backups/MongoDB PDF/Guest PDF/Users Payments/payment-qr Support/Attachments Config/ipc "
             "Logs/Application Logs/Security Logs/Workers").split():
    p = root / name
    if p.resolve() != p or not p.is_dir() or p.stat().st_uid != (999 if name == "Database/Redis" else 10001):
        sys.exit("Review Project-2 storage: " + name)' "$data"
current_main=$(curl -fsS -H "Authorization: Bearer $GH_TOKEN" "$GITHUB_API_URL/repos/$GITHUB_REPOSITORY/commits/main" | python3 -c 'import json,sys; print(json.load(sys.stdin)["sha"])')
[[ $current_main == "$sha" ]] || { echo "Main changed during build"; exit 1; }
unset GH_TOKEN
source "$release/deploy/activate.sh"
