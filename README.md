# Media Transcriber

Backend-only transcription for **Korean, English, Japanese and Chinese**,
built on **Cohere Transcribe 2** (2B) running on the Apple Silicon GPU through
MLX. The fastest way to use it is one command, `./transcribe.sh`: it starts the
backend, transcribes your files and saves the transcripts. The same backend is
available as an HTTP job API; there is no UI.

## Quick start

Prerequisites: an Apple Silicon Mac, Docker Desktop or
[OrbStack](https://orbstack.dev) running, and Python 3.11+ on the host.

```bash
./transcribe.sh media/meeting_korean.mp4
```

The transcripts land in `./transcripts/meeting_korean.txt` and
`./transcripts/meeting_korean.srt`. The first run downloads the model
(~4.3 GB) and starts the native inference service and the Docker API; both are
left running, so the next run takes seconds instead of minutes.

Real output on a Mac mini M4, with the services stopped (`docker compose` also
prints container lifecycle lines to stderr, not shown here):

```console
$ ./transcribe.sh -l ko media/meeting_korean.mp4
starting inference service (first run downloads ~4.3 GB) ...
  .. ready (4s)
starting the Docker API ...
  waiting for the API . ready (2s)
▶ media/meeting_korean.mp4 (language=ko)
  job 4c893df631e34b0ebe66d6d55306a257 queued
  [0s] processing
  [33s] completed
  ✓ wrote ./transcripts/meeting_korean.txt
  ✓ wrote ./transcripts/meeting_korean.srt
  done in 34s (media 718.9s, 23.76x real time)
services left running — stop them with ./transcribe.sh --stop
```

The first cue of the generated SRT:

```srt
1
00:00:01,600 --> 00:00:03,760
자 의석을 정돈해 주시기 바랍니다.
```

Run `./transcribe.sh --help` for the option summary, or read on for the full
reference. The defaults work without any configuration; to choose the address
and port the API is published on, see [Configuration (.env)](#configuration-env).

## Configuration (.env)

Settings live in a `.env` file in the repository root. Create it from the
example:

```bash
cp .env.example .env
```

`API_BASE_URL` (scheme and host) and `API_PORT` (port) make up the URL that
`transcribe.sh` and `scripts/e2e.sh` call. `API_PORT` is also the host port
Docker publishes; the API container itself always listens on 8000.

| Key | Default | Meaning |
| --- | ------- | ------- |
| `API_BASE_URL` | `http://localhost` | Scheme and host clients use (no port, no trailing slash). |
| `API_PORT` | `8000` | Host port the API is published on; also the port clients call. |
| `API_URL` | - | Full API URL; wins over `API_BASE_URL` and `API_PORT`. |
| `INFERENCE_URL` | `http://localhost:8765` | Native inference service, used by `transcribe.sh` and `scripts/e2e.sh`. |
| `MAX_UPLOAD_MB` | `2048` | Maximum upload size in MiB, passed to the API container. |
| `PLUGIN_REPO_BASE_URL` | - | Optional absolute base for Jellyfin plugin download links (default: the address Jellyfin used). |
| `TRANSLATION_BASE_URL` | `http://host.docker.internal:1234/v1` | OpenAI-compatible endpoint of the translation LLM, as seen from inside Docker (LM Studio by default). |
| `TRANSLATION_MODEL` | `gemma-4-e4b` | Model name to request; empty disables translation. |
| `TRANSLATION_API_KEY` | - | Optional bearer token for the translation endpoint. |
| `TRANSLATION_BATCH_SIZE` | `25` | Subtitle lines sent per LLM request. |
| `TRANSLATION_TIMEOUT_S` | `300` | Timeout for one LLM request, in seconds. |

Precedence: variables already set in your shell win over `.env`, which wins
over the defaults (`http://localhost:8000`). After changing `API_PORT`, the
next `./transcribe.sh` (or `make up`) recreates the container on the new port.

With the example values (`API_BASE_URL=http://192.168.0.119` and
`API_PORT=3562`), other machines on the LAN such as a Jellyfin server reach the
API at `http://192.168.0.119:3562`.

## Using transcribe.sh

```bash
./transcribe.sh [options] <file> [<file> ...]
```

`transcribe.sh` must stay in the repository root; it finds the other files from
its own location, so you can call it from any directory. Relative paths (input
files and `--output`) are resolved against the current directory.

### Options

| Option              | Values                                   | Default        | Meaning |
| ------------------- | ---------------------------------------- | -------------- | ------- |
| `-l`, `--language`  | `ko`, `en`, `ja`, `zh`, `auto`           | `auto`         | Source language; `auto` detects it per file |
| `-f`, `--format`    | comma list of `txt`, `srt`, `vtt`, `json`, or `all` | `txt,srt` | Transcript files to save (`all` = all four) |
| `-o`, `--output`    | directory                                | `./transcripts` | Where to write the transcripts |
| `-m`, `--mode`      | `verbatim`, `clean`                      | `verbatim`     | Keep every word, or punctuate and clean up the text |
| `--no-timestamps`   | -                                        | off            | Skip word timestamps; SRT/VTT fall back to ~35 s segments |
| `-p`, `--print`     | -                                        | off            | Also print the plain text transcript to stdout |
| `-t`, `--translate` | `ko`, `en`, `ja`, `zh`                   | off            | Also save the transcript translated into that language |
| `--bilingual`       | -                                        | off            | With `--translate`: put the translation and the original line in one cue |
| `--no-start`        | -                                        | off            | Fail instead of starting services that are down |
| `--stop`            | -                                        | -              | Stop the inference service and the Docker API, then exit |
| `-h`, `--help`      | -                                        | -              | Show the help text and exit |

### Examples

```bash
# default: txt + srt in ./transcripts, language detected
./transcribe.sh media/meeting_korean.mp4

# fixed language
./transcribe.sh -l ko media/meeting_korean.mp4

# several files, all four formats, into out/ (they are processed one by one)
./transcribe.sh -f all -o out a.mp4 b.m4a c.wav

# cleaned-up text only
./transcribe.sh -m clean -f txt talk.m4a

# no word timestamps: SRT/VTT cues follow the model's ~35 s segments
./transcribe.sh --no-timestamps -f srt long.mp4

# print the transcript on stdout as well
./transcribe.sh -p -f txt interview.m4a

# also save a Korean translation of an English recording
./transcribe.sh -l en -t ko movie.mp4

# same, but every cue shows the Korean translation and the English line
./transcribe.sh -l en -t ko --bilingual -f srt,vtt movie.mp4
```

`--print` writes the transcript to stdout, but progress lines are written to
stdout too, so `-p` is for reading along, not for clean piping. The saved
`.txt` file is the right input for other tools. With `--translate`, `--print`
prints the translated text instead of the original.

### Output files

| Format | Contents |
| ------ | -------- |
| `txt`  | The plain transcript in a single paragraph, without timestamps. |
| `srt`  | SubRip subtitles: cues of at most 42 characters, split on word timestamps. |
| `vtt`  | WebVTT subtitles with the same cues as the SRT. |
| `json` | The full result: text, language, duration, segments with word timestamps, warnings, model and processing time. |

With `--no-timestamps`, the JSON `words` arrays are empty and SRT/VTT use whole
segments instead of word-sized cues. A `warnings` entry is added only when word
timestamps were requested but the model could not provide them; the job still
completes, with segment-level cues.

A JSON transcript looks like this (truncated):

```json
{
  "text": "자 의석을 정돈해 주시기 바랍니다. …",
  "language": "ko",
  "duration": 718.936,
  "segments": [
    {
      "start": 0.0,
      "end": 34.6,
      "text": "자 의석을 정돈해 주시기 바랍니다. …",
      "words": [{"word": "자", "start": 1.6, "end": 2.0}]
    }
  ],
  "warnings": [],
  "model": "mlx-community/cohere-transcribe-2.0-bf16",
  "processing_seconds": 29.222
}
```

Naming rules:

- Each file is written to `<output>/<stem>.<ext>`, e.g.
  `media/talk.mp4` becomes `./transcripts/talk.txt`.
- The output directory is created if it does not exist.
- Two inputs with the same stem in one run get a numeric suffix: `talk.txt`,
  `talk-2.txt`, `talk-3.txt`.
- With `--translate ko`, the translated files are `talk.ko.srt`, `talk.ko.vtt`
  and `talk.ko.txt`; the `json` transcript is not duplicated.

Every file becomes one API job. Files are processed sequentially, and a
failure does not stop the remaining files: the run prints `2 succeeded, 1
failed` and exits with status 1. Jobs whose transcripts were saved are deleted
from the API afterwards, so finished jobs do not pile up in `./data`; a failed
job is kept for inspection.

### Translation

`-t`, `--translate` asks the API to translate the transcript into `ko`, `en`,
`ja` or `zh` after transcription. The translation runs on a local LLM behind an
OpenAI-compatible chat completions endpoint, LM Studio by default. Start LM
Studio's server, load the model named by `TRANSLATION_MODEL` in `.env`
(`gemma-4-e4b` in `.env.example`) and make sure the API container can reach it;
the defaults expect it on the host at `http://host.docker.internal:1234/v1`.
An empty `TRANSLATION_MODEL` disables translation, and `-t` then fails the
upload with `translation is not configured (set TRANSLATION_MODEL)`.

```bash
./transcribe.sh -l en -t ko movie.mp4      # movie.txt, movie.srt, movie.ko.txt, movie.ko.srt
./transcribe.sh -l en -t ko --bilingual movie.mp4   # movie.ko.srt with both lines
```

The translated files sit next to the originals and use the same names plus the
target language: `<stem>.ko.srt`, `<stem>.ko.vtt`, `<stem>.ko.txt`. Without
`--bilingual` each cue is just the translation. With `--bilingual` the cue
shows the translated line first and the original line below it, so one subtitle
can serve both audiences.

Translation is best effort: if the LLM is unreachable or a line cannot be
translated, the job still completes, the original transcripts are saved and the
run prints `  ! no translation: …`; the exit status stays 0. Only translated
files that the job reports as existing but that cannot be downloaded count as a
failure. The `json` transcript contains the whole result, including the
`translation` object and `translation_error`, and is unaffected by
`--bilingual`.

### Services

`transcribe.sh` starts what it needs and leaves it running:

- The native inference service, detached through `inference/run.sh`, with its
  output in `logs/inference.log` and its PID in `logs/inference.pid`.
- The Docker API through `docker compose up -d api`. Docker Desktop or
  OrbStack must already be running; the script only starts the container.

Output that appears after a fresh start (`starting ... ready (Ns)`) is the
startup wait. When the script had to start something it ends with
`services left running — stop them with ./transcribe.sh --stop`.

- `./transcribe.sh --stop` runs `docker compose down` and stops the inference
  service (from the PID file, or by finding its uvicorn process on the
  inference port). It is safe to run when nothing is up.
- `./transcribe.sh --no-start` never starts anything: if a service is down the
  script exits 1 with a hint.
- The script waits for the inference model to finish loading, printing dots
  and an elapsed time in brackets.

One inference service at a time: a 16 GB machine should not hold two copies of
the model.

### Environment variables

| Variable             | Default                  | Meaning |
| -------------------- | ------------------------ | ------- |
| `API_URL`            | `http://localhost:8000`  | API base URL. |
| `INFERENCE_URL`      | `http://localhost:8765`  | Inference service base URL; `--stop` also uses its port to find the process. |
| `TRANSCRIBE_TIMEOUT` | `3600`                   | Seconds to wait for one file before giving up. |
| `START_TIMEOUT`      | `900` (inference), `180` (API) | One value that overrides both service start timeouts. |

### Exit codes

| Code | Meaning |
| ---- | ------- |
| `0`  | Every file was transcribed (also `--help` and `--stop`). |
| `1`  | A file failed, a service was unreachable or could not start, or an input file does not exist. |
| `2`  | Usage error: unknown option, invalid language/mode/format, invalid translation language, or no input files. |
| `130` | Interrupted with Ctrl-C. The job keeps running in the API and stays available for download. |

## Architecture

```
 transcribe.sh / curl / your app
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

## Running the services manually

`./transcribe.sh` covers the normal case. To run the two services yourself,
use two terminals:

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

Stop the inference service with `Ctrl-C` in its terminal, and the API with
`make down`; `./transcribe.sh --stop` stops both at once.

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
- `translate_to`: `ko`, `en`, `ja`, `zh` or empty (default); translate the
  transcript after transcription. An invalid value returns `422`, and `503`
  means the API has no translation model configured (`TRANSLATION_MODEL`).

The job JSON includes `translate_to`, and `/health` reports
`translation: {configured, model, base_url}`.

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

Add `variant=original` (default), `variant=translation` or `variant=bilingual`
to download a translation or the bilingual layout; `format=json` ignores
`variant` and returns the whole result, including `translation` and
`translation_error`. Asking for a translation of a job that has none returns
`409`; a failed translation does not fail the job. See
[`api/README.md`](api/README.md) for the details.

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

## Testing

```bash
make test      # inference and API pytest suites (creates the venvs if missing)
```

Currently 15 passed and 1 skipped in `inference/`, 46 passed in `api/`. No model
is needed.

The real-model smoke test runs the first 60 s of the sample through the actual
MLX model:

```bash
cd inference
RUN_MODEL_TESTS=1 .venv/bin/python -m pytest -q tests/test_model_smoke.py
```

The end-to-end check needs both services: run `./transcribe.sh` once (it leaves
them running) or start them by hand with `make inference` + `make up`. It
writes `out/meeting_korean.{json,txt,srt,vtt}`:

```bash
make e2e       # scripts/e2e.sh media/meeting_korean.mp4 ko
```

Character error rate against the video's embedded subtitle track:

```bash
ffmpeg -v error -i media/meeting_korean.mp4 -map 0:s:0 -f srt - > out/reference.srt
python3 scripts/cer.py out/reference.srt out/meeting_korean.txt
```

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

## Troubleshooting

- **`error: Docker is not running — start OrbStack or Docker Desktop`**: start
  Docker Desktop or OrbStack and rerun. `transcribe.sh` starts the API
  container, but not the Docker engine itself.
- **`error: the inference service exited while starting`** or **`did not finish
  loading within 900s`**: the script prints the last 20 lines of
  `logs/inference.log`; the full log is there. If the virtualenv looks broken,
  delete `inference/.venv` and rerun - it is rebuilt on demand.
- **The first run seems to hang**: the model (~4.3 GB) is downloading. The
  startup line prints dots and elapsed time in brackets; raise `START_TIMEOUT`
  on a slow connection.
- **Port 8000 or 8765 already in use**: startup fails for that service. The
  API's host port is `API_PORT` in `.env` (default 8000); the inference port
  comes from `INFERENCE_PORT`. Find the process with
  `lsof -nP -iTCP:8000 -sTCP:LISTEN` (or `8765`) and stop it, or change
  `API_PORT`. Both `transcribe.sh` and the API container need a matching
  `INFERENCE_URL` (compose passes its value through).
- **`✗ job <id> failed: ...`**: the API reported a transcription error; the
  job and its error stay available at `GET /v1/transcriptions/<id>`. Check the
  API logs with `make logs`.
- **Ctrl-C during a job**: prints `interrupted — job <id> keeps running in the
  API`. The services stay up, so the finished result can still be downloaded;
  `./transcribe.sh --stop` shuts the services down.

## Limitations

- No speaker diarization: the transcript is one stream of text.
- No streaming: upload a complete file and poll the job.
- `language=auto` does not report the detected language (`language` is `null`).
- One job is processed at a time, in submission order.
- The inference service is HTTP without authentication; keep it bound to
  `127.0.0.1` unless you intentionally expose it to the LAN.
- Publishing the API on the LAN exposes it without authentication to every
  device on that network.
- Word timestamps are model-dependent; if the model cannot align words the job
  completes with a warning and segment-level cues only.

## Repository layout

- `transcribe.sh` - one-command CLI: starts the services and saves transcripts.
- `inference/` - native FastAPI + mlx-audio service (Apple Silicon GPU).
- `api/` - Dockerised FastAPI gateway, job queue and subtitle rendering.
- `.env.example` - documented example settings; copy to `.env` (git-ignored).
- `scripts/load_env.sh` - reads `.env` and resolves `API_URL` for the shell scripts.
- `scripts/test_load_env.sh` - tests for `scripts/load_env.sh`.
- `scripts/e2e.sh` - end-to-end upload/poll/download check.
- `scripts/cer.py` - character error rate against a reference transcript.
- `jellyfin-plugin/` - Jellyfin subtitle-provider plugin that calls this API;
  Jellyfin installs and updates it from `<API_URL>/jellyfin/manifest.json`,
  see `jellyfin-plugin/README.md`.
- `docker-compose.yml`, `Makefile` - local orchestration.
- `media/meeting_korean.mp4` - 12-minute Korean sample (not committed).
- `transcripts/`, `logs/`, `out/`, `data/` - runtime output of the CLI, the
  services and the e2e check (git-ignored).
