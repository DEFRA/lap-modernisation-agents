using AdoBugFix;

namespace AdoBugFix.Tests;

public class OptionsAndSecretScanTests
{
    [Fact]
    public void Parses_ids_from_commas_repeats_and_hashes()
    {
        var options = new Options(["--ids", "797083, #796952", "--ids", "1", "--offline"]);

        Assert.Equal(new[] { 797083, 796952, 1 }, options.GetIds("ids"));
        Assert.True(options.Has("offline"));
        Assert.Equal("true", options.Get("offline"));
    }

    [Theory]
    [InlineData("abc")]
    [InlineData("-5")]
    [InlineData("0")]
    public void Rejects_bad_ids(string value) =>
        Assert.Equal(2, Assert.Throws<ToolException>(() => new Options(["--ids", value]).GetIds("ids")).ExitCode);

    [Fact]
    public void Rejects_positional_arguments() =>
        Assert.Throws<ToolException>(() => new Options(["797083"]));

    [Theory]
    [InlineData("")]
    [InlineData("--confirmed-by")]
    [InlineData("--confirmed-by| ")]
    public void Remote_writes_need_a_named_approver(string arguments) =>
        Assert.Throws<ToolException>(() => new Options(arguments.Split('|', StringSplitOptions.RemoveEmptyEntries)).RequireConfirmation());

    [Fact]
    public void Returns_the_named_approver() =>
        Assert.Equal("Jo Bloggs", new Options(["--confirmed-by", "Jo Bloggs "]).RequireConfirmation());

    [Theory]
    [InlineData("the PAT is my-pat-value here")]
    [InlineData("token ghp_abcdefghijklmnopqrstuvwxyz0123456789")]
    [InlineData("Server=x;Password=Sup3rSecret;")]
    [InlineData("AccountKey=abcdefghijklmnopqrstuvwxyz0123456789==")]
    [InlineData("-----BEGIN RSA PRIVATE KEY-----")]
    public void Finds_credentials_before_text_leaves_the_machine(string text) =>
        Assert.NotEmpty(SecretScan.Find(text, "my-pat-value"));

    [Fact]
    public void Ignores_ordinary_fix_descriptions() =>
        Assert.Empty(SecretScan.Find("Keep profileVersionId in the tab links. Password field validation unchanged.", "my-pat-value"));
}
