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
| `GET`    | `/health`                                   | API + inference + translation health; `degraded` when inference is unreachable |
| `GET`    | `/jellyfin/manifest.json`                   | Jellyfin plugin repository manifest  |
| `GET`    | `/jellyfin/{file}.zip`                      | Plugin package download              |
| `POST`   | `/v1/transcriptions`                        | Upload media, returns `202` and a job |
| `GET`    | `/v1/transcriptions?limit=&offset=`         | List jobs, newest first              |
| `GET`    | `/v1/transcriptions/{id}`                   | One job, with result when completed  |
| `GET`    | `/v1/transcriptions/{id}/transcript?format=&variant=` | `json`, `txt`, `srt` or `vtt`; `original`, `translation` or `bilingual` |
| `DELETE` | `/v1/transcriptions/{id}`                   | Delete a finished job (`204`)        |

Upload fields: `file` (required), `language` (`ko`/`en`/`ja`/`zh`/`auto`),
`transcript_mode` (`verbatim`/`clean`), `word_timestamps` (default `true`),
`translate_to` (`ko`/`en`/`ja`/`zh`, default empty, meaning no translation).

`translate_to` returns `422` for an unknown language and `503`
`translation is not configured (set TRANSLATION_MODEL)` when no translation
model is configured. The job object then reports the requested target as
`translate_to`.

```bash
curl -s -X POST localhost:8000/v1/transcriptions \
  -F "file=@media/meeting_korean.mp4" -F "language=ko" -F "word_timestamps=true"
curl -s -X POST localhost:8000/v1/transcriptions \
  -F "file=@media/meeting_korean.mp4" -F "language=ko" -F "translate_to=en"
curl -s localhost:8000/v1/transcriptions/<job_id>
curl -s "localhost:8000/v1/transcriptions/<job_id>/transcript?format=srt" -o out.srt
curl -s "localhost:8000/v1/transcriptions/<job_id>/transcript?format=srt&variant=bilingual" -o out.bilingual.srt
```

### Transcript variants

`variant` selects which text the `txt`/`srt`/`vtt` renderers use:
`original` (default, the transcript as before), `translation` or `bilingual`
(translated line followed by the original, sharing the original timings).
Unknown values return `422`. `format=json` always returns the whole stored
result and ignores `variant`.

Asking for `translation`/`bilingual` on a job that has no translation returns
`409` with a JSON `detail`: either `no translation was requested for this job`
or the stored `translation_error`. Download filenames gain the target language,
for example `meeting.en.srt`.

When a translation is requested the job result also contains:
`translation` (`language`, `source_language`, `model`, `cues`, `text`,
`processing_seconds`, `warnings`) and, if translating failed,
`translation_error` plus a warning. A translation failure never fails the job.

## Configuration

| Variable             | Default                            | Meaning                              |
| -------------------- | ---------------------------------- | ------------------------------------ |
| `INFERENCE_URL`      | `http://host.docker.internal:8765` | Native inference service base URL    |
| `DATA_DIR`           | `/data`                            | SQLite database and job files        |
| `MAX_UPLOAD_MB`      | `2048`                             | Maximum upload size in MiB           |
| `INFERENCE_TIMEOUT_S` | `7200`                            | Timeout for one inference request    |
| `FFMPEG_TIMEOUT_S`   | `1800`                             | Timeout for ffprobe/ffmpeg           |
| `KEEP_MEDIA`         | `false`                            | Keep source audio and WAV after job  |
| `TRANSLATION_BASE_URL` | `http://host.docker.internal:1234/v1` | OpenAI-compatible chat completions base URL |
| `TRANSLATION_MODEL`  | -                                  | Model name for subtitle translation; unset disables translation |
| `TRANSLATION_API_KEY` | -                                 | Optional bearer token for the translation API |
| `TRANSLATION_BATCH_SIZE` | `25`                          | Subtitle lines per translation request |
| `TRANSLATION_TIMEOUT_S` | `300`                          | Timeout for one translation request  |
| `PLUGIN_REPO_DIR`    | -                                  | Directory with the plugin `manifest.json` and zips; unset disables the two `/jellyfin` routes |
| `PLUGIN_REPO_BASE_URL` | -                                | Absolute base for plugin download links; default is the address Jellyfin used |

`/health` reports the translation configuration without contacting it:

```json
"translation": {"configured": true, "model": "...", "base_url": "..."}
```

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
