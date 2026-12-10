#!/usr/bin/env bash
# Tests for boot.sh. They only run syntax, usage and plist checks, so they
# never start, stop or register any service.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
BOOT="$ROOT/boot.sh"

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

# Run a command and pass its exit code to check_eq without tripping set -e.
check_exit() {
  local name=$1 expected=$2
  shift 2
  local code=0
  if "$@" >/dev/null 2>&1; then
    code=0
  else
    code=$?
  fi
  check_eq "$name" "$expected" "$code"
}

# 1. Syntax under the system bash (3.2 on macOS).
if /bin/bash -n "$BOOT"; then
  ok "boot.sh parses with bash -n"
else
  not_ok "boot.sh parses with bash -n" "0" "$?"
fi

# 2. Help.
help_out=""
if help_out=$("$BOOT" --help 2>&1); then
  ok "boot.sh --help exits 0"
else
  not_ok "boot.sh --help exits 0" "0" "$?"
fi
for word in start stop status enable-autostart; do
  case "$help_out" in
    *"$word"*) ok "help mentions $word" ;;
    *) not_ok "help mentions $word" "$word" "not found" ;;
  esac
done

# 3. Unknown command and unknown option are usage errors.
check_exit "an unknown command exits 2" 2 "$BOOT" bogus
check_exit "an unknown start option exits 2" 2 "$BOOT" start --bogus

# 4. The LaunchAgent generator.
plist_out=""
if plist_out=$("$BOOT" print-plist); then
  ok "boot.sh print-plist exits 0"
else
  not_ok "boot.sh print-plist exits 0" "0" "$?"
fi
for needle in com.mediatranscriber.boot boot.sh RunAtLoad; do
  case "$plist_out" in
    *"$needle"*) ok "plist contains $needle" ;;
    *) not_ok "plist contains $needle" "$needle" "not found" ;;
  esac
done
if command -v plutil >/dev/null 2>&1; then
  if printf '%s' "$plist_out" | plutil -lint - >/dev/null 2>&1; then
    ok "plist passes plutil -lint"
  else
    not_ok "plist passes plutil -lint" "OK" "invalid"
  fi
else
  ok "plist lint skipped (plutil not found)"
fi

if [ "$failures" -ne 0 ]; then
  echo "$failures case(s) failed"
  exit 1
fi
echo "all cases passed"
exit 0
