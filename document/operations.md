# Operations

[← Back to README](../README.md)

`boot.sh` starts and stops the whole stack; the individual services can also be
run by hand.

## boot.sh

`./boot.sh` (or `./boot.sh start`) brings everything up in order:

1. starts the Docker engine (OrbStack or Docker Desktop) if it is down;
2. starts the native inference service (logs in `logs/inference.log`) and waits
   for the model;
3. builds the Jellyfin plugin repository if it is missing (log in
   `logs/plugin-build.log`);
4. rebuilds and deploys the API container (`docker compose up -d --build api`)
   and waits for `/health`;
5. checks the translation LLM (it starts the LM Studio server with
   `lms server start` if needed) - translation problems are warnings only;
6. prints a summary (API URL, Jellyfin repository URL, translation status).

Options:

| Option | Meaning |
| ------ | ------- |
| `--no-build` | Skip the image rebuild. |
| `--rebuild-plugin` | Always rebuild the plugin repository. |
| `--skip-plugin` | Never build the plugin repository. |
| `--skip-translation-check` | Skip the LM Studio check. |

Other commands:

| Command | Meaning |
| ------- | ------- |
| `./boot.sh stop` | Stop the API and the inference service (same as `./transcribe.sh --stop`); does not stop Docker or LM Studio. |
| `./boot.sh restart` | Stop, then start again. |
| `./boot.sh status` | One-line state of Docker, inference, API, translation and the plugin repository. |
| `./boot.sh enable-autostart` | Install a LaunchAgent that runs `boot.sh start --no-build` at login. |
| `./boot.sh disable-autostart` | Remove that LaunchAgent. |

The autostart agent is `~/Library/LaunchAgents/com.mediatranscriber.boot.plist`
and logs to `logs/boot.log`. The matching Make targets are `make start`,
`make stop` and `make status`.

Timeouts come from the environment: `START_TIMEOUT` overrides both the
inference wait (default 900 s) and the API wait (default 180 s), and
`DOCKER_START_TIMEOUT` sets the wait for the Docker engine (default 120 s).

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

## What transcribe.sh starts on its own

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
