# Tables

`TableControl` (`Controls.Table()`) is the control for rows and columns: selection,
sorting, filtering, cell editing, checkboxes, live rows, and millions of rows from
a data source. For rows that nest use `Controls.TreeTable()`, which adds a tree to
everything here.

## A live table with a filter box

A complete program: rows arrive while it runs, the text box narrows them on every
key, and the view follows the newest row until the user moves away from the end.

```csharp
using SharpConsoleUI;
using SharpConsoleUI.Builders;
using SharpConsoleUI.Configuration;
using SharpConsoleUI.Controls;
using SharpConsoleUI.Drivers;
using SharpConsoleUI.Layout;
using SharpConsoleUI.Parsing;

IConsoleDriver driver = args.Contains("--headless")
    ? new HeadlessConsoleDriver(100, 30)
    : new NetConsoleDriver(RenderMode.Buffer);
var system = new ConsoleWindowSystem(driver, ConsoleWindowSystemOptions.Create() with
{
    ShowTopPanel = false,
    ShowBottomPanel = false
});

var table = Controls.Table()
    .AddColumn("Time", TextJustification.Left, 8)      // a fixed width
    .AddColumn("Level", TextJustification.Left, 7)
    .AddColumn("Message")                              // takes what is left
    .Interactive()                                     // without this it is display only
    .WithSorting()                                     // click a header
    .WithVerticalAlignment(VerticalAlignment.Fill)     // or it is as tall as its rows
    .StretchHorizontal()
    .Rounded()
    .Build();

var filter = Controls.Prompt("Filter: ")
    .WithAlignment(HorizontalAlignment.Stretch)        // room for the text
    .UnfocusOnEnter(false)
    .OnInputChanged((_, text) => Filter(text))
    .Build();

new WindowBuilder(system)
    .WithTitle("Events")
    .Maximized()
    .Frameless()
    .AddControl(filter)
    .AddControl(table)
    .WithAsyncWindowThread(async (_, token) =>              // runs in the background
    {
        for (int i = 1; !token.IsCancellationRequested; i++)
        {
            string level = i % 5 == 0 ? "[red]ERROR[/]" : "INFO";
            string message = MarkupParser.Escape($"Request [{i}] served");
            system.EnqueueOnUIThread(() => AddRow($"{DateTime.Now:HH:mm:ss}", level, message));
            await Task.Delay(200, token);
        }
    })
    .BuildAndShow();

system.Run();

void AddRow(params string[] cells) => KeepFollowing(() => table.AddRow(cells));

void Filter(string text) => KeepFollowing(() => table.ApplyFilter(text));   // empty text clears the filter

// If the last row was selected, selects the new last row, which also scrolls to it.
void KeepFollowing(Action change)
{
    bool atEnd = table.SelectedRowIndex >= table.RowCount - 1;
    change();
    if (atEnd) table.SelectedRowIndex = table.RowCount - 1;
}
```

What it relies on:

- **Cells are markup.** `[red]ERROR[/]` is a colour. Pass text you did not write
  through `MarkupParser.Escape`, or its brackets are read as tags.
- **Following new rows**: selecting the last row, as above, works in every version.
  From 2.16.0 `table.AutoScroll = true` does it without a selection: it stops when the
  user scrolls up and starts again at the end. Before 2.16.0 it does nothing for new
  rows. Applying a filter by itself selects the first match.
- **The selected row is drawn in the selection's colours**, so markup colours in its
  cells do not show while it is selected.
- The first control added has the keyboard at the start: here the filter box. Use
  `window.FocusControl(control)` for another one.
- **Rows added while a filter or a sort is on take their place in it.** Add rows
  as usual; do not filter them yourself.
- `RowCount` and `SelectedRowIndex` count the rows shown, after the filter.

## Rows

```csharp
table.AddRow("12:00:01", "INFO", "Started");
table.AddRow(new TableRow("12:00:02", "WARN", "Slow") { Tag = record });   // your object, back in e.g. SelectedRowItemChanged
table.AddRows(many);                                                       // one layout for all of them
table.SetData(rows);                                                       // replace every row
table.Rows[0].Cells[1] = "[green]OK[/]";                                   // redraws by itself
table.RemoveRow(0);
table.ClearRows();
```

## Filter and sort

`.WithFiltering()` adds a filter of its own: the user presses `/`, types, and Enter
keeps it. Use it when the app has no filter box. `ApplyFilter` takes the same text:

| Text | Shows the rows where |
|---|---|
| `timeout` | any column contains it |
| `level:error` | the Level column contains it |
| `qty>500` | the number in the Qty column is larger |
| `error db` | both words match |
| `error\|warn` | either one matches |

Filters match the text as shown, without markup: `[7]` finds `[7]`. To search for text
that contains `|`, `>` or `<` literally, filter your own list and call `SetData`.

`SortByColumn(index)` does what a click on that header does. Sorting compares
text; for numbers and dates give the column a `CustomComparer`.

## Selection and events

- `SelectedRowChanged` gives the index, `SelectedRowItemChanged` the `TableRow`.
- `RowActivated` is Enter or a double click: use it to open something.
- `.WithCheckboxMode()` puts a checkbox on each row; `GetCheckedRows()` reads them.
  `.WithHeaderCheckbox()` adds "select all" to the header (2.16.0 or later).
- `.WithCellNavigation()` and `.WithInlineEditing()` make it an editable grid.

## Many rows

Above some thousands of rows, implement `ITableDataSource` and pass it to
`.WithDataSource(source)`. The table then asks only for the rows on the screen.
There are no `TableRow` objects in this mode: read `GetSelectedIndices()` instead of
`GetCheckedRows()`. `dotnet new tui-workbench` has a working one over 100,000 rows.
