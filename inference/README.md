# Inference service (native MLX)

Small FastAPI service that runs **Cohere Transcribe 2** (2B) through
[mlx-audio](https://github.com/Blaizzy/mlx-audio) on the Apple Silicon GPU.
It transcribes Korean, English, Japanese and Chinese audio and returns text
with segment and word timestamps.

This service is one half of the backend; the Dockerised API and the end-to-end
quick start are described in the [root README](../README.md). The easiest way
to use the whole system is `./transcribe.sh` there, which starts this service
and the Docker API for you.

## Why it runs natively (not in Docker)

Docker on macOS cannot pass the Metal GPU through to containers, so the model
must run on the macOS host to use MLX. The Docker container of the rest of the
backend calls this service over HTTP; this service lives outside Docker.

## Requirements

- macOS on Apple Silicon, MLX-capable
- Python 3.12 (the script uses `/opt/miniconda3/bin/python3` if present,
  otherwise `python3`; override with `PYTHON=/path/to/python3`)
- `ffmpeg` on the `PATH` is not required for the service itself, because
  `mlx-audio` decodes the uploaded audio.

The first run downloads the model (~4.3 GB) from Hugging Face and loads it.

## Run

```bash
./run.sh
# or, from the repository root:
make inference
```

The script creates `.venv` if it is missing, installs `requirements.txt` and
starts uvicorn. It works from any current directory. Wait for
`curl -s localhost:8765/health` to report `"loaded": true` before sending work.

The Docker API from the root `docker-compose.yml` calls this service at
`http://host.docker.internal:8765`; `scripts/e2e.sh` (or `make e2e`) exercises
the whole path.

Environment variables:

| Variable         | Default                                    | Meaning                                        |
| ---------------- | ------------------------------------------ | ---------------------------------------------- |
| `MODEL_ID`       | `mlx-community/cohere-transcribe-2.0-bf16` | Hugging Face model (e.g. the `-8bit` variant)  |
| `MAX_UPLOAD_MB`  | `2048`                                     | Maximum upload size in MiB                     |
| `PRELOAD_MODEL`  | `1`                                        | `0` loads the model lazily on the first request |
| `INFERENCE_HOST` | `127.0.0.1`                                | Bind host (used by `run.sh`)                   |
| `INFERENCE_PORT` | `8765`                                     | Bind port (used by `run.sh`)                   |

## API

### `GET /health`

```json
{"status": "ok", "model": "mlx-community/cohere-transcribe-2.0-bf16",
 "loaded": true, "backend": "mlx", "device": "gpu"}
```

### `POST /v1/transcribe`

`multipart/form-data`:

- `file` (required): audio file; 16 kHz mono 16-bit PCM WAV is recommended.
- `language`: `ko`, `en`, `ja`, `zh` or `auto` (default `auto`).
- `transcript_mode`: `verbatim` or `clean` (default `verbatim`).
- `word_timestamps`: `true`/`false`/`1`/`0` (default `true`).

Response:

```json
{
  "text": "full transcript",
  "language": "ko",
  "duration": 718.94,
  "segments": [
    {"start": 0.0, "end": 34.2, "text": "segment text",
     "words": [{"word": "성원이", "start": 8.68, "end": 9.1}]}
  ],
  "warnings": [],
  "model": "mlx-community/cohere-transcribe-2.0-bf16",
  "processing_seconds": 31.4
}
```

`language` is `null` when `auto` was requested and `words` is `[]` when word
timestamps are disabled or unavailable (the reason is then listed in
`warnings`). Errors use `{"detail": "..."}` with status 413 (too large),
422 (invalid input) or 500 (transcription failure).

## Tests

```bash
.venv/bin/python -m pytest -q                       # fast tests, no model needed
RUN_MODEL_TESTS=1 .venv/bin/python -m pytest -q tests/test_model_smoke.py
# or both suites from the repository root:
make test
```

The opt-in smoke test extracts the first 60 s of `../media/meeting_korean.mp4`
with ffmpeg and runs the real model.
