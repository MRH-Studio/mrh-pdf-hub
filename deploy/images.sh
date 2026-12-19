#!/usr/bin/env bash
# Run on an isolated GitHub-hosted Linux runner. Use only local images for scans.
set -euo pipefail
prefix="mrh-pdf-hub-$GITHUB_SHA"
targets=(server backup engine redis-service proxy-service tunnel-service)
images=()
for target in "${targets[@]}"; do images+=("$prefix:$target"); done
case "$1" in
    build)
        for target in "${targets[@]}"; do
            docker build --target "$target" --tag "$prefix:$target" .
        done
        docker run --rm --network none "$prefix:tunnel-service" version
        docker run --rm --network none "$prefix:engine" sh -ec 'soffice --version; tesseract --list-langs | grep -Fx hin; java -jar "$VERAPDF_CLI" --version'
        ;;
    scan)
        mkdir -p reports
        rc=0
        for image in "${images[@]}"; do
            report="reports/trivy-${image##*:}.json"
            trivy image --image-src docker --no-progress --scanners vuln --severity HIGH,CRITICAL --exit-code 1 --format json --output "$report" "$image" || rc=1
            echo "$image"
            jq -r '[.Results[]?.Vulnerabilities[]?] | group_by(.Severity) | map({severity:.[0].Severity,count:length})' "$report" || rc=1
        done
        exit "$rc"
        ;;
    pack)
        bundle="$RUNNER_TEMP/pdf-hub.tar.gz"
        docker image save "${images[@]}" | gzip -1 > "$bundle"
        digest=$(sha256sum "$bundle" | cut -d' ' -f1)
        echo "digest=$digest" >> "$GITHUB_OUTPUT"
        ;;
    *) exit 2 ;;
esac
