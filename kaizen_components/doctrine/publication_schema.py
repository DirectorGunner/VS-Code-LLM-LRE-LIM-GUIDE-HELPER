"""Immutable publication requests and append-only recovery progress."""

from .authoring_schema import _digest

PUBLICATION_STATES = ("prepared", "staged", "promoting", "recoverable", "completed", "aborted")
PUBLICATION_TRANSITIONS = {
    "prepared": ("staged", "recoverable", "aborted"),
    "staged": ("promoting", "recoverable", "aborted"),
    "promoting": ("completed", "recoverable"),
    "recoverable": ("promoting", "recoverable", "aborted"),
    "completed": (), "aborted": (),
}
TEXT = {
    "immutable": "publication journal rows are immutable",
    "event": "publication progress requires a contiguous valid state transition",
}

PUBLICATION_DDL = [
    f"""
    CREATE TABLE IF NOT EXISTS doctrine_publication (
        request_id TEXT PRIMARY KEY CHECK (length(request_id) > 0),
        namespace_id TEXT NOT NULL CHECK (length(namespace_id) > 0),
        request_json TEXT NOT NULL CHECK (json_valid(request_json) AND json_type(request_json) = 'object'),
        {_digest('request_sha256')},
        created_at TEXT NOT NULL
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS doctrine_publication_event (
        request_id TEXT NOT NULL,
        sequence INTEGER NOT NULL CHECK (sequence >= 1),
        state TEXT NOT NULL CHECK (state IN {PUBLICATION_STATES}),
        details_json TEXT NOT NULL CHECK (json_valid(details_json) AND json_type(details_json) = 'object'),
        {_digest('event_sha256')},
        previous_sha256 TEXT,
        created_at TEXT NOT NULL,
        PRIMARY KEY (request_id, sequence)
    )
    """,
]

PUBLICATION_TABLES = ("doctrine_publication", "doctrine_publication_event")
PUBLICATION_REFERENCES = [("doctrine_publication_event", "request_id", "doctrine_publication", "request_id")]

for _table in PUBLICATION_TABLES:
    for _event in ("UPDATE", "DELETE"):
        PUBLICATION_DDL.append(f"""
            CREATE TRIGGER IF NOT EXISTS {_table}_no_{_event.lower()}
            BEFORE {_event} ON {_table}
            BEGIN SELECT RAISE(ABORT, '{TEXT['immutable']}'); END
        """)

_allowed = " OR ".join(
    f"(p.state = '{before}' AND NEW.state = '{after}')"
    for before, targets in PUBLICATION_TRANSITIONS.items() for after in targets
)
PUBLICATION_DDL.append(f"""
    CREATE TRIGGER IF NOT EXISTS doctrine_publication_event_insert_chain
    BEFORE INSERT ON doctrine_publication_event
    WHEN NOT EXISTS (SELECT 1 FROM doctrine_publication WHERE request_id = NEW.request_id)
      OR (NEW.sequence = 1 AND (NEW.state != 'prepared' OR NEW.previous_sha256 IS NOT NULL))
      OR (NEW.sequence > 1 AND NOT EXISTS (
        SELECT 1 FROM doctrine_publication_event p WHERE p.request_id = NEW.request_id
          AND p.sequence = NEW.sequence - 1 AND p.event_sha256 = NEW.previous_sha256
          AND ({_allowed})))
    BEGIN SELECT RAISE(ABORT, '{TEXT['event']}'); END
""")
