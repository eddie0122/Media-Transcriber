using System;
using System.Text;
using System.Text.RegularExpressions;
using Xunit;

namespace Jellyfin.Plugin.MediaTranscriber.Tests;

public class SubtitleRequestIdTests
{
    [Fact]
    public void EncodeDecode_RoundTrips_NonAsciiPath()
    {
        var request = new SubtitleRequest("/media/영화/Movie (2020).mkv", "ko", "kor");

        var id = SubtitleRequestId.Encode(request);

        Assert.Matches(new Regex("^[0-9a-f]+$"), id);
        Assert.True(SubtitleRequestId.TryDecode(id, out var decoded));
        Assert.Equal(request, decoded);
    }

    [Fact]
    public void EncodeDecode_RoundTrips_PathContainingUnderscoreAndNewline()
    {
        var request = new SubtitleRequest("/media/My_Movies/weird\nname.mkv", "en", "eng");

        var id = SubtitleRequestId.Encode(request);

        Assert.Matches(new Regex("^[0-9a-f]+$"), id);
        Assert.True(SubtitleRequestId.TryDecode(id, out var decoded));
        Assert.Equal(request, decoded);
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("abc")]
    [InlineData("zz")]
    [InlineData("zz00aa")]
    public void TryDecode_RejectsInvalidHex(string? id)
    {
        Assert.False(SubtitleRequestId.TryDecode(id, out var decoded));
        Assert.Null(decoded);
    }

    [Fact]
    public void TryDecode_RejectsInvalidUtf8()
    {
        Assert.False(SubtitleRequestId.TryDecode("fffe", out _));
    }

    [Fact]
    public void TryDecode_RejectsUnknownVersion()
    {
        var id = ToHex("v2\nko\nkor\n/media/x.mkv");
        Assert.False(SubtitleRequestId.TryDecode(id, out _));
    }

    [Fact]
    public void TryDecode_RejectsUnsupportedLanguage()
    {
        var id = ToHex("v1\nde\nkor\n/media/x.mkv");
        Assert.False(SubtitleRequestId.TryDecode(id, out _));
    }

    [Fact]
    public void TryDecode_RejectsMissingParts()
    {
        var id = ToHex("v1\nko\nkor");
        Assert.False(SubtitleRequestId.TryDecode(id, out _));
    }

    [Fact]
    public void TryDecode_RejectsEmptyPath()
    {
        var id = ToHex("v1\nko\nkor\n");
        Assert.False(SubtitleRequestId.TryDecode(id, out _));
    }

    private static string ToHex(string payload) =>
        Convert.ToHexString(Encoding.UTF8.GetBytes(payload)).ToLowerInvariant();
}
