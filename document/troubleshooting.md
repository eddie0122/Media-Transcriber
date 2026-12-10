# Troubleshooting

[← Back to README](../README.md)

## Common problems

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
- **`translation is not configured (set TRANSLATION_MODEL)`** (HTTP `503`): set
  `TRANSLATION_MODEL` in `.env` (and make sure the model is loaded in the LLM
  server), then `./boot.sh restart`.
- **Translation LLM not reachable**: start LM Studio's server, or run
  `lms server start`, and check that `TRANSLATION_BASE_URL` points at it from
  inside the API container (`host.docker.internal:1234/v1` by default).
- **Slow translation or transcription on 16 GB**: the transcription model
  (~4.3 GB) plus a 7 GB LLM leave little free memory and slow both down. Use a
  smaller LLM and load only one at a time.
- **The Jellyfin plugin does not appear**: see the
  [Jellyfin plugin page](jellyfin.md) for installing from the plugin repository
  and refreshing the catalog.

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
- Translation needs a separate local LLM and its quality depends on that model;
  a failed translation keeps the original transcript but does not fail the job.
