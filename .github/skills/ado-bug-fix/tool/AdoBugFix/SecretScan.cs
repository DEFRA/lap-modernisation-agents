using System.Text.RegularExpressions;

namespace AdoBugFix;

/// <summary>Last check before text leaves the machine (commit message, PR body, Azure DevOps comment): no credentials.</summary>
internal static partial class SecretScan
{
    public static IReadOnlyList<string> Find(string text, string? pat)
    {
        var findings = new List<string>();
        if (!string.IsNullOrEmpty(pat) && text.Contains(pat, StringComparison.Ordinal))
        {
            findings.Add("The text contains the Azure DevOps PAT.");
        }

        foreach (Match match in Patterns().Matches(text))
        {
            findings.Add($"The text looks like it contains a credential near '{match.Value[..Math.Min(match.Value.Length, 12)]}...'.");
        }

        return findings;
    }

    [GeneratedRegex(
        @"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b|AccountKey=[A-Za-z0-9+/=]{20,}|" +
        @"\b(password|pwd|client_secret|clientsecret|apikey|api_key)\s*[=:]\s*[""']?[^\s""';<]{6,}|\bAKIA[0-9A-Z]{16}\b",
        RegexOptions.IgnoreCase)]
    private static partial Regex Patterns();
}
