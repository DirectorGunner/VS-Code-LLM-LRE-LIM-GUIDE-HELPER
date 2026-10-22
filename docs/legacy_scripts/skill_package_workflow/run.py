"""Bounded skill package prompt functions."""

from __future__ import annotations

from .assist import (
    run_assist_loop,
)
from .basics import (
    LEDGER_PAGE_THRESHOLD,
    abs_repo_path,
    default_seed_sources,
    is_enabled,
    resolve_local_path,
    skill_dir_exists,
    write_log,
)
from .interview import (
    INTERVIEW_STEPS,
    draft_from_answers,
    entry_from_answers,
    run_interview,
)
from .prompts import (
    ask_yes_no,
)
from .sources import (
    ask_mode,
    source_summary_line,
)
from skill_package_prompt_base import (
    BACK,
    Path,
    QuitRequested,
    TOOL_ROOT,
    SCRIPT_STEM,
    datetime,
    os,
    resolved_observation_method,
    OrderedDict,
)
from skill_package_prompt_support import (
    SourceEntry,
    RunEntry,
    SessionEntry,
)
# ---- Run orchestration ------------------------------------------------------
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
    """Ask the run questions (navigable, with source registry and optional assist).

    Every answer and every registry change is saved to the active session's draft
    as it happens, via a persist callback, so nothing is lost if the run is
    interrupted. ``reprint_source`` is the last completed run used by r/last.
    """
    mode = ask_mode(settings, history, sessions, drafts, devlog, reprint_source=reprint_source)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    if defaults_source is not None and defaults_source.sources:
        sources = [SourceEntry.from_dict(src.to_dict()) for src in defaults_source.sources]
    else:
        sources = default_seed_sources()

    def persist(current_answers: dict[str, str]) -> None:
        """Save the current answers and sources as the active session's draft."""
        drafts[active.root] = draft_from_answers(current_answers, sources, mode, active.root, defaults_source)
        write_log(settings, history, sessions, drafts, devlog)

    persist({})  # record the mode + seeded sources immediately under the session

    assist_on = is_enabled(settings["assist_mode"])
    answers: dict[str, str] = {}
    stage = "interview"
    # Back-chain: interview <-> assist <-> confirm. `:b` at any stage steps back to the
    # previous stage; re-entering the interview lands on the last question with prior
    # answers prefilled, so `:b` walks back to edit anything, then Enter moves forward.
    while True:
        if stage == "interview":
            start_index = 0 if not answers else len(INTERVIEW_STEPS) - 1
            answers = run_interview(defaults_source, sources, persist, answers, start_index)
            stage = "assist" if assist_on else "confirm"
        elif stage == "assist":
            result = run_assist_loop(settings, answers, sources, history, events, devlog, active, persist)
            if result is BACK:
                stage = "interview"
                continue
            answers = result
            stage = "confirm"
        else:  # confirm
            run = entry_from_answers(answers, sources, mode, timestamp, active.root)
            usable = sum(1 for src in run.sources if src.is_usable())
            print(
                f"using: session {active.name} [{active.root}] | target {run.target_agents} | "
                f"sources {usable}/{len(run.sources)} usable | assist {settings['assist_mode']} | "
                f"clipboard {settings['copy_to_clipboard']} | backup {settings['backup_mode']}"
            )
            show_review(run)
            exists = skill_dir_exists(run.skill_slug)
            if run.build_intent == "new" and exists:
                print(
                    f"  Warning: .agents/skills/{run.skill_slug}/ already EXISTS but build intent is "
                    "'new'. The prompt will tell the agent to stop and ask before overwriting; consider "
                    "build intent 'update' or a different slug."
                )
            elif run.build_intent == "update" and not exists:
                print(
                    f"  Warning: build intent is 'update' but .agents/skills/{run.skill_slug}/ does not "
                    "exist yet; the agent will have nothing to update."
                )
            decision = ask_yes_no("Generate the prompt with these answers?", "y", allow_back=True)
            if decision is BACK:
                stage = "assist" if assist_on else "interview"
                continue
            if not decision:
                raise QuitRequested
            return run


def show_review(run: RunEntry) -> None:
    """Print the final review screen: every answer plus the full source list."""
    print("\n==== REVIEW - confirm before generating ====")
    print(f"  skill name:   {run.skill_name}")
    print(f"  skill slug:   {run.skill_slug}")
    print(f"  build intent: {run.build_intent}")
    print(f"  purpose:      {run.skill_purpose}")
    print(f"  target:       {run.target_agents}")
    print(f"  category:     {run.skill_category}")
    print(f"  triggers:     {run.trigger_conditions}")
    print(f"  examples:     {run.example_tasks}")
    print(f"  negatives:    {run.negative_triggers}")
    print(f"  workflow:     {run.user_workflow}")
    print(f"  files:        {run.files_to_generate}")
    print(f"  doc depth:    {run.doc_depth}")
    print(f"  verification: {run.verification_requirements}")
    print(f"  gotchas:      {run.known_gotchas}")
    print(f"  quality:      {run.quality_rubric}")
    print(f"  observation:  {resolved_observation_method(run)}")
    print(f"  privacy:      {run.privacy_constraints}")
    print(f"  out of scope: {run.out_of_scope}")
    print(f"  risk level:   {run.risk_level}")
    print(f"  src license:  {run.source_license}")
    print(f"  parallelism:  {run.parallelism}")
    print(f"  memory policy:{run.memory_file_policy}")
    print(f"  subagent rev: {run.subagent_review_policy}")
    print("  sources:")
    if run.sources:
        for index, src in enumerate(run.sources, start=1):
            print(source_summary_line(index, src))
    else:
        print("    (none)")
    print("============================================")


# ---- Paths for the generated prompt -----------------------------------------
def to_repo_relative_path(value: str) -> str:
    """Return a repo-relative path when possible, preserving cross-drive absolute paths."""
    raw = value.strip()
    if not raw:
        return "."
    path = Path(raw)
    if path.is_absolute():
        try:
            relative = path.resolve().relative_to(TOOL_ROOT)
        except ValueError:
            try:
                relative = Path(os.path.relpath(path, TOOL_ROOT))
            except ValueError:
                return path.as_posix()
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
    stored run timestamp keeps the archive/result-log filenames reproducible
    when r/last rebuilds a previous prompt.
    """
    return timestamp.replace("-", "").replace(":", "").replace(" ", "-")


def build_workflow_paths(settings: OrderedDict[str, str], run: RunEntry) -> tuple[str, str]:
    """Build ABSOLUTE (POSIX) prompt-archive and result-log paths for the run.

    Folder settings are declared repo-relative; they are resolved to absolute here so the
    generated prompt shows fully-qualified destinations.
    """
    stem = f"{filename_stamp(run.timestamp)}-{SCRIPT_STEM}-{run.skill_slug}"
    archive_dir = resolve_local_path(settings["prompt_archive_folder"]).resolve()
    result_dir = resolve_local_path(settings["result_log_folder"]).resolve()
    return (archive_dir / f"{stem}.md").as_posix(), (result_dir / f"{stem}-results.md").as_posix()


# ---- Build prompt + verify --------------------------------------------------
def render_sources_block(sources: list, fetch_dir_abs: str = "") -> str:
    """Render the registered sources as a numbered block for the prompt."""
    if not sources:
        return "(no sources registered)"
    lines = []
    for index, src in enumerate(sources, start=1):
        lines.append(
            f"{index}. {src.label}, type: {src.stype}; priority: {src.priority}; trust: {src.trust}\n"
            f"   location: {src.location}\n"
            f"   intended use: {src.intended_use or 'not specified'}\n"
            f"   content handling: {src.content_instruction(fetch_dir_abs)}"
        )
    return "\n".join(lines)


def claude_adaptation_note(target_agents: str, slug: str) -> str:
    """Note the single-copy/junction reality when Claude is a target (no second copy to create)."""
    if target_agents not in {"Claude", "both"}:
        return ""
    skill_dir = abs_repo_path(f".agents/skills/{slug}")
    claude_dir = abs_repo_path(f".claude/skills/{slug}")
    return (
        "\n## One copy, both agents (no mirror)\n"
        f"This skill is a single package. {skill_dir} (Codex) and {claude_dir} (Claude) are "
        "**per-skill directory junctions to the same store copy**, so build it once and both agents see it "
        "automatically. Do NOT create a second copy or 'mirror'; if any runtime wording is agent-specific, "
        "edit the one copy.\n"
    )


def ledger_reasons(run: RunEntry) -> list:
    """Return human-readable reasons this build warrants a resumable ledger.

    A ledger is mandated for large, multi-batch ingestions: any URL source (web
    documentation preparation, which can span many pages) or any local PDF whose
    page count exceeds ``LEDGER_PAGE_THRESHOLD`` or is unknown. Returns an empty
    list when no source warrants one.
    """
    reasons = []
    for src in run.sources:
        name = src.label or src.location
        if src.is_url():
            reasons.append(f"{name} (URL documentation)")
        elif src.is_pdf():
            if src.approx_pages == 0:
                reasons.append(f"{name} (PDF, page count unknown)")
            elif src.approx_pages > LEDGER_PAGE_THRESHOLD:
                reasons.append(f"{name} (PDF, ~{src.approx_pages} pages)")
    return reasons


def build_needs_ledger(run: RunEntry) -> bool:
    """Return True when the build is large enough to require a resumable ledger."""
    return bool(ledger_reasons(run))

__all__ = tuple(name for name in globals() if not name.startswith("__"))
