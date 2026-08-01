"""Bounded prompt-builder models and support data."""

from script_prompt_base import (
    OrderedDict,
    dataclass,
)
@dataclass
class RunEntry:
    """Store every per-run answer from one prompt-generation run.

    All answers are kept in the sibling log's RUN HISTORY zone so the `last`
    command can reproduce the previous prompt exactly, without ever storing
    the generated prompt text itself.
    """

    timestamp: str
    mode: str
    session: str
    llm_target: str
    llm_name: str
    driving_decision: str
    task: str
    audience: str
    consumers_next_action: str
    prompt_output: str
    source_refs: str
    inputs: str
    log_behavior: str
    target_location: str
    constraints: str
    done_looks_like: str
    verification_signal: str
    risk_level: str


@dataclass
class SessionEntry:
    """One named working context, identified by a short root hash.

    Recorded in the log's SESSIONS zone the moment a New session is chosen, so
    Continue can list and resume it later.
    """

    created: str
    root: str
    name: str


# History line keys, in write order, mapped to RunEntry attribute names.
HISTORY_FIELDS = OrderedDict(
    (
        ("mode", "mode"),
        ("session", "session"),
        ("target", "llm_target"),
        ("llm", "llm_name"),
        ("decision", "driving_decision"),
        ("task", "task"),
        ("audience", "audience"),
        ("consumers", "consumers_next_action"),
        ("output", "prompt_output"),
        ("refs", "source_refs"),
        ("inputs", "inputs"),
        ("log", "log_behavior"),
        ("location", "target_location"),
        ("constraints", "constraints"),
        ("done", "done_looks_like"),
        ("verify", "verification_signal"),
        ("risk", "risk_level"),
    )
)



__all__ = tuple(name for name in globals() if not name.startswith("__"))
