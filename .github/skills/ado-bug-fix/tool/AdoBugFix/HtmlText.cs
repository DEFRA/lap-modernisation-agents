using System.Net;
using System.Text;
using System.Text.RegularExpressions;

namespace AdoBugFix;

/// <summary>Converts Azure DevOps rich-text (HTML) fields to plain text, and a small Markdown subset to HTML for comments.</summary>
internal static partial class HtmlText
{
    public static string ToPlainText(string? html)
    {
        if (string.IsNullOrWhiteSpace(html))
        {
            return string.Empty;
        }

        var text = ImageTag().Replace(html, m => $"[image: {WebUtility.HtmlDecode(AltAttribute().Match(m.Value).Groups[1].Value)}]");
        text = BreakTag().Replace(text, "\n");
        text = ListItemTag().Replace(text, "\n- ");
        text = BlockEndTag().Replace(text, "\n");
        text = AnyTag().Replace(text, string.Empty);
        text = WebUtility.HtmlDecode(text).Replace('\u00a0', ' ');

        var lines = text.Replace("\r", string.Empty).Split('\n').Select(l => l.TrimEnd());
        return ExtraBlankLines().Replace(string.Join('\n', lines), "\n\n").Trim();
    }

    /// <summary>The image URLs embedded in an HTML field (screenshots pasted into repro steps).</summary>
    public static IReadOnlyList<string> ImageSources(string? html) =>
        string.IsNullOrEmpty(html)
            ? []
            : [.. ImageSource().Matches(html).Select(m => WebUtility.HtmlDecode(m.Groups[1].Value)).Distinct()];

    /// <summary>
    /// Markdown subset for discussion comments: "#"/"##"/"###" headings, "- " bullets, **bold**, `code`, bare URLs and
    /// paragraphs. Everything else is HTML-encoded, so text taken from code or the bug cannot inject markup.
    /// </summary>
    public static string MarkdownToHtml(string markdown)
    {
        var html = new StringBuilder();
        var inList = false;
        var paragraph = new List<string>();

        void FlushParagraph()
        {
            if (paragraph.Count > 0)
            {
                html.Append("<p>").Append(string.Join("<br/>", paragraph)).Append("</p>");
                paragraph.Clear();
            }
        }

        void CloseList()
        {
            if (inList)
            {
                html.Append("</ul>");
                inList = false;
            }
        }

        foreach (var raw in markdown.Replace("\r", string.Empty).Split('\n'))
        {
            var line = raw.TrimEnd();
            var heading = HeadingLine().Match(line);
            if (heading.Success)
            {
                FlushParagraph();
                CloseList();
                html.Append("<h3>").Append(Inline(heading.Groups[1].Value)).Append("</h3>");
            }
            else if (line.TrimStart().StartsWith("- ", StringComparison.Ordinal) || line.TrimStart().StartsWith("* ", StringComparison.Ordinal))
            {
                FlushParagraph();
                if (!inList)
                {
                    html.Append("<ul>");
                    inList = true;
                }

                html.Append("<li>").Append(Inline(line.TrimStart()[2..])).Append("</li>");
            }
            else if (line.Length == 0)
            {
                FlushParagraph();
                CloseList();
            }
            else
            {
                CloseList();
                paragraph.Add(Inline(line));
            }
        }

        FlushParagraph();
        CloseList();
        return html.ToString();
    }

    private static string Inline(string text)
    {
        var encoded = WebUtility.HtmlEncode(text);
        encoded = Bold().Replace(encoded, "<b>$1</b>");
        encoded = Code().Replace(encoded, "<code>$1</code>");
        return Url().Replace(encoded, m => $"<a href=\"{m.Value}\">{m.Value}</a>");
    }

    [GeneratedRegex(@"<img\b[^>]*>", RegexOptions.IgnoreCase)]
    private static partial Regex ImageTag();

    [GeneratedRegex("alt\\s*=\\s*\"([^\"]*)\"", RegexOptions.IgnoreCase)]
    private static partial Regex AltAttribute();

    [GeneratedRegex("<img\\b[^>]*\\bsrc\\s*=\\s*\"([^\"]+)\"", RegexOptions.IgnoreCase)]
    private static partial Regex ImageSource();

    [GeneratedRegex(@"<br\s*/?>", RegexOptions.IgnoreCase)]
    private static partial Regex BreakTag();

    [GeneratedRegex(@"<li\b[^>]*>", RegexOptions.IgnoreCase)]
    private static partial Regex ListItemTag();

    [GeneratedRegex(@"</(p|div|li|tr|h[1-6]|ul|ol|table)>|<hr\s*/?>", RegexOptions.IgnoreCase)]
    private static partial Regex BlockEndTag();

    [GeneratedRegex(@"<[^>]+>")]
    private static partial Regex AnyTag();

    [GeneratedRegex(@"\n{3,}")]
    private static partial Regex ExtraBlankLines();

    [GeneratedRegex(@"^\s{0,3}#{1,3}\s+(.+)$")]
    private static partial Regex HeadingLine();

    [GeneratedRegex(@"\*\*(.+?)\*\*")]
    private static partial Regex Bold();

    [GeneratedRegex("`([^`]+)`")]
    private static partial Regex Code();

    [GeneratedRegex(@"https?://[^\s<]+")]
    private static partial Regex Url();
}
