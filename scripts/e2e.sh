#!/usr/bin/env bash
# End-to-end check: upload media through the Docker API, wait for the native
# MLX inference service, and download every transcript format.
#
# Usage: scripts/e2e.sh <media file> [language=auto]
#
# Settings are read from $ROOT/.env (see .env.example); real environment
# variables win over the file.
#
# Environment overrides:
#   API_URL          full API URL; wins over API_BASE_URL/API_PORT
#   API_BASE_URL     scheme and host clients use, default http://localhost
#   API_PORT         API port, default 8000
#   INFERENCE_URL    default http://localhost:8765
#   E2E_TIMEOUT      seconds before giving up, default 1800
#   E2E_OUT          output directory, default out
set -euo pipefail

usage() {
  echo "usage: $(basename "$0") <media file> [language=auto]" >&2
  exit 2
}

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  usage
fi
if [ "$#" -lt 1 ]; then
  usage
fi

MEDIA=$1
LANGUAGE=${2:-auto}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
# shellcheck source=scripts/load_env.sh
. "$ROOT/scripts/load_env.sh"
load_env_file "$ROOT/.env"
resolve_api_url || exit 2
INFERENCE_URL=${INFERENCE_URL:-http://localhost:8765}
E2E_TIMEOUT=${E2E_TIMEOUT:-1800}
POLL_INTERVAL=${POLL_INTERVAL:-3}
OUT_DIR=${E2E_OUT:-out}

if [ ! -f "$MEDIA" ]; then
  echo "error: media file not found: $MEDIA" >&2
  exit 1
fi

script_start=$(date +%s)

# Read one field from a JSON document on stdin. A dotted path walks nested
# objects, e.g. "inference.status". Empty output means the field is missing.
json_field() {
  python3 -c '
import json
import sys

field = sys.argv[1]
try:
    value = json.load(sys.stdin)
except ValueError:
    sys.exit("error: response was not valid JSON")
for key in field.split("."):
    if not isinstance(value, dict):
        value = None
        break
    value = value.get(key)
if value is None:
    print("")
elif isinstance(value, bool):
    print("true" if value else "false")
else:
    print(value)
' "$1"
}

check_health() {
  local name=$1
  local url=$2
  local hint=$3
  local response
  if ! response=$(curl -fsS --max-time 5 "$url/health" 2>/dev/null); then
    echo "error: $name is not reachable at $url/health" >&2
    echo "hint: $hint" >&2
    exit 1
  fi
  printf '%s' "$response"
}

echo "checking inference service at $INFERENCE_URL ..."
inference_health=$(check_health "inference service" "$INFERENCE_URL" \
  "start it with 'make inference' (native MLX, needs Apple Silicon)")
inference_model=$(printf '%s' "$inference_health" | json_field model)
inference_loaded=$(printf '%s' "$inference_health" | json_field loaded)
echo "inference: model=$inference_model loaded=$inference_loaded"

echo "checking API at $API_URL ..."
api_health=$(check_health "API" "$API_URL" "start it with 'make up'")
api_status=$(printf '%s' "$api_health" | json_field status)
if [ "$api_status" != "ok" ]; then
  api_error=$(printf '%s' "$api_health" | json_field inference.error)
  echo "error: the API is up but cannot reach the inference service: $api_error" >&2
  echo "hint: check the inference service and INFERENCE_URL" >&2
  exit 1
fi
echo "API: status=$api_status"

echo "uploading $MEDIA (language=$LANGUAGE) ..."
response=$(curl -fsS --max-time 300 -X POST "$API_URL/v1/transcriptions" \
  -F "file=@$MEDIA" \
  -F "language=$LANGUAGE" \
  -F "word_timestamps=true")
job_id=$(printf '%s' "$response" | json_field id)
if [ -z "$job_id" ]; then
  echo "error: could not read a job id from the API response: $response" >&2
  exit 1
fi
echo "job $job_id queued"

last_status=""
while :; do
  elapsed=$(( $(date +%s) - script_start ))
  if ! job_json=$(curl -fsS --max-time 30 "$API_URL/v1/transcriptions/$job_id"); then
    echo "error: could not poll job $job_id" >&2
    exit 1
  fi
  status=$(printf '%s' "$job_json" | json_field status)
  if [ "$status" != "$last_status" ]; then
    echo "[${elapsed}s] status=$status"
    last_status=$status
  fi
  case "$status" in
    completed)
      break
      ;;
    failed)
      error=$(printf '%s' "$job_json" | json_field error)
      echo "error: job $job_id failed: ${error:-unknown error}" >&2
      exit 1
      ;;
  esac
  if [ "$elapsed" -ge "$E2E_TIMEOUT" ]; then
    echo "error: timed out after ${E2E_TIMEOUT}s (job status: ${status:-unknown})" >&2
    exit 1
  fi
  sleep "$POLL_INTERVAL"
done
wall_time=$(( $(date +%s) - script_start ))

mkdir -p "$OUT_DIR"
stem=$(basename "$MEDIA")
stem=${stem%.*}
for format in json txt srt vtt; do
  target="$OUT_DIR/$stem.$format"
  curl -fsS --max-time 120 \
    "$API_URL/v1/transcriptions/$job_id/transcript?format=$format" -o "$target"
  if [ ! -s "$target" ]; then
    echo "error: downloaded $format transcript is empty: $target" >&2
    exit 1
  fi
  echo "wrote $target"
done

media_duration=$(printf '%s' "$job_json" | json_field media_duration)
processing=$(python3 -c '
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    data = json.load(handle)
value = data.get("processing_seconds")
print("" if value is None else value)
' "$OUT_DIR/$stem.json")

python3 - "$media_duration" "$processing" "$wall_time" <<'PY'
import sys

media = float(sys.argv[1]) if sys.argv[1] else 0.0
processing = float(sys.argv[2]) if sys.argv[2] else 0.0
wall = int(sys.argv[3])
print(f"wall time: {wall} s")
print(f"media duration: {media:.1f} s")
print(f"inference processing: {processing:.1f} s")
if processing > 0:
    print(f"real-time factor: {media / processing:.2f}x (media / processing)")
else:
    print("real-time factor: n/a (processing_seconds was 0)")
PY
