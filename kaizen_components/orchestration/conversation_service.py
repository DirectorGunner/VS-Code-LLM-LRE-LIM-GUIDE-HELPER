"""Small DB-first conversation composition helpers kept outside the supervisor router."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .model_io_store import ModelIOStore


class ModelIOBindingError(RuntimeError):
    """A production provider could not accept the mandatory DB-first model-I/O boundary."""


def bind_model_io(adapter: Any, store: ModelIOStore, *, agent_run_id: str, required: bool) -> bool:
    """Bind a provider only after its durable run identity exists; fail closed when production requires the seam."""

    setter = getattr(adapter, "bind_model_io", None)
    if not callable(setter):
        if required:
            raise ModelIOBindingError("provider does not expose the mandatory model-I/O binding")
        return False
    setter(store, agent_run_id)
    return True


def recover_stranded_model_io(
    store: ModelIOStore,
    *,
    run_ids: list[str],
    recovery_source_id: str,
    logger: Callable[[str], None],
) -> dict[str, int]:
    """Transition every boot-discovered stranded outbound occurrence to uncertain without resending."""

    recovered_rows = 0
    recovered_runs = 0
    for agent_run_id in run_ids:
        try:
            acknowledgements = store.recover_stranded(
                agent_run_id=agent_run_id,
                recovery_source_id=recovery_source_id,
            )
        except Exception as error:
            logger(f"model-I/O recovery failed ({agent_run_id}): {type(error).__name__}")
            raise
        if acknowledgements:
            recovered_runs += 1
            recovered_rows += len(acknowledgements)
    return {"runs": recovered_runs, "rows": recovered_rows}


__all__ = ["ModelIOBindingError", "bind_model_io", "recover_stranded_model_io"]
