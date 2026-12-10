# Media Transcriber — Jellyfin subtitle provider

A Jellyfin 10.11 plugin that registers the **Media Transcriber** API as a native subtitle
provider. On a movie or episode page, open ⋯ → *Edit subtitles*, pick a language and hit
*Search*. The language you pick is the **destination** (the language of the returned
subtitles); the **source** (spoken) language is chosen by picking a result. The search
lists one result per possible source language: an **"AI transcription (L)"** when the
source is the destination itself, an **"AI translation (S → L)"** for the other source
languages, and an **"AI auto-detect → L (mixed languages)"** result that lets the API
detect the spoken language per segment. Downloading a result

1. extracts the audio track with Jellyfin's own ffmpeg to a small mono 16 kHz FLAC file,
2. uploads that file to the Media Transcriber API and waits for the job to finish, and
3. returns the SRT to Jellyfin, which saves it next to the media file (e.g.
   `Movie (2020).kor.srt`) through its normal subtitle-download path.

A translation result transcribes the audio in its own language and asks the API to
translate the cues into the requested language. The **Translation layout** setting picks
translation-only subtitles or bilingual subtitles (each translated line followed by the
original line).

There is no web-client JavaScript injection and no custom button: everything goes through
Jellyfin's standard subtitle search and download flow. The provider registers itself with
Jellyfin's DI container through `IPluginServiceRegistrator`; Jellyfin 10.11 does not discover
subtitle providers by reflection.

## Requirements

- Jellyfin **10.11.x** (the plugin targets `net9.0` and is pinned to the 10.11.0 assemblies).
- The Media Transcriber API must be reachable from the Jellyfin host, for example
  `http://192.168.0.119:3562`. It is the API in this repository, configured with
  `API_BASE_URL`/`API_PORT` in the repo's `.env` and started with `docker compose up`.
- For **AI translation** the API needs an LLM: set `TRANSLATION_MODEL` in the repo's
  `.env` and keep LM Studio running with that model loaded. The plain "AI transcription"
  results work without it.
- Docker on the machine that builds the plugin (no local .NET SDK is needed).

The API has **no authentication**. Keep it on a trusted LAN.

## Build

```bash
jellyfin-plugin/build.sh
```

The script reads the version from `<AssemblyVersion>` in
`Jellyfin.Plugin.MediaTranscriber/Jellyfin.Plugin.MediaTranscriber.csproj`, runs
`dotnet test` and `dotnet publish` inside `mcr.microsoft.com/dotnet/sdk:9.0`,
prunes the Jellyfin assemblies from the output, and creates:

- `jellyfin-plugin/dist/repo/MediaTranscriber_<version>.zip` — the plugin repository
  package, a flat zip with only `Jellyfin.Plugin.MediaTranscriber.dll` at its root.
- `jellyfin-plugin/dist/repo/manifest.json` — the repository manifest served by the API.
- `jellyfin-plugin/dist/MediaTranscriber_<version>/` — the manual-install folder
  (`Jellyfin.Plugin.MediaTranscriber.dll` and `.pdb`).

Set `CHANGELOG="..."` to describe the new version in the manifest, `SKIP_TESTS=1` to
skip the test run, or `DOTNET_SDK_IMAGE` to use a different SDK image.

## Install from the plugin repository (recommended)

1. Build and publish the plugin: `jellyfin-plugin/build.sh`.
2. Make sure the Media Transcriber API is running and sees the build output:
   `make up` (or any `./transcribe.sh` run) recreates the API container with the
   `jellyfin-plugin/dist` volume mounted.
3. In Jellyfin, open Dashboard → **Plugins** → **Repositories** → add, name it
   "Media Transcriber", URL:
   `http://192.168.0.119:3562/jellyfin/manifest.json`
   (use your own `API_BASE_URL`/`API_PORT`). Save.
4. Open Dashboard → **Plugins** → **Catalog**, find **Media Transcriber**, install it,
   then restart Jellyfin.

Future versions show up in the catalog as updates, and Jellyfin's scheduled plugin-update
task picks them up automatically.

### Updating

1. Bump `<AssemblyVersion>` and `<FileVersion>` in
   `Jellyfin.Plugin.MediaTranscriber/Jellyfin.Plugin.MediaTranscriber.csproj`.
2. Run `CHANGELOG="What changed" jellyfin-plugin/build.sh`.
3. Jellyfin shows the update on Dashboard → **Plugins** (or via its plugin-update task).

If you already have 1.0.0.0 installed, open Dashboard → **Plugins** and update **Media
Transcriber** to 1.0.1.0 (or uninstall 1.0.0.0 and install 1.0.1.0 from the **Catalog**), then
restart Jellyfin. 1.0.0.0 did not register the subtitle provider, so it never appeared under
*Subtitle downloads*.

The repository manifest is served by the API **without authentication**, the same as the
rest of the API. Keep it on a trusted LAN.

## Install manually (fallback)

Copy the `MediaTranscriber_<version>` folder into Jellyfin's plugins directory and restart
Jellyfin:

| Platform | Plugins directory |
| --- | --- |
| Linux | `/var/lib/jellyfin/plugins/` |
| Docker | `/config/plugins/` |
| Windows | `%PROGRAMDATA%\Jellyfin\Server\plugins` |
| macOS | `~/.local/share/jellyfin/plugins` |

## Configure

Dashboard → **Plugins** → **Media Transcriber**:

- **API URL** — address of the Media Transcriber API, e.g. `http://192.168.0.119:3562`.
- **Transcript mode** — `verbatim` (keeps filler words) or `clean`.
- **Translation layout** — `translation` (translated text only) or `bilingual` (each
  translated line followed by the original line). Any other value is treated as
  `translation`.
- **Word timestamps** — ask the API for word-level timestamps.
- **Job timeout** — total limit for extraction, upload, transcription and download.
- **Poll interval** — how often to ask the API for the job status.
- **Allow automated search** — when off (default), Jellyfin's scheduled *Download missing
  subtitles* task and library scans never start transcriptions.
- **Offer every source language in subtitle search** — when on (default), the search offers
  `ko`, `en`, `ja` and `zh` as source languages plus `auto`; when off, only the languages of
  the item's tagged audio tracks plus `auto` are offered.
- **Delete job after download** — remove the finished job from the API after the SRT is fetched.

## Library settings

In the library's settings, under *Subtitle downloads*, make sure **Media Transcriber** is
checked. Keep *Save subtitles into media folders* enabled so the `.srt` lands next to the
movie or episode file.

## Use

Movie page → ⋯ → *Edit subtitles* → choose Korean, English, Japanese or Chinese → *Search*.
The chosen language is the **destination**; pick the result that matches the audio's source
language:

- **"AI transcription (L)"** — transcribe the audio when it is already in L.
- **"AI translation (S → L)"** — transcribe the audio in S and translate it into L. The
  comment names the audio track that will be used, or warns that no track is tagged S (the
  default track is used).
- **"AI auto-detect → L (mixed languages)"** — detect the spoken language per segment and
  translate every line into L, keeping lines already in L unchanged. Useful for videos that
  mix several languages.

Jellyfin saves the result as `<movie>.<lang>.srt`.

The source language sent to the API can be `ko`, `en`, `ja`, `zh` or `auto`; `auto` lets
the API detect the spoken language. If the detected language already equals the requested
one, the API returns the cues unchanged.

## Troubleshooting

- **"Media Transcriber" is missing from the library's *Subtitle downloads* list** — check
  that the plugin shows as *Active* under Dashboard → **Plugins**, that Jellyfin has been
  restarted since it was installed, and that the installed version is **1.0.1.0 or newer**.
  Versions before 1.0.1.0 did not register the subtitle provider with Jellyfin.
- **An AI translation result fails with 503 "translation is not configured"** — the API
  has no translation model. Set `TRANSLATION_MODEL` in the repo's `.env` (matching the
  model loaded in LM Studio), restart the API, and try again. Plain "AI transcription"
  results are not affected.

## Notes

- Only Korean (`ko`), English (`en`), Japanese (`ja`) and Chinese (`zh`) are supported.
- The download request stays open while the job is running. A 2-hour movie takes several
  minutes. A reverse proxy may time out; simply click the result again and the plugin picks
  up the same job instead of starting a new one. Finished results are cached for six hours.
- Automated "Download missing subtitles" is off unless **Allow automated search** is enabled.
- The API processes one job at a time and has no authentication, so keep it on a trusted LAN.
