#!/usr/bin/env bash
# Build, test and package the Media Transcriber Jellyfin plugin inside Docker.
# Requires Docker; no local .NET SDK is needed.
set -euo pipefail

DIR=$(cd "$(dirname "$0")" && pwd)
cd "$DIR"

CSPROJ=Jellyfin.Plugin.MediaTranscriber/Jellyfin.Plugin.MediaTranscriber.csproj
VERSION=$(sed -n 's:.*<AssemblyVersion>\(.*\)</AssemblyVersion>.*:\1:p' "$CSPROJ" | head -n1)
if [ -z "$VERSION" ]; then
  echo "error: could not read <AssemblyVersion> from $CSPROJ" >&2
  exit 1
fi
if ! printf '%s' "$VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$'; then
  echo "error: unexpected AssemblyVersion '$VERSION' (want N.N.N.N)" >&2
  exit 1
fi

IMAGE=${DOTNET_SDK_IMAGE:-mcr.microsoft.com/dotnet/sdk:9.0}
OUT=dist/MediaTranscriber_$VERSION
REPO=dist/repo
ZIP=$REPO/MediaTranscriber_$VERSION.zip
OLD_ZIP=dist/MediaTranscriber_$VERSION.zip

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

# Flat repository zip: only the dll at the root, as Jellyfin extracts it directly.
# Never recreate dist/ or dist/repo/ (the API container bind-mounts dist/).
mkdir -p "$REPO"
rm -f "$ZIP" "$OLD_ZIP"
if command -v zip >/dev/null 2>&1; then
  (cd "$OUT" && zip -j -q "$DIR/$ZIP" Jellyfin.Plugin.MediaTranscriber.dll)
else
  python3 - "$OUT/Jellyfin.Plugin.MediaTranscriber.dll" "$ZIP" <<'PY'
import sys
import zipfile

dll, out = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.write(dll, arcname="Jellyfin.Plugin.MediaTranscriber.dll")
PY
fi

python3 make_manifest.py "$REPO" --changelog "${CHANGELOG:-Version $VERSION}"

echo "Built $DIR/$OUT"
echo "Built $DIR/$ZIP"

API_URL=""
if [ -f ../scripts/load_env.sh ]; then
  # shellcheck source=../scripts/load_env.sh
  . ../scripts/load_env.sh
  load_env_file ../.env || true
  resolve_api_url || true
fi
if [ -n "${API_URL:-}" ]; then
  echo "Repository: $API_URL/jellyfin/manifest.json"
else
  echo "Repository: http://<api-host>:<port>/jellyfin/manifest.json"
fi
