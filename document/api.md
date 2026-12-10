# HTTP API reference

[← Back to README](../README.md)

The API listens on `http://localhost:8000` by default. The examples below use
`$API_URL`, so that they also work with the `.env` setup (for example
`API_BASE_URL=http://192.168.0.119` and `API_PORT=3562`, giving
`http://192.168.0.119:3562`). The API has no authentication; keep it on a
trusted network.

| Method | Path | Description |
| ------ | ---- | ----------- |
| `GET` | `/health` | API, inference and translation health |
| `GET` | `/jellyfin/manifest.json` | Jellyfin plugin repository manifest |
| `GET` | `/jellyfin/<file>.zip` | Plugin package download |
| `POST` | `/v1/transcriptions` | Upload media, returns `202` and a queued job |
| `GET` | `/v1/transcriptions` | List jobs, newest first |
| `GET` | `/v1/transcriptions/{job_id}` | One job, with the result when completed |
| `GET` | `/v1/transcriptions/{job_id}/transcript` | Download a transcript |
| `DELETE` | `/v1/transcriptions/{job_id}` | Delete a finished job |

## Health

```bash
curl -s "$API_URL/health"
```

```json
{"status":"ok","inference":{"status":"ok","model":"mlx-community/cohere-transcribe-2.0-bf16","loaded":true,"backend":"mlx","device":"gpu"},"translation":{"configured":true,"model":"gemma-4-e4b","base_url":"http://host.docker.internal:1234/v1"}}
```

`status` is `degraded` (still HTTP 200) when the inference service cannot be
reached. `translation` is always present and reports the configured model
without contacting it: `configured` is `false` when `TRANSLATION_MODEL` is
empty, and `model` and `base_url` echo the settings.

## Create a transcription

`POST /v1/transcriptions` with `multipart/form-data` returns `202 Accepted` and
a queued job:

```bash
curl -s -X POST "$API_URL/v1/transcriptions" \
  -F "file=@media/meeting_korean.mp4" \
  -F "language=ko" \
  -F "transcript_mode=verbatim" \
  -F "word_timestamps=true" \
  -F "translate_to=en"
```

Fields:

- `file` (required): audio or video; the API extracts the first audio stream.
- `language`: `ko`, `en`, `ja`, `zh` or `auto` (default `auto`).
- `transcript_mode`: `verbatim` or `clean` (default `verbatim`).
- `word_timestamps`: `true`/`false` (default `true`); needed for short SRT
  cues.
- `translate_to`: `ko`, `en`, `ja`, `zh` or empty (default, meaning no
  translation); translate the transcript after transcription.

An unknown `language`, `transcript_mode` or `translate_to` returns `422`. A
`translate_to` request when no translation model is configured returns `503`
with `translation is not configured (set TRANSLATION_MODEL)`. An upload larger
than `MAX_UPLOAD_MB` returns `413`, and a file that is not valid media or has no
audio stream returns `400`.

The response is the job object:

```json
{
  "id": "4c893df631e34b0ebe66d6d55306a257",
  "status": "queued",
  "filename": "meeting_korean.mp4",
  "language": "ko",
  "translate_to": "en",
  "transcript_mode": "verbatim",
  "word_timestamps": true,
  "media_duration": 718.9,
  "created_at": "...",
  "started_at": null,
  "completed_at": null,
  "error": null
}
```

`translate_to` is `null` when no translation was requested.

## List jobs

```bash
curl -s "$API_URL/v1/transcriptions?limit=20&offset=0"
```

Returns `{"items": [...]}` with the job objects above (without `result`),
newest first. `limit` defaults to `50` (1–500) and `offset` to `0`.

## Get one job

```bash
curl -s "$API_URL/v1/transcriptions/<job_id>"
```

`status` is `queued`, `processing`, `completed` or `failed`. Once the job is
completed, the response also contains the full `result` object. An unknown job
returns `404`.

## Download a transcript

```bash
curl -s "$API_URL/v1/transcriptions/<job_id>/transcript?format=json"
curl -s "$API_URL/v1/transcriptions/<job_id>/transcript?format=txt" -o transcript.txt
curl -s "$API_URL/v1/transcriptions/<job_id>/transcript?format=srt" -o transcript.srt
curl -s "$API_URL/v1/transcriptions/<job_id>/transcript?format=vtt" -o transcript.vtt
```

`format` is one of `json`, `txt`, `srt`, `vtt` (default `json`); an unknown
value returns `422`. Asking for a transcript before the job completes returns
`409` with `job is <status>`.

`variant` selects the text for `txt`, `srt` and `vtt`:

- `original` (default): the transcript as produced;
- `translation`: only the translated text;
- `bilingual`: the translated line followed by the original line, sharing the
  original timings. Identical lines are not duplicated.

An unknown `variant` returns `422`. `format=json` ignores `variant` and always
returns the whole stored result. Asking for `translation` or `bilingual` on a
job that has no translation returns `409`; the `detail` is either
`no translation was requested for this job` or the stored `translation_error`.
A failed translation never fails the job.

Translation downloads are named `<stem>.<lang>.<ext>`, for example
`meeting.en.srt`. The original keeps its normal name.

### Translation result

When a translation was requested, the job's `result` contains a `translation`
object:

| Field | Meaning |
| ----- | ------- |
| `language` | Target language (`ko`, `en`, `ja`, `zh`). |
| `source_language` | Source language of the job. For `language=auto` it is `"auto"`, because the model does not report the detected language. |
| `model` | Model name, or `null` when the source already equals the target. |
| `cues` | Translated cues as `{start, end, text}` with the original timings. |
| `text` | The translated text (cues joined into one string). |
| `processing_seconds` | Time spent translating. |
| `warnings` | Warnings, for example lines that kept the original text. |

If translation failed, the job still completes and `result.translation_error`
holds the reason, with a matching warning in `result.warnings`. See
[translation.md](translation.md) for the LLM setup.

## Delete a job

```bash
curl -i -X DELETE "$API_URL/v1/transcriptions/<job_id>"
```

Returns `204 No Content` and removes the stored media and result. Deleting a
job that is still `processing` returns `409`; an unknown job returns `404`.

## Jellyfin plugin repository

The API serves the plugin repository that `jellyfin-plugin/build.sh` produces:

- `GET /jellyfin/manifest.json` returns the repository manifest with
  `Cache-Control: no-cache`. Relative `sourceUrl` values are rewritten to
  absolute URLs built from `PLUGIN_REPO_BASE_URL`, or from the address Jellyfin
  used for the request when that variable is unset.
- `GET /jellyfin/<file>.zip` returns the plugin package.

Both return `404` when the repository is empty or the file does not exist; the
manifest route also returns `500` when the manifest is not valid JSON or not a
list. The repository is not served when `PLUGIN_REPO_DIR` is unset. See
[jellyfin.md](jellyfin.md) for installation.

## Inference service directly

The native inference service also has its own API on `http://localhost:8765`.
See [`../inference/README.md`](../inference/README.md) for `GET /health` and
`POST /v1/transcribe` (multipart upload, synchronous response).

For the service internals, environment variables and tests, see
[`../api/README.md`](../api/README.md).
