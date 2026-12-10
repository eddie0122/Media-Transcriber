#!/usr/bin/env bash
# Bring the whole Media Transcriber product up on this Mac: the Docker engine,
# the native MLX inference service, the Jellyfin plugin repository and the
# Dockerised API. Also stops everything, shows a status summary and can
# register itself to run at login.
#
# Usage: ./boot.sh [start|stop|restart|status|enable-autostart|disable-autostart] [options]
#
# Settings are read from $ROOT/.env (see .env.example); real environment
# variables win over the file.
#
# Bash 3.2 compatible (macOS /bin/bash).
set -euo pipefail

ROOT=$(cd "$(dirname "$0")" && pwd)

# shellcheck source=scripts/load_env.sh
. "$ROOT/scripts/load_env.sh"
load_env_file "$ROOT/.env"
resolve_api_url || exit 2

INFERENCE_URL=${INFERENCE_URL:-http://localhost:8765}
TRANSLATION_BASE_URL=${TRANSLATION_BASE_URL:-http://host.docker.internal:1234/v1}
TRANSLATION_MODEL=${TRANSLATION_MODEL:-}
INFERENCE_START_TIMEOUT=${START_TIMEOUT:-900}
API_START_TIMEOUT=${START_TIMEOUT:-180}
DOCKER_START_TIMEOUT=${DOCKER_START_TIMEOUT:-120}
LOG_DIR="$ROOT/logs"
PID_FILE="$LOG_DIR/inference.pid"
PLIST_LABEL=com.mediatranscriber.boot
PLIST_PATH="$HOME/Library/LaunchAgents/$PLIST_LABEL.plist"
LAUNCHD_PATH="/usr/local/bin:/opt/homebrew/bin:$HOME/.orbstack/bin:$HOME/.lmstudio/bin:/usr/bin:/bin:/usr/sbin:/sbin"

COMMAND=start
COMMAND_SET=0
NO_BUILD=0
REBUILD_PLUGIN=0
SKIP_PLUGIN=0
SKIP_TRANSLATION_CHECK=0
TRANSLATION_STATE=disabled

usage() {
  cat <<'EOF'
Usage: ./boot.sh [start|stop|restart|status|enable-autostart|disable-autostart] [options]

Brings the Media Transcriber stack up on this Mac.

Commands:
  start              start Docker, inference, plugin repo and API (default)
  stop               stop the Docker API and the inference service
  restart            stop, then start with the same options
  status             show what is running (no side effects)
  enable-autostart   install a LaunchAgent that runs 'start --no-build' at login
  disable-autostart  remove the LaunchAgent

Options for start and restart:
  --no-build                 deploy the API without rebuilding the image
  --rebuild-plugin           rebuild the Jellyfin plugin repository
  --skip-plugin              never build the plugin repository
  --skip-translation-check   skip the LM Studio translation check
  -h, --help                 show this help

stop does not stop Docker itself or LM Studio.
EOF
}

fail_usage() {
  echo "error: $*" >&2
  usage >&2
  exit 2
}

# Read one field from a JSON document on stdin. A dotted path walks nested
# objects, e.g. "translation.model". Empty output means the field is missing.
json_field() {
  python3 -c '
import json
import sys

field = sys.argv[1]
try:
    value = json.load(sys.stdin)
except ValueError:
    # A non-JSON response is treated like a missing field so callers can keep
    # polling or report the service as down instead of aborting under set -e.
    print("")
    sys.exit(0)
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

# Read the newest version from a Jellyfin plugin repository manifest.
latest_plugin_version() {
  python3 -c '
import json
import sys

try:
    with open(sys.argv[1], encoding="utf-8") as handle:
        data = json.load(handle)
    print(data[0]["versions"][0]["version"])
except (OSError, ValueError, KeyError, IndexError, TypeError):
    sys.exit(1)
' "$1"
}

# Exit 0 when the OpenAI-compatible model list on stdin contains <model id>.
model_listed() {
  python3 -c '
import json
import sys

model = sys.argv[1]
try:
    data = json.load(sys.stdin)
except ValueError:
    sys.exit(1)
items = data.get("data") if isinstance(data, dict) else None
if not isinstance(items, list):
    sys.exit(1)
for item in items:
    if isinstance(item, dict) and item.get("id") == model:
        sys.exit(0)
sys.exit(1)
' "$1"
}

xml_escape() {
  local value=$1
  value=${value//&/&amp;}
  value=${value//</&lt;}
  value=${value//>/&gt;}
  printf '%s' "$value"
}

plist_content() {
  local root_xml=$1 path_xml=$2
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$PLIST_LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>$root_xml/boot.sh</string>
        <string>start</string>
        <string>--no-build</string>
    </array>
    <key>WorkingDirectory</key>
    <string>$root_xml</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <false/>
    <key>StandardOutPath</key>
    <string>$root_xml/logs/boot.log</string>
    <key>StandardErrorPath</key>
    <string>$root_xml/logs/boot.log</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>$path_xml</string>
    </dict>
</dict>
</plist>
EOF
}

# Write the LaunchAgent plist to <path>, or to stdout when <path> is "-".
write_plist() {
  local path=$1
  local root_xml path_xml
  root_xml=$(xml_escape "$ROOT")
  path_xml=$(xml_escape "$LAUNCHD_PATH")
  if [ "$path" = "-" ]; then
    plist_content "$root_xml" "$path_xml"
  else
    plist_content "$root_xml" "$path_xml" > "$path"
  fi
}

# The translation base URL as seen from this Mac (LM Studio is native).
host_translation_url() {
  local url=$TRANSLATION_BASE_URL
  url=${url//host.docker.internal/localhost}
  while [ "${url%/}" != "$url" ]; do
    url=${url%/}
  done
  printf '%s' "$url"
}

# Print ok|unavailable|disabled for the translation LLM without starting it.
probe_translation_state() {
  local model url response
  model=$TRANSLATION_MODEL
  if [ -z "$model" ]; then
    printf 'disabled'
    return 0
  fi
  url=$(host_translation_url)
  if response=$(curl -fsS --max-time 5 "$url/models" 2>/dev/null); then
    if printf '%s' "$response" | model_listed "$model"; then
      printf 'ok'
      return 0
    fi
  fi
  printf 'unavailable'
}

ensure_docker() {
  local start elapsed
  if docker info >/dev/null 2>&1; then
    echo "✓ Docker is running"
    return 0
  fi

  echo "  Docker is not running; starting it ..."
  if [ -d /Applications/OrbStack.app ]; then
    open -ga OrbStack >/dev/null 2>&1 || true
  elif [ -d /Applications/Docker.app ]; then
    open -ga Docker >/dev/null 2>&1 || true
  else
    echo "✗ Docker is not running and neither OrbStack nor Docker Desktop was found" >&2
    return 1
  fi

  start=$(date +%s)
  printf '  waiting for Docker '
  while :; do
    if docker info >/dev/null 2>&1; then
      elapsed=$(( $(date +%s) - start ))
      printf ' ready (%ss)\n' "$elapsed"
      echo "✓ Docker is running"
      return 0
    fi
    elapsed=$(( $(date +%s) - start ))
    if [ "$elapsed" -ge "$DOCKER_START_TIMEOUT" ]; then
      printf '\n'
      echo "✗ Docker did not start within ${DOCKER_START_TIMEOUT}s" >&2
      return 1
    fi
    printf '.'
    sleep 2
  done
}

ensure_inference() {
  local response loaded start elapsed pid="" started_here=0
  if response=$(curl -fsS --max-time 3 "$INFERENCE_URL/health" 2>/dev/null); then
    loaded=$(printf '%s' "$response" | json_field loaded)
    if [ "$loaded" = "true" ]; then
      echo "✓ inference already running (model loaded)"
      return 0
    fi
    echo "  inference service is up but the model is not loaded yet; waiting up to ${INFERENCE_START_TIMEOUT}s ..."
  else
    echo "  starting inference service (first run downloads ~4.3 GB) ..."
    mkdir -p "$LOG_DIR"
    nohup "$ROOT/inference/run.sh" > "$LOG_DIR/inference.log" 2>&1 &
    pid=$!
    echo "$pid" > "$PID_FILE"
    started_here=1
  fi

  start=$(date +%s)
  printf '  '
  while :; do
    if [ "$started_here" -eq 1 ] && ! kill -0 "$pid" 2>/dev/null; then
      printf '\n'
      echo "✗ the inference service exited while starting" >&2
      tail -n 20 "$LOG_DIR/inference.log" >&2 || true
      exit 1
    fi
    if response=$(curl -fsS --max-time 3 "$INFERENCE_URL/health" 2>/dev/null); then
      loaded=$(printf '%s' "$response" | json_field loaded)
      if [ "$loaded" = "true" ]; then
        elapsed=$(( $(date +%s) - start ))
        printf '✓ inference ready (%ss)\n' "$elapsed"
        return 0
      fi
    fi
    elapsed=$(( $(date +%s) - start ))
    if [ "$elapsed" -ge "$INFERENCE_START_TIMEOUT" ]; then
      printf '\n'
      echo "✗ the inference service did not finish loading within ${INFERENCE_START_TIMEOUT}s" >&2
      if [ "$started_here" -eq 1 ]; then
        tail -n 20 "$LOG_DIR/inference.log" >&2 || true
      fi
      exit 1
    fi
    printf '.'
    sleep 2
  done
}

ensure_plugin() {
  local manifest="$ROOT/jellyfin-plugin/dist/repo/manifest.json"
  local version
  if [ -f "$manifest" ] && [ "$REBUILD_PLUGIN" -ne 1 ]; then
    version=$(latest_plugin_version "$manifest" 2>/dev/null || true)
    echo "✓ plugin repository present (latest ${version:-unknown})"
    return 0
  fi

  echo "  building the plugin repository (this takes a minute or two) ..."
  mkdir -p "$LOG_DIR"
  if ( cd "$ROOT/jellyfin-plugin" && ./build.sh ) >> "$LOG_DIR/plugin-build.log" 2>&1; then
    version=$(latest_plugin_version "$manifest" 2>/dev/null || true)
    echo "✓ plugin repository built (version ${version:-unknown})"
  else
    echo "! plugin build failed; see $LOG_DIR/plugin-build.log" >&2
    tail -n 20 "$LOG_DIR/plugin-build.log" >&2 || true
  fi
}

ensure_api() {
  local response status start elapsed

  echo "  deploying the API with docker compose ..."
  if [ "$NO_BUILD" -eq 1 ]; then
    if ! docker compose -f "$ROOT/docker-compose.yml" up -d api; then
      echo "✗ 'docker compose up -d api' failed" >&2
      exit 1
    fi
  else
    if ! docker compose -f "$ROOT/docker-compose.yml" up -d --build api; then
      echo "✗ 'docker compose up -d --build api' failed" >&2
      exit 1
    fi
  fi

  start=$(date +%s)
  printf '  waiting for the API '
  while :; do
    if response=$(curl -fsS --max-time 5 "$API_URL/health" 2>/dev/null); then
      status=$(printf '%s' "$response" | json_field status)
      if [ "$status" = "ok" ]; then
        elapsed=$(( $(date +%s) - start ))
        printf '✓ API healthy (%ss)\n' "$elapsed"
        return 0
      fi
    fi
    elapsed=$(( $(date +%s) - start ))
    if [ "$elapsed" -ge "$API_START_TIMEOUT" ]; then
      printf '\n'
      echo "✗ the API did not become healthy within ${API_START_TIMEOUT}s" >&2
      docker compose -f "$ROOT/docker-compose.yml" logs --tail 30 api >&2 || true
      exit 1
    fi
    printf '.'
    sleep 2
  done
}

check_translation() {
  local model url response lms start elapsed
  model=$TRANSLATION_MODEL
  if [ -z "$model" ]; then
    echo "! translation disabled (TRANSLATION_MODEL is empty)"
    TRANSLATION_STATE=disabled
    return 0
  fi

  url=$(host_translation_url)
  if response=$(curl -fsS --max-time 5 "$url/models" 2>/dev/null); then
    if printf '%s' "$response" | model_listed "$model"; then
      echo "✓ translation model $model available at $url"
      TRANSLATION_STATE=ok
    else
      echo "! model $model not found in LM Studio (check TRANSLATION_MODEL)"
      TRANSLATION_STATE=unavailable
    fi
    return 0
  fi

  lms=""
  if command -v lms >/dev/null 2>&1; then
    lms=$(command -v lms)
  elif [ -x "$HOME/.lmstudio/bin/lms" ]; then
    lms="$HOME/.lmstudio/bin/lms"
  fi
  if [ -n "$lms" ]; then
    echo "  starting the LM Studio server ..."
    mkdir -p "$LOG_DIR"
    "$lms" server start >> "$LOG_DIR/lmstudio.log" 2>&1 || true
    start=$(date +%s)
    while :; do
      if response=$(curl -fsS --max-time 5 "$url/models" 2>/dev/null); then
        if printf '%s' "$response" | model_listed "$model"; then
          echo "✓ translation model $model available at $url"
          TRANSLATION_STATE=ok
        else
          echo "! model $model not found in LM Studio (check TRANSLATION_MODEL)"
          TRANSLATION_STATE=unavailable
        fi
        return 0
      fi
      elapsed=$(( $(date +%s) - start ))
      if [ "$elapsed" -ge 30 ]; then
        break
      fi
      sleep 2
    done
  fi

  echo "! translation LLM not reachable at $url; translation requests will fail until it is started"
  TRANSLATION_STATE=unavailable
  return 0
}

print_summary() {
  local model line
  model=$TRANSLATION_MODEL
  if [ -z "$model" ]; then
    line="(disabled)"
  else
    line="$model ($TRANSLATION_STATE)"
  fi
  echo "Media Transcriber is up"
  echo "  API:                 $API_URL  (health: $API_URL/health)"
  echo "  Jellyfin repository: $API_URL/jellyfin/manifest.json"
  echo "  Translation:         $line"
  echo "  Logs:                logs/inference.log, make logs (API)"
  echo "  Stop:                ./boot.sh stop"
}

run_start() {
  echo "▶ Docker engine"
  ensure_docker || exit 1

  echo "▶ Inference service"
  ensure_inference

  if [ "$SKIP_PLUGIN" -ne 1 ]; then
    echo "▶ Jellyfin plugin repository"
    ensure_plugin
  fi

  echo "▶ API (Docker)"
  ensure_api

  echo "▶ Translation (LM Studio)"
  if [ "$SKIP_TRANSLATION_CHECK" -eq 1 ]; then
    echo "! translation check skipped (--skip-translation-check)"
    TRANSLATION_STATE=$(probe_translation_state)
  else
    check_translation
  fi

  print_summary
}

show_status() {
  local response loaded
  local api_health="" api_state inference_state
  local model url base configured translation_state version

  if docker info >/dev/null 2>&1; then
    echo "Docker:      running"
  else
    echo "Docker:      not running"
  fi

  if response=$(curl -fsS --max-time 3 "$INFERENCE_URL/health" 2>/dev/null); then
    loaded=$(printf '%s' "$response" | json_field loaded)
    if [ "$loaded" = "true" ]; then
      inference_state=loaded
    elif [ "$loaded" = "false" ]; then
      inference_state=starting
    else
      # Reachable but not the inference service (e.g. a non-JSON response).
      inference_state=down
    fi
  else
    inference_state=down
  fi
  echo "Inference:   $inference_state ($INFERENCE_URL)"

  if api_health=$(curl -fsS --max-time 5 "$API_URL/health" 2>/dev/null); then
    api_state=$(printf '%s' "$api_health" | json_field status)
    if [ -z "$api_state" ]; then
      api_state=degraded
    fi
    echo "API:         $api_state ($API_URL)"
  else
    api_state=down
    echo "API:         down ($API_URL)"
  fi

  model=$TRANSLATION_MODEL
  base=$TRANSLATION_BASE_URL
  if [ -n "$api_health" ]; then
    configured=$(printf '%s' "$api_health" | json_field translation.configured)
    if [ "$configured" = "true" ]; then
      model=$(printf '%s' "$api_health" | json_field translation.model)
      base=$(printf '%s' "$api_health" | json_field translation.base_url)
    elif [ "$configured" = "false" ]; then
      model=""
    fi
  fi

  if [ -z "$model" ]; then
    echo "Translation: disabled"
  else
    url=${base//host.docker.internal/localhost}
    while [ "${url%/}" != "$url" ]; do
      url=${url%/}
    done
    translation_state=unavailable
    if response=$(curl -fsS --max-time 5 "$url/models" 2>/dev/null); then
      if printf '%s' "$response" | model_listed "$model"; then
        translation_state=ok
      fi
    fi
    echo "Translation: $model ($translation_state) at $url"
  fi

  if [ -f "$ROOT/jellyfin-plugin/dist/repo/manifest.json" ]; then
    version=$(latest_plugin_version "$ROOT/jellyfin-plugin/dist/repo/manifest.json" 2>/dev/null || true)
    echo "Plugin:      ${version:-unknown} (latest)"
  else
    echo "Plugin:      not built"
  fi

  return 0
}

stop_stack() {
  "$ROOT/transcribe.sh" --stop
}

enable_autostart() {
  mkdir -p "$HOME/Library/LaunchAgents" "$LOG_DIR"
  write_plist "$PLIST_PATH"
  echo "wrote $PLIST_PATH"

  launchctl bootout "gui/$(id -u)" "$PLIST_PATH" >/dev/null 2>&1 || true
  if launchctl bootstrap "gui/$(id -u)" "$PLIST_PATH" >/dev/null 2>&1; then
    echo "✓ registered with launchctl (bootstrap)"
  elif launchctl load -w "$PLIST_PATH" >/dev/null 2>&1; then
    echo "✓ registered with launchctl (load -w)"
  else
    echo "! could not register the LaunchAgent; the plist was written" >&2
  fi
  echo "RunAtLoad will run ./boot.sh start --no-build once now and again at every login."
}

disable_autostart() {
  if launchctl bootout "gui/$(id -u)" "$PLIST_PATH" >/dev/null 2>&1; then
    echo "✓ removed the LaunchAgent from launchctl"
  elif launchctl unload "$PLIST_PATH" >/dev/null 2>&1; then
    echo "✓ unloaded the LaunchAgent"
  else
    echo "  the LaunchAgent was not loaded"
  fi
  rm -f "$PLIST_PATH"
  echo "✓ removed $PLIST_PATH"
}

# -- options ------------------------------------------------------------------

while [ "$#" -gt 0 ]; do
  case "$1" in
    -h | --help)
      usage
      exit 0
      ;;
    --no-build)
      NO_BUILD=1
      shift
      ;;
    --rebuild-plugin)
      REBUILD_PLUGIN=1
      shift
      ;;
    --skip-plugin)
      SKIP_PLUGIN=1
      shift
      ;;
    --skip-translation-check)
      SKIP_TRANSLATION_CHECK=1
      shift
      ;;
    -*)
      fail_usage "unknown option: $1"
      ;;
    start | stop | restart | status | enable-autostart | disable-autostart | print-plist)
      if [ "$COMMAND_SET" -eq 1 ]; then
        fail_usage "unexpected argument: $1"
      fi
      COMMAND=$1
      COMMAND_SET=1
      shift
      ;;
    *)
      fail_usage "unknown command: $1"
      ;;
  esac
done

# -- run ----------------------------------------------------------------------

case "$COMMAND" in
  start)
    run_start
    ;;
  stop)
    stop_stack
    ;;
  restart)
    stop_stack
    run_start
    ;;
  status)
    show_status
    ;;
  enable-autostart)
    enable_autostart
    ;;
  disable-autostart)
    disable_autostart
    ;;
  print-plist)
    write_plist -
    ;;
esac
