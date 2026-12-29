using AdoBugFix;

namespace AdoBugFix.Tests;

public class PullRequestLinksTests
{
    [Fact]
    public void Builds_a_prefilled_link_to_open_a_pull_request()
    {
        var (url, includesBody) = PullRequestLinks.CompareUrl(
            "DEFRA/apha-cdc-apps", "main", "bugfix/set 101", "Fix the caption (AB#797901)", "## Description\n\nA & B", ["release:web:patch", "release:api:patch"]);

        Assert.True(includesBody);
        Assert.Equal(
            "https://github.com/DEFRA/apha-cdc-apps/compare/main...bugfix/set%20101?quick_pull=1&title=Fix%20the%20caption%20%28AB%23797901%29" +
            "&labels=release%3Aweb%3Apatch,release%3Aapi%3Apatch&body=%23%23%20Description%0A%0AA%20%26%20B",
            url.Replace("(", "%28", StringComparison.Ordinal).Replace(")", "%29", StringComparison.Ordinal));
    }

    [Fact]
    public void Leaves_out_a_body_that_would_make_the_link_too_long()
    {
        var (url, includesBody) = PullRequestLinks.CompareUrl("o/r", "main", "bugfix/x", "Title", new string('x', PullRequestLinks.MaxUrlLength), []);

        Assert.False(includesBody);
        Assert.Equal("https://github.com/o/r/compare/main...bugfix/x?quick_pull=1&title=Title", url);
    }

    [Fact]
    public void Finds_pull_requests_by_head_commit()
    {
        const string sha = "aa9d72153454c0248fc62b35ef65a5ee06b7e3e8";
        var output = string.Join('\n',
            $"{sha}\trefs/pull/242/head",
            "e6c509ea14b5e6c509ea14b5e6c509ea14b5e6c5\trefs/pull/241/head",
            $"{sha.ToUpperInvariant()}\trefs/pull/250/head",
            $"{sha}\trefs/pull/242/merge",
            $"{sha}\trefs/heads/bugfix/set101",
            "not a ref line",
            string.Empty);

        Assert.Equal([242, 250], PullRequestLinks.NumbersForCommit(output, sha));
        Assert.Empty(PullRequestLinks.NumbersForCommit(output, "0000000000000000000000000000000000000000"));
    }

    [Fact]
    public void Links_to_a_pull_request() =>
        Assert.Equal("https://github.com/DEFRA/apha-cdc-apps/pull/242", PullRequestLinks.PullUrl("DEFRA/apha-cdc-apps", 242));
}
