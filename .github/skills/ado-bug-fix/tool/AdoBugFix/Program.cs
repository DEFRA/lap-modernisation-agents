using System.Text;
using AdoBugFix;

Console.OutputEncoding = new UTF8Encoding(false);
var command = args.Length > 0 ? args[0].ToLowerInvariant() : "help";
ToolSettings? settings = null;

try
{
    if (command == "hook")
    {
        // Runs on every tool call while the agent is active: no settings, no network.
        return Commands.Hook(args[1..]);
    }

    if (command is "help" or "--help" or "-h")
    {
        return Commands.Usage();
    }

    settings = ToolSettings.Load(Commands.ToolDirectory(), Environment.GetEnvironmentVariable);
    var commands = new Commands(settings, new Options(args[1..]));
    return command switch
    {
        "check" => await commands.CheckAsync(),
        "fetch" => await commands.FetchAsync(),
        "set-state" => await commands.SetStateAsync(),
        "comment" => await commands.CommentAsync(),
        "branch" => commands.Branch(),
        "labels" => commands.Labels(),
        "verify" => commands.Verify(),
        "commit" => commands.Commit(),
        "push" => commands.Push(),
        "pr" => commands.PullRequest(),
        "find-pr" => commands.FindPullRequest(),
        _ => throw new ToolException($"Unknown command '{command}'. Run with --help.", 2)
    };
}
catch (ToolException exception)
{
    Console.Error.WriteLine(Redact(exception.Message));
    return exception.ExitCode;
}
catch (HttpRequestException exception)
{
    Console.Error.WriteLine($"Could not reach Azure DevOps: {Redact(exception.Message)}");
    return 1;
}
catch (TaskCanceledException)
{
    Console.Error.WriteLine("Azure DevOps did not answer in time.");
    return 1;
}
catch (Exception exception)
{
    Console.Error.WriteLine($"Unexpected error ({exception.GetType().Name}): {Redact(exception.Message)}");
    return 1;
}

string Redact(string text) => settings?.Redact(text) ?? text;
