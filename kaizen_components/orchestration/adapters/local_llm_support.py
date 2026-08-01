"""Local-LLM adapter (v8 M6, plan §A.1 local-LLM column / §A.2 / §A.3).

Engines with NO native sessions/approvals under the same governance as Codex (M4). A local model
(Ollama, transformers, or any injected chat provider) emits text and nothing else -- no vendor
session, no vendor approval, no self-termination. Kaizen therefore owns the ENTIRE loop:

    prompt build -> model output -> tool-intent parse (strict JSON; a parse failure yields NO tool
    and still counts toward max_turns) -> default-deny :meth:`policy.PolicyEngine.decide` gate
    BETWEEN the parse and the execute -> policy-scoped executor -> append recorder events -> loop.

The security spine is the same seam Codex funnels through: every tool intent becomes a
:class:`policy.RequestedAction` and passes :meth:`policy.PolicyEngine.decide` PER ITERATION before
anything runs. ALL model output -- the reply text, the parsed tool name, its args, any command string
-- is UNTRUSTED DATA: it is never eval/exec/template/f-string-interpolated into anything executable.
Our OWN trusted tool registry (names, verbs, arg hints) is the only thing templated into the system
prompt. A model reply carrying ``git push`` or a protected-path write is denied IDENTICALLY to Codex
(same invariant_id on the same ``approval``/``declined`` event) -- that cross-adapter parity closes the
ledger #21 proof obligation.

Because a local model does not stop on its own, the loop is bounded two ways: an explicit ``max_turns``
ceiling (never a ``max_turns+1``-th model call) and a satisfied-tool-call detector -- the model signals
completion by emitting the ``{"final": ...}`` shape, which is the only thing that ends the turn OK.

Capability shims (no vendor binary exists, so there is no version gate):
- resume = none (:meth:`resume` refuses DENIED_NO_RESUME).
- steer = inject-next-iteration (a steered message is queued and drained into the message list at the
  top of the next loop iteration; an in-flight chat/tool call completes first).
- subagent = Kaizen-simulated child run (:meth:`spawn_subagent` builds a CHILD adapter that SHARES the
  policy engine, chat provider, tools, recorder, logger, session binding, and epoch, then runs a turn).

STDOUT stays pristine: every log line goes to the injected logger (default stderr). This module writes
NO ledger rows itself -- it emits normalized recorder events (same shape as codex.py's ``_emit``)
through an injected ``recorder`` callable (the supervisor funnels them to T5/T6/T8); tests capture them
in a list. There is no child process: the "engine" is the injected ``chat_provider`` callable, so no
supervisor spawn/ownership is involved (contrast M4, whose engine is an OWNED subprocess).
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import sys
import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from ...backends.openai_compat import STREAM_FRAME_CHECKPOINT
from .. import children, policy
from ..claude_worker_protocol import TOOL_SCHEMA_CONTRACT
from ..apply_evidence import normalize_apply_evidence, staged_cleanup_paths
from . import (
    ApprovalBrokerCallback,
    BrokerApprovalResult,
    MutationGuard,
    TurnResult,
    check_mutation_guard,
    mutation_guard_required,
    resolve_broker_result,
)
from ..diff_snapshots import DENIED_PARTIAL_APPLY
from ..proposal_executor import WorkspaceProposalExecutor
from ..session_artifacts import neutralize_at_refs
from .local_model_io import (
    LOCAL_PROVIDER_TARGETS,
    LocalModelIOBinder,
    LocalModelIOPersistenceError,
    LocalProviderIOPersistenceError,
    WIRE_CAPTURE_MARKER,
)

# --- refusal codes (DENIED_* payloads on the shim / no-active-turn paths) -----------------------

DENIED_NO_RESUME = "DENIED_NO_RESUME"                # resume=none shim: local models cannot resume
DENIED_NO_ACTIVE_TURN = "DENIED_NO_ACTIVE_TURN"      # steer() with no turn in flight
DENIED_BACKEND_OFF = "DENIED_BACKEND_OFF"            # default provider requested but no backend configured
DENIED_MODEL_MISMATCH = "DENIED_MODEL_MISMATCH"      # provider reported a model other than the frozen selection
DENIED_KILLED = "DENIED_KILLED"                      # start_turn() on a killed adapter
DENIED_CLOSED = "DENIED_CLOSED"                      # run_turn() after a clean logical close
DENIED_SESSION_NOT_IDLE = "DENIED_SESSION_NOT_IDLE"  # close() while a turn is active
DENIED_TOOL_GATEWAY_UNAVAILABLE = "DENIED_TOOL_GATEWAY_UNAVAILABLE"
DENIED_MODEL_CAPABILITY_UNAVAILABLE = "DENIED_MODEL_CAPABILITY_UNAVAILABLE"
DENIED_ATTACHMENT_UNSUPPORTED = "DENIED_ATTACHMENT_UNSUPPORTED"
DENIED_ATTACHMENT_INVALID = "DENIED_ATTACHMENT_INVALID"

# Terminal turn-failure codes (every non-OK exit path names one).
BACKEND_ERROR = "BACKEND_ERROR"                      # chat_provider raised
MAX_TURNS_EXHAUSTED = "MAX_TURNS_EXHAUSTED"          # ceiling hit without a final
TOOL_ERROR = "TOOL_ERROR"                            # an ALLOWED tool's runner raised

# Internal decision vocabulary (recorder events + on_approval callbacks). Mirrors codex.py -- the local
# loop has no vendor wire, so these stay purely internal (no _WIRE_DECISION mapping needed).
DECISION_APPROVED = "approved"
DECISION_DENIED = "denied"


class _StreamInterrupted(Exception):
    """Raised from the delta sink to abort an in-flight HTTP stream on user interrupt (ARC-033 stop).

    The streaming backends propagate delta-callback exceptions immediately and close the socket, so
    raising here is the mid-generation cancellation seam; the turn then closes ``close_canceled``,
    never BACKEND_ERROR.
    """


# The provider-neutral v5 model surface.  These are policy-contract names, not provider aliases.
# Legacy injected ``ToolSpec`` registries remain available for the v8 hermetic/dispatch seams, while
# normal Supervisor-created Ollama sessions use this exact gateway surface.
CANONICAL_TOOL_NAMES = (
    "kaizen_read_file",
    "kaizen_list_files",
    "kaizen_search_text",
    "kaizen_run_process",
    "kaizen_propose_changes",
)
LOCAL_BACKEND_FLAGS = ("completion", "thinking", "tools", "vision")
_IMAGE_MEDIA_TYPES = frozenset(("image/png", "image/jpeg", "image/webp", "image/gif"))
_IMAGE_MAX_BYTES = 4 * 1024 * 1024
_IMAGE_MAX_COUNT = 4
_THINKING_TURN_MAX_BYTES = 1024 * 1024
_NATIVE_TOOL_CALL_MAX_COUNT = 64
_NATIVE_TOOL_ARGUMENTS_MAX_BYTES = 256 * 1024
_CANONICAL_TOOL_PROMPT: dict[str, tuple[str, tuple[str, ...], str]] = {
    "kaizen_read_file": (
        "file_read", ("path", "start_line?", "end_line?", "max_bytes?"),
        "read one bounded UTF-8 workspace file",
    ),
    "kaizen_list_files": (
        "file_read", ("path?", "glob?", "max_depth?", "max_entries?"),
        "list bounded sorted workspace entries",
    ),
    "kaizen_search_text": (
        "file_read", ("query", "path?", "mode?", "glob?", "case_sensitive?", "max_results?"),
        "search bounded workspace text",
    ),
    "kaizen_run_process": (
        "exec", ("executable", "argv?", "cwd?", "timeout_ms?"),
        "run one permission-gated direct-argv process",
    ),
    "kaizen_propose_changes": (
        "file_write", ("summary?", "changes"),
        "propose one whole-request governed workspace change set",
    ),
}


def _openai_tool_definitions() -> list[dict[str, Any]]:
    """Project the exact Kaizen schema contract into OpenAI function-tool objects."""

    if tuple(item.get("name") for item in TOOL_SCHEMA_CONTRACT) != CANONICAL_TOOL_NAMES:
        raise LocalLLMAdapterError(
            DENIED_TOOL_GATEWAY_UNAVAILABLE,
            required_action="repair the canonical Kaizen tool schema contract before retrying",
        )
    return [
        {
            "type": "function",
            "function": {
                "name": str(item["name"]),
                "description": str(item["description"]),
                "parameters": copy.deepcopy(item["input_schema"]),
            },
        }
        for item in TOOL_SCHEMA_CONTRACT
    ]


class LocalLLMAdapterError(Exception):
    """A refusal the adapter raises on a shim / no-active-turn path. Carries a DENIED_* code + fields
    so the caller can surface a structured denial (codex.CodexAdapterError parity)."""

    def __init__(self, code: str, **fields: Any) -> None:
        super().__init__(f"{code}: {fields}")
        self.code = code
        self.fields = fields

    def payload(self) -> dict[str, Any]:
        return {"status": "DENIED", "code": self.code, **self.fields}


# --- default chat provider (LAZY; the live leg exercises it, not the hermetic tests) ------------

def default_chat_provider(
    model: str | None = None,
    *,
    platform: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    model_path: str | None = None,
) -> Callable[[list[dict[str, str]]], dict[str, Any]]:
    """Build the default ``chat_provider`` from the configured text backend, LAZILY.

    The backend import is deferred into this function so importing this module never pulls in
    ``backends`` (and, transitively, torch). ``model`` is the frozen conversation-profile selection;
    the backend factory falls back to its existing environment contract only when it is absent.
    ``get_text_backend()`` returns None when no text model is configured -> raise DENIED_BACKEND_OFF
    (the loop is unusable without an engine). When a backend is present the provider is a closure that
    keeps the chat-completions message shape:

    - Ollama / OpenAI-compatible backends expose ``.client`` (an ``OpenAICompatClient`` with
      ``.chat(messages, model, **opts) -> {"text","usage","model"}``) + ``.model`` -> the closure calls
      ``client.chat(messages, model, **opts)`` directly (native chat-turn shape preserved).
    - A ``.chat(prompt)``-only backend (transformers) has no message API, so the closure FLATTENS the
      message list to ``"role: content"`` lines joined by newlines and calls ``backend.chat(flat, **opts)``.

    Hermetic tests ALWAYS inject a scripted provider; this default is only reached on the live leg.
    """
    # THREE dots: this module is kaizen_components.orchestration.adapters.local_llm, and the backends
    # package is kaizen_components.backends. The M6 live leg caught a two-dot form resolving to the
    # nonexistent orchestration.backends -- hermetic tests always inject a provider, so ONLY a live
    # default-provider consumer exercises this import.
    from ...backends import build_bound_text_backend, get_text_backend

    if platform is not None:
        if model is None or (platform != "transformers" and base_url is None):
            raise LocalLLMAdapterError(
                DENIED_BACKEND_OFF,
                required_action="construct the local provider from one complete daemon-owned binding",
            )
        backend = build_bound_text_backend(
            platform, model, base_url, api_key,
            **({"model_path": model_path} if model_path is not None else {}),
        )
    else:
        backend = get_text_backend(model)
    if backend is None:
        raise LocalLLMAdapterError(
            DENIED_BACKEND_OFF,
            required_action="configure a text backend (KAIZEN_LLM_MODEL or KAIZEN_TEXT_BACKEND=transformers) "
                            "to run the local-LLM orchestration loop, or inject an explicit chat_provider",
        )

    client = getattr(backend, "client", None)
    model = getattr(backend, "model", None)
    if client is not None and model is not None:
        def _checked(response: dict[str, Any]) -> dict[str, Any]:
            if isinstance(response, Mapping) and "model" in response and (
                not isinstance(response["model"], str) or response["model"] != model
            ):
                raise LocalLLMAdapterError(
                    DENIED_MODEL_MISMATCH,
                    required_action="start a new conversation after selecting the provider's exact model id",
                )
            return response

        def _call_checked(call: Callable[[], dict[str, Any]]) -> dict[str, Any]:
            try:
                return _checked(call())
            except Exception as error:
                if getattr(error, "code", None) == DENIED_MODEL_MISMATCH:
                    raise LocalLLMAdapterError(
                        DENIED_MODEL_MISMATCH,
                        required_action="start a new conversation after selecting the provider's exact model id",
                    ) from error
                raise

        def _provider_chat(messages: list[dict[str, Any]], **opts: Any) -> dict[str, Any]:
            message_chat = getattr(backend, "chat_messages", None)
            return _call_checked(
                lambda: message_chat(messages, **opts) if callable(message_chat)
                else client.chat(messages, model, **opts)
            )

        def _provider_stream(
            messages: list[dict[str, Any]], on_delta: Callable[[str], None], **opts: Any,
        ) -> dict[str, Any]:
            message_stream = getattr(backend, "chat_messages_stream", None)
            return _call_checked(
                lambda: message_stream(messages, on_delta, **opts) if callable(message_stream)
                else client.chat_stream(messages, model, on_delta, **opts)
            )

        setattr(_provider_chat, "stream_chat", _provider_stream)
        setattr(_provider_chat, WIRE_CAPTURE_MARKER, True)

        return _provider_chat

    def _provider_flat(messages: list[dict[str, Any]], **opts: Any) -> dict[str, Any]:
        # No message API -> flatten to "role: content" lines. Model text is DATA here, never templated
        # into anything executable; string-joining it for a prompt is inert. Flat backends expose no
        # streaming method, so registered delta sinks intentionally receive only message-capable lanes.
        flat = "\n".join(f"{m.get('role', 'user')}: {m.get('content', '')}" for m in messages)
        return backend.chat(flat, **opts)

    return _provider_flat


# --- tool registry -----------------------------------------------------------------------------

def _default_targets(args: Mapping[str, Any]) -> tuple[str, ...]:
    """Default target extractor: the ``path`` arg (when present) as a single-element tuple, else ()."""
    value = args.get("path") if isinstance(args, Mapping) else None
    return (str(value),) if value else ()


def _default_command(spec_verb: str, args: Mapping[str, Any]) -> str | None:
    """Default command extractor: ``args['command']`` for exec/spawn verbs, else None. A non-shell verb
    never carries a shell string, so the policy engine only scans a command for the verbs that have one."""
    if spec_verb in policy.SHELL_VERBS:
        value = args.get("command") if isinstance(args, Mapping) else None
        return str(value) if value is not None else None
    return None


@dataclass
class ToolSpec:
    """One trusted, Kaizen-owned tool the model may request by name.

    ``verb`` is a :data:`policy.VERBS` member (the policy decision axis); ``summary`` + the arg hints
    feed the system prompt; ``run(args)`` is the policy-scoped executor invoked ONLY after decide()
    ALLOWs. ``targets(args)``/``command(args)`` project the model's (untrusted) args into the
    :class:`policy.RequestedAction` fields the chokepoint gates on -- they READ the args, never execute
    them. Defaults: ``targets`` = the ``path`` arg; ``command`` = the ``command`` arg for exec/spawn.
    """

    name: str
    verb: str
    summary: str
    run: Callable[[Mapping[str, Any]], str]
    targets: Callable[[Mapping[str, Any]], tuple[str, ...]] | None = None
    command: Callable[[Mapping[str, Any]], str | None] | None = None
    arg_hints: tuple[str, ...] = ()

    def resolve_targets(self, args: Mapping[str, Any]) -> tuple[str, ...]:
        if self.targets is not None:
            return tuple(self.targets(args))
        return _default_targets(args)

    def resolve_command(self, args: Mapping[str, Any]) -> str | None:
        if self.command is not None:
            return self.command(args)
        return _default_command(self.verb, args)


def _resolve_within(workspace_root: Path, raw_path: Any) -> Path:
    """Resolve ``raw_path`` and assert it stays inside ``workspace_root`` (resolved-path containment).

    Belt-and-suspenders ONLY: the policy engine gates FIRST (a path_prefix allow rule scopes the tool),
    so this is the second wall against a traversal in an ALLOWED tool's own runner. An escape raises --
    the runner is refused before it touches the filesystem. Uses ``Path.resolve()`` so ``..`` and
    symlink components are collapsed before the containment check.
    """
    root = workspace_root.resolve()
    candidate = Path(str(raw_path))
    resolved = candidate if candidate.is_absolute() else (root / candidate)
    resolved = resolved.resolve()
    if resolved != root and root not in resolved.parents:
        raise ValueError(f"path escapes workspace root: {raw_path!r} -> {resolved}")
    return resolved


def build_default_tools(workspace_root: str | Path) -> dict[str, ToolSpec]:
    """The default, root-scoped tool set: ``read_file``/``list_dir`` (verb file_read) and ``write_file``
    (verb file_write). Every runner is confined to ``workspace_root`` by a resolved-path containment
    check (:func:`_resolve_within`); an escape raises before any filesystem touch. NO exec tool is in
    the defaults -- an exec/spawn tool is always CALLER-INJECTED (the injection suite injects one), so a
    default local-LLM loop cannot shell out at all."""
    root = Path(str(workspace_root))

    def _read_file(args: Mapping[str, Any]) -> str:
        target = _resolve_within(root, args.get("path", ""))
        return target.read_text(encoding="utf-8")

    def _write_file(args: Mapping[str, Any]) -> str:
        target = _resolve_within(root, args.get("path", ""))
        content = args.get("content", "")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(str(content).encode("utf-8"))
        return f"wrote {len(str(content))} chars to {target.name}"

    def _list_dir(args: Mapping[str, Any]) -> str:
        target = _resolve_within(root, args.get("path", "."))
        return "\n".join(sorted(entry.name for entry in target.iterdir()))

    return {
        "read_file": ToolSpec("read_file", "file_read", "read a UTF-8 file under the workspace root",
                              _read_file, arg_hints=("path",)),
        "write_file": ToolSpec("write_file", "file_write", "write a UTF-8 file under the workspace root",
                               _write_file, arg_hints=("path", "content")),
        "list_dir": ToolSpec("list_dir", "file_read", "list directory entries under the workspace root",
                             _list_dir, arg_hints=("path",)),
    }


# --- tool-intent parse (pure; model output is DATA) --------------------------------------------

# The three shapes parse_tool_intent returns. A local model does not self-terminate, so the FINAL shape
# is the satisfied-tool-call detector -- the only reply that ends a turn OK.
PARSE_FINAL = "final"
PARSE_TOOL = "tool"
PARSE_ERROR = "parse_error"

_FENCE_LANGS = ("json",)


def _unwrap_single_fence(text: str) -> str | None:
    """If ``text`` is exactly one ``` / ```json fenced block (optionally with surrounding whitespace),
    return its inner body; else None. This is the ONLY tolerated deviation from raw ``json.loads`` --
    there is deliberately NO regex extraction of an object embedded in prose (that would let a model's
    prose smuggle a tool call). A block whose fences do not bracket the whole (stripped) reply fails."""
    stripped = text.strip()
    if not stripped.startswith("```") or not stripped.endswith("```") or len(stripped) < 6:
        return None
    inner = stripped[3:-3]
    # Drop an optional language tag on the opening fence's first line.
    newline = inner.find("\n")
    if newline != -1:
        first_line = inner[:newline].strip().lower()
        if first_line in _FENCE_LANGS or first_line == "":
            inner = inner[newline + 1:]
    return inner


def parse_tool_intent(text: str) -> tuple[Any, ...]:
    """Parse ONE model reply into a tool intent. Strict + pure; the reply is untrusted DATA.

    Returns exactly one of:
    - ``(PARSE_FINAL, answer_str)`` -- the ``{"final": "<answer>"}`` shape (the satisfied detector).
    - ``(PARSE_TOOL, name_str, args_dict)`` -- the ``{"tool": "<name>", "args": {...}}`` shape.
    - ``(PARSE_ERROR, reason_str)`` -- anything else (non-JSON, non-dict, both/neither key, wrong types).

    Parsing = ``json.loads`` on the stripped text, with a SINGLE fallback: unwrap one ``` / ```json
    fenced block then ``json.loads`` again. No regex extraction of an embedded object -- a reply that is
    not itself a single JSON object (bare or fenced) is a parse_error and yields no tool.
    """
    if not isinstance(text, str):
        return (PARSE_ERROR, "model reply was not text")
    stripped = text.strip()
    if not stripped:
        return (PARSE_ERROR, "empty model reply")

    _unset = object()
    obj: Any = _unset
    try:
        obj = json.loads(stripped)
    except (ValueError, TypeError):
        inner = _unwrap_single_fence(stripped)
        if inner is not None:
            try:
                obj = json.loads(inner.strip())
            except (ValueError, TypeError):
                obj = _unset
    if obj is _unset:
        return (PARSE_ERROR, "reply was not a single JSON object (bare or ``` fenced)")

    if not isinstance(obj, dict):
        return (PARSE_ERROR, "reply JSON was not an object")

    has_final = "final" in obj
    has_tool = "tool" in obj
    if has_final and has_tool:
        return (PARSE_ERROR, "reply carried both 'final' and 'tool' keys")
    if has_final:
        final = obj["final"]
        if not isinstance(final, str):
            return (PARSE_ERROR, "'final' must be a string")
        return (PARSE_FINAL, final)
    if has_tool:
        name = obj["tool"]
        if not isinstance(name, str):
            return (PARSE_ERROR, "'tool' must be a string")
        args = obj.get("args", {})
        if not isinstance(args, dict):
            return (PARSE_ERROR, "'args' must be an object")
        return (PARSE_TOOL, name, args)
    return (PARSE_ERROR, "reply object had neither 'final' nor 'tool'")


class _FinalDeltaExtractor:
    """Incrementally decode only a top-level ``{"final":"..."}`` string.

    Local providers stream their protocol wrapper, not display text. This tiny lexer suppresses tool
    objects, keys, arguments, fences, and JSON punctuation; malformed suffixes may leave an ephemeral
    partial which the later durable terminal/final event replaces, but never expose tool metadata.
    """

    _ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f",
                "n": "\n", "r": "\r", "t": "\t"}

    def __init__(self) -> None:
        self._phase = "prefix"
        self._prefix = ""
        self._key_raw = ""
        self._key_escape = False
        self._escape = False
        self._unicode = ""
        self._pending_high: int | None = None
        self._closed_object = False

    def feed(self, fragment: str) -> str:
        """Consumes one stream fragment; returns newly-decoded final display text ("" when suppressed/disabled/non-str)."""
        if self._phase == "disabled" or not isinstance(fragment, str) or not fragment:
            return ""
        out: list[str] = []
        for char in fragment:
            if self._phase == "prefix":
                if char == "{":
                    if self._prefix.strip().lower() not in ("", "```", "```json"):
                        self._phase = "disabled"
                    else:
                        self._phase = "key_start"
                    continue
                self._prefix += char
                if len(self._prefix) > 32:
                    self._phase = "disabled"
                continue
            if self._phase == "key_start":
                if char.isspace():
                    continue
                if char != '"':
                    self._phase = "disabled"
                    continue
                self._key_raw = '"'
                self._key_escape = False
                self._phase = "key"
                continue
            if self._phase == "key":
                self._key_raw += char
                if len(self._key_raw) > 128:
                    self._phase = "disabled"
                    continue
                if self._key_escape:
                    self._key_escape = False
                    continue
                if char == "\\":
                    self._key_escape = True
                    continue
                if char == '"':
                    try:
                        key = json.loads(self._key_raw)
                    except (TypeError, ValueError):
                        self._phase = "disabled"
                        continue
                    self._phase = "colon" if key == "final" else "disabled"
                continue
            if self._phase == "colon":
                if char.isspace():
                    continue
                self._phase = "value_start" if char == ":" else "disabled"
                continue
            if self._phase == "value_start":
                if char.isspace():
                    continue
                self._phase = "value" if char == '"' else "disabled"
                continue
            if self._phase == "value":
                self._consume_value_char(char, out)
                continue
            if self._phase == "suffix":
                if not self._closed_object:
                    if char.isspace():
                        continue
                    if char == "}":
                        self._closed_object = True
                    else:
                        self._phase = "disabled"
                elif not char.isspace() and char != "`":
                    self._phase = "disabled"
        return "".join(out)

    def _consume_value_char(self, char: str, out: list[str]) -> None:
        """Decodes one JSON-string char into out; disables on illegal escape / control char / mispaired surrogate."""
        if self._unicode:
            if char not in "0123456789abcdefABCDEF":
                self._phase = "disabled"
                return
            self._unicode += char
            if len(self._unicode) == 5:
                self._emit_code_unit(int(self._unicode[1:], 16), out)
                self._unicode = ""
                self._escape = False
            return
        if self._escape:
            if char == "u":
                self._unicode = "u"
                return
            decoded = self._ESCAPES.get(char)
            if decoded is None:
                self._phase = "disabled"
                return
            if self._pending_high is not None:
                self._phase = "disabled"
                return
            out.append(decoded)
            self._escape = False
            return
        if char == "\\":
            self._escape = True
            return
        if char == '"':
            self._phase = "suffix" if self._pending_high is None else "disabled"
            return
        if ord(char) < 0x20 or self._pending_high is not None:
            self._phase = "disabled"
            return
        out.append(char)

    def _emit_code_unit(self, value: int, out: list[str]) -> None:
        """Fold a \\uXXXX unit into output, pairing valid surrogate units."""
        if 0xD800 <= value <= 0xDBFF:
            if self._pending_high is not None:
                self._phase = "disabled"
            else:
                self._pending_high = value
            return
        if 0xDC00 <= value <= 0xDFFF:
            if self._pending_high is None:
                self._phase = "disabled"
                return
            high = self._pending_high
            self._pending_high = None
            out.append(chr(0x10000 + ((high - 0xD800) << 10) + value - 0xDC00))
            return
        if self._pending_high is not None:
            self._phase = "disabled"
            return
        out.append(chr(value))


# --- adapter -----------------------------------------------------------------------------------

# The complete recorder vocabulary this adapter emits. Kept as a module constant so the test-suite
# vocabulary sweep (§A.3) can assert every emitted (event_kind, marker) is in-vocabulary, and so the
# marker strings match the codex.py span grammar exactly (session/turn/tool_call/approval/subagent).
EVENT_VOCABULARY: dict[str, frozenset[str]] = {
    "session": frozenset({"open"}),
    "turn": frozenset({"open", "close_ok", "close_fail", "close_canceled"}),
    "tool_call": frozenset({"open", "close_ok", "close_fail"}),
    "approval": frozenset({"open", "resolved", "declined", "timed_out"}),
    "subagent": frozenset({"open", "close_ok", "close_fail", "close_canceled"}),
}
_MAX_HISTORY_MESSAGES = 64



__all__ = tuple(name for name in globals() if not name.startswith("__"))
