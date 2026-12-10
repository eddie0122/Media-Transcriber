# API gateway (Docker)

Dockerised FastAPI service that fronts the native MLX inference service. It
accepts uploads, extracts audio with `ffmpeg`, queues jobs in SQLite, calls
`INFERENCE_URL` synchronously from a background worker and renders JSON, TXT,
SRT and WebVTT transcripts.

See the [root README](../README.md) for the full architecture and quick start.
The easiest way to use the system is `./transcribe.sh` there, which starts this
container and the inference service for you.

## Run

```bash
# from the repository root, with the inference service running
make up      # docker compose up -d --build api
make logs
make down
```

The container listens on `http://localhost:8000` and reaches the host inference
service through `host.docker.internal:8765`.

## Endpoints

| Method   | Path                                        | Description                          |
| -------- | ------------------------------------------- | ------------------------------------ |
| `GET`    | `/health`                                   | API + inference health; `degraded` when inference is unreachable |
| `GET`    | `/jellyfin/manifest.json`                   | Jellyfin plugin repository manifest  |
| `GET`    | `/jellyfin/{file}.zip`                      | Plugin package download              |
| `POST`   | `/v1/transcriptions`                        | Upload media, returns `202` and a job |
| `GET`    | `/v1/transcriptions?limit=&offset=`         | List jobs, newest first              |
| `GET`    | `/v1/transcriptions/{id}`                   | One job, with result when completed  |
| `GET`    | `/v1/transcriptions/{id}/transcript?format=` | `json`, `txt`, `srt` or `vtt`        |
| `DELETE` | `/v1/transcriptions/{id}`                   | Delete a finished job (`204`)        |

Upload fields: `file` (required), `language` (`ko`/`en`/`ja`/`zh`/`auto`),
`transcript_mode` (`verbatim`/`clean`), `word_timestamps` (default `true`).

```bash
curl -s -X POST localhost:8000/v1/transcriptions \
  -F "file=@media/meeting_korean.mp4" -F "language=ko" -F "word_timestamps=true"
curl -s localhost:8000/v1/transcriptions/<job_id>
curl -s "localhost:8000/v1/transcriptions/<job_id>/transcript?format=srt" -o out.srt
```

## Configuration

| Variable             | Default                            | Meaning                              |
| -------------------- | ---------------------------------- | ------------------------------------ |
| `INFERENCE_URL`      | `http://host.docker.internal:8765` | Native inference service base URL    |
| `DATA_DIR`           | `/data`                            | SQLite database and job files        |
| `MAX_UPLOAD_MB`      | `2048`                             | Maximum upload size in MiB           |
| `INFERENCE_TIMEOUT_S` | `7200`                            | Timeout for one inference request    |
| `FFMPEG_TIMEOUT_S`   | `1800`                             | Timeout for ffprobe/ffmpeg           |
| `KEEP_MEDIA`         | `false`                            | Keep source audio and WAV after job  |
| `PLUGIN_REPO_DIR`    | -                                  | Directory with the plugin `manifest.json` and zips; unset disables the two `/jellyfin` routes |
| `PLUGIN_REPO_BASE_URL` | -                                | Absolute base for plugin download links; default is the address Jellyfin used |

`docker-compose.yml` at the repository root mounts `./data` into `/data`, passes
`INFERENCE_URL` and `MAX_UPLOAD_MB` through, and mounts `./jellyfin-plugin/dist`
read-only at `/plugin-repo` (the plugin repository lives in `/plugin-repo/repo`).

## Tests

```bash
cd api
.venv/bin/python -m pytest -q     # or: make test from the repository root
```

The tests use a fake inference client and temporary data directories; `ffmpeg`
must be installed on the host for the media tests.
