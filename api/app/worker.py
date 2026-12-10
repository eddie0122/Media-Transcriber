"""Background job runner: one transcription at a time, oldest first."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from . import media
from .config import Settings
from .formats import build_cues
from .inference_client import InferenceClient
from .store import JobStore
from .translator import Translator, translate_cues

logger = logging.getLogger("app.worker")


class Worker:
    def __init__(
        self,
        store: JobStore,
        client: InferenceClient,
        settings: Settings,
        translator: Translator | None = None,
        poll_interval: float = 3.0,
    ) -> None:
        self.store = store
        self.client = client
        self.settings = settings
        self.translator = translator
        self.poll_interval = poll_interval
        self._wake = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    # -- lifecycle -------------------------------------------------------
    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(
                self._run(), name="transcription-worker"
            )

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task is None:
            return
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    def wake(self) -> None:
        self._wake.set()

    # -- loop ------------------------------------------------------------
    async def _run(self) -> None:
        while True:
            self._wake.clear()
            job = self.store.next_queued()
            if job is None:
                try:
                    await asyncio.wait_for(
                        self._wake.wait(), timeout=self.poll_interval
                    )
                except TimeoutError:
                    pass
                continue
            await self._process(job)

    async def _process(self, job: dict[str, Any]) -> None:
        job_id = job["id"]
        job_dir = self.settings.data_dir / "jobs" / job_id
        cancelled = False
        try:
            if not self.store.mark_processing(job_id):
                logger.warning("job %s disappeared before processing", job_id)
                return
            job_dir.mkdir(parents=True, exist_ok=True)
            sources = sorted(job_dir.glob("source.*"))
            if not sources:
                raise media.MediaError("uploaded media file is missing")
            wav_path = job_dir / "audio.wav"
            await media.extract_audio(
                sources[0], wav_path, self.settings.ffmpeg_timeout_s
            )
            result = await self.client.transcribe(
                wav_path,
                job["language"],
                job["transcript_mode"],
                bool(job["word_timestamps"]),
            )
            if job.get("translate_to"):
                await self._translate(job, result)
            self.store.mark_completed(job_id, result)
            logger.info("job %s completed", job_id)
        except asyncio.CancelledError:
            cancelled = True
            raise
        except Exception as exc:  # keep the loop alive for the next job
            logger.exception("job %s failed", job_id)
            try:
                self.store.mark_failed(
                    job_id, str(exc) or exc.__class__.__name__
                )
            except Exception:  # pragma: no cover - store failure
                logger.exception("could not record failure for job %s", job_id)
        finally:
            # On cancellation (graceful shutdown) the row stays 'processing' and
            # is requeued on the next startup, so keep the media it needs. A
            # partially written audio.wav is overwritten by ffmpeg -y.
            if not cancelled and not self.settings.keep_media:
                _remove_media(job_dir)

    async def _translate(
        self, job: dict[str, Any], result: dict[str, Any]
    ) -> None:
        """Attach a translation to ``result``; never fail the job."""

        job_id = job["id"]
        warnings = result.get("warnings")
        if not isinstance(warnings, list):
            warnings = []
            result["warnings"] = warnings
        source = (
            job["language"]
            if job["language"] != "auto"
            else (result.get("language") or "auto")
        )
        try:
            translation = await translate_cues(
                self.translator,
                build_cues(result),
                source,
                job["translate_to"],
            )
            result["translation"] = translation
            warnings.extend(translation.get("warnings") or [])
            logger.info(
                "job %s translated to %s in %.1fs",
                job_id,
                job["translate_to"],
                translation["processing_seconds"],
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("job %s translation failed: %s", job_id, exc)
            result["translation_error"] = str(exc) or exc.__class__.__name__
            warnings.append(f"translation failed: {result['translation_error']}")


def _remove_media(job_dir: Path) -> None:
    for path in job_dir.glob("source.*"):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    wav_path = job_dir / "audio.wav"
    try:
        wav_path.unlink()
    except FileNotFoundError:
        pass
    try:
        job_dir.rmdir()
    except OSError:
        pass
