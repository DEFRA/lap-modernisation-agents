using AdoBugFix;

namespace AdoBugFix.Tests;

/// <summary>Runs against a throw-away repository with a local bare "origin", so no network is used.</summary>
public sealed class GitRepositoryTests : IDisposable
{
    private readonly string root = Directory.CreateTempSubdirectory("adobugfix-git-").FullName;
    private readonly string origin;
    private readonly string clone;

    public GitRepositoryTests()
    {
        origin = Path.Combine(root, "origin.git");
        clone = Path.Combine(root, "work");
        Git(root, "init", "--bare", origin);
        Git(origin, "symbolic-ref", "HEAD", "refs/heads/main");
        Git(root, "clone", origin, clone);
        Git(clone, "config", "user.name", "Jo Bloggs");
        Git(clone, "config", "user.email", "jo.bloggs@example.gov.uk");
        Git(clone, "config", "core.autocrlf", "false");
        Git(clone, "symbolic-ref", "HEAD", "refs/heads/main");
        File.WriteAllText(Path.Combine(clone, "readme.md"), "hello\n");
        Git(clone, "add", "readme.md");
        Git(clone, "commit", "-m", "Add the readme file");
        Git(clone, "push", "-u", "origin", "main");
    }

    public void Dispose()
    {
        foreach (var file in Directory.EnumerateFiles(root, "*", SearchOption.AllDirectories))
        {
            File.SetAttributes(file, FileAttributes.Normal);
        }

        Directory.Delete(root, recursive: true);
    }

    [Fact]
    public void Creates_the_feature_branch_from_origin()
    {
        var repo = GitRepository.Open(clone);

        repo.CreateBranch("bugfix/set101", "main");

        Assert.Equal("bugfix/set101", repo.CurrentBranch());
        Assert.Empty(repo.CommitsSince("origin/main"));
    }

    [Theory]
    [InlineData("main")]
    [InlineData("release/1.2")]
    [InlineData("bad..name")]
    public void Refuses_protected_or_invalid_names(string name) =>
        Assert.Equal(2, Assert.Throws<ToolException>(() => GitRepository.Open(clone).CreateBranch(name, "main")).ExitCode);

    [Fact]
    public void Refuses_a_dirty_tree_and_an_existing_branch()
    {
        var repo = GitRepository.Open(clone);
        File.WriteAllText(Path.Combine(clone, "new.txt"), "x");
        Assert.Contains("uncommitted", Assert.Throws<ToolException>(() => repo.CreateBranch("bugfix/a", "main")).Message, StringComparison.Ordinal);

        File.Delete(Path.Combine(clone, "new.txt"));
        repo.CreateBranch("bugfix/a", "main");
        Git(clone, "checkout", "main");
        Assert.Contains("already exists", Assert.Throws<ToolException>(() => repo.CreateBranch("bugfix/a", "main")).Message, StringComparison.Ordinal);
    }

    [Fact]
    public void Keeps_the_work_folder_out_of_git()
    {
        var repo = GitRepository.Open(clone);

        var folder = repo.WorkFolder("bugfix/set101");
        File.WriteAllText(Path.Combine(folder, "bug-1.md"), "brief");
        repo.WorkFolder("bugfix/set101");

        Assert.EndsWith(Path.Combine(GitRepository.WorkFolderName, "bugfix-set101"), folder, StringComparison.Ordinal);
        Assert.Empty(repo.StatusLines());
        var exclude = File.ReadAllLines(Path.Combine(clone, ".git", "info", "exclude"));
        Assert.Single(exclude, l => l == "/.ado-bug-fix/");
    }

    [Fact]
    public void Tracks_staged_and_loose_changes()
    {
        var repo = GitRepository.Open(clone);
        var before = repo.StagedDiffHash();
        File.WriteAllText(Path.Combine(clone, "readme.md"), "hello world\n");
        File.WriteAllText(Path.Combine(clone, "untracked.txt"), "x");

        Assert.Equal(new[] { "readme.md", "untracked.txt" }, repo.UnstagedOrUntracked());
        Git(clone, "add", "readme.md");

        Assert.Equal(new[] { "readme.md" }, repo.StagedFiles());
        Assert.Equal(new[] { "untracked.txt" }, repo.UnstagedOrUntracked());
        Assert.NotEqual(before, repo.StagedDiffHash());
    }

    [Fact]
    public void Commits_with_the_message_file()
    {
        var repo = GitRepository.Open(clone);
        repo.CreateBranch("bugfix/b", "main");
        File.WriteAllText(Path.Combine(clone, "readme.md"), "fixed\n");
        Git(clone, "add", "readme.md");
        var message = Path.Combine(root, "message.txt");
        File.WriteAllText(message, "Fix the readme greeting text\n\nAB#797083\n");

        repo.Commit(message);

        var commit = Assert.Single(repo.CommitsSince("origin/main"));
        Assert.Equal("Fix the readme greeting text", commit.Subject);
        Assert.Equal(new[] { 797083 }, CommitMessageRules.BugIds(repo.MessagesSince("origin/main")));
    }

    [Theory]
    [InlineData("GitHub Copilot", "jo@example.gov.uk")]
    [InlineData("Jo Bloggs", "41898282+github-actions[bot]@users.noreply.github.com")]
    [InlineData("Claude", "noreply@anthropic.com")]
    public void Refuses_ai_or_bot_identities(string name, string email)
    {
        Git(clone, "config", "user.name", name);
        Git(clone, "config", "user.email", email);

        Assert.Throws<ToolException>(() => GitRepository.Open(clone).RequireHumanIdentity());
    }

    [Fact]
    public void Accepts_a_human_identity() => GitRepository.Open(clone).RequireHumanIdentity();

    [Fact]
    public void Refuses_a_folder_that_is_not_a_repository() =>
        Assert.Throws<ToolException>(() => GitRepository.Open(root));

    [Fact]
    public void Finds_the_pull_request_for_a_commit_without_the_github_cli()
    {
        var repo = GitRepository.Open(clone);
        var head = repo.Git("rev-parse", "HEAD").Trim();
        Git(origin, "update-ref", "refs/pull/7/head", head);
        Git(origin, "update-ref", "refs/pull/12/head", head);
        Git(origin, "update-ref", "refs/pull/12/merge", head);
        File.WriteAllText(Path.Combine(clone, "readme.md"), "other\n");
        Git(clone, "commit", "-am", "Change the readme text again");
        Git(clone, "push", "origin", "HEAD:refs/heads/other");
        Git(origin, "update-ref", "refs/pull/9/head", repo.Git("rev-parse", "HEAD").Trim());

        Assert.Equal([7, 12], PullRequestLinks.NumbersForCommit(repo.PullRequestHeads(), head));
    }

    [Fact]
    public void Find_pr_records_the_link_or_waits_for_the_pull_request()
    {
        var settings = new ToolSettings("org", "project", null, "test", "7.1", "7.1-preview.4", ["Active"], "DEFRA/apha-cdc-apps", "main", null, "CDC.slnx");
        var commands = new Commands(settings, new Options(["--repo", clone]));

        Assert.Equal(3, Assert.Throws<ToolException>(() => commands.FindPullRequest()).ExitCode);

        Git(origin, "update-ref", "refs/pull/42/head", GitRepository.Open(clone).Git("rev-parse", "HEAD").Trim());

        Assert.Equal(0, commands.FindPullRequest());
        var record = System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(Path.Combine(clone, GitRepository.WorkFolderName, "main", "pr.json")))!;
        Assert.Equal("https://github.com/DEFRA/apha-cdc-apps/pull/42", record["url"]!.GetValue<string>());
    }

    private static void Git(string workingDirectory, params string[] arguments)
    {
        var result = ProcessRunner.Run("git", arguments, workingDirectory);
        Assert.True(result.Succeeded, $"git {string.Join(' ', arguments)}: {result.Combined}");
    }
}
