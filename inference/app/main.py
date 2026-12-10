"""FastAPI service for native MLX transcription."""

import logging
import os
import tempfile
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import config
from .engine import SUPPORTED_LANGUAGES, Transcriber

logger = logging.getLogger(__name__)

ALLOWED_LANGUAGES = SUPPORTED_LANGUAGES + ("auto",)
ALLOWED_MODES = ("verbatim", "clean")
CHUNK_SIZE = 1024 * 1024


def _suffix(filename: str | None) -> str:
    suffix = os.path.splitext(filename or "")[1]
    return suffix if suffix and len(suffix) <= 16 else ".wav"


async def _save_upload(upload: UploadFile, max_bytes: int) -> tuple[str, int]:
    """Stream the upload to a temp file and return (path, size)."""
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=_suffix(upload.filename))
    size = 0
    try:
        while True:
            chunk = await upload.read(CHUNK_SIZE)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"file too large (max {config.MAX_UPLOAD_MB} MB)",
                )
            tmp.write(chunk)
    except BaseException:
        tmp.close()
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
        raise
    finally:
        tmp.close()
    return tmp.name, size


def create_app(transcriber=None) -> FastAPI:
    transcriber = transcriber or Transcriber(config.MODEL_ID)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if config.PRELOAD_MODEL:
            started = time.perf_counter()
            await run_in_threadpool(transcriber.load)
            logger.info("model loaded in %.1f s", time.perf_counter() - started)
        yield

    app = FastAPI(title="Media Transcriber inference", lifespan=lifespan)
    app.state.transcriber = transcriber

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request, exc: RequestValidationError):
        details = "; ".join(
            f"{'.'.join(str(part) for part in error.get('loc', ()))}: "
            f"{error.get('msg', 'invalid value')}"
            for error in exc.errors()
        )
        return JSONResponse(
            status_code=422, content={"detail": details or "invalid request"}
        )

    @app.get("/health")
    async def health():
        return {
            "status": "ok",
            "model": transcriber.model_id,
            "loaded": transcriber.loaded,
            "backend": "mlx",
            "device": getattr(transcriber, "device", "gpu"),
        }

    @app.post("/v1/transcribe")
    async def transcribe(
        file: UploadFile = File(...),
        language: str = Form("auto"),
        transcript_mode: str = Form("verbatim"),
        word_timestamps: bool = Form(True),
    ):
        language = (language or "auto").strip().lower()
        if language not in ALLOWED_LANGUAGES:
            raise HTTPException(
                status_code=422,
                detail=f"unsupported language {language!r} "
                f"(allowed: {', '.join(ALLOWED_LANGUAGES)})",
            )
        transcript_mode = (transcript_mode or "verbatim").strip().lower()
        if transcript_mode not in ALLOWED_MODES:
            raise HTTPException(
                status_code=422,
                detail=f"unsupported transcript_mode {transcript_mode!r} "
                f"(allowed: {', '.join(ALLOWED_MODES)})",
            )

        max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
        path = None
        try:
            path, size = await _save_upload(file, max_bytes)
            if size == 0:
                raise HTTPException(status_code=422, detail="empty file")
            try:
                return await run_in_threadpool(
                    transcriber.transcribe,
                    path,
                    language,
                    transcript_mode,
                    word_timestamps,
                )
            except HTTPException:
                raise
            except Exception as exc:
                logger.exception("transcription failed")
                raise HTTPException(
                    status_code=500, detail=f"transcription failed: {exc}"
                ) from exc
        finally:
            if path is not None:
                try:
                    os.unlink(path)
                except FileNotFoundError:
                    pass

    return app


app = create_app()
