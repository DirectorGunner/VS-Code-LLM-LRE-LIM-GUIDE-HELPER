# kaizen.py verify

Verify family decides whether the result works. Go or no-go result, proof, structured findings.

| Area | Use for | Open |
| --- | --- | --- |
| `annotation` | record an observation outside the current verification work for later review | [CLI_VERIFY_annotation.md](annotation/CLI_VERIFY_annotation.md) |
| `audit` | check code bounds, prose, and PII | [CLI_VERIFY_audit.md](audit/CLI_VERIFY_audit.md) |
| `configuration` | check the recorded configuration against configuration.toml | [CLI_VERIFY_configuration.md](configuration/CLI_VERIFY_configuration.md) |
| `database` | check control-database integrity | [CLI_VERIFY_database.md](database/CLI_VERIFY_database.md) |
| `delegation` | check a result against its assignment and review evidence | [CLI_VERIFY_delegation.md](delegation/CLI_VERIFY_delegation.md) |
| `learned` | record LEARNED lessons and trace their chains | [CLI_VERIFY_learned.md](learned/CLI_VERIFY_learned.md) |
| `research` | Record evidence owned by an exact research-plan revision. Non-research revisions are refused; retrieve receipts through manage evidence. | [CLI_VERIFY_research.md](research/CLI_VERIFY_research.md) |
| `skill` | check skills against the registered store | [CLI_VERIFY_skill.md](skill/CLI_VERIFY_skill.md) |
| `source` | check a staged source candidate | [CLI_VERIFY_source.md](source/CLI_VERIFY_source.md) |
| `test` | run a registered test target | [CLI_VERIFY_test.md](test/CLI_VERIFY_test.md) |

## `annotation`

- [`search`](annotation/CLI_VERIFY_annotation_search.md)
- [`return`](annotation/CLI_VERIFY_annotation_return.md)
- [`add`](annotation/CLI_VERIFY_annotation_add.md)
- [`revise`](annotation/CLI_VERIFY_annotation_revise.md)

## `audit`

- [`search`](audit/CLI_VERIFY_audit_search.md)
- [`return`](audit/CLI_VERIFY_audit_return.md)
- [`lint`](audit/CLI_VERIFY_audit_lint.md)
- [`contract_lint`](audit/CLI_VERIFY_audit_contract_lint.md)
- [`pii_scan`](audit/CLI_VERIFY_audit_pii_scan.md)

## `configuration`

- [`check`](configuration/CLI_VERIFY_configuration_check.md)

## `database`

- [`check`](database/CLI_VERIFY_database_check.md)

## `delegation`

- [`check`](delegation/CLI_VERIFY_delegation_check.md)
- [`record`](delegation/CLI_VERIFY_delegation_record.md)

## `learned`

- [`search`](learned/CLI_VERIFY_learned_search.md)
- [`return`](learned/CLI_VERIFY_learned_return.md)
- [`create`](learned/CLI_VERIFY_learned_create.md)
- [`trace`](learned/CLI_VERIFY_learned_trace.md)

## `research`

- [`record`](research/CLI_VERIFY_research_record.md)

## `skill`

- [`check`](skill/CLI_VERIFY_skill_check.md)

## `source`

- [`check`](source/CLI_VERIFY_source_check.md)
- [`record`](source/CLI_VERIFY_source_record.md)

## `test`

- [`search`](test/CLI_VERIFY_test_search.md)
- [`return`](test/CLI_VERIFY_test_return.md)
- [`run`](test/CLI_VERIFY_test_run.md)
