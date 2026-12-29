using AdoBugFix;

namespace AdoBugFix.Tests;

public class HookPolicyTests
{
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
