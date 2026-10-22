"""Windows provider creation with raw-handle ownership before Popen publication."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import Any

if __package__:
    from . import provider_ownership as ownership
else:
    import provider_ownership as ownership  # type: ignore[no-redef]


_IS_WINDOWS = os.name == "nt"
if os.name == "nt":
    import _winapi


class ProviderWindowsSpawnError(RuntimeError): pass


def _after_raw_assignment(_owner: Any, _native: dict[str, Any]) -> None:
    """Fault-injection boundary after containment but before Popen publication."""


def _after_popen_publication(_owner: Any, _native: dict[str, Any]) -> None:
    """Fault-injection boundary after Popen fields but before raw-owner release."""


class OwnedPopen(subprocess.Popen[bytes]):
    """A Popen whose actual CreateProcess handles are retained independently."""

    _provider_owner: Any

    def __new__(cls, owner: Any, *_args: Any, **_kwargs: Any) -> "OwnedPopen":
        instance = super().__new__(cls)
        instance._provider_owner = owner
        owner.process = instance
        return instance

    def __init__(self, _owner: Any, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)

    def _execute_child(
        self, args: Any, executable: Any, preexec_fn: Any, close_fds: bool,
        pass_fds: Any, cwd: Any, env: Any, startupinfo: Any, creationflags: int,
        shell: bool, p2cread: Any, p2cwrite: Any, c2pread: Any, c2pwrite: Any,
        errread: Any, errwrite: Any, *_unused: Any,
    ) -> None:
        if not _IS_WINDOWS or preexec_fn is not None or pass_fds or shell:
            raise ProviderWindowsSpawnError("unsupported Windows provider spawn shape")
        if isinstance(args, str):
            command_line = args
        elif isinstance(args, (bytes, os.PathLike)):
            command_line = subprocess.list2cmdline([args])
        else:
            command_line = subprocess.list2cmdline(args)
        executable = None if executable is None else os.fsdecode(executable)
        startupinfo = subprocess.STARTUPINFO() if startupinfo is None else startupinfo.copy()
        use_std_handles = -1 not in (p2cread, c2pwrite, errwrite)
        if use_std_handles:
            startupinfo.dwFlags |= _winapi.STARTF_USESTDHANDLES
            startupinfo.hStdInput = p2cread
            startupinfo.hStdOutput = c2pwrite
            startupinfo.hStdError = errwrite
            handles = getattr(self, "_filter_handle_list")([int(p2cread), int(c2pwrite), int(errwrite)])
            if handles:
                startupinfo.lpAttributeList["handle_list"] = handles
                close_fds = False
        cwd = None if cwd is None else os.fsdecode(cwd)
        sys.audit("subprocess.Popen", executable, command_line, cwd, env)
        owner = self._provider_owner
        if owner.job is None:
            raise ProviderWindowsSpawnError("provider job is unavailable before CreateProcess")
        native: dict[str, Any] = {
            "raw": None, "job_bound": False,
            "process_state": "owned", "thread_state": "owned",
            "process_absent": False,
        }
        owner.native_process = native
        try:
            try:
                native["raw"] = _winapi.CreateProcess(
                    executable, command_line, None, None, not close_fds,
                    creationflags, env, cwd, startupinfo,
                )
            except OSError:
                owner.native_process = None
                owner.process = None
                raise
            hp, ht, pid, _tid = native["raw"]
            if not ownership.kernel32.AssignProcessToJobObject(owner.job, hp):
                raise ownership.win_error("cannot contain suspended provider")
            native["job_bound"] = True
            _after_raw_assignment(owner, native)
        finally:
            getattr(self, "_close_pipe_fds")(
                p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite)
        self._handle = getattr(subprocess, "Handle")(hp)
        self.pid = pid
        self._child_created = True
        problem, interruption = _close_native_handle(
            owner, native, ht, "thread")
        if interruption is not None:
            interruption.add_note(problem or "native provider thread close interrupted")
            raise interruption
        if problem is not None:
            raise ProviderWindowsSpawnError(problem)
        _after_popen_publication(owner, native)
        owner.native_process = None


def _remaining_milliseconds(deadline: float) -> int:
    return max(0, int((deadline - time.monotonic()) * 1000))


def _close_native_handle(
    owner: Any, native: dict[str, Any], handle: Any, kind: str,
) -> tuple[str | None, BaseException | None]:
    key = f"{kind}_state"
    if native[key] == "closed":
        return None, None
    if native[key] != "owned":
        return f"native provider {kind} close outcome is unresolved", None
    native[key] = "closing"
    popen_handle = getattr(owner.process, "_handle", None)
    matching_wrapper = kind == "process" and popen_handle is not None \
        and int(popen_handle) == int(handle)
    if matching_wrapper and popen_handle is not None:
        popen_handle.closed = True
    try:
        if not ownership.kernel32.CloseHandle(handle):
            native[key] = "uncertain"
            return str(ownership.win_error(
                f"native provider {kind} close failed")), None
    except BaseException as exc:
        native[key] = "uncertain"
        return ownership.describe_cleanup(f"native provider {kind} close failed", exc), \
            ownership.remember_interruption(None, exc)
    native[key] = "closed"
    return None, None


def settle_native_process(
    owner: Any, deadline: float,
) -> tuple[list[str], BaseException | None]:
    """Terminate, prove, and close a pre-Popen raw process acquisition."""

    native = owner.native_process
    if native is None:
        return [], None
    raw = native["raw"]
    if raw is None:
        return ["native provider CreateProcess outcome is unresolved"], None
    hp, ht, _pid, _tid = raw
    problems: list[str] = []
    interruption: BaseException | None = None
    if native["thread_state"] != "closed":
        problem, caught = _close_native_handle(owner, native, ht, "thread")
        if problem is not None:
            problems.append(problem)
        interruption = interruption or caught
    process_state = native["process_state"]
    state = _winapi.WAIT_OBJECT_0 if native["process_absent"] else None
    if process_state in ("closing", "uncertain"):
        problems.append("native provider process close outcome is unresolved")
    elif process_state == "closed":
        state = _winapi.WAIT_OBJECT_0
    elif state is None:
        try:
            state = _winapi.WaitForSingleObject(hp, 0)
        except BaseException as exc:
            state = None
            problems.append(ownership.describe_cleanup("native provider inspection failed", exc))
            interruption = ownership.remember_interruption(interruption, exc)
    if process_state == "owned" and state == _winapi.WAIT_TIMEOUT:
        try:
            _winapi.TerminateProcess(hp, 1)
        except BaseException as exc:
            problems.append(ownership.describe_cleanup("native provider termination failed", exc))
            interruption = ownership.remember_interruption(interruption, exc)
        try:
            state = _winapi.WaitForSingleObject(hp, _remaining_milliseconds(deadline))
        except BaseException as exc:
            state = None
            problems.append(ownership.describe_cleanup("native provider proof failed", exc))
            interruption = ownership.remember_interruption(interruption, exc)
    if state == _winapi.WAIT_OBJECT_0:
        native["process_absent"] = True
    if state == _winapi.WAIT_OBJECT_0 and native["process_state"] == "owned":
        problem, caught = _close_native_handle(owner, native, hp, "process")
        if problem is not None:
            problems.append(problem)
        interruption = interruption or caught
    elif state != _winapi.WAIT_OBJECT_0:
        problems.append("native provider process absence is unproven")
    if native["process_state"] in ("closed", "uncertain") \
            and native["process_absent"]:
        shell = owner.process
        if shell is not None:
            if getattr(shell, "returncode", None) is None:
                shell.returncode = 1
            shell._child_created = False
        owner.process = None
    if native["process_state"] == "closed" and native["thread_state"] == "closed":
        owner.native_process = None
    return problems, interruption


__all__ = ("OwnedPopen", "settle_native_process")
