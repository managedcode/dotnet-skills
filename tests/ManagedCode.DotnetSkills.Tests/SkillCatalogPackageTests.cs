using ManagedCode.DotnetSkills.Runtime;

namespace ManagedCode.DotnetSkills.Tests;

public sealed class SkillCatalogPackageTests
{
    [Theory]
    [InlineData("nuget", true)]
    [InlineData("npm", true)]
    [InlineData("unknown", false)]
    public void LoadFromDirectory_ValidatesPackageEcosystem(string ecosystem, bool valid)
    {
        using var directory = new TemporaryDirectory();
        var package = Directory.CreateDirectory(Path.Combine(directory.Path, "catalog", "Tools", "Example"));
        File.WriteAllText(Path.Combine(package.FullName, "manifest.json"), """{"name":"Example","title":"Example"}""");
        var skill = Directory.CreateDirectory(Path.Combine(package.FullName, "skills", "example"));
        File.WriteAllText(Path.Combine(skill.FullName, "manifest.json"), $$"""{"version":"1.0.0","category":"Code Quality","package_ecosystem":"{{ecosystem}}","packages":["Example"]}""");
        File.WriteAllText(Path.Combine(skill.FullName, "SKILL.md"), "---\nname: example\ndescription: Example skill\ncompatibility: .NET SDK\n---\n# Example\n");

        if (valid)
        {
            var entry = Assert.Single(SkillCatalogPackage.LoadFromDirectory(new DirectoryInfo(directory.Path), "test", "test").Skills);
            Assert.Equal("example", entry.Name);
            Assert.Equal(ecosystem, entry.PackageEcosystem);
        }
        else
        {
            var error = Assert.Throws<InvalidOperationException>(() => SkillCatalogPackage.LoadFromDirectory(new DirectoryInfo(directory.Path), "test", "test"));
            Assert.Contains("package_ecosystem must be nuget or npm", error.Message, StringComparison.Ordinal);
        }
    }

    [Theory]
    [InlineData("\n")]
    [InlineData("\r\n")]
    public void LoadFromDirectory_AcceptsPortableLineEndingsWithoutChangingSource(string newline)
    {
        using var temporary = new TemporaryDirectory();
        var package = Directory.CreateDirectory(Path.Combine(temporary.Path, "catalog", "Tools", "Portable"));
        File.WriteAllText(Path.Combine(package.FullName, "manifest.json"), """{"name":"Portable","title":"Portable"}""");
        var skillDirectory = Directory.CreateDirectory(Path.Combine(package.FullName, "skills", "portable"));
        File.WriteAllText(Path.Combine(skillDirectory.FullName, "manifest.json"), """{"version":"1.0.0","category":"Quality","compatibility":".NET"}""");
        var source = "---\nname: portable\ndescription: Portable skill\n---\n# Portable\n".ReplaceLineEndings(newline);
        var path = Path.Combine(skillDirectory.FullName, "SKILL.md");
        File.WriteAllText(path, source);
        var bytes = File.ReadAllBytes(path);
        var agentDirectory = Directory.CreateDirectory(Path.Combine(package.FullName, "agents", "portable-agent"));
        var agentSource = "---\nname: portable-agent\ndescription: Portable agent\nskills:\n  - portable\n---\n# Portable agent\n".ReplaceLineEndings(newline);
        var agentPath = Path.Combine(agentDirectory.FullName, "AGENT.md");
        File.WriteAllText(agentPath, agentSource);
        var agentBytes = File.ReadAllBytes(agentPath);

        var skill = Assert.Single(SkillCatalogPackage.LoadFromDirectory(new DirectoryInfo(temporary.Path), "test", "test").Skills);

        Assert.Equal("portable", skill.Name);
        Assert.Equal("Portable skill", skill.Description);
        Assert.Equal(bytes, File.ReadAllBytes(path));
        var agent = Assert.Single(AgentCatalogPackage.LoadFromDirectory(new DirectoryInfo(temporary.Path), "test").Agents);
        Assert.Equal("portable-agent", agent.Name);
        Assert.Equal(["portable"], agent.Skills);
        Assert.Equal(agentBytes, File.ReadAllBytes(agentPath));
    }

    [Fact]
    public void LoadFromDirectory_PreservesOpaqueUpstreamMetadata()
    {
        using var tempDirectory = new TemporaryDirectory();
        var packageDirectory = Directory.CreateDirectory(Path.Combine(tempDirectory.Path, "catalog", "Testing", "Official-DotNet-Test"));
        File.WriteAllText(Path.Combine(packageDirectory.FullName, "manifest.json"), """{"name":"Official-DotNet-Test","title":"Official .NET Test"}""");
        var skillDirectory = Directory.CreateDirectory(Path.Combine(packageDirectory.FullName, "skills", "run-tests"));
        File.WriteAllText(Path.Combine(skillDirectory.FullName, "manifest.json"), """{"version":"1.0.0","category":"Testing","compatibility":".NET SDK"}""");
        var skillPath = Path.Combine(skillDirectory.FullName, "SKILL.md");
        const string source = """
            ---
            name: run-tests
            metadata:
              portability: portable
              binding-revision: "1"
            # A comment does not end the metadata mapping.
              name: must-not-override-name
              category: must-not-become-catalog-metadata
              nested:
                flags:
                  - optional-overlay
            description: >-
              Run repository-compatible tests.
            license: MIT
            ---
            # Run tests
            """;
        File.WriteAllText(skillPath, source);

        var catalog = SkillCatalogPackage.LoadFromDirectory(new DirectoryInfo(tempDirectory.Path), "test payload", "test");

        var skill = Assert.Single(catalog.Skills);
        Assert.Equal("run-tests", skill.Name);
        Assert.Equal("Run repository-compatible tests.", skill.Description);
        Assert.Equal("Testing", skill.Category);
        Assert.Equal(source, File.ReadAllText(skillPath));
    }

    [Fact]
    public void LoadFromDirectory_ScansCatalogTree()
    {
        using var tempDirectory = new TemporaryDirectory();

        static void WritePackageManifest(string root, string type, string package, string json)
        {
            var packageDirectory = Directory.CreateDirectory(Path.Combine(root, "catalog", type, package));
            File.WriteAllText(Path.Combine(packageDirectory.FullName, "manifest.json"), json);
        }

        static void WriteSkill(string root, string type, string package, string skillName, string title)
        {
            var skillDirectory = Directory.CreateDirectory(Path.Combine(root, "catalog", type, package, "skills", skillName));
            File.WriteAllText(
                Path.Combine(skillDirectory.FullName, "SKILL.md"),
                $"""
                ---
                name: {skillName}
                description: "{title}"
                compatibility: "codex,claude,copilot,gemini"
                ---

                # {title}
                """);
        }

        static void WriteSkillManifest(string root, string type, string package, string skillName, string json)
        {
            var skillDirectory = Directory.CreateDirectory(Path.Combine(root, "catalog", type, package, "skills", skillName));
            File.WriteAllText(Path.Combine(skillDirectory.FullName, "manifest.json"), json);
        }

        WritePackageManifest(
            tempDirectory.Path,
            "Frameworks",
            "Aspire",
            """
            {
              "name": "Aspire",
              "title": ".NET Aspire",
              "description": "Cloud-native app host for distributed .NET apps",
              "links": {
                "repository": "https://github.com/dotnet/aspire",
                "docs": "https://learn.microsoft.com/en-us/dotnet/aspire/",
                "nuget": "https://www.nuget.org/packages/Aspire.Hosting"
              }
            }
            """);
        WriteSkill(tempDirectory.Path, "Frameworks", "Aspire", "aspire", ".NET Aspire");
        WriteSkillManifest(tempDirectory.Path, "Frameworks", "Aspire", "aspire", """{"version":"1.0.0","category":"Cloud","package_prefix":"Aspire"}""");

        WritePackageManifest(tempDirectory.Path, "Frameworks", "Orleans", """{"name":"Orleans","title":"Orleans","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Frameworks", "Orleans", "orleans", "Orleans");
        WriteSkillManifest(tempDirectory.Path, "Frameworks", "Orleans", "orleans", """{"version":"1.0.0","category":"Distributed"}""");

        WritePackageManifest(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-Graph", """{"name":"ManagedCode-Orleans-Graph","title":"ManagedCode Orleans Graph","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-Graph", "managedcode-orleans-graph", "ManagedCode Orleans Graph");
        WriteSkillManifest(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-Graph", "managedcode-orleans-graph", """{"version":"1.0.0","category":"Distributed"}""");

        WritePackageManifest(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-SignalR", """{"name":"ManagedCode-Orleans-SignalR","title":"ManagedCode Orleans SignalR","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-SignalR", "managedcode-orleans-signalr", "ManagedCode Orleans SignalR");
        WriteSkillManifest(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-SignalR", "managedcode-orleans-signalr", """{"version":"1.0.0","category":"Distributed"}""");

        WritePackageManifest(tempDirectory.Path, "Frameworks", "Worker-Services", """{"name":"Worker-Services","title":"Worker Services","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Frameworks", "Worker-Services", "worker-services", "Worker Services");
        WriteSkillManifest(tempDirectory.Path, "Frameworks", "Worker-Services", "worker-services", """{"version":"1.0.0","category":"Cloud"}""");

        WritePackageManifest(tempDirectory.Path, "Frameworks", "SignalR", """{"name":"SignalR","title":"SignalR","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Frameworks", "SignalR", "signalr", "SignalR");
        WriteSkillManifest(tempDirectory.Path, "Frameworks", "SignalR", "signalr", """{"version":"1.0.0","category":"Web"}""");

        var package = SkillCatalogPackage.LoadFromDirectory(
            new DirectoryInfo(tempDirectory.Path),
            "test payload",
            "test");

        var aspire = Assert.Single(package.Skills, skill => skill.Name == "aspire");
        Assert.Equal("Aspire", aspire.PackagePrefix);
        Assert.Equal("https://github.com/dotnet/aspire", aspire.Links.Repository);
        Assert.Equal("https://learn.microsoft.com/en-us/dotnet/aspire/", aspire.Links.Docs);
        Assert.Equal("https://www.nuget.org/packages/Aspire.Hosting", aspire.Links.NuGet);
        Assert.True(aspire.TokenCount > 0);
        Assert.Contains(package.Packages, bundle => bundle.Name == "orleans");
        Assert.DoesNotContain(package.Packages, bundle => string.Equals(bundle.Kind, "category", StringComparison.OrdinalIgnoreCase));
        Assert.Equal("aspire", package.ResolveSkillSource("aspire").Name);
    }

    [Fact]
    public void LoadFromDirectory_AllowsFrontmatterCommentsAfterFoldedDescription()
    {
        using var tempDirectory = new TemporaryDirectory();
        var skillDirectory = Directory.CreateDirectory(
            Path.Combine(tempDirectory.Path, "catalog", "Testing", "Official-DotNet-Test", "skills", "find-untested-sources"));

        Directory.CreateDirectory(Path.Combine(tempDirectory.Path, "catalog", "Testing", "Official-DotNet-Test"));
        File.WriteAllText(
            Path.Combine(tempDirectory.Path, "catalog", "Testing", "Official-DotNet-Test", "manifest.json"),
            """{"name":"Official-DotNet-Test","title":"Official .NET Test","description":"","links":{}}""");
        File.WriteAllText(
            Path.Combine(skillDirectory.FullName, "manifest.json"),
            """{"version":"1.0.0","category":"Testing","compatibility":"Requires .NET test work."}""");
        File.WriteAllText(
            Path.Combine(skillDirectory.FullName, "SKILL.md"),
            """
            ---
            name: find-untested-sources
            description: >
              Parse source files and tests.
              Emit JSON output.
            # Kept out of default model menus but still invocable by name.
            disable-model-invocation: true
            ---

            # Find Untested Sources
            """);

        var package = SkillCatalogPackage.LoadFromDirectory(
            new DirectoryInfo(tempDirectory.Path),
            "test payload",
            "test");

        var skill = Assert.Single(package.Skills);
        Assert.Equal("find-untested-sources", skill.Name);
        Assert.Equal("Parse source files and tests. Emit JSON output.", skill.Description);
    }

    [Fact]
    public void LoadFromDirectory_RejectsInlineSkillVersionAndCategory()
    {
        using var tempDirectory = new TemporaryDirectory();
        var skillDirectory = Directory.CreateDirectory(Path.Combine(tempDirectory.Path, "catalog", "Frameworks", "Aspire", "skills", "aspire"));

        File.WriteAllText(
            Path.Combine(tempDirectory.Path, "catalog", "Frameworks", "Aspire", "manifest.json"),
            """{"name":"Aspire","title":"Aspire","description":"","links":{}}""");
        File.WriteAllText(
            Path.Combine(skillDirectory.FullName, "SKILL.md"),
            """
            ---
            name: aspire
            version: "1.0.0"
            category: "Cloud"
            description: "Aspire"
            compatibility: "codex"
            ---

            # Aspire
            """);

        var exception = Assert.Throws<InvalidOperationException>(
            () => SkillCatalogPackage.LoadFromDirectory(new DirectoryInfo(tempDirectory.Path), "test payload", "test"));

        Assert.Contains("must not declare", exception.Message, StringComparison.Ordinal);
        Assert.Contains("version", exception.Message, StringComparison.Ordinal);
        Assert.Contains("category", exception.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void LoadFromDirectory_DiscoversCustomCategoryAndTypeWithoutCodeConstants()
    {
        using var tempDirectory = new TemporaryDirectory();

        static void WritePackageManifest(string root, string type, string package, string json)
        {
            var targetDirectory = Directory.CreateDirectory(Path.Combine(root, "catalog", type, package));
            File.WriteAllText(Path.Combine(targetDirectory.FullName, "manifest.json"), json);
        }

        static void WriteSkill(string root, string type, string package, string skillName, string title)
        {
            var targetDirectory = Directory.CreateDirectory(Path.Combine(root, "catalog", type, package, "skills", skillName));
            File.WriteAllText(
                Path.Combine(targetDirectory.FullName, "SKILL.md"),
                $"""
                ---
                name: {skillName}
                description: "{title}"
                compatibility: "codex"
                ---

                # {title}
                """);
        }

        static void WriteSkillManifest(string root, string type, string package, string skillName, string json)
        {
            var targetDirectory = Directory.CreateDirectory(Path.Combine(root, "catalog", type, package, "skills", skillName));
            File.WriteAllText(Path.Combine(targetDirectory.FullName, "manifest.json"), json);
        }

        WritePackageManifest(tempDirectory.Path, "Frameworks", "Orleans", """{"name":"Orleans","title":"Orleans","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Frameworks", "Orleans", "orleans", "Orleans");
        WriteSkillManifest(tempDirectory.Path, "Frameworks", "Orleans", "orleans", """{"version":"1.0.0","category":"Distributed"}""");

        WritePackageManifest(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-Graph", """{"name":"ManagedCode-Orleans-Graph","title":"ManagedCode Orleans Graph","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-Graph", "managedcode-orleans-graph", "ManagedCode Orleans Graph");
        WriteSkillManifest(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-Graph", "managedcode-orleans-graph", """{"version":"1.0.0","category":"Distributed"}""");

        WritePackageManifest(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-SignalR", """{"name":"ManagedCode-Orleans-SignalR","title":"ManagedCode Orleans SignalR","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-SignalR", "managedcode-orleans-signalr", "ManagedCode Orleans SignalR");
        WriteSkillManifest(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-SignalR", "managedcode-orleans-signalr", """{"version":"1.0.0","category":"Distributed"}""");

        WritePackageManifest(tempDirectory.Path, "Frameworks", "Worker-Services", """{"name":"Worker-Services","title":"Worker Services","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Frameworks", "Worker-Services", "worker-services", "Worker Services");
        WriteSkillManifest(tempDirectory.Path, "Frameworks", "Worker-Services", "worker-services", """{"version":"1.0.0","category":"Cloud"}""");

        WritePackageManifest(tempDirectory.Path, "Frameworks", "Aspire", """{"name":"Aspire","title":"Aspire","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Frameworks", "Aspire", "aspire", "Aspire");
        WriteSkillManifest(tempDirectory.Path, "Frameworks", "Aspire", "aspire", """{"version":"1.0.0","category":"Cloud"}""");

        WritePackageManifest(tempDirectory.Path, "Frameworks", "SignalR", """{"name":"SignalR","title":"SignalR","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Frameworks", "SignalR", "signalr", "SignalR");
        WriteSkillManifest(tempDirectory.Path, "Frameworks", "SignalR", "signalr", """{"version":"1.0.0","category":"Web"}""");

        var packageDirectory = Directory.CreateDirectory(Path.Combine(tempDirectory.Path, "catalog", "Analyzers", "Observability"));
        var skillDirectory = Directory.CreateDirectory(Path.Combine(packageDirectory.FullName, "skills", "observability-analyzer"));

        File.WriteAllText(
            Path.Combine(packageDirectory.FullName, "manifest.json"),
            """{"name":"Observability","title":"Observability","description":"","links":{}}""");
        File.WriteAllText(
            Path.Combine(skillDirectory.FullName, "SKILL.md"),
            """
            ---
            name: observability-analyzer
            description: "Observability analyzer"
            compatibility: "codex"
            ---

            # Observability analyzer
            """);
        File.WriteAllText(
            Path.Combine(skillDirectory.FullName, "manifest.json"),
            """{"version":"1.0.0","category":"Observability"}""");

        var package = SkillCatalogPackage.LoadFromDirectory(
            new DirectoryInfo(tempDirectory.Path),
            "test payload",
            "test");

        var skill = Assert.Single(package.Skills, candidate => candidate.Name == "observability-analyzer");
        Assert.Equal("Analyzer", skill.Type);
        Assert.DoesNotContain(package.Packages, bundle => string.Equals(bundle.Kind, "category", StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public void LoadFromDirectory_AllowsUpstreamSkillMarkdownWithoutInlineCompatibility()
    {
        using var tempDirectory = new TemporaryDirectory();

        static void WritePackageManifest(string root, string type, string package, string json)
        {
            var targetDirectory = Directory.CreateDirectory(Path.Combine(root, "catalog", type, package));
            File.WriteAllText(Path.Combine(targetDirectory.FullName, "manifest.json"), json);
        }

        static void WriteSkill(string root, string type, string package, string skillName, string title)
        {
            var targetDirectory = Directory.CreateDirectory(Path.Combine(root, "catalog", type, package, "skills", skillName));
            File.WriteAllText(
                Path.Combine(targetDirectory.FullName, "SKILL.md"),
                $"""
                ---
                name: {skillName}
                description: "{title}"
                compatibility: "codex"
                ---

                # {title}
                """);
        }

        static void WriteSkillManifest(string root, string type, string package, string skillName, string json)
        {
            var targetDirectory = Directory.CreateDirectory(Path.Combine(root, "catalog", type, package, "skills", skillName));
            File.WriteAllText(Path.Combine(targetDirectory.FullName, "manifest.json"), json);
        }

        WritePackageManifest(tempDirectory.Path, "Frameworks", "Orleans", """{"name":"Orleans","title":"Orleans","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Frameworks", "Orleans", "orleans", "Orleans");
        WriteSkillManifest(tempDirectory.Path, "Frameworks", "Orleans", "orleans", """{"version":"1.0.0","category":"Distributed"}""");

        WritePackageManifest(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-Graph", """{"name":"ManagedCode-Orleans-Graph","title":"ManagedCode Orleans Graph","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-Graph", "managedcode-orleans-graph", "ManagedCode Orleans Graph");
        WriteSkillManifest(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-Graph", "managedcode-orleans-graph", """{"version":"1.0.0","category":"Distributed"}""");

        WritePackageManifest(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-SignalR", """{"name":"ManagedCode-Orleans-SignalR","title":"ManagedCode Orleans SignalR","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-SignalR", "managedcode-orleans-signalr", "ManagedCode Orleans SignalR");
        WriteSkillManifest(tempDirectory.Path, "Libraries", "ManagedCode-Orleans-SignalR", "managedcode-orleans-signalr", """{"version":"1.0.0","category":"Distributed"}""");

        WritePackageManifest(tempDirectory.Path, "Frameworks", "Worker-Services", """{"name":"Worker-Services","title":"Worker Services","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Frameworks", "Worker-Services", "worker-services", "Worker Services");
        WriteSkillManifest(tempDirectory.Path, "Frameworks", "Worker-Services", "worker-services", """{"version":"1.0.0","category":"Cloud"}""");

        WritePackageManifest(tempDirectory.Path, "Frameworks", "Aspire", """{"name":"Aspire","title":"Aspire","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Frameworks", "Aspire", "aspire", "Aspire");
        WriteSkillManifest(tempDirectory.Path, "Frameworks", "Aspire", "aspire", """{"version":"1.0.0","category":"Cloud"}""");

        WritePackageManifest(tempDirectory.Path, "Frameworks", "SignalR", """{"name":"SignalR","title":"SignalR","description":"","links":{}}""");
        WriteSkill(tempDirectory.Path, "Frameworks", "SignalR", "signalr", "SignalR");
        WriteSkillManifest(tempDirectory.Path, "Frameworks", "SignalR", "signalr", """{"version":"1.0.0","category":"Web"}""");

        var packageDirectory = Directory.CreateDirectory(Path.Combine(tempDirectory.Path, "catalog", "Platform", "Official-DotNet-AI"));
        var skillDirectory = Directory.CreateDirectory(Path.Combine(packageDirectory.FullName, "skills", "mcp-csharp-create"));

        File.WriteAllText(
            Path.Combine(packageDirectory.FullName, "manifest.json"),
            """{"name":"dotnet-ai","title":"Official .NET skills: dotnet-ai","description":"","links":{}}""");
        File.WriteAllText(
            Path.Combine(skillDirectory.FullName, "SKILL.md"),
            """
            ---
            name: mcp-csharp-create
            description: >
              Create MCP servers using the C# SDK and .NET project templates. Covers scaffolding,
              tool implementation, and transport configuration.
            ---

            # C# MCP Server Creation
            """);
        File.WriteAllText(
            Path.Combine(skillDirectory.FullName, "manifest.json"),
            """
            {
              "version": "0.1.0",
              "category": "AI",
              "compatibility": "Requires a .NET repository working with AI, ML, or MCP workloads."
            }
            """);

        var package = SkillCatalogPackage.LoadFromDirectory(
            new DirectoryInfo(tempDirectory.Path),
            "test payload",
            "test");

        var skill = Assert.Single(package.Skills, candidate => candidate.Name == "mcp-csharp-create");
        Assert.Equal("AI", skill.Category);
        Assert.Equal("Requires a .NET repository working with AI, ML, or MCP workloads.", skill.Compatibility);
        Assert.Equal(
            "Create MCP servers using the C# SDK and .NET project templates. Covers scaffolding, tool implementation, and transport configuration.",
            skill.Description);
    }

    [Fact]
    public void ResolveSkillSource_RejectsEscapingManifestPath()
    {
        using var tempDirectory = new TemporaryDirectory();

        var manifest = new SkillManifest
        {
            Skills =
            [
                new SkillEntry
                {
                    Name = "dotnet-escape",
                    Title = "Escape",
                    Version = "1.0.0",
                    Category = "Test",
                    Type = "Library",
                    Package = "Escape",
                    Description = "Escape test",
                    Compatibility = "codex",
                    Path = "../outside"
                },
            ],
        };

        var package = SkillCatalogPackage.LoadFromManifest(new DirectoryInfo(tempDirectory.Path), manifest, "test payload", "test");

        var exception = Assert.Throws<InvalidOperationException>(() => package.ResolveSkillSource("dotnet-escape"));

        Assert.Contains("must stay within", exception.Message, StringComparison.Ordinal);
    }
}
