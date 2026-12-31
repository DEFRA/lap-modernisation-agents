using System.Globalization;

namespace AdoBugFix;

/// <summary>GitHub pull request links that work without the GitHub CLI.</summary>
internal static class PullRequestLinks
{
    // Longer links risk being rejected; the body is then left out and pasted by hand.
    internal const int MaxUrlLength = 8000;

    public static string PullUrl(string repository, int number) => $"https://github.com/{repository}/pull/{number}";

    /// <summary>GitHub's "Open a pull request" page with the title, labels and (when it fits) the body filled in.</summary>
    public static (string Url, bool IncludesBody) CompareUrl(
        string repository, string baseBranch, string branch, string title, string body, IReadOnlyList<string> labels)
    {
        var link = $"https://github.com/{repository}/compare/{EscapePath(baseBranch)}...{EscapePath(branch)}?quick_pull=1&title={Uri.EscapeDataString(title)}";
        if (labels.Count > 0)
        {
            link += "&labels=" + string.Join(",", labels.Select(Uri.EscapeDataString));
        }

        var withBody = link + "&body=" + Uri.EscapeDataString(body);
        return withBody.Length <= MaxUrlLength ? (withBody, true) : (link, false);
    }

    /// <summary>Pull request numbers whose head is the commit, read from `git ls-remote origin refs/pull/*/head`.</summary>
    public static IReadOnlyList<int> NumbersForCommit(string lsRemoteOutput, string sha) =>
        [.. lsRemoteOutput.Split('\n', StringSplitOptions.RemoveEmptyEntries)
            .Select(line => line.Trim().Split('\t'))
            .Where(parts => parts.Length == 2 && parts[0].Equals(sha, StringComparison.OrdinalIgnoreCase))
            .Select(parts => parts[1].Split('/'))
            .Where(segments => segments is ["refs", "pull", _, "head"])
            .Select(segments => int.TryParse(segments[2], NumberStyles.None, CultureInfo.InvariantCulture, out var number) ? number : 0)
            .Where(number => number > 0)
            .Distinct()
            .Order()];

    private static string EscapePath(string branch) => string.Join("/", branch.Split('/').Select(Uri.EscapeDataString));
}
