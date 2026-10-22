# `kaizen_components/reprose_engine/classification`

[Up: `kaizen_components/reprose_engine`](../reprose_engine.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Source-bound content templates and deterministic ownership evidence.

## Files

- `__init__.py`: Source-bound content templates and deterministic ownership evidence.
- `activation.py`: Activate one reviewed comparison while retaining snapshots and completion authority.
- `activation_guards.py`: Hold content activation against the live controllers of the campaign shard whose configuration it replaces.
- `authoring_definitions.py`: Validate data-only authoring policies and literal request substitutions.
- `authoring_units.py`: Interpret template eligibility over source-owned logical units and ordered parts.
- `bounded_regex.py`: Regular expressions with an input ceiling and an enforceable execution timeout.
- `catalog.py`: Discover, validate, freeze, and identify source-controlled content definitions.
- `comparison.py`: Compare complete source ownership without changing campaign or provider state.
- `comparison_worker.py`: Isolated deterministic parsing workers for complete campaign comparisons.
- `evidence.py`: Apply source-view rules and explain the resulting complete ownership partition.
- `fixtures.py`: Run template examples against their rule contribution and report exact mismatches.
- `matchers.py`: Bounded matching primitives for declarative source-range ownership.
- `ownership.py`: Apply active definitions to source views and retain rule-level explanations.
- `prose_boundaries.py`: Keep literal data from joining independent narrative units during verification.
- `schema.py`: Validate the documented JSON-schema subset without executing template content.
- `snapshots.py`: Retain and authenticate the exact catalog used by a campaign revision.
- `source_views.py`: Map container-stripped source views back to authoritative character offsets.

## Command areas whose handler reaches this folder

- [`kaizen.py manage engines`](../../../CLI/MANAGE/engines/CLI_MANAGE_engines.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../../kaizen_components.md): 53
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 17
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 9
- [`kaizen_components/reprose_engine/markdown`](markdown.md): 6
- [`kaizen_components/reprose_engine/verification`](verification.md): 4
- [`kaizen_components/reprose_engine/controllers`](controllers.md): 1
- [`kaizen_components/reprose_engine/database`](database.md): 1
- [`kaizen_components/reprose_engine/monitor`](monitor.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/reprose`](../../tests/reprose.md): 82
- [`kaizen_components/reprose_engine/markdown`](markdown.md): 32
- [`tests/records`](../../tests/records.md): 20
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 18
- [`kaizen_components/reprose_engine/verification`](verification.md): 15
- [`kaizen_components/manage`](../manage.md): 8
- [`kaizen_components/reprose_engine/runners`](runners.md): 5
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 4
- [`kaizen_components/reprose_engine/conformance`](conformance.md): 4
