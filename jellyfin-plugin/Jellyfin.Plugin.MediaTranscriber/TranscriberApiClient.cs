using System;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace Jellyfin.Plugin.MediaTranscriber;

/// <summary>
/// Thin client for the Media Transcriber API.
/// </summary>
public sealed class TranscriberApiClient
{
    private static readonly TimeSpan RequestTimeout = TimeSpan.FromSeconds(30);
    private static readonly TimeSpan DeleteTimeout = TimeSpan.FromSeconds(10);
    private const int MaxTransientFailures = 5;

    private readonly HttpClient _http;
    private readonly Uri _baseUri;
    private readonly TimeSpan _pollInterval;

    /// <summary>
    /// Initializes a new instance of the <see cref="TranscriberApiClient"/> class.
    /// </summary>
    /// <param name="http">The HTTP client to use. Its timeout should be infinite.</param>
    /// <param name="baseUri">API base URL.</param>
    /// <param name="pollInterval">Delay between status polls.</param>
    public TranscriberApiClient(HttpClient http, Uri baseUri, TimeSpan pollInterval)
    {
        _http = http ?? throw new ArgumentNullException(nameof(http));
        _baseUri = baseUri ?? throw new ArgumentNullException(nameof(baseUri));
        _pollInterval = pollInterval;
    }

    /// <summary>
    /// Uploads a media file and queues a transcription job.
    /// </summary>
    /// <returns>The job id.</returns>
    public async Task<string> SubmitAsync(
        Stream audio,
        string fileName,
        string language,
        string transcriptMode,
        bool wordTimestamps,
        string? translateTo,
        CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(audio);

        using var form = new MultipartFormDataContent();
        var fileContent = new StreamContent(audio);
        fileContent.Headers.ContentType = new MediaTypeHeaderValue("audio/flac");
        form.Add(fileContent, "file", fileName);
        form.Add(new StringContent(language, Encoding.UTF8), "language");
        form.Add(new StringContent(transcriptMode, Encoding.UTF8), "transcript_mode");
        form.Add(new StringContent(wordTimestamps ? "true" : "false", Encoding.UTF8), "word_timestamps");
        if (!string.IsNullOrEmpty(translateTo))
        {
            form.Add(new StringContent(translateTo, Encoding.UTF8), "translate_to");
        }

        var (statusCode, body) = await SendAsync(HttpMethod.Post, "v1/transcriptions", form, ct).ConfigureAwait(false);

        if (!IsSuccess(statusCode))
        {
            throw CreateException(statusCode, body, "submitting the transcription job failed");
        }

        using var document = JsonDocument.Parse(body);
        if (!document.RootElement.TryGetProperty("id", out var idElement)
            || idElement.ValueKind != JsonValueKind.String
            || string.IsNullOrWhiteSpace(idElement.GetString()))
        {
            throw new TranscriberApiException("the API did not return a job id", (int)statusCode);
        }

        return idElement.GetString()!;
    }

    /// <summary>
    /// Polls a job until it completed.
    /// </summary>
    /// <param name="jobId">Job id returned by <see cref="SubmitAsync"/>.</param>
    /// <param name="ct">Cancellation token.</param>
    public async Task WaitForCompletionAsync(string jobId, CancellationToken ct)
    {
        var transientFailures = 0;

        while (true)
        {
            try
            {
                var (statusCode, body) = await SendAsync(
                    HttpMethod.Get,
                    "v1/transcriptions/" + Uri.EscapeDataString(jobId),
                    content: null,
                    ct,
                    perRequestTimeout: RequestTimeout).ConfigureAwait(false);

                if (statusCode == HttpStatusCode.NotFound)
                {
                    throw new TranscriberApiException($"job {jobId} no longer exists", (int)statusCode);
                }

                if (!IsSuccess(statusCode))
                {
                    throw CreateException(statusCode, body, $"polling job {jobId} failed");
                }

                using var document = JsonDocument.Parse(body);
                var root = document.RootElement;
                var status = root.TryGetProperty("status", out var statusElement) ? statusElement.GetString() : null;

                if (string.Equals(status, "completed", StringComparison.OrdinalIgnoreCase))
                {
                    return;
                }

                if (string.Equals(status, "failed", StringComparison.OrdinalIgnoreCase))
                {
                    var error = root.TryGetProperty("error", out var errorElement) && errorElement.ValueKind == JsonValueKind.String
                        ? errorElement.GetString()
                        : null;
                    throw new TranscriberApiException($"transcription failed: {error ?? "unknown error"}");
                }

                transientFailures = 0;
            }
            catch (HttpRequestException) when (transientFailures < MaxTransientFailures)
            {
                transientFailures++;
            }
            catch (OperationCanceledException) when (!ct.IsCancellationRequested && transientFailures < MaxTransientFailures)
            {
                // A hung poll hit the per-request timeout; try again unless the caller gave up.
                transientFailures++;
            }

            await Task.Delay(_pollInterval, ct).ConfigureAwait(false);
        }
    }

    /// <summary>
    /// Downloads the finished transcript as SRT.
    /// </summary>
    /// <param name="jobId">Job id.</param>
    /// <param name="variant">Transcript variant: <c>original</c>, <c>translation</c> or <c>bilingual</c>.</param>
    /// <param name="ct">Cancellation token.</param>
    /// <returns>The SRT document.</returns>
    public async Task<string> DownloadSrtAsync(string jobId, string variant, CancellationToken ct)
    {
        var path = "v1/transcriptions/" + Uri.EscapeDataString(jobId) + "/transcript?format=srt";
        if (!string.Equals(variant, "original", StringComparison.Ordinal))
        {
            path += "&variant=" + Uri.EscapeDataString(variant);
        }

        var (statusCode, body) = await SendAsync(
            HttpMethod.Get,
            path,
            content: null,
            ct,
            perRequestTimeout: RequestTimeout).ConfigureAwait(false);

        // The API serves UTF-8; force UTF-8 decoding regardless of the response charset.
        var srt = body;
        if (statusCode == HttpStatusCode.Conflict)
        {
            var detail = TryReadDetail(srt) ?? (string.IsNullOrWhiteSpace(srt) ? "no detail" : Truncate(srt, 500));
            throw new TranscriberApiException($"translation unavailable: {detail}", (int)statusCode);
        }

        if (!IsSuccess(statusCode))
        {
            throw CreateException(statusCode, srt, $"downloading the transcript of job {jobId} failed");
        }

        if (string.IsNullOrWhiteSpace(srt))
        {
            throw new TranscriberApiException("the transcript is empty, no speech detected?");
        }

        return srt;
    }

    /// <summary>
    /// Deletes a job. Best effort: never throws.
    /// </summary>
    /// <param name="jobId">Job id.</param>
    public async Task TryDeleteAsync(string jobId)
    {
        try
        {
            using var timeout = new CancellationTokenSource(DeleteTimeout);
            await SendAsync(
                HttpMethod.Delete,
                "v1/transcriptions/" + Uri.EscapeDataString(jobId),
                content: null,
                timeout.Token).ConfigureAwait(false);
        }
        catch (Exception)
        {
            // Best effort only.
        }
    }

    private async Task<(HttpStatusCode StatusCode, string Body)> SendAsync(
        HttpMethod method,
        string relativePath,
        HttpContent? content,
        CancellationToken ct,
        TimeSpan? perRequestTimeout = null)
    {
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(ct);
        if (perRequestTimeout is { } limit)
        {
            timeout.CancelAfter(limit);
        }

        using var request = new HttpRequestMessage(method, BuildUri(relativePath)) { Content = content };
        using var response = await _http
            .SendAsync(request, HttpCompletionOption.ResponseHeadersRead, timeout.Token)
            .ConfigureAwait(false);

        // Read the body while the per-request timeout is still armed.
        var bytes = await response.Content.ReadAsByteArrayAsync(timeout.Token).ConfigureAwait(false);
        return (response.StatusCode, Encoding.UTF8.GetString(bytes));
    }

    private static bool IsSuccess(HttpStatusCode statusCode) => (int)statusCode is >= 200 and <= 299;

    private Uri BuildUri(string relativePath)
    {
        return new Uri(_baseUri.ToString().TrimEnd('/') + "/" + relativePath.TrimStart('/'));
    }

    private static TranscriberApiException CreateException(HttpStatusCode statusCode, string body, string prefix)
    {
        var detail = TryReadDetail(body);
        var message = detail ?? (string.IsNullOrEmpty(body) ? prefix : Truncate(body, 500));
        return new TranscriberApiException(message, (int)statusCode);
    }

    private static string? TryReadDetail(string body)
    {
        if (string.IsNullOrWhiteSpace(body))
        {
            return null;
        }

        try
        {
            using var document = JsonDocument.Parse(body);
            if (document.RootElement.ValueKind == JsonValueKind.Object
                && document.RootElement.TryGetProperty("detail", out var detail))
            {
                return detail.ValueKind == JsonValueKind.String
                    ? detail.GetString()
                    : detail.ToString();
            }
        }
        catch (JsonException)
        {
            // Not JSON: fall back to the raw body.
        }

        return null;
    }

    private static string Truncate(string value, int maxLength)
    {
        return value.Length <= maxLength ? value : value[..maxLength];
    }
}

/// <summary>
/// Raised when the Media Transcriber API refuses or fails a request.
/// </summary>
public sealed class TranscriberApiException : Exception
{
    /// <summary>
    /// Initializes a new instance of the <see cref="TranscriberApiException"/> class.
    /// </summary>
    /// <param name="message">Error message.</param>
    /// <param name="statusCode">Optional HTTP status code.</param>
    public TranscriberApiException(string message, int? statusCode = null)
        : base(message)
    {
        StatusCode = statusCode;
    }

    /// <summary>
    /// Gets the HTTP status code, when the failure came from an HTTP response.
    /// </summary>
    public int? StatusCode { get; }
}
