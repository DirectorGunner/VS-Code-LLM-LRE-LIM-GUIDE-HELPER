"""Fixed, hash-verified whole-file tokenizer for KAI-202."""

from __future__ import annotations

from kaizen_components import message_display as display

import hashlib
from pathlib import Path
from typing import Any

from kaizen_components.denials import KaizenDenied
from kaizen_components.model_roots import resolve_model_asset


# Pinned by byte count and hash, and deliberately not the configured embedding model:
# Token counts must stay comparable across a model change, so this path names
# one exact tokenizer no matter which model the vector lanes select.
TOKENIZER_RELATIVE_PATH = Path(
    "hub/models--Qwen--Qwen3-Embedding-8B/snapshots/"
    "1d8ad4ca9b3dd8059ad90a75d4983776a23d44af/tokenizer.json"
)
TOKENIZER_BYTES = 11_422_947
TOKENIZER_SHA256 = "83cdf8c3a34f68862319cb1810ee7b1e2c0a44e0864ae930194ddb76bb7feb8d"
TOKEN_LIMIT = 32_768


class TokenizerUnavailable(RuntimeError):
    """The fixed tokenizer cannot produce trustworthy counts."""


class AuditTokenizer:
    """Lazily load the one fixed audit tokenizer after byte/hash validation."""

    def __init__(self) -> None:
        self._path: Path | None = None
        self._tokenizer: Any | None = None

    @property
    def path(self) -> Path:
        """The tokenizer's physical location, found across the declared model roots."""

        if self._path is None:
            try:
                self._path = resolve_model_asset(TOKENIZER_RELATIVE_PATH.as_posix()).path
            except KaizenDenied as error:
                raise display.exception(TokenizerUnavailable, 'core.verify.audit_errors.tokenizer.asset', path=display.capture(TOKENIZER_RELATIVE_PATH.as_posix())) from error
        return self._path

    def _load(self) -> Any:
        if self._tokenizer is not None:
            return self._tokenizer
        try:
            raw = self.path.read_bytes()
        except OSError as error:
            raise display.exception(TokenizerUnavailable, 'core.verify.audit_errors.tokenizer.read', path=display.capture(self.path), error=display.capture(error)) from error
        if len(raw) != TOKENIZER_BYTES:
            raise display.exception(TokenizerUnavailable, 'core.verify.audit_errors.tokenizer.size', expected=display.capture(TOKENIZER_BYTES), observed=display.capture(len(raw)))
        observed = hashlib.sha256(raw).hexdigest()
        if observed != TOKENIZER_SHA256:
            raise display.exception(TokenizerUnavailable, 'core.verify.audit_errors.tokenizer.hash', expected=display.capture(TOKENIZER_SHA256), observed=display.capture(observed))
        try:
            from tokenizers import Tokenizer

            self._tokenizer = Tokenizer.from_file(str(self.path))
        except Exception as error:
            raise display.exception(TokenizerUnavailable, 'core.verify.audit_errors.tokenizer.load', error=display.capture(error)) from error
        return self._tokenizer

    def count_file(self, path: Path) -> int:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise display.exception(TokenizerUnavailable, 'core.verify.audit_errors.tokenizer.utf8', path=display.capture(path), error=display.capture(error)) from error
        try:
            return self.count_text(text)
        except Exception as error:
            raise display.exception(TokenizerUnavailable, 'core.verify.audit_errors.tokenizer.file', path=display.capture(path), error=display.capture(error)) from error

    def count_text(self, text: str) -> int:
        """Count one complete text value with the same fixed, untruncated tokenizer."""

        if not isinstance(text, str):
            raise TypeError("text must be a string")
        try:
            return len(self._load().encode(text, add_special_tokens=False).ids)
        except TokenizerUnavailable:
            raise
        except Exception as error:
            raise display.exception(TokenizerUnavailable, 'core.verify.audit_errors.tokenizer.text', error=display.capture(error)) from error


__all__ = [
    "AuditTokenizer",
    "TOKENIZER_BYTES",
    "TOKENIZER_RELATIVE_PATH",
    "TOKENIZER_SHA256",
    "TOKEN_LIMIT",
    "TokenizerUnavailable",
]
