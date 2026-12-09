"""Opt-in smoke test against the real MLX model and the sample media file.

Run with ``RUN_MODEL_TESTS=1 .venv/bin/python -m pytest tests/test_model_smoke.py``.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from app.engine import Transcriber

RUN_MODEL_TESTS = os.environ.get("RUN_MODEL_TESTS") == "1"

pytestmark = pytest.mark.skipif(
    not RUN_MODEL_TESTS, reason="set RUN_MODEL_TESTS=1 to run model tests"
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MEDIA_FILE = REPO_ROOT / "media" / "meeting_korean.mp4"


def _ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    fallback = "/opt/homebrew/bin/ffmpeg"
    if Path(fallback).exists():
        return fallback
    pytest.skip("ffmpeg not available")


def test_transcribe_korean_clip(tmp_path):
    if not MEDIA_FILE.exists():
        pytest.skip(f"sample media not found: {MEDIA_FILE}")
    wav = tmp_path / "clip.wav"
    subprocess.run(
        [
            _ffmpeg(),
            "-v",
            "error",
            "-y",
            "-i",
            str(MEDIA_FILE),
            "-t",
            "60",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(wav),
        ],
        check=True,
    )

    transcriber = Transcriber()
    transcriber.load()
    result = transcriber.transcribe(str(wav), "ko", "verbatim", True)

    assert result["model"] == transcriber.model_id
    assert result["language"] == "ko"
    assert result["text"].strip()
    assert any("\uac00" <= char <= "\ud7a3" for char in result["text"])
    assert result["duration"] > 0
    words = [word for segment in result["segments"] for word in segment["words"]]
    assert words
    assert any(0.0 <= word["start"] <= word["end"] <= 61.0 for word in words)
