using AdoBugFix;

namespace AdoBugFix.Tests;

public class ReleaseLabelsTests
{
    // Same shape as the paths-filter block in apha-cdc-apps/.github/workflows/build-test-publish-images.yml.
    private const string Workflow = """
        jobs:
          changes:
            steps:
              - name: Detect changed paths
                uses: dorny/paths-filter@ceb8a2b8f2d89434be7ff52d3de7ec3738c5cc9d # v4.0.3
                with:
                  filters: |
                    api:
                      - 'src/CDC.Api/**'
                      - 'tests/CDC.Api.Tests/**'
                      - 'src/CDC.Common/**'
                      - 'CDC.slnx'
                      - 'Directory.Build.*'
                    web:
                      - 'src/CDC.Web/**'
                      - 'src/CDC.Common/**'
                      - 'src/CDC.Auth.Entra/**'
                      - 'CDC.slnx'
                      - 'Directory.Build.*'

              - name: Resolve affected components
                run: bash .github/scripts/ci/resolve-components.sh
        """;

    [Fact]
    public void Reads_the_component_filters()
    {
        var filters = ReleaseLabels.ReadFilters(Workflow);

        Assert.Equal(new[] { "api", "web" }, filters.Keys.Order());
        Assert.Equal(5, filters["api"].Count);
        Assert.Contains("src/CDC.Web/**", filters["web"]);
    }

    [Theory]
    [InlineData("src/CDC.Web/Pages/Species/View.cshtml", "web")]
    [InlineData("src/CDC.Api/Controllers/SpeciesController.cs", "api")]
    [InlineData("src/CDC.Common/Models/Species.cs", "api,web")]
    [InlineData("Directory.Build.props", "api,web")]
    [InlineData("docs/readme.md", "")]
    [InlineData("tests/CDC.Web.Tests/x.cs", "")]
    public void Maps_changed_files_to_components(string file, string expected)
    {
        var components = ReleaseLabels.AffectedComponents(ReleaseLabels.ReadFilters(Workflow), [file]);

        Assert.Equal(expected, string.Join(",", components));
    }

    [Fact]
    public void Returns_no_filters_when_the_workflow_has_none() =>
        Assert.Empty(ReleaseLabels.ReadFilters("jobs:\n  build:\n    runs-on: ubuntu-latest\n"));

    [Theory]
    [InlineData("src/**", "src/a/b/c.cs", true)]
    [InlineData("src/*.cs", "src/a/b.cs", false)]
    [InlineData("**/*.md", "README.md", true)]
    [InlineData("Directory.Build.*", "Directory.Build.targets", true)]
    [InlineData("CDC.slnx", "CDCxslnx", false)]
    public void Matches_globs_like_paths_filter(string glob, string path, bool expected) =>
        Assert.Equal(expected, ReleaseLabels.GlobToRegex(glob).IsMatch(path));
}
