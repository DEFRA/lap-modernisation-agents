using AdoBugFix;

namespace AdoBugFix.Tests;

public class HtmlTextTests
{
    [Fact]
    public void Converts_rich_text_fields_to_plain_text()
    {
        const string html = "<div>Open the page<br/>Click <b>Search</b> &amp; wait</div><ul><li>First</li><li>Second</li></ul>" +
                            "<img src=\"https://dev.azure.com/o/p/_apis/wit/attachments/1?fileName=a.png\" alt=\"error shown\">&nbsp;";

        var text = HtmlText.ToPlainText(html);

        Assert.Contains("Open the page\nClick Search & wait", text, StringComparison.Ordinal);
        Assert.Contains("- First", text, StringComparison.Ordinal);
        Assert.Contains("- Second", text, StringComparison.Ordinal);
        Assert.Contains("[image: error shown]", text, StringComparison.Ordinal);
        Assert.DoesNotContain("<", text, StringComparison.Ordinal);
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("   ")]
    public void Returns_empty_text_for_empty_fields(string? html) => Assert.Equal(string.Empty, HtmlText.ToPlainText(html));

    [Fact]
    public void Finds_pasted_image_urls()
    {
        const string html = "<img src=\"https://x/1?a=1&amp;b=2\"><p>t</p><IMG alt=\"y\" SRC=\"https://x/2\"><img src=\"https://x/2\">";

        Assert.Equal(new[] { "https://x/1?a=1&b=2", "https://x/2" }, HtmlText.ImageSources(html));
    }

    [Fact]
    public void Renders_the_markdown_subset_used_in_comments()
    {
        const string markdown = "## Root cause\nThe **id** was lost in `Tabs.cshtml`.\n\n- First fix\n- See https://github.com/DEFRA/x/pull/1\n\nLast line";

        var html = HtmlText.MarkdownToHtml(markdown);

        Assert.Equal(
            "<h3>Root cause</h3><p>The <b>id</b> was lost in <code>Tabs.cshtml</code>.</p>" +
            "<ul><li>First fix</li><li>See <a href=\"https://github.com/DEFRA/x/pull/1\">https://github.com/DEFRA/x/pull/1</a></li></ul><p>Last line</p>",
            html);
    }

    [Fact]
    public void Encodes_markup_so_comment_text_cannot_inject_html()
    {
        var html = HtmlText.MarkdownToHtml("<script>alert('x')</script> & <img src=x onerror=y>");

        Assert.DoesNotContain("<script>", html, StringComparison.Ordinal);
        Assert.DoesNotContain("<img", html, StringComparison.Ordinal);
        Assert.Contains("&lt;script&gt;", html, StringComparison.Ordinal);
    }
}
