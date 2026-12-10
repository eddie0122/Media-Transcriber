import os
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config
from app.engine import Transcriber
from app.main import create_app

RESPONSE_KEYS = {
    "text",
    "language",
    "duration",
    "segments",
    "warnings",
    "model",
    "processing_seconds",
}


class FakeTranscriber:
    model_id = "fake-model"
    device = "cpu"

    def __init__(self):
        self._loaded = False
        self.load_calls = 0
        self.calls = []
        self.error = None
        self.temp_file_existed = None

    @property
    def loaded(self):
        return self._loaded

    def load(self):
        self.load_calls += 1
        self._loaded = True
        return self

    def transcribe(self, path, language, transcript_mode, word_timestamps):
        self.temp_file_existed = os.path.exists(path)
        self.calls.append(
            {
                "path": path,
                "language": language,
                "transcript_mode": transcript_mode,
                "word_timestamps": word_timestamps,
            }
        )
        if self.error is not None:
            raise self.error
        return {
            "text": "안녕하세요",
            "language": None if language == "auto" else language,
            "duration": 1.5,
            "segments": [
                {
                    "start": 0.0,
                    "end": 1.5,
                    "text": "안녕하세요",
                    "words": [{"word": "안녕하세요", "start": 0.1, "end": 1.2}],
                }
            ],
            "warnings": [],
            "model": self.model_id,
            "processing_seconds": 0.01,
        }


@pytest.fixture
def fake():
    return FakeTranscriber()


@pytest.fixture
def client(fake, monkeypatch):
    monkeypatch.setattr(config, "PRELOAD_MODEL", False)
    with TestClient(create_app(fake)) as test_client:
        yield test_client


def test_health(client, fake):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "model": "fake-model",
        "loaded": False,
        "backend": "mlx",
        "device": "cpu",
    }
    fake._loaded = True
    assert client.get("/health").json()["loaded"] is True


def test_preload_calls_load(fake, monkeypatch):
    monkeypatch.setattr(config, "PRELOAD_MODEL", True)
    with TestClient(create_app(fake)) as client:
        assert fake.load_calls == 1
        assert client.get("/health").json()["loaded"] is True


def test_transcribe_happy_path(client, fake):
    response = client.post(
        "/v1/transcribe",
        files={"file": ("sample.wav", b"RIFF....", "audio/wav")},
        data={"language": "ko"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) == RESPONSE_KEYS
    assert payload["language"] == "ko"
    assert payload["segments"][0]["words"] == [
        {"word": "안녕하세요", "start": 0.1, "end": 1.2}
    ]
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["language"] == "ko"
    assert call["transcript_mode"] == "verbatim"
    assert call["word_timestamps"] is True
    assert call["path"].endswith(".wav")
    assert fake.temp_file_existed is True
    assert not os.path.exists(call["path"])


def test_transcribe_parses_word_timestamps_and_mode(client, fake):
    response = client.post(
        "/v1/transcribe",
        files={"file": ("sample.mp4", b"data", "application/octet-stream")},
        data={
            "language": "auto",
            "transcript_mode": "clean",
            "word_timestamps": "0",
        },
    )
    assert response.status_code == 200, response.text
    call = fake.calls[0]
    assert call["language"] == "auto"
    assert call["transcript_mode"] == "clean"
    assert call["word_timestamps"] is False
    assert call["path"].endswith(".mp4")
    assert response.json()["language"] is None


@pytest.mark.parametrize(
    "data",
    [
        {"language": "fr"},
        {"transcript_mode": "loud"},
    ],
)
def test_invalid_fields(client, fake, data):
    response = client.post(
        "/v1/transcribe",
        files={"file": ("sample.wav", b"data", "audio/wav")},
        data=data,
    )
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert fake.calls == []


def test_empty_file(client, fake):
    response = client.post(
        "/v1/transcribe", files={"file": ("empty.wav", b"", "audio/wav")}
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "empty file"
    assert fake.calls == []


def test_missing_file(client):
    response = client.post("/v1/transcribe", data={"language": "ko"})
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_upload_too_large(client, fake, monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 0)
    response = client.post(
        "/v1/transcribe", files={"file": ("big.wav", b"0123456789", "audio/wav")}
    )
    assert response.status_code == 413
    assert "too large" in response.json()["detail"]
    assert fake.calls == []


def test_engine_error_returns_500(client, fake):
    fake.error = RuntimeError("boom")
    response = client.post(
        "/v1/transcribe", files={"file": ("sample.wav", b"data", "audio/wav")}
    )
    assert response.status_code == 500
    assert response.json()["detail"] == "transcription failed: boom"
    assert not os.path.exists(fake.calls[0]["path"])


class FakeModel:
    def __init__(self, output=None, error=None):
        self.output = output
        self.error = error
        self.calls = []

    def generate(self, path, **kwargs):
        self.calls.append({"path": path, **kwargs})
        if self.error is not None and kwargs.get("word_timestamps"):
            raise self.error
        return self.output


def _transcriber_with(model):
    transcriber = Transcriber("fake-model")
    transcriber._model = model
    return transcriber


def test_engine_normalizes_output():
    output = SimpleNamespace(
        text=" 안녕하세요 세계 ",
        language="ko",
        segments=[
            {
                "start": 0,
                "end": 34.2006,
                "text": " 안녕하세요 세계 ",
                "words": [
                    {
                        "word": " 안녕하세요 ",
                        "text": " 안녕하세요 ",
                        "start": np.float32(0.5),
                        "end": 1.25,
                    },
                    {"word": "   ", "text": "   ", "start": 1.25, "end": 1.3},
                    {"word": "세계", "text": "세계", "start": 1.5, "end": 2},
                ],
            }
        ],
    )
    result = _transcriber_with(FakeModel(output)).transcribe(
        "audio.wav", "ko", "verbatim", True
    )

    assert set(result) == RESPONSE_KEYS
    assert result["text"] == " 안녕하세요 세계 "
    assert result["language"] == "ko"
    assert result["duration"] == 34.201
    assert result["warnings"] == []
    assert result["model"] == "fake-model"
    assert isinstance(result["processing_seconds"], float)
    segment = result["segments"][0]
    assert segment["start"] == 0.0
    assert segment["end"] == 34.201
    assert type(segment["start"]) is float
    assert segment["words"] == [
        {"word": "안녕하세요", "start": 0.5, "end": 1.25},
        {"word": "세계", "start": 1.5, "end": 2.0},
    ]
    for word in segment["words"]:
        assert set(word) == {"word", "start", "end"}
        assert type(word["start"]) is float
        assert type(word["end"]) is float


def test_engine_empty_audio():
    result = _transcriber_with(
        FakeModel(SimpleNamespace(text="", segments=[], language="ko"))
    ).transcribe("silence.wav", "ko", "verbatim", True)
    assert result["text"] == ""
    assert result["segments"] == []
    assert result["duration"] == 0.0


def test_engine_language_auto_is_null():
    result = _transcriber_with(
        FakeModel(SimpleNamespace(text="hi", segments=[]))
    ).transcribe("audio.wav", "auto", "verbatim", False)
    assert result["language"] is None


def test_engine_word_timestamp_failure_retries_without_words():
    model = FakeModel(
        output=SimpleNamespace(
            text="hello world",
            segments=[{"start": 0.0, "end": 2.0, "text": "hello world"}],
        ),
        error=ValueError("No feasible word boundary alignment for this transcript"),
    )
    result = _transcriber_with(model).transcribe(
        "audio.wav", "en", "verbatim", True
    )
    assert result["warnings"] == [
        "word timestamps unavailable: "
        "No feasible word boundary alignment for this transcript"
    ]
    assert result["segments"][0]["words"] == []
    assert [call["word_timestamps"] for call in model.calls] == [True, False]


def test_engine_non_value_error_propagates():
    model = FakeModel(error=RuntimeError("bad"))
    with pytest.raises(RuntimeError, match="bad"):
        _transcriber_with(model).transcribe("audio.wav", "en", "verbatim", True)
