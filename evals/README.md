# Agent Kaizen Evals

This folder is the portable fixture surface for project-level evals and DB-backed learning command stubs.

Kaizen DB records own eval metadata and run history. Files here should be portable inputs, schemas, or fixtures that a verifier can execute or inspect.

Use:

```powershell
python kaizen.py Q3 --help
python kaizen.py Q4 --help
python kaizen.py G2 --help
python kaizen.py L4 --help
```

Initial eval categories:

- trigger
- behavior
- verification/proof
- learning-regression

Learning command stubs:

- `GOTCHA.md`
- `LEARNING.md`
- `LEARNED.md`

The full operating model is in [`../Kaizen_System.md`](../Kaizen_System.md).
