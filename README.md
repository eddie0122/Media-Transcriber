# Media Transcriber

Backend-only transcription service for **Korean, English, Japanese and Chinese**
built on **Cohere Transcribe 2** (2B). It accepts audio or video uploads,
runs the model on the Apple Silicon GPU through MLX, and returns transcripts as
JSON, plain text, SRT or WebVTT.

There is no UI: upload with `curl`, your own client or the job API.

## Architecture

```
 client (curl, app)
        │  HTTP
        ▼
 ┌─────────────────────────────────────────┐
 │ Docker: api  (host port 8000)           │
 │ FastAPI, ffmpeg audio extraction,       │
 │ SQLite job queue, SRT/VTT/TXT rendering │
 └─────────────────────────────────────────┘
        │  HTTP  INFERENCE_URL
        ▼
 ┌─────────────────────────────────────────┐
 │ macOS host: inference  (port 8765)      │
 │ FastAPI + mlx-audio,                    │
 │ Cohere Transcribe 2 on the Metal GPU    │
 └─────────────────────────────────────────┘
```

The backend is split in two on purpose. Docker on macOS cannot pass the Metal
GPU through to a container, so the model must run natively on the host to use
MLX acceleration. The Dockerised API owns uploads, the job queue and subtitle
rendering, and calls the native inference service over HTTP
(`host.docker.internal:8765` by default). The model runs exactly once, on the
host GPU, and never inside Docker.

## Requirements

- Apple Silicon Mac (M1 or newer; measured on a Mac mini M4 with 16 GB RAM)
- macOS with Metal support
- Docker Desktop or [OrbStack](https://orbstack.dev) (`docker compose`)
- Python 3.11+ (3.12 recommended; the Docker image uses 3.12)
- `ffmpeg` on the host is optional - only the tests and helper scripts need it.
  The API container installs its own ffmpeg.

The first start of the inference service downloads the model (~4.3 GB) from
Hugging Face.

## Quick start

### Easiest: transcribe.sh

One command transcribes a file and saves the transcripts to `./transcripts`.
It starts the native inference service and the Docker API when they are down
(the first inference start downloads the ~4.3 GB model), and leaves them
running so the next run is fast:

```bash
./transcribe.sh media/meeting_korean.mp4
./transcribe.sh -l ko -f all -o out meeting.mp4 interview.m4a
./transcribe.sh -p meeting.mp4      # also print the plain text transcript
./transcribe.sh --stop              # stop the inference service and the Docker API
```

Run `./transcribe.sh --help` for all options (`--language`, `--format`,
`--output`, `--mode`, `--no-timestamps`, `--print`, `--no-start`).

The manual way, if you prefer two terminals:

Terminal 1 - native inference service (creates `inference/.venv` on first run):

```bash
make inference
```

Wait until `curl -s localhost:8765/health` reports `"loaded": true`.

Terminal 2 - Dockerised API:

```bash
make up          # docker compose up -d --build api
make logs        # follow the API logs
```

Run the end-to-end check on the Korean sample (12-minute meeting):

```bash
make e2e         # scripts/e2e.sh media/meeting_korean.mp4 ko
```

Other entry points:

```bash
make test        # inference + api pytest suites (creates venvs if missing)
make down        # stop the API container
```

Stop the inference service with `Ctrl-C` in its terminal. Run one inference
service at a time: a 16 GB machine should not hold two copies of the model.

## API

The API listens on `http://localhost:8000`.

### Health

```bash
curl -s localhost:8000/health
```

```json
{"status":"ok","inference":{"status":"ok","model":"mlx-community/cohere-transcribe-2.0-bf16","loaded":true,"backend":"mlx","device":"gpu"}}
```

`status` is `degraded` (still HTTP 200) when the inference service cannot be
reached.

### Create a transcription

`POST /v1/transcriptions` with `multipart/form-data` returns `202 Accepted` and
a queued job:

```bash
curl -s -X POST localhost:8000/v1/transcriptions \
  -F "file=@media/meeting_korean.mp4" \
  -F "language=ko" \
  -F "transcript_mode=verbatim" \
  -F "word_timestamps=true"
```

Fields:

- `file` (required): audio or video; the API extracts the first audio stream.
- `language`: `ko`, `en`, `ja`, `zh` or `auto` (default `auto`).
- `transcript_mode`: `verbatim` or `clean` (default `verbatim`).
- `word_timestamps`: `true`/`false` (default `true`); needed for short SRT cues.

### List jobs

```bash
curl -s "localhost:8000/v1/transcriptions?limit=20&offset=0"
```

### Get one job

```bash
curl -s localhost:8000/v1/transcriptions/<job_id>
```

The response includes `status` (`queued`, `processing`, `completed`, `failed`)
and, once completed, the full `result`.

### Download a transcript

```bash
curl -s "localhost:8000/v1/transcriptions/<job_id>/transcript?format=json"
curl -s "localhost:8000/v1/transcriptions/<job_id>/transcript?format=txt"  -o transcript.txt
curl -s "localhost:8000/v1/transcriptions/<job_id>/transcript?format=srt"  -o transcript.srt
curl -s "localhost:8000/v1/transcriptions/<job_id>/transcript?format=vtt"  -o transcript.vtt
```

`format` is one of `json`, `txt`, `srt`, `vtt` (default `json`). Asking for a
transcript before the job completes returns `409`.

### Delete a job

```bash
curl -i -X DELETE localhost:8000/v1/transcriptions/<job_id>
```

Returns `204 No Content` and removes the stored media and result. Deleting a
job that is still `processing` returns `409`.

### Inference service directly

The native service also has its own API on `http://localhost:8765`. See
[`inference/README.md`](inference/README.md) for `GET /health` and
`POST /v1/transcribe` (multipart upload, synchronous response).

## Configuration

API (Docker service, see [`api/README.md`](api/README.md)):

| Variable            | Default                              | Meaning                                    |
| ------------------- | ------------------------------------ | ------------------------------------------ |
| `INFERENCE_URL`     | `http://host.docker.internal:8765`   | Native inference service base URL          |
| `DATA_DIR`          | `/data`                              | SQLite database and job files              |
| `MAX_UPLOAD_MB`     | `2048`                               | Maximum upload size in MiB                 |
| `INFERENCE_TIMEOUT_S` | `7200`                             | Timeout for one inference request          |
| `FFMPEG_TIMEOUT_S`  | `1800`                               | Timeout for ffprobe/ffmpeg                 |
| `KEEP_MEDIA`        | `false`                              | Keep source audio and WAV after a job      |

`docker-compose.yml` maps the host `./data` directory to `/data` and passes
`INFERENCE_URL` and `MAX_UPLOAD_MB` from the environment.

Inference service (native, see [`inference/README.md`](inference/README.md)):

| Variable         | Default                                    | Meaning                                        |
| ---------------- | ------------------------------------------ | ---------------------------------------------- |
| `MODEL_ID`       | `mlx-community/cohere-transcribe-2.0-bf16` | Hugging Face model                             |
| `MAX_UPLOAD_MB`  | `2048`                                     | Maximum upload size in MiB                     |
| `PRELOAD_MODEL`  | `1`                                        | `0` loads the model lazily on the first request |
| `INFERENCE_HOST` | `127.0.0.1`                                | Bind host (used by `run.sh`)                   |
| `INFERENCE_PORT` | `8765`                                     | Bind port (used by `run.sh`)                   |

## Measured results

Measured on a Mac mini M4 (16 GB) with OrbStack, the native MLX `bf16` model and
the Docker API, on `media/meeting_korean.mp4` (Korean meeting, 718.9 s):

| Run                        | Language | Inference processing | Wall time | Real-time factor |
| -------------------------- | -------- | -------------------- | --------- | ---------------- |
| `make e2e` (first run)     | `ko`     | 31.0 s               | 34 s      | 23.18x           |
| `make e2e` (repeat)        | `ko`     | 51.1 s               | 53 s      | 14.08x           |
| `scripts/e2e.sh ... auto`  | `auto`   | 51.4 s               | 54 s      | 13.98x           |

Real-time factor is media duration / inference processing time, so higher is
faster. Timings vary with system load; the first run was the fastest observed.
The `auto` run also returned Korean text; the API reports `language: null` for
auto jobs.

Character error rate against the video's embedded (machine-generated, noisy)
Korean subtitle track, computed with `scripts/cer.py`:

- explicit `ko`: **8.33%** (reference 3254 chars, hypothesis 3212 chars)
- `auto`: **8.21%** (same reference)

The reference subtitles themselves contain errors, so treat CER as indicative
only. The generated SRT has 172 cues, at most 42 characters per cue, with
non-overlapping, increasing timestamps. First 10 cues of the `ko` run:

```srt
1
00:00:01,600 --> 00:00:03,760
자 의석을 정돈해 주시기 바랍니다.

2
00:00:04,720 --> 00:00:05,440
서원됐죠?

3
00:00:08,560 --> 00:00:14,320
서원이 되었으므로 제 사백일회 국회 임시회 제 일차 기획재정위원회를

4
00:00:14,480 --> 00:00:15,280
개회하겠습니다.

5
00:00:19,840 --> 00:00:22,240
보고 사항은 회의록에 게재토록 하겠습니다.

6
00:00:22,240 --> 00:00:26,400
오늘 소위원회에서 의결한 법률안을 심사하여 의결하도록 하겠습니다.

7
00:00:27,360 --> 00:00:33,200
참고로 추경호 부총리겸 기획재정부 장관은 정부 대외경제장관회의

8
00:00:33,200 --> 00:00:34,240
주재를 사유로

9
00:00:34,760 --> 00:00:40,600
최상대 이차관은 조달정책 심의 주제를 사유로 각각 오늘 회의에

10
00:00:40,760 --> 00:00:46,680
참석 출석이 어렵다는 요청이 있어서 위원장이 간사와 협의하여 양해하였다는
```

## Limitations

- No speaker diarization: the transcript is one stream of text.
- No streaming: upload a complete file and poll the job.
- `language=auto` does not report the detected language (`language` is `null`).
- One job is processed at a time, in submission order.
- The inference service is HTTP without authentication; keep it bound to
  `127.0.0.1` unless you intentionally expose it to the LAN.
- Word timestamps are model-dependent; if the model cannot align words the job
  completes with a warning and segment-level cues only.

## Repository layout

- `inference/` - native FastAPI + mlx-audio service (Apple Silicon GPU).
- `api/` - Dockerised FastAPI gateway, job queue and subtitle rendering.
- `scripts/e2e.sh` - end-to-end upload/poll/download check.
- `scripts/cer.py` - character error rate against a reference transcript.
- `docker-compose.yml`, `Makefile` - local orchestration.
- `media/meeting_korean.mp4` - 12-minute Korean sample (not committed).
