"""In-process sentence-transformers CrossEncoder reranker (opt-in, no server).

Activated via ``KAIZEN_RERANK_BACKEND=sentence-transformers``. Re-scores retrieved chunks
against a query; it orders already-retrieved results and is never
an acceptance authority. The heavy import is deferred to first use; when the opt-in extra is not
installed the backend denies cleanly (pointing at ``requirements-pytorch.txt``). The default is a
fresh, permissive ModernBERT cross-encoder; scoring is deterministic per model+version.
"""

from __future__ import annotations

import threading
from typing import Any

from kaizen_components.language_text import word
from ..denials import KaizenDenied
from ..paths import shown_error

_DEFAULT_MODEL = "cross-encoder/ettin-reranker-150m-v1"  # apache-2.0, ModernBERT, 8192-token context


class CrossEncoderRerankBackend:
    """Provider, `RerankBackend` protocol, opt-in reranker."""
    name = "cross-encoder"

    def __init__(self, *, model: str | None = None) -> None:
        self.model = model or _DEFAULT_MODEL
        self._encoder: Any = None
        self._load_lock = threading.Lock()

    def _load(self) -> Any:
        if self._encoder is not None:
            return self._encoder
        with self._load_lock:
            return self._load_locked()

    def _load_locked(self) -> Any:
        """Load exactly once while _load_lock is held."""
        if self._encoder is not None:
            return self._encoder
        from ..quiet import quiet_stderr

        try:
            with quiet_stderr("sentence_transformers", "transformers"):
                from sentence_transformers import CrossEncoder
        except Exception as error:  # noqa: BLE001 (extra not installed)
            raise KaizenDenied(
                "DENIED_BACKEND_UNAVAILABLE",
                {
                    "backend": self.name,
                    "reason": shown_error(error),
                    "required_action": word('runtime.backends.required_action.install_opt_extra_pip'),
                },
                exit_code=2,
            ) from error
        try:
            with quiet_stderr("sentence_transformers", "transformers"):
                self._encoder = CrossEncoder(self.model)
        except Exception as error:  # noqa: BLE001 (bad model name / download failure / old sentence-transformers)
            raise KaizenDenied(
                "DENIED_BACKEND_MODEL",
                {
                    "backend": self.name,
                    "model": self.model,
                    "reason": shown_error(error),
                    "required_action": word('runtime.backends.required_action.check_model_name_sentence'),
                },
                exit_code=2,
            ) from error
        return self._encoder

    def rank(self, query: str, passages: list[str]) -> list[float]:
        """Return one score per passage; the tokenizer truncates inputs at its context limit."""
        if not passages:
            return []
        encoder = self._load()
        scores = encoder.predict([[query, passage] for passage in passages])
        return [float(score) for score in scores]

    def probe(self) -> dict[str, Any]:
        """Note it round-trips real inference to surface load/download denials early and returns a capability descriptor."""
        self.rank("probe", ["hello world"])
        return {"backend": self.name, "kind": "rerank", "model": self.model, "in_process": True}
