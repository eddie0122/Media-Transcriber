# CLI (transcribe.sh)

[← Back to README](../README.md)

```bash
./transcribe.sh [options] <file> [<file> ...]
```

`transcribe.sh` must stay in the repository root; it finds the other files from
its own location, so you can call it from any directory. Relative paths (input
files and `--output`) are resolved against the current directory.

## Options

| Option              | Values                                   | Default        | Meaning |
| ------------------- | ---------------------------------------- | -------------- | ------- |
| `-l`, `--language`  | `ko`, `en`, `ja`, `zh`, `auto`           | `auto`         | Source language; `auto` detects it per file |
| `-f`, `--format`    | comma list of `txt`, `srt`, `vtt`, `json`, or `all` | `txt,srt` | Transcript files to save (`all` = all four) |
| `-o`, `--output`    | directory                                | `./transcripts` | Where to write the transcripts |
| `-m`, `--mode`      | `verbatim`, `clean`                      | `verbatim`     | Keep every word, or punctuate and clean up the text |
| `--no-timestamps`   | -                                        | off            | Skip word timestamps; SRT/VTT fall back to ~35 s segments |
| `-p`, `--print`     | -                                        | off            | Also print the plain text transcript to stdout |
| `-t`, `--translate` | `ko`, `en`, `ja`, `zh`                   | off            | Also save the transcript translated into that language |
| `--bilingual`       | -                                        | off            | With `--translate`: put the translation and the original line in one cue |
| `--no-start`        | -                                        | off            | Fail instead of starting services that are down |
| `--stop`            | -                                        | -              | Stop the inference service and the Docker API, then exit |
| `-h`, `--help`      | -                                        | -              | Show the help text and exit |

## Examples

```bash
# default: txt + srt in ./transcripts, language detected
./transcribe.sh media/meeting_korean.mp4

# fixed language
./transcribe.sh -l ko media/meeting_korean.mp4

# several files, all four formats, into out/ (they are processed one by one)
./transcribe.sh -f all -o out a.mp4 b.m4a c.wav

# cleaned-up text only
./transcribe.sh -m clean -f txt talk.m4a

# no word timestamps: SRT/VTT cues follow the model's ~35 s segments
./transcribe.sh --no-timestamps -f srt long.mp4

# print the transcript on stdout as well
./transcribe.sh -p -f txt interview.m4a

# also save a Korean translation of an English recording
./transcribe.sh -l en -t ko movie.mp4

# same, but every cue shows the Korean translation and the English line
./transcribe.sh -l en -t ko --bilingual -f srt,vtt movie.mp4
```

`--print` writes the transcript to stdout, but progress lines are written to
stdout too, so `-p` is for reading along, not for clean piping. The saved
`.txt` file is the right input for other tools. With `--translate`, `--print`
prints the translated text instead of the original.

## Output files

| Format | Contents |
| ------ | -------- |
| `txt`  | The plain transcript in a single paragraph, without timestamps. |
| `srt`  | SubRip subtitles: cues of at most 42 characters, split on word timestamps. |
| `vtt`  | WebVTT subtitles with the same cues as the SRT. |
| `json` | The full result: text, language, duration, segments with word timestamps, warnings, model and processing time. |

With `--no-timestamps`, the JSON `words` arrays are empty and SRT/VTT use whole
segments instead of word-sized cues. A `warnings` entry is added only when word
timestamps were requested but the model could not provide them; the job still
completes, with segment-level cues.

A JSON transcript looks like this (truncated):

```json
{
  "text": "자 의석을 정돈해 주시기 바랍니다. …",
  "language": "ko",
  "duration": 718.936,
  "segments": [
    {
      "start": 0.0,
      "end": 34.6,
      "text": "자 의석을 정돈해 주시기 바랍니다. …",
      "words": [{"word": "자", "start": 1.6, "end": 2.0}]
    }
  ],
  "warnings": [],
  "model": "mlx-community/cohere-transcribe-2.0-bf16",
  "processing_seconds": 29.222
}
```

Naming rules:

- Each file is written to `<output>/<stem>.<ext>`, e.g.
  `media/talk.mp4` becomes `./transcripts/talk.txt`.
- The output directory is created if it does not exist.
- Two inputs with the same stem in one run get a numeric suffix: `talk.txt`,
  `talk-2.txt`, `talk-3.txt`.
- With `--translate ko`, the translated files are `talk.ko.srt`, `talk.ko.vtt`
  and `talk.ko.txt`; the `json` transcript is not duplicated.

Every file becomes one API job. Files are processed sequentially, and a
failure does not stop the remaining files: the run prints `2 succeeded, 1
failed` and exits with status 1. Jobs whose transcripts were saved are deleted
from the API afterwards, so finished jobs do not pile up in `./data`; a failed
job is kept for inspection.

## Translation

`-t`, `--translate` asks the API to translate the transcript into `ko`, `en`,
`ja` or `zh` after transcription. The translation runs on a local LLM behind an
OpenAI-compatible chat completions endpoint (LM Studio by default), configured
with `TRANSLATION_BASE_URL` and `TRANSLATION_MODEL` in `.env`. The translated
files sit next to the originals as `<stem>.ko.srt`, `<stem>.ko.vtt` and
`<stem>.ko.txt`; `--bilingual` puts the translation and the original line in one
cue. Translation is best effort: if it fails, the original transcript is still
saved. See [Translation with a local LLM](translation.md) for setup and details,
and [Configuration](configuration.md) for the `TRANSLATION_*` keys.

## Exit codes

| Code | Meaning |
| ---- | ------- |
| `0`  | Every file was transcribed (also `--help` and `--stop`). |
| `1`  | A file failed, a service was unreachable or could not start, or an input file does not exist. |
| `2`  | Usage error: unknown option, invalid language/mode/format, invalid translation language, or no input files. |
| `130` | Interrupted with Ctrl-C. The job keeps running in the API and stays available for download. |

