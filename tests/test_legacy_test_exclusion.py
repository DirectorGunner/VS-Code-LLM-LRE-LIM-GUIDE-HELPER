"""Full-surface legacy ``is_test`` exclusion inventory and regression guards."""

from __future__ import annotations

import ast
import hashlib
import re
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from kaizen_components.agent_run_state.reduction import _events_for_run
from kaizen_components.code_vectors.shard_schema import EVIDENCE_DDL, VECTOR_LEGACY_TEST_MARKED_TABLES
from kaizen_components.db_schema import DDL, REFERENCES
from kaizen_components.db_schema_additive import (
    LEGACY_TEST_DESCENDANT_OWNERS,
    LEGACY_TEST_MARKED_TABLES,
    TEST_ROOT_TABLES,
)
from kaizen_components.denials import KaizenDenied
from kaizen_components.evidence_store import inspect as evidence_inspect
from kaizen_components.reports import REPORT_MAP
from kaizen_components.skill_context_management.planning import _read_current_rows
from kaizen_components.task_records import LIFECYCLE_TABLES


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = REPOSITORY_ROOT / "kaizen_components"
DIRECT_MARKED_TABLES = frozenset((*LEGACY_TEST_MARKED_TABLES, *VECTOR_LEGACY_TEST_MARKED_TABLES))
DESCENDANT_TABLES = frozenset(LEGACY_TEST_DESCENDANT_OWNERS)
ALL_LEGACY_TABLES = DIRECT_MARKED_TABLES | DESCENDANT_TABLES
_SQL_START_RE = re.compile(r"^(?:SELECT|WITH|UPDATE|DELETE\s+FROM)\b", re.IGNORECASE)
_DYNAMIC_RELATION_RE = re.compile(
    r"\b(?:FROM|JOIN|UPDATE|DELETE\s+FROM)\s+\{[a-z_][a-z0-9_]*\}",
    re.IGNORECASE,
)
_SQL_RESERVED = frozenset(
    {
        "and", "cross", "full", "group", "inner", "join", "left", "limit", "on", "order",
        "outer", "returning", "right", "set", "union", "where",
    }
)

# Exceptions are exact statement identities, not file- or function-wide bypasses. Every exception
# must still be encountered, and any SQL edit invalidates its digest until the purpose is reviewed.
_STATIC_EXCEPTIONS: dict[tuple[str, str, str], str] = {
    (
        "kaizen_components/database_lifecycle/backup_snapshot.py",
        "read_only_table_counts",
        "d99c2aa36b6a2b5519c5c165730b496a320ed2dfa654f19a636d727656a1408b",
    ): "backup verification counts every retained row, including legacy rows",
    (
        "kaizen_components/database_lifecycle/queries_and_integrity.py",
        "table_count",
        "9d6e45ffd0e9cf1223c5be7cb2b4dc39d6dfe45e4bc072d61ccede557468e69c",
    ): "schema integrity reports physical row counts rather than product-visible counts",
    (
        "kaizen_components/database_lifecycle/schema_lifecycle.py",
        "_migrate_provider_io_entries",
        "2fd73e998ccd9f3c53591ed2ec577fee4851d00339e4257054a7d0fc05b500b5",
    ): "warm schema migration reads its private legacy table before replacement",
    (
        "kaizen_components/database_lifecycle/schema_lifecycle.py",
        "_migrate_provider_io_entries",
        "3dcae08d4d78a8f118ef5fdf341880d697478dc4ad5acf0c9926afa0eb750208",
    ): "warm schema migration verifies every provider-I/O row copied before dropping its legacy table",
}


def _normalize_sql(value: str) -> str:
    return " ".join(value.split())


def _render_string(node: ast.AST, globals_: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return globals_.get(node.id, "{" + node.id + "}")
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            elif isinstance(value, ast.FormattedValue):
                rendered = _render_string(value.value, globals_)
                parts.append(rendered if rendered is not None else "{dynamic}")
        return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _render_string(node.left, globals_)
        right = _render_string(node.right, globals_)
        if left is not None and right is not None:
            return left + right
    return None


def _module_globals(tree: ast.Module) -> dict[str, str]:
    values: dict[str, str] = {}
    for _ in range(4):
        changed = False
        for statement in tree.body:
            target: ast.AST | None = None
            value: ast.AST | None = None
            if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
                target, value = statement.targets[0], statement.value
            elif isinstance(statement, ast.AnnAssign):
                target, value = statement.target, statement.value
            if isinstance(target, ast.Name) and value is not None:
                rendered = _render_string(value, values)
                if rendered is not None and values.get(target.id) != rendered:
                    values[target.id] = rendered
                    changed = True
        if not changed:
            break
    return values


def _docstring_nodes(tree: ast.Module) -> set[int]:
    result: set[int] = set()
    for owner in ast.walk(tree):
        if not isinstance(owner, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if owner.body and isinstance(owner.body[0], ast.Expr):
            value = owner.body[0].value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                result.add(id(value))
    return result


def _function_name(node: ast.AST, parents: dict[int, ast.AST]) -> str:
    current = node
    while id(current) in parents:
        current = parents[id(current)]
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return current.name
    return "<module>"


def _string_roots(tree: ast.Module, parents: dict[int, ast.AST]) -> list[ast.AST]:
    roots: list[ast.AST] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if isinstance(parents.get(id(node)), (ast.JoinedStr, ast.BinOp)):
                continue
            roots.append(node)
        elif isinstance(node, ast.JoinedStr):
            if isinstance(parents.get(id(node)), ast.BinOp):
                continue
            roots.append(node)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            if isinstance(parents.get(id(node)), ast.BinOp):
                continue
            roots.append(node)
    return roots


def _aliases(sql: str, table: str) -> set[str]:
    pattern = re.compile(
        rf"\b(?:FROM|JOIN|UPDATE|DELETE\s+FROM)\s+[\"`]?{re.escape(table)}[\"`]?"
        r"(?:\s+(?:AS\s+)?([A-Za-z_][A-Za-z0-9_]*))?",
        re.IGNORECASE,
    )
    aliases: set[str] = set()
    for match in pattern.finditer(sql):
        alias = (match.group(1) or table).lower()
        aliases.add(table if alias in _SQL_RESERVED else alias)
    return aliases


def _has_normal_filter(sql: str, table: str, aliases: set[str], *, unqualified: bool) -> bool:
    for alias in aliases:
        if re.search(rf"\b{re.escape(alias)}\s*\.\s*is_test\s*=\s*0\b", sql, re.IGNORECASE):
            return True
    if unqualified and re.search(r"(?<!\.)\bis_test\s*=\s*0\b", sql, re.IGNORECASE):
        return True
    return False


def _statement_violations(sql: str) -> list[str]:
    touched = {table: _aliases(sql, table) for table in ALL_LEGACY_TABLES}
    touched = {table: aliases for table, aliases in touched.items() if aliases}
    violations: list[str] = []
    marked_touched = {table for table in touched if table in DIRECT_MARKED_TABLES}
    for table in sorted(marked_touched):
        if not _has_normal_filter(sql, table, touched[table], unqualified=table in touched[table]):
            violations.append(f"{table}: missing direct normal-row predicate")
    for child in sorted(table for table in touched if table in DESCENDANT_TABLES):
        owner_found = False
        for owner in LEGACY_TEST_DESCENDANT_OWNERS[child]:
            owner_aliases = touched.get(owner, set())
            if owner_aliases and _has_normal_filter(
                sql,
                owner,
                owner_aliases,
                unqualified=owner in owner_aliases,
            ):
                owner_found = True
                break
        if not owner_found:
            violations.append(f"{child}: missing normal owning-root predicate")
    if touched and _DYNAMIC_RELATION_RE.search(sql):
        violations.append("dynamic relation in a legacy-surface statement")
    return violations


def _dynamic_legacy_variants(relative: str, sql: str) -> list[tuple[str, str]]:
    """Expand the two closed product-table routers so their generated SQL is audited exactly."""

    if relative == "kaizen_components/task_records.py":
        if "{rev_table}" in sql or "{rev_fk}" in sql:
            return [
                (
                    kind,
                    sql.replace("{table}", table)
                    .replace("{rev_table}", revision)
                    .replace("{rev_fk}", revision_key),
                )
                for kind, (table, revision, revision_key, _prefix) in LIFECYCLE_TABLES.items()
            ]
        tables = {values[0] for values in LIFECYCLE_TABLES.values()} | {"source_locks"}
        return [(table, sql.replace("{table}", table)) for table in sorted(tables)]
    if relative == "kaizen_components/reports.py":
        tables = {table for _report_type, table in REPORT_MAP.values()}
        return [(table, sql.replace("{table}", table)) for table in sorted(tables)]
    return []


class LegacyTestExclusionTests(unittest.TestCase):
    def test_retained_tables_have_only_schema_and_typed_store_sql_authority(self) -> None:
        allowed = {
            "kaizen_components/db_schema_test_data.py",
            "kaizen_components/retained_test_rows.py",
            "kaizen_components/test_data_store.py",
        }
        relation = re.compile(
            r"\b(?:FROM|INTO|UPDATE|DELETE\s+FROM)\s+[\"']?(?:tests|temp)[\"']?(?:\s|\(|$)",
            re.IGNORECASE,
        )
        findings: list[str] = []
        for path in sorted(SOURCE_ROOT.rglob("*.py")):
            relative = path.relative_to(REPOSITORY_ROOT).as_posix()
            if relative in allowed:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
            parents = {id(child): parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
            docstrings = _docstring_nodes(tree)
            globals_ = _module_globals(tree)
            for node in _string_roots(tree, parents):
                if id(node) in docstrings:
                    continue
                value = _render_string(node, globals_)
                if value is not None and relation.search(_normalize_sql(value)):
                    findings.append(f"{relative}:{getattr(node, 'lineno', 0)}")
        self.assertEqual(findings, [])

    def test_inventory_covers_every_declared_legacy_descendant(self) -> None:
        def marked_create_tables(statements: list[str]) -> set[str]:
            tables: set[str] = set()
            for statement in statements:
                normalized = _normalize_sql(statement)
                match = re.match(
                    r'CREATE TABLE IF NOT EXISTS ["`]?([A-Za-z_][A-Za-z0-9_]*)["`]?',
                    normalized,
                    re.IGNORECASE,
                )
                if match and re.search(r"\bis_test\b", normalized, re.IGNORECASE):
                    tables.add(match.group(1))
            return tables

        expected_control_marked = set(TEST_ROOT_TABLES) | marked_create_tables(DDL)
        self.assertEqual(set(LEGACY_TEST_MARKED_TABLES), expected_control_marked)
        self.assertEqual(set(VECTOR_LEGACY_TEST_MARKED_TABLES), marked_create_tables(EVIDENCE_DDL))
        marked = set(LEGACY_TEST_MARKED_TABLES)
        reachable = set(marked)
        changed = True
        while changed:
            changed = False
            for child, _column, parent, _parent_column in REFERENCES:
                if parent in reachable and child not in reachable:
                    reachable.add(child)
                    changed = True
        expected_descendants = reachable - marked
        self.assertEqual(set(LEGACY_TEST_DESCENDANT_OWNERS), expected_descendants)
        for child, owners in LEGACY_TEST_DESCENDANT_OWNERS.items():
            self.assertTrue(owners, child)
            self.assertTrue(set(owners) <= marked, child)

    def test_every_product_select_update_delete_has_legacy_exclusion(self) -> None:
        findings: list[str] = []
        encountered_exceptions: set[tuple[str, str, str]] = set()
        for path in sorted(SOURCE_ROOT.rglob("*.py")):
            relative = path.relative_to(REPOSITORY_ROOT).as_posix()
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=relative)
            parents = {id(child): parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
            globals_ = _module_globals(tree)
            docstrings = _docstring_nodes(tree)
            seen: set[tuple[int, str]] = set()
            for node in _string_roots(tree, parents):
                if id(node) in docstrings:
                    continue
                rendered = _render_string(node, globals_)
                if rendered is None:
                    continue
                sql = _normalize_sql(rendered)
                if not _SQL_START_RE.match(sql):
                    continue
                identity = (getattr(node, "lineno", 0), sql)
                if identity in seen:
                    continue
                seen.add(identity)
                function = _function_name(node, parents)
                variants = _dynamic_legacy_variants(relative, sql)
                if variants:
                    for label, variant in variants:
                        violations = _statement_violations(variant)
                        if violations:
                            findings.append(
                                f"{relative}:{getattr(node, 'lineno', 0)}:{function}:{label}\n"
                                f"  {'; '.join(violations)}\n  {variant}"
                            )
                    continue
                violations = _statement_violations(sql)
                if (
                    not violations
                    and _DYNAMIC_RELATION_RE.search(sql)
                    and relative.startswith("kaizen_components/database_lifecycle/")
                ):
                    violations = ["dynamic schema/migration/integrity relation requires exact exception"]
                if not violations:
                    continue
                digest = hashlib.sha256(sql.encode("utf-8")).hexdigest()
                key = (relative, function, digest)
                if key in _STATIC_EXCEPTIONS:
                    encountered_exceptions.add(key)
                    continue
                findings.append(
                    f"{relative}:{getattr(node, 'lineno', 0)}:{function}:{digest}\n"
                    f"  {'; '.join(violations)}\n  {sql}"
                )
        stale = set(_STATIC_EXCEPTIONS) - encountered_exceptions
        if stale:
            findings.append("stale static exceptions: " + repr(sorted(stale)))
        self.assertFalse(findings, "\n\n" + "\n\n".join(findings))

    def test_session_prune_dynamic_reads_and_deletes_are_normal_only(self) -> None:
        path = SOURCE_ROOT / "orchestration" / "supervision" / "session_commands.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=path.as_posix())
        globals_ = _module_globals(tree)
        steps: list[tuple[str, str]] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
                continue
            if node.target.id != "delete_steps" or not isinstance(node.value, ast.Tuple):
                continue
            for item in node.value.elts:
                if not isinstance(item, ast.Tuple) or len(item.elts) != 3:
                    continue
                table = _render_string(item.elts[0], globals_)
                predicate = _render_string(item.elts[1], globals_)
                if table is not None and predicate is not None:
                    steps.append((table, predicate))
        expected = {
            "agent_events", "agent_runs", "agent_sessions", "approval_requests", "eval_scores",
            "goals", "model_io_entries", "provider_io_entries", "session_request_receipts",
            "trace_events", "user_instructions",
        }
        self.assertEqual({table for table, _predicate in steps}, expected)
        findings = {
            table: _statement_violations(f"SELECT COUNT(*) FROM {table} WHERE {predicate}")
            for table, predicate in steps
        }
        self.assertFalse(
            {table: violations for table, violations in findings.items() if violations},
            findings,
        )

    def test_representative_legacy_descendants_are_invisible_dynamically(self) -> None:
        evidence = sqlite3.connect(":memory:")
        evidence.executescript(
            "CREATE TABLE evidence_documents(id TEXT PRIMARY KEY,is_test INTEGER NOT NULL);"
            "CREATE TABLE evidence_blocks(id TEXT PRIMARY KEY,document_id TEXT,body TEXT);"
            "CREATE TABLE evidence_chunks(id TEXT PRIMARY KEY,document_id TEXT,text TEXT);"
            "INSERT INTO evidence_documents VALUES('legacy-document',1);"
            "INSERT INTO evidence_blocks VALUES('legacy-block','legacy-document','secret');"
            "INSERT INTO evidence_chunks VALUES('legacy-chunk','legacy-document','secret');"
        )
        try:
            with (
                mock.patch.object(
                    evidence_inspect,
                    "fetch_one",
                    side_effect=lambda sql, params=(): evidence.execute(sql, params).fetchone(),
                ),
                mock.patch.object(
                    evidence_inspect,
                    "fetch_all",
                    side_effect=lambda sql, params=(): evidence.execute(sql, params).fetchall(),
                ),
            ):
                for kind, record_id in (("block", "legacy-block"), ("chunk", "legacy-chunk")):
                    with self.subTest(kind=kind), self.assertRaises(KaizenDenied):
                        evidence_inspect.inspect_evidence(SimpleNamespace(id=record_id, kind=kind))
        finally:
            evidence.close()

        events = sqlite3.connect(":memory:")
        events.executescript(
            "CREATE TABLE agent_runs(id TEXT PRIMARY KEY,is_test INTEGER NOT NULL);"
            "CREATE TABLE agent_events("
            "id TEXT,created_at TEXT,agent_run_id TEXT,sequence_no INTEGER,event_kind TEXT,"
            "marker TEXT,correlation_id TEXT,code TEXT);"
            "INSERT INTO agent_runs VALUES('legacy-run',1);"
            "INSERT INTO agent_events VALUES('legacy-event','now','legacy-run',1,'tool','point',NULL,NULL);"
        )
        try:
            self.assertEqual(_events_for_run(events, "legacy-run"), [])
        finally:
            events.close()

        skills = sqlite3.connect(":memory:")
        skills.executescript(
            "CREATE TABLE skill_context_syncs("
            "id TEXT,created_at TEXT,completed_at TEXT,status TEXT,plan_hash TEXT,inventory_hash TEXT,"
            "skill_count INTEGER,surface_count INTEGER,hosts_json TEXT,content_hash TEXT,"
            "is_current INTEGER,is_test INTEGER);"
            "CREATE TABLE skill_contexts("
            "id TEXT,sync_id TEXT,skill_name TEXT,description TEXT,covers_json TEXT,skill_md_relpath TEXT,"
            "skill_sha256 TEXT,package_sha256 TEXT,validation_status TEXT,validation_errors_json TEXT,"
            "publication_status TEXT,publication_reason TEXT,content_hash TEXT);"
            "CREATE TABLE skill_context_surfaces("
            "context_id TEXT,host TEXT,surface_relpath TEXT,path_kind TEXT,validation_status TEXT,"
            "policy_state TEXT,content_hash TEXT);"
            "INSERT INTO skill_context_syncs VALUES("
            "'legacy-sync','now','now','applied','p','i',1,1,'[]','h',1,1);"
            "INSERT INTO skill_contexts VALUES("
            "'legacy-context','legacy-sync','secret','secret','[]','secret','s','p','valid','[]',"
            "'published',NULL,'h');"
            "INSERT INTO skill_context_surfaces VALUES("
            "'legacy-context','codex','secret','file','valid','on','h');"
        )
        try:
            self.assertEqual(_read_current_rows(skills), (None, [], []))
        finally:
            skills.close()


if __name__ == "__main__":
    unittest.main()
