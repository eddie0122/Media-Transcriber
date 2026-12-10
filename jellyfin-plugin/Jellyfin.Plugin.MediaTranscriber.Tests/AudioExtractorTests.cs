using System;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using Xunit;

namespace Jellyfin.Plugin.MediaTranscriber.Tests;

public class AudioExtractorTests
{
    [Fact]
    public void BuildArguments_ReturnsExactList()
    {
        var expected = new[]
        {
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            "/media/Movie.mkv",
            "-map",
            "0:1",
            "-vn",
            "-sn",
            "-dn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "flac",
            "/tmp/out.flac"
        };

        Assert.Equal(expected, AudioExtractor.BuildArguments("/media/Movie.mkv", "/tmp/out.flac", "0:1"));
    }

    [Fact]
    public async Task ExtractAsync_ThrowsWhenFfmpegPathIsEmpty()
    {
        var ex = await Assert.ThrowsAsync<InvalidOperationException>(() =>
            new AudioExtractor().ExtractAsync("", "in.mkv", "out.flac", "0:a:0", CancellationToken.None));

        Assert.Contains("Jellyfin's ffmpeg path is not configured", ex.Message, StringComparison.Ordinal);
    }

    [Fact]
    public async Task ExtractAsync_ThrowsWhenFfmpegIsMissing()
    {
        var missing = Path.Combine(Path.GetTempPath(), "no-such-ffmpeg-" + Guid.NewGuid().ToString("N"));

        await Assert.ThrowsAsync<InvalidOperationException>(() =>
            new AudioExtractor().ExtractAsync(missing, "in.mkv", "out.flac", "0:a:0", CancellationToken.None));
    }
}
