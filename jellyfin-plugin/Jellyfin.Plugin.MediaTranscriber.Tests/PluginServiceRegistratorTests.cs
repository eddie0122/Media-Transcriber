using MediaBrowser.Controller.Subtitles;
using Microsoft.Extensions.DependencyInjection;
using Xunit;

namespace Jellyfin.Plugin.MediaTranscriber.Tests;

public class PluginServiceRegistratorTests
{
    [Fact]
    public void RegisterServices_RegistersSubtitleProviderAsSingleton()
    {
        var services = new ServiceCollection();

        new PluginServiceRegistrator().RegisterServices(services, null!);

        var descriptor = Assert.Single(
            services,
            descriptor => descriptor.ServiceType == typeof(ISubtitleProvider));
        Assert.Equal(typeof(MediaTranscriberSubtitleProvider), descriptor.ImplementationType);
        Assert.Equal(ServiceLifetime.Singleton, descriptor.Lifetime);
    }
}
