using System.Net;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json.Nodes;

namespace AdoBugFix;

/// <summary>Azure DevOps Work Item Tracking REST calls, authenticated with the PAT. The PAT never leaves this class.</summary>
internal sealed class AzureDevOpsClient : IDisposable
{
    private const long MaxAttachmentBytes = 10 * 1024 * 1024;
    private readonly HttpClient http;
    private readonly ToolSettings settings;

    public AzureDevOpsClient(ToolSettings settings, HttpMessageHandler? handler = null)
    {
        this.settings = settings;
        if (string.IsNullOrWhiteSpace(settings.Pat))
        {
            throw new ToolException(
                $"No Azure DevOps PAT. Copy appsettings.Local.example.json to {ToolSettings.LocalFileName} next to the tool and set AzureDevOps:Pat " +
                $"(scope: Work Items Read & write), or set the {ToolSettings.PatVariable} environment variable. Never paste the PAT into chat.", 2);
        }

        http = handler is null ? new HttpClient() : new HttpClient(handler);
        http.BaseAddress = new Uri($"https://dev.azure.com/{Uri.EscapeDataString(settings.Organization)}/{Uri.EscapeDataString(settings.Project)}/");
        http.Timeout = TimeSpan.FromSeconds(60);
        http.DefaultRequestHeaders.Authorization =
            new AuthenticationHeaderValue("Basic", Convert.ToBase64String(Encoding.ASCII.GetBytes(":" + settings.Pat)));
        http.DefaultRequestHeaders.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));
    }

    public Task<JsonObject> GetWorkItemAsync(int id, CancellationToken cancellationToken) =>
        SendAsync(HttpMethod.Get, $"_apis/wit/workitems/{id}?$expand=all&api-version={settings.ApiVersion}", null, $"work item {id}", cancellationToken);

    public Task<JsonObject> GetCommentsAsync(int id, CancellationToken cancellationToken) =>
        SendAsync(HttpMethod.Get, $"_apis/wit/workItems/{id}/comments?$top=200&api-version={settings.CommentsApiVersion}", null, $"comments of {id}", cancellationToken);

    public Task<JsonObject> GetStatesAsync(string workItemType, CancellationToken cancellationToken) =>
        SendAsync(HttpMethod.Get, $"_apis/wit/workitemtypes/{Uri.EscapeDataString(workItemType)}/states?api-version={settings.ApiVersion}", null, $"{workItemType} states", cancellationToken);

    /// <summary>Changes the state. The "test /rev" operation makes the update fail if someone changed the bug after it was read.</summary>
    public Task<JsonObject> UpdateStateAsync(int id, string state, int revision, CancellationToken cancellationToken)
    {
        var patch = new JsonArray(
            new JsonObject { ["op"] = "test", ["path"] = "/rev", ["value"] = revision },
            new JsonObject { ["op"] = "add", ["path"] = "/fields/System.State", ["value"] = state });
        var content = new StringContent(patch.ToJsonString(), Encoding.UTF8, "application/json-patch+json");
        return SendAsync(HttpMethod.Patch, $"_apis/wit/workitems/{id}?api-version={settings.ApiVersion}", content, $"work item {id}", cancellationToken);
    }

    public Task<JsonObject> AddCommentAsync(int id, string html, CancellationToken cancellationToken)
    {
        var content = new StringContent(new JsonObject { ["text"] = html }.ToJsonString(), Encoding.UTF8, "application/json");
        return SendAsync(HttpMethod.Post, $"_apis/wit/workItems/{id}/comments?api-version={settings.CommentsApiVersion}", content, $"comments of {id}", cancellationToken);
    }

    /// <summary>Downloads an attachment or pasted image, only from this organisation's Azure DevOps host.</summary>
    public async Task<byte[]?> DownloadAsync(string url, CancellationToken cancellationToken)
    {
        if (!Uri.TryCreate(url, UriKind.Absolute, out var uri) || uri.Scheme != Uri.UriSchemeHttps ||
            !uri.Host.Equals("dev.azure.com", StringComparison.OrdinalIgnoreCase) ||
            !uri.AbsolutePath.StartsWith($"/{settings.Organization}/", StringComparison.OrdinalIgnoreCase))
        {
            return null;
        }

        using var response = await http.GetAsync(uri, HttpCompletionOption.ResponseHeadersRead, cancellationToken);
        if (!response.IsSuccessStatusCode || IsSignInPage(response) || response.Content.Headers.ContentLength > MaxAttachmentBytes)
        {
            return null;
        }

        var bytes = await response.Content.ReadAsByteArrayAsync(cancellationToken);
        return bytes.Length > MaxAttachmentBytes ? null : bytes;
    }

    public void Dispose() => http.Dispose();

    private async Task<JsonObject> SendAsync(HttpMethod method, string path, HttpContent? content, string what, CancellationToken cancellationToken)
    {
        using var request = new HttpRequestMessage(method, path) { Content = content };
        using var response = await http.SendAsync(request, cancellationToken);
        var body = await response.Content.ReadAsStringAsync(cancellationToken);

        // An invalid or expired PAT gets 203 with the HTML sign-in page rather than 401.
        if (response.StatusCode is HttpStatusCode.Unauthorized or HttpStatusCode.NonAuthoritativeInformation || IsSignInPage(response))
        {
            throw new ToolException("Azure DevOps did not accept the PAT (expired, revoked, wrong organisation or missing the Work Items scope).", 2);
        }

        if (response.StatusCode == HttpStatusCode.Forbidden)
        {
            throw new ToolException($"The PAT may not access {what} in {settings.Organization}/{settings.Project}.", 2);
        }

        if (response.StatusCode == HttpStatusCode.NotFound)
        {
            throw new ToolException($"Azure DevOps has no {what} in {settings.Organization}/{settings.Project}.", 2);
        }

        if (!response.IsSuccessStatusCode)
        {
            throw new ToolException($"Azure DevOps answered {(int)response.StatusCode} for {what}: {settings.Redact(ErrorMessage(body))}",
                response.StatusCode == HttpStatusCode.BadRequest ? 2 : 1);
        }

        return JsonNode.Parse(body) as JsonObject ?? new JsonObject();
    }

    private static bool IsSignInPage(HttpResponseMessage response) =>
        response.Content.Headers.ContentType?.MediaType?.Contains("html", StringComparison.OrdinalIgnoreCase) == true;

    private static string ErrorMessage(string body)
    {
        try
        {
            return JsonNode.Parse(body)?["message"]?.GetValue<string>() ?? Truncate(body);
        }
        catch (System.Text.Json.JsonException)
        {
            return Truncate(body);
        }
    }

    private static string Truncate(string text) => text.Length <= 300 ? text : text[..300] + "...";
}
