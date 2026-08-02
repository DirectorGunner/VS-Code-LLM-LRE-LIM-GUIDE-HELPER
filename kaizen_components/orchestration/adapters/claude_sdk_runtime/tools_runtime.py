"""Bounded ClaudeSdkAdapter implementation fragment."""

from __future__ import annotations

from ..claude_sdk_support import (
    DENIED_TOOL_UNSUPPORTED,
    DENIED_WORKER_OVERSIZE,
    DENIED_WORKER_PROTOCOL,
    DENIED_WORKFLOW_UNAVAILABLE,
    DENIED_WORKSPACE_RECOVERY_REQUIRED,
    TOOL_NAMES,
    WORKER_DIED,
    ClaudeSdkAdapterError,
    Mapping,
    Path,
    TurnResult,
    WorkerProtocolError,
    _CLOSE_TIMEOUT_SECONDS,
    _public_value,
    hashlib,
    normalize_apply_evidence,
    os,
    resolve_broker_result,
    secrets,
    subprocess,
    threading,
    validate_reference,
)


class ClaudeSdkAdapterToolsRuntimePart:

    def _authorize_tool_callback(
        self,
        name: str,
        args: Mapping[str, Any],
        call_id: str,
        phase: str,
        turn_id: str,
        original_model_io_id: str,
    ) -> dict[str, Any]:
        """Authorize Workflow explicitly; structurally admit Kaizen MCP callbacks whose effect remains gateway-owned."""

        if name == "Workflow":
            callback = self._workflow_authorizer
            if callback is None:
                return {"status": "DENIED", "code": DENIED_WORKFLOW_UNAVAILABLE, "decision": "deny"}
            try:
                value = callback({
                    "name": name,
                    "input": dict(args),
                    "call_id": call_id,
                    "phase": phase,
                    "turn_id": turn_id,
                    "original_model_io_id": original_model_io_id,
                })
            except Exception:
                value = None
            if isinstance(value, Mapping) and value.get("status") == "OK" and value.get("decision") == "allow":
                return {"status": "OK", "decision": "allow"}
            code = value.get("code") if isinstance(value, Mapping) and isinstance(value.get("code"), str) else DENIED_WORKFLOW_UNAVAILABLE
            return {"status": "DENIED", "code": code, "decision": "deny"}
        if name in TOOL_NAMES:
            return {"status": "OK", "decision": "allow"}
        return {"status": "DENIED", "code": DENIED_TOOL_UNSUPPORTED, "decision": "deny"}

    def _execute_kaizen_tool(
        self,
        name: str,
        args: Mapping[str, Any],
        call_id: str,
        turn_id: str,
        original_model_io_id: str,
    ) -> tuple[dict[str, Any], str | None]:
        """Execute only an exact Kaizen MCP tool through the existing gateway authority."""

        if name not in TOOL_NAMES or self._gateway is None:
            return {"status": "DENIED", "code": DENIED_TOOL_UNSUPPORTED, "fatal": True}, None
        selected = dict(args)
        source_revision_id: str | None = None
        if self._audit_gate is not None:
            request = {
                "request_type": "tool_approval",
                "correlation_id": f"audit:{call_id}",
                "summary": f"Review Claude {name}",
                "body": {
                    "audit_output": True,
                    "tool": name,
                    "call_id": call_id,
                    "callback": "tool",
                    "original_model_io_id": original_model_io_id,
                },
            }
            resolved = resolve_broker_result(self._audit_gate, request)
            if resolved.decision != "approved":
                return {"status": "DENIED", "code": "DENIED_APPROVAL_BODY_INVALID", "fatal": False}, None
            if resolved.updated_input is not None:
                selected = dict(resolved.updated_input)
            candidate_revision = getattr(resolved, "source_revision_id", None)
            if candidate_revision is not None and not isinstance(candidate_revision, str):
                return {"status": "DENIED", "code": "DENIED_APPROVAL_BODY_INVALID", "fatal": True}, None
            source_revision_id = candidate_revision
        try:
            execute = getattr(self._gateway, "execute", None)
            if callable(execute):
                from ... import policy
                from ...tool_gateway import ToolContext

                value = execute(
                    name,
                    selected,
                    ToolContext(policy.Actor("claude", self._session_id or "unbound", 0, turn_id), 0, call_id),
                )
            else:
                value = self._gateway.invoke(name, selected, correlation_id=call_id)
            payload = dict(value) if isinstance(value, Mapping) else {
                "status": "DENIED", "code": DENIED_TOOL_UNSUPPORTED, "fatal": True,
            }
            return payload, source_revision_id
        except Exception:
            return {"status": "DENIED", "code": DENIED_TOOL_UNSUPPORTED, "fatal": True}, source_revision_id

    def _terminalize_tool_failure(self, turn_id: str, code: str) -> None:
        """Make a fatal governed tool result authoritative before later worker output can race it."""

        with self._state_lock:
            if self._active_turn != turn_id:
                return
            self._fatal_code = code
            if self._turn_result is None:
                self._turn_result = TurnResult(
                    "FAILED", vendor_turn_id=turn_id, error_code=code, fatal=True,
                )
            self._turn_done.set()

    def _worker_failed(self, code: str, field: Any = None) -> None:
        """Terminalize adapter state, disconnect workflows, and fan failure out through the worker client."""

        if not self._cancel_gateway_tools():
            code = DENIED_WORKSPACE_RECOVERY_REQUIRED
        with self._state_lock:
            active_turn = self._active_turn
            staged_relaunch = self._workflow_relaunch_stage
            active_relaunch = self._workflow_relaunch_active
            self._workflow_relaunch_stage = None
            self._workflow_relaunch_active = None
            self._fatal_code = code
            if self._active_turn is not None and self._turn_result is None:
                self._turn_result = TurnResult("FAILED", vendor_turn_id=self._active_turn,
                                               error_code=code, fatal=True)
            self._model_io_journal.clear_inbound()
            self._sdk_messages.clear()
            self._turn_done.set()
        if isinstance(staged_relaunch, Mapping) and not self._settle_workflow_relaunch_stage(staged_relaunch):
            code = DENIED_WORKSPACE_RECOVERY_REQUIRED
        if isinstance(active_relaunch, Mapping):
            self._fail_workflow_relaunch_stage(active_relaunch, code)
            if active_relaunch.get("intent_accepted") is not True \
                    and not self._settle_workflow_relaunch_stage(active_relaunch):
                code = DENIED_WORKSPACE_RECOVERY_REQUIRED
        if active_turn is not None:
            try:
                self._settle_turn_outbound(active_turn, "uncertain")
            except ClaudeSdkAdapterError:
                pass
        for occurrence in self._workflow_projection.disconnect():
            self._publish_workflow(occurrence)
        self._worker_client.notify_failure(code, field)

    def _read_runtime_reference(self, raw: Any, *, maximum: int) -> str:
        """Runtime-root containment + per-component symlink/reparse guard + size + sha256 verify; UTF-8 text. Security-critical."""
        reference = validate_reference(raw)
        if reference["root"] != "runtime" or reference["bytes"] > maximum:
            raise WorkerProtocolError(DENIED_WORKER_OVERSIZE, "reference")
        path = self._resolve_runtime_reference_path(reference["path"])
        content = path.read_bytes()
        if len(content) != reference["bytes"] or hashlib.sha256(content).hexdigest() != reference["sha256"]:
            raise WorkerProtocolError(field="reference.sha256")
        return content.decode("utf-8")

    def _discard_runtime_reference(self, raw: Any) -> None:
        reference = validate_reference(raw)
        if reference["root"] != "runtime":
            raise WorkerProtocolError(field="reference.root")
        target = self._resolve_runtime_reference_path(reference["path"])
        target.unlink()

    def _resolve_runtime_reference_path(self, relative_path: str) -> Path:
        """Resolve an in-runtime path only after rejecting every symlink/reparse component."""
        root = self._session_runtime_root()
        current = root
        for part in Path(relative_path).parts:
            current = current / part
            if current.is_symlink() or bool(getattr(os.lstat(current), "st_file_attributes", 0) & 0x400):
                raise WorkerProtocolError(field="reference.path")
        target = (root / relative_path).resolve(strict=True)
        target.relative_to(root)
        return target

    def _drain_stderr(self) -> None:
        child = self._child
        stream = child.process.stderr if child is not None else None
        if stream is None:
            return
        # This reader thread is the sole writer; close/kill reads only after joining it.
        for line in stream:
            self._stderr_bytes = min(64 * 1024 + 1, self._stderr_bytes + len(line.encode("utf-8")))
        if self._stderr_bytes:
            self._logger(f"Claude worker stderr suppressed ({min(self._stderr_bytes, 64 * 1024)} bytes)")

    def _session_runtime_root(self, *, create: bool = False) -> Path:
        raw = getattr(self, "_kaizen_vendor_runtime", None)
        root = Path(raw).resolve() if raw else None
        if root is None:
            workspace = self._workspace_root
            if workspace is None:
                raise ClaudeSdkAdapterError(DENIED_WORKER_PROTOCOL, required_action="bind a D-only runtime root")
            runtime = self._runtime_root or workspace
            root = (runtime / "AI" / "runtime" / "orchestration" / "runtime" / "claude-worker-test").resolve()
        if create:
            root.mkdir(parents=True, exist_ok=True)
        elif not root.is_dir() or root.is_symlink():
            raise WorkerProtocolError(field="reference.path")
        return root

    def _stage_binary_artifact(self, category: str, content: bytes, **metadata: Any) -> dict[str, Any]:
        """Stage only a content-addressed image artifact; textual model-I/O must use the journal."""
        if category not in {"attachments", "capability"} or metadata.get("media_type") not in {
            "image/png", "image/jpeg", "image/webp", "image/gif",
        }:
            raise ClaudeSdkAdapterError(
                DENIED_WORKER_PROTOCOL,
                required_action="store textual model-I/O in Turso and stage only binary image artifacts",
            )
        digest = hashlib.sha256(content).hexdigest()
        root = self._session_runtime_root(create=True)
        directory = root / category
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / digest
        if target.parent != directory:
            raise ClaudeSdkAdapterError(DENIED_WORKER_PROTOCOL, required_action="repair runtime containment")
        if target.exists():
            landed = target.read_bytes()
            if hashlib.sha256(landed).hexdigest() != digest:
                raise ClaudeSdkAdapterError(DENIED_WORKER_PROTOCOL, required_action="repair corrupt runtime input")
        else:
            partial = directory / f".{digest}.{secrets.token_hex(8)}.part"
            with partial.open("xb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(partial, target)
        value = {"root": "runtime", "path": f"{category}/{digest}", "sha256": digest, "bytes": len(content)}
        value.update(metadata)
        return value

    def _consume_attachments(self) -> list[dict[str, Any]]:
        with self._state_lock:
            value, self._next_attachments = self._next_attachments, []
            return value

    def _wait_or_kill(self, timeout: float) -> bool:
        child = self._child
        if child is None:
            return True
        try:
            child.process.wait(timeout=timeout)
            child.release()
            self._close_child_streams(child)
            self._child = None
            return True
        except subprocess.TimeoutExpired:
            return self._kill_tree()

    def _kill_tree(self) -> bool:
        child = self._child
        if child is None:
            return True
        try:
            child.kill_tree(timeout=_public_value("_CLOSE_TIMEOUT_SECONDS", _CLOSE_TIMEOUT_SECONDS))
            proven = child.poll() is not None
        except Exception:
            proven = False
        if proven:
            self._close_child_streams(child)
            self._child = None
        return proven

    def _close_child_streams(self, child: children.OwnedChild) -> None:
        current = threading.current_thread()
        for thread in (self._reader, self._stderr_reader):
            if thread is not None and thread is not current:
                thread.join(timeout=1.0)
        for stream in (child.process.stdin, child.process.stdout, child.process.stderr):
            if stream is not None and not stream.closed:
                try:
                    stream.close()
                except OSError:
                    pass

    def _terminate_unproven(self) -> None:
        if not self._kill_tree():
            with self._state_lock:
                self._fatal_code = WORKER_DIED

    @staticmethod
    def _safe_tool_metadata(body: Mapping[str, Any]) -> dict[str, Any]:
        value = {
            key: body[key]
            for key in ("name", "tool_call_id", "call_id", "status", "code")
            if key in body
        }
        tool_input = body.get("input")
        if body.get("name") == "kaizen_run_process" and isinstance(tool_input, Mapping):
            for key in ("executable", "argv", "cwd", "timeout_ms"):
                if key in tool_input:
                    value[key] = tool_input[key]
        elif body.get("name") == "kaizen_read_file" and isinstance(tool_input, Mapping):
            # Durable proof may retain the governed workspace-relative locator and numeric bounds,
            # never the file bytes returned to the model.
            for key in ("path", "start_line", "end_line", "max_bytes"):
                if key in tool_input:
                    value[key] = tool_input[key]
        return value

    @staticmethod
    def _safe_tool_result_metadata(result: Mapping[str, Any]) -> dict[str, Any]:
        nested = result.get("result")
        source = nested if isinstance(nested, Mapping) else result
        safe = {
            key: source[key]
            for key in (
                "exit_code", "timed_out", "truncated", "effects_unknown", "policy_decision",
                "applied", "change_count", "executor_status",
            )
            if key in source
        }
        for key in ("path", "sha256", "start_line", "end_line", "total_lines"):
            if key in source:
                safe[key] = source[key]
        stdout = source.get("stdout")
        if isinstance(stdout, str):
            encoded = stdout.encode("utf-8")
            safe.update({"stdout_sha256": hashlib.sha256(encoded).hexdigest(), "stdout_bytes": len(encoded)})
        safe.update(normalize_apply_evidence(source))
        return safe

    def _emit(self, event_kind: str, marker: str, *, summary: str,
              correlation_id: str | None = None, payload: Mapping[str, Any] | None = None,
              code: str | None = None, persistence_required: bool = False) -> None:
        event: dict[str, Any] = {"event_kind": event_kind, "marker": marker, "summary": summary,
                                "payload": dict(payload or {})}
        if correlation_id is not None:
            event["correlation_id"] = correlation_id
        if code is not None:
            event["code"] = code
        if persistence_required:
            event["persistence_required"] = True
        try:
            self._recorder(event)
        except Exception:
            self._logger("Claude SDK recorder failure")
            if persistence_required:
                raise RuntimeError("critical recorder failure") from None


