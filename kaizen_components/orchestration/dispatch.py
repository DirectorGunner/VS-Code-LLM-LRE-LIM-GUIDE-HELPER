"""Fan-out write-scope scheduler (v8 M7, plan §5.3 M7 / §A.5, deps M4+M6).

Three multi-engine strategies over the SAME governed adapters (M4 Codex, M6 local-LLM), each with a
distinct write-isolation posture (§A.5 matrix):

- **compare**   -> same prompt to N engines READ-ONLY -> anonymized aggregation + Borda rank (exclude
  self-vote, llm-council) -> synthesis/winner. Write isolation: none is needed because compare REFUSES
  any write-capable lane (a candidate must be read_only).
- **delegate**  -> a read-only planner produces a plan; ONLY the executor gets write scope. The plan is
  DATA composed into the executor's prompt -- never eval/exec/templated as code (local_llm parity).
- **parallel-apply** -> N writers concurrently, ONE git worktree per writer (the §A.5 invariant: one
  writable workspace per active writer). Lifecycle per §A.3/§A.5: create -> record -> work ->
  LEDGER-COMMIT -> teardown, where teardown is DESTRUCTIVE-AFTER-COMMIT (ledger #18): the writer's
  terminal subagent span is emitted BEFORE any worktree removal, and a removal failure retries with
  backoff then QUARANTINES (never blocks finalize, never raises). Worktree creation is MAX_PATH-aware
  (ledger #22): the path length is pre-checked BEFORE any git call.

Engine-agnostic seam (the LANE protocol): the Codex adapter returns NO answer text (raw notifications
reach on_event only; the fake app-server emits no prose), so a lane is an OPAQUE answer-producer -- any
object with ``.name`` (str), ``.read_only`` (bool), ``.run(prompt) -> {text, turns_used, status}`` and
an optional ``.kill()``. Two adapter-backed constructors ship (:func:`lane_from_local_llm`,
:func:`lane_from_codex`); a third-engine lane (M-CLAUDE) drops in behind the same protocol.

Every strategy mints a shared ``dispatch_group_id`` and stamps it (plus ``strategy`` and the leg role)
into EVERY recorder event payload, so a fan-out is one correlatable ledger group. A per-dispatch
:class:`CostCeiling` is ADMISSION CONTROL over the summed ``turns_used``: once the budget is spent, no
NEW leg starts (a truthful ``close_canceled``, code CEILING_HIT). A leg admitted under budget runs to
completion, so the final sum can overshoot by at most that one leg's cost -- a leg's turn count is not
knowable before it runs (bound a lane's own ``max_turns`` to bound the overshoot).

Dispatch-level events use T6 ``subagent`` terminals, ``finalization`` terminals, and non-terminal
``verification/point`` diagnostics such as a malformed ballot. The recorder sink is the same
never-raise ``_emit`` shape M4/M6 adapters use; tests capture events in a list.

This module owns no DB and no backend import; it MAY use subprocess for git worktree ops (orchestration/
is import-guard allowlisted). Git is resolved through :func:`shutil.which` so the Windows ``git`` shim
is found. All logging goes to the injected logger; stdout stays pristine.
"""

from __future__ import annotations

from .dispatch_support import (
    Any,
    CEILING_HIT,
    Callable,
    CostCeiling,
    DENIED_MAX_PATH,
    DENIED_WRITER_PLANNER,
    DENIED_WRITE_LANE_IN_COMPARE,
    DENIED_WRITE_TOOL_IN_READONLY_LANE,
    DispatchError,
    Dispatcher,
    LANE_ERROR,
    MALFORMED_BALLOT,
    Mapping,
    Path,
    Sequence,
    TEARDOWN_QUARANTINED,
    WRITER_ERROR,
    WorktreeManager,
    _AdapterLane,
    _FENCE_LANGS,
    _WRITE_EXEC_VERBS,
    annotations,
    json,
    shutil,
    subprocess,
    sys,
    threading,
    time,
    uuid,
)
from .dispatch_voting.lane_voting import (
    _default_git_runner,
    _delegate_exec_prompt,
    _format_anonymized,
    _index_to_label,
    _rank_prompt,
    _unwrap_single_fence,
    borda_tally,
    borda_winner,
    lane_from_codex,
    lane_from_local_llm,
    parse_ballot,
)

__all__ = [
    "Any",
    "CEILING_HIT",
    "Callable",
    "CostCeiling",
    "DENIED_MAX_PATH",
    "DENIED_WRITER_PLANNER",
    "DENIED_WRITE_LANE_IN_COMPARE",
    "DENIED_WRITE_TOOL_IN_READONLY_LANE",
    "DispatchError",
    "Dispatcher",
    "LANE_ERROR",
    "MALFORMED_BALLOT",
    "Mapping",
    "Path",
    "Sequence",
    "TEARDOWN_QUARANTINED",
    "WRITER_ERROR",
    "WorktreeManager",
    "annotations",
    "borda_tally",
    "borda_winner",
    "json",
    "lane_from_codex",
    "lane_from_local_llm",
    "parse_ballot",
    "shutil",
    "subprocess",
    "sys",
    "threading",
    "time",
    "uuid",
]
