# `kaizen_components/reprose_engine/analysis`

[Up: `kaizen_components/reprose_engine`](../reprose_engine.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Evidence tooling: retained rejections, verifier replay, and campaign controller reports.

## Files

- `__init__.py`: Evidence tooling: retained rejections, verifier replay, and campaign controller reports.
- `accepted_evidence.py`: Read accepted patch evidence from finished task rows, or recover it from the rendered bytes, without weakening verifier authority.
- `controller_report.py`: Report what a campaign's controllers did, from the rows they wrote to the campaign database as work landed.
- `finding_comparison.py`: Compare structured verifier findings without confusing coordinates with meaning.
- `historical_reconstruction.py`: Recover retained rejected candidates from exact packet-bound source coordinates.
- `rejection_reader.py`: Read retained rejections through a held, bounded directory chain.
- `rejection_render.py`: Render bounded, control-safe rejection replay diagnostics.
- `rejection_replay.py`: Re-verify retained rejections and accepted completions against the running verifier.
- `rejection_replay_records.py`: Replay of retained rejection records: the retained evidence error, prelint and verifier findings of one record, the record digest, the rejected population replay, and the attempt helpers of accepted completions.
- `rejection_retention.py`: Keep every rejected candidate beside the findings that rejected it.
- `rejection_summary.py`: Aggregate rejection replay rows without changing their occurrence semantics.
- `rejection_text.py`: Replaceable wording for rejected-replay coverage and retained-evidence refusals.

## Calls into other folders, as caller and callee pairs

- [`kaizen_components/reprose_engine/campaign`](campaign.md): 43
- [`kaizen_components`](../../kaizen_components.md): 20
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 14
- [`kaizen_components/reprose_engine/database`](database.md): 4
- [`kaizen_components/reprose_engine/markdown`](markdown.md): 4
- [`kaizen_components/reprose_engine/verification`](verification.md): 4
- [`kaizen_components/reprose_engine/monitor`](monitor.md): 3

## Calls from other folders, as caller and callee pairs

- [`tests/reprose`](../../tests/reprose.md): 41
- [`kaizen_components/reprose_engine/coordination`](coordination.md): 4
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 1
- [`kaizen_components/reprose_engine/runners`](runners.md): 1
