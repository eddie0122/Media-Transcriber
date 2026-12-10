"""Worker translation wiring with fakes: no ffmpeg, no network."""

from __future__ import annotations

import pytest

from app.config import load_settings
from app.store import JobStore
from app.translator import TranslationError
from app.worker import Worker


class FakeClient:
    def __init__(self, result):
        self.result = result

    async def transcribe(
        self, wav_path, language, transcript_mode, word_timestamps
    ):
        return self.result


class FakeTranslator:
    model = "fake-translator"

    def __init__(self, *, fail=False, warnings=None):
        self.fail = fail
        self.warnings = list(warnings or [])
        self.calls = []

    async def translate_lines(self, lines, source, target):
        if self.fail:
            raise TranslationError("llm down")
        self.calls.append((list(lines), source, target))
        return [f"T:{line}" for line in lines], list(self.warnings)


def result(text="hello"):
    return {
        "text": text,
        "language": "ko",
        "warnings": None,
        "segments": [
            {
                "start": 0.0,
                "end": 1.0,
                "text": text,
                "words": [{"word": text, "start": 0.0, "end": 1.0}],
            }
        ],
    }


@pytest.fixture
def queued_job(tmp_path, monkeypatch):
    async def fake_extract(source, wav_path, timeout):
        return None

    monkeypatch.setattr("app.worker.media.extract_audio", fake_extract)
    store = JobStore(tmp_path)
    store.create(
        filename="clip.m4a",
        language="ko",
        transcript_mode="verbatim",
        word_timestamps=True,
        media_duration=1.0,
        job_id="job1",
        translate_to="en",
    )
    job_dir = tmp_path / "jobs" / "job1"
    job_dir.mkdir(parents=True)
    (job_dir / "source.m4a").write_bytes(b"fake")
    try:
        yield store, store.next_queued()
    finally:
        store.close()


def make_worker(store, settings_dir, result_dict, translator):
    return Worker(
        store=store,
        client=FakeClient(result_dict),
        settings=load_settings({"DATA_DIR": str(settings_dir)}),
        translator=translator,
        poll_interval=0,
    )


async def test_process_attaches_translation_and_warnings(
    tmp_path, queued_job
):
    store, job = queued_job
    worker = make_worker(
        store, tmp_path, result(), FakeTranslator(warnings=["w1"])
    )

    await worker._process(job)

    completed = store.get("job1")
    assert completed["status"] == "completed"
    translated = completed["result"]["translation"]
    assert translated["language"] == "en"
    assert translated["source_language"] == "ko"
    assert translated["model"] == "fake-translator"
    assert translated["cues"] == [{"start": 0.0, "end": 1.0, "text": "T:hello"}]
    assert completed["result"]["warnings"] == ["w1"]
    assert worker.translator.calls == [(["hello"], "ko", "en")]


async def test_process_keeps_job_completed_when_translation_fails(
    tmp_path, queued_job
):
    store, job = queued_job
    worker = make_worker(store, tmp_path, result(), FakeTranslator(fail=True))

    await worker._process(job)

    completed = store.get("job1")
    assert completed["status"] == "completed"
    assert completed["error"] is None
    assert completed["result"]["translation_error"] == "llm down"
    assert completed["result"]["warnings"] == ["translation failed: llm down"]
    assert "translation" not in completed["result"]


async def test_process_uses_detected_language_when_source_is_auto(
    tmp_path, queued_job
):
    store, job = queued_job
    job["language"] = "auto"
    worker = make_worker(store, tmp_path, result(), FakeTranslator())

    await worker._process(job)

    assert worker.translator.calls == [(["hello"], "ko", "en")]
