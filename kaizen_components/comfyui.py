"""ComfyUI workflow backend for generative runs, in the assets and proof layer.

Drives a local ComfyUI server over its stdlib-HTTP API to produce reproducible, recorded assets.
The agent authors the workflow JSON. Durable runs go through ``run_workflow``, which captures a
replayable record in ``generative_runs``, holding the graph hash, the stored workflow artifact, the
seed, the checkpoints, and the output hashes, and registers each output in ``artifacts``.

ComfyUI is an OPTIONAL, capability-activated backend. The external server is the dependency and this
client is stdlib ``urllib`` only, so an unreachable server fails gracefully with
``DENIED_BACKEND_UNAVAILABLE``. A payload carrying ``dry_run`` records a ``queued`` run from the
workflow alone with no network call, which is how the recording path is tested without a GPU.

Every entry point here takes one payload mapping, never an argparse namespace.
"""

from __future__ import annotations

from .comfyui_support import (
    Any,
    GENERATED_ROOT,
    KaizenDenied,
    Path,
    TOOL_ROOT,
    _ASSET_INPUT_KEYS,
    _DEFAULT_URL,
    _FETCH_TIMEOUT,
    _POLL_TIMEOUT,
    _PROBE_TIMEOUT,
    _PROMPT_TOKEN,
    _SUBMIT_TIMEOUT,
    annotations,
    assert_redacted,
    fetch_all,
    fetch_one,
    file_sha256,
    get_setting,
    http_request,
    ipaddress,
    json,
    new_id,
    now,
    os,
    resolve_user_path,
    time,
    urllib,
    utc_text_hash,
    uuid,
    validate_record,
    validate_text_fields,
    write_tx,
)
from .comfyui_workflows.workflow_run import (
    _backend_unreachable,
    _endpoint,
    _extract_run_meta,
    _http_bytes,
    _http_json,
    _insert_artifact,
    _is_loopback,
    _load_workflow,
    _require_loopback,
    _slug,
    _timeout_arg,
    comfy_doctor,
    fetch_object_info,
    fetch_outputs,
    probe,
    run_workflow,
    submit,
    validate_workflow,
    wait,
)
from .comfyui_workflows.record_ops import (
    _override_seed,
    _parity,
    _record_run,
    _substitute_prompt,
    _write_parity_report,
    comfy_ab_run,
    comfy_generate,
    comfy_inspect,
    comfy_list,
    comfy_replay,
)

__all__ = [
    "Any",
    "GENERATED_ROOT",
    "KaizenDenied",
    "Path",
    "TOOL_ROOT",
    "annotations",
    "assert_redacted",
    "comfy_ab_run",
    "comfy_doctor",
    "comfy_generate",
    "comfy_inspect",
    "comfy_list",
    "comfy_replay",
    "fetch_all",
    "fetch_object_info",
    "fetch_one",
    "fetch_outputs",
    "file_sha256",
    "get_setting",
    "http_request",
    "ipaddress",
    "json",
    "new_id",
    "now",
    "os",
    "probe",
    "resolve_user_path",
    "run_workflow",
    "submit",
    "time",
    "urllib",
    "utc_text_hash",
    "uuid",
    "validate_record",
    "validate_text_fields",
    "validate_workflow",
    "wait",
    "write_tx",
]
