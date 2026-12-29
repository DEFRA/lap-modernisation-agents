using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace AdoBugFix;

/// <summary>The tool's commands. Each returns the process exit code: 0 done, 1 error, 2 a rule refused the action, 3 waiting for a human action.</summary>
internal sealed partial class Commands(ToolSettings settings, Options options)
{
    private const string VerifyResultFile = "verify-result.json";
    private static readonly JsonSerializerOptions Indented = new() { WriteIndented = true };
    private static readonly string[] ClosedStates = ["Resolved", "Closed", "Done", "Removed"];

    public static int Usage()
    {
        Console.WriteLine("""
            AdoBugFix - Azure DevOps work item helper for the ado-bug-fix-orchestrator and ado-feature-implementation agents.
            --type <work item type> applies to check, fetch and set-state: default Bug; the feature agent passes "User Story".

            Read-only
              check     [--repo <path>] [--offline]       Prerequisites: PAT present (never shown), ADO access, git, gh, .NET, target repo.
              fetch     --ids 797083,796952 [--branch <b>] Briefs (fields, comments, attachments) into the repo's .ado-bug-fix/<b>/ folder,
                                                           named <type>-<id>.md (bug-797083.md, user-story-797083.md).
              labels    [--level patch|minor|major]        Release labels required by the components the branch changes.
              find-pr   [--sha <commit>]                   Link of the PR whose head is the commit (default HEAD); needs no GitHub CLI.
              hook      pre-tool-use                       preToolUse hook: reads the event JSON on stdin, prints a decision.

            Local changes (target repo)
              branch    --name <b> [--base main]           Create <b> from the latest origin/<base>; refuses a dirty tree or an existing branch.
              verify                                       restore, format, Release build (warnings as errors), tests, vulnerable packages
                                                           on the staged changes; records the result for commit.
              commit    --message-file <f>                 Commit the verified staged changes with the human's git identity.

            Remote changes (need --confirmed-by "<name of the person accountable for the run>")
              set-state --ids <ids> --state Active [--reopen]
              comment   --id <id> --file <markdown> [--again]
              push
              pr        --title <t> --body-file <f> --labels release:web:patch[,release:api:patch] [--open]
                        Reports an existing PR for the pushed commit. Without a signed-in GitHub CLI it saves a pre-filled
                        link instead (--open opens it in the browser) and exits 3; then run find-pr.

            Exit codes: 0 done, 1 error, 2 refused by a rule, 3 waiting for a human action (read the message).
            """);
        return 0;
    }

    /// <summary>The folder holding AdoBugFix.csproj and the settings files, found from the build output folder.</summary>
    public static string ToolDirectory()
    {
        for (var folder = new DirectoryInfo(AppContext.BaseDirectory); folder is not null; folder = folder.Parent)
        {
            if (File.Exists(Path.Combine(folder.FullName, "AdoBugFix.csproj")))
            {
                return folder.FullName;
            }
        }

        return AppContext.BaseDirectory;
    }

    public static int Hook(IReadOnlyList<string> arguments)
    {
        if (arguments.Count == 0 || arguments[0] != "pre-tool-use")
        {
            throw new ToolException("Usage: hook pre-tool-use < event.json", 2);
        }

        HookDecision decision;
        try
        {
            decision = HookPolicy.Evaluate(Console.In.ReadToEnd());
        }
        catch (Exception exception) when (exception is IOException or RegexMatchTimeoutException or InvalidOperationException or FormatException)
        {
            // A crashing preToolUse hook denies every tool call; asking keeps the human in control instead.
            decision = new HookDecision("ask", $"ado-bug-fix hook could not evaluate this call ({exception.GetType().Name}).");
        }

        Console.Out.Write(decision.ToJson());
        return 0;
    }

    public async Task<int> CheckAsync()
    {
        var problems = new List<string>();
        Console.WriteLine($"Azure DevOps : {settings.Organization}/{settings.Project}");
        Console.WriteLine($"PAT          : {(settings.Pat is null ? "missing" : "present (" + settings.PatSource + ")")}");
        if (settings.Pat is null)
        {
            problems.Add($"Copy appsettings.Local.example.json to {ToolSettings.LocalFileName} in {ToolDirectory()} and set AzureDevOps:Pat " +
                $"(scope Work Items: Read & write), or set the {ToolSettings.PatVariable} environment variable. Never paste the PAT into chat.");
        }
        else if (!options.Has("offline"))
        {
            try
            {
                using var ado = new AzureDevOpsClient(settings);
                var states = await ado.GetStatesAsync(WorkItemType, CancellationToken.None);
                var names = (states["value"] as JsonArray ?? new JsonArray()).Select(s => s?["name"]?.GetValue<string>()).OfType<string>().ToList();
                Console.WriteLine($"ADO access   : PAT accepted. {WorkItemType} states: {string.Join(", ", names)}");
                var unknown = settings.AllowedStates.Where(s => !names.Contains(s, StringComparer.OrdinalIgnoreCase)).ToList();
                if (unknown.Count > 0)
                {
                    problems.Add($"The {WorkItemType} type in {settings.Project} has no state {string.Join(", ", unknown)}; fix AzureDevOps:AllowedStates.");
                }
            }
            catch (ToolException exception)
            {
                Console.WriteLine("ADO access   : failed");
                problems.Add(exception.Message);
            }
        }

        try
        {
            var repo = Repo();
            var dirty = repo.StatusLines().Count;
            var origin = repo.Run("remote", "get-url", "origin").StandardOutput.Trim();
            var originMatches = origin.Contains(settings.GitHubRepository, StringComparison.OrdinalIgnoreCase);
            Console.WriteLine($"Repository   : {repo.Root}");
            Console.WriteLine($"origin       : {(originMatches ? settings.GitHubRepository : "does not point at " + settings.GitHubRepository)}");
            Console.WriteLine($"Branch       : {repo.CurrentBranch()}");
            Console.WriteLine($"Working tree : {(dirty == 0 ? "clean" : $"{dirty} uncommitted change(s)")}");
            if (!originMatches)
            {
                problems.Add($"The target repository's origin is not {settings.GitHubRepository}.");
            }

            var (name, email) = repo.Identity();
            Console.WriteLine($"git identity : {(name.Length == 0 ? "user.name not set" : name)}{(email.Length == 0 ? ", user.email not set" : string.Empty)}");
        }
        catch (ToolException exception)
        {
            problems.Add(exception.Message);
        }

        var gh = ProcessRunner.IsAvailable("gh", "--version");
        var ghSignedIn = gh && ProcessRunner.Run("gh", ["auth", "status", "--hostname", "github.com"], timeout: TimeSpan.FromSeconds(30)).Succeeded;
        Console.WriteLine($"GitHub CLI   : {(!gh ? "not installed" : ghSignedIn ? "installed, signed in" : "installed, not signed in")}");
        if (!gh)
        {
            problems.Add("Install the GitHub CLI (winget install --id GitHub.cli), open a new terminal, then run gh auth login. Needed only for the draft PR.");
        }
        else if (!ghSignedIn)
        {
            problems.Add("Run gh auth login (GitHub.com, HTTPS, sign in with a browser). Needed only for the draft PR.");
        }

        var dotnet = ProcessRunner.Run("dotnet", ["--version"], timeout: TimeSpan.FromSeconds(60));
        Console.WriteLine($".NET SDK     : {(dotnet.Succeeded ? dotnet.StandardOutput.Trim() : "not found")}");

        if (problems.Count == 0)
        {
            Console.WriteLine("All prerequisites are met.");
            return 0;
        }

        Console.WriteLine();
        Console.WriteLine("To fix:");
        foreach (var problem in problems)
        {
            Console.WriteLine($"- {problem}");
        }

        return 2;
    }

    public async Task<int> FetchAsync()
    {
        var ids = options.GetIds("ids");
        var folder = Repo().WorkFolder(options.Get("branch"));
        var prefix = FilePrefix(WorkItemType);
        using var ado = new AzureDevOpsClient(settings);
        foreach (var id in ids)
        {
            var item = await ado.GetWorkItemAsync(id, CancellationToken.None);
            var comments = await ado.GetCommentsAsync(id, CancellationToken.None);
            var brief = BugBrief.From(item, comments, settings.WorkItemUrl(id));

            var saved = new List<string>();
            var attachmentFolder = Path.Combine(folder, $"{prefix}-{id}-attachments");
            foreach (var url in brief.ImageUrls)
            {
                var bytes = await ado.DownloadAsync(url, CancellationToken.None);
                if (bytes is null)
                {
                    saved.Add($"not downloaded (outside {settings.Organization} or too large): {url}");
                    continue;
                }

                Directory.CreateDirectory(attachmentFolder);
                var path = Path.Combine(attachmentFolder, $"{saved.Count + 1:00}-{AttachmentName(url)}");
                await File.WriteAllBytesAsync(path, bytes);
                saved.Add(path);
            }

            await File.WriteAllTextAsync(Path.Combine(folder, $"{prefix}-{id}.md"), brief.ToMarkdown(saved));
            await File.WriteAllTextAsync(Path.Combine(folder, $"{prefix}-{id}.json"), new JsonObject
            {
                ["workItem"] = item.DeepClone(),
                ["comments"] = comments.DeepClone()
            }.ToJsonString(Indented));

            Console.WriteLine($"{id}  {brief.Type}  [{brief.State}]  rev {brief.Revision}  {brief.Title}");
            Console.WriteLine($"         repro steps: {Describe(brief.ReproSteps)}; description: {Describe(brief.Description)}; " +
                $"acceptance criteria: {Describe(brief.AcceptanceCriteria)}; {brief.Comments.Count} comment(s); {saved.Count} attachment(s)");
            Console.WriteLine($"         brief: {prefix}-{id}.md");
            if (!brief.Type.Equals(WorkItemType, StringComparison.OrdinalIgnoreCase))
            {
                Console.WriteLine($"         WARNING: {id} is a {brief.Type}, not a {WorkItemType}.");
            }
        }

        Console.WriteLine($"Briefs: {folder}");
        return 0;
    }

    public async Task<int> SetStateAsync()
    {
        var ids = options.GetIds("ids");
        var state = options.Require("state");
        var allowed = settings.AllowedStates.FirstOrDefault(s => s.Equals(state, StringComparison.OrdinalIgnoreCase))
            ?? throw new ToolException($"State '{state}' is not allowed. Allowed: {string.Join(", ", settings.AllowedStates)} (AzureDevOps:AllowedStates).", 2);
        var requestedBy = options.RequireConfirmation();

        using var ado = new AzureDevOpsClient(settings);
        var briefs = new List<BugBrief>();
        foreach (var id in ids)
        {
            var brief = BugBrief.From(await ado.GetWorkItemAsync(id, CancellationToken.None), null, settings.WorkItemUrl(id));
            if (!brief.Type.Equals(WorkItemType, StringComparison.OrdinalIgnoreCase))
            {
                throw new ToolException($"{id} is a {brief.Type}, not a {WorkItemType}. No state was changed.", 2);
            }

            if (ClosedStates.Contains(brief.State, StringComparer.OrdinalIgnoreCase) && !options.Has("reopen"))
            {
                throw new ToolException($"{id} is {brief.State}. Reopening needs the human's agreement: rerun with --reopen. No state was changed.", 2);
            }

            briefs.Add(brief);
        }

        foreach (var brief in briefs)
        {
            if (brief.State.Equals(allowed, StringComparison.OrdinalIgnoreCase))
            {
                Console.WriteLine($"{brief.Id}: already {brief.State}, unchanged.");
                continue;
            }

            var updated = await ado.UpdateStateAsync(brief.Id, allowed, brief.Revision, CancellationToken.None);
            Console.WriteLine($"{brief.Id}: {brief.State} -> {updated["fields"]?["System.State"]} (rev {updated["rev"]}), on behalf of {requestedBy}. {brief.Url}");
        }

        return 0;
    }

    public async Task<int> CommentAsync()
    {
        var ids = options.GetIds("id");
        if (ids.Count != 1)
        {
            throw new ToolException("comment takes exactly one --id; post each bug's comment separately.", 2);
        }

        var id = ids[0];
        var markdown = ReadInputFile("file");
        RefuseSecrets(markdown, "comment");
        var requestedBy = options.RequireConfirmation();

        using var ado = new AzureDevOpsClient(settings);
        var html = HtmlText.MarkdownToHtml(markdown);
        var wanted = Normalise(HtmlText.ToPlainText(html));
        var existing = await ado.GetCommentsAsync(id, CancellationToken.None);
        var duplicate = (existing["comments"] as JsonArray ?? new JsonArray()).OfType<JsonObject>()
            .Any(c => Normalise(HtmlText.ToPlainText(c["text"]?.GetValue<string>())) == wanted);
        if (duplicate && !options.Has("again"))
        {
            Console.WriteLine($"{id}: the same comment is already in the discussion; not posted again (use --again to post anyway).");
            return 0;
        }

        var posted = await ado.AddCommentAsync(id, html, CancellationToken.None);
        Console.WriteLine($"{id}: comment {posted["id"]} posted on behalf of {requestedBy}. {settings.WorkItemUrl(id)}");
        return 0;
    }

    public int Branch()
    {
        var name = options.Require("name");
        var baseBranch = options.Get("base") ?? settings.BaseBranch;
        var repo = Repo();
        var head = repo.CreateBranch(name, baseBranch);
        Console.WriteLine($"Created {name} from origin/{baseBranch} ({head}) in {repo.Root}.");
        Console.WriteLine($"Work folder: {repo.WorkFolder(name)}");
        return 0;
    }

    public int Labels()
    {
        var repo = Repo();
        var level = options.Get("level") ?? "patch";
        var components = ChangedComponents(repo);
        if (components.Count == 0)
        {
            Console.WriteLine($"No release component changed against origin/{settings.BaseBranch}; no release label is needed.");
            return 0;
        }

        Console.WriteLine($"Changed components: {string.Join(", ", components)}");
        Console.WriteLine($"Labels: {string.Join(",", components.Select(c => $"release:{c}:{ValidLevel(level)}"))}");
        return 0;
    }

    public int Verify()
    {
        var repo = Repo();
        var branch = RequireFeatureBranch(repo);
        var staged = repo.StagedFiles();
        if (staged.Count == 0)
        {
            throw new ToolException("Nothing is staged. Stage this bug's changes (git add <files>) and run verify again.", 2);
        }

        RefuseLooseFiles(repo, "verify");
        var folder = repo.WorkFolder(branch);
        var hash = repo.StagedDiffHash();
        var steps = new JsonArray();
        var passed = true;

        bool Step(string name, Func<(bool Ok, string Note)> run)
        {
            Console.WriteLine($"[{name}] running...");
            var clock = Stopwatch.StartNew();
            var (ok, note) = run();
            Console.WriteLine($"[{name}] {(ok ? "passed" : "FAILED")} in {clock.Elapsed.TotalSeconds:0}s{(note.Length > 0 ? ": " + note : string.Empty)}");
            steps.Add(new JsonObject { ["step"] = name, ["passed"] = ok, ["seconds"] = Math.Round(clock.Elapsed.TotalSeconds), ["note"] = note });
            passed &= ok;
            return ok;
        }

        var solution = settings.Solution;
        var ok = Step("restore", () => Simple(Dotnet(repo, "restore", solution)))
            && Step("format", () => Format(repo, folder))
            && Step("build", () => Simple(Dotnet(repo, "build", solution, "--configuration", "Release", "--no-restore", "--warnaserror")))
            && Step("test", () => Test(repo, folder))
            && Step("vulnerable packages", () => Vulnerable(repo));

        if (staged.Any(f => f.EndsWith(".js", StringComparison.OrdinalIgnoreCase)))
        {
            Console.WriteLine("Note: JavaScript files are staged. CI does not run the vitest suite; run npm test in the repository if node_modules is installed.");
        }

        var result = new JsonObject
        {
            ["branch"] = branch,
            ["head"] = repo.Git("rev-parse", "HEAD").Trim(),
            ["stagedDiffSha256"] = hash,
            ["stagedFiles"] = new JsonArray([.. staged.Select(f => (JsonNode?)JsonValue.Create(f))]),
            ["passed"] = ok && passed,
            ["steps"] = steps,
            ["finishedUtc"] = DateTime.UtcNow.ToString("O")
        };
        File.WriteAllText(Path.Combine(folder, VerifyResultFile), result.ToJsonString(Indented));
        Console.WriteLine(ok && passed ? $"Verify passed for {staged.Count} staged file(s)." : "Verify FAILED. Fix the cause, stage the fix and run verify again.");
        return ok && passed ? 0 : 2;
    }

    public int Commit()
    {
        var repo = Repo();
        var branch = RequireFeatureBranch(repo);
        var messageFile = Path.GetFullPath(options.Require("message-file"));
        var message = ReadInputFile("message-file");
        var errors = CommitMessageRules.Check(message).Concat(SecretScan.Find(message, settings.Pat)).ToList();
        if (CommitMessageRules.BugIds(message).Count == 0)
        {
            errors.Add("Reference the bug in the body as AB#<id> so Azure Boards links the commit.");
        }

        if (errors.Count > 0)
        {
            throw new ToolException("The commit message breaks the rules:" + Environment.NewLine + string.Join(Environment.NewLine, errors.Select(e => "- " + e)), 2);
        }

        repo.RequireHumanIdentity();
        if (repo.StagedFiles().Count == 0)
        {
            throw new ToolException("Nothing is staged.", 2);
        }

        RefuseLooseFiles(repo, "commit");
        var resultPath = Path.Combine(repo.WorkFolder(branch), VerifyResultFile);
        var result = File.Exists(resultPath) ? JsonNode.Parse(File.ReadAllText(resultPath)) : null;
        if (result is null || result["passed"]?.GetValue<bool>() != true)
        {
            throw new ToolException("There is no passing verify result for this branch. Run verify on the staged changes first.", 2);
        }

        if (result["stagedDiffSha256"]?.GetValue<string>() != repo.StagedDiffHash())
        {
            throw new ToolException("The staged changes differ from the ones verify checked. Run verify again.", 2);
        }

        var sha = repo.Commit(messageFile);
        File.Delete(resultPath);
        Console.WriteLine($"Committed {sha[..12]} on {branch}: {message.Replace("\r", string.Empty).Split('\n')[0]}");
        return 0;
    }

    public int Push()
    {
        var repo = Repo();
        var branch = RequireFeatureBranch(repo);
        var requestedBy = options.RequireConfirmation();
        if (repo.StatusLines().Count > 0)
        {
            throw new ToolException("The working tree has uncommitted changes. Commit or discard them before pushing.", 2);
        }

        var commits = repo.CommitsSince($"origin/{settings.BaseBranch}");
        if (commits.Count == 0)
        {
            throw new ToolException($"{branch} has no commits ahead of origin/{settings.BaseBranch}.", 2);
        }

        repo.Push(branch);
        Console.WriteLine($"Pushed {branch} with {commits.Count} commit(s) on behalf of {requestedBy}:");
        foreach (var (sha, subject) in commits)
        {
            Console.WriteLine($"  {sha} {subject}");
        }

        return 0;
    }

    public int PullRequest()
    {
        var repo = Repo();
        var branch = RequireFeatureBranch(repo);
        var title = options.Require("title").Trim();
        var bodyFile = Path.GetFullPath(options.Require("body-file"));
        var body = ReadInputFile("body-file");
        var labels = options.GetList("labels");
        var requestedBy = options.RequireConfirmation();

        if (title.Length > 120)
        {
            throw new ToolException("Keep the PR title to 120 characters.", 2);
        }

        RefuseSecrets(title + "\n" + body, "PR title or body");
        var local = repo.Git("rev-parse", "HEAD").Trim();
        var remote = repo.Git("ls-remote", "--heads", "origin", branch).Split('\t', 2)[0].Trim();
        if (remote != local)
        {
            throw new ToolException($"origin/{branch} is not at the local HEAD. Push the branch first.", 2);
        }

        var bugIds = CommitMessageRules.BugIds(repo.MessagesSince($"origin/{settings.BaseBranch}"));
        var unlinked = bugIds.Where(id => !body.Contains($"AB#{id}", StringComparison.Ordinal)).ToList();
        if (unlinked.Count > 0)
        {
            throw new ToolException($"The PR body does not mention {string.Join(", ", unlinked.Select(id => "AB#" + id))} (the bugs this branch fixes).", 2);
        }

        CheckReleaseLabels(repo, labels);
        var folder = repo.WorkFolder(branch);
        var existing = PullRequestLinks.NumbersForCommit(repo.PullRequestHeads(), local);
        if (existing.Count > 0)
        {
            var found = PullRequestLinks.PullUrl(settings.GitHubRepository, existing[^1]);
            SavePullRequest(folder, found, local, requestedBy);
            Console.WriteLine($"A pull request for {branch} already exists: {found}. Nothing created.");
            return 0;
        }

        if (!ProcessRunner.IsAvailable("gh", "--version") || !Gh("auth", "status", "--hostname", "github.com").Succeeded)
        {
            return PreparePullRequestLink(folder, branch, title, body, bodyFile, labels);
        }

        var known = JsonNode.Parse(GhOrThrow("label", "list", "--repo", settings.GitHubRepository, "--limit", "500", "--json", "name")) as JsonArray ?? new JsonArray();
        var names = known.Select(l => l?["name"]?.GetValue<string>()).OfType<string>().ToHashSet(StringComparer.Ordinal);
        var missingLabels = labels.Where(l => !names.Contains(l)).ToList();
        if (missingLabels.Count > 0)
        {
            throw new ToolException($"Label(s) {string.Join(", ", missingLabels)} do not exist in {settings.GitHubRepository}. Ask a maintainer to create them.", 2);
        }

        var open = JsonNode.Parse(GhOrThrow("pr", "list", "--repo", settings.GitHubRepository, "--head", branch, "--state", "open", "--json", "number,url,isDraft")) as JsonArray;
        if (open is { Count: > 0 })
        {
            Console.WriteLine($"A PR from {branch} is already open: {open[0]?["url"]}. Nothing created.");
            return 0;
        }

        List<string> arguments = ["pr", "create", "--repo", settings.GitHubRepository, "--base", settings.BaseBranch, "--head", branch, "--draft", "--title", title, "--body-file", bodyFile];
        foreach (var label in labels)
        {
            arguments.AddRange(["--label", label]);
        }

        var created = GhOrThrow([.. arguments]);
        var url = created.Split('\n', StringSplitOptions.RemoveEmptyEntries).Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("https://", StringComparison.Ordinal)) ?? created.Trim();
        SavePullRequest(folder, url, local, requestedBy);
        Console.WriteLine($"Draft PR created on behalf of {requestedBy}: {url}");
        return 0;
    }

    /// <summary>Records the link of the PR whose head is the current commit, found without the GitHub CLI.</summary>
    public int FindPullRequest()
    {
        var repo = Repo();
        var sha = repo.Git("rev-parse", options.Get("sha") ?? "HEAD").Trim();
        var numbers = PullRequestLinks.NumbersForCommit(repo.PullRequestHeads(), sha);
        if (numbers.Count == 0)
        {
            throw new ToolException($"No pull request on origin has {sha[..8]} as its head yet. Create the draft PR first, or wait a few seconds and run find-pr again.", 3);
        }

        var url = PullRequestLinks.PullUrl(settings.GitHubRepository, numbers[^1]);
        SavePullRequest(repo.WorkFolder(repo.CurrentBranch()), url, sha, null);
        Console.WriteLine($"Pull request for {sha[..8]}: {url}");
        if (numbers.Count > 1)
        {
            Console.WriteLine($"Note: {string.Join(", ", numbers.Select(n => "#" + n))} all have this head; the newest is shown.");
        }

        return 0;
    }

    /// <summary>Without the GitHub CLI the human opens the draft PR from a pre-filled link; exit code 3 means waiting for them.</summary>
    private int PreparePullRequestLink(string folder, string branch, string title, string body, string bodyFile, IReadOnlyList<string> labels)
    {
        var (url, includesBody) = PullRequestLinks.CompareUrl(settings.GitHubRepository, settings.BaseBranch, branch, title, body, labels);
        var linkFile = Path.Combine(folder, "pr-create-url.txt");
        File.WriteAllText(linkFile, url);
        Console.WriteLine("The GitHub CLI is missing or not signed in, so the draft PR was NOT created.");
        Console.WriteLine($"Pre-filled link (title, labels{(includesBody ? ", body" : string.Empty)}): {linkFile}");
        if (options.Has("open"))
        {
            OpenInBrowser(url);
        }

        Console.WriteLine($"On that page: check base '{settings.BaseBranch}' and compare '{branch}'" +
            (labels.Count > 0 ? $", check the label(s) {string.Join(", ", labels)}" : string.Empty) +
            ", then open the arrow next to 'Create pull request' and choose 'Create draft pull request'.");
        if (!includesBody)
        {
            Console.WriteLine($"The body is too long for a link: paste it from {bodyFile}.");
        }

        Console.WriteLine("Then run find-pr to record the PR link.");
        return 3;
    }

    private static void OpenInBrowser(string url)
    {
        try
        {
            Process.Start(new ProcessStartInfo(url) { UseShellExecute = true })?.Dispose();
            Console.WriteLine("Opened in your default browser.");
        }
        catch (Exception exception) when (exception is System.ComponentModel.Win32Exception or InvalidOperationException)
        {
            Console.WriteLine("Could not open a browser; open the link from the file.");
        }
    }

    private static void SavePullRequest(string folder, string url, string headSha, string? requestedBy)
    {
        var record = new JsonObject { ["url"] = url, ["headSha"] = headSha };
        if (requestedBy is not null)
        {
            record["requestedBy"] = requestedBy;
        }

        File.WriteAllText(Path.Combine(folder, "pr.json"), record.ToJsonString(Indented));
    }

    internal static string AttachmentName(string url)
    {
        var query = Uri.TryCreate(url, UriKind.Absolute, out var uri) ? uri.Query.TrimStart('?') : string.Empty;
        var name = query.Split('&')
            .Select(p => p.Split('=', 2))
            .Where(p => p.Length == 2 && p[0].Equals("fileName", StringComparison.OrdinalIgnoreCase))
            .Select(p => Uri.UnescapeDataString(p[1].Replace('+', ' ')))
            .FirstOrDefault() ?? "attachment";
        name = UnsafeFileCharacters().Replace(Path.GetFileName(name), "_").Trim('.', '_');
        return name.Length == 0 ? "attachment" : name.Length > 80 ? name[^80..] : name;
    }

    private GitRepository Repo() => GitRepository.Open(options.Get("repo") ?? settings.RepositoryPath);

    /// <summary>The work item type the command expects: --type, default Bug (the feature agent passes "User Story").</summary>
    private string WorkItemType => options.Get("type") is { Length: > 0 } type && type != "true" ? type.Trim() : "Bug";

    /// <summary>Brief file name prefix for a work item type: "Bug" gives bug, "User Story" gives user-story.</summary>
    internal static string FilePrefix(string workItemType)
    {
        var slug = UnsafeFileCharacters().Replace(string.Join("-", workItemType.ToLowerInvariant().Split(' ', StringSplitOptions.RemoveEmptyEntries)), "-");
        return slug.Trim('-', '.').Length == 0 ? "work-item" : slug.Trim('-', '.');
    }

    private static string RequireFeatureBranch(GitRepository repo)
    {
        var branch = repo.CurrentBranch();
        return branch == "HEAD" || GitRepository.IsProtected(branch)
            ? throw new ToolException($"The repository is on '{branch}'. Work only on the feature branch created by the branch command.", 2)
            : branch;
    }

    private static void RefuseLooseFiles(GitRepository repo, string action)
    {
        var loose = repo.UnstagedOrUntracked();
        if (loose.Count > 0)
        {
            throw new ToolException(
                $"Cannot {action}: these changes are not staged, so they would not be checked or committed. Stage them or discard them:" +
                Environment.NewLine + string.Join(Environment.NewLine, loose.Take(20).Select(f => "  " + f)), 2);
        }
    }

    private void RefuseSecrets(string text, string what)
    {
        var findings = SecretScan.Find(text, settings.Pat);
        if (findings.Count > 0)
        {
            throw new ToolException($"The {what} was not sent: {string.Join(" ", findings)}", 2);
        }
    }

    private string ReadInputFile(string option)
    {
        var path = options.Require(option);
        if (!File.Exists(path))
        {
            throw new ToolException($"--{option}: file not found: {path}", 2);
        }

        var text = File.ReadAllText(path);
        return string.IsNullOrWhiteSpace(text) ? throw new ToolException($"--{option}: {path} is empty.", 2) : text;
    }

    private IReadOnlyList<string> ChangedComponents(GitRepository repo)
    {
        var workflow = ReleaseLabels.FindWorkflow(repo.Root)
            ?? throw new ToolException("No workflow with a dorny/paths-filter block was found, so the release labels cannot be worked out.", 2);
        var filters = ReleaseLabels.ReadFilters(File.ReadAllText(workflow));
        return ReleaseLabels.AffectedComponents(filters, repo.ChangedSince($"origin/{settings.BaseBranch}"));
    }

    /// <summary>Same contract as the repository's release-label-validation job: exactly one release:&lt;component&gt;:&lt;level&gt; per changed component.</summary>
    private void CheckReleaseLabels(GitRepository repo, IReadOnlyList<string> labels)
    {
        var errors = new List<string>();
        if (labels.Any(l => GenericReleaseLabel().IsMatch(l)))
        {
            errors.Add("Generic release:patch/minor/major labels are not allowed.");
        }

        var components = ChangedComponents(repo);
        foreach (var component in components)
        {
            var count = labels.Count(l => Regex.IsMatch(l, $"^release:{Regex.Escape(component)}:(patch|minor|major)$", RegexOptions.None, TimeSpan.FromSeconds(1)));
            if (count != 1)
            {
                errors.Add($"{component} changed, so exactly one release:{component}:patch|minor|major label is needed (found {count}).");
            }
        }

        foreach (var extra in labels.Where(l => l.StartsWith("release:", StringComparison.Ordinal) && !components.Any(c => l.StartsWith($"release:{c}:", StringComparison.Ordinal))))
        {
            Console.WriteLine($"Note: {extra} is for a component this branch does not change; CI ignores it.");
        }

        if (errors.Count > 0)
        {
            throw new ToolException(string.Join(Environment.NewLine, errors) + Environment.NewLine + "Run the labels command to see the required labels.", 2);
        }
    }

    private static string ValidLevel(string level) =>
        level is "patch" or "minor" or "major" ? level : throw new ToolException("--level must be patch, minor or major.", 2);

    private ProcessResult Dotnet(GitRepository repo, params string[] arguments) =>
        ProcessRunner.Run("dotnet", arguments, repo.Root, TimeSpan.FromMinutes(30));

    private static (bool, string) Simple(ProcessResult result) => (result.Succeeded, result.Succeeded ? string.Empty : Environment.NewLine + result.Tail(3000));

    /// <summary>dotnet format as CI runs it. Line-ending-only differences are ignored when .gitattributes makes git store LF.</summary>
    private (bool, string) Format(GitRepository repo, string folder)
    {
        var reportFolder = Path.Combine(folder, "format-report");
        Directory.CreateDirectory(reportFolder);
        var result = Dotnet(repo, "format", settings.Solution, "--verify-no-changes", "--no-restore", "--report", reportFolder);
        if (result.Succeeded)
        {
            return (true, string.Empty);
        }

        var report = Path.Combine(reportFolder, "format-report.json");
        if (!File.Exists(report))
        {
            return (false, Environment.NewLine + result.Tail(3000));
        }

        var gitAttributes = Path.Combine(repo.Root, ".gitattributes");
        var lfNormalised = File.Exists(gitAttributes) && File.ReadAllLines(gitAttributes).Any(l => LfAttribute().IsMatch(l));
        var findings = (JsonNode.Parse(File.ReadAllText(report)) as JsonArray ?? new JsonArray())
            .OfType<JsonObject>()
            .SelectMany(d => (d["FileChanges"] as JsonArray ?? new JsonArray()).OfType<JsonObject>()
                .Select(c => (File: Path.GetRelativePath(repo.Root, d["FilePath"]?.GetValue<string>() ?? "?"), Line: c["LineNumber"]?.GetValue<int>() ?? 0, Id: c["DiagnosticId"]?.GetValue<string>() ?? "?")))
            .Where(f => !(lfNormalised && f.Id == "ENDOFLINE"))
            .ToList();

        return findings.Count == 0
            ? (true, "only line-ending differences, which git normalises to LF (.gitattributes)")
            : (false, $"{findings.Count} formatting issue(s); run dotnet format {settings.Solution} to fix:" + Environment.NewLine +
                string.Join(Environment.NewLine, findings.Take(25).Select(f => $"  {f.File}:{f.Line} {f.Id}")));
    }

    /// <summary>dotnet test as CI runs it, retrying only the known coverlet "end of the stream" failure that CI also retries.</summary>
    private (bool, string) Test(GitRepository repo, string folder)
    {
        ProcessResult? result = null;
        for (var attempt = 1; attempt <= 3; attempt++)
        {
            result = Dotnet(repo, "test", settings.Solution, "--configuration", "Release", "--no-build", "--no-restore",
                "--results-directory", Path.Combine(folder, "test-results"));
            if (result.Succeeded || !result.Combined.Contains("Unable to read beyond the end of the stream", StringComparison.Ordinal))
            {
                break;
            }

            Console.WriteLine($"[test] coverlet stream error (attempt {attempt} of 3), retrying...");
        }

        var summary = string.Join(Environment.NewLine, result!.StandardOutput.Split('\n')
            .Select(l => l.Trim())
            .Where(l => TestSummaryLine().IsMatch(l))
            .Distinct());
        return (result.Succeeded, result.Succeeded ? Environment.NewLine + summary : Environment.NewLine + result.Tail(4000));
    }

    /// <summary>The security-scans job's NuGet check: High or Critical findings, or scan errors, fail.</summary>
    private (bool, string) Vulnerable(GitRepository repo)
    {
        var result = Dotnet(repo, "list", settings.Solution, "package", "--vulnerable", "--include-transitive", "--no-restore", "--format", "json", "--output-version", "1");
        JsonNode? report;
        try
        {
            report = JsonNode.Parse(result.StandardOutput);
        }
        catch (JsonException)
        {
            return (false, "could not read the scan output:" + Environment.NewLine + result.Tail(1500));
        }

        var scanErrors = (report?["problems"] as JsonArray ?? new JsonArray()).OfType<JsonObject>()
            .Count(p => string.Equals(p["level"]?.GetValue<string>(), "error", StringComparison.OrdinalIgnoreCase));
        var findings = Descendants(report)
            .Where(o => o["vulnerabilities"] is JsonArray)
            .SelectMany(p => ((JsonArray)p["vulnerabilities"]!).OfType<JsonObject>()
                .Select(v => $"{p["id"]} {p["resolvedVersion"]} {v["severity"]}"))
            .Distinct()
            .ToList();
        var blocking = findings.Where(f => f.EndsWith(" High", StringComparison.Ordinal) || f.EndsWith(" Critical", StringComparison.Ordinal)).ToList();

        if (scanErrors > 0)
        {
            return (false, $"the scan reported {scanErrors} error(s), so its result cannot be trusted");
        }

        return blocking.Count > 0
            ? (false, "High/Critical: " + string.Join("; ", blocking))
            : (true, findings.Count == 0 ? "none found" : $"{findings.Count} Low/Moderate (not blocking): {string.Join("; ", findings)}");
    }

    private static IEnumerable<JsonObject> Descendants(JsonNode? node)
    {
        if (node is JsonObject obj)
        {
            yield return obj;
            foreach (var (_, child) in obj)
            {
                foreach (var nested in Descendants(child))
                {
                    yield return nested;
                }
            }
        }
        else if (node is JsonArray array)
        {
            foreach (var child in array)
            {
                foreach (var nested in Descendants(child))
                {
                    yield return nested;
                }
            }
        }
    }

    private static ProcessResult Gh(params string[] arguments) => ProcessRunner.Run("gh", arguments, timeout: TimeSpan.FromMinutes(2));

    private static string GhOrThrow(params string[] arguments)
    {
        var result = Gh(arguments);
        return result.Succeeded ? result.StandardOutput : throw new ToolException($"gh {arguments[0]} {arguments[1]} failed: {result.Tail(800)}");
    }

    private static string Describe(string text) => text.Length == 0 ? "EMPTY" : $"{text.Length} chars";

    private static string Normalise(string text) => WhiteSpace().Replace(text, " ").Trim();

    [GeneratedRegex(@"[^A-Za-z0-9._-]")]
    private static partial Regex UnsafeFileCharacters();

    [GeneratedRegex(@"^release:(patch|minor|major)$")]
    private static partial Regex GenericReleaseLabel();

    [GeneratedRegex(@"^\*\s.*\beol=lf\b")]
    private static partial Regex LfAttribute();

    [GeneratedRegex(@"^(Passed!|Failed!|Total tests|Test summary|\s*Passed:|\s*Failed:)|Line coverage|Threshold", RegexOptions.IgnoreCase)]
    private static partial Regex TestSummaryLine();

    [GeneratedRegex(@"\s+")]
    private static partial Regex WhiteSpace();
}
