using Xunit;

namespace Jellyfin.Plugin.MediaTranscriber.Tests;

public class LanguageMapTests
{
    [Theory]
    [InlineData("kor", null, "ko")]
    [InlineData("KOR", null, "ko")]
    [InlineData(" kor ", null, "ko")]
    [InlineData("ko", null, "ko")]
    [InlineData(null, "ko", "ko")]
    [InlineData("eng", null, "en")]
    [InlineData("en", null, "en")]
    [InlineData("jpn", null, "ja")]
    [InlineData("ja", null, "ja")]
    [InlineData("chi", null, "zh")]
    [InlineData("zho", null, "zh")]
    [InlineData("zh", null, "zh")]
    [InlineData("deu", null, null)]
    [InlineData("ger", "de", null)]
    [InlineData("", "", null)]
    [InlineData("  ", null, null)]
    [InlineData(null, null, null)]
    public void ToModelLanguage_MapsSupportedCodes(string? threeLetter, string? twoLetter, string? expected)
    {
        Assert.Equal(expected, LanguageMap.ToModelLanguage(threeLetter, twoLetter));
    }

    [Fact]
    public void ToModelLanguage_PrefersThreeLetterCode()
    {
        Assert.Equal("ko", LanguageMap.ToModelLanguage("kor", "en"));
    }

    [Theory]
    [InlineData("kor", "ko", true)]
    [InlineData("ko", "ko", true)]
    [InlineData("KOR", "ko", true)]
    [InlineData("eng", "ko", false)]
    [InlineData("deu", "ko", false)]
    [InlineData(null, "ko", false)]
    public void Matches_ComparesMappedLanguage(string? streamLanguage, string modelLanguage, bool expected)
    {
        Assert.Equal(expected, LanguageMap.Matches(streamLanguage, modelLanguage));
    }
}
