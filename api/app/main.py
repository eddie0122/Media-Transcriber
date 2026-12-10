"""FastAPI app factory and HTTP routes for the API gateway."""

from __future__ import annotations

import json
import logging
import re
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response

from .config import Settings, load_settings
from .formats import (
    bilingual_cues,
    build_cues,
    cues_to_txt,
    to_srt,
    to_txt,
    to_vtt,
)
from .inference_client import InferenceClient
from .media import MediaError, probe
from .store import JobStore
from .translator import Translator
from .worker import Worker

logger = logging.getLogger("app.main")

UPLOAD_CHUNK_SIZE = 1024 * 1024
LANGUAGES = {"ko", "en", "ja", "zh", "auto"}
TRANSCRIPT_MODES = {"verbatim", "clean"}
TRANSCRIPT_FORMATS = ("json", "txt", "srt", "vtt")
TRANSLATE_LANGUAGES = {"ko", "en", "ja", "zh"}
TRANSCRIPT_VARIANTS = ("original", "translation", "bilingual")

_EXTENSION_RE = re.compile(r"[A-Za-z0-9]{1,8}")
_PLUGIN_ZIP_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.zip")


def _job_payload(job: dict[str, Any], include_result: bool = False) -> dict[str, Any]:
    payload = {
        "id": job["id"],
        "status": job["status"],
        "filename": job["filename"],
        "language": job["language"],
        "translate_to": job.get("translate_to"),
        "transcript_mode": job["transcript_mode"],
        "word_timestamps": bool(job["word_timestamps"]),
        "media_duration": job["media_duration"],
        "created_at": job["created_at"],
        "started_at": job["started_at"],
        "completed_at": job["completed_at"],
        "error": job["error"],
    }
    if include_result and job["status"] == "completed":
        payload["result"] = job.get("result")
    return payload


def _safe_extension(filename: str | None) -> str:
    suffix = Path(filename or "").suffix
    extension = suffix[1:] if suffix.startswith(".") else suffix
    if _EXTENSION_RE.fullmatch(extension):
        return "." + extension.lower()
    return ".bin"


def _ascii_filename(name: str) -> str:
    cleaned = "".join(
        char if 32 <= ord(char) < 127 else "_" for char in name
    )
    return cleaned.replace('"', "_").replace("\\", "_") or "transcript"


def _content_disposition(
    filename: str | None, extension: str, lang: str | None = None
) -> str:
    stem = Path(filename or "transcript").stem or "transcript"
    full_name = f"{stem}.{lang}.{extension}" if lang else f"{stem}.{extension}"
    if full_name.isascii() and all(32 <= ord(char) < 127 for char in full_name):
        return f'inline; filename="{_ascii_filename(full_name)}"'
    fallback = _ascii_filename(
        re.sub(r"[^A-Za-z0-9._-]", "_", full_name)
        or f"transcript.{extension}"
    )
    encoded = quote(full_name, safe="")
    return f"inline; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"


def _media_type_for(fmt: str) -> str:
    return {
        "txt": "text/plain; charset=utf-8",
        "srt": "application/x-subrip; charset=utf-8",
        "vtt": "text/vtt; charset=utf-8",
    }[fmt]


def create_app(
    settings: Settings | None = None,
    client: InferenceClient | None = None,
    translator: Translator | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    inference = client if client is not None else InferenceClient(
        settings.inference_url, settings.inference_timeout_s
    )
    if translator is None and settings.translation_configured:
        translator = Translator(
            settings.translation_base_url,
            settings.translation_model or "",
            settings.translation_api_key,
            settings.translation_batch_size,
            settings.translation_timeout_s,
        )
    translation_info = {
        "configured": settings.translation_configured,
        "model": settings.translation_model,
        "base_url": settings.translation_base_url,
    }

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        (settings.data_dir / "jobs").mkdir(parents=True, exist_ok=True)
        store = JobStore(settings.data_dir)
        requeued = store.requeue_interrupted()
        if requeued:
            logger.info("requeued %d interrupted job(s)", requeued)
        worker = Worker(store, inference, settings, translator=translator)
        application.state.store = store
        application.state.worker = worker
        application.state.settings = settings
        application.state.client = inference
        worker.start()
        try:
            yield
        finally:
            await worker.stop()
            store.close()

    api = FastAPI(
        title="Media Transcriber API",
        version="1.0.0",
        lifespan=lifespan,
    )
    api.state.settings = settings
    api.state.client = inference

    @api.get("/health")
    async def health() -> dict[str, Any]:
        try:
            info = await inference.health()
        except Exception as exc:  # degraded, not an API failure
            return {
                "status": "degraded",
                "inference": {"error": str(exc)},
                "translation": dict(translation_info),
            }
        return {
            "status": "ok",
            "inference": info,
            "translation": dict(translation_info),
        }

    @api.get("/jellyfin/manifest.json")
    async def jellyfin_manifest(request: Request) -> JSONResponse:
        repo_dir = settings.plugin_repo_dir
        manifest_path = repo_dir / "manifest.json" if repo_dir is not None else None
        if manifest_path is None or not manifest_path.is_file():
            raise HTTPException(
                status_code=404,
                detail="plugin repository is empty; run jellyfin-plugin/build.sh",
            )
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail="plugin repository is empty; run jellyfin-plugin/build.sh",
            ) from exc
        except (OSError, ValueError) as exc:
            logger.error(
                "invalid plugin repository manifest %s: %s", manifest_path, exc
            )
            raise HTTPException(
                status_code=500, detail="plugin repository manifest is invalid"
            ) from exc
        if not isinstance(manifest, list):
            logger.error(
                "plugin repository manifest %s is not a list", manifest_path
            )
            raise HTTPException(
                status_code=500, detail="plugin repository manifest is invalid"
            )

        base = settings.plugin_repo_base_url or str(request.base_url).rstrip("/")
        for package in manifest:
            if not isinstance(package, dict):
                continue
            for version in package.get("versions", []) or []:
                if not isinstance(version, dict):
                    continue
                source_url = version.get("sourceUrl")
                if isinstance(source_url, str) and not source_url.startswith(
                    ("http://", "https://")
                ):
                    version["sourceUrl"] = (
                        f"{base}/jellyfin/{quote(source_url)}"
                    )
        return JSONResponse(manifest, headers={"Cache-Control": "no-cache"})

    @api.get("/jellyfin/{filename}")
    async def jellyfin_plugin_file(filename: str) -> FileResponse:
        repo_dir = settings.plugin_repo_dir
        if (
            repo_dir is None
            or ".." in filename
            or not _PLUGIN_ZIP_RE.fullmatch(filename)
        ):
            raise HTTPException(status_code=404, detail="plugin file not found")
        root = repo_dir.resolve()
        path = (repo_dir / filename).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise HTTPException(status_code=404, detail="plugin file not found")
        return FileResponse(
            path, media_type="application/zip", filename=filename
        )

    @api.post("/v1/transcriptions", status_code=202)
    async def create_transcription(
        request: Request,
        file: UploadFile = File(...),
        language: str = Form("auto"),
        transcript_mode: str = Form("verbatim"),
        word_timestamps: bool = Form(True),
        translate_to: str = Form(""),
    ) -> JSONResponse:
        if language not in LANGUAGES:
            raise HTTPException(
                status_code=422,
                detail=(
                    "language must be one of: "
                    + ", ".join(sorted(LANGUAGES))
                ),
            )
        if transcript_mode not in TRANSCRIPT_MODES:
            raise HTTPException(
                status_code=422,
                detail=(
                    "transcript_mode must be one of: "
                    + ", ".join(sorted(TRANSCRIPT_MODES))
                ),
            )
        target = translate_to.strip().lower() or None
        if target is not None and target not in TRANSLATE_LANGUAGES:
            raise HTTPException(
                status_code=422,
                detail=(
                    "translate_to must be one of: "
                    + ", ".join(sorted(TRANSLATE_LANGUAGES))
                ),
            )
        if target is not None and not settings.translation_configured:
            raise HTTPException(
                status_code=503,
                detail="translation is not configured (set TRANSLATION_MODEL)",
            )

        store: JobStore = request.app.state.store
        worker: Worker = request.app.state.worker
        job_id = uuid.uuid4().hex
        job_dir = settings.data_dir / "jobs" / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        destination = job_dir / f"source{_safe_extension(file.filename)}"
        max_bytes = settings.max_upload_mb * 1024 * 1024
        size = 0

        try:
            try:
                with destination.open("wb") as handle:
                    while True:
                        chunk = await file.read(UPLOAD_CHUNK_SIZE)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > max_bytes:
                            raise HTTPException(
                                status_code=413,
                                detail=(
                                    "file exceeds the maximum upload size of "
                                    f"{settings.max_upload_mb} MB"
                                ),
                            )
                        handle.write(chunk)
            finally:
                await file.close()
        except HTTPException:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise

        try:
            media_info = await probe(destination, settings.ffmpeg_timeout_s)
        except MediaError as exc:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise HTTPException(
                status_code=400, detail=f"invalid media file: {exc}"
            ) from exc

        if not media_info["has_audio"]:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise HTTPException(
                status_code=400, detail="file has no audio stream"
            )

        job = store.create(
            filename=file.filename or destination.name,
            language=language,
            transcript_mode=transcript_mode,
            word_timestamps=word_timestamps,
            media_duration=media_info["duration"],
            job_id=job_id,
            translate_to=target,
        )
        worker.wake()
        return JSONResponse(_job_payload(job), status_code=202)

    @api.get("/v1/transcriptions")
    async def list_transcriptions(
        request: Request,
        limit: int = Query(50, ge=1, le=500),
        offset: int = Query(0, ge=0),
    ) -> dict[str, Any]:
        store: JobStore = request.app.state.store
        jobs = store.list(limit=limit, offset=offset)
        return {"items": [_job_payload(job) for job in jobs]}

    @api.get("/v1/transcriptions/{job_id}")
    async def get_transcription(
        job_id: str, request: Request
    ) -> dict[str, Any]:
        store: JobStore = request.app.state.store
        job = store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="job not found")
        return _job_payload(job, include_result=True)

    @api.get("/v1/transcriptions/{job_id}/transcript")
    async def get_transcript(
        job_id: str,
        request: Request,
        format: str = Query("json"),
        variant: str = Query("original"),
    ) -> Response:
        if format not in TRANSCRIPT_FORMATS:
            raise HTTPException(
                status_code=422,
                detail="format must be one of: " + ", ".join(TRANSCRIPT_FORMATS),
            )
        if variant not in TRANSCRIPT_VARIANTS:
            raise HTTPException(
                status_code=422,
                detail=(
                    "variant must be one of: "
                    + ", ".join(TRANSCRIPT_VARIANTS)
                ),
            )
        store: JobStore = request.app.state.store
        job = store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="job not found")
        if job["status"] != "completed":
            raise HTTPException(
                status_code=409, detail=f"job is {job['status']}"
            )
        result = job.get("result")
        if result is None:
            raise HTTPException(
                status_code=500, detail="transcript result is missing"
            )

        if format == "json":
            return JSONResponse(
                result,
                headers={
                    "Content-Disposition": _content_disposition(
                        job["filename"], format
                    )
                },
            )

        translation = None
        lang = None
        if variant != "original":
            translation = result.get("translation")
            if not translation:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        result.get("translation_error")
                        or "no translation was requested for this job"
                    ),
                )
            lang = translation.get("language")

        headers = {
            "Content-Disposition": _content_disposition(
                job["filename"], format, lang
            )
        }
        if format == "txt":
            if variant == "original":
                body = to_txt(result)
            elif variant == "translation":
                body = str(translation.get("text") or "").rstrip("\n") + "\n"
            else:
                body = cues_to_txt(
                    bilingual_cues(build_cues(result), translation["cues"])
                )
            return Response(
                content=body,
                media_type=_media_type_for("txt"),
                headers=headers,
            )

        if variant == "original":
            cues = build_cues(result)
        elif variant == "translation":
            cues = translation["cues"]
        else:
            cues = bilingual_cues(build_cues(result), translation["cues"])
        body = to_srt(cues) if format == "srt" else to_vtt(cues)
        return Response(
            content=body,
            media_type=_media_type_for(format),
            headers=headers,
        )

    @api.delete("/v1/transcriptions/{job_id}", status_code=204)
    async def delete_transcription(job_id: str, request: Request) -> Response:
        store: JobStore = request.app.state.store
        job = store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="job not found")
        if job["status"] == "processing":
            raise HTTPException(
                status_code=409, detail="job is processing"
            )
        shutil.rmtree(settings.data_dir / "jobs" / job_id, ignore_errors=True)
        store.delete(job_id)
        return Response(status_code=204)

    return api


app = create_app()
