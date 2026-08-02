"""Bounded args implementation functions."""

from __future__ import annotations

from ..args_support import (
    EXPORT_ROOT,
    KaizenDenied,
    _text_arg,
    db,
    emit,
    emit_error,
    file_sha256,
    inspect_record,
    json,
    like_pattern,
    read_text_file,
    remedy_example,
    repo_relative,
    sys,
    usage_denial,
    utc_text_hash,
    validate_text_fields,
)
from .dispatch import (
    dispatch,
)
from .parser import (
    build_parser,
)
from ..legacy_test_rows import product_row_flag
def add_packet(args: argparse.Namespace, *, table: str, packet_type: str) -> dict[str, Any]:
    is_test = product_row_flag(args)
    title = _text_arg(args, "title", f"{packet_type} packet")
    summary = _text_arg(args, "summary", "")
    body = _text_arg(args, "body", "")
    validate_text_fields({"summary": summary, "body": body})
    payload_json = args.payload_json or "{}"
    if args.payload_json_file:
        payload_json = read_text_file(args.payload_json_file)
    if not isinstance(json.loads(payload_json), dict):
        raise KaizenDenied(
            "DENIED_PAYLOAD_TYPE",
            {"required_action": "--payload-json must be a JSON object"},
            exit_code=2,
        )
    record_id = db.new_id("sp" if table == "subagent_packets" else "dp")
    created = db.now()
    content_hash = utc_text_hash({"id": record_id, "title": title, "summary": summary, "body": body, "payload_json": payload_json})

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            f"INSERT INTO {table} "
            "(id, created_at, task_id, packet_type, status, title, summary, body, payload_json, content_hash, is_test) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record_id,
                created,
                args.task_id,
                packet_type,
                args.status or "recorded",
                title,
                summary,
                body,
                payload_json,
                content_hash,
                is_test,
            ),
        )

    db.write_tx(op)
    return {"status": "OK", "id": record_id, "content_hash": content_hash}


def output_validate(args: argparse.Namespace) -> dict[str, Any]:
    from ..schemas import jsonschema_available, list_schemas, validate_record

    kind = getattr(args, "kind", None)
    if not kind:
        return {"status": "OK", "schemas": list_schemas(), "jsonschema_accelerator": jsonschema_available()}
    raw = args.payload_json
    if args.payload_json_file:
        raw = read_text_file(args.payload_json_file)
    if not raw:
        raise usage_denial("missing payload", required_action="pass --payload-json or --payload-json-file")
    payload = json.loads(raw)
    validate_record(kind, payload)
    return {"status": "OK", "record_type": kind, "valid": True, "jsonschema_accelerator": jsonschema_available()}


def source_dispatch(operation: str, args: argparse.Namespace) -> dict[str, Any]:
    if operation == "S1":
        return source_add(args)
    if operation == "S2":
        return source_query(args)
    if operation == "S3":
        return source_inspect(args)
    if operation == "S4":
        return source_export(args)
    raise AssertionError(operation)


def source_add(args: argparse.Namespace) -> dict[str, Any]:
    is_test = product_row_flag(args)
    for field in ("source_id", "authority_tier", "url_or_repository", "summary"):
        if not getattr(args, field, None):
            raise KaizenDenied("DENIED_REQUIRED_FIELDS", {"fields": [field], "required_action": f"resubmit with --{field.replace('_', '-')}"}, exit_code=2)
    body = _text_arg(args, "body", "")
    validate_text_fields({"summary": args.summary, "body": body})
    from ..schemas import validate_record

    validate_record(
        "source_lock",
        {
            k: v
            for k, v in {
                "source_id": args.source_id,
                "authority_tier": args.authority_tier,
                "url_or_repository": args.url_or_repository,
                "version_or_commit": getattr(args, "version_or_commit", None),
                "retrieved_at": getattr(args, "retrieved_at", None),
                "content_hash": getattr(args, "content_hash", None),
                "license": getattr(args, "license", None),
                "supersedes": getattr(args, "supersedes", None),
                "summary": args.summary,
                "body": body,
            }.items()
            if v not in (None, "")
        },
    )
    record_id = db.new_id("s")
    created = db.now()

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT INTO source_locks "
            "(id, created_at, source_id, authority_tier, url_or_repository, version_or_commit, retrieved_at, "
            "content_hash, license, supersedes, summary, body, is_test) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record_id,
                created,
                args.source_id,
                args.authority_tier,
                args.url_or_repository,
                args.version_or_commit,
                args.retrieved_at,
                args.content_hash,
                args.license,
                args.supersedes,
                args.summary,
                body,
                is_test,
            ),
        )

    db.write_tx(op)
    return {"status": "OK", "id": record_id, "source_id": args.source_id}


def source_query(args: argparse.Namespace) -> dict[str, Any]:
    query = args.query or ""
    pattern = like_pattern(query)
    rows = db.fetch_all(
        "SELECT id, source_id, authority_tier, url_or_repository, version_or_commit, summary FROM source_locks "
        "WHERE is_test = 0 AND (source_id LIKE ? ESCAPE '\\' OR url_or_repository LIKE ? ESCAPE '\\' "
        "OR summary LIKE ? ESCAPE '\\') "
        "ORDER BY created_at DESC LIMIT ?",
        (pattern, pattern, pattern, args.limit or 20),
    )
    return {
        "status": "OK",
        "records": [
            {"id": r[0], "source_id": r[1], "authority_tier": r[2], "url_or_repository": r[3], "version_or_commit": r[4], "summary": r[5]}
            for r in rows
        ],
    }


def source_inspect(args: argparse.Namespace) -> dict[str, Any]:
    return inspect_record("source_locks", args)


def source_export(args: argparse.Namespace) -> dict[str, Any]:
    rows = db.fetch_all(
        "SELECT source_id, authority_tier, url_or_repository, version_or_commit, retrieved_at, content_hash, license, supersedes "
        "FROM source_locks WHERE is_test = 0 ORDER BY source_id"
    )
    data = {
        "generated_at": db.now(),
        "sources": [
            {
                "source_id": r[0],
                "authority_tier": r[1],
                "url_or_repository": r[2],
                "version_or_commit": r[3],
                "retrieved_at": r[4],
                "content_hash": r[5],
                "license": r[6],
                "supersedes": r[7],
            }
            for r in rows
        ],
    }
    path = EXPORT_ROOT / "sources.lock.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return {"status": "OK", "path": repo_relative(path), "count": len(rows), "sha256": file_sha256(path)}


def irl_dispatch(operation: str, args: argparse.Namespace) -> dict[str, Any]:
    if operation == "I5":
        return irl_report(args)
    is_test = product_row_flag(args)
    event_types = {
        "I1": "review",
        "I2": "prediction",
        "I3": "user_correction",
        "I4": "observed_outcome",
    }
    event_type = event_types[operation]
    decision = args.decision or args.title or event_type
    summary = _text_arg(args, "summary", "")
    body = _text_arg(args, "body", "")
    validate_text_fields({"summary": summary, "body": body})
    record_id = db.new_id("irl")
    review_id = args.review_id or (record_id if operation == "I1" else None)
    if not review_id:
        raise KaizenDenied("DENIED_REVIEW_ID_REQUIRED", {"required_action": "resubmit with --review-id"}, exit_code=2)
    created = db.now()
    content_hash = utc_text_hash({"id": record_id, "review_id": review_id, "event_type": event_type, "summary": summary, "body": body})

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT INTO irl_reviews (id, created_at, review_id, event_type, status, decision, summary, body, content_hash, is_test) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (record_id, created, review_id, event_type, args.status or "recorded", decision, summary, body, content_hash,
             is_test),
        )

    db.write_tx(op)
    return {"status": "OK", "id": record_id, "review_id": review_id, "event_type": event_type}


def irl_report(args: argparse.Namespace) -> dict[str, Any]:
    review_id = args.review_id or args.id
    if not review_id:
        raise KaizenDenied("DENIED_REVIEW_ID_REQUIRED", {"required_action": "resubmit with --review-id"}, exit_code=2)
    rows = db.fetch_all(
        "SELECT id, created_at, event_type, status, decision, summary FROM irl_reviews "
        "WHERE review_id = ? AND is_test = 0 ORDER BY created_at",
        (review_id,),
    )
    out_dir = EXPORT_ROOT / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    # Slug the id for the FILENAME only (ids are user-suppliable via --review-id, and a
    # path separator in one turned into a raw ERROR_UNEXPECTED); queries keep the raw id.
    safe_review_id = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in review_id) or "review"
    path = out_dir / f"irl-review-{safe_review_id}.md"
    lines = [f"# IRL Review {review_id}", "", f"Rows: {len(rows)}", ""]
    for row in rows:
        lines.append(f"- `{row[0]}` {row[1]} [{row[2]}:{row[3]}] {row[4]} - {row[5]}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"status": "OK", "review_id": review_id, "path": repo_relative(path), "rows": len(rows), "sha256": file_sha256(path)}


def main(argv: list[str] | None = None) -> int:
    """CLI entry: intercepts `daemon` subcommand, builds parser, dispatches, and maps KaizenDenied/JSONDecodeError/Exception to error envelopes with exit codes."""
    argv = list(sys.argv[1:]) if argv is None else list(argv)
    # `daemon` is a process-manager subcommand, not a record op: it lives outside
    # ALIASES/REGISTRY -- and therefore outside the public op-coverage matrix -- by
    # design. M0 ships a parse-only skeleton; the supervisor runtime arrives at M1.
    if argv[:1] == ["daemon"]:
        from ..orchestration.daemon_cli import daemon_main

        return daemon_main(argv[1:])
    # Internal extension bridge: one bounded stdin JSON request keeps Profile transfer passphrases out
    # of argv, environment variables, logs, and plaintext temporary files. Like ``daemon``, this is not
    # a public record operation and therefore does not enter ALIASES/REGISTRY or the command index.
    if argv[:1] == ["profile-store"]:
        from ..composer_profile_store import profile_store_main

        return profile_store_main(argv[1:])
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.operation and not args.version:
        parser.print_help()
        return 0
    try:
        result = dispatch(args)
        return emit(result, as_json=args.json)
    except KaizenDenied as denied:
        payload = denied.payload()
        payload["exit_code"] = denied.exit_code
        example = remedy_example(denied.code, getattr(args, "operation", None))
        if example:
            payload.setdefault("example", example)
        return emit_error(payload, as_json=args.json)
    except json.JSONDecodeError as error:
        payload = {
            "status": "DENIED",
            "code": "DENIED_JSON_INVALID",
            "message": str(error),
            "required_action": "resubmit valid JSON for the JSON-valued argument",
            "example": remedy_example("DENIED_JSON_INVALID", getattr(args, "operation", None)),
            "exit_code": 2,
        }
        return emit_error(payload, as_json=args.json)
    except Exception as error:
        payload = {
            "status": "ERROR",
            "code": "ERROR_UNEXPECTED",
            "message": str(error),
            "required_action": "rerun with a narrower command or inspect SETUP.md if this is a tooling failure",
            "exit_code": 1,
        }
        return emit_error(payload, as_json=args.json)
