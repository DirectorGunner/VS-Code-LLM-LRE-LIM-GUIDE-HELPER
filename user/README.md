# user/ — durable, user-facing artifacts (gitignored, local-only)

This folder is the home for durable, user-facing artifacts. It is gitignored (local-only) but **organized**: the folder structure and the per-folder `.gitignore` files are tracked so the layout travels with the repo, while the contents stay on your machine.

Save durable user-facing artifacts here, **never** in `AI/work/`, which is reserved for allocated task work, test runs, aggregate audit output, and the ignored build ledger.

## Layout

- **`user/files/`** — durable user-provided or user-facing files that do not belong in generated output or task scratch.
- **`user/plans/`** — implementation plans and specs you want to keep (e.g. the plan behind a multi-step build).

Each present subfolder carries its own `.gitignore` (ignore contents, keep the folder + its `.gitignore`). Retired prompt-builder output directories are not part of the current layout. The full operating model is in [`SETUP.md`](../setup/SETUP.md).
