using ManagedCode.DotnetSkills.Runtime;
using SharpConsoleUI;
using SharpConsoleUI.Drivers;
using SharpConsoleUI.Surfaces;

namespace ManagedCode.DotnetSkills.Tests;

/// <summary>
/// Uses the SharpConsoleUI command center the way a user does: real keys in, and assertions on
/// what the screen shows. It runs on the headless driver, so no terminal is needed.
/// </summary>
public sealed class CommandCenterTests
{
    [Fact]
    public async Task Rail_DoesNotListAbout_BecauseHomeCarriesIt()
    {
        await using var shell = await Shell.OpenAsync();

        await shell.SeesAsync("this tool");
        await shell.SeesAsync("Workspace");
        Assert.DoesNotContain("About", shell.Screen);
    }

    [Fact]
    public async Task Palette_DoesNotListAbout()
    {
        await using var shell = await Shell.OpenAsync();

        shell.Press(ConsoleKey.P, '\u0010', control: true);
        await shell.SeesAsync("Refresh catalog");

        Assert.DoesNotContain("About", shell.Screen);
    }

    // 90 columns is the narrowest terminal that still shows the rail.
    [Theory]
    [InlineData(150)]
    [InlineData(120)]
    [InlineData(90)]
    public async Task Packages_ShowsWholeKind(int width)
    {
        await using var shell = await Shell.OpenAsync(width);

        await shell.OpenPackagesAsync();

        await shell.SeesAsync("Exact");
    }

    [Fact]
    public async Task Packages_ShowsLongPackageNameWhole()
    {
        await using var shell = await Shell.OpenAsync();

        await shell.OpenPackagesAsync();

        await shell.SeesAsync("Microsoft.CodeAnalysis.NetAnalyzers");
    }

    private sealed class Shell : IAsyncDisposable
    {
        private readonly TemporaryDirectory project;
        private readonly HeadlessConsoleDriver driver;
        private readonly ConsoleWindowSystem windowSystem;
        private readonly IDisposable running;

        private Shell(TemporaryDirectory project, InteractiveConsoleApp app, int width)
        {
            this.project = project;
            driver = new HeadlessConsoleDriver(width, 44);
            windowSystem = app.BuildCommandCenter(driver);
            running = windowSystem.RunInBackground();
        }

        public string Screen => windowSystem.ComposedSurface().ToText();

        public static async Task<Shell> OpenAsync(int width = 150)
        {
            var project = new TemporaryDirectory();
            var catalog = TestCatalog.Load();
            var agents = TestCatalog.LoadAgents();
            var app = new InteractiveConsoleApp(
                prompts: new FakeInteractivePrompts(),
                loadSkillCatalogAsync: (_, _, _, _) => Task.FromResult(catalog),
                loadAgentCatalog: () => agents,
                getToolUpdateStatusAsync: _ => Task.FromResult<ToolUpdateStatusInfo?>(null),
                projectDirectory: project.Path);
            await app.LoadCatalogsAsync(refreshCatalog: false);
            return new Shell(project, app, width);
        }

        public void Press(ConsoleKey key, char character = '\0', bool control = false) =>
            driver.SimulateKeyPress(new ConsoleKeyInfo(character, key, shift: false, alt: false, control));

        public async Task OpenPackagesAsync()
        {
            await SeesAsync("Session & telemetry");
            Press(ConsoleKey.DownArrow);
            Press(ConsoleKey.DownArrow);
            Press(ConsoleKey.Enter, '\r');
            await SeesAsync("package signals");
        }

        public async Task SeesAsync(string text)
        {
            var deadline = DateTime.UtcNow.AddSeconds(5);
            while (!Screen.Contains(text, StringComparison.Ordinal))
            {
                if (DateTime.UtcNow > deadline)
                {
                    Assert.Fail($"The screen never showed '{text}':{Environment.NewLine}{Screen}");
                }

                await Task.Delay(25);
            }
        }

        public ValueTask DisposeAsync()
        {
            running.Dispose();
            project.Dispose();
            return ValueTask.CompletedTask;
        }
    }
}
