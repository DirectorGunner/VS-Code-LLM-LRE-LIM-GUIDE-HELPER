# kaizen.py verify delegation

Check whether a delegation result has intact sources, matching evidence, completed checks, and recorded parent review. The verdict is advisory; task completion remains separate.

Open a verb page for its complete command reference.

| Verb | Purpose | Open |
| --- | --- | --- |
| `check` | Checks one delegation result packet: whether its sources are intact, its evidence hashes match, its required checks passed and a parent review is recorded, answering passed, failed or needs_review. The verdict is advisory, and the check runs no tests. Use after a worker's result is accepted and reviewed, before completing the delegated tasks. | [CLI_VERIFY_delegation_check.md](CLI_VERIFY_delegation_check.md) |
| `record` | Records the parent's review of a delegated result, bound to the exact request, result and checked files, with its conclusion, findings and remedies; the command does not execute the named checks. Use after running a delegation's required checks and saving their evidence files, so that `verify delegation check` can pass the result. | [CLI_VERIFY_delegation_record.md](CLI_VERIFY_delegation_record.md) |
