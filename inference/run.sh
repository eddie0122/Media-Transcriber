#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  PYTHON_BIN="${PYTHON:-}"
  if [ -z "$PYTHON_BIN" ]; then
    if [ -x /opt/miniconda3/bin/python3 ]; then
      PYTHON_BIN=/opt/miniconda3/bin/python3
    else
      PYTHON_BIN=python3
    fi
  fi
  echo "Creating virtualenv with $PYTHON_BIN ..." >&2
  "$PYTHON_BIN" -m venv .venv
  .venv/bin/pip install -r requirements.txt
fi

exec .venv/bin/uvicorn app.main:app \
  --host "${INFERENCE_HOST:-127.0.0.1}" \
  --port "${INFERENCE_PORT:-8765}"
