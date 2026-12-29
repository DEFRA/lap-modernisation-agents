namespace AdoBugFix;

/// <summary>A failure the caller can act on. Exit code 2 means a rule refused the action; 1 means an error.</summary>
internal sealed class ToolException(string message, int exitCode = 1) : Exception(message)
{
    public int ExitCode { get; } = exitCode;
}

/// <summary>Parses "--name value" pairs and "--flag" switches; a name may repeat and values may be comma-separated.</summary>
internal sealed class Options
{
    private readonly Dictionary<string, List<string>> values = new(StringComparer.OrdinalIgnoreCase);

    public Options(IEnumerable<string> arguments)
    {
        var list = arguments.ToList();
        for (var i = 0; i < list.Count; i++)
        {
            if (!list[i].StartsWith("--", StringComparison.Ordinal))
            {
                throw new ToolException($"Unexpected argument '{list[i]}'. Options are written --name value.", 2);
            }

            var name = list[i][2..];
            var hasValue = i + 1 < list.Count && !list[i + 1].StartsWith("--", StringComparison.Ordinal);
            if (!values.TryGetValue(name, out var bucket))
            {
                bucket = [];
                values[name] = bucket;
            }

            bucket.Add(hasValue ? list[++i] : "true");
        }
    }

    public bool Has(string name) => values.ContainsKey(name);

    public string? Get(string name) => values.TryGetValue(name, out var bucket) ? bucket[^1] : null;

    public string Require(string name) =>
        Get(name) is { Length: > 0 } value ? value : throw new ToolException($"--{name} is required.", 2);

    public IReadOnlyList<string> GetList(string name) =>
        values.TryGetValue(name, out var bucket)
            ? [.. bucket.SelectMany(v => v.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))]
            : [];

    public IReadOnlyList<int> GetIds(string name)
    {
        var ids = new List<int>();
        foreach (var raw in GetList(name))
        {
            var text = raw.TrimStart('#');
            if (!int.TryParse(text, out var id) || id <= 0)
            {
                throw new ToolException($"'{raw}' is not a work item id.", 2);
            }

            ids.Add(id);
        }

        return ids.Count > 0 ? ids : throw new ToolException($"--{name} needs at least one work item id.", 2);
    }

    /// <summary>The person accountable for a remote write (the human who started the run), so nothing changes outside the laptop unattributed.</summary>
    public string RequireConfirmation()
    {
        var who = Get("confirmed-by");
        if (string.IsNullOrWhiteSpace(who) || who.Equals("true", StringComparison.OrdinalIgnoreCase))
        {
            throw new ToolException("This command changes something outside this machine. Pass --confirmed-by \"<name of the person accountable for the run>\".", 2);
        }

        return who.Trim();
    }
}
