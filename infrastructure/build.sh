#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
dest=$(mktemp -d)
trap 'rm -rf "$dest"' EXIT
uv pip install --target "$dest" --python-version 3.13 --python-platform x86_64-manylinux_2_34 --only-binary :all: -r requirements.lock
mkdir "$dest/ura"
cp ura/{__init__,core,cloud}.py "$dest/ura/"
(cd "$dest" && zip -qr bundle.zip .)
mv "$dest/bundle.zip" infrastructure/ura.zip
