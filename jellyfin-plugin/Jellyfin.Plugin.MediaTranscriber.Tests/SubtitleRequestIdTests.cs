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
        var request = new SubtitleRequest("/media/영화/Movie (2020).mkv", "ko", "ko", "kor");

        var id = SubtitleRequestId.Encode(request);

        Assert.Matches(new Regex("^[0-9a-f]+$"), id);
        Assert.True(SubtitleRequestId.TryDecode(id, out var decoded));
        Assert.Equal(request, decoded);
        Assert.False(decoded!.IsTranslation);
    }

    [Fact]
    public void EncodeDecode_RoundTrips_PathContainingUnderscoreAndNewline()
    {
        var request = new SubtitleRequest("/media/My_Movies/weird\nname.mkv", "en", "ko", "kor");

        var id = SubtitleRequestId.Encode(request);

        Assert.Matches(new Regex("^[0-9a-f]+$"), id);
        Assert.True(SubtitleRequestId.TryDecode(id, out var decoded));
        Assert.Equal(request, decoded);
    }

    [Fact]
    public void EncodeDecode_RoundTrips_AutoSource()
    {
        var request = new SubtitleRequest("/media/My_Movies/weird\nname.mkv", "auto", "ko", "kor");

        var id = SubtitleRequestId.Encode(request);

        Assert.Matches(new Regex("^[0-9a-f]+$"), id);
        Assert.True(SubtitleRequestId.TryDecode(id, out var decoded));
        Assert.Equal(request, decoded);
        Assert.True(decoded!.IsTranslation);
    }

    [Fact]
    public void TryDecode_V1Id_UsesModelLanguageAsSourceAndTarget()
    {
        var id = ToHex("v1\nko\nkor\n/media/x.mkv");

        Assert.True(SubtitleRequestId.TryDecode(id, out var decoded));
        Assert.NotNull(decoded);
        Assert.Equal("/media/x.mkv", decoded!.MediaPath);
        Assert.Equal("ko", decoded.SourceLanguage);
        Assert.Equal("ko", decoded.TargetLanguage);
        Assert.Equal("kor", decoded.ThreeLetterLanguage);
        Assert.False(decoded.IsTranslation);
    }

    [Fact]
    public void TryDecode_V1IdWithNewlineInPath_RoundTrips()
    {
        var id = ToHex("v1\nen\neng\n/media/weird\nname.mkv");

        Assert.True(SubtitleRequestId.TryDecode(id, out var decoded));
        Assert.Equal("/media/weird\nname.mkv", decoded!.MediaPath);
        Assert.Equal("en", decoded.SourceLanguage);
        Assert.Equal("en", decoded.TargetLanguage);
    }

    [Theory]
    [InlineData("v2\nde\nko\nkor\n/media/x.mkv")]
    [InlineData("v2\nauto\nde\nkor\n/media/x.mkv")]
    [InlineData("v2\nko\nauto\nkor\n/media/x.mkv")]
    [InlineData("v2\n\nko\nkor\n/media/x.mkv")]
    public void TryDecode_V2_RejectsInvalidSourceOrTarget(string payload)
    {
        Assert.False(SubtitleRequestId.TryDecode(ToHex(payload), out var decoded));
        Assert.Null(decoded);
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
        var id = ToHex("v3\nko\nko\nkor\n/media/x.mkv");
        Assert.False(SubtitleRequestId.TryDecode(id, out _));
    }

    [Fact]
    public void TryDecode_RejectsMalformedV2()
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

        var v2 = ToHex("v2\nko\nko\nkor\n");
        Assert.False(SubtitleRequestId.TryDecode(v2, out _));
    }

    private static string ToHex(string payload) =>
        Convert.ToHexString(Encoding.UTF8.GetBytes(payload)).ToLowerInvariant();
}
