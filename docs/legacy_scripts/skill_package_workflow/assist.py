"""Bounded skill package prompt functions."""

from __future__ import annotations

from .basics import (
    clean_for_log,
    is_enabled,
)
from .interview import (
    entry_from_answers,
)
from .prompts import (
    ask_yes_no,
    prompt_menu,
)
from skill_package_prompt_base import (
    ASSIST_CLOSE,
    ASSIST_OPEN,
    BACK,
    BUILD_INTENTS,
    KAIZEN_SYSTEM_SUMMARY,
    KNOWN_FIELDS,
    MEMORY_FILE_POLICIES,
    MULTILINE_SENTINEL,
    OPTIONAL_MODULES,
    OrderedDict,
    PARALLELISM_MODES,
    PASTE_CAP,
    PASTE_SENTINEL,
    RISK_LEVELS,
    SKILL_CATEGORY_VALUES,
    SOURCE_LICENSES,
    SUBAGENT_REVIEW_POLICIES,
    TARGET_AGENTS,
    datetime,
    difflib,
    json,
    re,
)
from skill_package_prompt_support import (
    RunEntry,
    SessionEntry,
)
# ---- Optional copy-paste LLM-assist loop ------------------------------------
def read_pasted_block(expect_json: bool = False) -> str:
    """Read a pasted reply and return its text, finishing the way users paste.

    When expect_json is True, the block finishes the instant the captured text
    parses as JSON (so pasting and pressing Enter completes with no terminator);
    an initial blank line also finishes. Internal blank lines are preserved. A line equal to END or
    <<END>>, or EOF, always finishes. Caps total size; reads literal text, so q is not treated as quit.
    """
    if expect_json:
        print(
            "Paste the LLM reply; it finishes automatically once the JSON is complete "
            "(or type END)."
        )
    else:
        print(f"Paste the LLM reply, then a line containing only {MULTILINE_SENTINEL} to finish:")
    collected: list[str] = []
    size = 0
    while True:
        try:
            line = input()
        except EOFError:
            break
        stripped = line.strip()
        if stripped.upper() == MULTILINE_SENTINEL or stripped == PASTE_SENTINEL:
            break
        if expect_json and stripped == "" and not collected:
            break
        size += len(line) + 1
        if size > PASTE_CAP:
            print("Reply too large; using what was captured so far.")
            break
        collected.append(line)
        if expect_json and stripped.endswith("}") and captured_json_is_complete("\n".join(collected)):
            break
    return "\n".join(collected)


def extract_json_text(block: str) -> str | None:
    """Pull the most likely JSON object text out of a pasted reply."""
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", block, re.DOTALL)
    if fence:
        return fence.group(1)
    start = block.find("{")
    if start == -1:
        return None
    depth = 0
    for index in range(start, len(block)):
        char = block[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return block[start : index + 1]
    return block[start:]  # unbalanced; let the repair layer try


def captured_json_is_complete(block: str) -> bool:
    """Return True only when the captured object is complete strict JSON, before repair is attempted."""
    raw = extract_json_text(block)
    if raw is None:
        return False
    try:
        return isinstance(json.loads(raw), dict)
    except json.JSONDecodeError:
        return False


def preclean_json(text: str) -> str:
    """Best-effort stdlib cleanup of common LLM JSON quirks."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3].strip()
    cleaned = cleaned.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)  # trailing commas
    return cleaned


def parse_assist_response(block: str) -> dict | None:
    """Parse a pasted reply into a dict, or None when no JSON can be recovered.

    Pipeline: extract JSON -> stdlib json -> tolerant pre-clean -> json_repair
    salvage (if installed). Returns None when every layer fails.
    """
    raw = extract_json_text(block)
    if raw is None:
        return None
    for candidate in (raw, preclean_json(raw)):
        try:
            obj = json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            obj = None
        if isinstance(obj, dict):
            return obj
    json_repair = OPTIONAL_MODULES["json_repair"]
    if json_repair is not None:
        try:
            obj = json_repair.loads(raw)
        except Exception:  # pragma: no cover - json_repair is intentionally permissive
            obj = None
        if isinstance(obj, dict) and obj:
            return obj
    return None


def normalize_field_key(key: str) -> str | None:
    """Map a suggested key to a known field by exact or close fuzzy match."""
    candidate = key.strip().lower().replace(" ", "_")
    candidate = {"intent": "build_intent"}.get(candidate, candidate)
    if candidate in KNOWN_FIELDS:
        return candidate
    match = difflib.get_close_matches(candidate, KNOWN_FIELDS, n=1, cutoff=0.8)
    return match[0] if match else None


def map_suggestions(raw_suggestions: object) -> "OrderedDict[str, str]":
    """Turn a suggested_answers object into known-field -> cleaned value."""
    mapped: "OrderedDict[str, str]" = OrderedDict()
    if not isinstance(raw_suggestions, dict):
        return mapped
    for key, value in raw_suggestions.items():
        attr = normalize_field_key(str(key))
        if attr is None:
            print(f"(ignored unrecognized suggestion key: {key})")
            continue
        mapped[attr] = clean_for_log(str(value))
    return mapped


def compose_interview_assist_request(answers: dict[str, str]) -> str:
    """Compose the sharpen-answers request body for any external LLM."""
    current = "\n".join(f"- {attr}: {answers.get(attr, '')}" for attr in KNOWN_FIELDS)
    schema_fields = ",\n    ".join(f'"{attr}": "..."' for attr in KNOWN_FIELDS)
    return (
        "You are helping refine the inputs to a skill-package build-prompt generator.\n\n"
        f"{KAIZEN_SYSTEM_SUMMARY}\n\n"
        "The user wants a build-prompt that makes a coding agent author a skill package with "
        "deeply digested, attributed reference docs. Current draft answers:\n"
        f"{current}\n\n"
        "Reply with ONLY one fenced json block in exactly this shape:\n"
        "```json\n"
        "{\n"
        '  "suggested_answers": {\n    ' + schema_fields + "\n  },\n"
        '  "decisions_to_confirm": ["..."],\n'
        '  "recommended_capabilities": ["..."]\n'
        "}\n"
        "```\n"
        "1. In suggested_answers, give sharper, more complete values ONLY for fields you would change (omit the others).\n"
        "2. In decisions_to_confirm, list key decisions or assumptions the user should confirm.\n"
        "3. In recommended_capabilities, list quality and discoverability capabilities the skill should include.\n"
        "Return only the json block, nothing else."
    )


def compose_critique_assist_request(draft_prompt: str) -> str:
    """Compose the critique request: review the draft, return JSON field edits."""
    schema_fields = ",\n    ".join(f'"{attr}": "..."' for attr in KNOWN_FIELDS)
    return (
        "You are reviewing a draft build-prompt that will instruct a coding agent to author a "
        "skill package with digested reference docs.\n\n"
        f"{KAIZEN_SYSTEM_SUMMARY}\n\n"
        "Critique the draft below for gaps, weak digestion rules, unclear acceptance criteria, or "
        "anything that would leave the resulting skill shallow. Then return improved input values.\n\n"
        "=== DRAFT START ===\n"
        f"{draft_prompt}\n"
        "=== DRAFT END ===\n\n"
        "Reply with ONLY one fenced json block in exactly this shape:\n"
        "```json\n"
        "{\n"
        '  "suggested_answers": {\n    ' + schema_fields + "\n  },\n"
        '  "decisions_to_confirm": ["..."],\n'
        '  "recommended_capabilities": ["..."]\n'
        "}\n"
        "```\n"
        "1. In suggested_answers, give improved values ONLY for fields your critique would change (omit the others).\n"
        "2. In decisions_to_confirm, list your critique points and key decisions the user should confirm.\n"
        "3. In recommended_capabilities, list quality and discoverability capabilities the skill should include.\n"
        "Return only the json block, nothing else."
    )


def emit_assist_request(settings: OrderedDict[str, str], request_body: str) -> None:
    """Copy the assist request to the clipboard (when enabled) and print it."""
    from .cli_sources import copy_to_clipboard

    if is_enabled(settings["copy_to_clipboard"]):
        copied, message = copy_to_clipboard(request_body)
        if copied:
            print("Copied assist request to clipboard.")
        else:
            print(f"Clipboard copy skipped: {message}.")
    print(f"\n{ASSIST_OPEN}\n{request_body}\n{ASSIST_CLOSE}")


def apply_assist_response(
    answers: dict[str, str], block: str, events: list[str], kind: str = "sharpen"
) -> dict[str, str]:
    """Ingest a sharpen/critique reply and AUTO-APPLY its field suggestions (no per-field prompts).

    Decisions and recommended capabilities are printed for awareness; recognized free-text field
    suggestions are applied directly to ``answers`` while enum-constrained values are validated and
    invalid ones skipped. The final review screen still shows every value before generation.
    """
    if not block.strip():
        print("No reply captured.")
        events.append(f"{kind} round: empty reply")
        return answers
    if ASSIST_OPEN in block:
        print("That looks like the request, not the reply. Try again.")
        events.append(f"{kind} round: request pasted back")
        return answers

    parsed = parse_assist_response(block)
    if parsed is None:
        print("\nCould not read JSON from the reply; showing it as advice only:\n")
        print(block)
        events.append(f"{kind} round: unparseable reply -> advisory only")
        return answers

    for decision in parsed.get("decisions_to_confirm", []) or []:
        print(f"decision to confirm: {decision}")
    for capability in parsed.get("recommended_capabilities", []) or []:
        print(f"recommended capability: {capability}")

    suggestions = map_suggestions(parsed.get("suggested_answers"))
    applied: list[str] = []
    skipped: list[str] = []
    for attr, suggested in suggestions.items():
        if attr == "risk_level" and suggested not in RISK_LEVELS:
            skipped.append(attr)
            continue
        if attr == "target_agents" and suggested not in TARGET_AGENTS:
            skipped.append(attr)
            continue
        if attr == "skill_category" and suggested not in SKILL_CATEGORY_VALUES:
            skipped.append(attr)
            continue
        if attr == "source_license" and suggested not in SOURCE_LICENSES:
            skipped.append(attr)
            continue
        if attr == "build_intent" and suggested not in BUILD_INTENTS:
            skipped.append(attr)
            continue
        if attr == "parallelism" and suggested not in PARALLELISM_MODES:
            skipped.append(attr)
            continue
        if attr == "memory_file_policy" and suggested not in MEMORY_FILE_POLICIES:
            skipped.append(attr)
            continue
        if attr == "subagent_review_policy" and suggested not in SUBAGENT_REVIEW_POLICIES:
            skipped.append(attr)
            continue
        answers[attr] = suggested
        applied.append(attr)
    if applied:
        print(f"Applied {len(applied)} suggestion(s): {', '.join(applied)}.")
    else:
        print("No recognized field suggestions to apply.")
    if skipped:
        print(f"Skipped invalid suggestion(s): {', '.join(skipped)}.")
    events.append(f"{kind} round: applied {applied}; skipped {skipped}")
    return answers


def record_assist_pass(devlog: list[str], session_root: str, kind: str, pass_no: int, block: str) -> None:
    """Append a one-line record of one assist pass reply to the development log.

    Parsed replies are stored as compact JSON (never the build prompt); unparsed replies are stored
    as a length-only ``reply-unparsed (N chars)`` marker.
    """
    parsed = parse_assist_response(block)
    if isinstance(parsed, dict):
        reply = json.dumps(parsed, ensure_ascii=False)
    else:
        reply = f"reply-unparsed ({len(block)} chars)"
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    devlog.append(f"[{timestamp}] session={session_root} | assist {kind} pass {pass_no} | reply={reply}")


def run_assist_pass(
    settings: OrderedDict[str, str],
    answers: dict[str, str],
    sources: list,
    kind: str,
    history: list[RunEntry],
    events: list[str],
    devlog: list[str],
    active: SessionEntry,
    persist,
    pass_no: int,
) -> dict[str, str]:
    """Run one sharpen/critique pass: emit request, read JSON, apply, log, persist."""
    if kind == "sharpen":
        request = compose_interview_assist_request(answers)
    else:
        from .build import build_prompt

        draft_entry = entry_from_answers(
            answers, sources, "skill build prompt", datetime.now().strftime("%Y-%m-%d %H:%M"), active.root
        )
        request = compose_critique_assist_request(build_prompt(settings, draft_entry, len(history) + 1))
    emit_assist_request(settings, request)
    block = read_pasted_block(expect_json=True)
    answers = apply_assist_response(answers, block, events, kind=kind)
    record_assist_pass(devlog, active.root, kind, pass_no, block)
    persist(answers)
    return answers


def run_assist_loop(
    settings: OrderedDict[str, str],
    answers: dict[str, str],
    sources: list,
    history: list[RunEntry],
    events: list[str],
    devlog: list[str],
    active: SessionEntry,
    persist,
) -> dict[str, str] | object:
    """Run the optional assist loop; return BACK for interview rewind or the final answers on skip.

    Both sharpen and critique passes return JSON field edits; after each, the
    user is offered another pass with a different LLM. Sources are not changed by
    assist. Every pass is saved to the dev log and the session draft. After a pass,
    declining another refinement returns to the assist menu.
    """
    print("\nLLM assist (optional): copy a request, paste it into any LLM, paste the reply back.")
    events.append("assist loop entered")
    pass_no = 0
    while True:
        choice = prompt_menu(
            "assist",
            "Get LLM help refining your answers, or skip to generate (:b = back to the interview).",
            (
                ("sharpen", ("a",), "ask an LLM to sharpen your answers"),
                ("critique", ("c",), "ask an LLM to critique the draft and return edits"),
                ("skip", ("s",), "skip and generate now"),
            ),
            "skip",
            allow_back=True,
        )
        if choice is BACK:
            events.append("assist: back to interview")
            return BACK
        if choice == "skip":
            events.append("assist: skipped to generate")
            return answers
        kind = "sharpen" if choice == "sharpen" else "critique"
        pass_no += 1
        answers = run_assist_pass(
            settings, answers, sources, kind, history, events, devlog, active, persist, pass_no
        )
        # After applying a reply, only ask whether to refine again with another LLM; on no/back,
        # fall through to the assist menu (refine answers / refine prompt / skip).
        while True:
            again = ask_yes_no(
                f"Refine with another LLM (paste another {kind} reply)?", "n", allow_back=True
            )
            if again is True:
                pass_no += 1
                events.append(f"assist: another {kind} pass (different LLM)")
                answers = run_assist_pass(
                    settings, answers, sources, kind, history, events, devlog, active, persist, pass_no
                )
                continue
            break

__all__ = tuple(name for name in globals() if not name.startswith("__"))
