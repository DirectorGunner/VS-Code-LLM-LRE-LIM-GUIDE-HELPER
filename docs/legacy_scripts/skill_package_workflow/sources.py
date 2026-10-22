"""Bounded skill package prompt functions."""

from __future__ import annotations

from .basics import (
    LEDGER_PAGE_THRESHOLD,
    _coerce_page_count,
    local_path_exists,
    make_root_hash,
    read_line,
    resolve_local_path,
    warn_if_large_source,
    write_log,
)
from .prompts import (
    ask_yes_no,
    confirm_or_enter,
    prompt_menu,
    walk_settings,
)
from skill_package_prompt_base import (
    BACK,
    PRIORITIES,
    SOURCE_TYPES,
    TRUST_LEVELS,
    datetime,
    OrderedDict,
)
from skill_package_prompt_support import (
    SessionEntry,
    SourceEntry,
    RunEntry,
)
# ---- Source registry sub-menu -----------------------------------------------
def source_summary_line(index: int, src: SourceEntry) -> str:
    """Return a one-line listing of a source with its usability flag."""
    flag = "usable" if src.is_usable() else "NEEDS CONTENT"
    return (
        f"  {index}. [{flag}] {src.label} ({src.stype}, priority {src.priority}, "
        f"trust {src.trust})\n       location: {src.location}"
    )


def list_sources(sources: list) -> None:
    """Print the current source registry, or note that it is empty."""
    if not sources:
        print("  (no sources yet)")
        return
    for index, src in enumerate(sources, start=1):
        print(source_summary_line(index, src))


def ask_source_location_for_url(src: SourceEntry):
    """Resolve content handling for a URL source; return True when done, or BACK.

    The agent that runs the generated prompt fetches the URL deeply and caches it under
    work/<slug>-docs. A pre-fetched local copy is optional.
    """
    print(
        "  This is a URL. The agent that runs the prompt will fetch it (and relevant links) "
        "and cache it under work/. You may optionally point to a pre-fetched local copy."
    )
    content = confirm_or_enter(
        "Pre-fetched local copy (optional)",
        "Path to an already-downloaded copy of the page. Leave as the default to skip.",
        src.content_path or "",
        allow_back=True,
    )
    if content is BACK:
        return BACK
    if content and local_path_exists(content):
        src.content_path = content
        print(f"  Recorded pre-fetched content at {content}.")
        warn_if_large_source(content)
    else:
        if content:
            print(f"  No file found at {content}; not recorded, so the agent will fetch the URL.")
        src.content_path = ""
    return True


def ask_pdf_pages(src: SourceEntry) -> None:
    """For a PDF source, capture an approximate page count (drives the resumable-ledger trigger).

    A local PDF over ``LEDGER_PAGE_THRESHOLD`` pages, or with an unknown count, is
    treated as a large multi-batch ingestion. Non-blocking: Enter keeps the current
    value and unparseable input is recorded as unknown (0). URL PDFs already warrant
    the ledger via ``is_url`` and are not asked here.
    """
    if not src.is_pdf():
        return
    raw = confirm_or_enter(
        "Approximate page count for this PDF",
        (
            "Decides whether the prompt mandates a resumable ingestion ledger "
            f"(on above {LEDGER_PAGE_THRESHOLD} pages, or when unknown). "
            "Enter a number, or keep the default if you don't know."
        ),
        str(src.approx_pages) if src.approx_pages else "",
    )
    src.approx_pages = _coerce_page_count(raw)
    if src.approx_pages == 0:
        print("  Page count unknown - treating this PDF as a large ingestion (ledger on).")
    elif src.approx_pages > LEDGER_PAGE_THRESHOLD:
        print(f"  {src.approx_pages} pages (> {LEDGER_PAGE_THRESHOLD}) - resumable ledger on.")
    else:
        print(f"  {src.approx_pages} pages (<= {LEDGER_PAGE_THRESHOLD}) - no ledger needed for this source.")


def collect_source_location(src: SourceEntry):
    """Prompt for the location and resolve URL/path content handling.

    Sets ``src.location`` (and URL content fields). Returns True when done, BACK to step to the
    previous field, or "cancel" to abort adding the source.
    """
    while True:
        location = confirm_or_enter(
            "Source location",
            "A URL (http/https) or a repo-relative / local path.",
            src.location or "",
            allow_back=True,
        )
        if location is BACK:
            return BACK
        if not location.strip():
            print("  A location is required.")
            continue
        src.location = location.strip()
        if src.is_url():
            if ask_source_location_for_url(src) is BACK:
                continue
            return True
        if local_path_exists(src.location):
            print(f"  Found local path: {resolve_local_path(src.location)}")
            warn_if_large_source(src.location)
            ask_pdf_pages(src)
            return True
        print(f"  No file found at {resolve_local_path(src.location)}.")
        anyway = ask_yes_no("  Add it anyway and resolve the path later?", "n", allow_back=True)
        if anyway is BACK:
            continue
        if anyway:
            src.content_path = ""
            ask_pdf_pages(src)
            return True
        reenter = ask_yes_no("  Re-enter the location?", "y", allow_back=True)
        if reenter is BACK or reenter:
            continue
        print("  Source not added.")
        return "cancel"


def build_source_interactively(existing: SourceEntry | None = None) -> SourceEntry | None:
    """Collect one source step by step; :b steps back, and :b at the first step cancels."""
    base = existing or SourceEntry(label="", stype="note", location="")
    src = SourceEntry(
        label=base.label, stype=base.stype, location=base.location,
        priority=base.priority, trust=base.trust, intended_use=base.intended_use,
        content_path=base.content_path,
        approx_pages=base.approx_pages,
    )
    steps = ("label", "stype", "location", "priority", "trust", "intended_use")
    i = 0
    while i < len(steps):
        step = steps[i]
        if step == "label":
            r = confirm_or_enter("Source label", "A short human-readable name.",
                                 src.label or "New source", allow_back=True)
            if r is BACK:
                return None  # back at the first step cancels the add
            src.label = r
        elif step == "stype":
            r = prompt_menu(
                "Source type",
                "Used for attribution metadata.",
                (
                    ("official-docs", ("o",), "official documentation"),
                    ("local-file", ("l",), "a file already in the repo or on disk"),
                    ("url", ("u",), "a web page (the executing agent fetches it; local copy optional)"),
                    ("example", ("e",), "a worked example"),
                    ("api", ("a",), "an API reference"),
                    ("tutorial", ("t",), "a tutorial or guide"),
                    ("note", ("n",), "a freeform note"),
                ),
                src.stype if src.stype in SOURCE_TYPES else "note",
                allow_back=True,
            )
            if r is BACK:
                i -= 1
                continue
            src.stype = r
        elif step == "location":
            r = collect_source_location(src)
            if r == "cancel":
                return None
            if r is BACK:
                i -= 1
                continue
        elif step == "priority":
            r = prompt_menu(
                "Priority",
                "How important this source is to the skill.",
                (("high", ("h",), "core"), ("medium", ("m",), "useful"), ("low", ("l",), "supporting")),
                src.priority if src.priority in PRIORITIES else "medium",
                allow_back=True,
            )
            if r is BACK:
                i -= 1
                continue
            src.priority = r
        elif step == "trust":
            r = prompt_menu(
                "Trust level",
                "How authoritative this source is.",
                (
                    ("official", ("o",), "first-party/official"),
                    ("verified", ("v",), "checked and reliable"),
                    ("community", ("c",), "community-sourced"),
                    ("unverified", ("u",), "unverified"),
                ),
                src.trust if src.trust in TRUST_LEVELS else "unverified",
                allow_back=True,
            )
            if r is BACK:
                i -= 1
                continue
            src.trust = r
        else:  # intended_use
            r = confirm_or_enter("Intended use", "What the LLM should extract from this source.",
                                 src.intended_use or "", allow_back=True)
            if r is BACK:
                i -= 1
                continue
            src.intended_use = r
        i += 1
    return src


def manage_source_registry(sources: list, persist):
    """Run the add/edit/remove/list source sub-menu; return the list or BACK.

    ``persist`` is called after every change so the registry is saved to the
    session draft immediately and survives quit/Continue. Enter or 'd' proceeds
    to the next interview question; ':b' goes back; ':q' quits.
    """
    print("\nSource registry")
    print("  Register every source the LLM must digest. These survive quit/Continue.")
    while True:
        list_sources(sources)
        choice = prompt_menu(
            "sources",
            "Add, edit, remove, or list sources; then continue.",
            (
                ("add", ("a",), "register a new source"),
                ("edit", ("e",), "change an existing source"),
                ("remove", ("r",), "delete a source"),
                ("list", ("l",), "show the registry again"),
                ("done", ("d",), "continue to the next question"),
            ),
            "done",
            allow_back=True,
        )
        if choice is BACK:
            return BACK
        if choice == "done":
            return sources
        if choice == "list":
            continue
        if choice == "add":
            new_source = build_source_interactively()
            if new_source is not None:
                sources.append(new_source)
                persist()
            continue
        if not sources:
            print("  No sources to edit or remove yet.")
            continue
        index = pick_source_index(sources, choice)
        if index is None:
            continue
        if choice == "remove":
            removed = sources.pop(index)
            print(f"  Removed: {removed.label}")
            persist()
        elif choice == "edit":
            edited = build_source_interactively(sources[index])
            if edited is not None:
                sources[index] = edited
                persist()


def pick_source_index(sources: list, action: str) -> int | None:
    """Ask the user to pick a source by number for edit/remove; Enter or :b cancels."""
    while True:
        answer = read_line(f"  pick a source to {action} 1-{len(sources)} (Enter=cancel, :b=back, :q=quit): ").strip().lower()
        if answer in {"", ":b", ":back"}:
            return None
        if answer.isdigit():
            number = int(answer)
            if 1 <= number <= len(sources):
                return number - 1
        print("  Enter a listed number, or Enter to cancel.")


# ---- Mode menu + sessions ---------------------------------------------------
def resolve_mode(answer: str) -> str | None:
    """Translate a mode answer (blank, digit, or name) into the single mode."""
    if answer in {"", "1", "skill", "skill build prompt"}:
        return "skill build prompt"
    return None


def print_mode_menu() -> None:
    """Show the run header with the available commands."""
    print("\nThis run builds a skill-package build-prompt.")
    print("  Press Enter (or 1) to start.")
    print("  commands: r = reprint last prompt | s = settings | :q = quit")


def ask_mode(
    settings: OrderedDict[str, str],
    history: list[RunEntry],
    sessions: list[SessionEntry],
    drafts: "dict[str, RunEntry]",
    devlog: list[str],
    reprint_source: RunEntry | None,
) -> str:
    """Ask for the run mode or handle r/s commands (:q quits via read_line)."""
    print_mode_menu()
    while True:
        answer = read_line(f"  start [{settings['mode']}]: ").strip().lower()
        if answer in {":b", ":back"}:
            print("  Already at the start; nothing to go back to.")
            continue
        if answer in {"s", "settings"}:
            new_settings, _changed = walk_settings(settings)
            settings.clear()
            settings.update(new_settings)
            write_log(settings, history, sessions, drafts, devlog)
            print_mode_menu()
            continue
        if answer in {"r", "last"}:
            if reprint_source is None:
                print("No previous run in this session to reprint.")
                continue
            from .output import build_output_safely
            from .runtime import emit_output

            output = build_output_safely(settings, reprint_source, len(history))
            if output is None:
                raise SystemExit(1)
            emit_output(settings, output)
            raise SystemExit(0)
        resolved = resolve_mode(answer)
        if resolved is not None:
            settings["mode"] = resolved
            return resolved
        print("  Press Enter to start, or r / s / q.")


def pick_session(sessions: list[SessionEntry], allow_back: bool = False):
    """List saved sessions newest-first and let the user pick one; BACK on :b when allowed."""
    if not sessions:
        return BACK
    ordered = list(reversed(sessions))
    print("\nSaved sessions (newest first):")
    for number, session in enumerate(ordered, start=1):
        print(f"  {number}. {session.name} [{session.root}] (created {session.created})")
    suffix = " | :b=back" if allow_back else ""
    while True:
        answer = read_line(f"  pick a session 1-{len(ordered)} [1]{suffix} (:q=quit): ").strip().lower()
        if allow_back and answer in {":b", ":back"}:
            return BACK
        if answer == "":
            return ordered[0]
        if answer.isdigit():
            index = int(answer)
            if 1 <= index <= len(ordered):
                return ordered[index - 1]
        print("  Enter a listed number.")


def choose_session(
    settings: OrderedDict[str, str],
    history: list[RunEntry],
    sessions: list[SessionEntry],
    drafts: "dict[str, RunEntry]",
    devlog: list[str],
) -> SessionEntry:
    """Choose the active session: Continue a saved one, or start a named New one.

    A New session generates a root hash and is written to the log immediately,
    so it persists even if the user quits before completing a run.
    """
    while True:
        if sessions:
            choice = prompt_menu(
                "Start",
                "Continue a saved session or start a new one.",
                (
                    ("continue", ("c",), "resume a saved session and its answers"),
                    ("new", ("n",), "start a fresh session"),
                ),
                "continue",
                allow_back=True,
            )
            if choice is BACK:
                continue  # nothing precedes the Start menu; re-show it
            if choice == "continue":
                picked = pick_session(sessions, allow_back=True)
                if picked is BACK:
                    continue  # back to the Start menu
                return picked
        name = confirm_or_enter(
            "Name this session",
            "A short label so you can find it later in Continue.",
            "untitled session",
            allow_back=bool(sessions),
        )
        if name is BACK:
            continue  # back to the Start menu
        session = SessionEntry(
            created=datetime.now().strftime("%Y-%m-%d %H:%M"), root=make_root_hash(), name=name
        )
        sessions.append(session)
        write_log(settings, history, sessions, drafts, devlog)
        print(f"Started session '{session.name}' [{session.root}].")
        return session

__all__ = tuple(name for name in globals() if not name.startswith("__"))
