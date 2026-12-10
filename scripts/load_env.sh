# Helpers for the local configuration file. This file is meant to be sourced:
#
#   # shellcheck source=scripts/load_env.sh
#   . "$ROOT/scripts/load_env.sh"
#   load_env_file "$ROOT/.env"
#   resolve_api_url || exit 2
#
# load_env_file reads KEY=value lines from a file without executing it, and the
# environment wins over the file. resolve_api_url computes API_URL from
# API_BASE_URL and API_PORT (or keeps an explicit API_URL).
#
# Compatible with bash 3.2 (macOS /bin/bash). Never eval or source the file.

# Trim leading and trailing whitespace from a string and print the result.
_env_trim() {
  local value=$1
  value=${value#"${value%%[![:space:]]*}"}
  value=${value%"${value##*[![:space:]]}"}
  printf '%s' "$value"
}

# Load KEY=value settings from <path>. Missing files are ignored. Lines that do
# not look like a simple assignment are skipped with a warning. Variables that
# are already set in the environment keep their value.
load_env_file() {
  local path=$1
  local line key value

  if [ ! -f "$path" ]; then
    return 0
  fi

  while IFS= read -r line || [ -n "$line" ]; do
    line=${line%$'\r'}
    line=$(_env_trim "$line")

    case "$line" in
      '' | '#'*)
        continue
        ;;
    esac

    case "$line" in
      export[[:space:]]*)
        line=${line#export}
        line=$(_env_trim "$line")
        ;;
    esac

    case "$line" in
      *=*) ;;
      *)
        echo "warning: ignoring invalid line in $path: $line" >&2
        continue
        ;;
    esac

    key=${line%%=*}
    key=$(_env_trim "$key")
    value=${line#*=}
    value=$(_env_trim "$value")

    if ! [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
      echo "warning: ignoring invalid line in $path: $line" >&2
      continue
    fi

    case "$value" in
      \"*\")
        if [ "${#value}" -ge 2 ]; then
          value=${value#\"}
          value=${value%\"}
        fi
        ;;
      \'*\')
        if [ "${#value}" -ge 2 ]; then
          value=${value#\'}
          value=${value%\'}
        fi
        ;;
      *)
        value=${value%% #*}
        value=$(_env_trim "$value")
        ;;
    esac

    if [ -n "${!key+x}" ]; then
      continue
    fi
    export "$key=$value"
  done < "$path"
}

# Resolve API_URL from the environment and the loaded settings. An explicit
# API_URL wins; otherwise API_BASE_URL + API_PORT; otherwise the local default.
resolve_api_url() {
  local base port

  if [ -n "${API_URL:-}" ]; then
    export API_URL
    return 0
  fi

  if [ -n "${API_BASE_URL:-}" ] || [ -n "${API_PORT:-}" ]; then
    base=${API_BASE_URL:-http://localhost}
    port=${API_PORT:-}

    while [ "${base%/}" != "$base" ]; do
      base=${base%/}
    done

    if [ -n "$port" ]; then
      case "$port" in
        *[!0-9]*)
          echo "error: API_PORT must be a number, got '$port'" >&2
          return 1
          ;;
      esac
    fi

    case "$base" in
      http://* | https://*) ;;
      *)
        echo "error: API_BASE_URL must start with http:// or https://, got '$base'" >&2
        return 1
        ;;
    esac

    if [ -n "$port" ]; then
      API_URL="$base:$port"
    else
      API_URL="$base"
    fi
  else
    API_URL=http://localhost:8000
  fi

  export API_URL
  return 0
}
