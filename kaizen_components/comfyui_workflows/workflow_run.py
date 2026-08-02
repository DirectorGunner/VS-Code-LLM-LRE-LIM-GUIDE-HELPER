"""Bounded top-level function fragments for kaizen_components.comfyui."""

from __future__ import annotations

from ..comfyui_support import (
    GENERATED_ROOT,
    KaizenDenied,
    Path,
    _ASSET_INPUT_KEYS,
    _DEFAULT_URL,
    _FETCH_TIMEOUT,
    _POLL_TIMEOUT,
    _PROBE_TIMEOUT,
    _SUBMIT_TIMEOUT,
    _text_arg,
    assert_redacted,
    file_sha256,
    http_request,
    ipaddress,
    json,
    new_id,
    now,
    os,
    repo_relative,
    resolve_user_path,
    time,
    urllib,
    utc_text_hash,
    uuid,
    validate_text_fields,
)
def _slug(name: str) -> str:
    """Return a lowercase filesystem-safe label with a default fallback."""
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name.strip().lower()) or "default"
def _endpoint(args: Any) -> str:
    """Resolve endpoint precedence from argument, environment, then loopback default."""
    raw = getattr(args, "endpoint", None) or os.environ.get("KAIZEN_COMFYUI_URL") or _DEFAULT_URL
    url = raw.rstrip("/")
    _require_loopback(url)
    return url
def _is_loopback(url: str) -> bool:
    """Return whether the parsed hostname is a recognized loopback name or address."""
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
def _require_loopback(url: str) -> None:
    """Deny non-HTTP or non-loopback ComfyUI endpoints before any network access."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "http" or not _is_loopback(url):
        raise KaizenDenied(
            "DENIED_COMFYUI_ENDPOINT_NON_LOOPBACK",
            {
                "endpoint": url,
                "required_action": "use an http://localhost, http://127.0.0.0/8, or http://[::1] ComfyUI endpoint",
            },
            exit_code=2,
        )
def _timeout_arg(args: Any, name: str, default: float) -> float:
    """Return a positive timeout argument without treating explicit zero as absent."""
    raw = getattr(args, name, None)
    value = default if raw is None else float(raw)
    if value <= 0:
        raise KaizenDenied(
            "DENIED_TIMEOUT_INVALID",
            {"argument": name.replace("_", "-"), "value": value, "required_action": "pass a positive timeout in seconds"},
            exit_code=2,
        )
    return value
def _backend_unreachable(url: str, error: Exception) -> KaizenDenied:
    return KaizenDenied(
        "DENIED_BACKEND_UNAVAILABLE",
        {
            "backend": "comfyui",
            "endpoint": url,
            "reason": str(error),
            "required_action": "start ComfyUI (see setup/COMFYUI.md) or pass --endpoint; default is http://127.0.0.1:8188",
        },
        exit_code=2,
    )
def _http_json(url: str, *, data: bytes | None = None, timeout: float = 30.0) -> Any:
    """Returns parsed JSON (dict/list/scalar) or `{}` on empty body; raises via `http_request` on transient-exhausted/non-transient network error; POSTs when `data` is given."""
    _require_loopback(url)
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers)
    raw = http_request(req, timeout=timeout, redirect_validator=_require_loopback)
    return json.loads(raw.decode("utf-8")) if raw else {}
def _http_bytes(url: str, *, timeout: float = 120.0) -> bytes:
    """Returns raw response bytes (used for `/view` binary outputs); no JSON parsing; propagates network errors."""
    _require_loopback(url)
    return http_request(
        urllib.request.Request(url), timeout=timeout, redirect_validator=_require_loopback,
    )
def probe(url: str, *, timeout: float = 5.0) -> dict[str, Any]:
    """Hit `/system_stats`; preserve structured validation denials, map transport failures to DENIED_BACKEND_UNAVAILABLE, and return `{}` for a non-dict response."""
    try:
        stats = _http_json(f"{url}/system_stats", timeout=timeout)
    except KaizenDenied:
        raise
    except Exception as error:  # noqa: BLE001 -- any failure means "unreachable"
        raise _backend_unreachable(url, error) from error
    return stats if isinstance(stats, dict) else {}
def fetch_object_info(url: str, *, timeout: float = 30.0) -> dict[str, Any]:
    """Hit `/object_info` with probe's validation/transport denial split for workflow validation."""
    try:
        info = _http_json(f"{url}/object_info", timeout=timeout)
    except KaizenDenied:
        raise
    except Exception as error:  # noqa: BLE001 -- any failure means "unreachable"
        raise _backend_unreachable(url, error) from error
    return info if isinstance(info, dict) else {}
def validate_workflow(url: str, workflow: dict[str, Any]) -> dict[str, Any]:
    """Validate node class types + referenced model assets against live ``/object_info``.

    Unknown node types deny before submit (missing custom nodes); a model input whose value
    is absent from that loader's choice list denies as a missing, approval-gated asset."""
    info = fetch_object_info(url)
    unknown = sorted(
        {str(node.get("class_type")) for node in workflow.values()
         if isinstance(node, dict) and node.get("class_type") not in info}
    )
    if unknown:
        raise KaizenDenied(
            "DENIED_WORKFLOW_NODES_UNKNOWN",
            {"unknown_class_types": unknown,
             "required_action": "install the missing custom nodes in the managed runtime or fix the workflow graph"},
            exit_code=2,
        )
    missing: list[dict[str, str]] = []
    for node in workflow.values():
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict):
            continue
        class_type = str(node.get("class_type"))
        node_spec = info.get(class_type)
        spec = node_spec.get("input", {}) if isinstance(node_spec, dict) else {}
        merged = {**(spec.get("required") or {}), **(spec.get("optional") or {})}
        for key in _ASSET_INPUT_KEYS:
            value = node["inputs"].get(key)
            choice_spec = merged.get(key)
            if not isinstance(value, str) or not value or not isinstance(choice_spec, list) or not choice_spec:
                continue
            choices = choice_spec[0]
            if isinstance(choices, list) and value not in choices:
                missing.append({"input": key, "asset": value, "class_type": class_type})
    if missing:
        raise KaizenDenied(
            "DENIED_ASSET_MISSING",
            {"missing_assets": missing,
             "expected_dir": "the managed runtime's models/ subdir matching the input (e.g. models/checkpoints)",
             "required_action": "owner approval required before any model download; consult the model-candidate "
                                "registry (S2/S3) for source URL + license, place the approved file, then restart the runtime"},
            exit_code=2,
        )
    return {"nodes": len(workflow), "unknown_class_types": [], "missing_assets": []}
def comfy_doctor(args: Any) -> dict[str, Any]:
    """Y5: probe the configured ComfyUI endpoint; the capability gate."""
    url = _endpoint(args)
    stats = probe(url, timeout=_timeout_arg(args, "probe_timeout", _PROBE_TIMEOUT))
    system = stats.get("system", {}) if isinstance(stats, dict) else {}
    return {
        "status": "OK",
        "backend": "comfyui",
        "endpoint": url,
        "loopback": _is_loopback(url),
        "reachable": True,
        "comfyui_version": system.get("comfyui_version"),
        "python_version": system.get("python_version"),
    }
def _load_workflow(args: Any) -> dict[str, Any]:
    src = getattr(args, "payload_json_file", None) or getattr(args, "path", None)
    if not src:
        raise KaizenDenied(
            "DENIED_PATH_REQUIRED",
            {"required_action": "pass --path (ComfyUI prompt JSON) or --payload-json-file"},
            exit_code=2,
        )
    path = resolve_user_path(str(src), require_file=True, repo_only=True)
    try:
        workflow = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        raise KaizenDenied(
            "DENIED_JSON_INVALID",
            {"path": str(path), "reason": str(error), "required_action": "supply valid ComfyUI prompt JSON"},
            exit_code=2,
        ) from error
    if not isinstance(workflow, dict) or not workflow:
        raise KaizenDenied(
            "DENIED_WORKFLOW_TYPE",
            {"required_action": "ComfyUI prompt JSON must be a non-empty JSON object (the API 'prompt' graph)"},
            exit_code=2,
        )
    return workflow
def _extract_run_meta(workflow: dict[str, Any]) -> tuple[str | None, list[str]]:
    """Pull the primary seed + checkpoint/model names out of a ComfyUI prompt graph."""
    seeds: list[str] = []
    models: list[str] = []
    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        for seed_key in ("seed", "noise_seed"):
            value = inputs.get(seed_key)
            if (
                isinstance(value, int)
                and not isinstance(value, bool)
                or isinstance(value, float)
                and value.is_integer()
            ):
                seeds.append(str(int(value)))
        for model_key in ("ckpt_name", "model_name", "unet_name", "vae_name", "lora_name"):
            value = inputs.get(model_key)
            if isinstance(value, str) and value:
                models.append(value)
    return (seeds[0] if seeds else None), sorted(set(models))
def submit(url: str, workflow: dict[str, Any], client_id: str, *, timeout: float = 30.0) -> str:
    """POST the prompt graph and return its id; map rejection separately from unreachability."""
    body = json.dumps({"prompt": workflow, "client_id": client_id}).encode("utf-8")
    try:
        resp = _http_json(f"{url}/prompt", data=body, timeout=timeout)
    except KaizenDenied:
        raise
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace") if error.fp else ""
        raise KaizenDenied(
            "DENIED_WORKFLOW_REJECTED",
            {"endpoint": url, "http_status": error.code, "reason": detail[:500], "required_action": "fix the workflow graph; ComfyUI rejected it"},
            exit_code=2,
        ) from error
    except Exception as error:  # noqa: BLE001
        raise _backend_unreachable(url, error) from error
    prompt_id = resp.get("prompt_id") if isinstance(resp, dict) else None
    if not prompt_id:
        raise KaizenDenied(
            "DENIED_WORKFLOW_REJECTED",
            {"endpoint": url, "response": resp, "required_action": "ComfyUI did not return a prompt_id"},
            exit_code=2,
        )
    return str(prompt_id)
def wait(url: str, prompt_id: str, *, timeout: float = 300.0) -> dict[str, Any]:
    """Polls `/history/{prompt_id}` every ~1s until an entry appears or `timeout`; raises DENIED_RUN_TIMEOUT on deadline; per-poll HTTP timeout is 15s (independent of the outer deadline)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            history = _http_json(f"{url}/history/{prompt_id}", timeout=_POLL_TIMEOUT)
        except KaizenDenied:
            raise
        except Exception as error:  # noqa: BLE001
            raise _backend_unreachable(url, error) from error
        entry = history.get(prompt_id) if isinstance(history, dict) else None
        if entry:
            return entry
        time.sleep(1.0)
    raise KaizenDenied(
        "DENIED_RUN_TIMEOUT",
        {"prompt_id": prompt_id, "timeout_s": timeout, "required_action": "raise --timeout or check the ComfyUI queue"},
        exit_code=1,
    )
def fetch_outputs(url: str, entry: dict[str, Any], dest_dir: Path, *, timeout: float = 120.0) -> list[Path]:
    """Fetch every file reference in the run's outputs, whatever the output key.

    Node packs emit outputs under arbitrary keys ("images", "gifs", "audio", "video",
    "3d", ...); anything shaped ``{filename, subfolder?, type?}`` is fetchable via ``/view``,
    so collect by shape, not by key name."""
    saved: list[Path] = []
    used_names: set[str] = set()
    outputs = entry.get("outputs", {}) if isinstance(entry, dict) else {}
    for node_output in outputs.values():
        if not isinstance(node_output, dict):
            continue
        for output_key, refs in node_output.items():
            if not isinstance(refs, list):
                continue
            for ref in refs:
                if not isinstance(ref, dict) or not ref.get("filename"):
                    continue
                filename = str(ref["filename"])
                query = urllib.parse.urlencode(
                    {"filename": filename, "subfolder": ref.get("subfolder", ""), "type": ref.get("type", "output")}
                )
                data = _http_bytes(f"{url}/view?{query}", timeout=timeout)
                basename = Path(filename).name
                candidate = basename
                suffix = 1
                while candidate.casefold() in used_names:
                    candidate = f"{output_key}-{suffix}-{basename}"
                    suffix += 1
                used_names.add(candidate.casefold())
                target = dest_dir / candidate
                target.write_bytes(data)
                saved.append(target)
    return saved
def _insert_artifact(conn: Any, *, artifact_id: str, created: str, task_id: str | None, kind: str, path: Path, summary: str, is_test: int = 0) -> None:
    """Inserts one `artifacts` row; hashes the file if present (sha256+bytes), else nulls; stores repo-relative path; empty body. Idempotency/caller-transaction expectation (must run inside `write_tx`)."""
    from ..legacy_test_rows import reject_legacy_test_write

    is_test = reject_legacy_test_write(is_test)
    sha = file_sha256(path) if path.is_file() else None
    size = path.stat().st_size if path.is_file() else None
    rel = repo_relative(path)
    content_hash = utc_text_hash({"id": artifact_id, "path": rel, "sha256": sha})
    conn.execute(
        "INSERT INTO artifacts (id, created_at, task_id, kind, path, sha256, bytes, summary, body, content_hash, is_test) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (artifact_id, created, task_id, kind, rel, sha, size, summary, "", content_hash, is_test),
    )
def run_workflow(args: Any) -> dict[str, Any]:
    """Y1: submit + record a reproducible ComfyUI run (or `--dry-run` to record without a server)."""
    from ..legacy_test_rows import product_row_flag

    product_row_flag(args)
    url = _endpoint(args)
    dry_run = bool(getattr(args, "dry_run", False))
    validate = bool(getattr(args, "validate", False))
    if dry_run and validate:
        raise KaizenDenied("DENIED_FLAG_CONFLICT", {"required_action": "--validate needs a live server; drop --dry-run"}, exit_code=2)
    workflow = _load_workflow(args)
    workflow_hash = utc_text_hash(workflow)
    template = _slug(getattr(args, "template", None) or "default")
    seed, models = _extract_run_meta(workflow)

    summary = _text_arg(args, "summary", f"ComfyUI run ({template}).")
    assert_redacted({"summary": summary, "template": template})
    validate_text_fields({"summary": summary, "body": ""})

    run_id = new_id("gr")
    created = now()
    dest_dir = GENERATED_ROOT / template
    dest_dir.mkdir(parents=True, exist_ok=True)

    # Store the workflow itself as a replayable artifact (so Y4 can re-submit it).
    workflow_artifact_id = new_id("a")
    workflow_path = dest_dir / f"{run_id}-workflow.json"
    workflow_path.write_text(json.dumps(workflow, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    prompt_id: str | None = None
    status = "queued"
    latency_ms: int | None = None
    output_paths: list[Path] = []
    runtime_profile: str | None = None

    if not dry_run:
        stats = probe(url, timeout=_timeout_arg(args, "probe_timeout", _PROBE_TIMEOUT))
        system = stats.get("system", {}) if isinstance(stats, dict) else {}
        runtime_profile = f"comfyui={system.get('comfyui_version')};python={system.get('python_version')}"
        if validate:
            validate_workflow(url, workflow)
        started = time.monotonic()
        prompt_id = submit(url, workflow, uuid.uuid4().hex, timeout=_SUBMIT_TIMEOUT)
        entry = wait(url, prompt_id, timeout=_timeout_arg(args, "timeout", 300.0))
        output_paths = fetch_outputs(url, entry, dest_dir, timeout=_FETCH_TIMEOUT)
        latency_ms = int((time.monotonic() - started) * 1000)
        run_status = (entry.get("status") or {}).get("status_str") if isinstance(entry.get("status"), dict) else None
        status = "failed" if run_status == "error" else ("completed" if output_paths else "completed_no_output")

    route = getattr(args, "route", None) or "api"
    from kaizen_components.comfyui_workflows.record_ops import _record_run

    return _record_run(
        args=args, url=url, workflow_hash=workflow_hash, template=template, status=status,
        prompt_id=prompt_id, output_paths=output_paths, latency_ms=latency_ms, seed=seed, models=models,
        dest_dir=dest_dir, workflow_path=workflow_path, workflow_artifact_id=workflow_artifact_id,
        run_id=run_id, created=created, summary=summary, route=route, runtime_profile=runtime_profile,
    )
