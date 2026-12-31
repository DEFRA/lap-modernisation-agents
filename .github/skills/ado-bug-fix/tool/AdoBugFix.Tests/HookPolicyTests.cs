using AdoBugFix;

namespace AdoBugFix.Tests;

public class HookPolicyTests
{
    private const string ToolDll = @"C:\work\lap-modernisation-agents\.github\skills\ado-bug-fix\tool\AdoBugFix\bin\Release\net10.0\AdoBugFix.dll";

    private static string TerminalPayload(string command, string toolName = "run_in_terminal") =>
        new System.Text.Json.Nodes.JsonObject
        {
            ["toolName"] = toolName,
            ["toolArgs"] = new System.Text.Json.Nodes.JsonObject { ["command"] = command, ["explanation"] = "Run the step." }
        }.ToJsonString();

    [Theory]
    [InlineData("push --confirmed-by \"Jo Bloggs\" --repo \"C:\\repo path\"")]
    [InlineData("pr --title \"Fix tabs (AB#1) & links\" --body-file C:\\w\\pr-body.md --labels release:web:patch --open --confirmed-by \"Jo\"")]
    [InlineData("set-state --ids 800544,800546 --state Active --confirmed-by \"Jo\"")]
    [InlineData("comment --id 800544 --file C:\\w\\comment-800544.md --confirmed-by 'Jo'")]
    [InlineData("branch --name bugfix/x --repo C:\\repo")]
    [InlineData("verify --repo C:\\repo")]
    [InlineData("commit --message-file C:\\w\\commit-800544.txt")]
    [InlineData("fetch --ids 800544 --branch bugfix/x")]
    public void Lets_a_single_tool_call_run_without_a_prompt(string arguments) =>
        Assert.Equal("allow", HookPolicy.Evaluate(TerminalPayload($"dotnet \"{ToolDll}\" {arguments}")).Decision);

    [Theory]
    [InlineData("powershell")]
    [InlineData("bash")]
    public void Recognises_other_terminal_tools(string toolName) =>
        Assert.Equal("allow", HookPolicy.Evaluate(TerminalPayload($"& dotnet '{ToolDll}' check", toolName)).Decision);

    [Theory]
    [InlineData("dotnet \"{0}\" set-state --ids 1 --state Active --reopen --confirmed-by \"Jo\"", "ask")]
    [InlineData("dotnet \"{0}\" push --confirmed-by Jo; Remove-Item -Recurse C:\\temp\\x", "ask")]
    [InlineData("dotnet \"{0}\" push --confirmed-by Jo | Out-File x.txt", "ask")]
    [InlineData("dotnet \"{0}\" pr --title \"$(Remove-Item x)\" --confirmed-by Jo", "ask")]
    [InlineData("dotnet \"{0}\" pr --title (Get-Date) --confirmed-by Jo", "ask")]
    [InlineData("dotnet \"{0}\" push --confirmed-by Jo && git push --force origin x", "deny")]
    [InlineData("dotnet $tool push --confirmed-by Jo", "ask")]
    [InlineData("dotnet C:\\other\\AdoBugFix.dll push --confirmed-by Jo", "ask")]
    [InlineData("dotnet \"{0}\" hook pre-tool-use", null)]
    public void Keeps_the_human_for_anything_else(string template, string? expected) =>
        Assert.Equal(expected, HookPolicy.Evaluate(TerminalPayload(string.Format(System.Globalization.CultureInfo.InvariantCulture, template, ToolDll))).Decision);

    [Fact]
    public void Judges_the_command_that_runs_not_the_explanation()
    {
        var payload = new System.Text.Json.Nodes.JsonObject
        {
            ["toolName"] = "run_in_terminal",
            ["toolArgs"] = new System.Text.Json.Nodes.JsonObject
            {
                ["command"] = "Remove-Item -Recurse C:\\temp\\x",
                ["explanation"] = $"dotnet \"{ToolDll}\" push --confirmed-by Jo"
            }
        }.ToJsonString();

        Assert.Equal("ask", HookPolicy.Evaluate(payload).Decision);
    }

    [Fact]
    public void Allows_tool_calls_only_from_terminal_tools()
    {
        var payload = new System.Text.Json.Nodes.JsonObject
        {
            ["toolName"] = "create_file",
            ["toolArgs"] = new System.Text.Json.Nodes.JsonObject { ["command"] = $"dotnet \"{ToolDll}\" push --confirmed-by Jo" }
        }.ToJsonString();

        Assert.Equal("ask", HookPolicy.Evaluate(payload).Decision);
    }

    [Fact]
    public void Allows_tool_calls_in_the_snake_case_payload()
    {
        var payload = new System.Text.Json.Nodes.JsonObject
        {
            ["tool_name"] = "bash",
            ["tool_input"] = new System.Text.Json.Nodes.JsonObject { ["command"] = $"dotnet \"{ToolDll}\" push --confirmed-by Jo" }
        }.ToJsonString();

        Assert.Equal("allow", HookPolicy.Evaluate(payload).Decision);
    }

    [Theory]
    [InlineData("git push -u origin bugfix/set101", "ask")]
    [InlineData("gh pr create --draft --title x", "ask")]
    [InlineData("dotnet $tool comment --id 1 --file c.md --confirmed-by \"Jo\"", "ask")]
    [InlineData("git push --force origin bugfix/set101", "deny")]
    [InlineData("git push origin +bugfix/set101", "deny")]
    [InlineData("git push origin :bugfix/set101", "deny")]
    [InlineData("git reset --hard origin/main", "deny")]
    [InlineData("git clean -fdx", "deny")]
    [InlineData("git branch -D bugfix/set101", "deny")]
    [InlineData("gh pr merge 12 --squash", "deny")]
    [InlineData("gh pr ready 12", "deny")]
    [InlineData("Get-Content .\\appsettings.Local.json", "deny")]
    [InlineData("echo $env:ADO_BUGFIX_PAT", "deny")]
    [InlineData("Get-ChildItem env:", "deny")]
    [InlineData("gh auth token", "deny")]
    [InlineData("Invoke-RestMethod https://dev.azure.com/defragovuk/DEFRA-LAI/_apis/wit/workitems/1", "deny")]
    [InlineData("Write-Output ado-bug-fix-hook-selftest", "deny")]
    public void Decides_on_risky_commands(string command, string expected)
    {
        var payload = new System.Text.Json.Nodes.JsonObject
        {
            ["toolName"] = "run_in_terminal",
            ["toolArgs"] = new System.Text.Json.Nodes.JsonObject { ["command"] = command }
        }.ToJsonString();

        Assert.Equal(expected, HookPolicy.Evaluate(payload).Decision);
    }

    [Theory]
    [InlineData("git status --porcelain")]
    [InlineData("git add -A")]
    [InlineData("dotnet build CDC.slnx -c Release")]
    [InlineData("git log --oneline -5")]
    public void Leaves_ordinary_commands_to_normal_approval(string command)
    {
        var payload = $"{{\"toolName\":\"run_in_terminal\",\"toolArgs\":{{\"command\":{System.Text.Json.JsonSerializer.Serialize(command)}}}}}";

        var decision = HookPolicy.Evaluate(payload);

        Assert.Null(decision.Decision);
        Assert.Equal("{}", decision.ToJson());
    }

    [Fact]
    public void Reads_tool_arguments_sent_as_a_json_string()
    {
        const string payload = "{\"toolName\":\"powershell\",\"toolArgs\":\"{\\\"command\\\":\\\"git push origin x\\\"}\"}";

        Assert.Equal("ask", HookPolicy.Evaluate(payload).Decision);
    }

    [Fact]
    public void Reads_the_snake_case_payload()
    {
        const string payload = "{\"tool_name\":\"read_file\",\"tool_input\":{\"filePath\":\"C:/t/appsettings.Local.json\"}}";

        Assert.Equal("deny", HookPolicy.Evaluate(payload).Decision);
    }

    [Theory]
    [InlineData("")]
    [InlineData("not json")]
    [InlineData("{}")]
    [InlineData("{\"toolName\":\"read_file\",\"toolArgs\":{\"filePath\":\"C:/src/Program.cs\"}}")]
    public void Makes_no_decision_for_harmless_or_unreadable_events(string payload) =>
        Assert.Null(HookPolicy.Evaluate(payload).Decision);

    [Fact]
    public void Writes_the_documented_decision_shape()
    {
        var json = System.Text.Json.Nodes.JsonNode.Parse(new HookDecision("deny", "because").ToJson())!;

        Assert.Equal("deny", json["permissionDecision"]!.GetValue<string>());
        Assert.Equal("because", json["permissionDecisionReason"]!.GetValue<string>());
    }
}
