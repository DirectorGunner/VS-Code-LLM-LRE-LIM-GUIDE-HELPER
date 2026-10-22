#!/usr/bin/env python3
"""Speak the reprose runner protocol, driving Codex CLI sessions from one worker.

The Claude runner owns the protocol loop, the repair rounds, and the local checks; this runner
subclasses it and replaces only the transport call, so the two agents author under identical
rules. The prompt reaches ``codex exec`` on stdin, the reply shape is forced by --output-schema,
and the final message is read from a file so stdout stays a pure event stream. Codex exposes no
replaceable system prompt, so the authoring rules always ride in the user message. Sessions run
ephemeral, read-only, and rooted in runner scratch, with the owner's user configuration ignored as
the supervisor's transport ignores it. The CLI can add harness and repository context; reported
token usage, not the Reprose prompt's length, measures its full input. Codex inherits the owner's environment and
resolves its authentication itself. Call files, temporary storage, and SQLite runtime state remain
in the worker's campaign scratch. Requests, responses, and call outcomes are retained beneath the
campaign's sessions/codex directory.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any

WORK_ROOT = Path(__file__).resolve().parent
TRUSTED_RUNTIME_DRIVE = WORK_ROOT.drive.rstrip("\\/").casefold()
if str(WORK_ROOT) not in sys.path:
    sys.path.insert(0, str(WORK_ROOT))

from claude_runner import ClaudeRunner  # noqa: E402
from authoring_contract import PATCH_SCHEMA, SYSTEM_PROMPT  # noqa: E402
from kaizen_components.paths import shown_error
from kaizen_components.json_text import json_text
from kaizen_components.reprose_engine.settings import SettingsError, resolve_runner  # noqa: E402
from codex_answer import AnswerEvidence  # noqa: E402
from codex_call_io import CodexCallWorkspace, held_codex_call  # noqa: E402
from codex_cleanup_report import (  # noqa: E402
    recover_interrupted_cleanup,
    report_cleanup_owner,
)
from kaizen_components.reprose_engine.monitor.controller_guard_support import GuardCleanupError  # noqa: E402
from codex_launch_lease import held_runtime_launch_lease  # noqa: E402
from codex_runtime import (  # noqa: E402
    CodexRuntimeCleanupError,
    cleanup_private_runtime_after_interrupt,
    create_private_runtime,
    remove_private_runtime,
)
from provider_artifacts import bounded_text, retained_failure_message  # noqa: E402
from provider_process import run_provider  # noqa: E402
from provider_process_jobs import ProviderInvocationError  # noqa: E402
from session_archive import CampaignCall  # noqa: E402
from kaizen_components.workspace_allocation import WorkContainmentError  # noqa: E402

MAX_CODEX_ANSWER_BYTES = 8 * 1024 * 1024
DENIED_RUNTIME_ISOLATION = "DENIED_CODEX_RUNTIME_ISOLATION"
DENIED_RUNTIME_CLEANUP = "DENIED_CODEX_RUNTIME_CLEANUP"


class CodexRunnerRefusal(RuntimeError):
    """A stable configuration denial that must not be retried as a provider outage."""

    def __init__(self, code: str, required_action: str) -> None:
        super().__init__(f"{code}: {required_action}")
        self.code = code
        self.required_action = required_action


class CodexAuthenticationError(CodexRunnerRefusal):
    """Stop this worker when the provider reports an authentication failure."""

    retryable = False

    def __init__(self) -> None:
        super().__init__(
            "DENIED_CODEX_AUTHENTICATION",
            "Codex reported an authentication failure; review the provider error before restarting",
        )


class CodexRateLimitError(CodexRunnerRefusal):
    """End this runner when Codex reports a provider rate limit."""

    retryable = False

    def __init__(self) -> None:
        super().__init__(
            "DENIED_CODEX_RATE_LIMIT",
            "Codex reported HTTP 429; stop immediate retries and check provider limits before restarting",
        )


def _rate_limit_failure(output: str) -> bool:
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "error":
            message = event.get("message", "")
        elif event.get("type") == "turn.failed" and isinstance(event.get("error"), dict):
            message = event["error"].get("message", "")
        else:
            continue
        if re.search(r"\b429\b", str(message)):
            return True
    return False


def _authentication_failure(output: str) -> bool:
    folded = output.casefold()
    return any(marker in folded for marker in (
        "refresh_token_expired", "refresh_token_reused", "refresh_token_invalidated",
        "401 unauthorized", "not logged in", "authentication required", "invalid_api_key",
    ))


class CodexRunner(ClaudeRunner):
    """Turn assigned packets into patches by asking Codex, one document or one span at a time."""

    provider_name = "codex"

    def __init__(self, args: argparse.Namespace) -> None:
        self._preflight_scratch(args)
        super().__init__(args)
        self.executable = self._codex_executable()
        self.preamble = SYSTEM_PROMPT
        self.runtime_root: Path | None = None
        self.runtime_home: Path | None = None
        self.runtime_temp: Path | None = None
        self.runtime_identity = None
        self.runtime_scratch_identity = None
        self.runtime_parent_identity = None
        self.runtime_home_identity = None
        self.runtime_temp_identity = None
        self.runtime_creation_started = False
        self.runtime_absence_unproved = False
        self.refusal: CodexRunnerRefusal | None = None
        self.terminal_error: BaseException | None = None
        try:
            self._validate_scratch_boundary()
            self._create_private_runtime()
        except (KeyboardInterrupt, SystemExit):
            raise
        except CodexRuntimeCleanupError:
            raise
        except CodexRunnerRefusal as exc:
            self.refusal = exc
            self.tripped = bounded_text(shown_error(exc), 1200, label="runner-trip")

    @staticmethod
    def _codex_executable() -> str | None:
        """Return a form of the codex launcher a child process can execute directly."""

        for name in ("codex.exe", "codex.cmd", "codex.bat", "codex"):
            found = shutil.which(name)
            if found and not found.lower().endswith(".ps1"):
                return found
        return None

    @staticmethod
    def _preflight_scratch(args: argparse.Namespace) -> None:
        """Refuse an out-of-campaign or system-drive scratch before the base class writes it."""

        if os.name != "nt":
            raise CodexRunnerRefusal(
                DENIED_RUNTIME_ISOLATION,
                "private path-based Codex execution requires Windows no-delete leases",
            )
        try:
            campaign = Path(args.campaign_root).resolve(strict=False)
            scratch = Path(args.scratch).resolve(strict=False)
            scratch.relative_to((campaign / "process" / "scratch").resolve(strict=False))
        except (OSError, TypeError, ValueError) as exc:
            raise CodexRunnerRefusal(
                DENIED_RUNTIME_ISOLATION,
                "place --scratch beneath <campaign-root>/process/scratch",
            ) from exc
        if os.name == "nt":
            scratch_drive = scratch.drive.rstrip("\\/").casefold()
            if not TRUSTED_RUNTIME_DRIVE or scratch_drive != TRUSTED_RUNTIME_DRIVE:
                raise CodexRunnerRefusal(
                    DENIED_RUNTIME_ISOLATION,
                    "place the campaign and its runner scratch on the trusted tool drive",
                )

    def _validate_scratch_boundary(self) -> None:
        """Require the runtime-bearing scratch to be the campaign's owned process scratch."""

        try:
            scratch = self.scratch.resolve(strict=True)
            boundary = (self.campaign_root / "process" / "scratch").resolve(strict=True)
            scratch.relative_to(boundary)
        except (OSError, ValueError) as exc:
            raise CodexRunnerRefusal(
                DENIED_RUNTIME_ISOLATION,
                "place --scratch beneath <campaign-root>/process/scratch",
            ) from exc

    def _create_private_runtime(self) -> None:
        """Allocate this runner's state and temp directories beneath its campaign scratch."""

        try:
            create_private_runtime(self)
        except CodexRuntimeCleanupError:
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            raise CodexRunnerRefusal(
                DENIED_RUNTIME_ISOLATION,
                "provide writable campaign scratch for a private Codex runtime",
            ) from exc

    def _child_environment(self) -> dict[str, str]:
        """Inherit authentication and profiles while isolating temporary and SQLite state."""

        if (
            self.runtime_root is None
            or self.runtime_home is None
            or self.runtime_temp is None
        ):
            raise self.refusal or CodexRunnerRefusal(
                DENIED_RUNTIME_ISOLATION,
                "create the private Codex runtime before launching",
            )
        child = dict(os.environ)
        if not child.get("CODEX_HOME"):
            try:
                home = Path.home() / ".codex"
                if not home.is_dir():
                    raise RuntimeError("the default Codex home does not exist")
            except (OSError, RuntimeError) as exc:
                raise CodexRunnerRefusal(
                    DENIED_RUNTIME_ISOLATION,
                    "configure CODEX_HOME to the existing signed-in Codex state directory",
                ) from exc
            child["CODEX_HOME"] = str(home.resolve(strict=True))
        child["CODEX_SQLITE_HOME"] = str(self.runtime_home)
        child["TEMP"] = str(self.runtime_temp)
        child["TMP"] = str(self.runtime_temp)
        child["TMPDIR"] = str(self.runtime_temp)
        return child

    def _command_prefix(self) -> list[str]:
        """Use process-local storage overrides without editing the owner's configuration."""

        executable = self.executable
        assert executable is not None  # every call refuses a missing codex executable before it builds a command
        return [executable, "-c", f"sqlite_home={json_text(str(self.runtime_home))}"]

    def _remove_private_runtime(self) -> None:
        """Remove exactly this runner's runtime and prove it is absent."""

        remove_private_runtime(self)

    def serve(self) -> int:
        try:
            result = super().serve()
        except (KeyboardInterrupt, SystemExit) as interruption:
            cleanup_private_runtime_after_interrupt(self, interruption)
            raise
        except BaseException as primary:
            try:
                self._remove_private_runtime()
            except BaseException as cleanup:
                cleanup.add_note(f"runner also failed: {type(primary).__name__}: {shown_error(primary)}")
                raise cleanup from primary
            raise
        self._remove_private_runtime()
        return result

    def handle(self, request: dict[str, Any]) -> None:
        """Publish the failed task, then leave the protocol loop on uncertain cleanup."""

        super().handle(request)
        if self.terminal_error is not None:
            raise self.terminal_error

    @staticmethod
    def _final_usage(stdout_text: str) -> dict[str, Any]:
        """Return the last usage object the event stream reported, or nothing.

        Usage is optional in the runner protocol, so an event stream that names no usage
        yields an empty measurement rather than a failure.
        """

        usage: dict[str, Any] = {}
        for line in stdout_text.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            candidate = event.get("usage") if isinstance(event, dict) else None
            if isinstance(candidate, dict):
                usage = candidate
        return usage

    def _answer_evidence(self, call: CodexCallWorkspace) -> AnswerEvidence:
        """Read one final answer from the identity-held private call container."""

        return call.answer_evidence(max_bytes=MAX_CODEX_ANSWER_BYTES)

    def _call(
        self, prompt: str, task_id: str, tag: str
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Run one codex exec session and return its patches beside what the call consumed."""

        try:
            with CampaignCall(
                self.campaign_root, provider="codex", task_id=task_id, tag=tag,
                prompt=prompt, model=self.args.runner_model, effort=self.args.runner_effort,
            ) as record:
                if self.refusal is not None:
                    raise self.refusal
                if self.executable is None:
                    raise RuntimeError("the codex executable is not on PATH")
                child_env = self._child_environment()
                with held_runtime_launch_lease(self) as temporary:
                    with held_codex_call(temporary, prompt=prompt, schema=PATCH_SCHEMA) as call:
                        patches, measurement = self._call_held(call, child_env, task_id, tag, record)
                record.finish(patches, measurement)
                return patches, measurement
        except BaseException as error:
            if (isinstance(error, (CodexAuthenticationError, CodexRateLimitError))
                    or getattr(error, "cleanup_unproven", False)):
                self.terminal_error = error
                self.tripped = bounded_text(shown_error(error), 1200, label="runner-trip")
            raise

    def _call_held(
        self,
        call: CodexCallWorkspace,
        child_env: dict[str, str],
        task_id: str,
        tag: str,
        record: CampaignCall,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Execute one provider call inside its complete held runtime lease."""

        command = [
            *self._command_prefix(),
            "exec",
            "--ignore-user-config",
            "--cd",
            str(self.scratch),
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--ephemeral",
            "--color",
            "never",
            "--json",
            "--output-schema",
            str(call.schema_path),
            "--output-last-message",
            str(call.answer_path),
        ]
        if self.args.runner_model:
            command += ["-m", self.args.runner_model]
        if self.args.runner_effort:
            command += ["-c", f'model_reasoning_effort="{self.args.runner_effort}"']
        command.append("-")
        started = time.monotonic()
        with call.prompt_reader() as handle:
            try:
                returncode, stdout_raw, stderr_raw = run_provider(
                    command, cwd=str(self.scratch), env=child_env, stdin=handle,
                    timeout=self.args.call_timeout,
                    on_lifecycle=self._provider_lifecycle(task_id),
                )
            except ProviderInvocationError as exc:
                record.capture(exc.stdout, exc.stderr, exc.return_code)
                (
                    answer,
                    answer_state,
                    answer_problem,
                    answer_observed_bytes,
                    answer_size_basis,
                ) = self._answer_evidence(call)
                record.capture(
                    exc.stdout, exc.stderr, exc.return_code,
                    answer=answer, answer_state=answer_state, answer_problem=answer_problem,
                    answer_observed_bytes=answer_observed_bytes,
                    answer_size_basis=answer_size_basis,
                )
                display = retained_failure_message(
                    self.scratch, provider="codex", task_id=task_id, tag=tag,
                    stdout=exc.stdout, stderr=exc.stderr,
                    failure_kind=exc.failure_kind, reason=exc.reason,
                    return_code=exc.return_code,
                    answer=answer, answer_state=answer_state,
                    answer_problem=answer_problem,
                    answer_observed_bytes=answer_observed_bytes,
                    answer_size_basis=answer_size_basis,
                )
                raise ProviderInvocationError(
                    exc.reason, exc.stdout, exc.stderr,
                    failure_kind=exc.failure_kind, return_code=exc.return_code,
                    display_reason=display,
                ) from exc
            except BaseException as exc:
                interrupted_stdout = getattr(exc, "provider_stdout", None)
                interrupted_stderr = getattr(exc, "provider_stderr", None)
                if isinstance(interrupted_stdout, bytes) and isinstance(interrupted_stderr, bytes):
                    try:
                        answer, state, problem, observed, basis = self._answer_evidence(call)
                        record.capture(
                            interrupted_stdout, interrupted_stderr,
                            getattr(exc, "provider_return_code", None),
                            answer=answer, answer_state=state, answer_problem=problem,
                            answer_observed_bytes=observed, answer_size_basis=basis,
                        )
                    except BaseException as retention:
                        exc.add_note(f"interrupted answer capture failed: {shown_error(retention)}")
                raise
        elapsed = time.monotonic() - started
        record.capture(stdout_raw, stderr_raw, returncode)
        answer_evidence = self._answer_evidence(call)
        answer_raw, answer_state, answer_problem, answer_bytes, answer_basis = answer_evidence
        record.capture(
            stdout_raw, stderr_raw, returncode,
            answer=answer_raw, answer_state=answer_state, answer_problem=answer_problem,
            answer_observed_bytes=answer_bytes, answer_size_basis=answer_basis,
        )
        stdout_text = stdout_raw.decode("utf-8", errors="replace")

        def failure(
            reason: str, *, failure_kind: str = "invalid-output",
            answer_evidence: AnswerEvidence | None = None,
        ) -> RuntimeError:
            (
                answer,
                answer_state,
                answer_problem,
                answer_observed_bytes,
                answer_size_basis,
            ) = (
                answer_evidence
                if answer_evidence is not None
                else self._answer_evidence(call)
            )
            return RuntimeError(retained_failure_message(
                self.scratch, provider="codex", task_id=task_id, tag=tag,
                stdout=stdout_raw, stderr=stderr_raw, failure_kind=failure_kind,
                reason=reason, return_code=returncode,
                answer=answer, answer_state=answer_state,
                answer_problem=answer_problem,
                answer_observed_bytes=answer_observed_bytes,
                answer_size_basis=answer_size_basis,
            ))

        if returncode != 0:
            spoken = " | ".join(
                part
                for part in (
                    stderr_raw.decode("utf-8", errors="replace").strip(),
                    stdout_text.strip(),
                )
                if part
            )
            summary = (
                f"codex exited {returncode}: "
                + (
                    bounded_text(spoken, 400, label="codex-output")
                    if spoken
                    else "no output on either stream"
                )
            )
            retained = failure(
                summary, failure_kind="nonzero-exit", answer_evidence=answer_evidence,
            )
            if _authentication_failure(spoken):
                raise CodexAuthenticationError() from retained
            if _rate_limit_failure(stdout_text):
                raise CodexRateLimitError() from retained
            raise retained
        if answer_raw is None:
            raise failure(
                f"codex returned no readable final message: {answer_problem}",
                answer_evidence=answer_evidence,
            )
        try:
            structured = json.loads(answer_raw.decode("utf-8", errors="strict"))
        except (UnicodeError, ValueError) as exc:
            raise failure(
                f"codex returned no readable final message: {shown_error(exc)}",
                answer_evidence=answer_evidence,
            ) from exc
        if not isinstance(structured, dict) or set(structured) != {"patches"}:
            raise failure("codex returned an invalid patch envelope")
        patches = structured["patches"]
        if not isinstance(patches, list):
            raise failure("codex returned no patch array", answer_evidence=answer_evidence)
        if any(not isinstance(patch, dict) for patch in patches):
            raise failure(
                "codex returned a patch array containing a non-object",
                answer_evidence=answer_evidence,
            )
        usage = self._final_usage(stdout_text)
        measurement = {
            "task_id": task_id,
            "call": tag,
            "seconds": round(elapsed, 3),
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "cache_read_tokens": usage.get("cached_input_tokens"),
        }
        self.consecutive_failures = 0
        return [dict(patch) for patch in patches], measurement


def _report_cleanup_owner(owner: CodexRuntimeCleanupError) -> int:
    """Retry cleanup once before emitting an actionable terminal refusal."""

    return report_cleanup_owner(
        owner,
        stderr=sys.stderr,
        cleanup_code=DENIED_RUNTIME_CLEANUP,
        isolation_code=DENIED_RUNTIME_ISOLATION,
    )


def _recover_interrupted_cleanup(
    interruption: KeyboardInterrupt | SystemExit,
) -> None:
    recover_interrupted_cleanup(
        interruption,
        stderr=sys.stderr,
        cleanup_code=DENIED_RUNTIME_CLEANUP,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runner-model",
        default=None,
        help="model override; otherwise read configuration.toml",
    )
    parser.add_argument(
        "--runner-effort",
        default=None,
        help="reasoning effort override; otherwise read configuration.toml",
    )
    parser.add_argument("--call-timeout", type=float, default=None)
    parser.add_argument("--max-repairs", type=int, default=None)
    parser.add_argument(
        "--failure-limit",
        type=int,
        default=None,
        help="consecutive failed calls after which this runner stops calling and fails every "
        "further task non-retryably; otherwise read configuration.toml",
    )
    parser.add_argument("--scratch", required=True)
    parser.add_argument(
        "--campaign-root",
        default=None,
        help="the campaign whose authoring_mode and span bank this worker uses; the engine "
        "starts the runner inside that directory, so the working directory is the default",
    )
    args = parser.parse_args(argv)
    try:
        resolve_runner("codex", args)
    except SettingsError as exc:
        sys.stderr.write(f"reprose-codex: {shown_error(exc)}\n")
        return 2
    # The base runner reads this to choose Claude context flags; Codex never uses those flags,
    # and the base initializer requires the attribute to exist.
    args.stock_system_prompt = False
    if args.campaign_root is None:
        args.campaign_root = Path.cwd()
    try:
        runner = CodexRunner(args)
    except (KeyboardInterrupt, SystemExit) as interruption:
        _recover_interrupted_cleanup(interruption)
        raise
    except (CodexRunnerRefusal, SettingsError, WorkContainmentError) as exc:
        sys.stderr.write(shown_error(exc) + "\n")
        sys.stderr.flush()
        return 2
    except CodexRuntimeCleanupError as owner:
        return _report_cleanup_owner(owner)
    except GuardCleanupError as exc:
        sys.stderr.write(f"{DENIED_RUNTIME_CLEANUP}: {shown_error(exc)}; stop this worker; do not retry its handles\n")
        return 2
    try:
        return runner.serve()
    except CodexAuthenticationError as exc:
        sys.stderr.write(shown_error(exc) + "\n")
        sys.stderr.flush()
        return 2
    except (KeyboardInterrupt, SystemExit) as interruption:
        _recover_interrupted_cleanup(interruption)
        raise
    except CodexRuntimeCleanupError as owner:
        return _report_cleanup_owner(owner)
    except GuardCleanupError as exc:
        sys.stderr.write(f"{DENIED_RUNTIME_CLEANUP}: {shown_error(exc)}; stop this worker; do not retry its handles\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
