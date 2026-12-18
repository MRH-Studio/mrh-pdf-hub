#!/usr/bin/env bash
set -euo pipefail
sha=${1:?commit required}
[[ $sha =~ ^[0-9a-f]{40}$ ]]
deadline=$((SECONDS + 3000))
while :; do
    waiting=false
    urls=()
    if [[ ${2:-} == --wait ]]; then
        [[ $(gh api "repos/$GITHUB_REPOSITORY/commits/main" --jq .sha) == "$sha" ]] || { echo "Main has moved"; exit 1; }
    fi
    for workflow in ci.yml security.yml; do
        data=$(gh api --method GET "repos/$GITHUB_REPOSITORY/actions/workflows/$workflow/runs" -f event=push -f branch=main -f head_sha="$sha" -F per_page=1)
        result=$(jq -r --arg sha "$sha" '[.workflow_runs[] | select(.head_sha==$sha and .head_branch=="main" and .event=="push")][0] | if .status=="completed" then .conclusion else "pending" end' <<< "$data")
        if [[ ${2:-} == --wait ]]; then
            echo "$workflow at ${sha:0:12}: $result ($SECONDS seconds elapsed)"
        fi
        case "$result" in
            success) urls+=("$(jq -er '.workflow_runs[0].html_url' <<< "$data")") ;;
            pending) waiting=true ;;
            *) echo "$workflow ended with $result"; exit 1 ;;
        esac
    done
    if [[ $waiting == false ]]; then printf '%s\n' "${urls[@]}"; exit 0; fi
    [[ ${2:-} == --wait && $SECONDS -lt $deadline ]] || { echo "Required main checks incomplete"; exit 1; }
    echo "Deployment continues automatically after both checks pass. Checking again in 30 seconds."
    sleep 30
done
