#!/usr/bin/env bash
set -euo pipefail
# Exercise the production nginx config independently of Atlas availability.
project="mrh-proxy-${GITHUB_RUN_ID:-local}-$RANDOM"
tmp=$(mktemp -d)
cp deploy/nginx.conf "$tmp/proxy.conf"
cat > "$tmp/api.conf" <<'NGINX'
server { listen 8000; location = /health/ready { return 200 'ready'; } }
NGINX
cat > "$tmp/compose.yaml" <<'YAML'
services:
  api:
    image: ${MRH_PROXY_IMAGE:-mrh-pdf-hub:local}
    command: [nginx]
    volumes: [./api.conf:/etc/nginx/conf.d/default.conf:ro]
  proxy:
    image: ${MRH_PROXY_IMAGE:-mrh-pdf-hub:local}
    command: [nginx]
    volumes: [./proxy.conf:/etc/nginx/conf.d/default.conf:ro]
    ports: ["127.0.0.1::8080"]
YAML
dc=(docker compose -p "$project" -f "$tmp/compose.yaml")
cleanup() {
  rc=$?
  if ((rc)); then "${dc[@]}" logs --tail 40; fi
  "${dc[@]}" down
  rm -f "$tmp/compose.yaml" "$tmp/proxy.conf" "$tmp/api.conf"
  rmdir "$tmp"
  exit "$rc"
}
trap cleanup EXIT
probe() {
  local listener
  listener=$("${dc[@]}" port proxy 8080)
  echo "Proxy host listener $listener"
  for _ in {1..20}; do
    if [[ $(curl -fsS --max-time 2 "http://$listener/health/ready") == ready ]]; then return 0; fi
    sleep 1
  done
  return 1
}
"${dc[@]}" up -d
probe
"${dc[@]}" up -d --force-recreate --no-deps api
probe
"${dc[@]}" restart proxy
probe
