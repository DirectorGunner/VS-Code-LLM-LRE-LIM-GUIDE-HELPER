"""Owned provider-process launch, handoff, and proven cleanup."""

from __future__ import annotations

import os
import subprocess
import time
from typing import Any, BinaryIO, Callable, Mapping, Sequence
from kaizen_components.paths import shown_error

if __package__:
    from .provider_windows_spawn import OwnedPopen as _OwnedPopen
    from .provider_resources import (
        POSIX_SIGKILL, admit_provider, cleanup_failed_child, cleanup_setup_child, shutdown_completed_child,
    )
    from .provider_ownership import (
        OwnerRecord, adopt_process, available_streams, cleanup_unbuilt_owner, describe_error, kernel32,
        raise_deferred, posix_group_identity_problem, process_ownership_proven, recover_process_owner,
        store_handoff, _wait_group_absent,
    )
    from .provider_process_jobs import (
        ProviderInvocationError, ProviderProcessError, _CREATE_NEW_PROCESS_GROUP, _CREATE_SUSPENDED, _IS_WINDOWS,
        _OWNER_REGISTRY, _acquire_owned_resource, _active, _close_owned_job, _finalize_provider_owner, _new_job,
        _settle_owner, _settle_retained_owners, _wait_job_empty, _win_error,
    )
else:
    from provider_windows_spawn import OwnedPopen as _OwnedPopen  # type: ignore[no-redef]
    from provider_resources import (  # type: ignore[no-redef]
        POSIX_SIGKILL, admit_provider, cleanup_failed_child, cleanup_setup_child, shutdown_completed_child,
    )
    from provider_ownership import (  # type: ignore[no-redef]
        OwnerRecord, adopt_process, available_streams, cleanup_unbuilt_owner, describe_error, kernel32,
        raise_deferred, posix_group_identity_problem, process_ownership_proven, recover_process_owner,
        store_handoff, _wait_group_absent,
    )
    from provider_process_jobs import (  # type: ignore[no-redef]
        ProviderInvocationError, ProviderProcessError, _CREATE_NEW_PROCESS_GROUP, _CREATE_SUSPENDED, _IS_WINDOWS,
        _OWNER_REGISTRY, _acquire_owned_resource, _active, _close_owned_job, _finalize_provider_owner, _new_job,
        _settle_owner, _settle_retained_owners, _wait_job_empty, _win_error,
    )

if os.name == "nt":
    from kaizen_components.orchestration.children import _resume_main_thread
    _kernel32 = kernel32


class ProviderChild:
    def __init__(self, process: subprocess.Popen[bytes], job: Any | None,
                 owner: OwnerRecord | None = None) -> None:
        self.process = process
        self.job = job
        self.group = None if _IS_WINDOWS else process.pid
        self.tree_absent = False
        self.root_reaped = False
        self._owner = owner or _OWNER_REGISTRY.register(
            process=process, job=job, group=self.group
        )
        self._finalizer = _OWNER_REGISTRY.attach(
            self, self._owner, _finalize_provider_owner
        )

    def _release_owner(self) -> None:
        if self._owner.state == "released":
            return
        _OWNER_REGISTRY.release(self._owner)
        self._finalizer.detach()

    @property
    def returncode(self) -> int | None:
        return self.process.returncode

    def communicate(self, timeout: float) -> tuple[bytes, bytes]:
        return self.process.communicate(timeout=timeout)

    def terminate_tree(self) -> None:
        if _IS_WINDOWS:
            if self.tree_absent:
                return
            if self.job is None:
                raise ProviderProcessError("provider job is no longer owned")
            if _active(self.job) == 0:
                return
            if not _kernel32.TerminateJobObject(self.job, 1):
                raise _win_error("cannot terminate provider job")
            return
        if self.tree_absent:
            return
        assert self.group is not None
        if self.group != self._owner.group:
            raise ProviderProcessError(
                "provider process group ownership changed; termination refused"
            )
        identity_problem = posix_group_identity_problem(self._owner)
        if identity_problem is not None:
            raise ProviderProcessError(identity_problem)
        try:
            getattr(os, "killpg")(self.group, POSIX_SIGKILL)
        except ProcessLookupError:
            self._owner.group_state = "termination-sent"
        except PermissionError as exc:
            self._owner.group_state = "uncertain"
            raise ProviderProcessError("cannot terminate provider process group") from exc
        except BaseException:
            self._owner.group_state = "uncertain"
            raise
        else:
            self._owner.group_state = "termination-sent"

    def prove_absent(self, timeout: float) -> None:
        deadline = time.monotonic() + timeout
        problems: list[str] = []
        job_empty = self.tree_absent
        if _IS_WINDOWS and not self.tree_absent:
            try:
                if self.job is None:
                    raise ProviderProcessError("provider job ownership is unavailable")
                job_empty = _wait_job_empty(
                    self.job, max(0.0, deadline - time.monotonic()))
                if not job_empty:
                    problems.append("provider process tree remained alive")
            except ProviderProcessError as exc:
                problems.append(shown_error(exc))
            if job_empty:
                try:
                    _close_owned_job(self._owner)
                except ProviderProcessError as exc:
                    problems.append(shown_error(exc))
                else:
                    self.tree_absent = True
                    self.job = None
        elif not _IS_WINDOWS and not self.tree_absent:
            assert self.group is not None
            try:
                if _wait_group_absent(
                    self._owner, max(0.0, deadline - time.monotonic())
                ):
                    self.tree_absent = True
                    self._owner.group = None
                else:
                    problems.append("provider process tree remained alive")
            except RuntimeError as exc:
                problems.append(shown_error(exc))
        if not self.root_reaped and self.process.poll() is None:
            try:
                self.process.wait(timeout=max(0.01, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                problems.append("provider root was not reaped")
            else:
                self.root_reaped = True
                self._owner.process = None
        elif not self.root_reaped:
            self.root_reaped = True
            self._owner.process = None
        if not self.root_reaped and "provider root was not reaped" not in problems:
            problems.append("provider root was not reaped")
        if problems:
            raise ProviderProcessError("; ".join(problems))
        if not self._owner.owns_resources:
            self._release_owner()


def _spawn_provider_admitted(command: Sequence[str], *, cwd: str,
                             env: Mapping[str, str] | None, stdin: BinaryIO,
                             handoff: Callable[[ProviderChild], None]) -> ProviderChild:
    admit_provider(_OWNER_REGISTRY, _settle_retained_owners, ProviderProcessError)
    owner = _new_job() if _IS_WINDOWS else _OWNER_REGISTRY.register()
    flags = _CREATE_SUSPENDED | _CREATE_NEW_PROCESS_GROUP if _IS_WINDOWS else 0
    process: subprocess.Popen[bytes] | None = None

    def launch_owned_process() -> subprocess.Popen[bytes]:
        spawned = _OwnedPopen(
            owner,
            list(command), cwd=cwd, env=None if env is None else dict(env), stdin=stdin,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=flags, start_new_session=not _IS_WINDOWS,
        )
        try:
            adopt_process(owner, spawned, is_windows=_IS_WINDOWS)
        except BaseException:
            recover_process_owner(owner, spawned, is_windows=_IS_WINDOWS)
            raise
        return spawned

    try:
        process = _acquire_owned_resource(
            "process", launch_owned_process, owner,
            lambda value: process_ownership_proven(
                owner, value, is_windows=_IS_WINDOWS
            ),
            lambda value: recover_process_owner(
                owner, value, is_windows=_IS_WINDOWS
            ),
        )
    except BaseException as primary:
        if process is not None:
            recover_process_owner(owner, process, is_windows=_IS_WINDOWS)
        problems, interruption = cleanup_unbuilt_owner(
            _OWNER_REGISTRY, owner, 5.0, _close_owned_job, _settle_owner
        )
        raise_deferred(primary, interruption, problems)
        raise
    assert process is not None
    try:
        child = ProviderChild(process, owner.job, owner)
    except BaseException as primary:
        problems, interruption = cleanup_unbuilt_owner(
            _OWNER_REGISTRY, owner, 5.0, _close_owned_job, _settle_owner
        )
        raise_deferred(primary, interruption, problems)
        raise
    try:
        if _IS_WINDOWS:
            _resume_main_thread(process)
        handoff(child)
    except BaseException as primary:
        problems, interruption = cleanup_setup_child(
            _OWNER_REGISTRY, child, 5.0
        )
        if problems:
            primary.add_note(
                f"provider ownership cleanup for {process.pid}: " + "; ".join(problems)
            )
        raise_deferred(primary, interruption, problems)
        raise
    return child


def spawn_provider(command: Sequence[str], *, cwd: str, env: Mapping[str, str] | None,
                   stdin: BinaryIO,
                   _handoff: Callable[[ProviderChild], None] | None = None) -> ProviderChild:
    if _handoff is None:
        raise ProviderProcessError("provider spawn requires an ownership handoff")
    with _OWNER_REGISTRY.admission_lock:
        if not _IS_WINDOWS:
            admit_provider(
                _OWNER_REGISTRY, _settle_retained_owners, ProviderProcessError
            )
            raise ProviderProcessError(
                "POSIX provider spawn refused: stable process-tree containment is unavailable"
            )
        return _spawn_provider_admitted(
            command, cwd=cwd, env=env, stdin=stdin, handoff=_handoff
        )


def _retain_interrupted_output(
    error: BaseException, stdout: bytes, stderr: bytes, return_code: int | None,
) -> None:
    """Keep drained streams on an interruption without changing its exception identity."""

    setattr(error, "provider_stdout", stdout)
    setattr(error, "provider_stderr", stderr)
    setattr(error, "provider_return_code", return_code)


class ProviderCallCancelled(RuntimeError):
    """Carry the last captured streams into the existing owned-child cleanup path."""

    def __init__(self, stdout: bytes, stderr: bytes) -> None:
        super().__init__("provider call cancelled")
        self.stdout, self.stderr = stdout, stderr


def _communicate_until(child: ProviderChild, timeout: float, cancel: Callable[[], bool] | None):
    if cancel is None:
        return child.communicate(timeout)
    deadline = time.monotonic() + timeout
    stdout, stderr = b"", b""
    while True:
        if cancel():
            raise ProviderCallCancelled(stdout, stderr)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired("provider", timeout, output=stdout, stderr=stderr)
        try:
            return child.communicate(min(0.1, remaining))
        except subprocess.TimeoutExpired as expired:
            stdout, stderr = available_streams(expired, stdout, stderr)


def run_provider(command: Sequence[str], *, cwd: str, env: dict[str, str] | None,
                 stdin: BinaryIO, timeout: float, shutdown_timeout: float = 10.0,
                 scrub_env: Sequence[str] = (),
                 cancel: Callable[[], bool] | None = None,
                 on_lifecycle: Callable[[str], None] | None = None) -> tuple[int, bytes, bytes]:
    def observe(state: str, primary: BaseException | None = None) -> None:
        if on_lifecycle is None:
            return
        try:
            on_lifecycle(state)
        except BaseException as error:
            if primary is None:
                raise
            primary.add_note(f"provider lifecycle publication failed: {describe_error(error)}")

    slot: list[ProviderChild] = []
    try:
        try:
            returned = spawn_provider(
                command, cwd=cwd, env=env, stdin=stdin,
                _handoff=lambda child: store_handoff(slot, child),
            )
            if not slot:
                slot.append(returned)
        except BaseException as exc:
            observe("unknown", exc)
            if not isinstance(exc, Exception):
                raise
            raise ProviderInvocationError(
                f"provider spawn failed: {describe_error(exc)}", b"", b"",
                failure_kind="spawn", return_code=None,
            ) from exc
    finally:
        if env is not None:
            for key in scrub_env:
                env.pop(key, None)
    child = slot.pop()
    try:
        # Publication failure is inside the owned-child cleanup boundary.
        observe("active")
        stdout, stderr = _communicate_until(child, timeout, cancel)
    except subprocess.TimeoutExpired as expired:
        stdout = expired.stdout if isinstance(expired.stdout, bytes) else b""
        stderr = expired.stderr if isinstance(expired.stderr, bytes) else b""
        stdout, stderr, problems, absence_proven, interruption = cleanup_failed_child(
            _OWNER_REGISTRY, child, shutdown_timeout, stdout, stderr
        )
        reason = f"provider call exceeded {timeout}s"
        if absence_proven:
            reason += "; process tree termination was proven"
        else:
            reason += "; shutdown was not proven"
        if problems:
            reason += "; cleanup findings: " + "; ".join(problems)
        if interruption is not None:
            _retain_interrupted_output(interruption, stdout, stderr, child.returncode)
            interruption.add_note(reason)
            observe("idle" if absence_proven else "unknown", interruption)
            raise interruption
        error = ProviderInvocationError(
            reason, stdout, stderr, failure_kind="timeout",
            return_code=child.returncode,
        )
        observe("idle" if absence_proven else "unknown", error)
        raise error from expired
    except BaseException as primary:
        stdout, stderr = available_streams(primary, b"", b"")
        stdout, stderr, problems, absence_proven, interruption = cleanup_failed_child(
            _OWNER_REGISTRY, child, shutdown_timeout, stdout, stderr
        )
        cancelled = isinstance(primary, ProviderCallCancelled)
        reason = "provider call cancelled" if cancelled else f"provider communication failed: {type(primary).__name__}: {shown_error(primary)}"
        reason += (
            "; process tree termination was proven"
            if absence_proven else "; shutdown was not proven"
        )
        if problems:
            reason += "; cleanup findings: " + "; ".join(problems)
        if not isinstance(primary, Exception) or interruption is not None:
            chosen = primary if not isinstance(primary, Exception) else interruption
            assert chosen is not None
            _retain_interrupted_output(chosen, stdout, stderr, child.returncode)
            chosen.add_note(reason)
            observe("idle" if absence_proven else "unknown", chosen)
            raise chosen
        error = ProviderInvocationError(
            reason, stdout, stderr, failure_kind="cancelled" if cancelled else "communication",
            return_code=child.returncode,
        )
        observe("idle" if absence_proven else "unknown", error)
        raise error from primary
    try:
        problems = shutdown_completed_child(_OWNER_REGISTRY, child, shutdown_timeout)
    except BaseException as error:
        _retain_interrupted_output(error, stdout, stderr, child.returncode)
        absent = child.tree_absent is True and child.root_reaped is True
        observe("idle" if absent else "unknown", error)
        raise
    if problems:
        error = ProviderInvocationError(
            "provider process-tree shutdown was not proven: " + "; ".join(problems),
            stdout,
            stderr,
            failure_kind="shutdown",
            return_code=child.returncode,
        )
        absent = child.tree_absent is True and child.root_reaped is True
        observe("idle" if absent else "unknown", error)
        raise error
    try:
        observe("idle")
    except BaseException as error:
        _retain_interrupted_output(error, stdout, stderr, child.returncode)
        raise
    return int(child.returncode or 0), stdout, stderr


__all__ = ("ProviderChild", "run_provider", "spawn_provider")
