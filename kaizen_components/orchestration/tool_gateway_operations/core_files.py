"""Bounded ToolGateway implementation fragment."""

from __future__ import annotations

from typing import Any, Callable, Sequence, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..tool_gateway_support import (
    LIST_FILES,
    PROPOSE_CHANGES,
    READ_CHUNK_BYTES,
    READ_FILE,
    READ_MAX_BYTES,
    READ_MAX_LINES,
    RUN_PROCESS,
    SEARCH_TEXT,
    STRUCTURED_OUTPUT_MAX_BYTES,
    BrokerApprovalResult,
    Mapping,
    Path,
    ToolGatewayError,
    _ActiveProcess,
    _BrokerOutcome,
    _CONTROL_OK,
    _FATAL_APPROVAL_CODES,
    check_mutation_guard,
    children,
    codecs,
    hashlib,
    normalize_apply_evidence,
    os,
    policy,
    resolve_broker_result,
    stat,
    threading,
    time,
    ApprovalBroker,
    OwnedSpawner,
    PolicyDecider,
    ProposalExecutor,
    ToolContext,
)
from ...paths import DATA_ROOT

if TYPE_CHECKING:
    from kaizen_components.orchestration.tool_gateway_shared import ToolGatewayShared
else:
    ToolGatewayShared = object


class ToolGatewayCoreFilesPart(ToolGatewayShared):
    """Five bounded Kaizen tools with injectable authority and execution collaborators."""

    def __init__(
        self,
        workspace_root: str | Path,
        *,
        data_root: str | Path | None = None,
        decide: PolicyDecider,
        approval_broker: ApprovalBroker | None = None,
        mutation_guard: Callable[[Any], Mapping[str, Any] | None] | None = None,
        proposal_executor: ProposalExecutor | None = None,
        recovery_callback_factory: Callable[
            [], Callable[[Mapping[str, Any] | None], bool] | None
        ] | None = None,
        spawner: OwnedSpawner = children.spawn_owned,
    ) -> None:
        self.workspace_root = Path(os.path.abspath(workspace_root))
        if not self.workspace_root.is_dir() or self._is_reparse(self.workspace_root):
            raise ValueError("workspace root must be a non-reparse directory")
        # The project data root whose runtime folder holds the process home; the workspace is read and
        # searched, never given a runtime folder.
        self.data_root = Path(os.path.abspath(data_root)) if data_root is not None else DATA_ROOT
        self._decide = decide
        self._approval_broker = approval_broker
        self._mutation_guard = mutation_guard
        self._proposal_executor = proposal_executor
        self._recovery_callback_factory = recovery_callback_factory
        self._spawner = spawner
        self._active_lock = threading.RLock()
        self._cancel_lock = threading.Lock()
        self._active_processes: dict[int, _ActiveProcess] = {}

    def _register_process(self, child: children.OwnedChild) -> _ActiveProcess:
        active = _ActiveProcess(child=child, owner_thread_id=threading.get_ident())
        with self._active_lock:
            self._active_processes[id(child)] = active
        return active

    def _complete_process(self, active: _ActiveProcess, *, termination_proven: bool) -> None:
        active.done.set()
        if termination_proven:
            with self._active_lock:
                self._active_processes.pop(id(active.child), None)

    @staticmethod
    def _close_process_streams(child: children.OwnedChild) -> None:
        for stream in (child.process.stdin, child.process.stdout, child.process.stderr):
            if stream is not None and not getattr(stream, "closed", True):
                try:
                    stream.close()
                except OSError:
                    pass

    def cancel_active_processes(self, timeout: float = 5.0) -> dict[str, Any]:
        """Cancel and join all governed process tools; uncertainty remains registered fail-closed."""

        with self._cancel_lock:
            deadline = time.monotonic() + max(0.0, timeout)
            with self._active_lock:
                active = list(self._active_processes.values())
            proven = True
            for item in active:
                item.canceled.set()
                remaining = max(0.0, deadline - time.monotonic())
                try:
                    item.child.kill_tree(timeout=remaining)
                except Exception:
                    proven = False
            current = threading.get_ident()
            for item in active:
                if item.owner_thread_id != current:
                    item.done.wait(max(0.0, deadline - time.monotonic()))
                stopped = item.child.poll() is not None
                joined = item.done.is_set() or item.owner_thread_id == current
                proven = proven and stopped and joined
                if stopped and joined:
                    with self._active_lock:
                        self._active_processes.pop(id(item.child), None)
            with self._active_lock:
                remaining_count = len(self._active_processes)
        return {
            "termination_proven": proven and remaining_count == 0,
            "active_count": remaining_count,
        }

    def close(self) -> bool:
        """Release proposal-owned path authority after permanent adapter teardown."""

        close = getattr(self._proposal_executor, "close", None)
        if not callable(close):
            return True
        try:
            close()
            return True
        except Exception:
            return False

    def execute(self, name: str, args: Any, context: ToolContext) -> dict[str, Any]:
        """Validate and execute one model-requested tool without leaking raw exceptions."""

        try:
            if name == READ_FILE:
                result = self._read_file(args, context)
            elif name == LIST_FILES:
                result = self._list_files(args, context)
            elif name == SEARCH_TEXT:
                result = self._search_text(args, context)
            elif name == RUN_PROCESS:
                result = self._run_process(args, context)
            elif name == PROPOSE_CHANGES:
                result = self._propose_changes(args, context)
            else:
                raise ToolGatewayError("DENIED_TOOL_UNKNOWN", required_action=word('runtime.orchestration.required_action.use_advertised_tool'))
            if name == PROPOSE_CHANGES:
                result = {**result, **normalize_apply_evidence(result)}
            return {"status": "OK", "tool": name, "fatal": False, "result": result}
        except ToolGatewayError as error:
            payload = error.payload(name)
            if name == PROPOSE_CHANGES:
                payload.update(normalize_apply_evidence(payload))
            return payload
        except Exception:  # noqa: BLE001 (provider-facing tool failures never expose exception text)
            return ToolGatewayError(
                "ERROR_TOOL_GATEWAY",
                fatal=True,
                status="ERROR",
                required_action=word('runtime.orchestration.required_action.stop_turn_inspect_tool'),
            ).payload(name)

    # -- common validation and policy ------------------------------------------------------

    @staticmethod
    def _mapping(value: Any) -> dict[str, Any]:
        if not isinstance(value, Mapping):
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        return dict(value)

    @staticmethod
    def _exact_keys(value: Mapping[str, Any], allowed: set[str], required: set[str] | frozenset[str] = frozenset()) -> None:
        if set(value) - allowed or not required.issubset(value):
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")

    @staticmethod
    def _bounded_int(value: Any, default: int, minimum: int, maximum: int) -> int:
        if value is None:
            return default
        if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        return value

    @staticmethod
    def _is_reparse(path: Path) -> bool:
        try:
            info = path.lstat()
        except OSError:
            return False
        return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & 0x400)

    def _path(self, raw: Any, *, allow_missing: bool = False) -> tuple[str, Path]:
        if not isinstance(raw, str) or not raw or len(raw) > 1_024 or "\x00" in raw:
            raise ToolGatewayError("DENIED_TOOL_PATH_INVALID")
        relative = Path(raw)
        if relative.is_absolute() or any(part == ".." for part in relative.parts):
            raise ToolGatewayError("DENIED_TOOL_PATH_INVALID")
        candidate = self.workspace_root.joinpath(relative)
        current = self.workspace_root
        for component in relative.parts:
            if component in ("", "."):
                continue
            current = current / component
            if self._is_reparse(current):
                raise ToolGatewayError("DENIED_TOOL_PATH_REPARSE")
        try:
            resolved = candidate.resolve(strict=not allow_missing)
            resolved.relative_to(self.workspace_root)
        except (OSError, ValueError):
            raise ToolGatewayError("DENIED_TOOL_PATH_INVALID") from None
        normalized = resolved.relative_to(self.workspace_root).as_posix()
        return normalized if normalized else ".", resolved

    @staticmethod
    def _text(content: bytes, *, code: str = "DENIED_TOOL_BINARY") -> str:
        if b"\x00" in content:
            raise ToolGatewayError(code)
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            raise ToolGatewayError(code) from None
        if any(ord(char) < 32 and ord(char) not in _CONTROL_OK for char in text):
            raise ToolGatewayError(code)
        return text

    def _action(
        self,
        context: ToolContext,
        verb: str,
        *,
        targets: Sequence[str] = (),
        command: str | None = None,
        tool: str,
    ) -> policy.RequestedAction:
        return policy.RequestedAction(
            actor=context.actor,
            verb=verb,
            targets=tuple(targets),
            command=command,
            raw={"cwd": str(self.workspace_root), "tool": tool, "tool_call_id": context.tool_call_id},
        )

    @staticmethod
    def _bounded_items(items: Sequence[Mapping[str, Any]], maximum: int) -> tuple[list[dict[str, Any]], bool]:
        selected: list[dict[str, Any]] = []
        used = 2  # enclosing JSON array
        for item in items[:maximum]:
            clean = dict(item)
            encoded = json_text(clean, sort_keys=True, separators=(",", ":")).encode("utf-8")
            if used + len(encoded) + (1 if selected else 0) > STRUCTURED_OUTPUT_MAX_BYTES:
                return selected, True
            selected.append(clean)
            used += len(encoded) + (1 if len(selected) > 1 else 0)
        return selected, len(items) > len(selected)

    def _decision(self, action: policy.RequestedAction, context: ToolContext) -> policy.Decision:
        try:
            decision = self._decide(action, context.current_epoch)
        except Exception:
            raise ToolGatewayError(
                "ERROR_TOOL_POLICY",
                fatal=True,
                status="ERROR",
                required_action=word('runtime.orchestration.required_action.stop_turn_repair_policy'),
            ) from None
        if not isinstance(decision, policy.Decision) or decision.result not in (policy.ALLOW, policy.ASK, policy.DENY):
            raise ToolGatewayError("ERROR_TOOL_POLICY", fatal=True, status="ERROR")
        if decision.result == policy.DENY:
            raise ToolGatewayError(
                decision.invariant_id or decision.rule_id or "DENIED_TOOL_POLICY",
                required_action=word('runtime.orchestration.required_action.choose_action_permitted_frozen'),
            )
        return decision

    def _broker(self, request: Mapping[str, Any]) -> _BrokerOutcome:
        """Invoke the durable approval broker exactly once; normalize legacy strings, typed BrokerApprovalResult, and `{decision,code,fatal}` mappings into a fail-closed _BrokerOutcome; any off-contract shape -> denied (DENIED_APPROVAL_BODY_INVALID, fatal). Codes in _FATAL_APPROVAL_CODES or explicit fatal=True terminalize the turn."""
        if self._approval_broker is None:
            return _BrokerOutcome(BrokerApprovalResult("denied"), "ERROR_TOOL_APPROVAL_TRANSPORT", True)
        try:
            raw = self._approval_broker(dict(request))
        except Exception:
            return _BrokerOutcome(BrokerApprovalResult("denied"), "ERROR_TOOL_APPROVAL_TRANSPORT", True)
        if isinstance(raw, Mapping) and not isinstance(raw, BrokerApprovalResult):
            decision = raw.get("decision")
            code = raw.get("code")
            if decision == "denied" and isinstance(code, str):
                return _BrokerOutcome(
                    BrokerApprovalResult("denied"),
                    code,
                    bool(raw.get("fatal")) or code in _FATAL_APPROVAL_CODES,
                )
            return _BrokerOutcome(BrokerApprovalResult("denied"), "DENIED_APPROVAL_BODY_INVALID", True)
        if raw not in ("approved", "denied") and not isinstance(raw, BrokerApprovalResult):
            return _BrokerOutcome(BrokerApprovalResult("denied"), "DENIED_APPROVAL_BODY_INVALID", True)
        normalized = resolve_broker_result(lambda _request: raw, request)
        return _BrokerOutcome(normalized, None, False)

    @staticmethod
    def _broker_denial(outcome: _BrokerOutcome) -> None:
        if outcome.result.decision == "approved":
            return
        if outcome.fatal:
            raise ToolGatewayError(
                outcome.code or "ERROR_TOOL_APPROVAL_TRANSPORT",
                fatal=True,
                required_action=word('runtime.orchestration.required_action.stop_turn_refresh_approval'),
            )
        raise ToolGatewayError(
            outcome.code or "DENIED_TOOL_REJECTED",
            fatal=False,
            required_action=word('runtime.orchestration.required_action.respect_rejection_choose_another'),
        )

    def _mutation_denial(self, action: policy.RequestedAction) -> None:
        denial = check_mutation_guard(self._mutation_guard, action)
        if denial is not None:
            raise ToolGatewayError(
                str(denial.get("code") or "DENIED_WORKSPACE_RECOVERY_REQUIRED"),
                fatal=True,
                retryable=bool(denial.get("retryable")),
                required_action=str(denial.get("required_action") or "reconcile the workspace writer"),
            )

    # -- read/list/search ------------------------------------------------------------------

    def _read_file(self, raw_args: Any, context: ToolContext) -> dict[str, Any]:
        args = self._mapping(raw_args)
        self._exact_keys(args, {"path", "start_line", "end_line", "max_bytes"}, {"path"})
        relative, target = self._path(args["path"])
        if not target.is_file() or self._is_reparse(target):
            raise ToolGatewayError("DENIED_TOOL_PATH_INVALID")
        self._decision(self._action(context, "file_read", targets=(relative,), tool=READ_FILE), context)
        max_bytes = self._bounded_int(args.get("max_bytes"), READ_MAX_BYTES, 1, READ_MAX_BYTES)
        start = self._positive_int(args.get("start_line"), 1)
        raw_end = args.get("end_line")
        requested_end = self._positive_int(raw_end, start + READ_MAX_LINES - 1)
        if requested_end < start:
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        if requested_end - start + 1 > READ_MAX_LINES:
            raise ToolGatewayError("DENIED_TOOL_TOO_LARGE")
        selected, total_lines, digest = self._stream_text_range(
            target,
            start_line=start,
            end_line=requested_end,
            max_bytes=max_bytes,
        )
        if start > max(1, total_lines) or raw_end is not None and requested_end > total_lines:
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        end = requested_end if raw_end is not None else min(total_lines, requested_end)
        if total_lines == 0:
            end = 0
        return {
            "path": relative,
            "sha256": digest,
            "text": selected,
            "start_line": start,
            "end_line": end,
            "total_lines": total_lines,
            "truncated": bool(total_lines and (start != 1 or end != total_lines)),
        }

    @staticmethod
    def _positive_int(value: Any, default: int) -> int:
        if value is None:
            return default
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        return value

    def _stream_text_range(
        self,
        target: Path,
        *,
        start_line: int,
        end_line: int,
        max_bytes: int,
    ) -> tuple[str, int, str]:
        """Validate/hash the whole regular UTF-8 file while retaining only the requested bounded range."""

        digest = hashlib.sha256()
        selected = bytearray()
        decoder = codecs.getincrementaldecoder("utf-8")("strict")
        line_number = 1
        completed_lines = 0
        current_has_content = False
        pending_cr = False
        split_characters = frozenset(("\n", "\x85", "\u2028", "\u2029"))

        def append_selected(character: str) -> None:
            if not start_line <= line_number <= end_line:
                return
            encoded = character.encode("utf-8")
            if len(selected) + len(encoded) > max_bytes:
                raise ToolGatewayError("DENIED_TOOL_TOO_LARGE")
            selected.extend(encoded)

        def finish_line() -> None:
            nonlocal line_number, completed_lines, current_has_content
            completed_lines += 1
            line_number += 1
            current_has_content = False

        def consume(text: str) -> None:
            nonlocal current_has_content, pending_cr
            for character in text:
                codepoint = ord(character)
                if codepoint < 32 and codepoint not in _CONTROL_OK:
                    raise ToolGatewayError("DENIED_TOOL_BINARY")
                if pending_cr:
                    if character == "\n":
                        append_selected(character)
                        finish_line()
                        pending_cr = False
                        continue
                    finish_line()
                    pending_cr = False
                append_selected(character)
                current_has_content = True
                if character == "\r":
                    pending_cr = True
                elif character in split_characters:
                    finish_line()

        try:
            before_path = os.lstat(target)
            if stat.S_ISLNK(before_path.st_mode) or not stat.S_ISREG(before_path.st_mode) \
                    or bool(getattr(before_path, "st_file_attributes", 0) & 0x400):
                raise ToolGatewayError("DENIED_TOOL_PATH_REPARSE")
            with target.open("rb") as handle:
                before = os.fstat(handle.fileno())
                while True:
                    chunk = handle.read(READ_CHUNK_BYTES)
                    if not chunk:
                        break
                    digest.update(chunk)
                    consume(decoder.decode(chunk, final=False))
                consume(decoder.decode(b"", final=True))
                after = os.fstat(handle.fileno())
        except ToolGatewayError:
            raise
        except UnicodeDecodeError:
            raise ToolGatewayError("DENIED_TOOL_BINARY") from None
        except OSError:
            raise ToolGatewayError("DENIED_TOOL_READ_FAILED") from None
        identity_before = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
        identity_after = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
        if identity_before != identity_after:
            raise ToolGatewayError("DENIED_TOOL_READ_FAILED")
        if pending_cr:
            finish_line()
        elif current_has_content:
            finish_line()
        return selected.decode("utf-8"), completed_lines, digest.hexdigest()

