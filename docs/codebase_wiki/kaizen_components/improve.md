# `kaizen_components/improve`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

No package docstring says what this folder is for.

## Folders

- [`kaizen_components/improve/languages`](improve/languages.md)

## Files

- `__init__.py`
- `blocker_evaluations.py`: Improve blocker evaluations.
- `inputs.py`: Improve family CLI input contracts.
- `lab.py`: The Kaizen Improvement Lab.
- `lab_cases.py`: Cases owned by the improvement lab and consumed by its advisory judge.
- `retrospective_records.py`: Retrospectives: the speculative process record.
- `service.py`: IMPROVE family services: retrospection and next-cycle proposals.
- `surface.py`: Improve family: nouns, verbs, admitted arguments, and leaf metadata.

## Command areas whose handler reaches this folder

- [`kaizen.py improve annotation`](../../CLI/IMPROVE/annotation/CLI_IMPROVE_annotation.md)
- [`kaizen.py improve blocker_eval`](../../CLI/IMPROVE/blocker_eval/CLI_IMPROVE_blocker_eval.md)
- [`kaizen.py improve lab`](../../CLI/IMPROVE/lab/CLI_IMPROVE_lab.md)
- [`kaizen.py improve lab_case`](../../CLI/IMPROVE/lab_case/CLI_IMPROVE_lab_case.md)
- [`kaizen.py improve retrospective`](../../CLI/IMPROVE/retrospective/CLI_IMPROVE_retrospective.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 82
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 26
- [`kaizen_components/savmi`](savmi.md): 20
- [`kaizen_components/savmi/catalogue`](savmi/catalogue.md): 8
- [`kaizen_components/backends`](backends.md): 1
- [`kaizen_components/schemas`](schemas.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 23
