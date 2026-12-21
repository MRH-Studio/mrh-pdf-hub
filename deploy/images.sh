#!/usr/bin/env bash
# Build, scan and package an immutable release image.
set -euo pipefail

export DOCKER_BUILDKIT=1
export GOMAXPROCS=1
export GOMEMLIMIT=256MiB

[[ $GITHUB_SHA =~ ^[0-9a-f]{40}$ ]]

image="mrh-pdf-hub:$GITHUB_SHA"

case "$1" in
    build)
        nice -n 10 docker build \
            --target runtime \
            --label "org.opencontainers.image.revision=$GITHUB_SHA" \
            --tag "$image" .

        docker run --rm \
            --network none \
            --memory=320m \
            --memory-swap=768m \
            --cpus=0.75 \
            -e JAVA_TOOL_OPTIONS="-Xmx128m" \
            -e OPENBLAS_NUM_THREADS=1 \
            -e OMP_NUM_THREADS=1 \
            -e MALLOC_ARENA_MAX=2 \
            "$image" sh -ec '
                redis-server --version
                redis-cli --version
                nginx -t
                mongodump --version
                mongorestore --version
                soffice --version
                tesseract --list-langs | grep -Fx hin
                java -jar "$VERAPDF_CLI" --version
            '
        ;;

    scan)
        mkdir -p reports

        report=reports/trivy-runtime.json
        rc=0

        nice -n 10 trivy image \
            --image-src docker \
            --no-progress \
            --parallel 1 \
            --timeout 30m \
            --scanners vuln \
            --severity HIGH,CRITICAL \
            --exit-code 1 \
            --format json \
            --output "$report" \
            "$image" || rc=1

        jq -r '[.Results[]?.Vulnerabilities[]? |
            {PkgName,VulnerabilityID,Severity,FixedVersion}]' "$report"

        exit "$rc"
        ;;

    pack)
        bundle="$RUNNER_TEMP/pdf-hub.tar.gz"

        docker image save "$image" |
            nice -n 15 gzip -1 > "$bundle"

        digest=$(sha256sum "$bundle" | cut -d' ' -f1)

        echo "digest=$digest" >> "$GITHUB_OUTPUT"
        ;;

    *)
        exit 2
        ;;
esac