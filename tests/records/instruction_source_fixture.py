"""Exact storage shape used only to exercise captured-source retirement."""

INSTRUCTION_DDL = (
"""
    CREATE TABLE IF NOT EXISTS private_policy (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        scope TEXT NOT NULL,
        trigger TEXT NOT NULL,
        priority TEXT NOT NULL,
        status TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        source_command TEXT,
        writer_role TEXT,
        content_hash TEXT NOT NULL,
        current_revision_id TEXT,
        target_machine_id_hash TEXT,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL CHECK (
            length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)
        ),
        creator_kind TEXT NOT NULL CHECK (
            creator_kind IN ('human','model','deterministic_tool','service_import')
        ),
        conflict_check TEXT,
        conflict_note TEXT
    )
    """,
"""
    CREATE TABLE IF NOT EXISTS private_policy_revision (
        id TEXT PRIMARY KEY,
        policy_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        revision_number INTEGER NOT NULL,
        trigger TEXT NOT NULL,
        priority TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        status TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        previous_hash TEXT,
        source_command TEXT,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL CHECK (
            length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash)
        ),
        creator_kind TEXT NOT NULL CHECK (
            creator_kind IN ('human','model','deterministic_tool','service_import')
        )
    )
    """,
"""
    CREATE TABLE IF NOT EXISTS machines (
        id_hash TEXT PRIMARY KEY CHECK (
            length(id_hash) = 64 AND id_hash = lower(id_hash)
        ),
        platform TEXT NOT NULL CHECK (platform IN ('windows','linux','darwin')),
        first_seen TEXT NOT NULL CHECK (length(trim(first_seen)) > 0),
        hostname_at_registration TEXT,
        machine_label TEXT
    )
    """,
)


def install_instruction_sources(fixture):
    import re

    for sql in INSTRUCTION_DDL:
        name = re.search(r"CREATE TABLE IF NOT EXISTS (\w+)", sql).group(1)
        fixture.names.add(name)
        fixture.execute(sql)
    fixture.db.commit()
