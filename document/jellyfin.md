# Jellyfin plugin: install and use

[← Back to README](../README.md)

The **Media Transcriber** plugin registers the API as a native Jellyfin
subtitle provider. There is no custom button or web-client injection: it uses
Jellyfin's standard subtitle search and download flow. The chosen language is
the **destination** (the language of the returned subtitles); you pick the
**source** (spoken) language by choosing a search result.

## Requirements

- **Jellyfin 10.11.x** (the plugin targets `net9.0` and is pinned to the
  10.11.0 assemblies).
- The Media Transcriber API running and reachable from the Jellyfin host at
  `API_BASE_URL:API_PORT`, for example `http://192.168.0.119:3562`.
- The plugin repository built. `jellyfin-plugin/build.sh` produces it (and
  `./boot.sh` builds it when it is missing). The API serves it from
  `PLUGIN_REPO_DIR`.
- For AI **translation**, the API needs an LLM: set `TRANSLATION_MODEL` in the
  repo's `.env` and keep LM Studio running with that model loaded. Plain
  "AI transcription" results work without it.
- The API has **no authentication**. Keep it on a trusted LAN.

## Install via the repository

1. Build the plugin repository: `jellyfin-plugin/build.sh` (or `./boot.sh`).
2. Make sure the API is running and serves the build output
   (`docker compose up -d api`, or `./boot.sh`).
3. In Jellyfin, open Dashboard → **Plugins** → **Repositories** → add, name it
   "Media Transcriber", URL `<API_URL>/jellyfin/manifest.json` (for example
   `http://192.168.0.119:3562/jellyfin/manifest.json`). Save.
4. Open Dashboard → **Plugins** → **Catalog**, find **Media Transcriber**,
   install it, then **restart Jellyfin**.
5. Open Dashboard → **Plugins** → **Media Transcriber** and set the **API URL**
   to your API.
6. In the library's settings, under *Subtitle downloads*, enable **Media
   Transcriber**. Keep *Save subtitles into media folders* enabled so the
   `.srt` lands next to the movie or episode file.

New versions appear in the catalog as updates, and Jellyfin's scheduled
plugin-update task picks them up automatically. If the catalog shows 1.0.0.0
already installed, update it to 1.0.1.0 or newer; older versions did not
register the subtitle provider.

If the manifest URL returns `404 plugin repository is empty; run
jellyfin-plugin/build.sh`, build the plugin first and make sure the API
container sees the `jellyfin-plugin/dist` mount.

## Use

Open a movie or episode, choose **Subtitles** → search, and pick the
**destination** language in the drop-down. The results let you choose the
**source** language:

- **"AI transcription (L)"** — transcribe the audio when it is already in L.
- **"AI translation (S → L)"** — transcribe the audio in S and translate it
  into L.
- **"AI auto-detect → L (mixed languages)"** — detect the spoken language per
  segment and translate every line into L, keeping lines already in L
  unchanged. Useful for videos that mix several languages.

Each result also shows a comment:

- `Audio track: en.` — the audio track tagged `en` will be used.
- `No audio track is tagged en; the default track is used.` — no track is
  tagged with the chosen source; the default track is used.
- `Detects the spoken language per segment; lines already in en are kept.` —
  the `auto` source-language result.

The comment ends with the availability text:

- `Ready - transcribed earlier, downloads instantly.` when the same job has
  already been produced and cached;
- `Generated on demand. Long videos take several minutes; if the download times
  out, click it again later and it will resume.` otherwise.

Long videos take several minutes. The browser request stays open while the job
runs, so a reverse proxy may time out; clicking the same result again reuses
the running or finished job instead of starting a new one. Finished results are
cached for six hours. Jellyfin saves the SRT next to the video as
`<movie>.<lang>.srt`.

The source language sent to the API can be `ko`, `en`, `ja`, `zh` or `auto`.
With `auto`, the model detects the spoken language per segment while
transcribing, and every line is then sent to the LLM, which translates it into
the destination and returns lines that are already in that language unchanged.

## Settings

Dashboard → **Plugins** → **Media Transcriber**:

| Setting | Default | Meaning |
| ------- | ------- | ------- |
| API URL | `http://192.168.0.119:3562` | Address of the Media Transcriber API. Change it to your own `API_BASE_URL:API_PORT`. |
| Transcript mode | `verbatim` | `verbatim` keeps filler words; `clean` removes them. |
| Translation layout | `translation` | `translation` (translated text only) or `bilingual` (each translated line followed by the original line). Any other value is treated as `translation`. |
| Word timestamps | on | Ask the API for word-level timestamps, which produce shorter SRT cues. |
| Allow automated search | off | When off, Jellyfin's scheduled *Download missing subtitles* task and library scans never start transcriptions. |
| Offer every source language in subtitle search | on | When on, offers `ko`, `en`, `ja` and `zh` as source languages plus `auto`; when off, only the languages of the item's tagged audio tracks plus `auto`. |
| Job timeout | `360` minutes | Total limit for extraction, upload, transcription and download. |
| Poll interval | `5` seconds | How often the plugin asks the API for the job status. |
| Delete job after download | on | Remove the finished job from the API after the SRT is fetched. |

## Troubleshooting

- **The provider is not listed under subtitle downloads** — restart Jellyfin,
  check that the plugin shows as *Active* under Dashboard → **Plugins**, that
  it is version 1.0.1.0 or newer, and that **Media Transcriber** is enabled in
  the library's *Subtitle downloads* settings.
- **"translation is not configured"** — an AI translation result failed with
  `503 translation is not configured (set TRANSLATION_MODEL)`. Set
  `TRANSLATION_MODEL` in the repo's `.env`, restart the API and try again.
  Plain "AI transcription" results are not affected.
- **The plugin logs a warning about the API URL** — the configured value is not
  an absolute `http(s)` URL, so no results are offered. Fix *API URL* in the
  plugin settings.
- **Checking the job** — the Jellyfin log shows the extraction and upload, for
  example `Media Transcriber: extracting 0:a:0 …` and `Media Transcriber:
  uploaded … MB …, job … queued`, followed by the result. The API also lists
  the job: `curl -s "$API_URL/v1/transcriptions"`.
- **The download timed out** — click the result again later; the plugin resumes
  the same job.

For building from source, the manual-install fallback (copy the
`MediaTranscriber_<version>` folder into Jellyfin's plugins directory) and the
exact log formats, see [`../jellyfin-plugin/README.md`](../jellyfin-plugin/README.md).
