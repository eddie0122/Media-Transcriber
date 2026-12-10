using System;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Xunit;

namespace Jellyfin.Plugin.MediaTranscriber.Tests;

public class TranscriberApiClientTests
{
    private static readonly Uri BaseUri = new("http://192.168.0.119:3562");

    [Fact]
    public async Task SubmitWaitDownload_HappyPath()
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(HttpStatusCode.Accepted, "{\"id\":\"deadbeef\",\"status\":\"queued\",\"error\":null}")
            .Enqueue(HttpStatusCode.OK, "{\"status\":\"queued\"}")
            .Enqueue(HttpStatusCode.OK, "{\"status\":\"processing\"}")
            .Enqueue(HttpStatusCode.OK, "{\"status\":\"completed\",\"error\":null}")
            .Enqueue(_ => new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent("1\n00:00:00,000 --> 00:00:01,000\nHello\n", Encoding.UTF8, "application/x-subrip")
            });

        var client = CreateClient(handler);

        var jobId = await client.SubmitAsync(new MemoryStream(new byte[] { 1, 2, 3 }), "Movie.flac", "ko", "verbatim", true, null, CancellationToken.None);
        await client.WaitForCompletionAsync(jobId, CancellationToken.None);
        var srt = await client.DownloadSrtAsync(jobId, "original", CancellationToken.None);

        Assert.Equal("deadbeef", jobId);
        Assert.Contains("Hello", srt, StringComparison.Ordinal);

        Assert.Equal(5, handler.Requests.Count);
        Assert.Equal(HttpMethod.Post, handler.Requests[0].Method);
        Assert.Equal("http://192.168.0.119:3562/v1/transcriptions", handler.Requests[0].Uri.ToString());

        var body = handler.Requests[0].Body!;
        Assert.Contains("name=file", body, StringComparison.Ordinal);
        Assert.Contains("filename=Movie.flac", body, StringComparison.Ordinal);
        Assert.Contains("audio/flac", body, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("name=language", body, StringComparison.Ordinal);
        Assert.Contains("ko", body, StringComparison.Ordinal);
        Assert.Contains("name=transcript_mode", body, StringComparison.Ordinal);
        Assert.Contains("verbatim", body, StringComparison.Ordinal);
        Assert.Contains("name=word_timestamps", body, StringComparison.Ordinal);
        Assert.Contains("true", body, StringComparison.Ordinal);
        Assert.DoesNotContain("translate_to", body, StringComparison.Ordinal);

        Assert.Equal("http://192.168.0.119:3562/v1/transcriptions/deadbeef", handler.Requests[1].Uri.ToString());
        Assert.Equal(
            "http://192.168.0.119:3562/v1/transcriptions/deadbeef/transcript?format=srt",
            handler.Requests[4].Uri.ToString());
    }

    [Fact]
    public async Task SubmitAsync_TranslateTo_AddsTranslateToField()
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(HttpStatusCode.Accepted, "{\"id\":\"abc\"}");

        var client = CreateClient(handler);

        await client.SubmitAsync(new MemoryStream(new byte[] { 1 }), "M.flac", "en", "verbatim", false, "ko", CancellationToken.None);

        var body = handler.Requests[0].Body!;
        Assert.Contains("name=translate_to", body, StringComparison.Ordinal);
        Assert.Contains("ko", body, StringComparison.Ordinal);
    }

    [Fact]
    public async Task DownloadSrtAsync_Variant_AppendsQueryParameter()
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(HttpStatusCode.OK, "1\n00:00:00,000 --> 00:00:01,000\nHello\n", "application/x-subrip");

        var client = CreateClient(handler);

        await client.DownloadSrtAsync("abc", "bilingual", CancellationToken.None);

        Assert.Equal(
            "http://192.168.0.119:3562/v1/transcriptions/abc/transcript?format=srt&variant=bilingual",
            handler.Requests[0].Uri.ToString());
    }

    [Fact]
    public async Task DownloadSrtAsync_TranslationUnavailable_ThrowsWithDetail()
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(HttpStatusCode.Conflict, "{\"detail\":\"job has no translation\"}");

        var client = CreateClient(handler);

        var ex = await Assert.ThrowsAsync<TranscriberApiException>(() =>
            client.DownloadSrtAsync("abc", "translation", CancellationToken.None));

        Assert.Contains("translation unavailable", ex.Message, StringComparison.Ordinal);
        Assert.Contains("job has no translation", ex.Message, StringComparison.Ordinal);
        Assert.Equal(409, ex.StatusCode);
    }

    [Fact]
    public async Task SubmitAsync_BadRequest_ThrowsWithDetail()
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(HttpStatusCode.UnprocessableEntity, "{\"detail\":\"language must be one of: ko, en, ja, zh, auto\"}");

        var client = CreateClient(handler);

        var ex = await Assert.ThrowsAsync<TranscriberApiException>(() =>
            client.SubmitAsync(new MemoryStream(new byte[] { 1 }), "M.flac", "de", "verbatim", false, null, CancellationToken.None));

        Assert.Contains("language must be one of", ex.Message, StringComparison.Ordinal);
        Assert.Equal(422, ex.StatusCode);
    }

    [Fact]
    public async Task SubmitAsync_NonJsonBody_TruncatesRawBody()
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(HttpStatusCode.BadRequest, new string('x', 900), "text/plain");

        var client = CreateClient(handler);

        var ex = await Assert.ThrowsAsync<TranscriberApiException>(() =>
            client.SubmitAsync(new MemoryStream(new byte[] { 1 }), "M.flac", "ko", "verbatim", false, null, CancellationToken.None));

        Assert.Equal(500, ex.Message.Length);
        Assert.Equal(400, ex.StatusCode);
    }

    [Fact]
    public async Task WaitForCompletionAsync_FailedJob_ThrowsWithApiError()
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(HttpStatusCode.Accepted, "{\"id\":\"abc\"}")
            .Enqueue(HttpStatusCode.OK, "{\"status\":\"failed\",\"error\":\"model crashed\"}");

        var client = CreateClient(handler);

        var jobId = await client.SubmitAsync(new MemoryStream(new byte[] { 1 }), "M.flac", "ko", "verbatim", false, null, CancellationToken.None);

        var ex = await Assert.ThrowsAsync<TranscriberApiException>(() => client.WaitForCompletionAsync(jobId, CancellationToken.None));
        Assert.Contains("model crashed", ex.Message, StringComparison.Ordinal);
    }

    [Fact]
    public async Task WaitForCompletionAsync_UnknownJob_Throws()
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(HttpStatusCode.Accepted, "{\"id\":\"abc\"}")
            .Enqueue(HttpStatusCode.NotFound, "{\"detail\":\"not found\"}");

        var client = CreateClient(handler);

        var jobId = await client.SubmitAsync(new MemoryStream(new byte[] { 1 }), "M.flac", "ko", "verbatim", false, null, CancellationToken.None);

        var ex = await Assert.ThrowsAsync<TranscriberApiException>(() => client.WaitForCompletionAsync(jobId, CancellationToken.None));
        Assert.Contains("no longer exists", ex.Message, StringComparison.Ordinal);
    }

    [Fact]
    public async Task WaitForCompletionAsync_RetriesTransientNetworkErrors()
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(HttpStatusCode.Accepted, "{\"id\":\"abc\"}")
            .Enqueue(_ => throw new HttpRequestException("connection reset"))
            .Enqueue(_ => throw new HttpRequestException("connection reset"))
            .Enqueue(HttpStatusCode.OK, "{\"status\":\"completed\"}");

        var client = CreateClient(handler);

        var jobId = await client.SubmitAsync(new MemoryStream(new byte[] { 1 }), "M.flac", "ko", "verbatim", false, null, CancellationToken.None);
        await client.WaitForCompletionAsync(jobId, CancellationToken.None);
    }

    [Fact]
    public async Task WaitForCompletionAsync_GivesUpAfterFiveTransientFailures()
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(HttpStatusCode.Accepted, "{\"id\":\"abc\"}");

        for (var i = 0; i < 6; i++)
        {
            handler.Enqueue(_ => throw new HttpRequestException("down"));
        }

        var client = CreateClient(handler);

        var jobId = await client.SubmitAsync(new MemoryStream(new byte[] { 1 }), "M.flac", "ko", "verbatim", false, null, CancellationToken.None);
        await Assert.ThrowsAsync<HttpRequestException>(() => client.WaitForCompletionAsync(jobId, CancellationToken.None));
    }

    [Fact]
    public async Task DownloadSrtAsync_EmptyBody_Throws()
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(HttpStatusCode.Accepted, "{\"id\":\"abc\"}")
            .Enqueue(HttpStatusCode.OK, "{\"status\":\"completed\"}")
            .Enqueue(HttpStatusCode.OK, "   ", "application/x-subrip");

        var client = CreateClient(handler);

        var jobId = await client.SubmitAsync(new MemoryStream(new byte[] { 1 }), "M.flac", "ko", "verbatim", false, null, CancellationToken.None);
        await client.WaitForCompletionAsync(jobId, CancellationToken.None);

        var ex = await Assert.ThrowsAsync<TranscriberApiException>(() => client.DownloadSrtAsync(jobId, "original", CancellationToken.None));
        Assert.Contains("empty", ex.Message, StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public async Task TryDeleteAsync_SwallowsErrors()
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(_ => throw new HttpRequestException("down"));

        var client = CreateClient(handler);
        await client.TryDeleteAsync("abc");
    }

    [Theory]
    [InlineData("http://192.168.0.119:3562")]
    [InlineData("http://192.168.0.119:3562/")]
    public async Task BaseUri_WithOrWithoutTrailingSlash_BuildsSameUrls(string baseUri)
    {
        var handler = new FakeHttpMessageHandler()
            .Enqueue(HttpStatusCode.Accepted, "{\"id\":\"abc\"}");

        var client = CreateClient(handler, new Uri(baseUri));
        await client.SubmitAsync(new MemoryStream(new byte[] { 1 }), "M.flac", "ko", "verbatim", false, null, CancellationToken.None);

        Assert.Equal("http://192.168.0.119:3562/v1/transcriptions", handler.Requests[0].Uri.ToString());
    }

    private static TranscriberApiClient CreateClient(FakeHttpMessageHandler handler, Uri? baseUri = null)
    {
        var http = new HttpClient(handler) { Timeout = Timeout.InfiniteTimeSpan };
        return new TranscriberApiClient(http, baseUri ?? BaseUri, TimeSpan.Zero);
    }
}
