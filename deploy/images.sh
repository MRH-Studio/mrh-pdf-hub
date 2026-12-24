#!/usr/bin/env bash
# One immutable release image, scanned and transferred exactly once.
set -euo pipefail
[[ $GITHUB_SHA =~ ^[0-9a-f]{40}$ ]]
image="mrh-pdf-hub:$GITHUB_SHA"
case "$1" in
    build)
        if ! docker image inspect "$image" >/dev/null 2>&1; then
            docker build --target runtime --label "org.opencontainers.image.revision=$GITHUB_SHA" --tag "$image" .
        fi
        [[ $(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image") == "$GITHUB_SHA" ]]
        docker run --rm --network none "$image" sh -ec '
            soffice --version
            tesseract --list-langs | grep -Fx hin
            java -jar "$VERAPDF_CLI" --version'
        ;;
    scan)
        mkdir -p reports
        report=reports/trivy-runtime.json
        rc=0
        trivy image --image-src docker --no-progress --scanners vuln --severity HIGH,CRITICAL --exit-code 1 --format json --output "$report" "$image" || rc=1
        jq -r '[.Results[]?.Vulnerabilities[]? | {PkgName,VulnerabilityID,Severity,FixedVersion}]' "$report"
        exit "$rc"
        ;;
    pack)
        bundle="$RUNNER_TEMP/pdf-hub.tar.gz"
        docker image save "$image" | gzip -1 > "$bundle"
        digest=$(sha256sum "$bundle" | cut -d' ' -f1)
        echo "digest=$digest" >> "$GITHUB_OUTPUT"
        ;;
    *) exit 2 ;;
esac
