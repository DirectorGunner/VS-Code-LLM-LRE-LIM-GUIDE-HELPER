"""Bounded skill package prompt functions."""

from __future__ import annotations

from .basics import (
    clean_for_log,
    is_enabled,
    read_line,
    slugify,
)
from skill_package_prompt_base import (
    BACK,
    CONFIRM_TOKENS,
    DEFAULT_MEMORY_FILE_POLICY,
    DEFAULT_SKILL_CATEGORY,
    DEFAULT_SUBAGENT_REVIEW_POLICY,
    FOLDER_EXPLANATIONS,
    MEMORY_FILE_POLICIES,
    MULTILINE_SENTINEL,
    OrderedDict,
    PASTE_CAP,
    PATH_SETTINGS,
    Path,
    TOOL_ROOT,
    SETTING_KEYS,
    SKILL_CATEGORIES,
    SKILL_CATEGORY_VALUES,
    SUBAGENT_REVIEW_POLICIES,
)
from skill_package_prompt_support import (
    SLUG_RE,
)
# ---- Interview prompt primitives --------------------------------------------
def ask_yes_no(prompt: str, default: str = "n", allow_back: bool = False):
    """Ask a yes/no question; return True/False, or BACK for a prefixed back command."""
    default = default.lower()
    suffix = " | :b=back" if allow_back else ""
    while True:
        answer = read_line(f"{prompt} [{default}]{suffix}: ").strip().lower()
        if allow_back and answer in {":b", ":back"}:
            return BACK
        value = default if answer == "" else answer
        if value in {"y", "yes"}:
            return True
        if value in {"n", "no"}:
            return False
        print("Enter y or n (or :q to quit).")


def read_multiline_answer(sentinel: str = MULTILINE_SENTINEL) -> str:
    """Read a multi-line answer until a line equal to the sentinel, or EOF.

    Reads literal text via input(), so :q/:b are not special inside it; caps total
    size so a runaway paste cannot hang or exhaust memory; auto-closes on EOF so
    a missing terminator never blocks.
    """
    print(f"  Paste or type your answer; finish with a line containing only {sentinel}:")
    collected: list[str] = []
    size = 0
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip().upper() == sentinel:
            break
        size += len(line) + 1
        if size > PASTE_CAP:
            print("  Too long; using what was captured so far.")
            break
        collected.append(line)
    return "\n".join(collected)


def confirm_or_enter(label: str, explanation: str, default: str, allow_back: bool = False):
    """Ask a free-text question in one step: keep the default or replace it.

    Enter keeps the shown default; typing anything makes that text the new value;
    ``:m`` opens a multi-line capture; ``:b`` (when allow_back) returns BACK; ``:q``
    quits. Returns the value, or BACK.
    """
    print(f"\n{label}")
    for line in explanation.splitlines():
        print(f"  {line}")
    print(f"  current default: {default}")
    help_text = "Enter=keep | type a value | :m=multi-line"
    if allow_back:
        help_text += " | :b=back"
    help_text += " | :q=quit"
    answer = read_line(f"  {help_text}: ").strip()
    low = answer.lower()
    if allow_back and low in {":b", ":back"}:
        return BACK
    if low in {":m", ":ml"}:
        text = read_multiline_answer()
        return clean_for_log(text) if text.strip() else default
    return clean_for_log(answer) if answer else default


def prompt_slug(default: str, name_hint: str, allow_back: bool = False):
    """Ask for a kebab-case skill slug, validating the charset before moving on.

    Enter keeps the default; ``:b`` (when allow_back) returns BACK; ``:q`` quits.
    Re-asks until the value is a valid slug (lowercase letters, digits, hyphens).
    """
    print("\nSkill slug (folder name under .agents/skills/)")
    print("  Lowercase letters, digits, and single hyphens only, e.g. my-skill.")
    suggested = default if SLUG_RE.match(default) else slugify(name_hint or default)
    print(f"  current default: {suggested}")
    suffix = " | :b=back" if allow_back else ""
    while True:
        answer = read_line(f"  Enter=keep | type a slug{suffix} | :q=quit: ").strip()
        if allow_back and answer.lower() in {":b", ":back"}:
            return BACK
        candidate = suggested if answer == "" else answer.strip().lower()
        if SLUG_RE.match(candidate):
            return candidate
        derived = slugify(candidate)
        print(f"  Not a valid slug. Try: {derived}")
        suggested = derived


def validate_path(value: str) -> tuple[bool, str]:
    """Validate a folder-path setting; return (ok, feedback message).

    Rejects empty input and paths with characters invalid in a folder name;
    otherwise resolves the path (relative paths against the repo root) and
    reports the resolved folder and whether it already exists.
    """
    raw = value.strip()
    if not raw:
        return False, "  Please type a folder path."
    if any(ch in raw for ch in '<>"|?*') or any(ord(ch) < 32 for ch in raw):
        return False, "  That folder path has invalid characters; please type a valid path."
    try:
        path = Path(raw)
        resolved = (path if path.is_absolute() else TOOL_ROOT / path).resolve()
    except (OSError, ValueError, RuntimeError) as exc:
        return False, f"  That is not a usable path ({exc}); please type a valid folder path."
    if resolved.exists() and not resolved.is_dir():
        return False, f"  {resolved} is a file, not a folder; choose another path."
    state = "exists" if resolved.exists() else "will be created when needed"
    return True, f"  Saved folder: {resolved} ({state})."


def prompt_path(label: str, explanation: str, default: str, allow_back: bool = False):
    """Ask for a folder-path setting, validating it before moving on.

    Rejects a bare y/n (a confirm habit), validates the path, and reports the
    resolved folder and whether it exists, re-asking until the value is usable.
    Enter keeps the default; :b (when allow_back) returns BACK; :q quits.
    """
    print(f"\n{label}")
    for line in explanation.splitlines():
        print(f"  {line}")
    print(f"  current default: {default}")
    suffix = " | :b=back" if allow_back else ""
    while True:
        answer = read_line(f"  Enter=keep | type a folder path{suffix} | :q=quit: ").strip()
        if allow_back and answer.lower() in {":b", ":back"}:
            return BACK
        if answer.lower() in CONFIRM_TOKENS:
            print(
                "  That looks like a yes/no. Type the actual folder path, "
                "or press Enter to keep the default."
            )
            continue
        value = default if answer == "" else clean_for_log(answer)
        ok, feedback = validate_path(value)
        print(feedback)
        if ok:
            return value


def prompt_menu(
    label: str,
    explanation: str,
    options: tuple[tuple[str, tuple[str, ...], str], ...],
    default: str,
    allow_back: bool = False,
):
    """Ask a choice question selectable by number, letter, or full value.

    Returns the chosen value, or BACK when allow_back and the user types :b.
    """
    print(f"\n{label}")
    if explanation:
        print(f"  {explanation}")
    for index, (value, keys, desc) in enumerate(options, start=1):
        keylabel = " / ".join((str(index),) + keys)
        print(f"  {keylabel} - {value}: {desc}")
    suffix = " | :b=back" if allow_back else ""
    while True:
        answer = read_line(f"  {label} [{default}] (:q=quit{suffix}): ").strip().lower()
        if allow_back and answer in {":b", ":back"}:
            return BACK
        if answer == "":
            return default
        for index, (value, keys, _desc) in enumerate(options, start=1):
            if answer == str(index) or answer in keys or answer == value.lower():
                return value
        print("  Choose one of the listed options.")


def prompt_toggle(label: str, explanation: str, default: str, allow_back: bool = False):
    """Ask an on/off setting; return 'on'/'off', or BACK for a prefixed back command."""
    print(f"\n{label}")
    if explanation:
        print(f"  {explanation}")
    shown = "on" if default == "on" else "off"
    suffix = " | :b=back" if allow_back else ""
    while True:
        answer = read_line(f"  {label} [{shown}] (on/off or y/n{suffix}, :q=quit): ").strip().lower()
        if allow_back and answer in {":b", ":back"}:
            return BACK
        if answer == "":
            return default
        if answer in {"on", "y", "yes", "1", "true"}:
            return "on"
        if answer in {"off", "n", "no", "0", "false"}:
            return "off"
        print("  Enter on/off or y/n.")


def prompt_copy_setting(default: str, allow_back: bool = False):
    """Ask whether to copy prompts to the clipboard; return 'yes'/'no', or BACK."""
    toggled = prompt_toggle(
        "copy_to_clipboard",
        "Copy each generated prompt to the clipboard automatically.",
        "on" if is_enabled(default) else "off",
        allow_back=allow_back,
    )
    if toggled is BACK:
        return BACK
    return "yes" if toggled == "on" else "no"


def prompt_backup_mode(default: str, allow_back: bool = False):
    """Ask the backup mode (ask/always/never or y/n); return the mode, or BACK."""
    print("\nbackup_mode")
    print("  Backups save a Markdown copy of each generated prompt so you can reread it later.")
    suffix = " | :b=back" if allow_back else ""
    while True:
        answer = read_line(
            f"  backup_mode [{default}] (ask / always / never, or y=always / n=never{suffix}, :q=quit): "
        ).strip().lower()
        if allow_back and answer in {":b", ":back"}:
            return BACK
        if answer == "":
            return default
        if answer in {"always", "y", "yes"}:
            return "always"
        if answer in {"never", "n", "no"}:
            return "never"
        if answer == "ask":
            return "ask"
        print("  Enter ask/always/never or y/n.")


def walk_settings(settings: OrderedDict[str, str]) -> tuple[OrderedDict[str, str], bool]:
    """Let the user review and change persistent settings (mode is skipped).

    Navigable: :b steps back to the previous setting; :b at the first setting exits settings.
    """
    updated = OrderedDict(settings)
    print("Settings: answer each question; :b=back, :q=quit.")
    keys = [k for k in SETTING_KEYS if k != "mode"]
    i = 0
    while i < len(keys):
        key = keys[i]
        if key == "assist_mode":
            val = prompt_toggle(
                "assist_mode",
                "Optional copy-paste LLM help during the interview (default on).",
                updated[key],
                allow_back=True,
            )
        elif key == "copy_to_clipboard":
            val = prompt_copy_setting(updated[key], allow_back=True)
        elif key == "backup_mode":
            val = prompt_backup_mode(updated[key], allow_back=True)
        elif key in PATH_SETTINGS:
            val = prompt_path(key, FOLDER_EXPLANATIONS.get(key, ""), updated[key], allow_back=True)
        else:
            val = confirm_or_enter(key, FOLDER_EXPLANATIONS.get(key, ""), updated[key], allow_back=True)
        if val is BACK:
            if i == 0:
                break  # back at the first setting exits the settings walk
            i -= 1
            continue
        updated[key] = val
        i += 1
    return updated, updated != settings


# ---- Menus for special interview fields -------------------------------------
def target_agents_menu(default: str, allow_back: bool = False):
    """Ask which agent(s) the skill targets: Codex, Claude, or both."""
    return prompt_menu(
        "Which agent(s) is this skill for?",
        "Codex reads .agents/skills; Claude reads .claude/skills, and both are per-skill junctions to one store copy.",
        (
            ("Codex", ("x",), "tailor the build prompt to Codex"),
            ("Claude", ("c",), "tailor the build prompt to Claude"),
            ("both", (), "tailor to either; the one copy serves both via junctions"),
        ),
        default,
        allow_back=allow_back,
    )


def skill_category_menu(default: str, allow_back: bool = False):
    """Ask which skill category best describes the target skill."""
    return prompt_menu(
        "Skill category",
        "Choose the primary category; if the skill spans categories, the generated prompt asks the agent to explain why.",
        tuple((value, (), label) for value, label in SKILL_CATEGORIES.items()),
        default if default in SKILL_CATEGORY_VALUES else DEFAULT_SKILL_CATEGORY,
        allow_back=allow_back,
    )


def risk_menu(default: str, allow_back: bool = False):
    """Ask the cost-of-error level via a friendly menu."""
    return prompt_menu(
        "How costly is a mistake here?",
        "Controls how much the receiving LLM checks with you before acting.",
        (
            ("low", ("l",), "proceed with checkpoints"),
            ("medium", ("m",), "confirm key decisions first"),
            ("high", ("h",), "confirm every decision and propose guardrails"),
        ),
        default,
        allow_back=allow_back,
    )


def memory_file_policy_menu(default: str, allow_back: bool = False):
    """Ask how generated prompts should handle AGENTS.md / CLAUDE.md changes."""
    return prompt_menu(
        "Memory-file policy",
        "Controls whether the receiving agent only reads memory files or proposes/edits routing changes.",
        (
            ("assess-then-ask", ("a",), "inspect AGENTS.md/CLAUDE.md and propose changes, but ask before editing"),
            ("read-only", ("r",), "read memory files as context only"),
            ("edit-with-explicit-approval", ("e",), "may edit memory files only after explicit approval"),
        ),
        default if default in MEMORY_FILE_POLICIES else DEFAULT_MEMORY_FILE_POLICY,
        allow_back=allow_back,
    )


def subagent_review_policy_menu(default: str, allow_back: bool = False):
    """Ask when generated prompts should require independent subagent review."""
    return prompt_menu(
        "Subagent review policy",
        "Controls independent architecture/quality review beyond source digestion.",
        (
            ("nontrivial", ("n",), "require independent review for nontrivial skills"),
            ("high-risk-only", ("h",), "require it only for high-risk, public, team, or large-source skills"),
            ("optional", ("o",), "suggest it as an optional quality pass"),
            ("none", (), "do not request subagent review"),
        ),
        default if default in SUBAGENT_REVIEW_POLICIES else DEFAULT_SUBAGENT_REVIEW_POLICY,
        allow_back=allow_back,
    )


def source_license_menu(default: str, allow_back: bool = False):
    """Ask the license posture of the registered sources, taken collectively."""
    return prompt_menu(
        "What is the license posture of your sources?",
        "Decides whether the prompt digests+attributes the sources or writes original "
        "'inspired-by' content. When unsure, choose unknown (treated as restricted).",
        (
            ("permissive-or-owned", ("p",),
             "public-domain, permissive, or your own: may quote/paraphrase"),
            ("copyleft-or-restricted", ("c",),
             "copyleft or otherwise restricted: original 'inspired-by' content only"),
            ("unknown", ("u",), "not sure: safest path, original 'inspired-by' content only"),
        ),
        default,
        allow_back=allow_back,
    )


def build_intent_menu(default: str, allow_back: bool = False):
    """Ask whether this run authors a NEW skill or updates an EXISTING one."""
    return prompt_menu(
        "Is this a new skill or an update to an existing one?",
        "Update mode tells the agent to extend/refresh the existing skill in place and to "
        "preserve unrelated content, instead of authoring from scratch.",
        (
            ("new", ("n",), "author a brand-new skill package"),
            ("update", ("u",), "extend/refresh an existing skill at the same slug"),
        ),
        default,
        allow_back=allow_back,
    )


def parallelism_menu(executor: str, default: str = "none", allow_back: bool = False):
    """Offer agent parallelism for a large build; return a PARALLELISM_MODES value or BACK.

    Asked only when a registered source is large. A Codex (non-Claude) executor gets model-agnostic
    'generic' parallelism; a Claude executor chooses Haiku or Opus subagents.
    """
    print("\nAgent parallelism")
    print("  A registered source is large; parallel subagents can fetch/digest disjoint batches faster.")
    print("  (The orchestrator still owns all writes, the ledger, and verification.)")
    want = ask_yes_no(
        "  Include agent-parallelism instructions in the prompt?",
        "y" if default != "none" else "n",
        allow_back=allow_back,
    )
    if want is BACK:
        return BACK
    if not want:
        return "none"
    if executor != "Claude":
        return "generic"
    return prompt_menu(
        "Subagent model (Claude)",
        "Which Claude subagents should fan out the fetch/digest work?",
        (
            ("opus", ("o",), "Opus subagents - strongest reasoning, higher cost"),
            ("haiku", ("h",), "Haiku subagents - fast and cheap for bulk fetch/digest"),
        ),
        default if default in ("opus", "haiku") else "opus",
        allow_back=allow_back,
    )

__all__ = tuple(name for name in globals() if not name.startswith("__"))
