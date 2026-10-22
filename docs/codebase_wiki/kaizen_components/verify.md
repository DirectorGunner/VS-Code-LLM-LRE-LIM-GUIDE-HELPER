# `kaizen_components/verify`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

No package docstring says what this folder is for.

## Folders

- [`kaizen_components/verify/code_audit`](verify/code_audit.md): Deterministic authored-code audit services.
- [`kaizen_components/verify/languages`](verify/languages.md)

## Files

- `__init__.py`
- `code_line_audit.py`: Single import surface for the code audit command and its metric primitives.
- `code_line_audit_paths.py`: Portable path enforcement for newly inventoried code audit locations.
- `code_line_audit_scan.py`: Authored-code discovery and deterministic physical-line metrics.
- `code_line_audit_schema.py`: Additive schema-v1 declarations for the code inventory and audit snapshots.
- `code_line_audit_store.py`: Transactional code audit normalized inventory and change-only history reconciliation.
- `contract_lint.py`: Contract lint: deterministic density check for agent-authored contracts.
- `delegation_check.py`: Read one delegation result and adjudicate its newest exactly bound review without effects.
- `delegation_check_text.py`: Replaceable remedies for delegation review admission and advisory checks.
- `delegation_records.py`: Verify delegation records.
- `finding_reports.py`: Bound what a check answer carries, and put the rest in a file under the work tree.
- `inputs.py`: Verify family CLI input contracts.
- `learned_records.py`: Verify learned records.
- `pii_scan.py`: Advisory PII scan that AUGMENTS the deterministic regex redaction gate.
- `research_records.py`: Verify research records.
- `service.py`: Verify sources, delegated work, research evidence, lessons, and established checks.
- `source_checks.py`: Verify source checks.
- `source_records.py`: Verify source records.
- `surface.py`: Verify family: nouns, verbs, admitted arguments, and leaf metadata.
- `test_registry.py`: Declaration-derived test registry projection.

## Command areas whose handler reaches this folder

- [`kaizen.py adapt source`](../../CLI/ADAPT/source/CLI_ADAPT_source.md)
- [`kaizen.py verify annotation`](../../CLI/VERIFY/annotation/CLI_VERIFY_annotation.md)
- [`kaizen.py verify audit`](../../CLI/VERIFY/audit/CLI_VERIFY_audit.md)
- [`kaizen.py verify configuration`](../../CLI/VERIFY/configuration/CLI_VERIFY_configuration.md)
- [`kaizen.py verify database`](../../CLI/VERIFY/database/CLI_VERIFY_database.md)
- [`kaizen.py verify delegation`](../../CLI/VERIFY/delegation/CLI_VERIFY_delegation.md)
- [`kaizen.py verify learned`](../../CLI/VERIFY/learned/CLI_VERIFY_learned.md)
- [`kaizen.py verify research`](../../CLI/VERIFY/research/CLI_VERIFY_research.md)
- [`kaizen.py verify skill`](../../CLI/VERIFY/skill/CLI_VERIFY_skill.md)
- [`kaizen.py verify source`](../../CLI/VERIFY/source/CLI_VERIFY_source.md)
- [`kaizen.py verify test`](../../CLI/VERIFY/test/CLI_VERIFY_test.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 218
- [`kaizen_components/database_lifecycle`](database_lifecycle.md): 27
- [`kaizen_components/savmi`](savmi.md): 25
- [`kaizen_components/savmi/catalogue`](savmi/catalogue.md): 3
- [`kaizen_components/backends`](backends.md): 2
- [`kaizen_components/code_vectors`](code_vectors.md): 2
- [`kaizen_components/orchestration`](orchestration.md): 1
- [`kaizen_components/schemas`](schemas.md): 1
- [`kaizen_components/skill_context_management`](skill_context_management.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 93
- [`tests`](../tests.md): 23
- [`kaizen_components`](../kaizen_components.md): 9
