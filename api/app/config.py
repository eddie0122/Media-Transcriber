"""Environment-driven settings for the API gateway."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

DEFAULT_INFERENCE_URL = "http://host.docker.internal:8765"
DEFAULT_DATA_DIR = "/data"
DEFAULT_MAX_UPLOAD_MB = 2048
DEFAULT_INFERENCE_TIMEOUT_S = 7200.0
DEFAULT_FFMPEG_TIMEOUT_S = 1800.0
DEFAULT_KEEP_MEDIA = False
DEFAULT_TRANSLATION_BASE_URL = "http://host.docker.internal:1234/v1"
DEFAULT_TRANSLATION_BATCH_SIZE = 25
DEFAULT_TRANSLATION_TIMEOUT_S = 300.0


@dataclass(frozen=True)
class Settings:
    """Resolved runtime configuration.

    The dataclass is frozen so it can safely be shared between the request
    handlers and the background worker. Tests build it directly (or through
    :func:`load_settings` with an explicit mapping) so they never need real
    environment variables.
    """

    inference_url: str = DEFAULT_INFERENCE_URL
    data_dir: Path = Path(DEFAULT_DATA_DIR)
    max_upload_mb: int = DEFAULT_MAX_UPLOAD_MB
    inference_timeout_s: float = DEFAULT_INFERENCE_TIMEOUT_S
    ffmpeg_timeout_s: float = DEFAULT_FFMPEG_TIMEOUT_S
    keep_media: bool = DEFAULT_KEEP_MEDIA
    plugin_repo_dir: Path | None = None
    plugin_repo_base_url: str | None = None
    translation_base_url: str = DEFAULT_TRANSLATION_BASE_URL
    translation_model: str | None = None
    translation_api_key: str | None = None
    translation_batch_size: int = DEFAULT_TRANSLATION_BATCH_SIZE
    translation_timeout_s: float = DEFAULT_TRANSLATION_TIMEOUT_S

    @property
    def translation_configured(self) -> bool:
        """Whether a translation model is configured (empty disables it)."""

        return self.translation_model is not None


def _env_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return int(str(raw).strip())
    except ValueError:
        return default


def _env_float(env: Mapping[str, str], name: str, default: float) -> float:
    raw = env.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return float(str(raw).strip())
    except ValueError:
        return default


def _env_bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(name)
    if raw is None or not str(raw).strip():
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Build settings from a mapping (defaults to ``os.environ``)."""

    source: Mapping[str, str] = os.environ if env is None else env
    inference_url = (source.get("INFERENCE_URL") or DEFAULT_INFERENCE_URL).strip()
    data_dir = (source.get("DATA_DIR") or DEFAULT_DATA_DIR).strip()
    plugin_repo_dir = (source.get("PLUGIN_REPO_DIR") or "").strip()
    plugin_repo_base_url = (source.get("PLUGIN_REPO_BASE_URL") or "").strip()
    translation_base_url = (
        source.get("TRANSLATION_BASE_URL") or DEFAULT_TRANSLATION_BASE_URL
    ).strip().rstrip("/")
    translation_model = (source.get("TRANSLATION_MODEL") or "").strip() or None
    translation_api_key = (source.get("TRANSLATION_API_KEY") or "").strip() or None
    return Settings(
        inference_url=inference_url.rstrip("/") or DEFAULT_INFERENCE_URL,
        data_dir=Path(data_dir),
        max_upload_mb=_env_int(source, "MAX_UPLOAD_MB", DEFAULT_MAX_UPLOAD_MB),
        inference_timeout_s=_env_float(
            source, "INFERENCE_TIMEOUT_S", DEFAULT_INFERENCE_TIMEOUT_S
        ),
        ffmpeg_timeout_s=_env_float(
            source, "FFMPEG_TIMEOUT_S", DEFAULT_FFMPEG_TIMEOUT_S
        ),
        keep_media=_env_bool(source, "KEEP_MEDIA", DEFAULT_KEEP_MEDIA),
        plugin_repo_dir=Path(plugin_repo_dir) if plugin_repo_dir else None,
        plugin_repo_base_url=plugin_repo_base_url.rstrip("/") or None,
        translation_base_url=translation_base_url or DEFAULT_TRANSLATION_BASE_URL,
        translation_model=translation_model,
        translation_api_key=translation_api_key,
        translation_batch_size=max(
            1,
            _env_int(
                source, "TRANSLATION_BATCH_SIZE", DEFAULT_TRANSLATION_BATCH_SIZE
            ),
        ),
        translation_timeout_s=_env_float(
            source, "TRANSLATION_TIMEOUT_S", DEFAULT_TRANSLATION_TIMEOUT_S
        ),
    )
