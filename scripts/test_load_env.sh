#!/usr/bin/env bash
# Tests for scripts/load_env.sh. Each case runs in a clean environment
# (env -i) so variables from the caller's shell cannot leak in.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
LOAD_ENV="$ROOT/scripts/load_env.sh"

TMP_ROOT=$(mktemp -d "${TMPDIR:-/tmp}/test-load-env.XXXXXX")
trap 'rm -rf "$TMP_ROOT"' EXIT

failures=0

ok() {
  echo "ok - $1"
}

not_ok() {
  echo "not ok - $1: expected '$2' got '$3'"
  failures=$((failures + 1))
}

check_eq() {
  local name=$1 expected=$2 actual=$3
  if [ "$actual" = "$expected" ]; then
    ok "$name"
  else
    not_ok "$name" "$expected" "$actual"
  fi
}

# Source load_env.sh, optionally load a settings file and resolve API_URL.
run_resolve() {
  local file=$1
  shift
  env -i PATH="$PATH" HOME="$HOME" "$@" bash -c '
    . "$1"
    if [ -n "${2:-}" ]; then
      load_env_file "$2"
    fi
    resolve_api_url || exit 1
    printf "%s" "${API_URL:-}"
  ' _ "$LOAD_ENV" "$file"
}

# Same as run_resolve but always prints a value, so set -e never aborts a case.
resolve() {
  local file=$1
  shift
  local out
  if out=$(run_resolve "$file" "$@" 2>/dev/null); then
    printf '%s' "$out"
  else
    printf '%s' '__failed__'
  fi
}

# 1. No .env: the local default.
check_eq "no .env defaults to http://localhost:8000" \
  "http://localhost:8000" "$(resolve "")"

# 2. Base URL and port from the file.
base_port="$TMP_ROOT/base_port.env"
{
  printf 'API_BASE_URL=http://192.168.0.119\n'
  printf 'API_PORT=3562\n'
} > "$base_port"
check_eq "base URL and port build the API URL" \
  "http://192.168.0.119:3562" "$(resolve "$base_port")"

# 3. A trailing slash in the base is removed.
trailing="$TMP_ROOT/trailing.env"
{
  printf 'API_BASE_URL=http://host/\n'
  printf 'API_PORT=3562\n'
} > "$trailing"
check_eq "trailing slash in the base is stripped" \
  "http://host:3562" "$(resolve "$trailing")"

# 4. The environment wins over the file.
check_eq "the environment wins over the file" \
  "http://192.168.0.119:9000" "$(resolve "$base_port" API_PORT=9000)"

# 5. An explicit API_URL is kept.
check_eq "an explicit API_URL is kept" \
  "http://x:1" "$(resolve "$base_port" API_URL=http://x:1)"

# 6. Quoting, export, CRLF, inline comments, trailing whitespace and a last
#    line without a newline are all handled.
quoted="$TMP_ROOT/quoted.env"
{
  printf 'export API_BASE_URL="http://q"\r\n'
  printf "API_PORT='7000'\r\n"
  printf '# a comment\r\n'
  printf '  SPACED=1  \r\n'
  printf 'Z=hello # trailing comment'
} > "$quoted"
check_eq "quoted values and export prefix are parsed" \
  "http://q:7000" "$(resolve "$quoted")"
spaced=$(env -i PATH="$PATH" HOME="$HOME" bash -c '
  . "$1"
  load_env_file "$2"
  printf "%s" "${SPACED:-}"
' _ "$LOAD_ENV" "$quoted")
check_eq "whitespace around values is trimmed" "1" "$spaced"
last=$(env -i PATH="$PATH" HOME="$HOME" bash -c '
  . "$1"
  load_env_file "$2"
  printf "%s" "${Z:-}"
' _ "$LOAD_ENV" "$quoted")
check_eq "inline comments are stripped and the last line is read" "hello" "$last"

# 7. A non-numeric port is rejected.
bad_port="$TMP_ROOT/bad_port.env"
printf 'API_PORT=abc\n' > "$bad_port"
if env -i PATH="$PATH" HOME="$HOME" bash -c '
  . "$1"
  load_env_file "$2"
  resolve_api_url
' _ "$LOAD_ENV" "$bad_port" >/dev/null 2>&1; then
  not_ok "a non-numeric API_PORT is rejected" "non-zero exit" "0"
else
  ok "a non-numeric API_PORT is rejected"
fi

# 8. Nothing in the file is executed.
pwned="$TMP_ROOT/pwned"
evil="$TMP_ROOT/evil.env"
{
  printf '%s\n' "\$(touch $pwned)=1"
  printf '%s\n' "PAYLOAD=\$(touch $pwned)"
} > "$evil"
literal=$(env -i PATH="$PATH" HOME="$HOME" bash -c '
  . "$1"
  load_env_file "$2"
  printf "%s" "${PAYLOAD:-}"
' _ "$LOAD_ENV" "$evil" 2>/dev/null)
if [ -e "$pwned" ]; then
  not_ok "values are not executed" "no file" "pwned created"
else
  ok "values are not executed"
fi
check_eq "command substitution stays a literal string" \
  "\$(touch $pwned)" "$literal"

if [ "$failures" -ne 0 ]; then
  echo "$failures case(s) failed"
  exit 1
fi
echo "all cases passed"
exit 0
