using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using MediaBrowser.Model.Entities;

namespace Jellyfin.Plugin.MediaTranscriber;

/// <summary>
/// Chooses which audio stream ffmpeg should extract.
/// </summary>
internal static class AudioStreamSelector
{
    /// <summary>
    /// Picks the audio stream that best matches the requested model language.
    /// </summary>
    /// <param name="streams">All media streams of the item.</param>
    /// <param name="modelLanguage">Model language (ko/en/ja/zh).</param>
    /// <returns>An ffmpeg <c>-map</c> value, e.g. <c>0:1</c>.</returns>
    public static string SelectMap(IEnumerable<MediaStream> streams, string modelLanguage)
    {
        var audio = (streams ?? Array.Empty<MediaStream>())
            .Where(s => s is not null && s.Type == MediaStreamType.Audio && !s.IsExternal)
            .ToList();

        if (audio.Count == 0)
        {
            return "0:a:0";
        }

        var match = audio.FirstOrDefault(s => LanguageMap.Matches(s.Language, modelLanguage))
            ?? audio.FirstOrDefault(s => s.IsDefault)
            ?? audio[0];

        return string.Format(CultureInfo.InvariantCulture, "0:{0}", match.Index);
    }
}
