using System;
using System.Text;

namespace Jellyfin.Plugin.MediaTranscriber;

/// <summary>
/// Everything needed to transcribe one media file in one language.
/// </summary>
/// <param name="MediaPath">Absolute path of the media file on the Jellyfin host.</param>
/// <param name="ModelLanguage">Model language (ko/en/ja/zh).</param>
/// <param name="ThreeLetterLanguage">Language code requested by the user.</param>
internal sealed record SubtitleRequest(string MediaPath, string ModelLanguage, string ThreeLetterLanguage);

/// <summary>
/// Encodes <see cref="SubtitleRequest"/> values into subtitle ids that only contain
/// lowercase hexadecimal characters. Jellyfin splits ids on the first '_' and puts
/// them into URL path segments, so base64 (and anything with '_', '-', '/', '+', '=')
/// is not allowed.
/// </summary>
internal static class SubtitleRequestId
{
    private const string Version = "v1";

    private static readonly string[] ModelLanguages = { "ko", "en", "ja", "zh" };

    /// <summary>
    /// Encodes a request as a lowercase hex string.
    /// </summary>
    /// <param name="request">The request to encode.</param>
    public static string Encode(SubtitleRequest request)
    {
        ArgumentNullException.ThrowIfNull(request);

        var payload = Version + "\n" + request.ModelLanguage + "\n" + request.ThreeLetterLanguage + "\n" + request.MediaPath;
        return Convert.ToHexString(Encoding.UTF8.GetBytes(payload)).ToLowerInvariant();
    }

    /// <summary>
    /// Decodes a subtitle id. Never throws.
    /// </summary>
    /// <param name="id">The id produced by <see cref="Encode"/>.</param>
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

        // Split into at most four parts so that paths containing '\n' survive.
        var parts = payload.Split('\n', 4);
        if (parts.Length < 4 || !string.Equals(parts[0], Version, StringComparison.Ordinal))
        {
            return false;
        }

        var modelLanguage = parts[1];
        if (Array.IndexOf(ModelLanguages, modelLanguage) < 0)
        {
            return false;
        }

        var mediaPath = parts[3];
        if (string.IsNullOrEmpty(mediaPath))
        {
            return false;
        }

        request = new SubtitleRequest(mediaPath, modelLanguage, parts[2]);
        return true;
    }
}
