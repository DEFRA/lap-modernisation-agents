using System.Net;
using System.Text;
using System.Text.Json.Nodes;
using AdoBugFix;

namespace AdoBugFix.Tests;

public class AzureDevOpsClientTests
{
    private static readonly ToolSettings Settings = new(
        "defragovuk", "DEFRA-LAI", "test-pat", "test", "7.1", "7.1-preview.4", ["Active"], "DEFRA/apha-cdc-apps", "main", null, "CDC.slnx");

    [Fact]
    public async Task Reads_a_work_item_with_basic_auth()
    {
        var handler = new StubHandler(_ => Json(HttpStatusCode.OK, """{ "id": 797083, "rev": 3 }"""));
        using var client = new AzureDevOpsClient(Settings, handler);

        var item = await client.GetWorkItemAsync(797083, CancellationToken.None);

        Assert.Equal(3, item["rev"]!.GetValue<int>());
        var request = Assert.Single(handler.Requests);
        Assert.Equal("https://dev.azure.com/defragovuk/DEFRA-LAI/_apis/wit/workitems/797083?$expand=all&api-version=7.1", request.Uri);
        Assert.Equal("Basic " + Convert.ToBase64String(Encoding.ASCII.GetBytes(":test-pat")), request.Authorization);
    }

    [Fact]
    public async Task Changes_state_only_if_the_revision_is_unchanged()
    {
        var handler = new StubHandler(_ => Json(HttpStatusCode.OK, """{ "rev": 4, "fields": { "System.State": "Active" } }"""));
        using var client = new AzureDevOpsClient(Settings, handler);

        await client.UpdateStateAsync(797083, "Active", 3, CancellationToken.None);

        var request = Assert.Single(handler.Requests);
        Assert.Equal("PATCH", request.Method);
        Assert.Equal("application/json-patch+json", request.ContentType);
        var patch = JsonNode.Parse(request.Body!)!.AsArray();
        Assert.Equal(("test", "/rev", 3), (patch[0]!["op"]!.GetValue<string>(), patch[0]!["path"]!.GetValue<string>(), patch[0]!["value"]!.GetValue<int>()));
        Assert.Equal(("add", "/fields/System.State", "Active"), (patch[1]!["op"]!.GetValue<string>(), patch[1]!["path"]!.GetValue<string>(), patch[1]!["value"]!.GetValue<string>()));
    }

    [Fact]
    public async Task Posts_comments_as_html()
    {
        var handler = new StubHandler(_ => Json(HttpStatusCode.OK, """{ "id": 11 }"""));
        using var client = new AzureDevOpsClient(Settings, handler);

        await client.AddCommentAsync(797083, "<p>Fixed</p>", CancellationToken.None);

        var request = Assert.Single(handler.Requests);
        Assert.EndsWith("/_apis/wit/workItems/797083/comments?api-version=7.1-preview.4", request.Uri, StringComparison.Ordinal);
        Assert.Equal("<p>Fixed</p>", JsonNode.Parse(request.Body!)!["text"]!.GetValue<string>());
    }

    [Theory]
    [InlineData(HttpStatusCode.NonAuthoritativeInformation, "text/html", "did not accept the PAT")]
    [InlineData(HttpStatusCode.Unauthorized, "application/json", "did not accept the PAT")]
    [InlineData(HttpStatusCode.Forbidden, "application/json", "may not access")]
    [InlineData(HttpStatusCode.NotFound, "application/json", "has no work item")]
    [InlineData(HttpStatusCode.BadRequest, "application/json", "Rule failed for test-***")]
    public async Task Explains_failures_without_leaking_the_pat(HttpStatusCode status, string mediaType, string expected)
    {
        var handler = new StubHandler(_ => new HttpResponseMessage(status)
        {
            Content = new StringContent("""{ "message": "Rule failed for test-test-pat" }""", Encoding.UTF8, mediaType)
        });
        using var client = new AzureDevOpsClient(Settings, handler);

        var exception = await Assert.ThrowsAsync<ToolException>(() => client.GetWorkItemAsync(1, CancellationToken.None));

        Assert.Contains(expected, exception.Message, StringComparison.Ordinal);
        Assert.DoesNotContain("test-pat", exception.Message, StringComparison.Ordinal);
        Assert.Equal(2, exception.ExitCode);
    }

    [Theory]
    [InlineData("https://evil.example.com/defragovuk/x")]
    [InlineData("http://dev.azure.com/defragovuk/x")]
    [InlineData("https://dev.azure.com/otherorg/x")]
    [InlineData("not a url")]
    public async Task Downloads_only_from_the_organisation(string url)
    {
        var handler = new StubHandler(_ => throw new InvalidOperationException("must not be called"));
        using var client = new AzureDevOpsClient(Settings, handler);

        Assert.Null(await client.DownloadAsync(url, CancellationToken.None));
        Assert.Empty(handler.Requests);
    }

    [Fact]
    public async Task Downloads_an_attachment_but_not_a_sign_in_page()
    {
        var calls = 0;
        var handler = new StubHandler(_ => ++calls == 1
            ? new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent([1, 2, 3]) }
            : new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent("<html>sign in</html>", Encoding.UTF8, "text/html") });
        using var client = new AzureDevOpsClient(Settings, handler);
        const string url = "https://dev.azure.com/defragovuk/abc/_apis/wit/attachments/1?fileName=a.png";

        Assert.Equal(new byte[] { 1, 2, 3 }, await client.DownloadAsync(url, CancellationToken.None));
        Assert.Null(await client.DownloadAsync(url, CancellationToken.None));
    }

    [Fact]
    public void Refuses_to_start_without_a_pat() =>
        Assert.Equal(2, Assert.Throws<ToolException>(() => new AzureDevOpsClient(Settings with { Pat = null })).ExitCode);

    [Fact]
    public async Task Reads_the_states_of_a_work_item_type()
    {
        var handler = new StubHandler(_ => Json(HttpStatusCode.OK, """{ "value": [ { "name": "New" }, { "name": "Active" } ] }"""));
        using var client = new AzureDevOpsClient(Settings, handler);

        await client.GetStatesAsync("User Story", CancellationToken.None);

        Assert.Equal("https://dev.azure.com/defragovuk/DEFRA-LAI/_apis/wit/workitemtypes/User%20Story/states?api-version=7.1", Assert.Single(handler.Requests).Uri);
    }

    private static HttpResponseMessage Json(HttpStatusCode status, string body) =>
        new(status) { Content = new StringContent(body, Encoding.UTF8, "application/json") };

    internal sealed record SeenRequest(string Method, string Uri, string? Authorization, string? ContentType, string? Body);

    internal sealed class StubHandler(Func<HttpRequestMessage, HttpResponseMessage> respond) : HttpMessageHandler
    {
        public List<SeenRequest> Requests { get; } = [];

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            var body = request.Content is null ? null : await request.Content.ReadAsStringAsync(cancellationToken);
            Requests.Add(new SeenRequest(request.Method.Method, request.RequestUri!.AbsoluteUri, request.Headers.Authorization?.ToString(),
                request.Content?.Headers.ContentType?.MediaType, body));
            return respond(request);
        }
    }
}
