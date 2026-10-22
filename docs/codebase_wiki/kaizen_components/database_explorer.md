# `kaizen_components/database_explorer`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Read-only explorer for SQLite and Turso database files: read engines, item models, and the window.

## Files

- `__init__.py`: Read-only explorer for SQLite and Turso database files: read engines, item models, and the window.
- `catalog_model.py`: The catalog tree: group nodes for tables, views, indexes, and triggers, each object under its group with its row count, and tables sharing a name prefix nested under one family node with the member count and the summed rows.
- `catalog_pane.py`: The catalog pane: a search box over the grouped catalog tree; double-click or Enter on an entry opens it.
- `column_kinds.py`: Column kinds: what each column of a table holds, inferred once per table from the declared type, the column name, the CHECK constraints of the table DDL, and the first page of values, plus the wording a cell of each kind shows and the tone a status word carries.
- `elided_label.py`: A label that elides its caption to the width it is given instead of forcing its pane wider, with the whole caption on the tooltip.
- `engine_selection.py`: Choose the read engine for one file: the SQLite header first, the standard library by default, Turso by choice or fallback.
- `engine_sqlite.py`: Read engine over the standard library SQLite binding: one read-only connection held for the session.
- `engine_turso.py`: Read engine over pyturso: a fresh connection per operation with query_only set, and no connection held between them.
- `explorer_commands.py`: The module the gui leaf spawns: parse the options, open the database read-only, and either print the session facts and the catalog as one JSON document (--smoke, no toolkit) or run the window through explorer_view with the settings file under the runtime root.
- `explorer_recent.py`: The explorer's recently opened databases, read from and written to one JSON file beside the settings file.
- `explorer_settings.py`: The explorer window's remembered settings, the theme, the font size, and the font weight, read from and written to one JSON file.
- `explorer_styles.py`: The whole window stylesheet rendered from one token set, with no toolkit import so a headless process can render it.
- `explorer_text.py`: Every string the explorer window shows, keyed once so a language pack can replace all wording without a code change.
- `explorer_theme.py`: The two theme token sets of the explorer window, dark and light, sharing one key list by construction, and the font size and font weight every token set can take.
- `explorer_view.py`: Run the explorer window: prove the toolkit imports before the window module is touched, load the remembered settings, build the application and the window on one open engine session, run the event loop, and close every session after it returns.
- `explorer_window.py`: The explorer main window: a menu bar whose File entries open and reread a database and whose View entries choose the settings, a header strip naming the open database, a catalog pane that takes the width of its widest name and every count after each catalog load, a tabbed table workspace, a side pane with the record inspector and the schema, a status bar, keyboard shortcuts, and the settings, theme, font size, and font weight, that restyle the whole window and are written to the settings file when the window has one.
- `filter_chips.py`: The filter rows above a grid: an editor line that adds one filter on one column, and a chip line, shown only while filters are active, with one removable chip per filter, the matching count against the unfiltered total, and a clear action.
- `flow_layout.py`: A layout that fills each line with the items that fit and wraps the rest onto the next line, so a row of controls keeps every caption whole at every font size instead of squeezing them.
- `grid_delegate.py`: The grid delegate: the row under the cursor and the current row are tinted across every cell under the styles the cells draw, an enumeration or boolean cell paints as a rounded chip tinted from the value's tone and capped in height by the font size, and every other cell paints through the base delegate.
- `header_strip.py`: The strip above the panes: which database is open, how it was opened, its size and journal, and the jump button.
- `inspector_pane.py`: The record inspector: one selected row read as grouped fields.
- `json_tree.py`: A bounded tree over one parsed JSON document: every member is a row with its key, its value, and its type, arrays are indexed, the first level opens and deeper branches stay collapsed, and a final muted row names the members past the node limit so a huge document cannot freeze the window.
- `jump_box.py`: The jump palette: Ctrl+K opens a search over every table, view, and column; Enter opens the chosen target.
- `menu_bar.py`: The window's menu bar: File opens a database, reopens a recent one, and rereads the open one, View chooses the theme, the font size, and the font weight.
- `open_database_dialog.py`: The Open database dialog: a path with a file picker and the engine choice, automatic, SQLite, or Turso.
- `read_contract.py`: Read-only contract of the explorer: typed refusals, catalog and page records, the session registry, and the engine base.
- `read_queries.py`: SQL composition for the read engines: identifier quoting, filter predicates, and keyset paging over validated names.
- `record_projection.py`: One row projected for the inspector: ordered field entries carrying the kind and tone of their column, the groups the inspector shows them in, and the references that leave or enter the row.
- `rows_model.py`: The grid model over one table: pages arrive through canFetchMore and fetchMore, sort and filter state live here.
- `schema_pane.py`: The schema side pane: the columns of the current table with their declared type, inferred kind, reference target, and constraints, its indexes and triggers, and its DDL with SQL colouring.
- `table_tab.py`: One table's workspace tab: filter chips above a virtualised grid over the rows model, a footer with one summary line, three density toggles, and a column menu, and loading, empty, and refused states shown in place of the grid, each in a scroll area so a state taller than a short tab scrolls instead of setting a height the filter and footer rows are then squeezed below.
- `text_highlighters.py`: Syntax colouring for the text boxes: JSON keys, strings, numbers, and literals in the inspector, and SQL keywords, strings, and comments in the schema pane, every colour read from the active theme tokens.

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 24

## Calls from other folders, as caller and callee pairs

- [`tests/database_explorer`](../tests/database_explorer.md): 188
