"""Generative-run records: write one run, read one back, list them, and replay or compare them.

Every entry point takes one payload mapping, matching the transport module beside it.
"""

from __future__ import annotations

from typing import Any
from pathlib import Path

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..paths import named_join, resolve_user_path, stored_path
from ..comfyui_support import (
    GENERATED_ROOT,
    KaizenDenied,
    _PROMPT_TOKEN,
    fetch_all,
    fetch_one,
    file_sha256,
    get_setting,
    new_id,
    now,
    utc_text_hash,
    validate_record,
    write_tx,
)
from .workflow_run import (
    _extract_run_meta,
    _insert_artifact,
    _load_workflow,
    _slug,
    run_workflow,
)
def _record_run(*, payload: dict[str, Any], url: str, workflow_hash: str, template: str, status: str,
                prompt_id: str | None, output_paths: list[Path], latency_ms: int | None,
                seed: str | None, models: list[str], dest_dir: Path, workflow_path: Path,
                workflow_artifact_id: str, run_id: str, created: str, summary: str,
                route: str = "api", runtime_profile: str | None = None,
                mcp_candidate: str | None = None, mcp_version: str | None = None) -> dict[str, Any]:
    """Persist a generative run + its route row + artifacts.

    Shared by the api route (``run_workflow``) and the mcp route (``comfy_mcp.mcp_generate``)
    so both lanes produce shape-identical records. Only the route row differs, and the
    generative_runs row is the fact's typed home."""
    task_id = payload.get("task_id")
    ab_pair_id = payload.get("ab_pair_id")
    output_artifacts = [(new_id("a"), path) for path in output_paths]
    output_artifact_ids = [aid for aid, _ in output_artifacts]

    record = {
        "task_id": task_id,
        "backend": "comfyui",
        "template": template,
        "endpoint": url,
        "workflow_hash": workflow_hash,
        "workflow_artifact_id": workflow_artifact_id,
        "seed": seed,
        "models": models,
        "status": status,
        "prompt_id": prompt_id,
        "output_artifact_ids": output_artifact_ids,
        "output_dir": stored_path(dest_dir),
        "latency_ms": latency_ms,
        "summary": summary,
    }
    validate_record("generative_run", {k: v for k, v in record.items() if v is not None})

    route_payload: dict[str, Any] = {"run_id": run_id, "route": route}
    for key, value in (("runtime_profile", runtime_profile), ("mcp_candidate", mcp_candidate),
                       ("mcp_version", mcp_version), ("ab_pair_id", ab_pair_id)):
        if value is not None:
            route_payload[key] = value
    validate_record("generative_run_route", route_payload)

    content_hash = utc_text_hash({"id": run_id, "workflow_hash": workflow_hash, "status": status, "outputs": output_artifact_ids})
    models_json = json_text(models)
    output_ids_json = json_text(output_artifact_ids)
    rel_dir = stored_path(dest_dir)

    def op(conn: Any, _attempt: int) -> None:
        _insert_artifact(conn, artifact_id=workflow_artifact_id, created=created, task_id=task_id, kind="comfyui_workflow", path=workflow_path, summary=f"ComfyUI workflow for run {run_id}.")
        for aid, path in output_artifacts:
            _insert_artifact(conn, artifact_id=aid, created=created, task_id=task_id, kind="comfyui_output", path=path, summary=f"ComfyUI output {path.name} ({template}).")
        conn.execute(
            "INSERT INTO generative_runs "
            "(id, created_at, task_id, backend, template, endpoint, workflow_hash, workflow_artifact_id, seed, "
            "models_json, status, prompt_id, output_artifact_ids_json, output_dir, latency_ms, summary, content_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, created, task_id, "comfyui", template, url, workflow_hash, workflow_artifact_id, seed,
             models_json, status, prompt_id, output_ids_json, rel_dir, latency_ms, summary, content_hash),
        )
        conn.execute(
            "INSERT INTO generative_run_routes "
            "(run_id, created_at, route, runtime_profile, mcp_candidate, mcp_version, ab_pair_id, payload_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, created, route, runtime_profile, mcp_candidate, mcp_version, ab_pair_id, None),
        )

    write_tx(op)
    return {
        "status": "OK",
        "id": run_id,
        "run_status": status,
        "dry_run": bool(payload.get("dry_run")),
        "backend": "comfyui",
        "endpoint": url,
        "workflow_hash": workflow_hash,
        "workflow_artifact_id": workflow_artifact_id,
        "seed": seed,
        "models": models,
        "prompt_id": prompt_id,
        "outputs": [stored_path(path) for path in output_paths],
        "output_artifact_ids": output_artifact_ids,
        "output_dir": rel_dir,
        "latency_ms": latency_ms,
        "route": route,
        "ab_pair_id": ab_pair_id,
    }
def comfy_inspect(payload: dict[str, Any]) -> dict[str, Any]:
    """The full record for one generative run, with its route row folded in."""
    run_id = payload.get("id")
    if not run_id:
        raise KaizenDenied(
            "DENIED_ID_REQUIRED",
            {"field": "id", "required_action": word('runtime.comfyui_workflows.required_action.name_generative_run_id')},
            exit_code=2,
        )
    row = fetch_one("SELECT * FROM generative_runs WHERE id = ?", (run_id,))
    if row is None:
        raise KaizenDenied("DENIED_RECORD_NOT_FOUND", {"id": run_id, "table": "generative_runs"}, exit_code=1)
    columns = [r[1] for r in fetch_all("PRAGMA table_info(generative_runs)")]
    record = dict(zip(columns, row))
    route_row = fetch_one(
        "SELECT route, runtime_profile, mcp_candidate, mcp_version, ab_pair_id "
        "FROM generative_run_routes WHERE run_id = ?",
        (run_id,),
    )
    if route_row is not None:
        record["route_info"] = {
            "route": route_row[0],
            "runtime_profile": route_row[1],
            "mcp_candidate": route_row[2],
            "mcp_version": route_row[3],
            "ab_pair_id": route_row[4],
        }
    return {"status": "OK", "record": record}
def comfy_list(payload: dict[str, Any]) -> dict[str, Any]:
    """Recent generative runs, newest first, optionally narrowed to one owning task."""
    limit = int(payload.get("limit") or 20)
    task_id = payload.get("task_id")
    cols = ("runs.id, runs.created_at, runs.template, runs.status, runs.workflow_hash, "
            "runs.output_dir, runs.summary, routes.route")
    source = ("generative_runs AS runs LEFT JOIN generative_run_routes AS routes "
              "ON routes.run_id = runs.id")
    if task_id:
        rows = fetch_all(
            f"SELECT {cols} FROM {source} WHERE runs.task_id = ? ORDER BY runs.created_at DESC LIMIT ?",
            (task_id, limit),
        )
    else:
        rows = fetch_all(f"SELECT {cols} FROM {source} ORDER BY runs.created_at DESC LIMIT ?", (limit,))
    return {
        "status": "OK",
        "count": len(rows),
        "records": [
            {"id": r[0], "created_at": r[1], "template": r[2], "status": r[3],
             "workflow_hash": r[4], "output_dir": r[5], "summary": r[6], "route": r[7]}
            for r in rows
        ],
    }
def comfy_replay(payload: dict[str, Any]) -> dict[str, Any]:
    """Re-submit a prior run's stored workflow. An identical graph yields an identical workflow_hash."""
    run_id = payload.get("id")
    if not run_id:
        raise KaizenDenied(
            "DENIED_ID_REQUIRED",
            {"field": "id", "required_action": word('runtime.comfyui_workflows.required_action.name_run_replay_id')},
            exit_code=2,
        )
    row = fetch_one(
        "SELECT workflow_artifact_id, template FROM generative_runs WHERE id = ?",
        (run_id,),
    )
    if row is None:
        raise KaizenDenied("DENIED_RECORD_NOT_FOUND", {"id": run_id, "table": "generative_runs"}, exit_code=1)
    artifact = fetch_one("SELECT path FROM artifacts WHERE id = ?", (row[0],))
    if artifact is None:
        raise KaizenDenied("DENIED_RECORD_NOT_FOUND", {"id": row[0], "table": "artifacts", "required_action": word('runtime.comfyui_workflows.required_action.stored_workflow_artifact_missing')}, exit_code=1)
    workflow_path = resolve_user_path(artifact[0], require_file=False)
    replay = {**payload, "path": stored_path(workflow_path)}
    if not replay.get("template"):
        replay["template"] = row[1]
    result = run_workflow(replay)
    result["replay_of"] = run_id
    return result
def _substitute_prompt(workflow: dict[str, Any], prompt: str) -> int:
    """Replace the placeholder in every string node input; return the replacement count."""
    count = 0
    for node in workflow.values():
        inputs = node.get("inputs") if isinstance(node, dict) else None
        if not isinstance(inputs, dict):
            continue
        for key, value in inputs.items():
            if isinstance(value, str) and _PROMPT_TOKEN in value:
                inputs[key] = value.replace(_PROMPT_TOKEN, prompt)
                count += 1
    return count
def _override_seed(workflow: dict[str, Any], seed: int) -> int:
    count = 0
    for node in workflow.values():
        inputs = node.get("inputs") if isinstance(node, dict) else None
        if not isinstance(inputs, dict):
            continue
        for key in ("seed", "noise_seed"):
            if key in inputs and isinstance(inputs[key], (int, float)) and not isinstance(inputs[key], bool):
                inputs[key] = seed
                count += 1
    return count
def comfy_generate(payload: dict[str, Any]) -> dict[str, Any]:
    """Generate through the api or mcp route, with an optional ``{{PROMPT}}`` and seed override.

    Resolves the workflow, stores the RESOLVED graph so replay and hash see it, then dispatches:
    api to run_workflow, mcp to comfy_mcp.mcp_generate, which shares the same recording path."""
    workflow = _load_workflow(payload)
    prompt = payload.get("prompt")
    if prompt:
        if _substitute_prompt(workflow, prompt) == 0:
            raise KaizenDenied(
                "DENIED_PROMPT_PLACEHOLDER_MISSING",
                {"placeholder": _PROMPT_TOKEN,
                 "required_action": word('runtime.comfyui_workflows.required_action.put_string_input_workflow')},
                exit_code=2,
            )
    seed = payload.get("seed")
    if seed is not None:
        _override_seed(workflow, int(seed))

    template = _slug(payload.get("template") or "default")
    dest_dir = GENERATED_ROOT / template
    dest_dir.mkdir(parents=True, exist_ok=True)
    resolved_path = dest_dir / f"resolved-{new_id('wf')}.json"
    resolved_path.write_text(json_text(workflow, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    resolved = {**payload, "path": stored_path(resolved_path)}

    route = payload.get("route") or "api"
    if route == "api":
        return run_workflow(resolved)
    from ..comfy_mcp import mcp_generate

    return mcp_generate(resolved, workflow)
def _parity(api_result: dict[str, Any], mcp_result: dict[str, Any]) -> dict[str, Any]:
    def hashes(result: dict[str, Any]) -> list[str]:
        out = []
        for rel in result.get("outputs", []) or []:
            path = named_join(rel)[1]
            if path.is_file():
                out.append(file_sha256(path))
        return sorted(out)

    api_hashes, mcp_hashes = hashes(api_result), hashes(mcp_result)
    api_latency, mcp_latency = api_result.get("latency_ms"), mcp_result.get("latency_ms")
    delta = (mcp_latency - api_latency) if (api_latency is not None and mcp_latency is not None) else None
    return {
        "both_completed": api_result.get("run_status") == "completed" and mcp_result.get("run_status") == "completed",
        "output_counts": [len(api_result.get("outputs", []) or []), len(mcp_result.get("outputs", []) or [])],
        "identical_hashes": bool(api_hashes) and api_hashes == mcp_hashes,
        "latency_ms": {"api": api_latency, "mcp": mcp_latency, "delta": delta},
    }
def _write_parity_report(payload: dict[str, Any], ab_pair_id: str, api_result: dict[str, Any], mcp_result: dict[str, Any], parity: dict[str, Any]) -> Path:
    report_dir = GENERATED_ROOT / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / f"parity-{ab_pair_id}.md"
    lines = [
        f"# ComfyUI api-vs-mcp Parity {ab_pair_id}",
        "",
        f"- api run: {api_result['id']} status={api_result.get('run_status')} latency_ms={api_result.get('latency_ms')}",
        f"- mcp run: {mcp_result['id']} status={mcp_result.get('run_status')} latency_ms={mcp_result.get('latency_ms')}",
        f"- both_completed: {parity['both_completed']}",
        f"- output_counts (api, mcp): {parity['output_counts']}",
        f"- identical_hashes: {parity['identical_hashes']}",
        f"- latency delta (mcp - api) ms: {parity['latency_ms']['delta']}",
        "",
        "An identical workflow and seed against the same runtime should yield identical output hashes. "
        "A mismatch is a recorded finding, not a failure.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    artifact_id = new_id("a")
    created = now()

    def op(conn: Any, _attempt: int) -> None:
        _insert_artifact(conn, artifact_id=artifact_id, created=created, task_id=payload.get("task_id"),
                         kind="comfy_parity_report", path=path, summary=f"api-vs-mcp parity report {ab_pair_id}.")

    write_tx(op)
    return path
def comfy_ab_run(payload: dict[str, Any]) -> dict[str, Any]:
    """Run an identical workflow and seed through the api then the mcp route and report parity."""
    # The workflow loads first so a call with no path answers DENIED_PATH_REQUIRED rather than
    # a pin denial about a route it was never going to reach.
    workflow = _load_workflow(payload)
    seed = payload.get("seed")
    if seed is None:
        seed, _models = _extract_run_meta(workflow)
        if seed is None:
            raise KaizenDenied(
                "DENIED_SEED_REQUIRED",
                {"required_action": word('runtime.comfyui_workflows.required_action.set_seed_field_put')},
                exit_code=2,
            )
    # Pin check BEFORE running the api lane so a missing pin never half-records.
    if not (payload.get("candidate") or get_setting("active_comfy_mcp")):
        raise KaizenDenied(
            "DENIED_MCP_NOT_PINNED",
            {"required_action": word('runtime.comfyui_workflows.required_action.run_mcp_bakeoff_first')},
            exit_code=2,
        )
    ab_pair_id = new_id("ab")
    shared = {**payload, "ab_pair_id": ab_pair_id, "seed": int(seed)}
    api_result = comfy_generate({**shared, "route": "api"})
    mcp_result = comfy_generate({**shared, "route": "mcp"})
    parity = _parity(api_result, mcp_result)
    report_path = _write_parity_report(payload, ab_pair_id, api_result, mcp_result, parity)
    return {
        "status": "OK",
        "ab_pair_id": ab_pair_id,
        "api_run": api_result["id"],
        "mcp_run": mcp_result["id"],
        "parity": parity,
        "report": stored_path(report_path),
    }
