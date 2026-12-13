#!/usr/bin/env bash
# Verify one archive against an isolated throwaway MongoDB with no published ports.
set -euo pipefail
archive=$(realpath -e "${1:?Pass the path of a completed archive}")
[[ $archive == *.archive.gz && -f $archive.sha256 ]]
(cd "$(dirname "$archive")" && sha256sum --check "$(basename "$archive").sha256")
container=$(docker create --network none --tmpfs /data/configdb --tmpfs /data/db:size=2g --mount "type=bind,src=$archive,dst=/restore/archive.gz,readonly" mongo:8.0 mongod --bind_ip 127.0.0.1)
trap 'docker rm -f "$container" >/dev/null' EXIT
docker start "$container" >/dev/null
for _ in {1..60}; do
    if docker exec "$container" mongosh --quiet --eval 'db.adminCommand({ping:1}).ok' >/dev/null 2>&1; then break; fi
    sleep 1
done
docker exec "$container" mongorestore --gzip --archive=/restore/archive.gz --oplogReplay --stopOnError
docker exec "$container" mongosh --quiet mrh_pdf_hub --eval 'if (!db.settings.findOne({_id:"site"}) || db.tools.countDocuments({})!==44) quit(2); print("Verified settings and 44 tool policies")'
