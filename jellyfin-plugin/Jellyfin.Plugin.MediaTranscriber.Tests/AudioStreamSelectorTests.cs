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

        Assert.Equal("0:2", AudioStreamSelector.SelectMap(streams, "ko"));
    }

    [Fact]
    public void SelectMap_FallsBackToDefaultStream()
    {
        var streams = new[]
        {
            Stream(1, "eng"),
            Stream(3, "jpn", isDefault: true)
        };

        Assert.Equal("0:3", AudioStreamSelector.SelectMap(streams, "ko"));
    }

    [Fact]
    public void SelectMap_FallsBackToFirstStream()
    {
        var streams = new[]
        {
            Stream(4, "eng"),
            Stream(5, "jpn")
        };

        Assert.Equal("0:4", AudioStreamSelector.SelectMap(streams, "ko"));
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

        Assert.Equal("0:2", AudioStreamSelector.SelectMap(streams, "ko"));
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

        Assert.Equal("0:2", AudioStreamSelector.SelectMap(streams, "ko"));
    }

    [Fact]
    public void SelectMap_NoAudioStreams_ReturnsStreamSpecifier()
    {
        Assert.Equal("0:a:0", AudioStreamSelector.SelectMap(Array.Empty<MediaStream>(), "ko"));
    }

    private static MediaStream Stream(int index, string language, bool isDefault = false) => new()
    {
        Type = MediaStreamType.Audio,
        Index = index,
        Language = language,
        IsDefault = isDefault
    };
}
