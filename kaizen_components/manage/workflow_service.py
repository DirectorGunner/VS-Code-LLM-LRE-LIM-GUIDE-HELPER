"""The `manage workflow` area: register a graph, read the runs it produced, and reconcile it.

`register` stores one ComfyUI prompt graph as an artifact of kind workflow with its hash, so a run
can name the exact graph it submitted rather than a path whose content moved underneath it. The
read verbs answer from generative_runs with the route row joined, because a workflow's effect is
recorded there and the route says which lane produced it. `reconcile` probes the endpoint and
validates every registered graph against the live node and asset inventory, which is the capability
gate a run depends on and the only way to learn a custom node or a checkpoint went missing before a
run fails halfway.

Execution is deliberately absent. MANAGE registers and reconciles, and running a workflow is ADAPT
work under a plan-owned task.
"""

from __future__ import annotations

from typing import Any

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.request import _identifier
from kaizen_components.savmi.request import _limit
from kaizen_components.savmi.request import _payload
from kaizen_components.savmi.request import _reject_extra
from kaizen_components.savmi.search_filters import fetch_limit, read_filters

_REGISTER_FIELDS = ("path", "summary", "body", "task_id")
_PROBE_FIELDS = ("endpoint", "probe_timeout")


def _register(payload: dict[str, Any]) -> dict[str, Any]:
    """Store one workflow graph as a hashed artifact after proving it parses as a prompt graph.

    The graph is loaded before the artifact row is written, so a file that is not a JSON object
    is refused rather than registered and discovered at submit time. The same graph registered
    again answers the row it already has.
    """

    _reject_extra(payload, _REGISTER_FIELDS)
    from kaizen_components.artifact_records import cited_file, record_file
    from kaizen_components.comfyui_workflows.workflow_run import _load_workflow
    from kaizen_components.db import write_tx

    workflow = _load_workflow(payload)
    cited = cited_file(payload.get("path"), field="path")
    artifact_id = write_tx(lambda conn, _attempt: record_file(
        conn, cited, kind="workflow", summary=payload.get("summary"), body=payload.get("body") or "",
        task_id=payload.get("task_id"),
    ))
    return {"status": "OK", "id": artifact_id, "path": cited.path, "sha256": cited.sha256, "bytes": cited.size,
            "nodes": len(workflow)}


def _reconcile(payload: dict[str, Any]) -> dict[str, Any]:
    """Probe the endpoint, then validate every registered graph against its live node inventory.

    An unreachable endpoint denies rather than reporting an empty check, because a reconcile that
    validated nothing and a reconcile whose subject was absent are different answers. A graph the
    live server refuses is a finding on that artifact, not a failure of the whole reconcile: the
    caller needs to know which registered graph went stale, and one bad graph must not hide the
    state of the rest.
    """

    _reject_extra(payload, _PROBE_FIELDS)
    from kaizen_components.comfyui_workflows.workflow_run import _load_workflow, comfy_doctor, validate_workflow
    from kaizen_components.db import fetch_all

    doctor = comfy_doctor(payload)
    rows = fetch_all(
        "SELECT id, path FROM artifacts WHERE kind = 'workflow' ORDER BY created_at DESC"
    )
    validated: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    for artifact_id, relative in rows:
        try:
            workflow = _load_workflow({"path": relative})
            checked = validate_workflow(doctor["endpoint"], workflow)
        except KaizenDenied as denied:
            findings.append({"artifact_id": artifact_id, "path": relative,
                             "code": denied.code, **denied.fields})
            continue
        validated.append({"artifact_id": artifact_id, "path": relative,
                          "nodes": checked["nodes"]})
    return {
        "status": "OK",
        "endpoint": doctor["endpoint"],
        "reachable": True,
        "comfyui_version": doctor["comfyui_version"],
        "registered": len(rows),
        "validated": validated,
        "findings": findings,
    }


def _workflow(leaf, verb: str, options: dict) -> dict[str, Any]:
    from kaizen_components.comfyui_workflows.record_ops import comfy_inspect, comfy_list

    if verb == "register":
        return _register(_payload(options))
    if verb == "reconcile":
        return _reconcile(_payload(options) if options.get("--input_json") else {})
    if verb == "search":
        listed = comfy_list({"limit": fetch_limit(options, 20, filtered=("--query",))})
        return read_filters(listed, options, status=False)
    return comfy_inspect({"id": _identifier(leaf, options)})
