"""Load the installed machine's published guidance for local sessions and protection snapshots."""

from pathlib import Path

from ..db import read_retry
from ..paths import DB_ROOT, ENGINE_ROOT, shown_path
from .item_store import read_revision
from .instruction_transition import pending_protected_prefixes
from .machine_rule_selection import local_machine_context, protected_machine_prefixes
from .machine_rule_sources import MACHINE_RULE_NAMESPACE, read_machine_sources


def _published(conn):
    rows = conn.execute("SELECT id,published_revision_id FROM doctrine_entity "
                        "WHERE namespace_id=? AND audience='machine' AND published_revision_id IS NOT NULL",
                        (MACHINE_RULE_NAMESPACE,))
    return {identity: read_revision(conn, revision) for identity, revision in rows}


def machine_context_for_session(*, installation_root: Path | None = None) -> str:
    root = ENGINE_ROOT if installation_root is None else installation_root
    sources = read_machine_sources(installation_root=root)
    context = read_retry(lambda conn: local_machine_context(sources, _published(conn), local_model=True),
                         database_path=DB_ROOT / "kaizen.db")
    sections = []
    if context["context"]:
        sections.append(context["context"])
    navigation = []
    for entry in context["navigation"]:
        path = shown_path(root / entry["path"])
        navigation.append(f"- [{entry['title']}](<{path}>): {entry['coverage']}. {entry['load_when']}.")
    if navigation:
        sections.append("\n".join(navigation))
    return "\n\n".join(sections)


def load_machine_protected_paths(*, installation_root: Path | None = None) -> list[str]:
    from ..orchestration.policy_snapshots.paths_and_snapshots import canonicalize_path

    def operation(conn):
        pending = pending_protected_prefixes(conn, canonicalize=canonicalize_path)
        if pending:
            return pending
        sources = read_machine_sources(installation_root=installation_root)
        return protected_machine_prefixes(sources, _published(conn), canonicalize=canonicalize_path)

    return read_retry(operation, database_path=DB_ROOT / "kaizen.db")
