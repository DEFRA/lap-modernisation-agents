using System.Text.Json;
using System.Text.Json.Nodes;

namespace AdoBugFix;

/// <summary>
/// Settings read from appsettings.json, then appsettings.Local.json (git-ignored; holds the PAT), then environment variables
/// (ADO_BUGFIX_PAT, ADO_BUGFIX_ORG, ADO_BUGFIX_PROJECT, ADO_BUGFIX_REPO_PATH), later sources winning.
/// </summary>
internal sealed record ToolSettings(
    string Organization,
    string Project,
    string? Pat,
    string PatSource,
    string ApiVersion,
    string CommentsApiVersion,
    IReadOnlyList<string> AllowedStates,
    string GitHubRepository,
    string BaseBranch,
    string? RepositoryPath,
    string Solution)
{
    public const string PatVariable = "ADO_BUGFIX_PAT";
    public const string LocalFileName = "appsettings.Local.json";
    private const string PatPlaceholder = "__ADO_PAT__";

    private static readonly JsonDocumentOptions ReadOptions = new() { CommentHandling = JsonCommentHandling.Skip, AllowTrailingCommas = true };

    public string WorkItemUrl(int id) =>
        $"https://dev.azure.com/{Uri.EscapeDataString(Organization)}/{Uri.EscapeDataString(Project)}/_workitems/edit/{id}";

    public static ToolSettings Load(string directory, Func<string, string?> environment)
    {
        var root = new JsonObject();
        Merge(root, Read(Path.Combine(directory, "appsettings.json")));
        var local = Read(Path.Combine(directory, LocalFileName));
        Merge(root, local);

        string? Setting(string section, string key) =>
            root[section] is JsonObject s && s[key] is JsonValue v && v.TryGetValue<string>(out var text) && !string.IsNullOrWhiteSpace(text) ? text : null;

        var environmentPat = environment(PatVariable);
        var filePat = Setting("AzureDevOps", "Pat");
        var pat = !string.IsNullOrWhiteSpace(environmentPat) ? environmentPat : filePat;
        if (pat == PatPlaceholder)
        {
            pat = null;
        }

        var patSource = pat is null ? "missing" : !string.IsNullOrWhiteSpace(environmentPat) ? $"environment variable {PatVariable}" : LocalFileName;

        var states = root["AzureDevOps"]?["AllowedStates"] is JsonArray array
            ? array.Select(n => n?.GetValue<string>()).Where(s => !string.IsNullOrWhiteSpace(s)).Select(s => s!).ToList()
            : ["Active"];

        return new ToolSettings(
            Organization: environment("ADO_BUGFIX_ORG") ?? Setting("AzureDevOps", "Organization") ?? throw new ToolException("AzureDevOps:Organization is not set.", 2),
            Project: environment("ADO_BUGFIX_PROJECT") ?? Setting("AzureDevOps", "Project") ?? throw new ToolException("AzureDevOps:Project is not set.", 2),
            Pat: pat,
            PatSource: patSource,
            ApiVersion: Setting("AzureDevOps", "ApiVersion") ?? "7.1",
            CommentsApiVersion: Setting("AzureDevOps", "CommentsApiVersion") ?? "7.1-preview.4",
            AllowedStates: states,
            GitHubRepository: Setting("GitHub", "Repository") ?? "DEFRA/apha-cdc-apps",
            BaseBranch: Setting("GitHub", "BaseBranch") ?? "main",
            RepositoryPath: environment("ADO_BUGFIX_REPO_PATH") ?? Setting("Target", "RepositoryPath"),
            Solution: Setting("Target", "Solution") ?? "CDC.slnx");
    }

    /// <summary>Replaces every occurrence of the PAT in text that is about to be printed.</summary>
    public string Redact(string text) =>
        string.IsNullOrEmpty(Pat) || string.IsNullOrEmpty(text) ? text : text.Replace(Pat, "***", StringComparison.Ordinal);

    private static JsonObject? Read(string path)
    {
        if (!File.Exists(path))
        {
            return null;
        }

        try
        {
            return JsonNode.Parse(File.ReadAllText(path), documentOptions: ReadOptions) as JsonObject;
        }
        catch (JsonException exception)
        {
            // The message never includes the file content, which may hold the PAT.
            throw new ToolException($"{Path.GetFileName(path)} is not valid JSON (line {exception.LineNumber + 1}).", 2);
        }
    }

    private static void Merge(JsonObject target, JsonObject? source)
    {
        if (source is null)
        {
            return;
        }

        foreach (var (key, value) in source)
        {
            if (value is JsonObject child && target[key] is JsonObject existing)
            {
                Merge(existing, child);
            }
            else
            {
                target[key] = value?.DeepClone();
            }
        }
    }
}
