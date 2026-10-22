"""Bounded script prompt functions."""

from __future__ import annotations

from .interview import (
    draft_from_answers,
    entry_from_answers,
    meta_run_entry,
    run_assist_loop,
    run_interview,
)
from .log import (
    is_enabled,
    memory_file_for,
    write_log,
)
from .prompting import (
    ask_mode,
)
from script_prompt_base import (
    CLOSING_MARKER,
    DEFAULT_RISK,
    KAIZEN_SUMMARY,
    META_EXTENSION_TEMPLATE,
    META_ONLINE_TEMPLATE,
    NEW_SCRIPT_EXTENSION_TEMPLATE,
    NEW_SCRIPT_ONLINE_TEMPLATE,
    ONLINE_BANNED_TOKENS,
    OPENING_MARKER,
    Path,
    TOOL_ROOT,
    RISK_GUIDANCE,
    SCRIPT_STEM,
    datetime,
    os,
    OrderedDict,
)
from script_prompt_support import (
    RunEntry,
    SessionEntry,
)
def ask_run(
    settings: OrderedDict[str, str],
    history: list[RunEntry],
    sessions: list[SessionEntry],
    drafts: "dict[str, RunEntry]",
    devlog: list[str],
    events: list[str],
    active: SessionEntry,
    defaults_source: RunEntry | None,
    reprint_source: RunEntry | None,
) -> RunEntry:
    """Ask the run questions (navigable, target-aware, optional assist) -> RunEntry.

    Every answer is saved to the active session's draft as it is entered, via a
    persist callback, so nothing is lost if the run is interrupted.
    """
    mode = ask_mode(settings, history, sessions, drafts, devlog, reprint_source)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    def persist(current_answers: dict[str, str]) -> None:
        """Save the current answers as the active session's draft, immediately."""
        drafts[active.root] = draft_from_answers(current_answers, mode, active.root, defaults_source)
        write_log(settings, history, sessions, drafts, devlog)

    persist({})  # record the chosen mode immediately under the session

    answers = run_interview(mode, defaults_source, persist)

    if mode == "meta prompt":
        run = meta_run_entry(timestamp, active.root, answers["llm_target"], answers["llm_name"])
        events.append("meta prompt generated (assist not applied)")
    else:
        if is_enabled(settings["assist_mode"]):
            answers = run_assist_loop(
                settings, answers, history, events, devlog, active, persist
            )
        run = entry_from_answers(answers, mode, timestamp, active.root)

    print(
        f"using: session {active.name} [{active.root}] | target {run.llm_target} ({run.llm_name}) | "
        f"assist {settings['assist_mode']} | clipboard {settings['copy_to_clipboard']} | "
        f"backup {settings['backup_mode']}"
    )
    return run


def to_repo_relative_path(value: str) -> str:
    """Convert an absolute or relative path setting into a repo-relative path."""
    raw = value.strip()
    if not raw:
        return "."
    path = Path(raw)
    if path.is_absolute():
        try:
            relative = path.resolve().relative_to(TOOL_ROOT)
        except ValueError:
            relative = Path(os.path.relpath(path, TOOL_ROOT))
    else:
        relative = path
    return relative.as_posix()


def join_repo_relative_path(folder: str, filename: str) -> str:
    """Join a configured folder and file name as a repo-relative path."""
    base = to_repo_relative_path(folder)
    parts = [part for part in base.replace("\\", "/").split("/") if part and part != "."]
    return "/".join((parts or ["."]) + [filename])


def filename_stamp(timestamp: str) -> str:
    """Convert a history timestamp into a filename-safe stamp.

    "2026-06-13 14:10" becomes "20260613-1410". Deriving the stamp from the
    stored run timestamp (not the wall clock) keeps the archive/result-log
    filenames reproducible when `last` rebuilds a previous prompt.
    """
    return timestamp.replace("-", "").replace(":", "").replace(" ", "-")


def build_workflow_paths(settings: OrderedDict[str, str], run: RunEntry) -> tuple[str, str]:
    """Build repo-relative prompt archive and result-log paths (extension mode)."""
    stem = f"{filename_stamp(run.timestamp)}-{SCRIPT_STEM}"
    prompt_path = join_repo_relative_path(settings["prompt_archive_folder"], f"{stem}.md")
    result_path = join_repo_relative_path(settings["result_log_folder"], f"{stem}-results.md")
    return prompt_path, result_path


def build_prompt(settings: OrderedDict[str, str], run: RunEntry) -> str:
    """Render the paste-ready prompt for the run's mode and LLM target."""
    if run.mode == "meta prompt":
        if run.llm_target == "online":
            return META_ONLINE_TEMPLATE.format(
                llm_name=run.llm_name, kaizen_summary=KAIZEN_SUMMARY
            )
        memory_file_abs = str(TOOL_ROOT / memory_file_for(run.llm_name))
        return META_EXTENSION_TEMPLATE.format(
            llm_name=run.llm_name,
            memory_file_abs=memory_file_abs,
            kaizen_summary=KAIZEN_SUMMARY,
        )

    fields = {
        "llm_name": run.llm_name,
        "driving_decision": run.driving_decision,
        "task": run.task,
        "audience": run.audience,
        "consumers_next_action": run.consumers_next_action,
        "prompt_output": run.prompt_output,
        "source_refs": run.source_refs,
        "inputs": run.inputs,
        "log_behavior": run.log_behavior,
        "constraints": run.constraints,
        "risk_level": run.risk_level,
        "risk_guidance": RISK_GUIDANCE.get(run.risk_level, RISK_GUIDANCE[DEFAULT_RISK]),
        "done_looks_like": run.done_looks_like,
        "verification_signal": run.verification_signal,
        "kaizen_summary": KAIZEN_SUMMARY,
    }
    if run.llm_target == "online":
        return NEW_SCRIPT_ONLINE_TEMPLATE.format(**fields)
    memory_file_abs = str(TOOL_ROOT / memory_file_for(run.llm_name))
    prompt_archive_path, result_log_path = build_workflow_paths(settings, run)
    return NEW_SCRIPT_EXTENSION_TEMPLATE.format(
        memory_file_abs=memory_file_abs,
        target_location=run.target_location,
        prompt_archive_path=prompt_archive_path,
        result_log_path=result_log_path,
        **fields,
    )


def build_output(settings: OrderedDict[str, str], run: RunEntry) -> str:
    """Wrap the generated prompt in terminal markers and verify it."""
    prompt = build_prompt(settings, run)
    verify_prompt(prompt, run.mode, run.llm_target, run.llm_name)
    return "\n".join((OPENING_MARKER, prompt, CLOSING_MARKER))


def build_output_safely(settings: OrderedDict[str, str], run: RunEntry) -> str | None:
    """Build the output, or report a verification failure without crashing."""
    try:
        return build_output(settings, run)
    except RuntimeError as exc:
        print(f"Prompt failed verification and was not emitted: {exc}")
        return None


def verify_prompt(prompt: str, mode: str, llm_target: str, llm_name: str) -> None:
    """Raise RuntimeError if the generated prompt is wrong for its target.

    Online prompts must be self-contained (no repo-file references); extension
    prompts must name the memory file they follow.
    """
    lower_prompt = prompt.lower()
    required = [
        "savmi",
        "scope:",
        "adapt:",
        "verify:",
        "manage:",
        "improve:",
        "acceptance criteria",
        "self-contained",
        "docstrings",
        "verification",
    ]
    if mode == "new script prompt":
        required += ["self-review", "problem it solves", "cost of error is"]
    if llm_target == "extension":
        required.append(memory_file_for(llm_name).lower())
        if mode == "new script prompt":
            required += ["inspect the repository", "ask the user where"]
    else:
        required.append("cannot access")

    missing = [item for item in required if item not in lower_prompt]
    if missing:
        raise RuntimeError("generated prompt missing required text: " + ", ".join(missing))

    if llm_target == "online":
        banned = [token for token in ONLINE_BANNED_TOKENS if token in lower_prompt]
        if banned:
            raise RuntimeError(
                "online prompt references repo-only items: " + ", ".join(banned)
            )
    if "[" in prompt or "]" in prompt:
        raise RuntimeError("generated prompt still contains bracket placeholders")

__all__ = tuple(name for name in globals() if not name.startswith("__"))
