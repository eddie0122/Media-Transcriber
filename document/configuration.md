# Configuration

[← Back to README](../README.md)

Settings live in a `.env` file in the repository root. Create it from the
example:

```bash
cp .env.example .env
```

`API_BASE_URL` (scheme and host) and `API_PORT` (port) make up the URL that
`transcribe.sh` and `scripts/e2e.sh` call. `API_PORT` is also the host port
Docker publishes; the API container itself always listens on 8000. With the
example values (`API_BASE_URL=http://192.168.0.119` and `API_PORT=3562`), other
machines on the LAN such as a Jellyfin server reach the API at
`http://192.168.0.119:3562`.

| Key | Default | Meaning |
| --- | ------- | ------- |
| `API_BASE_URL` | `http://localhost` | Scheme and host clients use (no port, no trailing slash). |
| `API_PORT` | `8000` | Host port the API is published on; also the port clients call. |
| `API_URL` | - | Full API URL; wins over `API_BASE_URL` and `API_PORT`. |
| `INFERENCE_URL` | `http://localhost:8765` (host), `http://host.docker.internal:8765` (container) | Native inference service, used by `transcribe.sh`, `scripts/e2e.sh` and the API. |
| `MAX_UPLOAD_MB` | `2048` | Maximum upload size in MiB, for the API and the inference service. |
| `DATA_DIR` | `/data` | SQLite database and job files inside the API container. |
| `INFERENCE_TIMEOUT_S` | `7200` | Timeout for one inference request from the API. |
| `FFMPEG_TIMEOUT_S` | `1800` | Timeout for ffprobe/ffmpeg in the API. |
| `KEEP_MEDIA` | `false` | Keep source audio and WAV after a job. |
| `MODEL_ID` | `mlx-community/cohere-transcribe-2.0-bf16` | Hugging Face model the inference service loads. |
| `PRELOAD_MODEL` | `1` | `0` loads the model lazily on the first request. |
| `INFERENCE_HOST` | `127.0.0.1` | Bind host of the inference service (used by `run.sh`). |
| `INFERENCE_PORT` | `8765` | Bind port of the inference service (used by `run.sh`). |
| `PLUGIN_REPO_BASE_URL` | - | Optional absolute base for Jellyfin plugin download links (default: the address Jellyfin used). |
| `PLUGIN_REPO_DIR` | `/plugin-repo/repo` | Plugin repository directory, set by `docker-compose.yml`. |
| `TRANSLATION_BASE_URL` | `http://host.docker.internal:1234/v1` | OpenAI-compatible endpoint of the translation LLM, as seen from inside Docker (LM Studio by default). |
| `TRANSLATION_MODEL` | `gemma-4-e4b` in `.env.example`; empty disables translation | Model name to request. |
| `TRANSLATION_API_KEY` | - | Optional bearer token for the translation endpoint. |
| `TRANSLATION_BATCH_SIZE` | `25` | Subtitle lines sent per LLM request. |
| `TRANSLATION_TIMEOUT_S` | `300` | Timeout for one LLM request, in seconds. |
| `TRANSCRIBE_TIMEOUT` | `3600` | Seconds `transcribe.sh` waits for one file before giving up. |
| `START_TIMEOUT` | `900` (inference), `180` (API) | One value that overrides both service start timeouts used by `transcribe.sh` and `boot.sh`. |
| `DOCKER_START_TIMEOUT` | `120` | Seconds `boot.sh` waits for the Docker engine to start. |

Precedence: variables already set in your shell win over `.env`, which wins
over the defaults (`http://localhost:8000`). After changing `API_PORT`, the
next `./transcribe.sh` (or `make up`) recreates the container on the new port.

`docker-compose.yml` maps the host `./data` directory to `/data` and passes
`INFERENCE_URL`, `MAX_UPLOAD_MB` and the five `TRANSLATION_*` keys from the
environment.

See [`api/README.md`](../api/README.md) for the API gateway settings and
[`inference/README.md`](../inference/README.md) for the native service settings.
