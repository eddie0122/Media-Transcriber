"""Thin wrapper around mlx-audio's Cohere Transcribe 2 model.

``mlx_audio`` is imported lazily inside :meth:`Transcriber.load` so the fast
tests can import the FastAPI app without MLX or a multi-gigabyte download.
"""

import threading
import time

from . import config

# The product supports these languages (plus "auto").
SUPPORTED_LANGUAGES = ("ko", "en", "ja", "zh")


class Transcriber:
    """Serialises access to a single MLX model instance."""

    def __init__(self, model_id: str | None = None):
        self.model_id = model_id or config.MODEL_ID
        self._model = None
        self._generate_lock = threading.Lock()
        self._load_lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._model is not None

    @property
    def device(self) -> str:
        if self._model is None:
            return "gpu"
        try:
            import mlx.core as mx

            return "gpu" if "gpu" in str(mx.default_device()).lower() else "cpu"
        except Exception:  # pragma: no cover - MLX is present in real runs
            return "gpu"

    def load(self):
        """Load the model (idempotent)."""
        with self._load_lock:
            if self._model is None:
                from mlx_audio.stt import load

                self._model = load(self.model_id)
            return self._model

    def transcribe(
        self,
        path: str,
        language: str,
        transcript_mode: str,
        word_timestamps: bool,
    ) -> dict:
        model = self.load()
        warnings: list[str] = []
        started = time.perf_counter()
        with self._generate_lock:
            try:
                out = model.generate(
                    str(path),
                    language=language,
                    transcript_mode=transcript_mode,
                    word_timestamps=word_timestamps,
                )
            except ValueError as exc:
                if not word_timestamps:
                    raise
                warnings.append(f"word timestamps unavailable: {exc}")
                out = model.generate(
                    str(path),
                    language=language,
                    transcript_mode=transcript_mode,
                    word_timestamps=False,
                )
        elapsed = time.perf_counter() - started

        segments = []
        for segment in out.segments or []:
            words = []
            for word in segment.get("words") or []:
                text = str(word.get("word", "")).strip()
                if not text:
                    continue
                words.append(
                    {
                        "word": text,
                        "start": round(float(word["start"]), 3),
                        "end": round(float(word["end"]), 3),
                    }
                )
            segments.append(
                {
                    "start": round(float(segment["start"]), 3),
                    "end": round(float(segment["end"]), 3),
                    "text": str(segment.get("text", "")),
                    "words": words,
                }
            )

        duration = segments[-1]["end"] if segments else 0.0
        return {
            "text": str(out.text or ""),
            "language": None if language == "auto" else language,
            "duration": duration,
            "segments": segments,
            "warnings": warnings,
            "model": self.model_id,
            "processing_seconds": round(elapsed, 3),
        }
