#!/usr/bin/env bash
# Build, test and package the Media Transcriber Jellyfin plugin inside Docker.
# Requires Docker; no local .NET SDK is needed.
set -euo pipefail

DIR=$(cd "$(dirname "$0")" && pwd)
cd "$DIR"

VERSION=1.0.0.0
IMAGE=${DOTNET_SDK_IMAGE:-mcr.microsoft.com/dotnet/sdk:9.0}
OUT=dist/MediaTranscriber_$VERSION
ZIP=dist/MediaTranscriber_$VERSION.zip

if ! docker info >/dev/null 2>&1; then
  echo "error: Docker is not running or not reachable. Start Docker and retry." >&2
  exit 1
fi

DOCKER_TEST="dotnet test Jellyfin.Plugin.MediaTranscriber.sln -c Release"
if [ "${SKIP_TESTS:-0}" = "1" ]; then
  DOCKER_TEST="echo 'SKIP_TESTS=1: skipping tests'"
fi

docker run --rm \
  -v "$DIR":/src \
  -v media-transcriber-nuget:/root/.nuget/packages \
  -w /src \
  "$IMAGE" \
  bash -c "$DOCKER_TEST && rm -rf $OUT && dotnet publish Jellyfin.Plugin.MediaTranscriber/Jellyfin.Plugin.MediaTranscriber.csproj -c Release -o $OUT"

# Jellyfin provides its own assemblies; only ship the plugin dll (and symbols).
find "$OUT" -mindepth 1 -maxdepth 1 \
  ! -name 'Jellyfin.Plugin.MediaTranscriber.dll' \
  ! -name 'Jellyfin.Plugin.MediaTranscriber.pdb' \
  -exec rm -rf {} +

rm -f "$ZIP"
if command -v zip >/dev/null 2>&1; then
  (cd dist && zip -qr "MediaTranscriber_$VERSION.zip" "MediaTranscriber_$VERSION")
else
  ditto -c -k --keepParent "$OUT" "$ZIP"
fi

echo "Built $DIR/$ZIP"
