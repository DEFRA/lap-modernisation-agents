using System.Text.RegularExpressions;

namespace AdoBugFix;

/// <summary>
/// Derives the PR release labels from the target repo's own contract: the dorny/paths-filter block in its workflow maps changed
/// paths to components, and each changed component needs exactly one release:&lt;component&gt;:&lt;level&gt; label.
/// </summary>
internal static partial class ReleaseLabels
{
    public static IReadOnlyDictionary<string, IReadOnlyList<string>> ReadFilters(string workflowText)
    {
        var filters = new Dictionary<string, IReadOnlyList<string>>(StringComparer.OrdinalIgnoreCase);
        var lines = workflowText.Replace("\r", string.Empty).Split('\n');
        var start = Array.FindIndex(lines, l => FiltersLine().IsMatch(l));
        if (start < 0)
        {
            return filters;
        }

        int? baseIndent = null;
        string? component = null;
        List<string>? globs = null;
        for (var i = start + 1; i < lines.Length; i++)
        {
            var line = lines[i];
            if (line.Trim().Length == 0)
            {
                continue;
            }

            var indent = line.Length - line.TrimStart().Length;
            baseIndent ??= indent;
            if (indent < baseIndent)
            {
                break;
            }

            var componentMatch = ComponentLine().Match(line);
            if (indent == baseIndent && componentMatch.Success)
            {
                component = componentMatch.Groups[1].Value;
                globs = [];
                filters[component] = globs;
            }
            else if (component is not null && GlobLine().Match(line) is { Success: true } glob)
            {
                globs!.Add(glob.Groups[1].Value);
            }
        }

        return filters;
    }

    public static IReadOnlyList<string> AffectedComponents(IReadOnlyDictionary<string, IReadOnlyList<string>> filters, IEnumerable<string> changedFiles)
    {
        var files = changedFiles.Select(f => f.Replace('\\', '/')).ToList();
        return [.. filters.Where(f => files.Any(file => f.Value.Any(g => GlobToRegex(g).IsMatch(file)))).Select(f => f.Key).OrderBy(k => k, StringComparer.Ordinal)];
    }

    public static Regex GlobToRegex(string glob)
    {
        var pattern = Regex.Escape(glob).Replace(@"\*\*/", "(.*/)?").Replace(@"\*\*", ".*").Replace(@"\*", "[^/]*").Replace(@"\?", "[^/]");
        return new Regex($"^{pattern}$", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, TimeSpan.FromSeconds(1));
    }

    /// <summary>Finds the workflow that holds the paths-filter contract.</summary>
    public static string? FindWorkflow(string repositoryRoot)
    {
        var folder = Path.Combine(repositoryRoot, ".github", "workflows");
        return Directory.Exists(folder)
            ? Directory.EnumerateFiles(folder, "*.yml").Concat(Directory.EnumerateFiles(folder, "*.yaml"))
                .FirstOrDefault(f => File.ReadAllText(f).Contains("dorny/paths-filter", StringComparison.Ordinal))
            : null;
    }

    [GeneratedRegex(@"^\s*filters:\s*\|\s*$")]
    private static partial Regex FiltersLine();

    [GeneratedRegex(@"^\s*([A-Za-z0-9_-]+):\s*$")]
    private static partial Regex ComponentLine();

    [GeneratedRegex(@"^\s*-\s*['""]?([^'""]+)['""]?\s*$")]
    private static partial Regex GlobLine();
}
