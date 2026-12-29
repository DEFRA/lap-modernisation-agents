using AdoBugFix;

namespace AdoBugFix.Tests;

public class CommitMessageRulesTests
{
    [Fact]
    public void Accepts_an_imperative_message_with_a_board_link()
    {
        const string message = "Keep the profile version when switching tabs\n\nThe tab links dropped profileVersionId.\n\nAB#796952";

        Assert.Empty(CommitMessageRules.Check(message));
        Assert.Equal(new[] { 796952 }, CommitMessageRules.BugIds(message));
    }

    [Theory]
    [InlineData("Fixed the species message on search", "imperative")]
    [InlineData("Fixing the species message on search", "imperative")]
    [InlineData("Fixes the species message on search", "imperative")]
    [InlineData("fix the species message on search", "capital")]
    [InlineData("Fix the species message.", "full stop")]
    [InlineData("Fix bug", "three words")]
    [InlineData("fix: show the species message", "type:")]
    [InlineData("Fix the species message on the search page so that users who have not selected a species see it", "72")]
    public void Rejects_messages_that_break_a_rule(string subject, string expectedHint)
    {
        var errors = CommitMessageRules.Check(subject + "\n\nAB#797083");

        Assert.Contains(errors, e => e.Contains(expectedHint, StringComparison.OrdinalIgnoreCase));
    }

    [Theory]
    [InlineData("Co-authored-by: GitHub Copilot <copilot@github.com>")]
    [InlineData("Generated with Claude")]
    [InlineData("Written by Copilot")]
    public void Rejects_ai_attribution(string trailer)
    {
        var errors = CommitMessageRules.Check($"Show the species prompt on search\n\nAB#797083\n\n{trailer}");

        Assert.Contains(errors, e => e.Contains("AI attribution", StringComparison.Ordinal));
    }

    [Fact]
    public void Requires_a_blank_line_after_the_subject()
    {
        var errors = CommitMessageRules.Check("Show the species prompt on search\nAB#797083");

        Assert.Contains(errors, e => e.Contains("blank line", StringComparison.Ordinal));
    }

    [Fact]
    public void Finds_each_board_id_once() =>
        Assert.Equal(new[] { 797083, 796952 }, CommitMessageRules.BugIds("AB#797083 and AB#796952, again AB#797083; not AB#x or XAB#5"));
}
