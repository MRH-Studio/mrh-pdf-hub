#!/usr/bin/env bash
# Download only the immutable artifact ID returned by this run's hosted job.
set -euo pipefail
umask 077
[[ $BUNDLE_ID =~ ^[0-9]+$ && $BUNDLE_SHA256 =~ ^[a-f0-9]{64}$ ]]
work=$(mktemp -d "$RUNNER_TEMP/mrh-images.XXXXXXXX")
trap 'rm -f -- "$work/images.zip" "$work/pdf-hub.tar.gz"; rmdir "$work"' EXIT
printf 'header = "Authorization: Bearer %s"\n' "$GH_TOKEN" |
    curl --config - --proto '=https' -fsSL --retry 3 --output "$work/images.zip" \
        "$GITHUB_API_URL/repos/$GITHUB_REPOSITORY/actions/artifacts/$BUNDLE_ID/zip"
python3 - "$work" <<'PY'
import shutil
import sys
import zipfile
from pathlib import Path

folder = Path(sys.argv[1])
with zipfile.ZipFile(folder / "images.zip") as archive:
    item = archive.getinfo("pdf-hub.tar.gz")
    if item.file_size > 3 * 1024**3:
        raise SystemExit("Image bundle exceeds staging budget")
    with archive.open(item) as src, (folder / item.filename).open("xb") as dst:
        shutil.copyfileobj(src, dst, 1024 * 1024)
PY
printf '%s  %s\n' "$BUNDLE_SHA256" "$work/pdf-hub.tar.gz" | sha256sum --check --status
docker image load --input "$work/pdf-hub.tar.gz"
