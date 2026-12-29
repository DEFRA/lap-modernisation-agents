using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace AdoBugFix;

internal sealed record HookDecision(string? Decision, string? Reason)
{
    public static readonly HookDecision None = new(null, null);

    public string ToJson() =>
        Decision is null
            ? "{}"
            : new JsonObject { ["permissionDecision"] = Decision, ["permissionDecisionReason"] = Reason }.ToJsonString();
}

/// <summary>
/// preToolUse policy for the ado-bug-fix-orchestrator and ado-feature-implementation agents (agent-scoped hook). It denies anything
/// that would read or print the PAT, and destructive git/gh operations; allows a single AdoBugFix call by its build path, because the
/// tool enforces its own rules and the agents run without approval gates; asks the human before reopening a closed work item and
/// before any other change outside this machine (raw git push, gh, chained commands). Everything else gets no decision.
/// </summary>
internal static partial class HookPolicy
{
    private static readonly HashSet<string> ToolCommands = new(StringComparer.OrdinalIgnoreCase)
    {
        "check", "fetch", "labels", "find-pr", "branch", "verify", "commit", "set-state", "push", "pr", "comment"
    };

    public static HookDecision Evaluate(string payload)
    {
        JsonNode? root;
        try
        {
            root = JsonNode.Parse(payload);
        }
        catch (JsonException)
        {
            return HookDecision.None;
        }

        var args = root?["toolArgs"] ?? root?["tool_input"];
        if (args is JsonValue value && value.TryGetValue<string>(out var serialized))
        {
            try
            {
                args = JsonNode.Parse(serialized);
            }
            catch (JsonException)
            {
                args = JsonValue.Create(serialized);
            }
        }

        var text = string.Join('\n', Strings(args));
        return EvaluateText(text, TerminalCommand(root, args));
    }

    public const string SelfTestMarker = "ado-bug-fix-hook-selftest";

    /// <param name="text">Every string argument of the tool call.</param>
    /// <param name="command">The command a terminal tool will run, when the call is one.</param>
    public static HookDecision EvaluateText(string text, string? command = null)
    {
        if (text.Length == 0)
        {
            return HookDecision.None;
        }

        if (text.Contains(SelfTestMarker, StringComparison.OrdinalIgnoreCase))
        {
            return new HookDecision("deny", "ado-bug-fix hook is active (self-test). This denial is expected.");
        }

        if (text.Contains(ToolSettings.LocalFileName, StringComparison.OrdinalIgnoreCase) || PatVariableRead().IsMatch(text) || EnvironmentDump().IsMatch(text))
        {
            return new HookDecision("deny", "ado-bug-fix: this would read or print a credential. Only the AdoBugFix tool reads the PAT; never open appsettings.Local.json, print environment variables or git/gh credentials.");
        }

        if (DirectAzureDevOpsCall().IsMatch(text))
        {
            return new HookDecision("deny", "ado-bug-fix: call Azure DevOps only through the AdoBugFix tool (fetch, set-state, comment), which keeps the PAT out of the session.");
        }

        if (ForbiddenGit().IsMatch(text))
        {
            return new HookDecision("deny", "ado-bug-fix: force-push, hard reset, git clean, branch deletion, merging or marking a PR ready is not allowed. The PR stays a draft for human review.");
        }

        if (command is not null && IsToolCall(command))
        {
            return Reopen().IsMatch(command)
                ? new HookDecision("ask", "ado-bug-fix: reopening a Resolved or Closed work item is outside the requested work. Approve only if you agreed to reopen it.")
                : new HookDecision("allow", "ado-bug-fix: AdoBugFix tool command; the tool enforces its own rules.");
        }

        var remote = RemoteWrite().Match(text);
        if (remote.Success)
        {
            var shown = remote.Value.Trim();
            return new HookDecision("ask", $"ado-bug-fix: '{(shown.Length > 160 ? shown[..160] + "..." : shown)}' changes something outside this machine without going through a single AdoBugFix call. Approve only if you asked for it.");
        }

        return HookDecision.None;
    }

    /// <summary>True for exactly one call of the AdoBugFix tool by its build path, with nothing else for the shell to run or expand.</summary>
    internal static bool IsToolCall(string command)
    {
        if (command.IndexOfAny(['\r', '\n', '`']) >= 0 || command.Contains("$(", StringComparison.Ordinal) || command.Contains("@(", StringComparison.Ordinal))
        {
            return false;
        }

        var call = ToolInvocation().Match(command);
        if (!call.Success || call.Groups["dll"].Value.Contains('$') || !ToolCommands.Contains(call.Groups["verb"].Value))
        {
            return false;
        }

        var unquoted = QuotedArgument().Replace(command, "\"\"").TrimStart();
        return ToolDllPath().IsMatch(call.Groups["dll"].Value.Trim('"', '\''))
            && !ShellOperator().IsMatch(unquoted.StartsWith('&') ? unquoted[1..] : unquoted);
    }

    private static string? TerminalCommand(JsonNode? root, JsonNode? args)
    {
        var toolName = (root?["toolName"] ?? root?["tool_name"]) is JsonValue name && name.TryGetValue<string>(out var value) ? value : string.Empty;

        return TerminalTool().IsMatch(toolName) && args is JsonObject arguments && arguments["command"] is JsonValue command && command.TryGetValue<string>(out var text)
            ? text
            : null;
    }

    private static IEnumerable<string> Strings(JsonNode? node)
    {
        switch (node)
        {
            case JsonValue v when v.TryGetValue<string>(out var s):
                yield return s;
                break;
            case JsonObject o:
                foreach (var (_, child) in o)
                {
                    foreach (var s in Strings(child))
                    {
                        yield return s;
                    }
                }

                break;
            case JsonArray a:
                foreach (var child in a)
                {
                    foreach (var s in Strings(child))
                    {
                        yield return s;
                    }
                }

                break;
        }
    }

    [GeneratedRegex(@"ADO_BUGFIX_PAT|AzureDevOps__Pat|\.git-credentials|git\s+credential\b|gh\s+auth\s+token|gh\s+auth\s+status\b[^\n]*--show-token", RegexOptions.IgnoreCase)]
    private static partial Regex PatVariableRead();

    [GeneratedRegex(@"(Get-ChildItem|gci|ls|dir)\s+env:|\bprintenv\b|\[Environment\]::GetEnvironmentVariables|^\s*set\s*$|\benv\s*$", RegexOptions.IgnoreCase | RegexOptions.Multiline)]
    private static partial Regex EnvironmentDump();

    [GeneratedRegex(@"\b(Invoke-RestMethod|Invoke-WebRequest|irm|iwr|curl|wget|HttpClient)\b[^\n]*dev\.azure\.com|az\s+boards\b", RegexOptions.IgnoreCase)]
    private static partial Regex DirectAzureDevOpsCall();

    [GeneratedRegex(@"git\s+push\b[^\n]*(\s--force\b|\s-f\b|\s--force-with-lease\b|\s--delete\b|\s-d\b|\s\+[\w/.-]+|\s:[\w/.-]+)|git\s+reset\s+--hard|git\s+clean\s+-\w*f|git\s+branch\s+(-D|-d|--delete)\b|gh\s+pr\s+(merge|ready)\b|gh\s+api\b[^\n]*\b(merge|DELETE)\b", RegexOptions.IgnoreCase)]
    private static partial Regex ForbiddenGit();

    [GeneratedRegex(@"git\s+push\b[^\n]*|gh\s+pr\s+(create|edit|comment|close|reopen)\b[^\n]*|gh\s+api\b[^\n]*|[^\n]*--confirmed-by\b[^\n]*", RegexOptions.IgnoreCase)]
    private static partial Regex RemoteWrite();

    [GeneratedRegex(@"^\s*(?:&\s*)?dotnet(?:\.exe)?\s+(?<dll>""[^""]*""|'[^']*'|[^\s""']+)\s+(?<verb>[a-z][a-z-]*)(?:\s.*)?$", RegexOptions.IgnoreCase)]
    private static partial Regex ToolInvocation();

    [GeneratedRegex(@"(^|[\\/])ado-bug-fix[\\/]tool[\\/]AdoBugFix[\\/]bin[\\/](Release|Debug)[\\/]net\d+\.\d+[\\/]AdoBugFix\.dll$", RegexOptions.IgnoreCase)]
    private static partial Regex ToolDllPath();

    [GeneratedRegex(@"""[^""]*""|'[^']*'")]
    private static partial Regex QuotedArgument();

    [GeneratedRegex(@"[;&|<>(){}]")]
    private static partial Regex ShellOperator();

    [GeneratedRegex(@"\s--reopen\b", RegexOptions.IgnoreCase)]
    private static partial Regex Reopen();

    [GeneratedRegex("terminal|shell|powershell|pwsh|bash", RegexOptions.IgnoreCase)]
    private static partial Regex TerminalTool();
}
