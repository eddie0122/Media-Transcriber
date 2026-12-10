"""Tests for the httpx inference client using respx mocks."""

from __future__ import annotations

import httpx
import pytest
import respx

from app.inference_client import InferenceClient, InferenceError

BASE = "http://inference.test"


@respx.mock
async def test_transcribe_success(tmp_path):
    wav = tmp_path / "audio.wav"
    wav.write_bytes(b"RIFF....WAVE")
    route = respx.post(f"{BASE}/v1/transcribe").mock(
        return_value=httpx.Response(200, json={"text": "hi", "language": "ko"})
    )
    client = InferenceClient(BASE, timeout=30)
    result = await client.transcribe(wav, "ko", "clean", False)
    assert result == {"text": "hi", "language": "ko"}
    assert route.called
    request = route.calls.last.request
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert b'name="language"' in request.content
    assert b'name="transcript_mode"' in request.content
    assert b'name="word_timestamps"' in request.content
    assert b"\r\nfalse\r\n" in request.content
    assert b'name="file"' in request.content


@respx.mock
async def test_transcribe_500_includes_detail(tmp_path):
    wav = tmp_path / "audio.wav"
    wav.write_bytes(b"RIFF")
    respx.post(f"{BASE}/v1/transcribe").mock(
        return_value=httpx.Response(500, json={"detail": "model crashed"})
    )
    client = InferenceClient(BASE, timeout=30)
    with pytest.raises(InferenceError) as excinfo:
        await client.transcribe(wav, "ko", "verbatim", True)
    assert "model crashed" in str(excinfo.value)
    assert "500" in str(excinfo.value)


@respx.mock
async def test_transcribe_connection_error(tmp_path):
    wav = tmp_path / "audio.wav"
    wav.write_bytes(b"RIFF")
    respx.post(f"{BASE}/v1/transcribe").mock(
        side_effect=httpx.ConnectError("connection refused")
    )
    client = InferenceClient(BASE, timeout=30)
    with pytest.raises(InferenceError):
        await client.transcribe(wav, "auto", "verbatim", True)


@respx.mock
async def test_health_success():
    respx.get(f"{BASE}/health").mock(
        return_value=httpx.Response(
            200, json={"status": "ok", "backend": "mlx"}
        )
    )
    assert await InferenceClient(BASE).health() == {
        "status": "ok",
        "backend": "mlx",
    }


@respx.mock
async def test_health_non_200():
    respx.get(f"{BASE}/health").mock(
        return_value=httpx.Response(503, json={"detail": "loading"})
    )
    with pytest.raises(InferenceError):
        await InferenceClient(BASE).health()


@respx.mock
async def test_health_connection_error():
    respx.get(f"{BASE}/health").mock(
        side_effect=httpx.ConnectError("refused")
    )
    with pytest.raises(InferenceError):
        await InferenceClient(BASE).health()
