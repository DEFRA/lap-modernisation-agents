using System.Text.RegularExpressions;

namespace AdoBugFix;

/// <summary>The commit message rules shared with dotnet-code-refactor-v2: imperative subject, no AI attribution.</summary>
internal static partial class CommitMessageRules
{
    private static readonly HashSet<string> ThirdPersonVerbs = new(StringComparer.OrdinalIgnoreCase)
    {
        "Adds", "Fixes", "Updates", "Removes", "Changes", "Makes", "Uses", "Shows", "Sets", "Moves", "Renames", "Creates",
        "Deletes", "Handles", "Improves", "Allows", "Ensures", "Keeps", "Implements", "Refactors", "Replaces", "Corrects",
        "Prevents", "Displays", "Validates", "Returns", "Stops", "Hides", "Restores", "Loads", "Saves", "Supports"
    };

    public static IReadOnlyList<string> Check(string message)
    {
        var errors = new List<string>();
        var lines = message.Replace("\r", string.Empty).Split('\n');
        var subject = lines[0].Trim();
        var firstWord = subject.Split(' ', StringSplitOptions.RemoveEmptyEntries).FirstOrDefault() ?? string.Empty;

        if (subject.Length == 0)
        {
            errors.Add("The subject line is empty.");
            return errors;
        }

        if (subject.Length > 72)
        {
            errors.Add($"The subject is {subject.Length} characters; keep it to 72.");
        }

        if (!char.IsUpper(subject[0]))
        {
            errors.Add("Start the subject with a capital letter.");
        }

        if (subject.EndsWith('.'))
        {
            errors.Add("Do not end the subject with a full stop.");
        }

        if (subject.Split(' ', StringSplitOptions.RemoveEmptyEntries).Length < 3)
        {
            errors.Add("Make the subject specific (at least three words).");
        }

        if (subject.Contains(':', StringComparison.Ordinal) && ConventionalPrefix().IsMatch(subject))
        {
            errors.Add("Do not use a 'type:' prefix; write a plain imperative sentence.");
        }

        if (firstWord.EndsWith("ed", StringComparison.OrdinalIgnoreCase) || firstWord.EndsWith("ing", StringComparison.OrdinalIgnoreCase) || ThirdPersonVerbs.Contains(firstWord))
        {
            errors.Add($"Use the imperative mood ('Fix', 'Add', 'Show'), not '{firstWord}'.");
        }

        if (lines.Length > 1 && lines[1].Trim().Length > 0)
        {
            errors.Add("Leave a blank line between the subject and the body.");
        }

        if (AiAttribution().IsMatch(message))
        {
            errors.Add("Remove the AI attribution (Co-authored-by, 'Generated with', Copilot and similar).");
        }

        return errors;
    }

    /// <summary>Azure DevOps ids referenced in the message as AB#123456.</summary>
    public static IReadOnlyList<int> BugIds(string message) =>
        [.. BoardsLink().Matches(message).Select(m => int.Parse(m.Groups[1].Value, System.Globalization.CultureInfo.InvariantCulture)).Distinct()];

    [GeneratedRegex(@"^(feat|fix|chore|docs|refactor|test|build|ci|perf|style)(\(.+\))?!?:", RegexOptions.IgnoreCase)]
    private static partial Regex ConventionalPrefix();

    [GeneratedRegex(@"co-authored-by|generated (with|by)|\bcopilot\b|chatgpt|\bclaude\b|\bai[- ]generated\b|🤖", RegexOptions.IgnoreCase)]
    private static partial Regex AiAttribution();

    [GeneratedRegex(@"\bAB#(\d+)\b")]
    private static partial Regex BoardsLink();
}
