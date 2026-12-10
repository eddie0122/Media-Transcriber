"""End-to-end tests of the HTTP API with a fake inference client."""

from __future__ import annotations

import asyncio
import copy
import shutil
import subprocess
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.inference_client import InferenceError
from app.main import create_app
from app.store import JobStore
from app.translator import TranslationError

FFMPEG = shutil.which("ffmpeg")

RESULT = {
    "text": "안녕하세요. 반갑습니다.",
    "language": "ko",
    "duration": 1.0,
    "segments": [
        {
            "start": 0.0,
            "end": 1.0,
            "text": "안녕하세요. 반갑습니다.",
            "words": [
                {"word": "안녕하세요.", "start": 0.0, "end": 0.5},
                {"word": "반갑습니다.", "start": 0.6, "end": 1.0},
            ],
        }
    ],
    "warnings": [],
    "model": "mlx-community/cohere-transcribe-2.0-bf16",
    "processing_seconds": 0.1,
}


class FakeClient:
    def __init__(
        self,
        *,
        fail=False,
        block=None,
        started=None,
        health_error=None,
        result=None,
    ):
        self.fail = fail
        self.block = block
        self.started = started
        self.health_error = health_error
        self.result = copy.deepcopy(RESULT) if result is None else result
        self.calls = []

    async def health(self):
        if self.health_error is not None:
            raise InferenceError(self.health_error)
        return {
            "status": "ok",
            "model": "mlx-community/cohere-transcribe-2.0-bf16",
            "loaded": True,
            "backend": "mlx",
            "device": "gpu",
        }

    async def transcribe(self, wav_path, language, transcript_mode, word_timestamps):
        if self.started is not None:
            self.started.set()
        if self.block is not None:
            while not self.block.is_set():
                await asyncio.sleep(0.01)
        if self.fail:
            raise InferenceError("upstream exploded")
        self.calls.append((str(wav_path), language, transcript_mode, word_timestamps))
        return self.result


class FakeTranslator:
    """Translator stand-in; mirrors ``Translator.translate_lines``."""

    model = "fake-translator"

    def __init__(self, *, fail=False):
        self.fail = fail
        self.calls = []

    async def translate_lines(self, lines, source, target):
        if self.fail:
            raise TranslationError("llm down")
        self.calls.append((list(lines), source, target))
        return [f"T:{line}" for line in lines], []


def make_app(tmp_path, client, translator=None, **env):
    settings = load_settings({"DATA_DIR": str(tmp_path), **env})
    return create_app(settings=settings, client=client, translator=translator)


@pytest.fixture(scope="module")
def audio_bytes(tmp_path_factory):
    if FFMPEG is None:
        pytest.skip("ffmpeg not installed")
    path = tmp_path_factory.mktemp("media") / "clip.m4a"
    subprocess.run(
        [
            FFMPEG,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-t",
            "1",
            str(path),
        ],
        check=True,
        capture_output=True,
    )
    return path.read_bytes()


@pytest.fixture(scope="module")
def video_only_bytes(tmp_path_factory):
    if FFMPEG is None:
        pytest.skip("ffmpeg not installed")
    path = tmp_path_factory.mktemp("media") / "video_only.mp4"
    subprocess.run(
        [
            FFMPEG,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1:size=64x64:rate=10",
            "-an",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
        capture_output=True,
    )
    return path.read_bytes()


def upload(client, data, filename="clip.m4a", content_type="audio/mp4", **fields):
    form = {"language": "ko", "transcript_mode": "verbatim", "word_timestamps": "true"}
    form.update({key: str(value) for key, value in fields.items()})
    return client.post(
        "/v1/transcriptions",
        files={"file": (filename, data, content_type)},
        data=form,
    )


def wait_for_status(client, job_id, status, timeout=10.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        response = client.get(f"/v1/transcriptions/{job_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] == status:
            return last
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not reach {status!r}; last={last}")


def test_health_ok(tmp_path):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["inference"]["model"].startswith("mlx-community/")
    assert body["translation"]["configured"] is False
    assert body["translation"]["model"] is None


def test_health_translation_configured(tmp_path):
    app = make_app(
        tmp_path,
        FakeClient(),
        translator=FakeTranslator(),
        TRANSLATION_MODEL="m",
        TRANSLATION_BASE_URL="http://llm.test/v1",
    )
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["translation"] == {
        "configured": True,
        "model": "m",
        "base_url": "http://llm.test/v1",
    }


def test_health_degraded(tmp_path):
    app = make_app(tmp_path, FakeClient(health_error="connection refused"))
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert "connection refused" in body["inference"]["error"]
    assert body["translation"]["configured"] is False


def test_upload_completes_and_renders_all_formats(tmp_path, audio_bytes):
    fake = FakeClient()
    app = make_app(tmp_path, fake)
    with TestClient(app) as client:
        response = upload(client, audio_bytes, language="ko")
        assert response.status_code == 202, response.text
        job = response.json()
        assert job["status"] == "queued"
        assert job["filename"] == "clip.m4a"
        assert job["language"] == "ko"
        assert job["transcript_mode"] == "verbatim"
        assert job["word_timestamps"] is True
        assert job["media_duration"] == pytest.approx(1.0, abs=0.2)
        assert "result" not in job

        completed = wait_for_status(client, job["id"], "completed")
        assert completed["result"]["text"] == RESULT["text"]
        assert completed["started_at"]
        assert completed["completed_at"]
        assert fake.calls and fake.calls[0][1:] == ("ko", "verbatim", True)

        json_response = client.get(
            f"/v1/transcriptions/{job['id']}/transcript?format=json"
        )
        assert json_response.status_code == 200
        assert json_response.json() == RESULT
        assert json_response.headers["content-type"].startswith("application/json")

        txt_response = client.get(
            f"/v1/transcriptions/{job['id']}/transcript?format=txt"
        )
        assert txt_response.status_code == 200
        assert txt_response.headers["content-type"] == "text/plain; charset=utf-8"
        assert txt_response.text == RESULT["text"] + "\n"

        srt_response = client.get(
            f"/v1/transcriptions/{job['id']}/transcript?format=srt"
        )
        assert srt_response.status_code == 200
        assert (
            srt_response.headers["content-type"]
            == "application/x-subrip; charset=utf-8"
        )
        assert srt_response.text == (
            "1\n"
            "00:00:00,000 --> 00:00:00,500\n"
            "안녕하세요.\n"
            "\n"
            "2\n"
            "00:00:00,600 --> 00:00:01,000\n"
            "반갑습니다.\n"
        )
        assert (
            srt_response.headers["content-disposition"]
            == 'inline; filename="clip.srt"'
        )

        vtt_response = client.get(
            f"/v1/transcriptions/{job['id']}/transcript?format=vtt"
        )
        assert vtt_response.status_code == 200
        assert vtt_response.headers["content-type"] == "text/vtt; charset=utf-8"
        assert vtt_response.text.startswith("WEBVTT\n\n")
        assert "00:00:00.000 --> 00:00:00.500" in vtt_response.text


def test_non_ascii_filename_content_disposition(tmp_path, audio_bytes):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        response = upload(client, audio_bytes, filename="회의.m4a")
        assert response.status_code == 202
        job_id = response.json()["id"]
        wait_for_status(client, job_id, "completed")
        transcript = client.get(
            f"/v1/transcriptions/{job_id}/transcript?format=srt"
        )
    disposition = transcript.headers["content-disposition"]
    assert disposition.startswith('inline; filename="')
    assert "filename*=UTF-8''" in disposition
    assert "%ED%9A%8C%EC%9D%98.srt" in disposition


def test_invalid_language_422(tmp_path, audio_bytes):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        response = upload(client, audio_bytes, language="fr")
    assert response.status_code == 422
    assert "language" in response.json()["detail"]


def test_invalid_transcript_mode_422(tmp_path, audio_bytes):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        response = upload(client, audio_bytes, transcript_mode="verbose")
    assert response.status_code == 422
    assert "transcript_mode" in response.json()["detail"]


def test_invalid_format_422(tmp_path, audio_bytes):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        response = upload(client, audio_bytes)
        job_id = response.json()["id"]
        wait_for_status(client, job_id, "completed")
        transcript = client.get(
            f"/v1/transcriptions/{job_id}/transcript?format=docx"
        )
    assert transcript.status_code == 422
    assert "format" in transcript.json()["detail"]


def test_video_without_audio_returns_400(tmp_path, video_only_bytes):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        response = upload(client, video_only_bytes, filename="video.mp4")
    assert response.status_code == 400
    assert response.json()["detail"] == "file has no audio stream"


def test_invalid_media_returns_400(tmp_path):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        response = upload(client, b"not media at all", filename="broken.mp4")
    assert response.status_code == 400
    assert response.json()["detail"].startswith("invalid media file:")


def test_upload_too_large_returns_413(tmp_path):
    app = make_app(tmp_path, FakeClient(), MAX_UPLOAD_MB="1")
    with TestClient(app) as client:
        response = upload(client, b"\0" * (1536 * 1024), filename="big.m4a")
    assert response.status_code == 413
    assert "maximum upload size" in response.json()["detail"]


def test_unknown_job_returns_404(tmp_path):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        assert client.get("/v1/transcriptions/nope").status_code == 404
        assert (
            client.get("/v1/transcriptions/nope/transcript").status_code == 404
        )
        assert client.delete("/v1/transcriptions/nope").status_code == 404


def test_transcript_before_completion_returns_409(tmp_path, audio_bytes):
    release = threading.Event()
    app = make_app(tmp_path, FakeClient(block=release))
    try:
        with TestClient(app) as client:
            response = upload(client, audio_bytes)
            assert response.status_code == 202
            job_id = response.json()["id"]
            wait_for_status(client, job_id, "processing")

            transcript = client.get(f"/v1/transcriptions/{job_id}/transcript")
            assert transcript.status_code == 409
            assert transcript.json()["detail"] == "job is processing"

            deleted = client.delete(f"/v1/transcriptions/{job_id}")
            assert deleted.status_code == 409

            release.set()
            wait_for_status(client, job_id, "completed")
            assert (
                client.get(
                    f"/v1/transcriptions/{job_id}/transcript"
                ).status_code
                == 200
            )
    finally:
        release.set()


def test_failed_job_is_reported(tmp_path, audio_bytes):
    app = make_app(tmp_path, FakeClient(fail=True))
    with TestClient(app) as client:
        response = upload(client, audio_bytes)
        assert response.status_code == 202
        job_id = response.json()["id"]
        failed = wait_for_status(client, job_id, "failed")
        assert "upstream exploded" in failed["error"]

        transcript = client.get(f"/v1/transcriptions/{job_id}/transcript")
        assert transcript.status_code == 409
        assert transcript.json()["detail"] == "job is failed"

        deleted = client.delete(f"/v1/transcriptions/{job_id}")
        assert deleted.status_code == 204
        assert client.get(f"/v1/transcriptions/{job_id}").status_code == 404


def test_delete_completed_job(tmp_path, audio_bytes):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        response = upload(client, audio_bytes)
        job_id = response.json()["id"]
        wait_for_status(client, job_id, "completed")

        deleted = client.delete(f"/v1/transcriptions/{job_id}")
        assert deleted.status_code == 204
        assert client.get(f"/v1/transcriptions/{job_id}").status_code == 404

    assert not (tmp_path / "jobs" / job_id).exists()


def test_list_jobs_without_result_and_newest_first(tmp_path, audio_bytes):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        first = upload(client, audio_bytes).json()["id"]
        wait_for_status(client, first, "completed")
        second = upload(client, audio_bytes).json()["id"]
        wait_for_status(client, second, "completed")

        response = client.get("/v1/transcriptions?limit=50&offset=0")
        assert response.status_code == 200
        items = response.json()["items"]
        assert [item["id"] for item in items] == [second, first]
        assert all("result" not in item for item in items)

        page = client.get("/v1/transcriptions?limit=1&offset=1")
        assert [item["id"] for item in page.json()["items"]] == [first]


def test_restart_requeues_interrupted_jobs(tmp_path):
    store = JobStore(tmp_path)
    try:
        job = store.create(
            filename="clip.m4a",
            language="ko",
            transcript_mode="verbatim",
            word_timestamps=True,
            media_duration=1.0,
        )
        assert store.mark_processing(job["id"]) is True
        assert store.get(job["id"])["status"] == "processing"
        assert store.requeue_interrupted() == 1
        requeued = store.get(job["id"])
        assert requeued["status"] == "queued"
        assert requeued["started_at"] is None
    finally:
        store.close()


def test_worker_cancellation_keeps_media_for_restart(tmp_path, audio_bytes):
    """Graceful shutdown must not delete the media of a requeued job."""

    block = threading.Event()
    started = threading.Event()
    first_app = make_app(tmp_path, FakeClient(block=block, started=started))
    with TestClient(first_app) as client:
        response = upload(client, audio_bytes)
        assert response.status_code == 202
        job_id = response.json()["id"]
        assert started.wait(10), "worker never reached the inference call"
        assert (
            client.get(f"/v1/transcriptions/{job_id}").json()["status"]
            == "processing"
        )
    # Exiting the TestClient stops the lifespan, which cancels the worker.

    job_dir = tmp_path / "jobs" / job_id
    assert any(path.name.startswith("source") for path in job_dir.iterdir())
    assert (job_dir / "audio.wav").exists()

    store = JobStore(tmp_path)
    try:
        assert store.get(job_id)["status"] == "processing"
    finally:
        store.close()

    # A restart requeues the interrupted job and reprocesses it from its media.
    second_app = make_app(tmp_path, FakeClient())
    with TestClient(second_app) as client:
        completed = wait_for_status(client, job_id, "completed")
        assert completed["result"]["text"] == RESULT["text"]
        transcript = client.get(
            f"/v1/transcriptions/{job_id}/transcript?format=txt"
        )
        assert transcript.status_code == 200
        assert transcript.text == RESULT["text"] + "\n"


def test_keep_media_keeps_source_files(tmp_path, audio_bytes):
    app = make_app(tmp_path, FakeClient(), KEEP_MEDIA="1")
    with TestClient(app) as client:
        response = upload(client, audio_bytes)
        job_id = response.json()["id"]
        wait_for_status(client, job_id, "completed")

    job_dir = tmp_path / "jobs" / job_id
    files = sorted(path.name for path in job_dir.iterdir())
    assert any(name.startswith("source") for name in files)
    assert "audio.wav" in files


def test_upload_with_translation_renders_variants(tmp_path, audio_bytes):
    fake = FakeTranslator()
    app = make_app(
        tmp_path,
        FakeClient(),
        translator=fake,
        TRANSLATION_MODEL="m",
    )
    with TestClient(app) as client:
        response = upload(client, audio_bytes, language="ko", translate_to="en")
        assert response.status_code == 202, response.text
        job = response.json()
        assert job["translate_to"] == "en"
        job_id = job["id"]

        completed = wait_for_status(client, job_id, "completed")
        translation = completed["result"]["translation"]
        assert translation["language"] == "en"
        assert translation["source_language"] == "ko"
        assert translation["model"] == "fake-translator"
        assert [cue["text"] for cue in translation["cues"]] == [
            "T:안녕하세요.",
            "T:반갑습니다.",
        ]
        assert fake.calls == [(["안녕하세요.", "반갑습니다."], "ko", "en")]

        original_srt = client.get(
            f"/v1/transcriptions/{job_id}/transcript?format=srt"
        )
        translated_srt = client.get(
            f"/v1/transcriptions/{job_id}/transcript"
            "?format=srt&variant=translation"
        )
        assert translated_srt.status_code == 200
        assert translated_srt.text == (
            "1\n"
            "00:00:00,000 --> 00:00:00,500\n"
            "T:안녕하세요.\n"
            "\n"
            "2\n"
            "00:00:00,600 --> 00:00:01,000\n"
            "T:반갑습니다.\n"
        )
        assert [
            line for line in translated_srt.text.splitlines() if " --> " in line
        ] == [
            line for line in original_srt.text.splitlines() if " --> " in line
        ]
        assert (
            translated_srt.headers["content-disposition"]
            == 'inline; filename="clip.en.srt"'
        )

        bilingual_srt = client.get(
            f"/v1/transcriptions/{job_id}/transcript"
            "?format=srt&variant=bilingual"
        )
        assert bilingual_srt.status_code == 200
        assert bilingual_srt.text == (
            "1\n"
            "00:00:00,000 --> 00:00:00,500\n"
            "T:안녕하세요.\n"
            "안녕하세요.\n"
            "\n"
            "2\n"
            "00:00:00,600 --> 00:00:01,000\n"
            "T:반갑습니다.\n"
            "반갑습니다.\n"
        )

        translated_txt = client.get(
            f"/v1/transcriptions/{job_id}/transcript"
            "?format=txt&variant=translation"
        )
        assert translated_txt.status_code == 200
        assert translated_txt.text == "T:안녕하세요. T:반갑습니다.\n"

        bilingual_txt = client.get(
            f"/v1/transcriptions/{job_id}/transcript"
            "?format=txt&variant=bilingual"
        )
        assert bilingual_txt.status_code == 200
        assert bilingual_txt.text == (
            "T:안녕하세요.\n안녕하세요.\n\nT:반갑습니다.\n반갑습니다.\n"
        )
        assert (
            bilingual_txt.headers["content-disposition"]
            == 'inline; filename="clip.en.txt"'
        )

        json_response = client.get(
            f"/v1/transcriptions/{job_id}/transcript?format=json"
        )
        assert json_response.status_code == 200
        assert json_response.json()["translation"]["language"] == "en"

        # Original output is unchanged when a translation exists.
        original_txt = client.get(
            f"/v1/transcriptions/{job_id}/transcript?format=txt&variant=original"
        )
        assert original_txt.text == RESULT["text"] + "\n"
        assert (
            original_txt.headers["content-disposition"]
            == 'inline; filename="clip.txt"'
        )


def test_translate_to_invalid_422(tmp_path, audio_bytes):
    app = make_app(
        tmp_path,
        FakeClient(),
        translator=FakeTranslator(),
        TRANSLATION_MODEL="m",
    )
    with TestClient(app) as client:
        response = upload(client, audio_bytes, translate_to="fr")
    assert response.status_code == 422
    assert "translate_to" in response.json()["detail"]


def test_translate_to_without_configuration_returns_503(tmp_path, audio_bytes):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        response = upload(client, audio_bytes, translate_to="en")
    assert response.status_code == 503
    assert response.json()["detail"] == (
        "translation is not configured (set TRANSLATION_MODEL)"
    )
    assert list((tmp_path / "jobs").iterdir()) == []


def test_variant_without_translation_returns_409(tmp_path, audio_bytes):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        job_id = upload(client, audio_bytes).json()["id"]
        wait_for_status(client, job_id, "completed")

        translated = client.get(
            f"/v1/transcriptions/{job_id}/transcript"
            "?format=srt&variant=translation"
        )
        assert translated.status_code == 409
        assert translated.json()["detail"] == (
            "no translation was requested for this job"
        )

        invalid = client.get(
            f"/v1/transcriptions/{job_id}/transcript?variant=bogus"
        )
        assert invalid.status_code == 422
        assert "variant" in invalid.json()["detail"]


def test_translation_failure_keeps_job_completed(tmp_path, audio_bytes):
    app = make_app(
        tmp_path,
        FakeClient(),
        translator=FakeTranslator(fail=True),
        TRANSLATION_MODEL="m",
    )
    with TestClient(app) as client:
        response = upload(client, audio_bytes, translate_to="en")
        assert response.status_code == 202, response.text
        job_id = response.json()["id"]

        completed = wait_for_status(client, job_id, "completed")
        result = completed["result"]
        assert result["translation_error"] == "llm down"
        assert "translation failed: llm down" in result["warnings"]
        assert "translation" not in result

        translated = client.get(
            f"/v1/transcriptions/{job_id}/transcript"
            "?format=srt&variant=translation"
        )
        assert translated.status_code == 409
        assert translated.json()["detail"] == "llm down"
