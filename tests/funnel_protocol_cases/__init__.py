"""Plan task 6.3's proof set: the funnel's typed END state (ARC-064, CODEX V-04, P-01).

Three modules, composed into the core lane by ``tests/test_code_vectors_scope``:

- ``version_denial`` — the request-level protocol version and its denial, with no silent fallback.
- ``zero_call_site`` — the per-endpoint zero-call-site proof the removal is gated on.
- ``protocol_fuzz`` — no request shape reaches the shard carrying SQL text, an unknown table, an
  unbounded filter, or a mismatched protocol version.

They live in a subpackage because ``tests/lane_manifest.py`` is a shared registry that validates at
import: a new root ``test_*.py`` would have to be registered there and would break every lane run for
every other agent until it was.
"""
