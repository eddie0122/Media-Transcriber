using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Jellyfin.Plugin.MediaTranscriber.Configuration;
using MediaBrowser.Common.Configuration;
using MediaBrowser.Controller.Entities;
using MediaBrowser.Controller.Library;
using MediaBrowser.Controller.MediaEncoding;
using MediaBrowser.Controller.Providers;
using MediaBrowser.Controller.Subtitles;
using MediaBrowser.Model.Entities;
using MediaBrowser.Model.Providers;
using Microsoft.Extensions.Logging;

namespace Jellyfin.Plugin.MediaTranscriber;

/// <summary>
/// Native Jellyfin subtitle provider that transcribes a missing subtitle track with
/// the external Media Transcriber API.
/// </summary>
public class MediaTranscriberSubtitleProvider : ISubtitleProvider
{
    /// <summary>
    /// Provider name. Jellyfin persists disabled subtitle fetchers by name, so keep it stable.
    /// </summary>
    internal const string ProviderName = "Media Transcriber";

    private static readonly IReadOnlyList<RemoteSubtitleInfo> NoResults = Array.Empty<RemoteSubtitleInfo>();

    private readonly ILogger<MediaTranscriberSubtitleProvider> _logger;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly IMediaEncoder _mediaEncoder;
    private readonly ILibraryManager _libraryManager;
    private readonly IMediaSourceManager _mediaSourceManager;
    private readonly IApplicationPaths _applicationPaths;
    private readonly AudioExtractor _audioExtractor = new();

    /// <summary>
    /// Initializes a new instance of the <see cref="MediaTranscriberSubtitleProvider"/> class.
    /// </summary>
    public MediaTranscriberSubtitleProvider(
        ILogger<MediaTranscriberSubtitleProvider> logger,
        IHttpClientFactory httpClientFactory,
        IMediaEncoder mediaEncoder,
        ILibraryManager libraryManager,
        IMediaSourceManager mediaSourceManager,
        IApplicationPaths applicationPaths)
    {
        _logger = logger;
        _httpClientFactory = httpClientFactory;
        _mediaEncoder = mediaEncoder;
        _libraryManager = libraryManager;
        _mediaSourceManager = mediaSourceManager;
        _applicationPaths = applicationPaths;
    }

    /// <inheritdoc />
    public string Name => ProviderName;

    /// <inheritdoc />
    public IEnumerable<VideoContentType> SupportedMediaTypes => new[] { VideoContentType.Movie, VideoContentType.Episode };

    /// <inheritdoc />
    public Task<IEnumerable<RemoteSubtitleInfo>> Search(SubtitleSearchRequest request, CancellationToken cancellationToken)
    {
        var config = Plugin.Instance?.Configuration ?? new PluginConfiguration();

        if (!IsValidApiUrl(config.ApiUrl))
        {
            _logger.LogWarning("Media Transcriber: the configured API URL '{ApiUrl}' is not a valid absolute http(s) URL", config.ApiUrl);
        }

        var results = BuildSearchResults(
            request,
            config,
            File.Exists,
            key => TranscriptionCoordinator.Shared.HasCompletedResult(key),
            path => _libraryManager.FindByPath(path, false) is Video video
                ? _mediaSourceManager
                    .GetMediaStreams(video.Id)
                    .Where(s => s.Type == MediaStreamType.Audio && !s.IsExternal)
                    .Select(s => s.Language)
                    .ToList()
                : Array.Empty<string?>());

        return Task.FromResult<IEnumerable<RemoteSubtitleInfo>>(results);
    }

    /// <inheritdoc />
    public async Task<SubtitleResponse> GetSubtitles(string id, CancellationToken cancellationToken)
    {
        if (!SubtitleRequestId.TryDecode(id, out var request) || request is null)
        {
            throw new ArgumentException("invalid subtitle id", nameof(id));
        }

        // The id comes from the client. Only ever read files that the library actually owns.
        if (_libraryManager.FindByPath(request.MediaPath, false) is not Video video)
        {
            throw new InvalidOperationException("not a library video");
        }

        var config = Plugin.Instance?.Configuration ?? new PluginConfiguration();
        if (!TryGetApiUri(config.ApiUrl, out var apiUri))
        {
            throw new InvalidOperationException($"Media Transcriber API URL is not valid: '{config.ApiUrl}'");
        }

        var timeout = TimeSpan.FromMinutes(config.JobTimeoutMinutes > 0 ? config.JobTimeoutMinutes : 360);
        var pollInterval = TimeSpan.FromSeconds(config.PollIntervalSeconds > 0 ? config.PollIntervalSeconds : 5);
        var key = BuildKey(request, config);

        var srt = await TranscriptionCoordinator.Shared
            .GetOrStartAsync(
                key,
                token => RunAsync(request, video.Id, config, apiUri, pollInterval, token),
                timeout,
                cancellationToken)
            .ConfigureAwait(false);

        _logger.LogInformation(
            "Returning {Length} characters of subtitles for {Path} ({Language})",
            srt.Length,
            request.MediaPath,
            request.ThreeLetterLanguage);

        return new SubtitleResponse
        {
            Language = request.ThreeLetterLanguage,
            Format = "srt",
            IsForced = false,
            IsHearingImpaired = false,
            Stream = new MemoryStream(Encoding.UTF8.GetBytes(srt))
        };
    }

    /// <summary>
    /// Builds the subtitle search results without any I/O or network access, except for
    /// the injected file checks.
    /// </summary>
    internal static IReadOnlyList<RemoteSubtitleInfo> BuildSearchResults(
        SubtitleSearchRequest request,
        PluginConfiguration config,
        Func<string, bool> fileExists,
        Func<string, bool> isReady,
        Func<string, IReadOnlyList<string?>> audioLanguages)
    {
        ArgumentNullException.ThrowIfNull(request);
        ArgumentNullException.ThrowIfNull(config);
        ArgumentNullException.ThrowIfNull(fileExists);
        ArgumentNullException.ThrowIfNull(isReady);
        ArgumentNullException.ThrowIfNull(audioLanguages);

        if (request.IsAutomated && !config.AllowAutomatedSearch)
        {
            return NoResults;
        }

        if (request.ContentType is not (VideoContentType.Movie or VideoContentType.Episode))
        {
            return NoResults;
        }

        var targetLanguage = LanguageMap.ToModelLanguage(request.Language, request.TwoLetterISOLanguageName);
        if (targetLanguage is null)
        {
            return NoResults;
        }

        var mediaPath = request.MediaPath;
        if (string.IsNullOrWhiteSpace(mediaPath) || !fileExists(mediaPath))
        {
            return NoResults;
        }

        if (!IsValidApiUrl(config.ApiUrl))
        {
            return NoResults;
        }

        var threeLetterLanguage = request.Language ?? string.Empty;
        var fileName = Path.GetFileNameWithoutExtension(mediaPath);
        var known = GetKnownLanguages(mediaPath, audioLanguages);
        var sourceLanguages = BuildSourceLanguageList(known, targetLanguage, config.ShowAllSourceLanguages);
        var results = new List<RemoteSubtitleInfo>(sourceLanguages.Count);

        foreach (var sourceLanguage in sourceLanguages)
        {
            var isTranslation = !string.Equals(sourceLanguage, targetLanguage, StringComparison.Ordinal);
            results.Add(CreateResult(
                new SubtitleRequest(mediaPath, sourceLanguage, targetLanguage, threeLetterLanguage),
                fileName,
                isTranslation,
                BuildSourceHint(sourceLanguage, targetLanguage, known),
                isReady,
                config));
        }

        return results;
    }

    private static List<string> BuildSourceLanguageList(
        IReadOnlyList<string> known,
        string targetLanguage,
        bool showAllSourceLanguages)
    {
        var sourceLanguages = new List<string>();

        // Audio-track languages first, in stream order, then auto and the fixed list.
        foreach (var language in known)
        {
            if (!sourceLanguages.Contains(language))
            {
                sourceLanguages.Add(language);
            }
        }

        if (!sourceLanguages.Contains("auto"))
        {
            sourceLanguages.Add("auto");
        }

        if (showAllSourceLanguages)
        {
            foreach (var language in new[] { "ko", "en", "ja", "zh" })
            {
                if (!sourceLanguages.Contains(language))
                {
                    sourceLanguages.Add(language);
                }
            }
        }
        else if (known.Count == 0 && !sourceLanguages.Contains(targetLanguage))
        {
            // Keep offering plain transcription for untagged files.
            sourceLanguages.Add(targetLanguage);
        }

        return sourceLanguages;
    }

    private static string BuildSourceHint(
        string sourceLanguage,
        string targetLanguage,
        IReadOnlyList<string> known)
    {
        if (known.Contains(sourceLanguage))
        {
            return $"Audio track: {sourceLanguage}.";
        }

        if (string.Equals(sourceLanguage, "auto", StringComparison.Ordinal))
        {
            return $"Detects the spoken language per segment; lines already in {targetLanguage} are kept.";
        }

        if (known.Count > 0)
        {
            return $"No audio track is tagged {sourceLanguage}; the default track is used.";
        }

        return string.Empty;
    }

    private static RemoteSubtitleInfo CreateResult(
        SubtitleRequest subtitleRequest,
        string fileName,
        bool isTranslation,
        string sourceHint,
        Func<string, bool> isReady,
        PluginConfiguration config)
    {
        bool ready;
        try
        {
            ready = isReady(BuildKey(subtitleRequest, config));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            ready = false;
        }

        string name;
        if (!isTranslation)
        {
            name = $"{fileName} - AI transcription ({subtitleRequest.TargetLanguage})";
        }
        else if (string.Equals(subtitleRequest.SourceLanguage, "auto", StringComparison.Ordinal))
        {
            name = $"{fileName} - AI auto-detect → {subtitleRequest.TargetLanguage} (mixed languages)";
        }
        else
        {
            name = $"{fileName} - AI translation ({subtitleRequest.SourceLanguage} → {subtitleRequest.TargetLanguage})";
        }

        var readyComment = ready
            ? "Ready - transcribed earlier, downloads instantly."
            : "Generated on demand. Long videos take several minutes; if the download times out, click it again later and it will resume.";

        return new RemoteSubtitleInfo
        {
            Id = SubtitleRequestId.Encode(subtitleRequest),
            ProviderName = ProviderName,
            Name = name,
            Format = "srt",
            ThreeLetterISOLanguageName = subtitleRequest.ThreeLetterLanguage,
            Author = isTranslation ? "Cohere Transcribe 2 + LLM" : "Cohere Transcribe 2",
            Comment = string.IsNullOrEmpty(sourceHint) ? readyComment : sourceHint + " " + readyComment,
            DateCreated = DateTime.UtcNow,
            IsHashMatch = true,
            AiTranslated = isTranslation,
            MachineTranslated = isTranslation
        };
    }

    private static List<string> GetKnownLanguages(string mediaPath, Func<string, IReadOnlyList<string?>> audioLanguages)
    {
        var known = new List<string>();
        try
        {
            foreach (var code in audioLanguages(mediaPath))
            {
                var modelLanguage = LanguageMap.ToModelLanguage(code, code);
                if (modelLanguage is not null && !known.Contains(modelLanguage))
                {
                    known.Add(modelLanguage);
                }
            }
        }
        catch (Exception)
        {
            // Untagged or unreadable streams: fall back to transcription plus auto translation.
            known.Clear();
        }

        return known;
    }

    private static string NormalizeTranslationLayout(string? layout)
    {
        return string.Equals(layout, "bilingual", StringComparison.Ordinal) ? "bilingual" : "translation";
    }

    private static string BuildKey(SubtitleRequest request, PluginConfiguration config)
    {
        var lastWriteTicks = File.GetLastWriteTimeUtc(request.MediaPath).Ticks;
        var length = new FileInfo(request.MediaPath).Length;
        var layout = request.IsTranslation ? NormalizeTranslationLayout(config.TranslationLayout) : string.Empty;
        return string.Format(
            CultureInfo.InvariantCulture,
            "{0}|{1}|{2}|{3}|{4}|{5}|{6}|{7}",
            request.MediaPath,
            request.SourceLanguage,
            request.TargetLanguage,
            layout,
            config.TranscriptMode,
            config.WordTimestamps,
            lastWriteTicks,
            length);
    }

    private static bool IsValidApiUrl(string? apiUrl) => TryGetApiUri(apiUrl, out _);

    private static bool TryGetApiUri(string? apiUrl, out Uri uri)
    {
        uri = null!;
        if (string.IsNullOrWhiteSpace(apiUrl) || !Uri.TryCreate(apiUrl, UriKind.Absolute, out var parsed))
        {
            return false;
        }

        if (parsed.Scheme != Uri.UriSchemeHttp && parsed.Scheme != Uri.UriSchemeHttps)
        {
            return false;
        }

        uri = parsed;
        return true;
    }

    private async Task<string> RunAsync(
        SubtitleRequest request,
        Guid itemId,
        PluginConfiguration config,
        Uri apiUri,
        TimeSpan pollInterval,
        CancellationToken token)
    {
        var stopwatch = Stopwatch.StartNew();
        var tempDirectory = _applicationPaths.TempDirectory;
        var tempFile = Path.Combine(tempDirectory, "mediatranscriber-" + Guid.NewGuid().ToString("N") + ".flac");

        try
        {
            Directory.CreateDirectory(tempDirectory);

            var streams = _mediaSourceManager.GetMediaStreams(itemId);

            // "auto" never matches a stream language, so the selector falls back to the
            // default stream and then the first one.
            var selection = AudioStreamSelector.Select(streams, request.SourceLanguage);
            var map = selection.Map;
            _logger.LogInformation(
                "Media Transcriber: extracting {Map} (language {Lang}, codec {Codec}) from {Path} for {Source} → {Target}",
                map,
                selection.Stream?.Language,
                selection.Stream?.Codec,
                request.MediaPath,
                request.SourceLanguage,
                request.TargetLanguage);

            try
            {
                await _audioExtractor
                    .ExtractAsync(_mediaEncoder.EncoderPath, request.MediaPath, tempFile, map, token)
                    .ConfigureAwait(false);
            }
            catch (InvalidOperationException ex) when (!string.Equals(map, AudioStreamSelector.FirstAudioStream, StringComparison.Ordinal))
            {
                _logger.LogWarning(
                    "Media Transcriber: extracting {Map} failed ({Message}); retrying with the first audio stream",
                    map,
                    ex.Message);

                TryDeleteFile(tempFile);

                await _audioExtractor
                    .ExtractAsync(_mediaEncoder.EncoderPath, request.MediaPath, tempFile, AudioStreamSelector.FirstAudioStream, token)
                    .ConfigureAwait(false);
            }

            var fileName = Path.GetFileNameWithoutExtension(request.MediaPath) + ".flac";
            using var http = _httpClientFactory.CreateClient();
            http.Timeout = Timeout.InfiniteTimeSpan;
            var client = new TranscriberApiClient(http, apiUri, pollInterval);

            string srt;
            try
            {
                await using var audio = File.OpenRead(tempFile);
                var megabytes = new FileInfo(tempFile).Length / (1024d * 1024d);

                var jobId = await client
                    .SubmitAsync(
                        audio,
                        fileName,
                        request.SourceLanguage,
                        config.TranscriptMode,
                        config.WordTimestamps,
                        request.IsTranslation ? request.TargetLanguage : null,
                        token)
                    .ConfigureAwait(false);

                _logger.LogInformation(
                    "Media Transcriber: uploaded {Megabytes:F1} MB ({Path}), job {JobId} queued ({Source} → {Target})",
                    megabytes,
                    request.MediaPath,
                    jobId,
                    request.SourceLanguage,
                    request.TargetLanguage);

                await client.WaitForCompletionAsync(jobId, token).ConfigureAwait(false);
                var variant = request.IsTranslation ? NormalizeTranslationLayout(config.TranslationLayout) : "original";
                srt = await client.DownloadSrtAsync(jobId, variant, token).ConfigureAwait(false);

                if (config.DeleteJobAfterDownload)
                {
                    await client.TryDeleteAsync(jobId).ConfigureAwait(false);
                }
            }
            catch (HttpRequestException ex)
            {
                throw new TranscriberApiException($"Media Transcriber API not reachable at {config.ApiUrl}: {ex.Message}");
            }

            _logger.LogInformation(
                "Media Transcriber: finished {Path} ({Source} → {Target}) in {Elapsed}",
                request.MediaPath,
                request.SourceLanguage,
                request.TargetLanguage,
                stopwatch.Elapsed);

            return srt;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Media Transcriber: transcription of {Path} failed", request.MediaPath);
            throw;
        }
        finally
        {
            try
            {
                if (File.Exists(tempFile))
                {
                    File.Delete(tempFile);
                }
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                _logger.LogWarning(ex, "Media Transcriber: could not delete temporary file {TempFile}", tempFile);
            }
        }
    }

    private void TryDeleteFile(string path)
    {
        try
        {
            if (File.Exists(path))
            {
                File.Delete(path);
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            _logger.LogWarning(ex, "Media Transcriber: could not delete temporary file {TempFile}", path);
        }
    }
}
