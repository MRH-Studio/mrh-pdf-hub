#!/usr/bin/env bash
set -euo pipefail
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libreoffice-writer libreoffice-calc libreoffice-impress tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr default-jre-headless fonts-liberation icc-profiles-free
bin="$RUNNER_TEMP/mrh-native"
mkdir -p "$bin"
mongo=$(docker create mongo:8.0-noble)
trap 'docker rm "$mongo" >/dev/null' EXIT
for tool in mongod mongodump mongorestore; do
    docker cp -L "$mongo:/usr/bin/$tool" "$bin/$tool"
    "$bin/$tool" --version >/dev/null
done
curl -fsSL --retry 3 https://software.verapdf.org/releases/1.30/verapdf-greenfield-1.30.4-installer.zip -o "$bin/validator.zip"
echo "04415ef3f149526a3048b9889723e81320ddf013bd891bcc7f0f297f3eadcc23  $bin/validator.zip" | sha256sum --check --status
unzip -q "$bin/validator.zip" -d "$bin/installer"
sed "s|/opt/verapdf|$bin/verapdf|" deploy/validator-install.xml > "$bin/install.xml"
java -Djava.awt.headless=true -jar "$bin"/installer/*/*.jar "$bin/install.xml"
jar="$bin/verapdf/bin/cli-1.30.4.jar"
test -s "$jar"
echo "VERAPDF_CLI=$jar" >> "$GITHUB_ENV"
echo "$bin" >> "$GITHUB_PATH"
python -m playwright install --with-deps chromium
