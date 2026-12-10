using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace Jellyfin.Plugin.MediaTranscriber;

/// <summary>
/// Extracts one audio stream from a media file with Jellyfin's ffmpeg as a small
/// mono 16 kHz FLAC file.
/// </summary>
public class AudioExtractor
{
    private const string FfmpegNotConfigured = "Jellyfin's ffmpeg path is not configured";

    /// <summary>
    /// Builds the ffmpeg argument list used to extract audio.
    /// </summary>
    /// <param name="input">Input media path.</param>
    /// <param name="output">Output FLAC path.</param>
    /// <param name="map">Value for ffmpeg's <c>-map</c> argument.</param>
    public static IReadOnlyList<string> BuildArguments(string input, string output, string map)
    {
        return new[]
        {
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            input,
            "-map",
            map,
            "-vn",
            "-sn",
            "-dn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "flac",
            output
        };
    }

    /// <summary>
    /// Runs ffmpeg to extract the selected audio stream.
    /// </summary>
    /// <param name="ffmpegPath">Path of Jellyfin's bundled ffmpeg.</param>
    /// <param name="input">Input media path.</param>
    /// <param name="output">Output FLAC path.</param>
    /// <param name="map">Value for ffmpeg's <c>-map</c> argument.</param>
    /// <param name="ct">Cancellation token.</param>
    public async Task ExtractAsync(string ffmpegPath, string input, string output, string map, CancellationToken ct)
    {
        if (string.IsNullOrWhiteSpace(ffmpegPath))
        {
            throw new InvalidOperationException(FfmpegNotConfigured);
        }

        var psi = new ProcessStartInfo
        {
            FileName = ffmpegPath,
            UseShellExecute = false,
            RedirectStandardError = true,
            RedirectStandardOutput = true,
            CreateNoWindow = true
        };

        foreach (var argument in BuildArguments(input, output, map))
        {
            psi.ArgumentList.Add(argument);
        }

        using var process = new Process { StartInfo = psi };

        try
        {
            if (!process.Start())
            {
                throw new InvalidOperationException(FfmpegNotConfigured);
            }

            // Read both pipes concurrently; otherwise a full pipe buffer blocks ffmpeg.
            var stderrTask = process.StandardError.ReadToEndAsync();
            var stdoutTask = process.StandardOutput.ReadToEndAsync();

            await process.WaitForExitAsync(ct).ConfigureAwait(false);

            var stderr = await stderrTask.ConfigureAwait(false);
            _ = await stdoutTask.ConfigureAwait(false);

            if (process.ExitCode != 0)
            {
                throw new InvalidOperationException($"ffmpeg failed (exit {process.ExitCode}): {TailLines(stderr)}");
            }

            if (!File.Exists(output) || new FileInfo(output).Length == 0)
            {
                throw new InvalidOperationException($"ffmpeg failed (exit {process.ExitCode}): {TailLines(stderr)}");
            }
        }
        catch (OperationCanceledException)
        {
            try
            {
                if (!process.HasExited)
                {
                    process.Kill(entireProcessTree: true);
                }
            }
            catch (Exception)
            {
                // The process may have exited between the check and the kill.
            }

            throw;
        }
        catch (Exception ex) when (ex is not InvalidOperationException)
        {
            throw new InvalidOperationException($"ffmpeg failed: {ex.Message}", ex);
        }
    }

    private static string TailLines(string? stderr)
    {
        if (string.IsNullOrWhiteSpace(stderr))
        {
            return "(no stderr output)";
        }

        var lines = stderr.Replace("\r\n", "\n", StringComparison.Ordinal).Split('\n');
        var tail = lines.Length > 10 ? lines[^10..] : lines;
        return string.Join("\n", tail.Where(l => !string.IsNullOrWhiteSpace(l)));
    }
}
