# `kaizen_components/reprose_engine/database`

[Up: `kaizen_components/reprose_engine`](../reprose_engine.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

The campaign database: the work state every controller and worker of a reprose campaign shares.

## Files

- `__init__.py`: The campaign database: the work state every controller and worker of a reprose campaign shares.
- `campaigns.py`: Register, name, list, stage, approve and remove the campaigns of the campaign database.
- `connection.py`: Open the campaign database: its path, its connection settings, its schema and its transactions.
- `controllers.py`: Join, heartbeat, stop and end the controllers of the campaign database.
- `records.py`: Record what happened in a campaign and what its model calls cost, and read them back.
- `schema.sql`
- `status.py`: Read one campaign's standing from the campaign database, and audit its finished rows against their files.
- `tasks.py`: Claim, hold, finish and return the tasks of the campaign database.
- `units.py`: The judged authoring units of author tasks, which the two passes keep so that nothing accepted is authored twice.

## Command areas whose handler reaches this folder

- [`kaizen.py manage engines`](../../../CLI/MANAGE/engines/CLI_MANAGE_engines.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../../kaizen_components.md): 14
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 12

## Calls from other folders, as caller and callee pairs

- [`tests/reprose`](../../tests/reprose.md): 337
- [`kaizen_components/reprose_engine/conformance`](conformance.md): 28
- [`kaizen_components/reprose_engine/controllers`](controllers.md): 18
- [`kaizen_components/reprose_engine/coordination`](coordination.md): 18
- [`kaizen_components/reprose_engine/monitor`](monitor.md): 17
- [`tests/records`](../../tests/records.md): 15
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 9
- [`kaizen_components/manage`](../manage.md): 8
- [`kaizen_components/reprose_engine/analysis`](analysis.md): 4
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 1
- [`kaizen_components/reprose_engine/classification`](classification.md): 1
