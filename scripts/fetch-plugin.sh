#!/usr/bin/env bash
set -euo pipefail

VERSION="v3.4.3"
REPO="openbao/openbao-plugin-secrets-oauthapp"
ASSET="openbao-plugin-secrets-oauthapp-${VERSION}-linux-amd64.tar.xz"
BUILD_DIR=".build/openbao"

mkdir -p "$BUILD_DIR"

METADATA=$(curl -fsSL \
  "https://api.github.com/repos/${REPO}/releases/tags/${VERSION}")

URL=$(jq -er --arg name "$ASSET" \
  '.assets[] | select(.name == $name) | .browser_download_url' \
  <<< "$METADATA")

DIGEST=$(jq -er --arg name "$ASSET" \
  '.assets[] | select(.name == $name) | .digest' \
  <<< "$METADATA")

curl -fL "$URL" -o "$BUILD_DIR/$ASSET"

echo "${DIGEST#sha256:}  $BUILD_DIR/$ASSET" | sha256sum -c -

mkdir -p "$BUILD_DIR/extracted"

tar -xJf "$BUILD_DIR/$ASSET" -C "$BUILD_DIR/extracted"

PLUGIN=$(find "$BUILD_DIR/extracted" -type f \
  -name 'openbao-plugin-secrets-oauthapp*' \
  ! -name '*.sha256*' | head -n 1)

if [ -z "$PLUGIN" ]; then
  echo "Plugin binary not found"
  exit 1
fi

install -m 0755 "$PLUGIN" "$BUILD_DIR/oauthapp"

echo "OAuthApp plugin downloaded and verified."
