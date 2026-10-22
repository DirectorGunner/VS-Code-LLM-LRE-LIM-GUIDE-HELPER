"""The manage configuration area: `sync` records what configuration.toml holds as one generation, `prune` deletes
every generation but the newest with its settings, `search` lists the generations, and `return` reads one generation
or one key's history. configuration.toml stays what every consumer reads; nothing here serves a value."""

from __future__ import annotations

from kaizen_components.language_text import command, word
from typing import Any

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.request import _identifier
from kaizen_components.savmi.request import _payload
from kaizen_components.savmi.request import _reject_extra
from kaizen_components.savmi.search_filters import fetch_limit, read_filters


def _configuration(leaf, verb: str, options: dict) -> dict[str, Any]:
    if verb == "sync":
        # Record what configuration.toml holds right now as one generation. Consumers read the
        # file, so this changes nothing about what is in force; it adds the entry that lets an
        # operator see later what was in force today. A file already carrying a receipt appends
        # nothing, so running this twice records one change, not two.
        from kaizen_components.db import now, write_tx
        from kaizen_components.paths import TOOL_ROOT
        from kaizen_components.configuration_generations import sync_config_settings

        result: dict[str, Any] = {}

        def op(conn: Any, _attempt: int) -> None:
            result["recorded"] = sync_config_settings(
                conn, now(),
                source_command=f"{leaf.family} {leaf.area} {leaf.verb}",
            )

        write_tx(op)
        return {"status": "OK", "source": "configuration.toml", **result}
    if verb == "prune":
        return _configuration_prune(_payload(options))
    if verb == "search":
        listed = _configuration_search(fetch_limit(options, None, filtered=("--query",)))
        return read_filters(listed, options, status=False)
    return _configuration_return(leaf, _identifier(leaf, options))


def _configuration_prune(payload: dict[str, Any]) -> dict[str, Any]:
    """Delete every recorded generation but the newest, with its settings."""
    from kaizen_components.db import fetch_all, now, write_tx
    from kaizen_components.planning_support import creator_provenance

    _reject_extra(payload, ())
    deletable = [row[0] for row in fetch_all(
        "SELECT id FROM config_sync ORDER BY created_at DESC, id DESC")][1:]
    result: dict[str, Any] = {}

    def op(conn: Any, _attempt: int) -> None:
        created_at = now()
        pruned_rows = 0
        for sync_id in deletable:
            pruned_rows += conn.execute("DELETE FROM config_settings WHERE sync_id = ?", (sync_id,)).rowcount or 0
            conn.execute("DELETE FROM config_sync WHERE id = ?", (sync_id,))
        remaining = conn.execute("SELECT COUNT(*) FROM config_sync").fetchone()[0]
        newest = conn.execute("SELECT id FROM config_sync ORDER BY created_at DESC, id DESC LIMIT 1").fetchone()
        result.update({
            "pruned_generations": deletable, "pruned_count": len(deletable), "pruned_rows": pruned_rows,
            "remaining": remaining, "current": newest[0] if newest else None,
        })

    write_tx(op)
    return {"status": "OK", **result}


def _configuration_search(limit: int | None) -> dict[str, Any]:
    """Every recorded generation, newest first.

    Unqueried by design, like the doctrine receipt search: a generation has no text worth matching,
    and the bounded enumeration a queryless search already gives is the listing.
    """

    from kaizen_components.db import fetch_all

    rows = fetch_all(
        "SELECT id, created_at, source_sha256, setting_count, source_command FROM config_sync "
        "ORDER BY created_at DESC, id DESC" + (" LIMIT ?" if limit else ""),
        (limit,) if limit else (),
    )
    records = [
        {"id": row[0], "created_at": row[1], "source_sha256": row[2],
         "setting_count": row[3], "source_command": row[4]}
        for row in rows
    ]
    if records:
        # The newest recorded generation, which is what the file held when it was last recorded.
        # It is not a claim about the file now: only a `check` compares the two.
        records[0]["latest"] = True
    return {"status": "OK", "kind": "receipt", "records": records, "count": len(records)}


def _configuration_return(leaf, anchor: str) -> dict[str, Any]:
    """One generation by its id with every value it held, or one key's value across all of them.

    The two anchor shapes cannot collide: a generation id is `cfs_`-prefixed and a setting key is
    dotted lowercase, so `return` resolves either without a mode flag. Asking for a key is how an
    operator sees what a value used to be without opening each generation in turn.
    """

    from kaizen_components.db import fetch_all, fetch_one

    receipt = fetch_one(
        "SELECT id, created_at, source_sha256, setting_count, source_command "
        "FROM config_sync WHERE id = ?", (anchor,)
    )
    if receipt is not None:
        rows = fetch_all(
            "SELECT semantic_key, value_type, integer_value, real_value, text_value, "
            "boolean_value FROM config_settings WHERE sync_id = ? ORDER BY semantic_key",
            (anchor,),
        )
        return {
            "status": "OK", "kind": "receipt", "id": receipt[0], "created_at": receipt[1],
            "source_sha256": receipt[2], "setting_count": receipt[3],
            "source_command": receipt[4],
            "settings": [
                {"semantic_key": row[0], "value_type": row[1], "value": _config_value(row)}
                for row in rows
            ],
        }

    history = fetch_all(
        "SELECT s.sync_id, y.created_at, s.value_type, s.integer_value, s.real_value, "
        "s.text_value, s.boolean_value FROM config_settings s "
        "JOIN config_sync y ON y.id = s.sync_id WHERE s.semantic_key = ? "
        "ORDER BY y.created_at DESC, y.id DESC", (anchor,)
    )
    if history:
        return {
            "status": "OK", "kind": "setting", "semantic_key": anchor,
            "generations": [
                {"sync_id": row[0], "created_at": row[1], "value_type": row[2],
                 "value": _config_value((None, row[2], row[3], row[4], row[5], row[6]))}
                for row in history
            ],
            "count": len(history),
        }
    raise KaizenDenied(
        "DENIED_RECORD_NOT_FOUND",
        {"id": anchor, "area": "configuration",
         "required_action": word('operation.manage.configuration.record_unknown', command_manage_configuration_search=command('manage', 'configuration', 'search'))},
        exit_code=1,
    )


def _config_value(row) -> Any:
    """The one populated value column, chosen by the row's declared type."""

    value_type, integer_value, real_value, text_value, boolean_value = row[1:6]
    if value_type == "integer":
        return integer_value
    if value_type == "real":
        return real_value
    if value_type == "boolean":
        return bool(boolean_value)
    return text_value
