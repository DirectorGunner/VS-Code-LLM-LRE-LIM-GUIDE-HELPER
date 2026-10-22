# kaizen.py manage gui

Open a graphical user interface. One flag names the window to open and is required, so nothing here takes a payload file or selects a record by ID.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `monitor` | Opens a monitor window: with --reprose, a campaign's progress, active claims and controls; with --model, the GPU state, running models, recent model calls and an emergency stop. Use when the owner asks to watch a campaign or the local models. | [CLI_MANAGE_gui_monitor.md](CLI_MANAGE_gui_monitor.md) |
| `explorer` | Opens the database explorer window on the control database, read-only, with its catalog, rows, records and schema. Use when the owner asks to browse records in a window. | [CLI_MANAGE_gui_explorer.md](CLI_MANAGE_gui_explorer.md) |
