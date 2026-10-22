# kaizen.py manage harness status

[Area index and available verbs](CLI_MANAGE_harness.md).

Reports doctrine drift, the defining documents whose bytes no longer match the served doctrine, the language pack files whose texts fall back to English or to their canonical names and the keys no pack file declares, and the waiting work as counts of ready goals, programs and plans, active lessons and open blockers, in one read that writes no record; a section flag lists that section's records. Use at session start and whenever deciding what to work on next.

Usage: `kaizen.py manage harness status [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--goals` | flag | expand goals_ready to the ready goals as id and title |
| `--programs` | flag | expand programs_ready to the ready programs as id and title |
| `--programs_progressing` | flag | expand programs_progressing to the programs with work in flight as id and title |
| `--plans` | flag | expand plans_ready to the ready plans as id and title |
| `--plans_progressing` | flag | expand plans_progressing to the plans with work in flight as id and title |
| `--learning` | flag | expand learning_issues to the active LEARNING records as id and title |
| `--learned` | flag | expand learned_issues to the active LEARNED records as id and title |
| `--gotcha` | flag | expand gotcha_issues to the active GOTCHA records as id and title |
| `--blockers` | flag | expand open_blockers to the open blockers as id and title |
| `--allocations` | flag | expand work_allocations_unbound to the initialized work folders no plan holds as id and work path |

Example: `kaizen.py manage harness status --output_json`
