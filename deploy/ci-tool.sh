#!/usr/bin/env bash
set -euo pipefail
case "$1" in
  actionlint) repo=rhysd/actionlint; ver=1.7.12; asset=actionlint_1.7.12_linux_amd64.tar.gz; sha=8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8 ;;
  trivy) repo=aquasecurity/trivy; ver=0.77.0; asset=trivy_0.77.0_Linux-64bit.tar.gz; sha=c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6 ;;
  gitleaks) repo=gitleaks/gitleaks; ver=8.30.1; asset=gitleaks_8.30.1_linux_x64.tar.gz; sha=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb ;;
  *) exit 2 ;;
esac
dir="$RUNNER_TEMP/mrh-tools"
mkdir -p "$dir"
curl --fail --silent --show-error --location --retry 3 "https://github.com/$repo/releases/download/v$ver/$asset" -o "$dir/$asset"
echo "$sha  $dir/$asset" | sha256sum --check --status
tar xzf "$dir/$asset" -C "$dir" "$1"
echo "$dir" >> "$GITHUB_PATH"
