"""ffprobe/ffmpeg helpers used by the worker and the upload endpoint."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any


class MediaError(Exception):
    """Raised when media cannot be probed or its audio cannot be extracted."""


async def _run(
    cmd: list[str], timeout: float | None
) -> tuple[int, bytes, bytes]:
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as exc:  # ffmpeg/ffprobe not installed
        raise MediaError(f"{cmd[0]} is not installed") from exc

    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        try:
            await proc.communicate()
        except Exception:  # pragma: no cover - best effort reaping
            pass
        raise MediaError(
            f"{cmd[0]} timed out after {timeout} seconds"
        ) from None

    return proc.returncode, stdout, stderr


def _tail(stderr: bytes, lines: int = 10) -> str:
    text = stderr.decode("utf-8", errors="replace").strip()
    if not text:
        return "unknown error"
    return "\n".join(text.splitlines()[-lines:])


async def probe(path: str | Path, timeout: float | None = None) -> dict[str, Any]:
    """Return ``{"duration": float|None, "has_audio": bool}`` for ``path``.

    Raises :class:`MediaError` when ffprobe fails (invalid or corrupt media).
    """

    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    returncode, stdout, stderr = await _run(cmd, timeout)
    if returncode != 0:
        raise MediaError(f"ffprobe failed: {_tail(stderr)}")

    try:
        data = json.loads(stdout.decode("utf-8", errors="replace") or "{}")
    except ValueError as exc:
        raise MediaError(f"ffprobe returned invalid JSON: {exc}") from exc

    duration: float | None = None
    sources = [data.get("format") or {}, *(data.get("streams") or [])]
    for source in sources:
        value = source.get("duration") if isinstance(source, dict) else None
        if value is None:
            continue
        try:
            candidate = float(value)
        except (TypeError, ValueError):
            continue
        if candidate < 0:
            continue
        if duration is None or candidate > duration:
            duration = candidate

    streams = data.get("streams") or []
    has_audio = any(
        isinstance(stream, dict) and stream.get("codec_type") == "audio"
        for stream in streams
    )
    return {"duration": duration, "has_audio": has_audio}


async def extract_audio(
    src: str | Path, dst_wav: str | Path, timeout: float | None = None
) -> None:
    """Extract 16 kHz mono PCM audio from ``src`` into ``dst_wav``."""

    cmd = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(src),
        "-vn",
        "-sn",
        "-dn",
        "-map",
        "0:a:0",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(dst_wav),
    ]
    returncode, _stdout, stderr = await _run(cmd, timeout)
    if returncode != 0:
        raise MediaError(f"ffmpeg failed to extract audio: {_tail(stderr)}")
