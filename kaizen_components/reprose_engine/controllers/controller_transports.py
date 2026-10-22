"""Execute structured supervisory calls using the existing contained provider transports."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from kaizen_components.paths import shown_error
from kaizen_components.json_text import json_text
from ..provider_executable import ProviderExecutableError, resolve_claude
from ..monitor.contained_io import same_identity
from ..monitor.controller_publication_guard import held_directory_guard
from ..runners import codex_runner as codex_support
from ..runners.codex_windows_cleanup import delete_owned_child
from ..runners.provider_process import run_provider
from ..runners.provider_process_jobs import ProviderInvocationError
from .controller_decisions import ControllerDecisionError, DECISION_SCHEMA, MAX_DECISION_BYTES, decode
from .controller_workspace import call_workspace


def executable_for(provider: str) -> str:
    if provider == "claude":
        try:
            return resolve_claude().path
        except ProviderExecutableError as error:
            raise ControllerDecisionError(shown_error(error)) from error
    found = codex_support.CodexRunner._codex_executable()
    if found is None:
        raise ControllerDecisionError(f"the {provider} executable is unavailable on PATH")
    return found


def _capture_error(saved, error: BaseException) -> None:
    if isinstance(error, ProviderInvocationError):
        saved.capture(error.stdout, error.stderr, error.return_code)
    elif type(stdout := getattr(error, "provider_stdout", None)) is bytes \
            and type(stderr := getattr(error, "provider_stderr", None)) is bytes:
        saved.capture(stdout, stderr, getattr(error, "provider_return_code", None))


def _invoke(service, command, scratch, environment, handle, saved):
    try:
        code, stdout, stderr = run_provider(
            command, cwd=str(scratch), env=environment, stdin=handle,
            timeout=service.call_timeout, cancel=service._cancel.is_set, on_lifecycle=service._provider_lifecycle,
        )
    except BaseException as error:
        try:
            _capture_error(saved, error)
        except BaseException as retention:
            error.add_note(f"controller output retention failed: {shown_error(retention)}")
        if not service._provider_absent:
            setattr(error, "cleanup_unproven", True)
        raise
    saved.capture(stdout, stderr, code)
    return code, stdout, stderr


def _claude(service, scratch: Path, prompt: str, saved):
    prompt_path = scratch / "prompt.txt"
    prompt_path.write_bytes(prompt.encode("utf-8"))
    with held_directory_guard(scratch, ()) as directory:
        prompt_identity = directory.entry_stat(prompt_path.name)
    command = [service.executable, "-p", "--safe-mode", "--no-session-persistence",
               "--model", service.model, "--effort", service.effort, "--tools", "",
               "--strict-mcp-config", "--output-format", "json", "--verbose", "--json-schema",
               getattr(service, "response_schema", DECISION_SCHEMA)]
    environment = dict(os.environ)
    environment.pop("CLAUDE_CODE_EFFORT_LEVEL", None)
    environment["CLAUDE_CODE_SKIP_PROMPT_HISTORY"] = "1"
    primary = None
    try:
        with prompt_path.open("rb") as handle:
            code, stdout, _stderr = _invoke(service, command, scratch, environment, handle, saved)
    except BaseException as error:
        primary = error
        raise
    finally:
        if service._provider_absent:
            try:
                with held_directory_guard(scratch, ()) as directory:
                    current = directory.entry_stat(prompt_path.name)
                    if not same_identity(current, prompt_identity):
                        raise ControllerDecisionError("controller prompt identity changed before cleanup")
                    if directory._windows_handle is not None:
                        delete_owned_child(directory._windows_handle, prompt_path.name, prompt_identity)
                    else:
                        os.unlink(prompt_path.name, dir_fd=directory._directory_fd)
            except BaseException as cleanup:
                setattr(cleanup, "cleanup_unproven", True)
                if primary is not None:
                    cleanup.add_note(f"controller also failed: {type(primary).__name__}: {primary}")
                if isinstance(primary, (KeyboardInterrupt, SystemExit)):
                    setattr(primary, "cleanup_unproven", True)
                    primary.add_note(f"controller prompt cleanup failed: {shown_error(cleanup)}")
                    raise primary
                raise
    if code != 0:
        raise ControllerDecisionError(f"Claude controller exited {code}; inspect retained call {saved.call_id}")
    if len(stdout) > 1024 * 1024:
        raise ControllerDecisionError("Claude controller response exceeds its parsing bound")
    value = decode(stdout)
    rows = value if type(value) is list else [value]
    results = [row for row in rows if type(row) is dict and row.get("type") == "result"]
    if not results or results[-1].get("is_error") is True:
        raise ControllerDecisionError("Claude controller returned no successful result")
    result = results[-1]
    structured = result.get("structured_output")
    if structured is None and type(result.get("result")) is str:
        structured = decode(result["result"].encode("utf-8"))
    usage = dict(result["usage"]) if type(result.get("usage")) is dict else {}
    for key in ("total_cost_usd", "duration_api_ms"):
        if type(result.get(key)) in (int, float):
            usage[key] = result[key]
    return structured, usage


def _runtime(scratch: Path, root: Path) -> Any:
    # A stand-in carrying the runner fields the Codex runtime helpers read, typed as they type their runner.
    runtime: Any = SimpleNamespace(scratch=scratch, campaign_root=root, refusal=None, runtime_root=None,
                              runtime_home=None, runtime_temp=None, runtime_identity=None,
                              runtime_scratch_identity=None, runtime_parent_identity=None,
                              runtime_home_identity=None, runtime_temp_identity=None,
                              runtime_creation_started=False, runtime_absence_unproved=False)
    codex_support.CodexRunner._preflight_scratch(runtime)
    codex_support.CodexRunner._validate_scratch_boundary(runtime)
    try:
        codex_support.create_private_runtime(runtime)
    except BaseException as error:
        if isinstance(error, codex_support.CodexRuntimeCleanupError) or getattr(error, "runtime_cleanup_owner", None) is not None:
            setattr(error, "cleanup_unproven", True)
        raise
    return runtime


def _codex(service, scratch: Path, prompt: str, saved):
    runtime = _runtime(scratch, service.campaign_root)
    runtime.executable = service.executable
    primary = None
    try:
        environment = codex_support.CodexRunner._child_environment(runtime)
        with codex_support.held_runtime_launch_lease(runtime) as temporary:
            with codex_support.held_codex_call(temporary, prompt=prompt, schema=getattr(service, "response_schema", DECISION_SCHEMA)) as call:
                # Native help confirms isolation and config exclusion; no tool-free switch was verified.
                # The prompt prohibits tools and tool events are rejected. Read-only execution can still
                # perform reads before that rejection; it cannot authorize campaign mutation.
                command = [*codex_support.CodexRunner._command_prefix(runtime),
                           "exec", "--ignore-user-config", "--cd", str(scratch), "--skip-git-repo-check",
                           "--sandbox", "read-only", "--ephemeral", "--color", "never", "--json",
                           "--output-schema", str(call.schema_path), "--output-last-message", str(call.answer_path),
                           "-m", service.model, "-c", f"model_reasoning_effort={json_text(service.effort)}", "-"]
                try:
                    with call.prompt_reader() as handle:
                        code, stdout, stderr = _invoke(service, command, scratch, environment, handle, saved)
                except BaseException as error:
                    try:
                        raw, state, problem, observed, basis = call.answer_evidence(max_bytes=getattr(service, "response_limit", MAX_DECISION_BYTES))
                        if isinstance(error, ProviderInvocationError):
                            saved.capture(error.stdout, error.stderr, error.return_code, answer=raw, answer_state=state,
                                          answer_problem=problem, answer_observed_bytes=observed, answer_size_basis=basis)
                    except BaseException as retention:
                        error.add_note(f"controller answer retention failed: {shown_error(retention)}")
                    raise
                raw, state, problem, observed, basis = call.answer_evidence(max_bytes=getattr(service, "response_limit", MAX_DECISION_BYTES))
                saved.capture(stdout, stderr, code, answer=raw, answer_state=state, answer_problem=problem,
                              answer_observed_bytes=observed, answer_size_basis=basis)
                if code != 0:
                    raise ControllerDecisionError(f"Codex controller exited {code}; inspect retained call {saved.call_id}")
                if raw is None:
                    raise ControllerDecisionError(f"Codex controller answer unavailable: {problem}")
                for line in stdout.splitlines():
                    if not line.strip():
                        continue
                    event = decode(line)
                    item = event.get("item") if type(event) is dict else None
                    if type(item) is dict and item.get("type") not in {"agent_message", "reasoning"}:
                        raise ControllerDecisionError("Codex controller attempted a tool; inspect the retained event stream")
                return decode(raw), codex_support.CodexRunner._final_usage(stdout.decode("utf-8", errors="replace"))
    except BaseException as error:
        primary = error
        raise
    finally:
        if not getattr(primary, "cleanup_unproven", False):
            try:
                codex_support.remove_private_runtime(runtime)
            except BaseException as cleanup:
                setattr(cleanup, "cleanup_unproven", True)
                if primary is not None:
                    cleanup.add_note(f"controller also failed: {type(primary).__name__}: {primary}")
                if isinstance(primary, (KeyboardInterrupt, SystemExit)):
                    setattr(primary, "cleanup_unproven", True)
                    primary.add_note(f"controller runtime cleanup failed: {shown_error(cleanup)}")
                    raise primary
                raise


def invoke(service, prompt: str, saved):
    service._provider_absent = True
    service.cleanup_proven = False
    failure = None
    try:
        with call_workspace(service.campaign_root, delete_windows_child=delete_owned_child) as scratch:
            service.scratch = scratch
            return (_codex if service.provider == "codex" else _claude)(service, scratch, prompt, saved)
    except BaseException as error:
        failure = error
        service.cleanup_proven = (not getattr(error, "cleanup_unproven", False) and service._provider_absent
                                  and (service.scratch is None or not service.scratch.exists()))
        raise
    finally:
        if failure is None and service.scratch is not None and not service.scratch.exists() and service._provider_absent:
            service.cleanup_proven = True
