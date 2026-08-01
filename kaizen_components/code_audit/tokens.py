"""Fixed, hash-verified whole-file tokenizer for ARC-043."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any


TOKENIZER_RELATIVE_PATH = Path(
    "models/hub/models--Qwen--Qwen3-Embedding-8B/snapshots/"
    "1d8ad4ca9b3dd8059ad90a75d4983776a23d44af/tokenizer.json"
)
TOKENIZER_BYTES = 11_422_947
TOKENIZER_SHA256 = "83cdf8c3a34f68862319cb1810ee7b1e2c0a44e0864ae930194ddb76bb7feb8d"
TOKEN_LIMIT = 32_768


class TokenizerUnavailable(RuntimeError):
    """The fixed tokenizer cannot produce trustworthy counts."""


class AuditTokenizer:
    """Lazily load the one fixed Q11 tokenizer after byte/hash validation."""

    def __init__(self, devroot: Path) -> None:
        self.path = devroot / TOKENIZER_RELATIVE_PATH
        self._tokenizer: Any | None = None

    def _load(self) -> Any:
        if self._tokenizer is not None:
            return self._tokenizer
        try:
            raw = self.path.read_bytes()
        except OSError as error:
            raise TokenizerUnavailable(f"fixed audit tokenizer is unavailable: {self.path}: {error}") from error
        if len(raw) != TOKENIZER_BYTES:
            raise TokenizerUnavailable(
                f"fixed audit tokenizer size mismatch: expected {TOKENIZER_BYTES}, observed {len(raw)}"
            )
        observed = hashlib.sha256(raw).hexdigest()
        if observed != TOKENIZER_SHA256:
            raise TokenizerUnavailable(
                f"fixed audit tokenizer hash mismatch: expected {TOKENIZER_SHA256}, observed {observed}"
            )
        try:
            from tokenizers import Tokenizer

            self._tokenizer = Tokenizer.from_file(str(self.path))
        except Exception as error:
            raise TokenizerUnavailable(f"fixed audit tokenizer could not be loaded: {error}") from error
        return self._tokenizer

    def count_file(self, path: Path) -> int:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise TokenizerUnavailable(f"code file is not readable UTF-8: {path}: {error}") from error
        try:
            return len(self._load().encode(text, add_special_tokens=False).ids)
        except Exception as error:
            raise TokenizerUnavailable(f"fixed audit tokenizer failed for {path}: {error}") from error


__all__ = [
    "AuditTokenizer",
    "TOKENIZER_BYTES",
    "TOKENIZER_RELATIVE_PATH",
    "TOKENIZER_SHA256",
    "TOKEN_LIMIT",
    "TokenizerUnavailable",
]
