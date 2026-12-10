#!/usr/bin/env bash
# One-command wrapper around the transcription API: starts the native MLX
# inference service and the Docker API when they are down, uploads the given
# media files, waits for the jobs and saves the transcripts.
#
# Usage: ./transcribe.sh [options] <file> [<file> ...]
#
# Settings are read from $ROOT/.env (see .env.example); real environment
# variables win over the file.
#
# Environment overrides:
#   API_URL             full API URL; wins over API_BASE_URL/API_PORT
#   API_BASE_URL        scheme and host clients use, default http://localhost
#   API_PORT            API port, default 8000 (also the Docker host port);
#                       API_BASE_URL + API_PORT default to http://localhost:8000
#   INFERENCE_URL       default http://localhost:8765
#   TRANSCRIBE_TIMEOUT  per-file timeout in seconds, default 3600
#   START_TIMEOUT       service start timeout in seconds
#                       (default 900 for inference, 180 for the API)
set -euo pipefail

ROOT=$(cd "$(dirname "$0")" && pwd)

# shellcheck source=scripts/load_env.sh
. "$ROOT/scripts/load_env.sh"
load_env_file "$ROOT/.env"
resolve_api_url || exit 2

INFERENCE_URL=${INFERENCE_URL:-http://localhost:8765}
TRANSCRIBE_TIMEOUT=${TRANSCRIBE_TIMEOUT:-3600}
INFERENCE_START_TIMEOUT=${START_TIMEOUT:-900}
API_START_TIMEOUT=${START_TIMEOUT:-180}
LOG_DIR="$ROOT/logs"
PID_FILE="$LOG_DIR/inference.pid"

LANGUAGE=auto
TRANSLATE_TO=""
BILINGUAL=0
VARIANT=""
FORMATS_IN=txt,srt
FORMATS=""
FORMATS_LIST=""
OUTPUT_DIR=./transcripts
MODE=verbatim
WORD_TIMESTAMPS=true
PRINT_TEXT=0
NO_START=0
STOP=0

STARTED_SOMETHING=0
INFERENCE_PID=""
CURRENT_JOB_ID=""
USED_STEMS=""

TMP_FILES=$(mktemp "${TMPDIR:-/tmp}/transcribe-files.XXXXXX")
TMP_RESP=$(mktemp "${TMPDIR:-/tmp}/transcribe-response.XXXXXX")
TMP_JSON=$(mktemp "${TMPDIR:-/tmp}/transcribe-result.XXXXXX")
TMP_TXT=$(mktemp "${TMPDIR:-/tmp}/transcribe-text.XXXXXX")

cleanup() {
  rm -f "$TMP_FILES" "$TMP_RESP" "$TMP_JSON" "$TMP_TXT"
}
trap cleanup EXIT

usage() {
  cat <<'EOF'
Usage: ./transcribe.sh [options] <file> [<file> ...]

Transcribe audio or video files (Korean, English, Japanese, Chinese) with
Cohere Transcribe 2 on the Apple GPU. Starts the services if needed.

Options:
  -l, --language LANG   ko | en | ja | zh | auto     (default: auto)
  -f, --format LIST     comma list of txt,srt,vtt,json, or all  (default: txt,srt)
  -o, --output DIR      where to write transcripts   (default: ./transcripts)
  -m, --mode MODE       verbatim | clean             (default: verbatim)
      --no-timestamps   skip word timestamps (srt/vtt fall back to ~35 s segments)
  -p, --print           also print the text transcript to stdout
  -t, --translate LANG  also save a translation: ko, en, ja or zh
      --bilingual       write the translation and the original line together
      --no-start        fail instead of starting services that are down
      --stop            stop the inference service and the Docker API, then exit
  -h, --help            show this help

Examples:
  ./transcribe.sh media/meeting_korean.mp4
  ./transcribe.sh -l ko -f all -o out meeting.mp4 interview.m4a
  ./transcribe.sh -l en -t ko movie.mp4   # also writes movie.ko.srt
  ./transcribe.sh --stop
EOF
}

fail_usage() {
  echo "error: $*" >&2
  usage >&2
  exit 2
}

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

add_file() {
  if [ ! -f "$1" ]; then
    echo "error: not a file: $1" >&2
    exit 1
  fi
  printf '%s\n' "$1" >> "$TMP_FILES"
}

add_format() {
  case ",$FORMATS," in
    *",$1,"*) ;;
    *) FORMATS=${FORMATS:+$FORMATS,}$1 ;;
  esac
}

stem_is_used() {
  local used
  while IFS= read -r used; do
    if [ "$used" = "$1" ]; then
      return 0
    fi
  done <<EOF
$USED_STEMS
EOF
  return 1
}

stop_services() {
  echo "stopping the Docker API ..."
  if docker info >/dev/null 2>&1; then
    if docker compose -f "$ROOT/docker-compose.yml" down; then
      echo "  stopped the Docker API"
    else
      echo "  warning: 'docker compose down' failed" >&2
    fi
  else
    echo "  Docker is not running; nothing to stop."
  fi

  local pid="" candidate="" cmd="" port="" waited=0
  if [ -f "$PID_FILE" ]; then
    pid=$(cat "$PID_FILE" 2>/dev/null || true)
    if [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; then
      pid=""
    fi
  fi
  if [ -z "$pid" ]; then
    port=${INFERENCE_URL##*:}
    port=${port%%/*}
    case "$port" in
      '' | *[!0-9]*) port=8765 ;;
    esac
    candidate=$(lsof -nP -iTCP:"$port" -sTCP:LISTEN -t 2>/dev/null || true)
    candidate=$(printf '%s\n' "$candidate" | head -n 1)
    if [ -n "$candidate" ]; then
      cmd=$(ps -o command= -p "$candidate" 2>/dev/null || true)
      case "$cmd" in
        *uvicorn*app.main:app*) pid=$candidate ;;
        *)
          echo "  not stopping pid $candidate on port $port (not the inference service)" >&2
          ;;
      esac
    fi
  fi

  if [ -n "$pid" ]; then
    echo "stopping the inference service (pid $pid) ..."
    kill "$pid" 2>/dev/null || true
    while kill -0 "$pid" 2>/dev/null && [ "$waited" -lt 10 ]; do
      sleep 1
      waited=$((waited + 1))
    done
    if kill -0 "$pid" 2>/dev/null; then
      echo "  warning: the inference service (pid $pid) is still running" >&2
    else
      echo "  stopped the inference service"
    fi
  else
    echo "  the inference service is not running."
  fi
  rm -f "$PID_FILE"
}

ensure_inference() {
  local response loaded start elapsed started_here=0 polls=0
  if response=$(curl -fsS --max-time 3 "$INFERENCE_URL/health" 2>/dev/null); then
    loaded=$(printf '%s' "$response" | json_field loaded)
    if [ "$loaded" = "true" ]; then
      return 0
    fi
    echo "inference service is up but the model is not loaded yet; waiting up to ${INFERENCE_START_TIMEOUT}s ..."
  else
    if [ "$NO_START" -eq 1 ]; then
      echo "error: the inference service is not reachable at $INFERENCE_URL/health" >&2
      echo "hint: start it with 'make inference' (or run ./transcribe.sh without --no-start)" >&2
      exit 1
    fi
    echo "starting inference service (first run downloads ~4.3 GB) ..."
    mkdir -p "$LOG_DIR"
    nohup "$ROOT/inference/run.sh" > "$LOG_DIR/inference.log" 2>&1 &
    INFERENCE_PID=$!
    echo "$INFERENCE_PID" > "$PID_FILE"
    STARTED_SOMETHING=1
    started_here=1
  fi

  start=$(date +%s)
  printf '  '
  while :; do
    if [ "$started_here" -eq 1 ] && ! kill -0 "$INFERENCE_PID" 2>/dev/null; then
      printf '\n'
      echo "error: the inference service exited while starting" >&2
      tail -n 20 "$LOG_DIR/inference.log" >&2 || true
      exit 1
    fi
    if response=$(curl -fsS --max-time 3 "$INFERENCE_URL/health" 2>/dev/null); then
      loaded=$(printf '%s' "$response" | json_field loaded)
      if [ "$loaded" = "true" ]; then
        elapsed=$(( $(date +%s) - start ))
        printf ' ready (%ss)\n' "$elapsed"
        return 0
      fi
    fi
    elapsed=$(( $(date +%s) - start ))
    if [ "$elapsed" -ge "$INFERENCE_START_TIMEOUT" ]; then
      printf '\n'
      echo "error: the inference service did not finish loading within ${INFERENCE_START_TIMEOUT}s" >&2
      if [ "$started_here" -eq 1 ]; then
        tail -n 20 "$LOG_DIR/inference.log" >&2 || true
      fi
      exit 1
    fi
    printf '.'
    polls=$((polls + 1))
    if [ $((polls % 15)) -eq 0 ]; then
      printf '[%ss]' "$elapsed"
    fi
    sleep 2
  done
}

ensure_api() {
  local response status start elapsed upstream
  if response=$(curl -fsS --max-time 5 "$API_URL/health" 2>/dev/null); then
    status=$(printf '%s' "$response" | json_field status)
    if [ "$status" = "ok" ]; then
      return 0
    fi
    echo "the API is up but reports '$status'; waiting up to 30s for the inference service ..."
    start=$(date +%s)
    while :; do
      sleep 2
      if response=$(curl -fsS --max-time 5 "$API_URL/health" 2>/dev/null); then
        status=$(printf '%s' "$response" | json_field status)
        if [ "$status" = "ok" ]; then
          return 0
        fi
      fi
      elapsed=$(( $(date +%s) - start ))
      if [ "$elapsed" -ge 30 ]; then
        upstream=$(printf '%s' "$response" | json_field inference.error)
        echo "error: the API is up but cannot reach the inference service: ${upstream:-unknown error}" >&2
        echo "hint: check the inference service and INFERENCE_URL" >&2
        exit 1
      fi
    done
  fi

  if [ "$NO_START" -eq 1 ]; then
    echo "error: the API is not reachable at $API_URL/health" >&2
    echo "hint: start it with 'make up' (or run ./transcribe.sh without --no-start)" >&2
    exit 1
  fi
  if ! docker info >/dev/null 2>&1; then
    echo "error: Docker is not running — start OrbStack or Docker Desktop" >&2
    exit 1
  fi
  echo "starting the Docker API ..."
  if ! docker compose -f "$ROOT/docker-compose.yml" up -d api; then
    echo "error: 'docker compose up -d api' failed" >&2
    exit 1
  fi
  STARTED_SOMETHING=1
  start=$(date +%s)
  printf '  waiting for the API '
  while :; do
    if response=$(curl -fsS --max-time 5 "$API_URL/health" 2>/dev/null); then
      status=$(printf '%s' "$response" | json_field status)
      if [ "$status" = "ok" ]; then
        elapsed=$(( $(date +%s) - start ))
        printf ' ready (%ss)\n' "$elapsed"
        return 0
      fi
    fi
    elapsed=$(( $(date +%s) - start ))
    if [ "$elapsed" -ge "$API_START_TIMEOUT" ]; then
      printf '\n'
      echo "error: the API did not become healthy within ${API_START_TIMEOUT}s" >&2
      docker compose -f "$ROOT/docker-compose.yml" logs --tail 30 api >&2 || true
      exit 1
    fi
    printf '.'
    sleep 2
  done
}

transcribe_file() {
  local path=$1
  local base stem candidate n job_id http_code status last_status
  local job_start elapsed wall wall_start media_duration processing job_error
  local ok=1 fmt target
  local translation_language="" translation_error="" print_url

  if [ -n "$TRANSLATE_TO" ]; then
    echo "▶ $path (language=$LANGUAGE) → $TRANSLATE_TO"
  else
    echo "▶ $path (language=$LANGUAGE)"
  fi
  wall_start=$(date +%s)

  # curl treats ',' and ';' inside an @filename specially; the embedded double
  # quotes make it take the whole path literally. The form fields go through
  # "$@" so the translation field is only sent when it is set.
  set -- -X POST "$API_URL/v1/transcriptions" \
    -F "file=@\"$path\"" \
    --form-string "language=$LANGUAGE" \
    --form-string "transcript_mode=$MODE" \
    --form-string "word_timestamps=$WORD_TIMESTAMPS"
  if [ -n "$TRANSLATE_TO" ]; then
    set -- "$@" --form-string "translate_to=$TRANSLATE_TO"
  fi
  if ! http_code=$(curl -sS --max-time 600 -o "$TMP_RESP" -w '%{http_code}' "$@"); then
    echo "  ✗ upload failed: could not reach $API_URL" >&2
    return 1
  fi
  if [ "$http_code" != "202" ]; then
    echo "  ✗ upload failed (HTTP $http_code): $(cat "$TMP_RESP")" >&2
    return 1
  fi
  if ! job_id=$(json_field id < "$TMP_RESP"); then
    echo "  ✗ could not read a job id from the API response" >&2
    return 1
  fi
  if [ -z "$job_id" ]; then
    echo "  ✗ could not read a job id from the API response" >&2
    return 1
  fi
  echo "  job $job_id queued"

  job_start=$(date +%s)
  last_status=""
  CURRENT_JOB_ID=$job_id
  trap 'printf "\n"; echo "interrupted — job $CURRENT_JOB_ID keeps running in the API" >&2; exit 130' INT
  while :; do
    elapsed=$(( $(date +%s) - job_start ))
    if ! curl -fsS --max-time 30 -o "$TMP_RESP" "$API_URL/v1/transcriptions/$job_id" 2>/dev/null; then
      trap - INT
      echo "  ✗ could not poll job $job_id" >&2
      return 1
    fi
    if ! status=$(json_field status < "$TMP_RESP"); then
      trap - INT
      echo "  ✗ the API returned an unreadable job document" >&2
      return 1
    fi
    if [ "$status" != "$last_status" ]; then
      if [ -t 1 ]; then
        printf '\r  [%ss] %s' "$elapsed" "$status"
      else
        printf '  [%ss] %s\n' "$elapsed" "$status"
      fi
      last_status=$status
    fi
    case "$status" in
      completed)
        if [ -t 1 ]; then
          printf '\n'
        fi
        break
        ;;
      failed)
        if [ -t 1 ]; then
          printf '\n'
        fi
        trap - INT
        job_error=$(json_field error < "$TMP_RESP" || true)
        echo "  ✗ job $job_id failed: ${job_error:-unknown error}" >&2
        return 1
        ;;
    esac
    if [ "$elapsed" -ge "$TRANSCRIBE_TIMEOUT" ]; then
      trap - INT
      echo "  ✗ timed out after ${TRANSCRIBE_TIMEOUT}s (job $job_id is still $status)" >&2
      return 1
    fi
    sleep 2
  done
  trap - INT

  media_duration=$(json_field media_duration < "$TMP_RESP" || true)
  processing=""
  if curl -fsS --max-time 120 -o "$TMP_JSON" \
      "$API_URL/v1/transcriptions/$job_id/transcript?format=json" 2>/dev/null; then
    processing=$(json_field processing_seconds < "$TMP_JSON" || true)
  fi

  mkdir -p "$OUTPUT_DIR"
  base=$(basename "$path")
  stem=${base%.*}
  if [ -z "$stem" ]; then
    stem=$base
  fi
  candidate=$stem
  n=1
  while stem_is_used "$candidate"; do
    n=$((n + 1))
    candidate="$stem-$n"
  done
  USED_STEMS="$USED_STEMS$candidate"$'\n'

  for fmt in $FORMATS_LIST; do
    target="$OUTPUT_DIR/$candidate.$fmt"
    if curl -fsS --max-time 120 \
        "$API_URL/v1/transcriptions/$job_id/transcript?format=$fmt" \
        -o "$target" 2>/dev/null; then
      if [ -s "$target" ]; then
        echo "  ✓ wrote $target"
      else
        rm -f "$target"
        echo "  ✗ the $fmt transcript is empty" >&2
        ok=0
      fi
    else
      rm -f "$target"
      echo "  ✗ could not download the $fmt transcript" >&2
      ok=0
    fi
  done

  if [ -n "$TRANSLATE_TO" ]; then
    translation_language=$(json_field translation.language < "$TMP_JSON" 2>/dev/null || true)
    if [ -z "$translation_language" ]; then
      translation_error=$(json_field translation_error < "$TMP_JSON" 2>/dev/null || true)
      echo "  ! no translation: ${translation_error:-unknown reason}" >&2
    else
      for fmt in $FORMATS_LIST; do
        case "$fmt" in
          json) continue ;;
        esac
        target="$OUTPUT_DIR/$candidate.$TRANSLATE_TO.$fmt"
        if curl -fsS --max-time 120 \
            "$API_URL/v1/transcriptions/$job_id/transcript?format=$fmt&variant=$VARIANT" \
            -o "$target" 2>/dev/null; then
          if [ -s "$target" ]; then
            echo "  ✓ wrote $target"
          else
            rm -f "$target"
            echo "  ✗ the $fmt translation is empty" >&2
            ok=0
          fi
        else
          rm -f "$target"
          echo "  ✗ could not download the $fmt translation" >&2
          ok=0
        fi
      done
    fi
  fi

  wall=$(( $(date +%s) - wall_start ))
  python3 -c '
import sys

wall = int(sys.argv[1])
media = float(sys.argv[2] or 0)
processing = float(sys.argv[3] or 0)
base = processing if processing > 0 else (wall if wall > 0 else 0)
rtf = media / base if base > 0 else 0.0
print(f"  done in {wall}s (media {media:.1f}s, {rtf:.2f}x real time)")
' "$wall" "${media_duration:-0}" "${processing:-0}"

  if [ "$ok" -ne 1 ]; then
    echo "  ✗ some transcripts could not be saved; job $job_id was kept" >&2
    return 1
  fi

  if [ "$PRINT_TEXT" -eq 1 ]; then
    print_url="$API_URL/v1/transcriptions/$job_id/transcript?format=txt"
    if [ -n "$TRANSLATE_TO" ] && [ -n "$translation_language" ]; then
      print_url="$print_url&variant=$VARIANT"
    fi
    if curl -fsS --max-time 120 "$print_url" -o "$TMP_TXT" 2>/dev/null; then
      echo
      cat "$TMP_TXT"
      echo
    else
      echo "  ✗ could not download the txt transcript to print it" >&2
      return 1
    fi
  fi

  # The transcript is saved; do not let ./data grow.
  curl -fsS --max-time 30 -X DELETE "$API_URL/v1/transcriptions/$job_id" \
    >/dev/null 2>&1 || true
  return 0
}

# -- options ------------------------------------------------------------------

while [ "$#" -gt 0 ]; do
  case "$1" in
    -h | --help)
      usage
      exit 0
      ;;
    -l | --language)
      [ "$#" -ge 2 ] || fail_usage "$1 requires a value"
      LANGUAGE=$2
      shift 2
      ;;
    -f | --format)
      [ "$#" -ge 2 ] || fail_usage "$1 requires a value"
      FORMATS_IN=$2
      shift 2
      ;;
    -o | --output)
      [ "$#" -ge 2 ] || fail_usage "$1 requires a value"
      OUTPUT_DIR=$2
      shift 2
      ;;
    -m | --mode)
      [ "$#" -ge 2 ] || fail_usage "$1 requires a value"
      MODE=$2
      shift 2
      ;;
    -t | --translate)
      [ "$#" -ge 2 ] || fail_usage "$1 requires a value"
      TRANSLATE_TO=$(printf '%s' "$2" | tr '[:upper:]' '[:lower:]')
      case "$TRANSLATE_TO" in
        ko | en | ja | zh) ;;
        *)
          echo "error: invalid translation language '$TRANSLATE_TO' (use ko, en, ja or zh)" >&2
          exit 2
          ;;
      esac
      shift 2
      ;;
    --bilingual)
      BILINGUAL=1
      shift
      ;;
    --no-timestamps)
      WORD_TIMESTAMPS=false
      shift
      ;;
    -p | --print)
      PRINT_TEXT=1
      shift
      ;;
    --no-start)
      NO_START=1
      shift
      ;;
    --stop)
      STOP=1
      shift
      ;;
    --)
      shift
      while [ "$#" -gt 0 ]; do
        add_file "$1"
        shift
      done
      ;;
    -*)
      fail_usage "unknown option: $1"
      ;;
    *)
      add_file "$1"
      shift
      ;;
  esac
done

LANGUAGE=$(printf '%s' "$LANGUAGE" | tr '[:upper:]' '[:lower:]')
case "$LANGUAGE" in
  ko | en | ja | zh | auto) ;;
  *)
    echo "error: invalid language '$LANGUAGE' (use ko, en, ja, zh or auto)" >&2
    exit 2
    ;;
esac

MODE=$(printf '%s' "$MODE" | tr '[:upper:]' '[:lower:]')
case "$MODE" in
  verbatim | clean) ;;
  *)
    echo "error: invalid mode '$MODE' (use verbatim or clean)" >&2
    exit 2
    ;;
esac

if [ "$BILINGUAL" -eq 1 ]; then
  if [ -z "$TRANSLATE_TO" ]; then
    fail_usage "--bilingual requires --translate"
  fi
  VARIANT=bilingual
elif [ -n "$TRANSLATE_TO" ]; then
  VARIANT=translation
fi

FORMATS_RAW=$(printf '%s' "$FORMATS_IN" | tr '[:upper:]' '[:lower:]')
old_ifs=$IFS
IFS=,
for fmt in $FORMATS_RAW; do
  case "$fmt" in
    all)
      add_format txt
      add_format srt
      add_format vtt
      add_format json
      ;;
    txt | srt | vtt | json)
      add_format "$fmt"
      ;;
    *)
      IFS=$old_ifs
      echo "error: invalid format '$fmt' (use txt, srt, vtt, json or all)" >&2
      exit 2
      ;;
  esac
done
IFS=$old_ifs
if [ -z "$FORMATS" ]; then
  echo "error: at least one format is required (txt, srt, vtt, json or all)" >&2
  exit 2
fi
FORMATS_LIST=$(printf '%s\n' "$FORMATS" | tr ',' ' ')

if [ "$STOP" -eq 1 ]; then
  stop_services
  exit 0
fi

if [ ! -s "$TMP_FILES" ]; then
  fail_usage "no input files"
fi

# -- run ----------------------------------------------------------------------

ensure_inference
ensure_api

success=0
failed=0
total=0
while IFS= read -r file; do
  total=$((total + 1))
  if transcribe_file "$file"; then
    success=$((success + 1))
  else
    failed=$((failed + 1))
  fi
done < "$TMP_FILES"

if [ "$total" -gt 1 ]; then
  echo "$success succeeded, $failed failed"
fi
if [ "$STARTED_SOMETHING" -eq 1 ]; then
  echo "services left running — stop them with ./transcribe.sh --stop"
fi
if [ "$failed" -gt 0 ]; then
  exit 1
fi
exit 0
