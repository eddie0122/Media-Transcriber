"""Environment configuration, read once at import time."""

import os

MODEL_ID = os.environ.get("MODEL_ID", "mlx-community/cohere-transcribe-2.0-bf16")
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "2048"))
PRELOAD_MODEL = os.environ.get("PRELOAD_MODEL", "1").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)
