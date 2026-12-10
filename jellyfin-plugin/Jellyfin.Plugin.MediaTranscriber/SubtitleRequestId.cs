using System;
using System.Text;

namespace Jellyfin.Plugin.MediaTranscriber;

/// <summary>
/// Everything needed to transcribe (and optionally translate) one media file.
/// </summary>
/// <param name="MediaPath">Absolute path of the media file on the Jellyfin host.</param>
/// <param name="SourceLanguage">Source language: ko/en/ja/zh/auto.</param>
/// <param name="TargetLanguage">Target language: ko/en/ja/zh.</param>
/// <param name="ThreeLetterLanguage">Language code requested by the user.</param>
internal sealed record SubtitleRequest(string MediaPath, string SourceLanguage, string TargetLanguage, string ThreeLetterLanguage)
{
    /// <summary>
    /// Gets a value indicating whether the request asks the API to translate.
    /// </summary>
    /// <remarks>
    /// An <c>auto</c> source always counts as a translation request; the API copies the
    /// cues unchanged when the detected language equals the target.
    /// </remarks>
    public bool IsTranslation => SourceLanguage != TargetLanguage;
}

/// <summary>
/// Encodes <see cref="SubtitleRequest"/> values into subtitle ids that only contain
/// lowercase hexadecimal characters. Jellyfin splits ids on the first '_' and puts
/// them into URL path segments, so base64 (and anything with '_', '-', '/', '+', '=')
/// is not allowed.
/// </summary>
internal static class SubtitleRequestId
{
    private const string Version = "v2";
    private const string LegacyVersion = "v1";

    private static readonly string[] SourceLanguages = { "ko", "en", "ja", "zh", "auto" };
    private static readonly string[] TargetLanguages = { "ko", "en", "ja", "zh" };

    /// <summary>
    /// Encodes a request as a lowercase hex string.
    /// </summary>
    /// <param name="request">The request to encode.</param>
    public static string Encode(SubtitleRequest request)
    {
        ArgumentNullException.ThrowIfNull(request);

        var payload = Version + "\n" + request.SourceLanguage + "\n" + request.TargetLanguage + "\n" + request.ThreeLetterLanguage + "\n" + request.MediaPath;
        return Convert.ToHexString(Encoding.UTF8.GetBytes(payload)).ToLowerInvariant();
    }

    /// <summary>
    /// Decodes a subtitle id. Never throws.
    /// </summary>
    /// <param name="id">The id produced by <see cref="Encode"/> (or a legacy v1 id).</param>
    /// <param name="request">The decoded request on success, otherwise <c>null</c>.</param>
    /// <returns><c>true</c> when the id was valid.</returns>
    public static bool TryDecode(string? id, out SubtitleRequest? request)
    {
        request = null;

        if (string.IsNullOrEmpty(id) || id.Length % 2 != 0)
        {
            return false;
        }

        byte[] bytes;
        try
        {
            bytes = Convert.FromHexString(id);
        }
        catch (FormatException)
        {
            return false;
        }

        string payload;
        try
        {
            // Throw on invalid byte sequences instead of silently substituting U+FFFD.
            payload = new UTF8Encoding(false, throwOnInvalidBytes: true).GetString(bytes);
        }
        catch (DecoderFallbackException)
        {
            return false;
        }

        if (payload.StartsWith(Version + "\n", StringComparison.Ordinal))
        {
            return TryDecodeV2(payload, out request);
        }

        if (payload.StartsWith(LegacyVersion + "\n", StringComparison.Ordinal))
        {
            return TryDecodeV1(payload, out request);
        }

        return false;
    }

    private static bool TryDecodeV2(string payload, out SubtitleRequest? request)
    {
        request = null;

        // Split into at most five parts so that paths containing '\n' survive.
        var parts = payload.Split('\n', 5);
        if (parts.Length < 5
            || !string.Equals(parts[0], Version, StringComparison.Ordinal)
            || Array.IndexOf(SourceLanguages, parts[1]) < 0
            || Array.IndexOf(TargetLanguages, parts[2]) < 0)
        {
            return false;
        }

        if (string.IsNullOrEmpty(parts[4]))
        {
            return false;
        }

        request = new SubtitleRequest(parts[4], parts[1], parts[2], parts[3]);
        return true;
    }

    private static bool TryDecodeV1(string payload, out SubtitleRequest? request)
    {
        request = null;

        // Legacy ids carry a single model language: source and target are the same.
        var parts = payload.Split('\n', 4);
        if (parts.Length < 4
            || !string.Equals(parts[0], LegacyVersion, StringComparison.Ordinal)
            || Array.IndexOf(TargetLanguages, parts[1]) < 0)
        {
            return false;
        }

        if (string.IsNullOrEmpty(parts[3]))
        {
            return false;
        }

        request = new SubtitleRequest(parts[3], parts[1], parts[1], parts[2]);
        return true;
    }
}
