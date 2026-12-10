# Architecture

[← Back to README](../README.md)

```
 ./transcribe.sh / curl / your app          Jellyfin + subtitle plugin
        │  HTTP                                     │  HTTP
        ▼                                           ▼
 ┌───────────────────────────────────────────────────────────┐
 │ Docker: api  (host port 8000)                             │
 │ FastAPI, ffmpeg audio extraction, SQLite job queue,       │
 │ SRT/VTT/TXT rendering, Jellyfin plugin repository         │
 └───────────────────────────────────────────────────────────┘
        │  HTTP  INFERENCE_URL            │  HTTP  TRANSLATION_BASE_URL
        ▼                                 ▼
 ┌───────────────────────────────┐  ┌──────────────────────────────┐
 │ macOS host: inference (8765)  │  │ macOS host: LM Studio        │
 │ FastAPI + mlx-audio,          │  │ OpenAI-compatible LLM        │
 │ Cohere Transcribe 2 on Metal  │  │ (gemma-4-e4b by default)     │
 └───────────────────────────────┘  └──────────────────────────────┘
```

The backend is split in two on purpose. Docker on macOS cannot pass the Metal
GPU through to a container, so the model must run natively on the host to use
MLX acceleration. The Dockerised API owns uploads, the job queue and subtitle
rendering, and calls the native inference service over HTTP
(`host.docker.internal:8765` by default). The model runs exactly once, on the
host GPU, and never inside Docker.

Translation reuses the same job pipeline: after transcription the API sends the
subtitle lines in batches to a local OpenAI-compatible LLM (LM Studio by
default, on the same Mac), and the result is rendered as translation-only or
bilingual subtitles. Translation is optional and failure leaves the original
transcript intact. See [Translation](translation.md).

The Jellyfin plugin is a native subtitle provider that talks to the same API.
Jellyfin installs and updates it from the plugin repository served at
`<API_URL>/jellyfin/manifest.json`; a subtitle search uploads the audio track
and saves the returned SRT next to the video. See [Jellyfin plugin](jellyfin.md)
and [`jellyfin-plugin/README.md`](../jellyfin-plugin/README.md).

## Repository layout

- `transcribe.sh` - one-command CLI: starts the services and saves transcripts.
- `boot.sh` - one command to start the whole stack (Docker engine, inference,
  API, plugin repository) and manage autostart.
- `inference/` - native FastAPI + mlx-audio service (Apple Silicon GPU).
- `api/` - Dockerised FastAPI gateway, job queue and subtitle rendering.
- `.env.example` - documented example settings; copy to `.env` (git-ignored).
- `document/` - these documentation pages.
- `scripts/load_env.sh` - reads `.env` and resolves `API_URL` for the shell scripts.
- `scripts/test_load_env.sh` - tests for `scripts/load_env.sh`.
- `scripts/test_boot.sh` - tests for `boot.sh`.
- `scripts/e2e.sh` - end-to-end upload/poll/download check.
- `scripts/cer.py` - character error rate against a reference transcript.
- `jellyfin-plugin/` - Jellyfin subtitle-provider plugin that calls this API;
  Jellyfin installs and updates it from `<API_URL>/jellyfin/manifest.json`,
  see [`jellyfin-plugin/README.md`](../jellyfin-plugin/README.md).
- `docker-compose.yml`, `Makefile` - local orchestration.
- `media/meeting_korean.mp4` - 12-minute Korean sample (not committed).
- `transcripts/`, `logs/`, `out/`, `data/` - runtime output of the CLI, the
  services and the e2e check (git-ignored).
