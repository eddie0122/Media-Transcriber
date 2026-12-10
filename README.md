# Media Transcriber

Backend-only transcription for **Korean, English, Japanese and Chinese**, built
on **Cohere Transcribe 2** (2B) running on the Apple Silicon GPU through MLX.
The fastest way to use it is one command, `./transcribe.sh`: it starts the
backend, transcribes your files and saves the transcripts. The same backend is
available as an HTTP job API, can translate transcripts with a local LLM, and
also serves a native Jellyfin subtitle plugin; there is no UI.

## Features

### Transcription

- Korean, English, Japanese and Chinese, with a native MLX service on the host
  GPU and a Dockerised API around it.
- `language=auto` detects the spoken language per ~35 s segment, so
  mixed-language videos work; translation from `auto` keeps lines that are
  already in the target language.
- Word timestamps for short subtitle cues, or whole-segment cues with
  `--no-timestamps`; `verbatim` keeps every word, `clean` punctuates the text.

### Outputs

- `txt`, `srt`, `vtt` and `json` transcripts (any combination, or `all`).
- SRT/VTT cues split on word timestamps, at most 42 characters.
- Naming, output directory and duplicate-stem handling are described in the
  [CLI reference](document/cli.md).

### CLI

- One command transcribes one or many files, starts the services when needed
  and leaves them running; `--stop` shuts them down.
- Progress, exit codes and best-effort batching (`2 succeeded, 1 failed`).
- See the [CLI reference](document/cli.md).

### HTTP API

- FastAPI job API: upload media, poll the job, download any transcript format.
- Health reports the inference service and the translation settings.
- See the [HTTP API reference](document/api.md).

### Translation

- Translate transcripts into `ko`, `en`, `ja` or `zh` with a local LLM through
  an OpenAI-compatible endpoint (LM Studio by default).
- Translation-only or bilingual layouts (translation line plus original line).
- If translation fails, the transcript is still saved.
- See [Translation with a local LLM](document/translation.md).

### Jellyfin plugin

- Native subtitle provider for Jellyfin 10.11, installed from the plugin
  repository the API serves at `<API_URL>/jellyfin/manifest.json`.
- In the subtitle search the language you pick is the destination and the
  result picks the source: `AI transcription (L)`, `AI translation (S → L)` or
  `AI auto-detect → L (mixed languages)`.
- The `.srt` is saved next to the video.
- See [Jellyfin plugin](document/jellyfin.md).

### Operations

- `./boot.sh` starts the Docker engine, the inference service, the API and the
  plugin repository, then checks the translation LLM and prints a summary.
- `./boot.sh stop|restart|status`, `--no-build` and `--rebuild-plugin`, and a
  LaunchAgent for autostart at login.
- Manual operation with `make inference`, `make up` and `make down`.
- See [Operations](document/operations.md).

### Configuration

- A `.env` file holds the API address and port, inference and upload settings,
  the plugin repository base URL and the translation settings.
- Variables already set in your shell win over `.env`, which wins over the
  defaults.
- See [Configuration](document/configuration.md).

## Quick start

```bash
cp .env.example .env   # defaults are fine
./boot.sh              # Docker engine, inference, API, plugin repository
./transcribe.sh media/meeting_korean.mp4
./transcribe.sh -l en -t ko movie.mp4   # also writes movie.ko.srt
./boot.sh stop
```

Prerequisites: an Apple Silicon Mac, Docker Desktop or OrbStack, and Python
3.11+. The first run downloads the model (~4.3 GB). See
[Getting started](document/getting-started.md) for the full walkthrough.

## Documentation

| Page | What it covers |
| --- | -------------- |
| [Getting started](document/getting-started.md) | Requirements, setup, `boot.sh`, a first transcription. |
| [CLI reference](document/cli.md) | `transcribe.sh` options, examples, output files, exit codes. |
| [Configuration](document/configuration.md) | Every `.env` key and the precedence rules. |
| [Translation with a local LLM](document/translation.md) | Translation endpoint, models and bilingual output. |
| [HTTP API reference](document/api.md) | Endpoints, fields and transcript variants. |
| [Jellyfin plugin](document/jellyfin.md) | Install the subtitle provider and use it. |
| [Operations](document/operations.md) | `boot.sh`, autostart, logs and running services manually. |
| [Architecture](document/architecture.md) | Component diagram, why inference runs natively, repository layout. |
| [Testing](document/testing.md) | Test suites, smoke test, e2e check and measured results. |
| [Troubleshooting](document/troubleshooting.md) | Common failures, translation issues and limitations. |

## Architecture at a glance

`transcribe.sh`, `curl`, your own app and the Jellyfin plugin all call a
Dockerised FastAPI API that owns uploads, the job queue and subtitle rendering.
The API calls a native inference service on the host (Docker cannot pass the
Metal GPU through) and an optional local LLM for translation.

See [Architecture](document/architecture.md) for the diagram and the
[repository layout](document/architecture.md#repository-layout).
