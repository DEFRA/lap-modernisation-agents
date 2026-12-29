using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

namespace AdoBugFix;

/// <summary>Git operations on the target repository (apha-cdc-apps), with the safety rules the agent must not bypass.</summary>
internal sealed partial class GitRepository
{
    public const string WorkFolderName = ".ado-bug-fix";
    private const string WorkFolderPattern = "/" + WorkFolderName + "/";
    private static readonly string[] ProtectedBranches = ["main", "master", "develop", "release", "production"];

    private GitRepository(string root) => Root = root;

    public string Root { get; }

    public static GitRepository Open(string? path)
    {
        if (string.IsNullOrWhiteSpace(path))
        {
            throw new ToolException("The target repository path is not set. Pass --repo <path> or set Target:RepositoryPath in appsettings.Local.json.", 2);
        }

        var result = ProcessRunner.Run("git", ["-C", path, "rev-parse", "--show-toplevel"]);
        return result.Succeeded
            ? new GitRepository(result.StandardOutput.Trim().Replace('/', Path.DirectorySeparatorChar))
            : throw new ToolException($"{path} is not a git repository.", 2);
    }

    public static bool IsProtected(string branch) =>
        ProtectedBranches.Contains(branch, StringComparer.OrdinalIgnoreCase) || branch.StartsWith("release/", StringComparison.OrdinalIgnoreCase);

    /// <summary>
    /// Working folder for one feature branch (bug briefs, commit message, PR body, verify result). It sits in the repository so the
    /// agent can edit it, and is listed in .git/info/exclude (local only, never committed) so git ignores it.
    /// </summary>
    public string WorkFolder(string? branch)
    {
        var exclude = Path.Combine(Git("rev-parse", "--absolute-git-dir").Trim(), "info", "exclude");
        Directory.CreateDirectory(Path.GetDirectoryName(exclude)!);
        var existing = File.Exists(exclude) ? File.ReadAllText(exclude) : string.Empty;
        if (!existing.Split('\n').Any(l => l.Trim() == WorkFolderPattern))
        {
            File.AppendAllText(exclude, (existing.Length == 0 || existing.EndsWith('\n') ? string.Empty : "\n") + WorkFolderPattern + "\n");
        }

        var folder = Path.Combine(Root, WorkFolderName, SafeName().Replace(branch ?? "unassigned", "-"));
        Directory.CreateDirectory(folder);
        return folder;
    }

    public string CurrentBranch() => Git("rev-parse", "--abbrev-ref", "HEAD").Trim();

    public IReadOnlyList<string> StatusLines() =>
        [.. Git("status", "--porcelain").Split('\n', StringSplitOptions.RemoveEmptyEntries).Select(l => l.TrimEnd('\r'))];

    public IReadOnlyList<string> StagedFiles() =>
        [.. Git("diff", "--cached", "--name-only").Split('\n', StringSplitOptions.RemoveEmptyEntries).Select(l => l.Trim())];

    /// <summary>Files changed but not staged, or untracked: they would not be part of the commit the checks were run on.</summary>
    public IReadOnlyList<string> UnstagedOrUntracked() =>
        [.. StatusLines().Where(l => l.Length > 1 && (l[1] != ' ' || l.StartsWith("??", StringComparison.Ordinal))).Select(l => l[3..])];

    public string StagedDiffHash() =>
        Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(Git("diff", "--cached", "--binary")))).ToLowerInvariant();

    public (string Name, string Email) Identity() =>
        (Run("config", "user.name").StandardOutput.Trim(), Run("config", "user.email").StandardOutput.Trim());

    /// <summary>Commits must carry the human's identity, never an AI or bot account.</summary>
    public void RequireHumanIdentity()
    {
        var (name, email) = Identity();
        if (string.IsNullOrWhiteSpace(name) || string.IsNullOrWhiteSpace(email))
        {
            throw new ToolException("git user.name/user.email are not set. Ask the human to configure their own identity.", 2);
        }

        if (BotIdentity().IsMatch(name) || BotIdentity().IsMatch(email))
        {
            throw new ToolException($"The git identity '{name} <{email}>' looks like an AI or bot account. Commits must use the human's identity.", 2);
        }
    }

    /// <summary>Creates the feature branch from the latest origin base branch, in this clone, refusing a dirty tree.</summary>
    public string CreateBranch(string name, string baseBranch)
    {
        if (IsProtected(name))
        {
            throw new ToolException($"'{name}' is a protected branch name.", 2);
        }

        if (!Run("check-ref-format", "--branch", name).Succeeded)
        {
            throw new ToolException($"'{name}' is not a valid branch name.", 2);
        }

        var dirty = StatusLines();
        if (dirty.Count > 0)
        {
            throw new ToolException(
                $"The working tree of {Root} has {dirty.Count} uncommitted change(s). Commit, stash or discard them yourself, then rerun:{Environment.NewLine}  " +
                string.Join(Environment.NewLine + "  ", dirty.Take(10)), 2);
        }

        RequireSuccess(Run("fetch", "origin", "--prune"), "git fetch origin");

        if (Run("rev-parse", "--verify", "--quiet", $"refs/heads/{name}").Succeeded)
        {
            throw new ToolException($"A local branch '{name}' already exists. Choose another name, or switch to it yourself if you mean to continue it.", 2);
        }

        if (!string.IsNullOrWhiteSpace(Git("ls-remote", "--heads", "origin", name)))
        {
            throw new ToolException($"origin already has a branch '{name}'. Choose another name.", 2);
        }

        RequireSuccess(Run("switch", "--no-track", "-c", name, $"origin/{baseBranch}"), $"git switch -c {name} origin/{baseBranch}");
        return Git("rev-parse", "--short", "HEAD").Trim();
    }

    public string Commit(string messageFile)
    {
        RequireSuccess(Run("commit", "-F", messageFile), "git commit");
        return Git("rev-parse", "HEAD").Trim();
    }

    /// <summary>Full commit messages since the base, for finding the AB#ids the branch fixes.</summary>
    public string MessagesSince(string baseRef) => Git("log", "--format=%B", $"{baseRef}..HEAD");

    /// <summary>GitHub's pull request heads on origin; finding a PR this way needs no GitHub CLI.</summary>
    public string PullRequestHeads() => Git("ls-remote", "origin", "refs/pull/*/head");

    public void Push(string branch) => RequireSuccess(Run("push", "-u", "origin", branch), $"git push -u origin {branch}");

    public IReadOnlyList<string> ChangedSince(string baseRef) =>
        [.. Git("diff", "--name-only", $"{baseRef}...HEAD").Split('\n', StringSplitOptions.RemoveEmptyEntries).Select(l => l.Trim())];

    public IReadOnlyList<(string Sha, string Subject)> CommitsSince(string baseRef) =>
        [.. Git("log", "--format=%h%x09%s", $"{baseRef}..HEAD").Split('\n', StringSplitOptions.RemoveEmptyEntries)
            .Select(l => l.Split('\t', 2)).Select(p => (p[0], p.Length > 1 ? p[1] : string.Empty))];

    public string Git(params string[] arguments)
    {
        var result = Run(arguments);
        RequireSuccess(result, "git " + string.Join(' ', arguments));
        return result.StandardOutput;
    }

    public ProcessResult Run(params string[] arguments) => ProcessRunner.Run("git", ["-C", Root, .. arguments]);

    private static void RequireSuccess(ProcessResult result, string what)
    {
        if (!result.Succeeded)
        {
            throw new ToolException($"{what} failed: {result.Tail(800)}");
        }
    }

    [GeneratedRegex(@"[^A-Za-z0-9._-]")]
    private static partial Regex SafeName();

    [GeneratedRegex(@"copilot|\[bot\]|github-actions|\bbot\b|chatgpt|openai|claude|anthropic|noreply@anthropic", RegexOptions.IgnoreCase)]
    private static partial Regex BotIdentity();
}
