using AdoBugFix;

namespace AdoBugFix.Tests;

public sealed class ToolSettingsTests : IDisposable
{
    private readonly string folder = Directory.CreateTempSubdirectory("adobugfix-settings-").FullName;

    public void Dispose() => Directory.Delete(folder, recursive: true);

    [Fact]
    public void Local_file_overrides_defaults_and_environment_overrides_both()
    {
        Write("appsettings.json", """{ "AzureDevOps": { "Organization": "org", "Project": "proj", "Pat": "" }, "Target": { "Solution": "CDC.slnx" } }""");
        Write(ToolSettings.LocalFileName, """{ "AzureDevOps": { "Pat": "file-pat" }, "Target": { "RepositoryPath": "C:/repo" } }""");

        var fromFile = ToolSettings.Load(folder, _ => null);
        var fromEnvironment = ToolSettings.Load(folder, name => name == ToolSettings.PatVariable ? "env-pat" : name == "ADO_BUGFIX_PROJECT" ? "other" : null);

        Assert.Equal(("org", "proj", "file-pat", ToolSettings.LocalFileName, "C:/repo", "CDC.slnx"),
            (fromFile.Organization, fromFile.Project, fromFile.Pat, fromFile.PatSource, fromFile.RepositoryPath, fromFile.Solution));
        Assert.Equal(("env-pat", "other"), (fromEnvironment.Pat, fromEnvironment.Project));
        Assert.Contains(ToolSettings.PatVariable, fromEnvironment.PatSource, StringComparison.Ordinal);
    }

    [Fact]
    public void Treats_the_example_placeholder_as_no_pat()
    {
        Write("appsettings.json", """{ "AzureDevOps": { "Organization": "org", "Project": "proj" } }""");
        Write(ToolSettings.LocalFileName, """{ "AzureDevOps": { "Pat": "__ADO_PAT__" } }""");

        var settings = ToolSettings.Load(folder, _ => null);

        Assert.Null(settings.Pat);
        Assert.Equal("missing", settings.PatSource);
        Assert.Equal(new[] { "Active" }, settings.AllowedStates);
    }

    [Fact]
    public void Never_echoes_an_invalid_settings_file()
    {
        Write("appsettings.json", """{ "AzureDevOps": { "Organization": "org", "Project": "proj" } }""");
        Write(ToolSettings.LocalFileName, "{ \"AzureDevOps\": { \"Pat\": \"secret-value\" ");

        var exception = Assert.Throws<ToolException>(() => ToolSettings.Load(folder, _ => null));

        Assert.DoesNotContain("secret-value", exception.Message, StringComparison.Ordinal);
        Assert.Equal(2, exception.ExitCode);
    }

    [Fact]
    public void Redacts_the_pat_and_builds_work_item_links()
    {
        Write("appsettings.json", """{ "AzureDevOps": { "Organization": "defragovuk", "Project": "DEFRA-LAI" } }""");
        var settings = ToolSettings.Load(folder, name => name == ToolSettings.PatVariable ? "abc123" : null);

        Assert.Equal("token *** rejected", settings.Redact("token abc123 rejected"));
        Assert.Equal("https://dev.azure.com/defragovuk/DEFRA-LAI/_workitems/edit/797083", settings.WorkItemUrl(797083));
    }

    private void Write(string name, string content) => File.WriteAllText(Path.Combine(folder, name), content);
}
