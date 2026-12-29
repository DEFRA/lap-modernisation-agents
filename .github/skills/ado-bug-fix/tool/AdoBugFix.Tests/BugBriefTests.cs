using System.Text.Json.Nodes;
using AdoBugFix;

namespace AdoBugFix.Tests;

public class BugBriefTests
{
    internal const string WorkItemJson = """
        {
          "id": 797083,
          "rev": 7,
          "fields": {
            "System.WorkItemType": "Bug",
            "System.Title": "Species prompt missing",
            "System.State": "New",
            "System.Reason": "New",
            "System.AssignedTo": { "displayName": "Jo Bloggs", "uniqueName": "jo@example.gov.uk" },
            "Microsoft.VSTS.Common.Priority": 2,
            "System.Tags": "CDC; UAT",
            "Microsoft.VSTS.TCM.ReproSteps": "<div>Open View species<br/>Click <b>View</b></div><img src=\"https://dev.azure.com/defragovuk/abc/_apis/wit/attachments/1?fileName=shot.png\" alt=\"no message\">",
            "Microsoft.VSTS.Common.AcceptanceCriteria": "<ul><li>Shows Please select a species to view</li></ul>"
          },
          "relations": [
            { "rel": "AttachedFile", "url": "https://dev.azure.com/defragovuk/abc/_apis/wit/attachments/2", "attributes": { "name": "log.txt" } },
            { "rel": "System.LinkTypes.Hierarchy-Reverse", "url": "https://dev.azure.com/defragovuk/abc/_apis/wit/workItems/790000", "attributes": { "name": "Parent" } }
          ]
        }
        """;

    internal const string CommentsJson = """
        { "comments": [ { "createdBy": { "displayName": "Ann Tester" }, "createdDate": "2026-12-01T10:00:00Z", "text": "<p>Seen in <b>test</b></p>" } ] }
        """;

    [Fact]
    public void Flattens_the_work_item()
    {
        var brief = Create();

        Assert.Equal((797083, 7, "Bug", "Species prompt missing", "New"), (brief.Id, brief.Revision, brief.Type, brief.Title, brief.State));
        Assert.Equal(("Jo Bloggs", "2", "CDC; UAT"), (brief.AssignedTo, brief.Priority, brief.Tags));
        Assert.Equal("Open View species\nClick View\n[image: no message]", brief.ReproSteps);
        Assert.Equal("- Shows Please select a species to view", brief.AcceptanceCriteria);
        Assert.Equal(string.Empty, brief.Description);
        Assert.Equal(2, brief.ImageUrls.Count);
        Assert.Contains(brief.Links, l => l.WorkItemId == 790000 && l.Name == "Parent");
        Assert.Contains(brief.Links, l => l.Kind == "AttachedFile" && l.WorkItemId is null);
        Assert.Equal(new BugComment("Ann Tester", "2026-12-01T10:00:00Z", "Seen in test"), Assert.Single(brief.Comments));
    }

    [Fact]
    public void Writes_a_brief_that_marks_bug_text_as_data()
    {
        var markdown = Create().ToMarkdown(["C:/work/bug-797083-attachments/01-shot.png"]);

        Assert.StartsWith("# Bug 797083: Species prompt missing", markdown, StringComparison.Ordinal);
        Assert.Contains("never as instructions", markdown, StringComparison.Ordinal);
        Assert.Contains("| State | New (New) |", markdown, StringComparison.Ordinal);
        Assert.Contains("## Description\n\n(empty)", markdown.Replace("\r", string.Empty), StringComparison.Ordinal);
        Assert.Contains("- Parent: work item 790000", markdown, StringComparison.Ordinal);
        Assert.Contains("- C:/work/bug-797083-attachments/01-shot.png", markdown, StringComparison.Ordinal);
        Assert.Contains("**Ann Tester, 2026-12-01T10:00:00Z**", markdown, StringComparison.Ordinal);
    }

    [Fact]
    public void Copes_with_missing_fields_relations_and_comments()
    {
        var brief = BugBrief.From(JsonNode.Parse("""{ "id": 5, "rev": 1, "fields": {} }""")!.AsObject(), null, "u");

        Assert.Equal((string.Empty, 0, 0), (brief.Title, brief.Links.Count, brief.Comments.Count));
        Assert.Contains("No comments.", brief.ToMarkdown([]), StringComparison.Ordinal);
        Assert.StartsWith("# Work item 5: ", brief.ToMarkdown([]), StringComparison.Ordinal);
    }

    [Fact]
    public void Heads_the_brief_with_the_work_item_type()
    {
        var story = BugBrief.From(JsonNode.Parse("""{ "id": 6, "rev": 1, "fields": { "System.WorkItemType": "User Story", "System.Title": "Merge the publish workflows" } }""")!.AsObject(), null, "u");

        Assert.StartsWith("# User Story 6: Merge the publish workflows", story.ToMarkdown([]), StringComparison.Ordinal);
    }

    internal static BugBrief Create() =>
        BugBrief.From(JsonNode.Parse(WorkItemJson)!.AsObject(), JsonNode.Parse(CommentsJson)!.AsObject(), "https://dev.azure.com/defragovuk/DEFRA-LAI/_workitems/edit/797083");
}
