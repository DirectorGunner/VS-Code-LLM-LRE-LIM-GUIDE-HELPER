"""Verify sources, delegated work, research evidence, lessons, and established checks."""

from __future__ import annotations

from kaizen_components.language_text import command, flag, word

import os
import re
import subprocess
import sys
from types import SimpleNamespace
from typing import Any

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.contract import UNDER_DEVELOPMENT_NOUNS
from kaizen_components.savmi.request import _identifier
from kaizen_components.savmi.service_errors import _deferred
from kaizen_components.savmi.request import _limit
from kaizen_components.savmi.request import _payload
from kaizen_components.savmi.request import _reject_extra
from kaizen_components.savmi.search_filters import fetch_limit, read_filters

_TEST_LANES = ("core", "platform")
# The run target of every module, in either lane, whose last recorded run exceeded the verbose threshold.
_VERBOSE_TARGET = "verbose"
# The line tests/unittest_progress.py prints for each module it ran: its selector and the seconds the module took.
_TIMING_LINE = re.compile(r"timing tests\.(\S+) (\d+(?:\.\d+)?)")
_AUDIT_CHECKS = ("lint", "contract_lint", "pii_scan")


def _recorded_timings() -> dict[str, dict[str, Any]]:
    """Every module's test_timing row, keyed by module."""
    from kaizen_components.db import read_retry
    from kaizen_components.db_schema_test_timing import read_timings

    return read_retry(read_timings)


def _measured_selection(target: str) -> list[str]:
    """The selectors a target runs: a lane's modules whose last recorded run stayed within the verbose threshold or
    that have no recorded run, or for the verbose target every module of either lane whose last run exceeded it."""
    from kaizen_components.verify.test_registry import LANES, _lane_manifest, runtime_class, threshold

    manifest, timings, limit = _lane_manifest(), _recorded_timings(), threshold()
    modules = {module for lane in (LANES if target == _VERBOSE_TARGET else (target,))
               for module in manifest.lane_modules(lane)}
    verbose = {module for module in modules
               if runtime_class((timings.get(module) or {}).get("last_seconds"), limit) == "verbose"}
    return [f"tests.{module}" for module in sorted(verbose if target == _VERBOSE_TARGET else modules - verbose)]


def _record_run_times(output: str) -> None:
    """Write the seconds the runner printed for each module it ran, one `timing <selector> <seconds>` line each, over
    the module's test_timing row."""
    from kaizen_components.db import now, write_tx
    from kaizen_components.db_schema_test_timing import record_timings

    measured = {match[1]: float(match[2]) for match in map(_TIMING_LINE.fullmatch, output.splitlines()) if match}
    if measured:
        stamp = now()
        write_tx(lambda conn, _attempt: record_timings(conn, measured, stamp))


def _test(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.verify.test_registry import build_registry
    from kaizen_components.verify.test_registry import resolve_target

    if verb == "search":
        registry = build_registry()
        records = [{"target": lane, "kind": "lane"} for lane in _TEST_LANES]
        records += [
            {"target": row["identity"], "kind": "registered-test",
             "selector": row["selector"], "lane": row["declared_lane"],
             "subjects": row["subjects"]}
            for row in registry["rows"]
        ]
        return read_filters({
            "status": "OK",
            "records": records,
            "count": len(records),
            "registered_count": registry["registered_count"],
            # An unregistered lane member is a finding, never a silent pass.
            "findings": registry["findings"],
            "finding_count": len(registry["findings"]),
        }, options, status=False)
    if verb == "return":
        anchor = options.get("--id")
        if not anchor:
            raise KaizenDenied(
                "DENIED_ID_REQUIRED",
                {"required_action": word('runtime.verify.test.id_required', flag_id=flag('--id'))},
                exit_code=2,
            )
        row = resolve_target(anchor, _recorded_timings())
        if row is None:
            raise KaizenDenied(
                "DENIED_RECORD_NOT_FOUND",
                {"id": anchor, "table": "test registry projection"},
                exit_code=1,
            )
        return {"status": "OK", "record": row}
    payload = _payload(options)
    _reject_extra(payload, ("target", "targets"))
    target, targets = payload.get("target"), payload.get("targets")
    if targets is not None:
        if target is not None or not isinstance(targets, list) or not targets or not all(
                isinstance(item, str) and item.strip() for item in targets):
            raise KaizenDenied(
                "DENIED_FIELD_VALUE",
                {"fields": ["target", "targets"], "required_action": word('runtime.verify.test.target_targets')},
                exit_code=2,
            )
        # Every target is resolved before any runs, so an unregistered one refuses the call with nothing run.
        planned = [(item.strip(), _planned(item.strip())) for item in targets]
        results = [_ran(name, plan, options) for name, plan in planned]
        failed = sum(result["status"] != "OK" for result in results)
        return {"status": "FAILED" if failed else "OK", "targets": len(results), "passed": len(results) - failed,
                "failed": failed, "results": results}
    if not isinstance(target, str) or not target.strip():
        raise KaizenDenied(
            "DENIED_REQUIRED_FIELDS",
            {"fields": ["target"],
             "required_action": word('runtime.verify.test.target_required', flag_input_json=flag('--input_json'))},
            exit_code=2,
        )
    target = target.strip()
    return _ran(target, _planned(target), options)


def _planned(target: str) -> tuple[list[str] | None, dict[str, Any]]:
    """The runner command one target runs and how the target resolved, or no command for a lane with nothing to run;
    an unregistered target is refused."""
    from kaizen_components.paths import ENGINE_ROOT
    from kaizen_components.verify.test_registry import resolve_target

    if target in _TEST_LANES or target == _VERBOSE_TARGET:
        selectors = _measured_selection(target)
        resolved = {"kind": "lane" if target in _TEST_LANES else _VERBOSE_TARGET, "target": target}
        if not selectors:
            return None, resolved
        return [sys.executable, str(ENGINE_ROOT / "tests" / "run_tests.py"), *selectors], resolved
    row = resolve_target(target)
    if row is None:
        raise KaizenDenied(
            "DENIED_TEST_TARGET_UNREGISTERED",
            {"target": target, "lanes": list(_TEST_LANES),
             "required_action": word('runtime.verify.test.target_unknown', command_verify_test_search=command('verify', 'test', 'search'))},
            exit_code=2,
        )
    return ([sys.executable, str(ENGINE_ROOT / "tests" / "run_tests.py"), row["selector"]],
            {"kind": "registered-test", "identity": row["identity"], "selector": row["selector"]})


def _ran(target: str, plan: tuple[list[str] | None, dict[str, Any]], options: dict) -> dict[str, Any]:
    """Run one planned target in its own runner process, record its modules' seconds, and answer its result."""
    from kaizen_components.paths import DATA_ROOT, child_environment

    argv, resolved = plan
    if argv is None:
        return {"status": "OK", "target": target, "resolved": resolved, "exit_code": 0, "output_tail": ""}
    completed = subprocess.run(
        # The runner starts in the selected project's data root, so it selects its project by
        # where it starts, and the engine root leads its import path, so its imports resolve.
        argv, cwd=str(DATA_ROOT), capture_output=True, text=True, encoding="utf-8",
        # The streams are read as UTF-8, so the child must write UTF-8. Without this it
        # inherits the console codec, and one non-ASCII character in a failure message
        # replaces the entire result with a decode error.
        env=child_environment({**os.environ, "PYTHONIOENCODING": "utf-8"}),
    )
    _record_run_times(completed.stdout)
    return {
        "status": "OK" if completed.returncode == 0 else "FAILED",
        "target": target,
        "resolved": resolved,
        "exit_code": completed.returncode,
        "output_tail": (completed.stdout + completed.stderr)[-(_limit(options) or 4000):],
    }


def _recorded_findings(run_id: str) -> list[dict[str, Any]]:
    """Every finding one recorded run holds, read through the store's own pages."""

    from kaizen_components.verify.code_audit.store import MAX_FINDING_LIMIT
    from kaizen_components.verify.code_audit.store import findings_read

    rows: list[dict[str, Any]] = []
    while True:
        page = findings_read(run_id=run_id, limit=MAX_FINDING_LIMIT, offset=len(rows))
        rows += page["findings"]
        if not page["findings"] or len(rows) >= page["total"]:
            return rows


def _audit(leaf, verb: str, options: dict) -> dict[str, Any]:
    if verb == "search":
        from kaizen_components.verify.code_audit.store import status_read

        recorded = status_read()
        return read_filters({
            "status": "OK",
            "records": [{"verb": name} for name in _AUDIT_CHECKS],
            "count": len(_AUDIT_CHECKS),
            # `return` reads a recorded run by its id, so the read that lists the checks also names
            # the runs a caller can anchor. A pointer at an anchor nobody can name is no pointer.
            "active_run": recorded["active_run"],
            "last_complete": recorded["last_complete"],
        }, options, status=False)
    if verb == "return":
        from kaizen_components.verify.code_audit.store import findings_read

        anchor = options.get("--id")
        if not anchor:
            raise KaizenDenied(
                "DENIED_ID_REQUIRED",
                {"leaf": f"{leaf.family} {leaf.area} {leaf.verb}",
                 "required_action": word('runtime.verify.audit.id_required', command_verify_audit_search=command('verify', 'audit', 'search'), flag_id=flag('--id'))},
                exit_code=2,
            )
        return findings_read(run_id=str(anchor))

    from kaizen_components.verify.finding_reports import bounded

    payload = _payload(options)
    forced = bool(options.get("--report"))
    if verb == "contract_lint":
        from kaizen_components.verify.contract_lint import contract_lint

        _reject_extra(payload, ("body", "path"))
        answer = contract_lint(SimpleNamespace(
            body=payload.get("body"), body_file=None, path=payload.get("path"),
        ))
        return bounded(answer, subject="contract_lint_findings", forced=forced,
                       keys=("filler_hits", "hedge_hits", "duplicate_sentences"))
    if verb == "pii_scan":
        from kaizen_components.verify.pii_scan import pii_scan

        _reject_extra(payload, ("prompt", "body", "path", "task_id", "trace_id", "summary"))
        answer = pii_scan(SimpleNamespace(
            prompt=payload.get("prompt"), body=payload.get("body"), path=payload.get("path"),
            task_id=payload.get("task_id"), trace_id=payload.get("trace_id"),
            summary=payload.get("summary"), summary_file=None,
        ))
        return bounded(answer, subject="pii_scan_findings", forced=forced,
                       keys=("regex_hits", "model_hits"))

    _reject_extra(payload, ("path", "paths", "relocations"))
    target = payload.get("path")
    targets = payload.get("paths")
    relocations = payload.get("relocations")
    if targets is not None and (target is not None or not isinstance(targets, list) or not targets
                                or not all(isinstance(item, str) and item.strip() for item in targets)):
        raise KaizenDenied(
            "DENIED_AUDIT_ARGUMENT_CONFLICT",
            {"fields": ["path", "paths"], "required_action": word('runtime.verify.audit.path_paths')},
            exit_code=2,
        )
    if relocations is not None and (
            not isinstance(relocations, list) or not all(isinstance(item, str) for item in relocations)):
        raise KaizenDenied(
            "DENIED_FIELD_VALUE",
            {"field": "relocations", "expected": word('runtime.verify.answer.array_old_new_path'),
             "required_action": word('runtime.verify.audit.relocations_shape')},
            exit_code=2,
        )
    if target is None and targets is None:
        # With no path the codebase is checked and the run and every finding on it are recorded, so
        # the findings are read back from that record and the answer and `return` serve one list.
        # This check always counts tokens, and `--tokens` asks for them on a check of one path.
        if options.get("--tokens"):
            raise KaizenDenied(
                "DENIED_AUDIT_ARGUMENT_CONFLICT",
                {"required_action": word('runtime.verify.audit.tokens_path', flag_input_json=flag('--input_json'), flag_tokens=flag('--tokens'))},
                exit_code=2,
            )
        from kaizen_components.verify.code_line_audit import code_line_audit

        answer = code_line_audit(SimpleNamespace(
            action="audit", workspace_root=None, dev_root=None, path=None,
            audit_target=None, exclude=None, relocate=relocations, finding_type=None,
            severity=None, limit=None, offset=None,
        ))
        answer["findings"] = _recorded_findings(str(answer["run_id"]))
        return bounded(answer, subject="code_lint_findings", keys=("findings",), forced=forced)
    if relocations is not None:
        raise KaizenDenied(
            "DENIED_AUDIT_ARGUMENT_CONFLICT",
            {"required_action": word('runtime.verify.audit.relocations_path')},
            exit_code=2,
        )
    from kaizen_components.verify.code_audit.command import limit_findings
    from kaizen_components.verify.code_audit.lint_record import record_lint
    from kaizen_components.paths import declared_path_value

    # A path or paths are checked in one call, and each checked file's hash, finding count and time are recorded for
    # the run tasks that name it.
    answer = limit_findings(SimpleNamespace(
        workspace_root=None, dev_root=None, path=declared_path_value(target, field="path") if target else None,
        audit_target=[declared_path_value(item, field="paths") for item in targets] if targets else None,
        exclude=None, tokens=bool(options.get("--tokens")),
    ))
    answer["recorded"] = record_lint(answer)
    return bounded(answer, subject="code_lint_findings", keys=("findings",), forced=forced)




def _source(leaf, verb: str, options: dict) -> dict[str, Any]:
    if verb == "record":
        from kaizen_components.verify.source_records import record_source_conformance

        return record_source_conformance(_payload(options))
    from kaizen_components.verify.source_checks import source_check

    return source_check(_payload(options))


def _skill(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.skill_context import context_status

    return context_status(SimpleNamespace(action="status", host=None, store_root=None))


def _database(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components import db

    payload = _payload(options) if options.get("--input_json") else {}
    _reject_extra(payload, ("integrity",))
    result = {
        "status": "OK",
        "schema": db.schema_status(),
        "schema_difference": db.schema_difference_report(),
    }
    if payload.get("integrity"):
        result["integrity"] = db.integrity_scan()
    return result


def _configuration(leaf, verb: str, options: dict) -> dict[str, Any]:
    """Configuration projection health: staleness plus the per-key override state.

    Three states per document-opened setting: `overriding`, `no-entry` (document default
    stands), and `ignored-type-mismatch`, the silent case, because the effective-settings
    join requires matching value types and drops the override without a message.
    """

    import hashlib

    from kaizen_components import configuration_settings
    from kaizen_components.db import fetch_all, fetch_one
    from kaizen_components.paths import shown_path

    # The file is the authority, so nothing here decides what a value is. It reports whether the
    # recorded history has caught up with the file, and which keys have appeared or gone since it
    # last did: the two things a reader cannot see by opening the file. The hash is of the bytes
    # the one reader holds, which for a project with its own file are both files, as recorded.
    path = configuration_settings.source()
    read = configuration_settings.document()
    declared = set(read.values)
    live_hash = hashlib.sha256(read.raw).hexdigest() if read.raw else None
    stored = fetch_one(
        "SELECT id, source_sha256, created_at FROM config_sync "
        "ORDER BY created_at DESC, id DESC LIMIT 1"
    )
    recorded_keys: set[str] = set()
    if stored is not None:
        recorded_keys = {
            str(row[0])
            for row in fetch_all(
                "SELECT semantic_key FROM config_settings WHERE sync_id = ?", (stored[0],)
            )
        }
    recorded = bool(stored and live_hash and stored[1] == live_hash)
    if live_hash is None:
        required_action = word('runtime.verify.configuration.missing', filename=configuration_settings.FILENAME)
    elif not recorded:
        required_action = word('runtime.verify.configuration.history', command_manage_configuration_sync=command('manage', 'configuration', 'sync'))
    else:
        required_action = None
    return {
        "status": "OK",
        "source": shown_path(path),
        "source_present": live_hash is not None,
        "declared_count": len(declared),
        "recorded": recorded,
        "generation": stored[0] if stored else None,
        "recorded_at": stored[2] if stored else None,
        "added_since_recorded": sorted(declared - recorded_keys),
        "removed_since_recorded": sorted(recorded_keys - declared),
        "required_action": required_action,
    }


def _learned(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.task_records import inspect_record

    if verb == "create":
        from kaizen_components.verify.learned_records import promote_learning_to_learned

        payload = _payload(options)
        _reject_extra(payload, ("learning_id", "root_cause", "rejected_alternative", "evidence_paths",
                                "title", "summary", "body"))
        namespace = SimpleNamespace(
            learning_id=payload.get("learning_id"), root_cause=payload.get("root_cause"),
            rejected_alternative=payload.get("rejected_alternative"), evidence_paths=payload.get("evidence_paths"),
            title=payload.get("title"), summary=payload.get("summary"), body=payload.get("body"),
            title_file=None, summary_file=None, body_file=None,
        )
        return promote_learning_to_learned(namespace)
    if verb == "search":
        from kaizen_components.savmi.lifecycle_reads import _lifecycle_search

        return _lifecycle_search("learned", options)
    if verb == "trace":
        from kaizen_components.task_records import learned_context

        return learned_context(_identifier(leaf, options))
    return inspect_record(
        "learned", SimpleNamespace(id=_identifier(leaf, options), kind=None)
    )


def _annotation_area(leaf, verb: str, options: dict) -> dict[str, Any]:
    """Notes of one family, pinned to that family's layer.

    `add` and `revise` record something the family noticed while doing its own work.
    `own_layer_payload` denies a payload naming a different layer instead of correcting it,
    because a caller writing another family's layer is asserting work it did not do.
    """

    from kaizen_components.annotation_records import (
        list_annotations,
        read_annotation,
        search_annotations,
        write_annotation,
    )
    from kaizen_components.savmi.annotation_support import own_layer_payload

    if verb == "add":
        return write_annotation(own_layer_payload(leaf, _payload(options)))
    if verb == "revise":
        payload = _payload(options)
        payload.setdefault("replaces_annotation_id", _identifier(leaf, options))
        return write_annotation(own_layer_payload(leaf, payload))
    if verb == "search":
        query = options.get("--query")
        limit = _limit(options) or 100
        if query:
            return search_annotations({"query": query}, limit)
        return list_annotations({}, limit)
    return read_annotation(_identifier(leaf, options))


def _delegation(leaf, verb: str, options: dict) -> dict[str, Any]:
    if verb == "record":
        from kaizen_components.verify.delegation_records import record_delegation_review

        return record_delegation_review(_payload(options))
    from kaizen_components.verify.delegation_check import check_delegation

    payload = _payload(options) if options.get("--input_json") else {}
    _reject_extra(payload, ("verification_id",))
    verification_id = payload.get("verification_id")
    if "verification_id" in payload:
        from kaizen_components.planning_support import required_id

        verification_id = required_id(payload, "verification_id")
    result = check_delegation(_identifier(leaf, options), verification_id)
    if not options.get("--output_json"):
        from kaizen_components.savmi.catalogue import word

        lines = [word("delegation.check.summary", verdict=result["verdict"], result_id=result["result_id"])]
        lines.extend(f"{item['code']}: {item['required_action']}" for item in result["findings"])
        result["message"] = "\n".join(lines)
    return result


def _research(leaf, verb, options):
    from kaizen_components.verify.research_records import record_research_evidence

    return record_research_evidence(_payload(options))


AREA_HANDLERS = {
    "research": _research,
    "delegation": _delegation,
    "annotation": _annotation_area,
    "test": _test,
    "audit": _audit,
    "source": _source,
    "skill": _skill,
    "database": _database,
    "configuration": _configuration,
    "learned": _learned,
}


def execute(leaf, options: dict) -> dict[str, Any]:
    if (leaf.family, leaf.area) in UNDER_DEVELOPMENT_NOUNS:
        raise KaizenDenied(
            "DENIED_UNDER_DEVELOPMENT",
            {"leaf": f"{leaf.family} {leaf.area} {leaf.verb}",
             "required_action": word('runtime.verify.area.unavailable')},
            exit_code=2,
        )
    from kaizen_components.savmi.request import prepare_options

    options = prepare_options(leaf, options)
    handler = AREA_HANDLERS[leaf.area]
    return handler(leaf, leaf.verb, options)
