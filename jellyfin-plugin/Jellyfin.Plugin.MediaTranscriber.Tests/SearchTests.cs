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

        // Default config: the tagged ko track, auto, then en/ja/zh as extra sources.
        Assert.Equal(5, results.Count);

        var result = Assert.Single(results, r => r.AiTranslated != true);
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
                if (key.Contains("|ko|ko|", StringComparison.Ordinal))
                {
                    Assert.Contains("|ko|ko||verbatim|True|", key, StringComparison.Ordinal);
                }

                return true;
            },
            AudioLanguages("kor"));

        var result = Assert.Single(results, r => r.AiTranslated != true);
        Assert.Contains("Ready", result.Comment, StringComparison.Ordinal);
    }

    [Fact]
    public void BuildSearchResults_IdRoundTripsTheMediaPath()
    {
        var request = MakeRequest();

        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), File.Exists, _ => false, AudioLanguages("kor"));

        var result = Assert.Single(results, r => r.AiTranslated != true);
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

        var result = Assert.Single(
            MediaTranscriberSubtitleProvider.BuildSearchResults(
                request,
                new PluginConfiguration { AllowAutomatedSearch = true },
                File.Exists,
                _ => false,
                AudioLanguages("kor")),
            r => r.AiTranslated != true);

        Assert.Contains("AI transcription (ko)", result.Name, StringComparison.Ordinal);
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

        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            request, new PluginConfiguration(), File.Exists, _ => false, AudioLanguages("ko"));

        var result = Assert.Single(results, r => r.AiTranslated != true);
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

        var result = Assert.Single(
            results,
            r => r.Name.Contains("AI translation (en → ko)", StringComparison.Ordinal));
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

        var result = Assert.Single(results, r => r.AiTranslated != true);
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

        Assert.Equal(5, results.Count);
        Assert.Contains("AI translation (en → ko)", results[0].Name, StringComparison.Ordinal);
        Assert.Contains("AI translation (ja → ko)", results[1].Name, StringComparison.Ordinal);
        Assert.Contains("AI auto-detect → ko", results[2].Name, StringComparison.Ordinal);
        Assert.Contains("AI transcription (ko)", results[3].Name, StringComparison.Ordinal);
        Assert.Contains("AI translation (zh → ko)", results[4].Name, StringComparison.Ordinal);

        Assert.True(SubtitleRequestId.TryDecode(results[0].Id, out var english));
        Assert.Equal("en", english!.SourceLanguage);
        Assert.Equal("ko", english.TargetLanguage);

        Assert.True(SubtitleRequestId.TryDecode(results[1].Id, out var japanese));
        Assert.Equal("ja", japanese!.SourceLanguage);
        Assert.Equal("ko", japanese.TargetLanguage);
    }

    [Fact]
    public void BuildSearchResults_UnknownAudioLanguages_OffersAutoThenTranscription()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration(),
            File.Exists,
            _ => false,
            AudioLanguages(new string?[] { null }));

        Assert.Equal(5, results.Count);
        Assert.Contains("AI auto-detect → ko (mixed languages)", results[0].Name, StringComparison.Ordinal);
        Assert.True(results[0].AiTranslated);

        Assert.Contains("AI transcription (ko)", results[1].Name, StringComparison.Ordinal);
        Assert.False(results[1].AiTranslated);

        Assert.True(SubtitleRequestId.TryDecode(results[0].Id, out var decoded));
        Assert.Equal("auto", decoded!.SourceLanguage);
        Assert.Equal("ko", decoded.TargetLanguage);
        Assert.True(decoded.IsTranslation);
    }

    [Fact]
    public void BuildSearchResults_NoAudioStreams_OffersAutoThenTranscription()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration(),
            File.Exists,
            _ => false,
            AudioLanguages());

        Assert.Equal(5, results.Count);
        Assert.Contains("AI auto-detect → ko (mixed languages)", results[0].Name, StringComparison.Ordinal);
        Assert.Contains("AI transcription (ko)", results[1].Name, StringComparison.Ordinal);
    }

    [Fact]
    public void BuildSearchResults_AudioLanguageLookupThrows_TreatedAsUnknown()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration { ShowAllSourceLanguages = false },
            File.Exists,
            _ => false,
            _ => throw new InvalidOperationException("no streams"));

        Assert.Equal(2, results.Count);
        Assert.Contains("AI auto-detect → ko (mixed languages)", results[0].Name, StringComparison.Ordinal);
        Assert.True(results[0].AiTranslated);
        Assert.Contains("AI transcription (ko)", results[1].Name, StringComparison.Ordinal);
        Assert.False(results[1].AiTranslated);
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

        Assert.Contains(keys, key => key.Contains("|en|ko|bilingual|verbatim|True|", StringComparison.Ordinal));
    }

    [Fact]
    public void BuildSearchResults_ShowAllSourceLanguages_OffersEverySourceInOrder()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration(),
            File.Exists,
            _ => false,
            AudioLanguages("eng"));

        Assert.Equal(5, results.Count);

        Assert.Contains("AI translation (en → ko)", results[0].Name, StringComparison.Ordinal);
        Assert.True(results[0].AiTranslated);
        Assert.StartsWith("Audio track: en.", results[0].Comment, StringComparison.Ordinal);

        Assert.Contains("AI auto-detect → ko (mixed languages)", results[1].Name, StringComparison.Ordinal);
        Assert.True(results[1].AiTranslated);

        Assert.Contains("AI transcription (ko)", results[2].Name, StringComparison.Ordinal);
        Assert.False(results[2].AiTranslated);

        Assert.Contains("AI translation (ja → ko)", results[3].Name, StringComparison.Ordinal);
        Assert.True(results[3].AiTranslated);
        Assert.StartsWith("No audio track is tagged ja", results[3].Comment, StringComparison.Ordinal);

        Assert.Contains("AI translation (zh → ko)", results[4].Name, StringComparison.Ordinal);
        Assert.True(results[4].AiTranslated);

        var expected = new (string Source, string Target)[]
        {
            ("en", "ko"),
            ("auto", "ko"),
            ("ko", "ko"),
            ("ja", "ko"),
            ("zh", "ko")
        };
        for (var i = 0; i < expected.Length; i++)
        {
            Assert.True(SubtitleRequestId.TryDecode(results[i].Id, out var decoded));
            Assert.Equal(expected[i].Source, decoded!.SourceLanguage);
            Assert.Equal(expected[i].Target, decoded.TargetLanguage);
        }
    }

    [Fact]
    public void BuildSearchResults_ShowAllSourceLanguages_TargetFirstWhenTagged()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("eng"),
            new PluginConfiguration(),
            File.Exists,
            _ => false,
            AudioLanguages("eng"));

        Assert.Equal(5, results.Count);

        Assert.Contains("AI transcription (en)", results[0].Name, StringComparison.Ordinal);
        Assert.False(results[0].AiTranslated);

        Assert.Contains("AI auto-detect → en (mixed languages)", results[1].Name, StringComparison.Ordinal);
        Assert.True(results[1].AiTranslated);

        Assert.Contains("AI translation (ko → en)", results[2].Name, StringComparison.Ordinal);
        Assert.Contains("AI translation (ja → en)", results[3].Name, StringComparison.Ordinal);
        Assert.Contains("AI translation (zh → en)", results[4].Name, StringComparison.Ordinal);

        Assert.True(SubtitleRequestId.TryDecode(results[0].Id, out var decoded));
        Assert.Equal("en", decoded!.SourceLanguage);
        Assert.Equal("en", decoded.TargetLanguage);
        Assert.False(decoded.IsTranslation);
    }

    [Fact]
    public void BuildSearchResults_ShowAllSourceLanguagesDisabled_OffersTaggedSourcesAndAuto()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration { ShowAllSourceLanguages = false },
            File.Exists,
            _ => false,
            AudioLanguages("eng", "jpn", "rus"));

        Assert.Equal(3, results.Count);
        Assert.Contains("AI translation (en → ko)", results[0].Name, StringComparison.Ordinal);
        Assert.Contains("AI translation (ja → ko)", results[1].Name, StringComparison.Ordinal);
        Assert.Contains("AI auto-detect → ko (mixed languages)", results[2].Name, StringComparison.Ordinal);
        Assert.All(results, r => Assert.True(r.AiTranslated));
    }

    [Fact]
    public void BuildSearchResults_ShowAllSourceLanguagesDisabled_UnknownAudio_OffersAutoThenTranscription()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration { ShowAllSourceLanguages = false },
            File.Exists,
            _ => false,
            AudioLanguages(new string?[] { null }));

        Assert.Equal(2, results.Count);
        Assert.Contains("AI auto-detect → ko (mixed languages)", results[0].Name, StringComparison.Ordinal);
        Assert.True(results[0].AiTranslated);
        Assert.Contains("AI transcription (ko)", results[1].Name, StringComparison.Ordinal);
        Assert.False(results[1].AiTranslated);

        Assert.True(SubtitleRequestId.TryDecode(results[0].Id, out var auto));
        Assert.Equal("auto", auto!.SourceLanguage);
        Assert.Equal("ko", auto.TargetLanguage);
    }

    [Fact]
    public void BuildSearchResults_AutoResult_CommentMentionsDetection()
    {
        var results = MediaTranscriberSubtitleProvider.BuildSearchResults(
            MakeRequest("kor"),
            new PluginConfiguration(),
            File.Exists,
            _ => false,
            AudioLanguages("eng"));

        var result = Assert.Single(
            results,
            r => r.Name.Contains("AI auto-detect", StringComparison.Ordinal));
        Assert.Contains("Detects the spoken language", result.Comment, StringComparison.Ordinal);
        Assert.Contains("lines already in ko are kept", result.Comment, StringComparison.Ordinal);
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
