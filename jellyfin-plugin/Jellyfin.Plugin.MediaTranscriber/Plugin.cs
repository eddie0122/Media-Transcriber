using System;
using System.Collections.Generic;
using Jellyfin.Plugin.MediaTranscriber.Configuration;
using MediaBrowser.Common.Configuration;
using MediaBrowser.Common.Plugins;
using MediaBrowser.Model.Plugins;
using MediaBrowser.Model.Serialization;

namespace Jellyfin.Plugin.MediaTranscriber;

/// <summary>
/// The Media Transcriber plugin.
/// </summary>
public class Plugin : BasePlugin<PluginConfiguration>, IHasWebPages
{
    /// <summary>
    /// Initializes a new instance of the <see cref="Plugin"/> class.
    /// </summary>
    /// <param name="applicationPaths">Jellyfin application paths.</param>
    /// <param name="xmlSerializer">Jellyfin XML serializer.</param>
    public Plugin(IApplicationPaths applicationPaths, IXmlSerializer xmlSerializer)
        : base(applicationPaths, xmlSerializer)
    {
        Instance = this;
    }

    /// <summary>
    /// Gets the plugin name. Jellyfin stores disabled subtitle fetchers by name, so
    /// this must stay stable.
    /// </summary>
    public override string Name => "Media Transcriber";

    /// <summary>
    /// Gets the plugin id.
    /// </summary>
    public override Guid Id => Guid.Parse("b29aba95-1ba7-4a01-aa64-bbf0bac84fc6");

    /// <summary>
    /// Gets the current plugin instance, if it has been constructed.
    /// </summary>
    public static Plugin? Instance { get; private set; }

    /// <inheritdoc />
    public IEnumerable<PluginPageInfo> GetPages()
    {
        return new[]
        {
            new PluginPageInfo
            {
                Name = "MediaTranscriber",
                EmbeddedResourcePath = GetType().Namespace + ".Configuration.configPage.html"
            }
        };
    }
}
