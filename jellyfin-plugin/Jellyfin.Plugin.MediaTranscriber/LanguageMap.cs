using System;

namespace Jellyfin.Plugin.MediaTranscriber;

/// <summary>
/// Maps ISO 639-2/639-1 language codes to the language codes accepted by the
/// Media Transcriber API (ko, en, ja, zh).
/// </summary>
internal static class LanguageMap
{
    /// <summary>
    /// Resolves a model language from a three-letter and/or two-letter code.
    /// </summary>
    /// <param name="threeLetter">ISO 639-2 code, e.g. <c>kor</c>.</param>
    /// <param name="twoLetter">ISO 639-1 code, e.g. <c>ko</c>.</param>
    /// <returns>A model language, or <c>null</c> when unsupported.</returns>
    public static string? ToModelLanguage(string? threeLetter, string? twoLetter)
    {
        return MapCode(threeLetter) ?? MapCode(twoLetter);
    }

    /// <summary>
    /// Returns whether an audio stream language matches a model language.
    /// </summary>
    /// <param name="streamLanguage">The stream's language code.</param>
    /// <param name="modelLanguage">A model language (ko/en/ja/zh).</param>
    public static bool Matches(string? streamLanguage, string modelLanguage)
    {
        return modelLanguage is not null
            && string.Equals(ToModelLanguage(streamLanguage, streamLanguage), modelLanguage, StringComparison.OrdinalIgnoreCase);
    }

    private static string? MapCode(string? code)
    {
        if (string.IsNullOrWhiteSpace(code))
        {
            return null;
        }

        return code.Trim().ToLowerInvariant() switch
        {
            "kor" or "ko" => "ko",
            "eng" or "en" => "en",
            "jpn" or "ja" => "ja",
            "chi" or "zho" or "zh" => "zh",
            _ => null
        };
    }
}
