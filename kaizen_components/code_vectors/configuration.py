"""Code-vector runtime and model selection from the repository configuration."""

from __future__ import annotations

from kaizen_components import message_display as display
from ..denial_display import attach_denial
from ..language_text import word

import re
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .model_runtime import MODEL_REVISION_PATTERN
from ..denials import KaizenDenied
from ..paths import shown_error, shown_path
from ..model_availability import (
    IN_PROCESS_RUNTIME_ID,
    RUNTIME_IDS,
    SERVED_RUNTIME_IDS,
    transformers_snapshot,
)


_REQUIRED_KEYS = frozenset({
    "embedding_runtime",
    "embedding_model",
    "embedding_revision",
    "reranker_runtime",
    "reranker_model",
    "reranker_revision",
    "vector_dimensions",
    "prune_retired_profiles",
})
# The one selection that is a count rather than a name, so it is validated as a count.
_INTEGER_KEYS = frozenset({"vector_dimensions"})
# The one selection that is a switch: whether a reconcile prunes the rows of retired, rollback,
# and failed profiles on its own.
_BOOLEAN_KEYS = frozenset({"prune_retired_profiles"})
# The interpreter environment the in-process runtime loads both lanes' models into.
_IN_PROCESS_ENVIRONMENT = Path("Python/venvs/kaizen")


@dataclass(frozen=True)
class CodeVectorConfiguration:
    """Validated code-vector runtime and model selection."""

    embedding_runtime: str
    embedding_model: str
    embedding_revision: str
    reranker_runtime: str
    reranker_model: str
    reranker_revision: str
    vector_dimensions: int
    prune_retired_profiles: bool

    def payload(self) -> dict[str, Any]:
        return asdict(self)

    def snapshot_path(self, lane: str, revision: str | None = None) -> Path:
        """The snapshot directory for one lane, at the configured revision unless one is given.

        The in-process resolver answers it, so a lane whose snapshot is not under a declared model
        root is denied here, before anything loads.
        """

        model = getattr(self, f"{lane}_model")
        selected = revision or getattr(self, f"{lane}_revision")
        try:
            return transformers_snapshot(model, selected)
        except RuntimeError as error:
            raise attach_denial(KaizenDenied(
                "DENIED_CODE_VECTOR_MODEL_LOCATION",
                {
                    "lane": lane,
                    "model": model,
                    "revision": selected,
                    "message": shown_error(error),
                    "required_action": display.render(display.text('runtime.manage.vector_selection.restore_snapshot', model=display.capture(model))),
                },
                exit_code=2,
            ), message=getattr(error, '_kaizen_message', None)) from error


def _deny(message: str | display.Message, **fields: object) -> KaizenDenied:
    canonical = message.canonical if isinstance(message, display.Message) else message
    return attach_denial(KaizenDenied(
        "DENIED_CODE_VECTOR_CONFIGURATION",
        {
            "message": canonical,
            "required_action": word('runtime.manage.vector_selection.repair_configuration'),
            **fields,
        },
        exit_code=2,
    ), message=message)


def _validate_relative(value: str, field: str) -> None:
    """Require a model selection to be a normalized path relative to a model root.

    Only the shape is checked here. Which declared root holds the directory is resolved when the
    model is needed, because the roots are environment declarations that can change between a
    configuration read and a load.
    """

    portable = value.replace("\\", "/")
    if Path(portable).is_absolute() or not portable or any(
        part in {"", ".", ".."} for part in portable.split("/")
    ):
        raise _deny(
            display.text('runtime.manage.vector_selection.relative_model', field=display.capture(field)),
            field=field,
            selected=value,
        )


def validate_current_runtime(selected_runtime: str, devroot: Path, lane: str) -> None:
    """Require the in-process runtime and its managed Python environment.

    The embedding and reranker lanes generate in process, so a served runtime, one that answers
    over HTTP, cannot run them and is refused naming the one runtime that can.
    """

    if selected_runtime in SERVED_RUNTIME_IDS:
        raise _deny(
            display.text('runtime.manage.vector_selection.served_runtime', lane=display.capture(lane), selected_runtime=display.capture(selected_runtime), lane_again=display.capture(lane)),
            lane=lane,
            selected=selected_runtime,
            required_action=(
                display.render(display.text('runtime.manage.vector_selection.select_runtime', runtime=display.capture(IN_PROCESS_RUNTIME_ID), lane=display.capture(lane)))
            ),
        )
    if selected_runtime != IN_PROCESS_RUNTIME_ID:
        raise _deny(
            display.text('runtime.manage.vector_selection.unsupported_runtime', lane=display.capture(lane)),
            lane=lane,
            selected=selected_runtime,
            available=list(RUNTIME_IDS),
        )
    runtime_root = devroot / _IN_PROCESS_ENVIRONMENT
    executable = runtime_root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    try:
        expected = executable.resolve(strict=True)
        current = Path(sys.executable).resolve(strict=True)
    except OSError as error:
        raise _deny(
            display.text('runtime.manage.vector_selection.unavailable_runtime', lane=display.capture(lane)),
            lane=lane,
            runtime=shown_path(runtime_root),
        ) from error
    if current != expected:
        raise _deny(
            display.text('runtime.manage.vector_selection.wrong_interpreter', lane=display.capture(lane)),
            lane=lane,
            configured_runtime=shown_path(runtime_root),
            active_python=shown_path(current),
        )


def load_code_vector_configuration() -> CodeVectorConfiguration:
    """Validate the exact runtime/model selection in the one configuration document.

    The file is read and parsed by ``configuration_settings``; what happens here is validation of
    the ``[code_vectors]`` section, which keeps its own denial code because a code-vector operator needs to
    see that it was the model selection that was wrong.
    """

    from ..configuration_settings import document

    parsed = document().parsed
    if not parsed:
        raise _deny(display.text('runtime.manage.vector_selection.empty_configuration'))
    if parsed.get("schema_version") != 1:
        raise _deny(display.text('runtime.manage.vector_selection.schema_version'))
    lane = parsed.get("code_vectors")
    if not isinstance(lane, dict):
        raise _deny(display.text('runtime.manage.vector_selection.missing_section'))
    keys = frozenset(lane)
    if keys != _REQUIRED_KEYS:
        raise _deny(
            display.text('runtime.manage.vector_selection.exact_keys'),
            missing=sorted(_REQUIRED_KEYS - keys),
            unknown=sorted(keys - _REQUIRED_KEYS),
        )
    selected: dict[str, Any] = {}
    for field in sorted(_REQUIRED_KEYS):
        value = lane.get(field)
        if field in _INTEGER_KEYS:
            if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
                raise _deny(
                    display.text('runtime.manage.vector_selection.positive_integer', field=display.capture(field)), field=field
                )
            selected[field] = value
            continue
        if field in _BOOLEAN_KEYS:
            if not isinstance(value, bool):
                raise _deny(display.text('runtime.manage.vector_selection.boolean', field=display.capture(field)), field=field)
            selected[field] = value
            continue
        if not isinstance(value, str) or not value.strip():
            raise _deny(display.text('runtime.manage.vector_selection.nonempty_string', field=display.capture(field)), field=field)
        selected[field] = value.strip()
        if field.endswith("_revision"):
            if not re.fullmatch(MODEL_REVISION_PATTERN, selected[field]):
                raise _deny(
                    display.text('runtime.manage.vector_selection.snapshot_revision', field=display.capture(field)),
                    field=field,
                    selected=selected[field],
                )
            continue
        if field.endswith("_runtime"):
            if selected[field] not in RUNTIME_IDS:
                raise _deny(
                    display.text('runtime.manage.vector_selection.runtime_selection', field=display.capture(field), runtimes=", ".join(RUNTIME_IDS)),
                    field=field,
                    selected=selected[field],
                    available=list(RUNTIME_IDS),
                )
            continue
        # Only the shape is checked. Which model it names is the operator's declaration, not this
        # module's: the model is the one the setting names, under whichever root holds it.
        selected[field] = selected[field].replace("\\", "/").strip("/")
        _validate_relative(selected[field], field)
    return CodeVectorConfiguration(**selected)


__all__ = [
    "CodeVectorConfiguration",
    "load_code_vector_configuration",
    "validate_current_runtime",
]
