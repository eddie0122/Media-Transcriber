# Translation with a local LLM

[← Back to README](../README.md)

After transcription, the API can translate the subtitle cues into Korean
(`ko`), English (`en`), Japanese (`ja`) or Chinese (`zh`). The translation runs
on a local LLM behind an OpenAI-compatible `/v1/chat/completions` endpoint.
LM Studio is the default; Ollama or a cloud endpoint also works when
`TRANSLATION_BASE_URL` points at it (plus `TRANSLATION_API_KEY` if it needs a
bearer token). The timing stays identical to the original cues: only the text
changes.

## Setup

1. Install [LM Studio](https://lmstudio.ai), download a model and start its
   server on port 1234, or run `lms server start`.
2. Set `TRANSLATION_MODEL` in `.env` to the model name, for example
   `TRANSLATION_MODEL=gemma-4-e4b`.
3. Restart the API with `./boot.sh restart`, or `docker compose up -d api`.
4. Check that `/health` reports the translation configuration:

   ```bash
   curl -s http://localhost:8000/health
   ```

   `translation.configured` must be `true`.

`TRANSLATION_BASE_URL` is seen from **inside the Docker container**, so
`host.docker.internal` means the Mac that runs LM Studio. `localhost` there
would mean the API container itself. From a native process, use
`http://localhost:1234/v1` instead.

## Configuration

| Key | Default | Meaning |
| --- | ------- | ------- |
| `TRANSLATION_BASE_URL` | `http://host.docker.internal:1234/v1` | OpenAI-compatible chat completions base URL, as seen from the API container. |
| `TRANSLATION_MODEL` | `gemma-4-e4b` in `.env.example`; empty in the API | Model name to request. Empty disables translation. |
| `TRANSLATION_API_KEY` | - | Optional bearer token for the translation endpoint. |
| `TRANSLATION_BATCH_SIZE` | `25` | Subtitle lines sent per LLM request. |
| `TRANSLATION_TIMEOUT_S` | `300` | Timeout for one LLM request, in seconds. |

These are the same keys as in the root `.env.example`; see
[configuration.md](configuration.md) for the rest of the settings.

## Layouts

There are two layouts, selected by the client (the CLI's `--bilingual` flag,
the API's `variant` parameter or the Jellyfin plugin's *Translation layout*
setting):

- **translation** — the translated text only.
- **bilingual** — the translated line, then the original line, sharing the
  original cue timing.

Translation-only SRT (example; the same cue without the original line):

```srt
1
00:00:00,000 --> 00:00:01,900
Mark, you need to listen to me.
```

Bilingual SRT (real output):

```srt
1
00:00:00,000 --> 00:00:01,900
마크, 내 말 좀 들어.
Mark, you need to listen to me.
```

Bilingual cues are paired by cue index; timings always come from the original
cue, and a line that is identical in both languages is not printed twice.

## Source language and `auto`

The transcription model detects the spoken language per ~35 s segment, so a
video that mixes languages still gets a sensible transcript. The transcript
does not report that detected language: a job created with `language=auto`
keeps `source_language` as `"auto"`, and all of its lines are sent to the LLM.
The translator is told that the lines may be in different languages (Korean,
English, Japanese or Chinese, sometimes within one video) and that a line
already in the target language must be returned unchanged.

For example, an English plus Korean clip translated with `auto → ko` turns
"Good morning, everyone." into "안녕하세요, 여러분." and keeps
"네, 오늘 회의 안건은 세 가지입니다." as is.

With an explicit source language (not `auto`), if the requested target equals
that source, the cues are returned unchanged and `translation.model` is `null`.

## How it works

The cues are sent to the LLM in batches of `TRANSLATION_BATCH_SIZE`, with the
three previous lines included as untranslated context. The reply must be a JSON
array with exactly one string per input line and the same order. A bad reply is
retried once; if it still fails, the batch is split in half recursively. As a
last resort the original line is kept and a warning is added. Server errors and
connection failures are retried once as well, after a short delay.

## Failure behaviour

Translation is best effort and never fails the job. If the LLM is unreachable
or a request keeps failing:

- the job still completes and the original transcripts are intact;
- the result gets `translation_error` with the reason, plus a warning;
- downloading a translation (`variant=translation` or `variant=bilingual`)
  returns `409` with that reason as the `detail`;
- the CLI prints `! no translation: …` and the exit status stays 0.

## Using it

### CLI

```bash
./transcribe.sh -l en -t ko movie.mp4              # movie.ko.srt, movie.ko.txt
./transcribe.sh -l en -t ko --bilingual movie.mp4  # two lines per cue
```

Translated files are named `<stem>.<lang>.<fmt>`, for example `movie.ko.srt`
and `movie.ko.vtt`; the `json` transcript is not duplicated. See
[cli.md](cli.md) for all options.

### API

Upload with `translate_to=ko` (and so on) and download with
`variant=translation` or `variant=bilingual`. See [api.md](api.md) for the
fields, status codes and result object.

### Jellyfin

The plugin offers a translation result for every source language and follows
the *Translation layout* setting. See [jellyfin.md](jellyfin.md).

## Performance

On a 16 GB Mac, the transcription model (~4.3 GB) plus a 7 GB LLM (for example
`gemma-4-e4b`) left about 10% of memory free. A 5-line translation then took
about 36 s, and transcription slowed down. Prefer a smaller model (for example
a ~4 GB one) and keep only one LLM loaded while transcribing.
