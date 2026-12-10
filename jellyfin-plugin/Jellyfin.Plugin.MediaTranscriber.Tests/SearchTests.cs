using System;
using System.IO;
using System.Text.RegularExpressions;
using Jellyfin.Plugin.MediaTranscriber.Configuration;
using MediaBrowser.Controller.Providers;
using MediaBrowser.Controller.Subtitles;
using Xunit;

namespace Jellyfin.Plugin.MediaTranscriber.Tests;

public class SearchTests : IDisposable
{
    private readonly string _mediaFile;

    public SearchTests()
    {
        _mediaFile = Path.Combine(Path.GetTempPath(), "mediatranscriber-search-" + Guid.NewGuid().ToString("N") + ".mkv");
        File.WriteAllText(_mediaFile, "not really a video");
    }

    public void Dispose()
    {
        if (File.Exists(_mediaFile))
        {
            File.Delete(_mediaFile);
        }
    }

    [Fact]
    public void BuildSearchResults_HappyPath_ReturnsOneReadyResult()
    {
        var request = MakeRequest();

        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            request,
            new PluginConfiguration(),
            File.Exists,
            _ => false);

        var result = Assert.Single(results);
        Assert.Matches(new Regex("^[0-9a-f]+$"), result.Id);
        Assert.Equal("Media Transcriber", result.ProviderName);
        Assert.Equal("srt", result.Format);
        Assert.Equal("kor", result.ThreeLetterISOLanguageName);
        Assert.Contains("AI transcription (ko)", result.Name, StringComparison.Ordinal);
        Assert.Contains("Generated on demand", result.Comment, StringComparison.Ordinal);
        Assert.True(result.IsHashMatch);
        Assert.False(result.AiTranslated);
        Assert.False(result.MachineTranslated);
        Assert.NotNull(result.DateCreated);
    }

    [Fact]
    public void BuildSearchResults_ReadyResult_HasReadyComment()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest(),
            new PluginConfiguration(),
            File.Exists,
            key =>
            {
                Assert.Contains("|ko|verbatim|True|", key, StringComparison.Ordinal);
                return true;
            });

        var result = Assert.Single(results);
        Assert.Contains("Ready", result.Comment, StringComparison.Ordinal);
    }

    [Fact]
    public void BuildSearchResults_IdRoundTripsTheMediaPath()
    {
        var request = MakeRequest();

        var result = Assert.Single(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), File.Exists, _ => false));

        Assert.True(SubtitleRequestId.TryDecode(result.Id, out var decoded));
        Assert.Equal(_mediaFile, decoded!.MediaPath);
        Assert.Equal("ko", decoded.ModelLanguage);
        Assert.Equal("kor", decoded.ThreeLetterLanguage);
    }

    [Fact]
    public void BuildSearchResults_AutomatedSearchDisabled_ReturnsNothing()
    {
        var request = MakeRequest();
        request.IsAutomated = true;

        Assert.Empty(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration { AllowAutomatedSearch = false }, File.Exists, _ => false));
    }

    [Fact]
    public void BuildSearchResults_AutomatedSearchEnabled_ReturnsResult()
    {
        var request = MakeRequest();
        request.IsAutomated = true;

        Assert.Single(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration { AllowAutomatedSearch = true }, File.Exists, _ => false));
    }

    [Theory]
    [InlineData("deu", "de")]
    [InlineData("", "")]
    [InlineData(null, null)]
    public void BuildSearchResults_UnsupportedLanguage_ReturnsNothing(string? language, string? twoLetter)
    {
        var request = MakeRequest(language, twoLetter);

        Assert.Empty(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), File.Exists, _ => false));
    }

    [Fact]
    public void BuildSearchResults_MissingFile_ReturnsNothing()
    {
        var request = MakeRequest();
        request.MediaPath = _mediaFile + ".missing";

        Assert.Empty(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), File.Exists, _ => false));
    }

    [Fact]
    public void BuildSearchResults_EmptyMediaPath_ReturnsNothing()
    {
        var request = MakeRequest();
        request.MediaPath = string.Empty;

        Assert.Empty(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), _ => true, _ => false));
    }

    [Theory]
    [InlineData("")]
    [InlineData("not a url")]
    [InlineData("ftp://192.168.0.119:3562")]
    [InlineData("192.168.0.119:3562")]
    public void BuildSearchResults_InvalidApiUrl_ReturnsNothing(string apiUrl)
    {
        Assert.Empty(MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest(), new PluginConfiguration { ApiUrl = apiUrl }, File.Exists, _ => false));
    }

    [Fact]
    public void BuildSearchResults_UnsupportedContentType_ReturnsNothing()
    {
        var request = MakeRequest();
        request.ContentType = (VideoContentType)999;

        Assert.Empty(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), File.Exists, _ => false));
    }

    [Fact]
    public void BuildSearchResults_TwoLetterLanguageOnly_Works()
    {
        var request = MakeRequest("ko", null);

        var result = Assert.Single(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), File.Exists, _ => false));
        Assert.Contains("(ko)", result.Name, StringComparison.Ordinal);
    }

    private SubtitleSearchRequest MakeRequest(string? language = "kor", string? twoLetter = null) => new()
    {
        Language = language!,
        TwoLetterISOLanguageName = twoLetter,
        ContentType = VideoContentType.Movie,
        MediaPath = _mediaFile,
        Name = "Movie",
        IsAutomated = false
    };
}
