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
    /// ffmpeg map for the first audio stream, used when no stream can be selected.
    /// </summary>
    internal const string FirstAudioStream = "0:a:0";

    /// <summary>
    /// Picks the audio stream that best matches the requested model language.
    /// </summary>
    /// <param name="streams">All media streams of the item.</param>
    /// <param name="modelLanguage">Model language (ko/en/ja/zh).</param>
    /// <returns>An ffmpeg <c>-map</c> value, e.g. <c>0:a:1</c>.</returns>
    public static string SelectMap(IEnumerable<MediaStream> streams, string modelLanguage)
        => Select(streams, modelLanguage).Map;

    /// <summary>
    /// Picks the audio stream that best matches the requested model language.
    /// </summary>
    /// <remarks>
    /// Jellyfin's <see cref="MediaStream.Index"/> is not an ffmpeg absolute stream index
    /// (attachments, cover art and external streams shift the numbering), so the map uses
    /// the stream's position among the internal audio streams ordered by index.
    /// </remarks>
    /// <param name="streams">All media streams of the item.</param>
    /// <param name="modelLanguage">Model language (ko/en/ja/zh).</param>
    /// <returns>The ffmpeg <c>-map</c> value and the chosen stream, or <c>null</c> when there is no audio.</returns>
    internal static (string Map, MediaStream? Stream) Select(IEnumerable<MediaStream> streams, string modelLanguage)
    {
        var audio = (streams ?? Array.Empty<MediaStream>())
            .Where(s => s is not null && s.Type == MediaStreamType.Audio && !s.IsExternal)
            .ToList();

        if (audio.Count == 0)
        {
            return (FirstAudioStream, null);
        }

        var match = audio.FirstOrDefault(s => LanguageMap.Matches(s.Language, modelLanguage))
            ?? audio.FirstOrDefault(s => s.IsDefault)
            ?? audio[0];

        var position = audio
            .OrderBy(s => s.Index)
            .ToList()
            .IndexOf(match);

        return (string.Format(CultureInfo.InvariantCulture, "0:a:{0}", position), match);
    }
}
