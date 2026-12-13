#!/usr/bin/env bash
set -euo pipefail
sha=${1:?commit required}
[[ $sha =~ ^[0-9a-f]{40}$ ]]
for workflow in ci.yml security.yml; do
    data=$(gh api --method GET "repos/$GITHUB_REPOSITORY/actions/workflows/$workflow/runs" -f event=push -f branch=main -f head_sha="$sha" -F per_page=1)
    url=$(jq -er --arg sha "$sha" '.workflow_runs[0] | select(.head_sha==$sha and .head_branch=="main" and .event=="push" and .status=="completed" and .conclusion=="success") | .html_url' <<< "$data") || { echo "Missing successful main push run for $workflow at $sha" >&2; exit 1; }
    echo "$workflow $url"
done
