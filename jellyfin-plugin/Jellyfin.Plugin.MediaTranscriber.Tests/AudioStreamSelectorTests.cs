using System;
using System.Collections.Generic;
using MediaBrowser.Model.Entities;
using Xunit;

namespace Jellyfin.Plugin.MediaTranscriber.Tests;

public class AudioStreamSelectorTests
{
    [Fact]
    public void SelectMap_PrefersLanguageMatch()
    {
        var streams = new[]
        {
            Stream(1, "eng", isDefault: true),
            Stream(2, "kor")
        };

        Assert.Equal("0:a:1", AudioStreamSelector.SelectMap(streams, "ko"));
    }

    [Fact]
    public void SelectMap_FallsBackToDefaultStream()
    {
        var streams = new[]
        {
            Stream(1, "eng"),
            Stream(3, "jpn", isDefault: true)
        };

        Assert.Equal("0:a:1", AudioStreamSelector.SelectMap(streams, "ko"));
    }

    [Fact]
    public void SelectMap_FallsBackToFirstStream()
    {
        var streams = new[]
        {
            Stream(4, "eng"),
            Stream(5, "jpn")
        };

        Assert.Equal("0:a:0", AudioStreamSelector.SelectMap(streams, "ko"));
    }

    [Fact]
    public void SelectMap_SkipsExternalStreams()
    {
        var external = Stream(9, "kor");
        external.IsExternal = true;
        var streams = new[]
        {
            external,
            Stream(2, "eng")
        };

        Assert.Equal("0:a:0", AudioStreamSelector.SelectMap(streams, "ko"));
    }

    [Fact]
    public void SelectMap_SkipsNonAudioStreams()
    {
        var video = new MediaStream { Type = MediaStreamType.Video, Index = 0, IsDefault = true };
        var streams = new[]
        {
            video,
            Stream(2, "kor")
        };

        Assert.Equal("0:a:0", AudioStreamSelector.SelectMap(streams, "ko"));
    }

    [Fact]
    public void SelectMap_NoAudioStreams_ReturnsStreamSpecifier()
    {
        Assert.Equal("0:a:0", AudioStreamSelector.SelectMap(Array.Empty<MediaStream>(), "ko"));
    }

    [Fact]
    public void SelectMap_RealWorldLayout_UsesPositionAmongAudioStreams()
    {
        var video = new MediaStream { Type = MediaStreamType.Video, Index = 0, IsDefault = true };
        var streams = new List<MediaStream>
        {
            video,
            Stream(1, "rus"),
            Stream(2, "rus"),
            Stream(3, "rus"),
            Stream(4, "eng"),
            Stream(5, "ukr"),
            Subtitle(6),
            Subtitle(7),
            Subtitle(8),
            Subtitle(9)
        };

        Assert.Equal("0:a:3", AudioStreamSelector.SelectMap(streams, "en"));
    }

    [Fact]
    public void SelectMap_NonContiguousIndexes_UsesPositionAmongAudioStreams()
    {
        var streams = new[]
        {
            Stream(2, "rus"),
            Stream(5, "rus"),
            Stream(9, "eng")
        };

        Assert.Equal("0:a:2", AudioStreamSelector.SelectMap(streams, "en"));
    }

    [Fact]
    public void SelectMap_ExternalStreamsDoNotShiftPosition()
    {
        var external = Stream(1, "kor");
        external.IsExternal = true;
        var streams = new[]
        {
            external,
            Stream(2, "rus"),
            Stream(5, "eng")
        };

        Assert.Equal("0:a:1", AudioStreamSelector.SelectMap(streams, "en"));
    }

    [Fact]
    public void SelectMap_OrdersByIndexNotInputOrder()
    {
        var streams = new[]
        {
            Stream(9, "eng"),
            Stream(5, "rus"),
            Stream(2, "rus")
        };

        Assert.Equal("0:a:2", AudioStreamSelector.SelectMap(streams, "en"));
    }

    [Fact]
    public void SelectMap_DefaultStreamIsSecondAudio_ReturnsSecondPosition()
    {
        var streams = new[]
        {
            Stream(1, "rus"),
            Stream(2, "eng", isDefault: true)
        };

        Assert.Equal("0:a:1", AudioStreamSelector.SelectMap(streams, "ko"));
    }

    [Fact]
    public void Select_ReturnsChosenStream()
    {
        var english = Stream(4, "eng");
        var streams = new[]
        {
            Stream(1, "rus"),
            english,
            Stream(5, "ukr")
        };

        var (map, stream) = AudioStreamSelector.Select(streams, "en");

        Assert.Equal("0:a:1", map);
        Assert.Same(english, stream);
    }

    private static MediaStream Stream(int index, string language, bool isDefault = false) => new()
    {
        Type = MediaStreamType.Audio,
        Index = index,
        Language = language,
        IsDefault = isDefault
    };

    private static MediaStream Subtitle(int index) => new()
    {
        Type = MediaStreamType.Subtitle,
        Index = index
    };
}
