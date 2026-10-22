"""The rendered schema document, docs/DB_SCHEMA_KAIZEN.md, from the control-database declarations.

Every table comes from the DDL the engine runs and every referential pair from the declared reference
list, so the document cannot describe a table the engine does not create. It is projected from the
declarations, never from a live database: a schema read out of one machine's database would document
that machine rather than the engine. `render` is pure. `report` compares the rendering with the file on
disk, the read behind `manage database schema --check`. `write` is the effect behind `manage database schema --regenerate`. A
hand edit of the document is drift, never content. In a project's data root, `write` also copies Kaizen's
docs/DB_SCHEMA_VECTOR.md byte for byte and `report` counts a missing or different copy as drift."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from kaizen_components import db_schema

DOCUMENT = "docs/DB_SCHEMA_KAIZEN.md"
VECTOR_DOCUMENT = "docs/DB_SCHEMA_VECTOR.md"

_TABLE = re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"']?(?P<name>\w+)[\"']?\s*\(", re.I)
_TRIGGER = re.compile(
    r"CREATE\s+TRIGGER\s+(?:IF\s+NOT\s+EXISTS\s+)?(?P<name>\w+)\s+(?P<when>.*?)\s+ON\s+(?P<table>\w+)",
    re.S | re.I,
)
_CONSTRAINT_HEADS = frozenset({"PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT"})


def _without_comments(statement: str) -> str:
    """The statement with every `--` comment outside a string literal removed."""

    kept: list[str] = []
    for line in statement.splitlines():
        quoted = False
        for index, character in enumerate(line):
            if character == "'":
                quoted = not quoted
            elif not quoted and line.startswith("--", index):
                line = line[:index]
                break
        kept.append(line)
    return "\n".join(kept)


def _entries(body: str) -> list[str]:
    """The top-level comma-separated entries of a CREATE body; a CHECK expression keeps its commas."""

    entries: list[str] = []
    current: list[str] = []
    depth = 0
    for character in body:
        depth += (character == "(") - (character == ")")
        if character == "," and depth == 0:
            entries.append("".join(current).strip())
            current = []
            continue
        current.append(character)
    entries.append("".join(current).strip())
    return [entry for entry in entries if entry]


def _table(flat: str) -> tuple[str, str, list[str]] | None:
    """A flattened CREATE TABLE statement's name, body, and table options, or None for any other statement.

    The body ends at the parenthesis matching the opening one, counted rather than matched by pattern,
    because a CHECK expression closes with its own parenthesis and a table option can follow the body."""

    match = _TABLE.match(flat)
    if not match:
        return None
    depth, index = 1, match.end()
    while index < len(flat) and depth:
        depth += (flat[index] == "(") - (flat[index] == ")")
        index += 1
    if depth:
        raise ValueError(f"unbalanced parentheses in the {match.group('name')} statement")
    options = [option.strip() for option in flat[index:].strip().rstrip(";").split(",")]
    return match.group("name"), flat[match.end():index - 1], [option for option in options if option]


def _tables(statements: list[str]) -> dict[str, dict[str, list]]:
    """Each created table's columns, table constraints and options, and triggers, keyed by table name."""

    tables: dict[str, dict[str, list]] = {}
    flattened = [" ".join(_without_comments(statement).split()) for statement in statements]
    for flat in flattened:
        parsed = _table(flat)
        if parsed is None:
            continue
        name, body, options = parsed
        columns: list[tuple[str, str]] = []
        constraints: list[str] = []
        for entry in _entries(body):
            token = entry.split()[0]
            if token.strip('"').upper() in _CONSTRAINT_HEADS:
                constraints.append(entry)
            else:
                columns.append((token.strip('"'), entry[len(token):].strip()))
        tables[name] = {"columns": columns, "constraints": constraints + options, "triggers": []}
    for flat in flattened:
        match = _TRIGGER.match(flat)
        if match and match.group("table") in tables:
            tables[match.group("table")]["triggers"].append((match.group("name"), match.group("when")))
    return tables


def render() -> str:
    """The whole document as LF text ending in one newline."""

    tables = _tables(db_schema.DDL)
    references = sorted(db_schema.REFERENCES)
    lines = [
        "# Kaizen Control Database Schema", "",
        "Every table the control store declares, projected from the DDL the engine runs. The pages under `docs/CLI/` "
        "document what the CLI accepts; this documents what it stores. A hand edit is a defect.", "",
        "Projected from the declarations, never from a live database: a schema read out of one machine's database "
        "would document that machine rather than the engine.", "",
        f"Schema version `{db_schema.SCHEMA_VERSION}`, migration `{db_schema.MIGRATION_ID}`, "
        f"DDL SHA-256 `{db_schema.ddl_sha256()}`.", "",
        "Additive columns applied to warm databases are declared separately in "
        "`kaizen_components/db_schema_additive.py` and are not part of the DDL hash; a fresh database carries them "
        "from its CREATE bodies.", "",
        "The vector shards are separate database files with their own writer and lifetime; they are documented in "
        "`docs/DB_SCHEMA_VECTOR.md`.", "", "",
        "## Control store", "",
        "`db/kaizen.db` in the selected project's data root: `$KAIZEN` for Kaizen and "
        "`$DEVROOT/PROJECTS/Kaizen_<project folder name>` for a project, chosen by the folder kaizen.py runs in. "
        "Records, doctrine, planning, sessions, and every durable CLI write. Kaizen's own database also holds the "
        "`project_pointers` table naming every project.", "",
        f"Tables: {len(tables)}.", "",
    ]
    for name in sorted(tables):
        table = tables[name]
        lines += [f"### `{name}`", "", "| Column | Type and constraints |", "| --- | --- |"]
        lines += [f"| `{column}` | {rest} |" for column, rest in table["columns"]]
        if table["constraints"]:
            lines += ["", "Table constraints:", ""] + [f"- `{constraint}`" for constraint in table["constraints"]]
        if table["triggers"]:
            lines += ["", "Triggers:", ""] + [f"- `{trigger}` {when}" for trigger, when in sorted(table["triggers"])]
        lines.append("")
    lines += [
        "", f"### Declared references ({len(references)})", "",
        "Referential pairs the integrity scan enforces. Foreign keys are off; these are checked by "
        "`verify database check`, not by SQLite.", "",
        "| Child | Column | Parent | Column |", "| --- | --- | --- | --- |",
    ]
    lines += [f"| `{child}` | `{column}` | `{parent}` | `{parent_column}` |"
              for child, column, parent, parent_column in references]
    return "\n".join(lines) + "\n"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _vector_source(root: Path) -> bytes | None:
    """Kaizen's vector schema page when root is a project's data root, None for the tool root."""

    from kaizen_components.paths import TOOL_ROOT

    return None if root.resolve() == TOOL_ROOT else (TOOL_ROOT / VECTOR_DOCUMENT).read_bytes()


def report(root: Path) -> dict[str, Any]:
    """The rendering against the file beneath root: hashes, presence, and whether they differ; in a project's data
    root also the vector schema page's copy against Kaizen's."""

    rendered = render().encode("utf-8")
    path = root / DOCUMENT
    current = path.read_bytes() if path.is_file() else None
    current_hash = _sha256(current) if current is not None else None
    result = {"document": DOCUMENT, "present": current is not None, "rendered_sha256": _sha256(rendered),
              "current_sha256": current_hash, "drift": current_hash != _sha256(rendered)}
    source = _vector_source(root)
    if source is not None:
        copy = root / VECTOR_DOCUMENT
        copied = copy.read_bytes() if copy.is_file() else None
        result["vector"] = {"document": VECTOR_DOCUMENT, "present": copied is not None,
                            "source_sha256": _sha256(source),
                            "current_sha256": _sha256(copied) if copied is not None else None,
                            "drift": copied != source}
        result["drift"] = result["drift"] or result["vector"]["drift"]
    return result


def write(root: Path) -> dict[str, Any]:
    """Write the rendering beneath root, and in a project's data root the vector schema page's copy, and report them;
    the report carries no drift afterwards."""

    path = root / DOCUMENT
    before = report(root)
    path.write_bytes(render().encode("utf-8"))
    source = _vector_source(root)
    if source is not None:
        (root / VECTOR_DOCUMENT).write_bytes(source)
    return {**report(root), "written": True, "changed": before["drift"], "previous_sha256": before["current_sha256"]}
