using System;
using System.Collections.Generic;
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
            _ => false,
            AudioLanguages("kor"));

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
                Assert.Contains("|ko|ko||verbatim|True|", key, StringComparison.Ordinal);
                return true;
            },
            AudioLanguages("kor"));

        var result = Assert.Single(results);
        Assert.Contains("Ready", result.Comment, StringComparison.Ordinal);
    }

    [Fact]
    public void BuildSearchResults_IdRoundTripsTheMediaPath()
    {
        var request = MakeRequest();

        var result = Assert.Single(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), File.Exists, _ => false, AudioLanguages("kor")));

        Assert.True(SubtitleRequestId.TryDecode(result.Id, out var decoded));
        Assert.Equal(_mediaFile, decoded!.MediaPath);
        Assert.Equal("ko", decoded.SourceLanguage);
        Assert.Equal("ko", decoded.TargetLanguage);
        Assert.Equal("kor", decoded.ThreeLetterLanguage);
        Assert.False(decoded.IsTranslation);
    }

    [Fact]
    public void BuildSearchResults_AutomatedSearchDisabled_ReturnsNothing()
    {
        var request = MakeRequest();
        request.IsAutomated = true;

        Assert.Empty(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request,
            new PluginConfiguration { AllowAutomatedSearch = false },
            File.Exists,
            _ => false,
            AudioLanguages("kor")));
    }

    [Fact]
    public void BuildSearchResults_AutomatedSearchEnabled_ReturnsResult()
    {
        var request = MakeRequest();
        request.IsAutomated = true;

        Assert.Single(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request,
            new PluginConfiguration { AllowAutomatedSearch = true },
            File.Exists,
            _ => false,
            AudioLanguages("kor")));
    }

    [Theory]
    [InlineData("deu", "de")]
    [InlineData("", "")]
    [InlineData(null, null)]
    public void BuildSearchResults_UnsupportedLanguage_ReturnsNothing(string? language, string? twoLetter)
    {
        var request = MakeRequest(language, twoLetter);

        Assert.Empty(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), File.Exists, _ => false, AudioLanguages("kor")));
    }

    [Fact]
    public void BuildSearchResults_MissingFile_ReturnsNothing()
    {
        var request = MakeRequest();
        request.MediaPath = _mediaFile + ".missing";

        Assert.Empty(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), File.Exists, _ => false, AudioLanguages("kor")));
    }

    [Fact]
    public void BuildSearchResults_EmptyMediaPath_ReturnsNothing()
    {
        var request = MakeRequest();
        request.MediaPath = string.Empty;

        Assert.Empty(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), _ => true, _ => false, AudioLanguages("kor")));
    }

    [Theory]
    [InlineData("")]
    [InlineData("not a url")]
    [InlineData("ftp://192.168.0.119:3562")]
    [InlineData("192.168.0.119:3562")]
    public void BuildSearchResults_InvalidApiUrl_ReturnsNothing(string apiUrl)
    {
        Assert.Empty(MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest(),
            new PluginConfiguration { ApiUrl = apiUrl },
            File.Exists,
            _ => false,
            AudioLanguages("kor")));
    }

    [Fact]
    public void BuildSearchResults_UnsupportedContentType_ReturnsNothing()
    {
        var request = MakeRequest();
        request.ContentType = (VideoContentType)999;

        Assert.Empty(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), File.Exists, _ => false, AudioLanguages("kor")));
    }

    [Fact]
    public void BuildSearchResults_TwoLetterLanguageOnly_Works()
    {
        var request = MakeRequest("ko", null);

        var result = Assert.Single(MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), File.Exists, _ => false, AudioLanguages("ko")));
        Assert.Contains("(ko)", result.Name, StringComparison.Ordinal);
    }

    [Fact]
    public void BuildSearchResults_AudioLanguageDifferentFromRequest_OffersTranslation()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration(),
            File.Exists,
            _ => false,
            AudioLanguages("eng"));

        var result = Assert.Single(results);
        Assert.Contains("AI translation (en → ko)", result.Name, StringComparison.Ordinal);
        Assert.Equal("Cohere Transcribe 2 + LLM", result.Author);
        Assert.Equal("srt", result.Format);
        Assert.Equal("kor", result.ThreeLetterISOLanguageName);
        Assert.True(result.AiTranslated);
        Assert.True(result.MachineTranslated);
        Assert.True(result.IsHashMatch);

        Assert.True(SubtitleRequestId.TryDecode(result.Id, out var decoded));
        Assert.Equal("en", decoded!.SourceLanguage);
        Assert.Equal("ko", decoded.TargetLanguage);
        Assert.True(decoded.IsTranslation);
    }

    [Fact]
    public void BuildSearchResults_AudioLanguageMatchesRequest_OffersTranscriptionOnly()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("eng"),
            new PluginConfiguration(),
            File.Exists,
            _ => false,
            AudioLanguages("eng"));

        var result = Assert.Single(results);
        Assert.Contains("AI transcription (en)", result.Name, StringComparison.Ordinal);
        Assert.False(result.AiTranslated);
        Assert.False(result.MachineTranslated);
    }

    [Fact]
    public void BuildSearchResults_MultipleAudioLanguages_OffersOneTranslationEach()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration(),
            File.Exists,
            _ => false,
            AudioLanguages("eng", "rus", "jpn"));

        Assert.Equal(2, results.Count);
        Assert.Contains("AI translation (en → ko)", results[0].Name, StringComparison.Ordinal);
        Assert.Contains("AI translation (ja → ko)", results[1].Name, StringComparison.Ordinal);

        Assert.True(SubtitleRequestId.TryDecode(results[0].Id, out var english));
        Assert.Equal("en", english!.SourceLanguage);
        Assert.Equal("ko", english.TargetLanguage);

        Assert.True(SubtitleRequestId.TryDecode(results[1].Id, out var japanese));
        Assert.Equal("ja", japanese!.SourceLanguage);
        Assert.Equal("ko", japanese.TargetLanguage);
    }

    [Fact]
    public void BuildSearchResults_UnknownAudioLanguages_OffersTranscriptionAndAutoTranslation()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration(),
            File.Exists,
            _ => false,
            AudioLanguages(new string?[] { null }));

        Assert.Equal(2, results.Count);
        Assert.Contains("AI transcription (ko)", results[0].Name, StringComparison.Ordinal);
        Assert.False(results[0].AiTranslated);

        Assert.Contains("AI translation (auto → ko)", results[1].Name, StringComparison.Ordinal);
        Assert.True(results[1].AiTranslated);

        Assert.True(SubtitleRequestId.TryDecode(results[1].Id, out var decoded));
        Assert.Equal("auto", decoded!.SourceLanguage);
        Assert.Equal("ko", decoded.TargetLanguage);
        Assert.True(decoded.IsTranslation);
    }

    [Fact]
    public void BuildSearchResults_NoAudioStreams_OffersTranscriptionAndAutoTranslation()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration(),
            File.Exists,
            _ => false,
            AudioLanguages());

        Assert.Equal(2, results.Count);
        Assert.Contains("AI transcription (ko)", results[0].Name, StringComparison.Ordinal);
        Assert.Contains("AI translation (auto → ko)", results[1].Name, StringComparison.Ordinal);
    }

    [Fact]
    public void BuildSearchResults_AudioLanguageLookupThrows_TreatedAsUnknown()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration(),
            File.Exists,
            _ => false,
            _ => throw new InvalidOperationException("no streams"));

        Assert.Equal(2, results.Count);
        Assert.Contains("AI transcription (ko)", results[0].Name, StringComparison.Ordinal);
        Assert.Contains("AI translation (auto → ko)", results[1].Name, StringComparison.Ordinal);
    }

    [Fact]
    public void BuildSearchResults_TranslationKeyIncludesSourceTargetAndLayout()
    {
        var keys = new List<string>();

        MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration { TranslationLayout = "bilingual" },
            File.Exists,
            key =>
            {
                keys.Add(key);
                return false;
            },
            AudioLanguages("eng"));

        var key = Assert.Single(keys);
        Assert.Contains("|en|ko|bilingual|verbatim|True|", key, StringComparison.Ordinal);
    }

    private static Func<string, IReadOnlyList<string?>> AudioLanguages(params string?[] languages) =>
        _ => languages;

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
