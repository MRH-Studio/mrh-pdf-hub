#!/usr/bin/env bash
# Shared by the hosted configuration check and trusted VPS rollout.
services=(migrate api engine redis proxy backup)
declare -A targets=([migrate]=server [api]=server [engine]=engine [redis]=redis-service [proxy]=proxy-service [backup]=backup)
write_images() {
    local source=$1 mode=$2 svc image
    echo 'services:'
    for svc in "${services[@]}"; do
        if [[ $mode == candidate ]]; then image="mrh-pdf-hub-${targets[$svc]}:${release##*/}"
        else image="mrh-pdf-hub-previous-$svc:${release##*/}"; fi
        # Compose 2.29 lacks "run --pull". For both run and up, omit build
        # instructions and forbid registry access, including during rollback.
        printf '  %s:\n    image: %s\n    pull_policy: never\n    build: !reset null\n' "$svc" "$image"
        if [[ $svc == proxy ]]; then
            printf '    volumes:\n      - %s/deploy/nginx.conf:/etc/nginx/conf.d/default.conf:ro\n' "$source"
        fi
    done
}
