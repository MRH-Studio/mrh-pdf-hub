#!/usr/bin/env bash
# Preserve diagnostics from local checks for the short-lived private CI artifact.
set -euo pipefail
name=$1
shift
[[ $name =~ ^[a-z0-9-]+$ ]]
mkdir -p reports
"$@" 2>&1 | tee "reports/$name.log"
