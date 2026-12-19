using ManagedCode.DotnetSkills.Runtime;

namespace ManagedCode.DotnetSkills.Tests;

public sealed class ProjectSkillAutoSyncServiceTests
{
    [Fact]
    public void BuildPlan_PrunesPackageDrivenSkills_ButKeepsProtectedDiagnosticsAndGraphify()
    {
        using var tempDirectory = new TemporaryDirectory();
        var projectPath = Path.Combine(tempDirectory.Path, "App.csproj");
        File.WriteAllText(
            projectPath,
            """
            <Project Sdk="Microsoft.NET.Sdk">
              <PropertyGroup>
                <TargetFramework>net10.0</TargetFramework>
              </PropertyGroup>
            </Project>
            """);

        var catalog = TestCatalog.Load();
        var installer = new SkillInstaller(catalog);
        var layout = SkillInstallTarget.Resolve(
            explicitTargetPath: null,
            agent: AgentPlatform.Codex,
            scope: InstallScope.Project,
            projectDirectory: tempDirectory.Path);
        var selected = installer.SelectSkills(["aspire", "xunit", "coverlet", "graphify-dotnet"], installAll: false);

        installer.Install(selected, layout, force: false);

        var stateStore = new AutoManagedSkillStateStore();
        stateStore.Save(layout.PrimaryRoot, tempDirectory.Path, selected.Select(skill => skill.Name));

        var service = new ProjectSkillAutoSyncService(catalog);
        var plan = service.BuildPlan(tempDirectory.Path, layout, installer, prune: true);

        Assert.True(plan.MatchedPreviousProject);
        Assert.Contains(plan.SkillsToRemove, skill => skill.Name == "aspire");
        Assert.Contains(plan.SkillsToRemove, skill => skill.Name == "xunit");
        Assert.DoesNotContain(plan.SkillsToRemove, skill => skill.Name == "graphify-dotnet");
        Assert.DoesNotContain(plan.SkillsToRemove, skill => skill.Name == "coverlet");
        Assert.Contains(plan.ProtectedStaleSkills, skill => skill.Name == "coverlet");
        Assert.Contains(plan.ProtectedStaleSkills, skill => skill.Name == "graphify-dotnet");
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public void PruneOnlyRemovesSkillsInstalledByAutoSync(bool manuallyInstalled)
    {
        using var project = new TemporaryDirectory();
        var path = Path.Combine(project.Path, "App.csproj");
        File.WriteAllText(path, """
            <Project Sdk="Microsoft.NET.Sdk">
              <ItemGroup><PackageReference Include="xunit" Version="2.9.3" /></ItemGroup>
            </Project>
            """);
        var catalog = TestCatalog.Load();
        var service = new ProjectSkillAutoSyncService(catalog);
        var installer = new SkillInstaller(catalog);
        var layout = SkillInstallTarget.Resolve(null, AgentPlatform.Codex, InstallScope.Project, project.Path);
        var selection = installer.SelectSkills(["xunit"], installAll: false);
        if (manuallyInstalled)
        {
            installer.Install(selection, layout, force: false);
        }

        var plan = service.BuildPlan(project.Path, layout, installer, prune: false);
        Assert.Contains(plan.DesiredSkills, skill => skill.Name == "xunit");
        installer.Install(plan.DesiredSkills, layout, force: false);
        service.SaveState(layout, plan);
        File.WriteAllText(path, """<Project Sdk="Microsoft.NET.Sdk" />""");
        var stale = service.BuildPlan(project.Path, layout, installer, prune: true);
        Assert.Equal(!manuallyInstalled, stale.SkillsToRemove.Any(skill => skill.Name == "xunit"));

        installer.Remove(stale.SkillsToRemove, layout);
        Assert.Equal(manuallyInstalled, installer.IsInstalled(selection.Single(), layout));
        installer.Install(selection, layout, force: false);
        var afterManualInstall = service.BuildPlan(project.Path, layout, installer, prune: true);
        Assert.DoesNotContain(afterManualInstall.SkillsToRemove, skill => skill.Name == "xunit");
    }
}
