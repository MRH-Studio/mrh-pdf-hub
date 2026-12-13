#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ $VPS_HOST =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ && $VPS_USERNAME =~ ^[a-zA-Z_][a-zA-Z0-9_-]*$ ]]
[[ $VPS_PORT =~ ^[1-9][0-9]{0,4}$ ]]
((10#$VPS_PORT <= 65535))
[[ $VPS_PROJECT_PATH =~ ^/home/[a-zA-Z0-9_-]+(/[a-zA-Z0-9_-][a-zA-Z0-9._-]*)+$ ]]
work=$(mktemp -d)
trap 'rm -f -- "$work/key" "$work/hosts" "$work/source.tar"; rmdir "$work"' EXIT
printf '%s\n' "$VPS_SSH_PRIVATE_KEY" > "$work/key"
printf '%s\n' "$VPS_SSH_KNOWN_HOSTS" > "$work/hosts"
unset VPS_SSH_PRIVATE_KEY VPS_SSH_KNOWN_HOSTS
options=(-o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$work/hosts" -o IdentitiesOnly=yes -o ConnectTimeout=15 -i "$work/key")
target="$VPS_USERNAME@$VPS_HOST"
sha=$(git rev-parse HEAD)
git archive --output="$work/source.tar" "$sha" -- Dockerfile requirements.txt app web compose.yaml deploy/validator-install.xml deploy/install_dbtools.py
stage=$(ssh "${options[@]}" -p "$VPS_PORT" "$target" 'umask 077; mktemp -d /tmp/mrh-release.XXXXXXXX')
[[ $stage =~ ^/tmp/mrh-release\.[A-Za-z0-9]{8}$ ]]
scp -q "${options[@]}" -P "$VPS_PORT" "$work/source.tar" deploy/rollout.sh "$target:$stage/"
ssh "${options[@]}" -p "$VPS_PORT" "$target" "bash '$stage/rollout.sh' '$VPS_PROJECT_PATH' '$sha' '$stage/source.tar'"
