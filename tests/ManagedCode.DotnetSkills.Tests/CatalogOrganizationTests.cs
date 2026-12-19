using ManagedCode.DotnetSkills.Runtime;

namespace ManagedCode.DotnetSkills.Tests;

public sealed class CatalogOrganizationTests
{
    [Fact]
    public void Load_AssignsExpectedStacksAndLanes()
    {
        var catalog = TestCatalog.Load();

        AssertSkill(catalog, "format", ".NET Quality", "Code Quality");
        AssertSkill(catalog, "modern-csharp", ".NET Foundations", "Foundations");
        AssertSkill(catalog, "project-setup", ".NET Foundations", "Foundations");
        AssertSkill(catalog, "eslint", "Frontend Quality", "Code Quality");
        AssertSkill(catalog, "aspnet-core", "Web", "Frameworks");
        AssertSkill(catalog, "aspire", "Aspire", "Frameworks");
        AssertSkill(catalog, "azure-functions", "Azure Functions", "Frameworks");
        AssertSkill(catalog, "worker-services", "Background Workers", "Frameworks");
        AssertSkill(catalog, "maui", "Mobile & Device", "Frameworks");
        AssertSkill(catalog, "dotnet-maui-doctor", "Mobile & Device", "Tooling");
        AssertSkill(catalog, "android-tombstone-symbolication", "Mobile & Device", "Crash Analysis");
        AssertSkill(catalog, "apple-crash-symbolication", "Mobile & Device", "Crash Analysis");
        AssertSkill(catalog, "dump-collect", "Diagnostics & Metrics", "Crash Analysis");
        AssertSkill(catalog, "mixed-reality", "XR & Spatial", "Frameworks");
        AssertSkill(catalog, "uno-platform", "Desktop & UI", "Frameworks");
        AssertSkill(catalog, "avalonia", "Desktop & UI", "Frameworks");
        AssertSkill(catalog, "roslynk", ".NET Quality", "Code Quality");
        AssertSkill(catalog, "xunit", "Testing", "Frameworks");
        AssertSkill(catalog, "test-authoring", "Testing", "Foundations");
        AssertSkill(catalog, "test-review", "Testing", "Quality");
        AssertSkill(catalog, "ffmpeg-skill", "Desktop & UI", "Media");
        AssertSkill(catalog, "cinetic", "Desktop & UI", "Media");
        AssertSkill(catalog, "cinetic-studio", "Desktop & UI", "Media");
        AssertSkill(catalog, "stryker", "Testing Research", "Mutation");
        AssertSkill(catalog, "test-evidence", "Testing Research", "Experimental");
        AssertSkill(catalog, "csharp-scripts", ".NET Foundations", "Tooling");
        AssertSkill(catalog, "dotnet-pinvoke", ".NET Foundations", "Interop");
        AssertSkill(catalog, "msbuild-modernization", "MSBuild", "Build Pipelines");
        AssertSkill(catalog, "convert-to-cpm", "NuGet & Publishing", "Package Management");
        AssertSkill(catalog, "template-authoring", "Templates & Scaffolding", "Project & Templates");
        AssertSkill(catalog, "analyzing-dotnet-performance", "Diagnostics & Metrics", "Performance");
        AssertSkill(catalog, "cloc", "Diagnostics & Metrics", "Observability");
        AssertSkill(catalog, "complexity", ".NET Quality", "Code Quality");
        AssertSkill(catalog, "codeql", "Diagnostics & Metrics", "Static Analysis");
        AssertSkill(catalog, "dotnet-test-runner", "Testing", "Foundations");
        AssertSkill(catalog, "migrate-xunit-to-xunit-v3", "Upgrades & Migration", "Testing migrations");
        AssertSkill(catalog, "legacy-aspnet", "Legacy", "Legacy frameworks");
        AssertSkill(catalog, "architecture", "Architecture", "Architecture");
        AssertSkill(catalog, "mcaf", "Governance & Delivery", "Governance");
        AssertSkill(catalog, "code-review", "Governance & Delivery", "Review");
        AssertSkill(catalog, "use-igniteui-blazor", "Web", "Frameworks");
        AssertSkill(catalog, "winforms-expert", "Desktop & UI", "Frameworks");
        AssertSkill(catalog, "csharp-refactoring", ".NET Quality", "Code Quality");
        AssertSkill(catalog, "msbuild", "MSBuild", "Build Pipelines");
        AssertSkill(catalog, "create-custom-agent", "AI & Agents", "Tooling");
        AssertSkill(catalog, "create-skill", "Governance & Delivery", "Tooling");
        AssertSkill(catalog, "create-skill-test", "Governance & Delivery", "Tooling");
        AssertSkill(catalog, "improve-skill-quality", "Governance & Delivery", "Tooling");
        AssertSkill(catalog, "authoring-github-workflows", "Governance & Delivery", "Delivery Workflow");
        AssertSkill(catalog, "agentic-workflows", "Governance & Delivery", "Delivery Workflow");

        var blazorSkills = catalog.Skills.Where(skill => skill.Package == "Official-DotNet-Blazor").ToArray();
        Assert.NotEmpty(blazorSkills);
        Assert.All(blazorSkills, skill =>
        {
            Assert.Equal("Web", skill.Category);
            Assert.Equal("Web", skill.Stack);
            Assert.Equal("Frameworks", skill.Lane);
        });
        Assert.Equal(
            ["mcaf"],
            catalog.Skills
                .Where(entry => entry.Name.Equals("mcaf", StringComparison.Ordinal)
                                || entry.Name.StartsWith("mcaf-", StringComparison.Ordinal))
                .Select(entry => entry.Name)
                .Order(StringComparer.Ordinal)
                .ToArray());
        var aspire = catalog.Skills.Single(entry => string.Equals(entry.Name, "aspire", StringComparison.Ordinal));
        Assert.True(aspire.TokenCount > 0);
    }

    [Fact]
    public void Load_ExposesFocusedBundles_WithoutMixingQualityAndMigrationFlows()
    {
        var catalog = TestCatalog.Load();

        var dotnetQuality = catalog.Packages.Single(package => string.Equals(package.Name, "quality", StringComparison.Ordinal));
        var frontendQuality = catalog.Packages.Single(package => string.Equals(package.Name, "frontend-quality", StringComparison.Ordinal));
        var testingBase = catalog.Packages.Single(package => string.Equals(package.Name, "testing-base", StringComparison.Ordinal));
        var testingMigrations = catalog.Packages.Single(package => string.Equals(package.Name, "testing-migrations", StringComparison.Ordinal));
        var dotnetBase = catalog.Packages.Single(package => string.Equals(package.Name, "foundations", StringComparison.Ordinal));

        Assert.Equal(".NET Quality", dotnetQuality.Stack);
        Assert.Equal("Code Quality", dotnetQuality.Lane);
        Assert.DoesNotContain(dotnetQuality.Skills, skill => string.Equals(skill, "eslint", StringComparison.OrdinalIgnoreCase));
        Assert.Contains(dotnetQuality.Skills, skill => string.Equals(skill, "complexity", StringComparison.OrdinalIgnoreCase));
        Assert.Contains(dotnetQuality.Skills, skill => string.Equals(skill, "dotnet-test-runner", StringComparison.OrdinalIgnoreCase));

        Assert.Equal(".NET Foundations", dotnetBase.Stack);
        Assert.Equal("Foundations", dotnetBase.Lane);

        Assert.Equal("Frontend Quality", frontendQuality.Stack);
        Assert.Equal("Code Quality", frontendQuality.Lane);
        Assert.DoesNotContain(frontendQuality.Skills, skill => string.Equals(skill, "format", StringComparison.OrdinalIgnoreCase));

        Assert.All(
            testingBase.Skills,
            skill => Assert.DoesNotContain("migrate-", skill, StringComparison.OrdinalIgnoreCase));
        Assert.DoesNotContain(testingBase.Skills, skill => skill.Contains("mtp", StringComparison.OrdinalIgnoreCase));
        Assert.Contains("dotnet-test-runner", testingBase.Skills);
        Assert.Contains("test-review", testingBase.Skills);
        Assert.DoesNotContain("test-evidence", testingBase.Skills);

        Assert.All(
            testingMigrations.Skills,
            skill => Assert.True(
                skill.Contains("migrate-", StringComparison.OrdinalIgnoreCase)
                || skill.Contains("mtp", StringComparison.OrdinalIgnoreCase),
                $"Expected only migration-oriented testing skills, but found {skill}."));

        Assert.True(CatalogOrganization.IsPrimaryBundle(dotnetQuality));
        Assert.Equal("Upgrades & Migration", testingMigrations.Stack);
        Assert.DoesNotContain(testingMigrations.Skills, skill => skill == "dotnet-test-runner");
        Assert.DoesNotContain(catalog.Packages, package => string.Equals(package.Name, "mcaf", StringComparison.Ordinal));
        var orleans = catalog.Packages.Single(package => string.Equals(package.Name, "orleans", StringComparison.Ordinal));
        Assert.DoesNotContain(orleans.Skills, skill => string.Equals(skill, "worker-services", StringComparison.OrdinalIgnoreCase));
        Assert.DoesNotContain(orleans.Skills, skill => string.Equals(skill, "aspire", StringComparison.OrdinalIgnoreCase));
        Assert.DoesNotContain(orleans.Skills, skill => string.Equals(skill, "signalr", StringComparison.OrdinalIgnoreCase));
        Assert.DoesNotContain(catalog.Packages, package => string.Equals(package.Kind, "category", StringComparison.OrdinalIgnoreCase));
    }

    private static void AssertSkill(SkillCatalogPackage catalog, string name, string expectedStack, string expectedLane)
    {
        var skill = catalog.Skills.Single(entry => string.Equals(entry.Name, name, StringComparison.Ordinal));

        Assert.Equal(expectedStack, skill.Stack);
        Assert.Equal(expectedLane, skill.Lane);
    }
}
