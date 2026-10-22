"""Bounded top-level function fragments for kaizen_components.orchestration.session_drive."""

from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING

from ..session_drive_support import DrivenSession, Mapping

if TYPE_CHECKING:
    from kaizen_components.orchestration.adapters import Adapter, TurnResult

def _safe_adapter_error_code(error: BaseException) -> str | None:
    """Return one bounded structured adapter code; never persist exception text or arbitrary fields."""

    payload_fn = getattr(error, "payload", None)
    if not callable(payload_fn):
        return None
    try:
        payload = payload_fn()
    except Exception:  # noqa: BLE001 (malformed error adapters stay generic)
        return None
    code = payload.get("code") if isinstance(payload, Mapping) else None
    if not isinstance(code, str) or len(code) > 128 or not code.startswith(("DENIED_", "ERROR_")):
        return None
    return code if all(char == "_" or "A" <= char <= "Z" or "0" <= char <= "9" for char in code) else None
def _finish_generation(
    finish: Callable[[str], None],
    result: "TurnResult",
    logger: Callable[[str], None],
    agent_run_id: str,
) -> None:
    """Close the generation bracket with the turn's sanitized outcome code, best-effort.

    The status enum (OK/CANCELED/FAILED) is already ids-only; ``_stage_finish`` re-sanitizes it. A status
    hiccup here must never affect the model turn, so failures are logged metadata-only and swallowed."""

    outcome = str(getattr(result, "status", None) or "FAILED").upper()
    try:
        finish(outcome)
    except Exception as error:  # noqa: BLE001 (an ephemeral status hiccup never fails the turn)
        logger(f"driven turn {agent_run_id} generation-finish skipped: {type(error).__name__}")
def run_driven_turn(
    session: DrivenSession,
    adapter: "Adapter",
    prompt: str,
    *,
    finalize: Callable[[str, dict[str, Any], bool], None],
    record_assistant: Callable[["TurnResult"], "TurnResult"] | None = None,
    record_partial: Callable[["TurnResult"], None] | None = None,
    turn_finally: Callable[[DrivenSession, "TurnResult", bool], bool] | None = None,
    generation: "tuple[Callable[[], None], Callable[[str], None]] | None" = None,
    logger: Callable[[str], None],
) -> None:
    """Run one turn, returning healthy adapters to idle and terminalizing only fatal results.

    The caller has already atomically accepted the turn and persisted its user message. A complete
    successful assistant message is persisted through ``record_assistant``. Unexpected adapter errors
    are represented by a safe fatal result (exception text is neither logged nor persisted).

    ``generation`` (start, finish) brackets the actual model call on this worker thread so the
    composer status strip never sits frozen on ``backend-dispatch`` for the whole generation. ``start``
    fires the instant the worker hands the prompt to the backend (first output about to be observed) and
    ``finish(code)`` fires with the turn's sanitized outcome. Bracketing here (not per-token) keeps the
    200-entry progress ring free of streaming spam. Both callbacks are best-effort: a status hiccup must
    never fail the model turn.
    """

    from ..adapters import TurnResult, normalize_turn_result

    result = TurnResult(status="FAILED", error_code="ERROR_ADAPTER_TURN", fatal=True)
    generation_open = False
    try:
        if generation is not None:
            try:
                generation[0]()
                generation_open = True
            except Exception as error:  # noqa: BLE001 (a status hiccup never fails the model turn)
                logger(f"driven turn {session.agent_run_id} generation-start skipped: {type(error).__name__}")
        run: Callable[[str], TurnResult | Mapping[str, Any]] | None = getattr(adapter, "run_turn", None)
        raw = run(prompt) if callable(run) else adapter.start_turn(prompt)  # type: ignore[attr-defined]
        result = normalize_turn_result(raw)
        if generation is not None and generation_open:
            generation_open = False
            _finish_generation(generation[1], result, logger, session.agent_run_id)
        if result.status == "OK" and result.final_text is None:
            result = TurnResult(
                status="FAILED",
                vendor_turn_id=result.vendor_turn_id,
                error_code="ERROR_ADAPTER_RESULT",
                fatal=True,
            )
        elif result.status == "OK" and record_assistant is not None:
            result = record_assistant(result)
        elif result.status in ("CANCELED", "FAILED") and result.partial_text and record_partial is not None:
            # An interrupted or failed streaming turn persists its accumulated partial reply
            # durably; persistence failure here must not mask the turn's own terminal result.
            try:
                record_partial(result)
            except Exception as error:  # noqa: BLE001 (partial persistence is best-effort bookkeeping)
                logger(f"driven turn {session.agent_run_id} partial persistence failed: {type(error).__name__}")
    except Exception as error:  # noqa: BLE001 (a driven turn must always finalize terminally)
        safe_code = _safe_adapter_error_code(error)
        logger(
            f"driven turn {session.agent_run_id} crashed: {type(error).__name__}"
            + (f" code={safe_code}" if safe_code else "")
        )
        result = TurnResult(
            status="FAILED",
            error_code=safe_code or "ERROR_ADAPTER_TURN",
            fatal=True,
        )
    finally:
        # Close the generation bracket exactly once even when the model call raised, so the strip
        # advances off backend-dispatch to a terminal generation label instead of freezing.
        if generation is not None and generation_open:
            _finish_generation(generation[1], result, logger, session.agent_run_id)
        termination_proven = True
        if result.fatal:
            try:
                killed = adapter.kill()
                termination_proven = (
                    isinstance(killed, dict) and killed.get("status") == "OK"
                    and killed.get("killed") is True
                    and killed.get("termination_proven") is not False
                )
            except Exception as error:  # noqa: BLE001 (fatal cleanup continues to the finalize)
                termination_proven = False
                logger(f"driven adapter {session.agent_run_id} kill failed: {type(error).__name__}")
        cleanup_ok = True
        if turn_finally is not None:
            try:
                cleanup_ok = turn_finally(session, result, termination_proven)
            except Exception as error:  # noqa: BLE001 (cleanup uncertainty terminalizes fail-closed)
                cleanup_ok = False
                logger(f"driven turn {session.agent_run_id} cleanup failed: {type(error).__name__}")
        if not cleanup_ok and not result.fatal:
            result = TurnResult(status="FAILED", error_code="DENIED_WORKSPACE_RECOVERY_REQUIRED", fatal=True)
            try:
                killed = adapter.kill()
                termination_proven = (
                    isinstance(killed, dict) and killed.get("status") == "OK"
                    and killed.get("killed") is True
                    and killed.get("termination_proven") is not False
                )
            except Exception as error:  # noqa: BLE001 (recovery-required remains fail-closed)
                termination_proven = False
                logger(f"driven adapter {session.agent_run_id} recovery kill failed: {type(error).__name__}")
        # Writer/approval cleanup happens before this transition; a new turn can never observe idle early.
        session.finish_turn(result)
        if result.fatal:
            # Non-fatal CANCELED is an interrupt result and returns to idle above; only a fatal
            # cancellation closes the conversation with a canceled conclusion.
            conclusion = "canceled" if result.status == "CANCELED" else "failed"
            try:
                finalize(conclusion, result.as_dict(), termination_proven)
            except Exception as error:  # noqa: BLE001 (finalize failure must not leave the thread hung)
                logger(f"driven turn {session.agent_run_id} finalize failed: {type(error).__name__}")
