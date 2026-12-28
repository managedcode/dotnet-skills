# Running and checking a SharpConsoleUI app

A terminal app cannot be checked by reading its output: the screen is the output,
and `dotnet run` from a script or an agent session has no terminal to draw on.
SharpConsoleUI can run without one. Use this loop after every change to the UI:

```mermaid
flowchart LR
  A["Build"] --> B["Start with --headless"]
  B --> C["cxdbg snapshot: read the screen"]
  C --> D["cxdbg send / invoke: use the app"]
  D --> E["cxdbg settled: wait"]
  E --> C
  C --> F["Ctrl+Q: stop it"]
```

## 1. Let the app start without a terminal

Choose the driver from an argument. Nothing else in the app changes:

```csharp
IConsoleDriver driver = args.Contains("--headless")
    ? new HeadlessConsoleDriver(120, 40)
    : new NetConsoleDriver(RenderMode.Buffer);
var system = new ConsoleWindowSystem(driver);
```

## 2. Start it with a diagnostics socket

`cxdbg` is the library's debugger. Install it once: `dotnet tool install -g cxdbg`.

```bash
dotnet build
export SOCK=/tmp/myapp.sock; rm -f "$SOCK"
SHARPCONSOLEUI_DIAGNOSTICS_SOCKET="$SOCK" ./bin/Debug/net10.0/MyApp --headless < /dev/null > /dev/null 2>&1 &
for i in $(seq 40); do [ -S "$SOCK" ] && break; sleep 0.25; done
```

Run the built program, not `dotnet run`, so that the process you stop is the app.
Wait for the socket file instead of a fixed time. Without `--headless` the app
asks on its terminal for permission before it opens the socket, and refuses when
there is nobody to ask.

## 3. Look, act, look again

```bash
cxdbg snapshot -s "$SOCK"                  # the screen, as text
cxdbg send key Tab -s "$SOCK"              # one key: Tab, Enter, Down, F5, C-q, S-Tab
cxdbg send key '"hello"' -s "$SOCK"        # text: the inner quotes say "type this"
cxdbg settled -s "$SOCK"                   # ask again until it says settled
cxdbg snapshot -s "$SOCK"
cxdbg send key C-q -s "$SOCK"              # quit the way a user does
```

| Question | Command |
|---|---|
| What does the screen show? | `cxdbg snapshot` (`--ansi` for colour) |
| What does it look like? | `cxdbg image --path shot.png` |
| Where is each control, and how big? | `cxdbg show tree` |
| Which control has the keyboard? | `cxdbg focus` |
| Can Tab reach it? | `cxdbg reachable` |
| Press a button by name | `cxdbg invoke --name okButton` (its `.WithName(...)`, or the id from `tree`) |
| Click a point | `cxdbg send click 31 17` (screen column and row, from 0) |
| Does it work in a small terminal? | `cxdbg send resize 60 20`, then `snapshot` |
| Did something fail? | `cxdbg logs --level Warning` |

`settled` answers for the screen, not for work the app does on its own threads:
after starting such work, look for its result in the snapshot.

Before 2.16.0 a control's `absolute` position in `tree` did not include the
window's own position. With an older version, take click points from `snapshot`,
or use `invoke`.

**A control that is in `tree` with a width or height of 0 is invisible on the
screen.** That is the usual cause of "I added it and it does not show": look at
the sizes in `tree` from the control up to its container.

## In a test

The same thing without a process, a socket or a terminal:

```csharp
using SharpConsoleUI;
using SharpConsoleUI.Builders;
using SharpConsoleUI.Drivers;
using SharpConsoleUI.Surfaces;

var driver = new HeadlessConsoleDriver(80, 25);
var system = new ConsoleWindowSystem(driver);
var count = 0;
new WindowBuilder(system)
    .WithTitle("Counter")
    .Maximized()
    .AddControl(Controls.Button("Add").OnClick((_, _) => count++).Build())
    .BuildAndShow();

using var session = system.RunInBackground();   // returns once the first frame is drawn
driver.SimulateKeyPress(new ConsoleKeyInfo('\r', ConsoleKey.Enter, false, false, false));
await system.WaitUntilSettledAsync();

string screen = system.ComposedSurface().ToText();
if (count != 1 || !screen.Contains("Counter"))
    throw new Exception(screen);
```

Put the code that builds the UI in a method that takes the `ConsoleWindowSystem`,
and both the app and its tests can call it. An error while starting is thrown by
`RunInBackground()`; one after that is in `session.Fault`.

## Before you say it works

- You saw the new part in a `snapshot`, not only a build without errors.
- You used it: a key, a click or `invoke`, and the next `snapshot` shows the effect.
- You looked at it at a small size (`cxdbg send resize 60 20`).
- `cxdbg logs --level Warning` shows nothing new.
- The app ended by itself on Ctrl+Q, and no process of yours is still running.
