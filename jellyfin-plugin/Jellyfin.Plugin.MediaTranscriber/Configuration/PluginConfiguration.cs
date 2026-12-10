using MediaBrowser.Model.Plugins;

namespace Jellyfin.Plugin.MediaTranscriber.Configuration;

/// <summary>
/// Plugin settings, editable on the dashboard configuration page.
/// </summary>
public class PluginConfiguration : BasePluginConfiguration
{
    /// <summary>
    /// Gets or sets the base URL of the Media Transcriber API.
    /// </summary>
    public string ApiUrl { get; set; } = "http://192.168.0.119:3562";

    /// <summary>
    /// Gets or sets the transcript mode: <c>verbatim</c> or <c>clean</c>.
    /// </summary>
    public string TranscriptMode { get; set; } = "verbatim";

    /// <summary>
    /// Gets or sets the translated subtitle layout: <c>translation</c> (translated text only)
    /// or <c>bilingual</c> (translation line plus original line). Any other value is treated
    /// as <c>translation</c>.
    /// </summary>
    public string TranslationLayout { get; set; } = "translation";

    /// <summary>
    /// Gets or sets a value indicating whether the API should return word timestamps.
    /// </summary>
    public bool WordTimestamps { get; set; } = true;

    /// <summary>
    /// Gets or sets a value indicating whether Jellyfin's automated subtitle search may
    /// run transcriptions. Off by default so a library scan cannot transcribe everything.
    /// </summary>
    public bool AllowAutomatedSearch { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether the subtitle search offers every source
    /// language (ko, en, ja, zh, auto). When off, only the languages of the tagged audio
    /// tracks plus auto are offered.
    /// </summary>
    public bool ShowAllSourceLanguages { get; set; } = true;

    /// <summary>
    /// Gets or sets the total time limit for extracting, uploading, transcribing and downloading.
    /// </summary>
    public int JobTimeoutMinutes { get; set; } = 360;

    /// <summary>
    /// Gets or sets the delay between status polls, in seconds.
    /// </summary>
    public int PollIntervalSeconds { get; set; } = 5;

    /// <summary>
    /// Gets or sets a value indicating whether the API job is deleted after the SRT is downloaded.
    /// </summary>
    public bool DeleteJobAfterDownload { get; set; } = true;
}
