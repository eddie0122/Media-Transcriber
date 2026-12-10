# Getting started

[← Back to README](../README.md)

`./boot.sh` starts the whole stack, then `./transcribe.sh` turns a media file
into transcripts. This page covers the one-time setup and the first run.

## Requirements

- Apple Silicon Mac (M1 or newer; measured on a Mac mini M4 with 16 GB RAM)
- macOS with Metal support
- Docker Desktop or [OrbStack](https://orbstack.dev) (`docker compose`)
- Python 3.11+ (3.12 recommended; the Docker image uses 3.12)
- `ffmpeg` on the host is optional - only the tests and helper scripts need it.
  The API container installs its own ffmpeg.

The first start of the inference service downloads the model (~4.3 GB) from
Hugging Face.

## One-time setup

Settings live in a `.env` file in the repository root. Create it from the
example:

```bash
cp .env.example .env
```

The defaults work without any configuration. To choose the address and port the
API is published on, see [Configuration](configuration.md).

Translation is optional: it needs a local LLM behind an OpenAI-compatible
endpoint (LM Studio by default) with the model named by `TRANSLATION_MODEL` in
`.env`. If you do not translate, leave `TRANSLATION_MODEL` empty; the rest of
the system works unchanged.

## Start everything

```bash
./boot.sh
```

`boot.sh` starts the Docker engine if needed, starts the native inference
service and waits for the model, builds the Jellyfin plugin repository when it
is missing, rebuilds and deploys the API container and waits for `/health`, then
checks the translation LLM. It finishes with a summary of the API URL, the
Jellyfin repository URL and the translation status. See
[Operations](operations.md) for the options, the other commands and the manual
alternative.

## A first transcription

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

Run `./transcribe.sh --help` for the option summary, or read the
[CLI reference](cli.md). To also translate, `./transcribe.sh -l en -t ko
movie.mp4` writes `movie.ko.srt` (see [Translation](translation.md)). Stop the
services with `./boot.sh stop` or `./transcribe.sh --stop`.

## Next steps

- [CLI reference](cli.md) - every `transcribe.sh` option, output format and exit code.
- [Translation](translation.md) - translate transcripts with a local LLM.
- [Configuration](configuration.md) - all `.env` keys and precedence.
- [HTTP API](api.md) - the job API behind the CLI.
- [Jellyfin plugin](jellyfin.md) - install and use the subtitle provider.
- [Architecture](architecture.md) - how the parts fit together.
- [Operations](operations.md) - `boot.sh`, autostart and running the services by hand.
- [Testing](testing.md) - test suites and measured results.
- [Troubleshooting](troubleshooting.md) - common failures and limitations.
