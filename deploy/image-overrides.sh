#!/usr/bin/env bash
# Use the exact same local image for every role. Compose 2.29 supports
# pull_policy for run and up but does not support run --pull.
services=(migrate api engine redis proxy backup)
write_images() {
    local revision=$1 svc
    [[ $revision =~ ^[0-9a-f]{40}$ ]] || return 1
    echo 'services:'
    for svc in "${services[@]}"; do
        printf '  %s:\n    image: mrh-pdf-hub:%s\n    pull_policy: never\n    build: !reset null\n' "$svc" "$revision"
    done
}
