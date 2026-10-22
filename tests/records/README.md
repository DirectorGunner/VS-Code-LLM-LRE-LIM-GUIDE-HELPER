# Records boundary regressions

Focused permanent fixtures cover explicit work targets, receipt replay, atomic completion, explicit approval decisions, read isolation, and recoverable intake.

Control-record tests use in-memory `test_` tables. Intake interruption tests use disposable, test-prefixed databases and files beneath a timestamped `work/` allocation; no live database, provider configuration, authentication home, or campaign is modified.

Run these modules through `tests/run_tests.py`, which puts this directory on the child's path so `records_fixture` imports, as the `core` lane or as one selector such as `tests.records.test_answers`. Intake and document-stamp fixtures use disposable files under `work/`; all control-record data stays in memory.
