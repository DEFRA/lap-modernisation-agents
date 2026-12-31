using AdoBugFix;

namespace AdoBugFix.Tests;

public class CommandsTests
{
    [Theory]
    [InlineData("https://dev.azure.com/o/p/_apis/wit/attachments/1?fileName=image.png", "image.png")]
    [InlineData("https://dev.azure.com/o/p/_apis/wit/attachments/1?fileName=..%2F..%2Fevil%20name.ps1", "evil_name.ps1")]
    [InlineData("https://dev.azure.com/o/p/_apis/wit/attachments/1?download=true", "attachment")]
    [InlineData("not a url", "attachment")]
    public void Makes_safe_attachment_file_names(string url, string expected) =>
        Assert.Equal(expected, Commands.AttachmentName(url));

    [Fact]
    public void Hook_requires_the_event_name() =>
        Assert.Throws<ToolException>(() => Commands.Hook([]));

    [Theory]
    [InlineData("Bug", "bug")]
    [InlineData("User Story", "user-story")]
    [InlineData("Product  Backlog Item", "product-backlog-item")]
    [InlineData("../x", "x")]
    [InlineData("  ", "work-item")]
    public void Names_briefs_after_the_work_item_type(string type, string expected) =>
        Assert.Equal(expected, Commands.FilePrefix(type));
}
