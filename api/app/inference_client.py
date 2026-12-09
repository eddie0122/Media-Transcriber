"""HTTP client for the native MLX inference service."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx


class InferenceError(Exception):
    """Raised when the inference service is unreachable or reports an error."""


class InferenceClient:
    def __init__(
        self,
        base_url: str,
        timeout: float = 7200.0,
        health_timeout: float = 5.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.health_timeout = health_timeout

    async def health(self) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.health_timeout) as client:
            try:
                response = await client.get(f"{self.base_url}/health")
            except httpx.HTTPError as exc:
                raise InferenceError(
                    f"inference service unreachable: {exc}"
                ) from exc
        if response.status_code != 200:
            raise InferenceError(
                f"inference health returned {response.status_code}: "
                f"{_detail(response)}"
            )
        try:
            return response.json()
        except ValueError as exc:
            raise InferenceError(
                f"inference health returned invalid JSON: {exc}"
            ) from exc

    async def transcribe(
        self,
        wav_path: str | Path,
        language: str,
        transcript_mode: str,
        word_timestamps: bool,
    ) -> dict[str, Any]:
        timeout = httpx.Timeout(self.timeout, connect=min(10.0, self.timeout))
        data = {
            "language": language,
            "transcript_mode": transcript_mode,
            "word_timestamps": "true" if word_timestamps else "false",
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                with open(wav_path, "rb") as handle:
                    files = {
                        "file": (Path(wav_path).name, handle, "audio/wav"),
                    }
                    response = await client.post(
                        f"{self.base_url}/v1/transcribe",
                        data=data,
                        files=files,
                    )
            except httpx.HTTPError as exc:
                raise InferenceError(
                    f"inference service request failed: {exc}"
                ) from exc
        if response.status_code != 200:
            raise InferenceError(
                f"inference service returned {response.status_code}: "
                f"{_detail(response)}"
            )
        try:
            return response.json()
        except ValueError as exc:
            raise InferenceError(
                f"inference service returned invalid JSON: {exc}"
            ) from exc


def _detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict) and payload.get("detail") is not None:
        return str(payload["detail"])
    return (response.text or "").strip() or response.reason_phrase
