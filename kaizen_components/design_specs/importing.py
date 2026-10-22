"""Plan-owned specification import through durable intent and the caller's write transaction."""

from ..db import new_id, now
from ..hashing import utc_text_hash
from .journal import create_journal, finish, receipt, recover_one
from .provenance import assemble, capture_sources
from .reading import read_spec
from .storage import clean_staging, install, managed_path, owns, portable, remove_owned
from .text import TEXT, deny
from .validation import canonical, capture_manifest


def register_manifest(conn, target, bundle_hash: str) -> dict:
    path = portable(target / "MANIFEST.json")
    row = conn.execute("SELECT id FROM artifacts WHERE path=? AND sha256=? ORDER BY created_at,id LIMIT 1",
                       (path, bundle_hash)).fetchone()
    if row is not None:
        return {"artifact_id": row[0], "sha256": bundle_hash}
    ident = new_id("a")
    content_hash = utc_text_hash({"id": ident, "path": path, "sha256": bundle_hash, "body": ""})
    conn.execute("INSERT INTO artifacts (id,created_at,task_id,kind,path,sha256,bytes,summary,body,content_hash) "
                 "VALUES (?,?,NULL,'design_spec',?,?,?,?,?,?)",
                 (ident, now(), path, bundle_hash, (target / "MANIFEST.json").stat().st_size,
                  TEXT["artifact"], "", content_hash))
    return {"artifact_id": ident, "sha256": bundle_hash}


def import_plan_spec(raw_path, operation, *, write_tx):
    """Call operation(conn, attempt, canonical_binding) with artifacts and binding committed together."""
    if raw_path is None:
        return write_tx(lambda conn, attempt: operation(conn, attempt, None))
    captured = capture_manifest(raw_path)
    request_id = new_id("dsi")

    def prepare(conn, _attempt):
        snapshots = capture_sources(conn, captured)
        _manifest, files, bundle_hash = assemble(captured, snapshots)
        create_journal(conn, request_id, bundle_hash, files)
        return snapshots, files, bundle_hash

    snapshots, files, bundle_hash = write_tx(prepare)

    def commit(conn, attempt):
        state, facts = receipt(conn, request_id)
        if state != "prepared" or facts["sha256"] != bundle_hash:
            deny("recovery", request_id=request_id)
        if capture_sources(conn, captured) != snapshots:
            deny("source", request_id=request_id)
        target, _created = install(request_id, bundle_hash, files)
        binding = register_manifest(conn, target, bundle_hash)
        read_spec(conn, binding, include_core=False)
        result = operation(conn, attempt, canonical(binding))
        finish(conn, request_id, "completed", binding)
        clean_staging(request_id, bundle_hash)
        return result

    def failure_cleanup(conn, _error):
        clean_staging(request_id, bundle_hash)
        # An active transaction proves COMMIT did not succeed. Otherwise retain bytes until
        # recovery can inspect durable references after rollback or an uncertain commit.
        if getattr(conn, "in_transaction", False):
            target = managed_path(bundle_hash)
            if target.exists() and owns(target, request_id, bundle_hash):
                remove_owned(target, request_id, bundle_hash)

    try:
        return write_tx(commit, failure_cleanup=failure_cleanup)
    except BaseException:
        # Reacquiring the writer also handles drivers without a transaction-state predicate.
        # Recovery checks durable references before deleting anything another writer adopted.
        write_tx(lambda conn, _attempt: recover_one(conn, request_id))
        raise
