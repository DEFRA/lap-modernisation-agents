using System.ComponentModel;
using System.Diagnostics;

namespace AdoBugFix;

internal sealed record ProcessResult(int ExitCode, string StandardOutput, string StandardError)
{
    public bool Succeeded => ExitCode == 0;

    public string Combined => string.Join(Environment.NewLine, new[] { StandardOutput, StandardError }.Where(s => !string.IsNullOrWhiteSpace(s))).Trim();

    public string Tail(int characters = 1500) => Combined.Length <= characters ? Combined : "..." + Combined[^characters..];
}

/// <summary>Runs git, gh and dotnet without a shell, so arguments are never re-parsed.</summary>
internal static class ProcessRunner
{
    public static ProcessResult Run(string fileName, IEnumerable<string> arguments, string? workingDirectory = null, TimeSpan? timeout = null)
    {
        var info = new ProcessStartInfo(fileName)
        {
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
            WorkingDirectory = workingDirectory ?? Environment.CurrentDirectory
        };
        foreach (var argument in arguments)
        {
            info.ArgumentList.Add(argument);
        }

        // Never wait for an interactive credential prompt.
        info.Environment["GIT_TERMINAL_PROMPT"] = "0";
        info.Environment["GH_PROMPT_DISABLED"] = "1";

        Process process;
        try
        {
            process = Process.Start(info) ?? throw new ToolException($"Could not start {fileName}.");
        }
        catch (Win32Exception)
        {
            throw new ToolException($"'{fileName}' was not found on PATH.", 2);
        }

        using (process)
        {
            var output = process.StandardOutput.ReadToEndAsync();
            var error = process.StandardError.ReadToEndAsync();
            if (!process.WaitForExit(timeout ?? TimeSpan.FromMinutes(45)))
            {
                process.Kill(entireProcessTree: true);
                throw new ToolException($"{fileName} {string.Join(' ', info.ArgumentList)} did not finish in time.");
            }

            return new ProcessResult(process.ExitCode, output.Result, error.Result);
        }
    }

    public static bool IsAvailable(string fileName, params string[] versionArguments)
    {
        try
        {
            return Run(fileName, versionArguments, timeout: TimeSpan.FromSeconds(30)).Succeeded;
        }
        catch (ToolException)
        {
            return false;
        }
    }
}
