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
/// preToolUse policy for the ado-bug-fix-orchestrator agent (agent-scoped hook). It sees every tool call the agent makes and:
/// denies anything that would read or print the PAT, and destructive git/gh operations; asks the human before anything that
/// changes something outside this machine (push, draft PR, Azure DevOps state or comment). Everything else gets no decision.
/// </summary>
internal static partial class HookPolicy
{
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
        return EvaluateText(text);
    }

    public const string SelfTestMarker = "ado-bug-fix-hook-selftest";

    public static HookDecision EvaluateText(string text)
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

        var remote = RemoteWrite().Match(text);
        if (remote.Success)
        {
            var shown = remote.Value.Trim();
            return new HookDecision("ask", $"ado-bug-fix: '{(shown.Length > 160 ? shown[..160] + "..." : shown)}' changes something outside this machine. Approve only if you agreed to it in chat.");
        }

        return HookDecision.None;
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
}
