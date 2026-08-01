"""Bounded args implementation functions."""

from __future__ import annotations

from ..args_support import (
    REPO_ROOT,
    TOOL_VERSION,
    add_anti_pattern,
    add_artifact,
    add_eval_case,
    add_eval_run,
    add_ledger_event,
    add_lifecycle_record,
    add_plan,
    add_policy,
    add_verification,
    db,
    hash_file,
    inspect_artifact,
    inspect_policy,
    inspect_quality,
    inspect_record,
    json,
    learned_context,
    list_artifacts,
    list_policies,
    list_records,
    make_report,
    migration_learning,
    op_lookup,
    promote_gotcha_to_learning,
    promote_learning_to_learned,
    query_anti_patterns,
    query_policies,
    query_records,
    query_verifications,
    read_plan,
    revise_plan,
    session_context,
    session_digest,
    sys,
    update_lifecycle_record,
    usage_denial,
    verify_artifact_hash,
)
from .skills import (
    _require_skill_plan_confirmation,
    _skill_management_dispatch,
    canonical_operation,
)
def dispatch(args: argparse.Namespace) -> dict[str, Any]:
    from kaizen_components.command_dispatch.records import (
        add_packet,
        irl_dispatch,
        output_validate,
        source_dispatch,
    )

    """Routes a parsed args namespace by canonical op code to its handler; raises usage_denial for recognized-but-unimplemented."""
    if args.version:
        return {"status": "OK", "tool_version": TOOL_VERSION}
    operation = canonical_operation(args.operation)
    args.operation = operation

    if operation == "K0":
        return op_lookup(args)
    if operation == "K1":
        if getattr(args, "restamp_manifest", False):
            return {"status": "OK", **db.restamp_manifest()}
        status = db.initialize(migrate_schema=bool(getattr(args, "migrate_schema", False)))
        result = {"status": "OK", "message": "Kaizen DB checked/initialized.", "schema": status}
        if getattr(args, "integrity", False):
            result["integrity"] = db.integrity_scan()
        return result
    if operation == "K2":
        # K2 already owns schema truth and is the only read-only schema surface, so the ARC-067
        # classification rides it rather than a new operation code or a vector status action.
        return {
            "status": "OK",
            "schema": db.schema_status(),
            "schema_difference": db.schema_difference_report(),
        }
    if operation == "K3":
        return {"status": "OK", **db.backup_db()}
    if operation == "K4":
        from ..db_recovery.apply import apply_restore
        from ..db_recovery.planning import RestoreTargets, plan_restore

        action = str(getattr(args, "action", None) or "plan").strip().lower()
        args.action = action
        backup_dir = getattr(args, "backup_dir", None)
        targets = RestoreTargets.from_repo_root(REPO_ROOT)
        if action == "plan":
            return {"status": "OK", **plan_restore(backup_dir, targets=targets)}
        if action == "apply":
            # The confirmation is enforced inside apply_restore, before a byte moves: an absent hash
            # is DENIED_RESTORE_CONFIRM_REQUIRED and a hash that no longer matches the recomputed
            # plan is DENIED_RESTORE_PLAN_STALE. Both are refusals, so the flag is passed through
            # rather than gated a second time here under a third code for the same condition.
            confirmed = apply_restore(
                backup_dir, targets=targets, confirm_plan=getattr(args, "confirm_plan", None),
                accept_missing_rescue=bool(getattr(args, "accept_missing_rescue", False)))
            return {"status": "OK", **confirmed}
        raise usage_denial("K4 action must be plan or apply")
    if operation == "K6":
        return {"status": "OK", **db.export_manifest()}
    if operation == "K7":
        return db.purge_test_records()

    if operation in {"SK1", "SK2", "SK3", "SK4", "SK5"}:
        return _skill_management_dispatch(operation, args)

    if operation in {"SK6", "SK7", "SK8"}:
        from ..skill_context import context_query, context_status, context_sync

        if operation == "SK6":
            args.action = str(getattr(args, "action", None) or "plan").lower()
            if args.action == "apply":
                _require_skill_plan_confirmation(args)
            return context_sync(args)
        if operation == "SK7":
            return context_query(args)
        return context_status(args)

    lifecycle_dispatch = {
        "W1": lambda: add_lifecycle_record("tasks", args),
        "W2": lambda: update_lifecycle_record("tasks", args),
        "G1": lambda: add_lifecycle_record("gotcha", args),
        "G2": lambda: list_records("gotcha", args),
        "G3": lambda: query_records("gotcha", args),
        "G4": lambda: inspect_record("gotcha", args),
        "G5": lambda: update_lifecycle_record("gotcha", args),
        "L1": lambda: add_lifecycle_record("learning", args),
        "L2": lambda: promote_gotcha_to_learning(args),
        "L3": lambda: promote_learning_to_learned(args),
        "L4": lambda: list_records("learning", args),
        "L5": lambda: query_records("learning", args),
        "L6": lambda: inspect_record("learning", args),
        "L7": lambda: list_records("learned", args),
        "L8": lambda: query_records("learned", args),
        "L9": lambda: inspect_record("learned", args),
        "L10": lambda: learned_context(args),
    }
    if operation in lifecycle_dispatch:
        result = lifecycle_dispatch[operation]()
        if operation in {"W1", "W2", "G1", "G5", "L1", "L2", "L3"}:
            try:
                add_ledger_event(args, title=f"{operation} {result.get('id', '')}", body=json.dumps(result))
            except Exception as error:
                # The primary record IS committed at this point; failing the whole op here
                # would invite a retry that duplicates it. Surface the gap loudly instead
                # so the durable timeline (the ledger) is never silently incomplete.
                result["ledger_warning"] = f"ledger event not recorded: {error}"
                result["required_action"] = (
                    "the primary record was written but its ledger event was not; "
                    "record it manually with W2 or retry the ledger write"
                )
                print(f"WARNING ledger event not recorded for {operation}: {error}", file=sys.stderr)
        return result

    if operation == "W3":
        return add_plan(args)
    if operation == "W4":
        return revise_plan(args)
    if operation == "W5":
        return add_packet(args, table="subagent_packets", packet_type="request")
    if operation == "W6":
        return add_packet(args, table="subagent_packets", packet_type="ingest")
    if operation == "W7":
        return add_packet(args, table="diagnostic_packets", packet_type="request")
    if operation == "W8":
        return add_packet(args, table="diagnostic_packets", packet_type="ingest")
    if operation == "W9":
        return read_plan(args)

    quality_dispatch = {
        "Q1": lambda: add_verification(args),
        "Q2": lambda: add_verification(args),
        "Q3": lambda: add_eval_case(args),
        "Q4": lambda: add_eval_run(args),
        "Q5": lambda: add_anti_pattern(args),
        "Q6": lambda: query_anti_patterns(args),
        "Q7": lambda: inspect_quality(args),
        "Q9": lambda: query_verifications(args),
        "A1": lambda: add_artifact(args),
        "A2": lambda: hash_file(args),
        "A3": lambda: inspect_artifact(args),
        "A4": lambda: list_artifacts(args),
        "A5": lambda: verify_artifact_hash(args),
    }
    if operation in quality_dispatch:
        if operation == "Q1" and not args.conclusion:
            args.conclusion = "PROOF_RECORDED"
        return quality_dispatch[operation]()

    if operation == "Q8":
        return output_validate(args)

    if operation == "Q10":
        from ..contract_lint import contract_lint

        return contract_lint(args)
    if operation == "Q11":
        from ..code_line_audit import code_line_audit

        return code_line_audit(args)
    if operation == "Q12":
        from ..code_vectors import code_vectors

        return code_vectors(args)

    if operation in {"T1", "T2", "T3", "T4"}:
        from ..trace_records import add_eval_score, add_trace_event, query_eval_scores, trace_report

        if operation == "T1":
            return add_trace_event(args)
        if operation == "T2":
            return add_eval_score(args)
        if operation == "T4":
            return query_eval_scores(args)
        return trace_report(args)

    if operation in {"T5", "T6", "T7", "T8"}:
        from ..agent_runs import agent_event_add, agent_run_finalize, agent_run_inspect, agent_run_start

        if operation == "T5":
            return agent_run_start(args)
        if operation == "T6":
            return agent_event_add(args)
        if operation == "T7":
            return agent_run_inspect(args)
        return agent_run_finalize(args)

    if operation in {"C1", "C2", "C3", "C4", "C5", "C6"}:
        from ..session_records import (
            approval_upsert,
            goal_upsert,
            instruction_add,
            mode_profile,
            session_start,
            session_timeline,
        )

        if operation == "C1":
            return session_start(args)
        if operation == "C2":
            return instruction_add(args)
        if operation == "C3":
            return goal_upsert(args)
        if operation == "C4":
            return approval_upsert(args)
        if operation == "C6":
            return mode_profile(args)
        return session_timeline(args)

    if operation in {"C7", "C8", "C9", "C10"}:
        # Zero-process reads (D21 / ARC-039): pure DB reads, no daemon, no lock claim, no token, no
        # telemetry. The loopback handlers reuse the same shared functions, so shapes stay byte-identical.
        from ..orchestration.session_reads import (
            capability_snapshot_read,
            session_events_read,
            session_list_read,
            session_model_io_read,
        )

        if operation == "C7":
            read_args: dict[str, Any] = {}
            if getattr(args, "controller", None):
                read_args["controller"] = args.controller
            if getattr(args, "limit", None) is not None:
                read_args["limit"] = args.limit
            if getattr(args, "client_request_id", None) is not None:
                read_args["client_request_id"] = args.client_request_id
            return session_list_read(read_args)
        if operation == "C9":
            # C9 emits the session/capabilities wire shape from the persisted snapshot for a
            # casing-normalized --workspace-root; a missing/empty flag routes to the shared validation denial.
            return capability_snapshot_read({"workspace_root": getattr(args, "workspace_root", None)})
        if operation == "C10":
            event_args: dict[str, Any] = {"agent_run_id": getattr(args, "agent_run_id", None)}
            if getattr(args, "since", None) is not None:
                event_args["since"] = args.since
            if getattr(args, "limit", None) is not None:
                event_args["limit"] = args.limit
            return session_events_read(event_args)
        model_io_args: dict[str, Any] = {"agent_run_id": getattr(args, "agent_run_id", None)}
        if getattr(args, "model_io_id", None) is not None:
            model_io_args["model_io_id"] = args.model_io_id
        if getattr(args, "index", None) is not None:
            model_io_args["index"] = args.index
        if getattr(args, "after_id", None) is not None:
            model_io_args["after_id"] = args.after_id
        if getattr(args, "limit", None) is not None:
            model_io_args["limit"] = args.limit
        return session_model_io_read(model_io_args)

    if operation == "C11":
        from ..model_catalog import reconcile_catalog

        return reconcile_catalog({
            "workspace_root": getattr(args, "workspace_root", None),
            "action": getattr(args, "action", None),
            "target_id": getattr(args, "target_id", None),
            "model_id": getattr(args, "model_id", None),
            "path": getattr(args, "path", None),
        })

    if operation in {"D1", "D2", "D4", "D5", "D7", "D8", "D9", "D10"}:
        from ..fleet.records import (
            coordinator_action,
            fleet_digest,
            hub_exchange,
            lease_action,
            node_heartbeat,
            node_register,
            reconcile,
            remote_dispatch,
        )

        if operation == "D1":
            return node_register(args)
        if operation == "D2":
            return node_heartbeat(args)
        if operation == "D4":
            return coordinator_action(args)
        if operation == "D5":
            return lease_action(args)
        if operation == "D7":
            return remote_dispatch(args)
        if operation == "D9":
            return reconcile(args)
        if operation == "D10":
            return hub_exchange(args)
        return fleet_digest(args)

    if operation in {"E1", "E3", "E4", "E5"}:
        from ..evidence import chunk_document, ingest_file, inspect_evidence, query_evidence

        if operation == "E1":
            return ingest_file(args)
        if operation == "E3":
            return chunk_document(args)
        if operation == "E4":
            return query_evidence(args)
        return inspect_evidence(args)

    if operation in {"O1", "O2", "O3", "O4"}:
        from ..lab import add_proposal, assemble_case_set, lab_evaluate, proposal_report

        if operation == "O1":
            return assemble_case_set(args)
        if operation == "O2":
            return add_proposal(args)
        if operation == "O3":
            return proposal_report(args)
        return lab_evaluate(args)

    if operation == "O5":
        from ..dedup import cluster_records

        return cluster_records(args)

    if operation in {"Y1", "Y2", "Y3", "Y4", "Y5", "Y8", "Y9"}:
        from ..comfyui import (
            comfy_ab_run,
            comfy_doctor,
            comfy_generate,
            comfy_inspect,
            comfy_list,
            comfy_replay,
            run_workflow,
        )

        if operation == "Y1":
            return run_workflow(args)
        if operation == "Y2":
            return comfy_inspect(args)
        if operation == "Y3":
            return comfy_list(args)
        if operation == "Y4":
            return comfy_replay(args)
        if operation == "Y8":
            return comfy_generate(args)
        if operation == "Y9":
            return comfy_ab_run(args)
        return comfy_doctor(args)

    if operation == "Y6":
        from ..comfy_runtime import comfy_runtime

        return comfy_runtime(args)

    if operation == "Y7":
        from ..comfy_mcp import comfy_mcp

        return comfy_mcp(args)

    if operation in {"B1", "B2", "B3", "B4"}:
        from ..model_ops import model_doctor, model_judge, model_run, reembed

        if operation == "B1":
            return model_doctor(args)
        if operation == "B2":
            return model_run(args)
        if operation == "B3":
            return reembed(args)
        return model_judge(args)

    if operation == "B5":
        from ..pii_scan import pii_scan

        return pii_scan(args)

    if operation == "B6":
        from ..model_monitor import model_monitor

        return model_monitor(args)

    if operation == "B7":
        from ..model_index import embed_index

        return embed_index(args)

    if operation == "B8":
        from ..backend_registry import backend_registry

        return backend_registry(args)

    migration_dispatch = {
        "M1": migration_learning.scan_roots,
        "M2": migration_learning.dry_run,
        "M3": migration_learning.apply,
        "M4": migration_learning.verify,
        "M5": migration_learning.migration_report,
    }
    if operation in migration_dispatch:
        return migration_dispatch[operation](args)

    if operation == "R0":
        return session_digest(args)

    if operation in {"R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "R10", "R11"}:
        return make_report(args)

    if operation in {"S1", "S2", "S3", "S4"}:
        return source_dispatch(operation, args)

    if operation in {"I1", "I2", "I3", "I4", "I5"}:
        return irl_dispatch(operation, args)

    policy_dispatch = {
        "X1": lambda: add_policy(args),
        "X2": lambda: list_policies(args),
        "X3": lambda: query_policies(args),
        "X4": lambda: inspect_policy(args),
        "X5": lambda: session_context(args),
    }
    if operation in policy_dispatch:
        return policy_dispatch[operation]()

    raise usage_denial(f"operation {operation} is recognized but not implemented")


