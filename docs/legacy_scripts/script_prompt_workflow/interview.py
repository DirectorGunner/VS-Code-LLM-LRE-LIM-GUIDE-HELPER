"""Bounded script prompt functions."""

from __future__ import annotations

from .log import (
    clean_for_log,
    is_enabled,
)
from .prompting import (
    ask_llm_name,
    ask_llm_target,
    ask_yes_no,
    confirm_or_enter,
    default_for_field,
    print_interview_warning,
    prompt_menu,
    risk_menu,
)
from script_prompt_base import (
    ASSIST_CLOSE,
    ASSIST_OPEN,
    BACK,
    DEFAULT_AUDIENCE,
    DEFAULT_CONSTRAINTS,
    DEFAULT_CONSUMERS_EXTENSION,
    DEFAULT_CONSUMERS_ONLINE,
    DEFAULT_DECISION,
    DEFAULT_DONE,
    DEFAULT_INPUTS,
    DEFAULT_LOCATION,
    DEFAULT_LOG_BEHAVIOR,
    DEFAULT_PROMPT_OUTPUT,
    DEFAULT_RISK,
    DEFAULT_SOURCE_REFS,
    DEFAULT_TASK,
    DEFAULT_VERIFICATION,
    FIELD_META,
    INTERVIEW_FIELDS,
    KAIZEN_SUMMARY,
    KNOWN_FIELDS,
    LABEL_BY_ATTR,
    LLM_TARGETS,
    MULTILINE_SENTINEL,
    OPTIONAL_MODULES,
    OrderedDict,
    PASTE_CAP,
    PASTE_SENTINEL,
    RISK_LEVELS,
    datetime,
    difflib,
    json,
    re,
)
from script_prompt_support import (
    RunEntry,
    SessionEntry,
)
def ask_interview_step(
    key: str, answers: dict[str, str], session_last: RunEntry | None
) -> str | object:
    """Ask one interview step by key; returns the value or the BACK sentinel."""
    if key == "llm_target":
        default = answers.get("llm_target") or (
            session_last.llm_target if session_last and session_last.llm_target in LLM_TARGETS else "extension"
        )
        return ask_llm_target(default, allow_back=True)
    if key == "llm_name":
        return ask_llm_name(answers["llm_target"], answers.get("llm_name", ""), session_last, allow_back=True)
    if key == "risk_level":
        default = answers.get("risk_level") or (
            session_last.risk_level if session_last and session_last.risk_level in RISK_LEVELS else DEFAULT_RISK
        )
        return risk_menu(default, allow_back=True)
    label, explanation, field_default = FIELD_META[key]
    if answers.get(key):
        current = answers[key]
    elif session_last is not None and getattr(session_last, key):
        current = getattr(session_last, key)
    else:
        current = default_for_field(key, answers["llm_target"], field_default)
    return confirm_or_enter(label, explanation, current, allow_back=True)


def run_interview(mode: str, session_last: RunEntry | None, persist) -> dict[str, str]:
    """Run the navigable interview (b goes back) and return the answers dict.

    Steps: llm_target, llm_name, then (for new-script mode) each descriptor and
    the risk level. Going forward through already-answered steps shows the
    prior answer as the default, so corrections are quick. `persist(answers)`
    is called after every answer so the session's draft is always current.
    """
    print_interview_warning()
    steps = ["llm_target", "llm_name"]
    if mode == "new script prompt":
        steps += [attr for attr, _l, _e, _d in INTERVIEW_FIELDS] + ["risk_level"]
    answers: dict[str, str] = {}
    index = 0
    while index < len(steps):
        result = ask_interview_step(steps[index], answers, session_last)
        if result is BACK:
            if index == 0:
                print("Already at the first question.")
                continue
            index -= 1
            continue
        answers[steps[index]] = result
        index += 1
        persist(answers)
    return answers


def entry_from_answers(answers: dict[str, str], mode: str, timestamp: str, session: str) -> RunEntry:
    """Build an entry from a complete interview containing target, name, and every known field."""
    return RunEntry(
        timestamp=timestamp,
        mode=mode,
        session=session,
        llm_target=answers["llm_target"],
        llm_name=answers["llm_name"],
        **{attr: answers[attr] for attr in KNOWN_FIELDS},
    )


def draft_from_answers(
    answers: dict[str, str], mode: str, session: str, fallback: RunEntry | None
) -> RunEntry:
    """Build a draft RunEntry from possibly-partial answers.

    Not-yet-answered fields are filled from the prior draft/run (fallback) or
    the built-in defaults, so the draft is always a valid, complete entry that
    can be saved and later reproduced.
    """

    def pick(attr: str, default: str) -> str:
        """Return the answer for attr, else the fallback's value, else default."""
        value = answers.get(attr)
        if value:
            return value
        if fallback is not None and getattr(fallback, attr, ""):
            return getattr(fallback, attr)
        return default

    return RunEntry(
        timestamp=datetime.now().strftime("%Y-%m-%d %H:%M"),
        mode=mode,
        session=session,
        llm_target=pick("llm_target", "extension"),
        llm_name=pick("llm_name", "Claude"),
        driving_decision=pick("driving_decision", DEFAULT_DECISION),
        task=pick("task", DEFAULT_TASK),
        audience=pick("audience", DEFAULT_AUDIENCE),
        consumers_next_action=pick("consumers_next_action", DEFAULT_CONSUMERS_EXTENSION),
        prompt_output=pick("prompt_output", DEFAULT_PROMPT_OUTPUT),
        source_refs=pick("source_refs", DEFAULT_SOURCE_REFS),
        inputs=pick("inputs", DEFAULT_INPUTS),
        log_behavior=pick("log_behavior", DEFAULT_LOG_BEHAVIOR),
        target_location=pick("target_location", DEFAULT_LOCATION),
        constraints=pick("constraints", DEFAULT_CONSTRAINTS),
        done_looks_like=pick("done_looks_like", DEFAULT_DONE),
        verification_signal=pick("verification_signal", DEFAULT_VERIFICATION),
        risk_level=pick("risk_level", DEFAULT_RISK),
    )


def meta_run_entry(timestamp: str, session: str, llm_target: str, llm_name: str) -> RunEntry:
    """Build the fixed RunEntry used by meta prompt mode."""
    consumers = (
        DEFAULT_CONSUMERS_ONLINE if llm_target == "online" else DEFAULT_CONSUMERS_EXTENSION
    )
    return RunEntry(
        timestamp=timestamp,
        mode="meta prompt",
        session=session,
        llm_target=llm_target,
        llm_name=llm_name,
        driving_decision="give any LLM a reusable workflow for building prompt-builder scripts",
        task="create a reusable Kaizen (SAVMI) prompt-script workflow prompt",
        audience="an LLM helping build prompt-generation scripts",
        consumers_next_action=consumers,
        prompt_output="a reusable operating prompt",
        source_refs=DEFAULT_SOURCE_REFS,
        inputs=DEFAULT_INPUTS,
        log_behavior=DEFAULT_LOG_BEHAVIOR,
        target_location="ask after repo inspection",
        constraints=DEFAULT_CONSTRAINTS,
        done_looks_like=DEFAULT_DONE,
        verification_signal=DEFAULT_VERIFICATION,
        risk_level=DEFAULT_RISK,
    )


def read_pasted_block(expect_json: bool = False) -> str:
    """Read a pasted reply and return its text, finishing the way users paste.

    When expect_json is True (the sharpen reply is a JSON object), the block
    finishes the instant the captured text parses as JSON, so pasting it on one line or many
    completes with no terminator; an initial blank line also finishes and internal blank lines are
    preserved. Otherwise (a free-text critique that may contain blank lines)
    it finishes only on a terminator line. In every mode a line equal to END
    (case-insensitive) or the legacy <<END>>, or EOF, also finishes. Caps total
    size; reads literal text, so q is not treated as quit.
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
        line_size = len(line) + 1
        if size + line_size > PASTE_CAP:
            remaining = max(0, PASTE_CAP - size - 1)
            if remaining:
                collected.append(line[:remaining])
            print("Reply too large; using what was captured so far.")
            break
        size += line_size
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
    cleaned = (
        cleaned.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    )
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
    current = "\n".join(f"- {attr}: {answers[attr]}" for attr in KNOWN_FIELDS)
    schema_fields = ",\n    ".join(f'"{attr}": "..."' for attr in KNOWN_FIELDS)
    return (
        "You are helping refine the inputs to a prompt-builder generator.\n\n"
        f"{KAIZEN_SUMMARY}\n\n"
        "The user wants to build a new interactive prompt-builder script. Current draft answers:\n"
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
        "3. In recommended_capabilities, list robustness and UX capabilities this prompt-builder should include.\n"
        "Return only the json block, nothing else."
    )


def compose_critique_assist_request(draft_prompt: str) -> str:
    """Compose the critique request: review the draft, return JSON field edits.

    Uses the same JSON contract as the sharpen request so the reply can be
    parsed and applied identically (and auto-finishes on the JSON close).
    """
    schema_fields = ",\n    ".join(f'"{attr}": "..."' for attr in KNOWN_FIELDS)
    return (
        "You are reviewing a draft build-prompt that will instruct an LLM to create an "
        "interactive prompt-builder script.\n\n"
        f"{KAIZEN_SUMMARY}\n\n"
        "Critique the draft below for gaps, missing robustness or UX, unclear acceptance "
        "criteria, or anything that would force the user into many follow-up iterations. "
        "Then return improved input values that address your critique.\n\n"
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
        "3. In recommended_capabilities, list robustness and UX capabilities the script should include.\n"
        "Return only the json block, nothing else."
    )


def emit_assist_request(settings: OrderedDict[str, str], request_body: str) -> None:
    """Copy the assist request to the clipboard (when enabled) and print it."""
    from .output import copy_to_clipboard

    if is_enabled(settings["copy_to_clipboard"]):
        copied, message = copy_to_clipboard(request_body)
        if copied:
            print("Copied assist request to clipboard.")
        else:
            print(f"Clipboard copy skipped: {message}.")
    print(f"\n{ASSIST_OPEN}\n{request_body}\n{ASSIST_CLOSE}")


def apply_sharpen_response(
    answers: dict[str, str], block: str, events: list[str], kind: str = "sharpen"
) -> dict[str, str]:
    """Ingest a sharpen/critique reply and let the user accept/edit each suggestion."""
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
    if not suggestions:
        print("No recognized field suggestions in the reply.")
        events.append(f"{kind} round: no field suggestions (advisory only)")
        return answers

    accepted: list[str] = []
    edited: list[str] = []
    for attr, suggested in suggestions.items():
        if attr == "risk_level":
            default = suggested if suggested in RISK_LEVELS else answers.get("risk_level", DEFAULT_RISK)
            new_value = risk_menu(default)
        else:
            new_value = confirm_or_enter(
                f"{LABEL_BY_ATTR[attr]} (LLM-suggested)", "", suggested
            )
        answers[attr] = new_value
        (accepted if new_value == suggested else edited).append(attr)
    events.append(
        f"{kind} round: suggested {list(suggestions)}; accepted {accepted}; edited {edited}"
    )
    return answers


def record_assist_pass(
    devlog: list[str], session_root: str, kind: str, pass_no: int, block: str
) -> None:
    """Append a one-line record of one assist pass reply to the development log.

    The reply is stored as compact JSON (field values / critique notes only -
    never the build-prompt) so each pass can be reviewed later, even if the run
    is later interrupted. Single-line so it round-trips in the line-based zone.
    """
    parsed = parse_assist_response(block)
    if isinstance(parsed, dict):
        reply = json.dumps(parsed, ensure_ascii=False)
    else:
        reply = f"reply-unparsed ({len(block)} chars)"
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    devlog.append(
        f"[{timestamp}] session={session_root} | assist {kind} pass {pass_no} | reply={reply}"
    )


def run_assist_pass(
    settings: OrderedDict[str, str],
    answers: dict[str, str],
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
        from .run import build_prompt

        draft_entry = entry_from_answers(
            answers, "new script prompt", datetime.now().strftime("%Y-%m-%d %H:%M"), ""
        )
        request = compose_critique_assist_request(
            build_prompt(settings, draft_entry)
        )
    emit_assist_request(settings, request)
    block = read_pasted_block(expect_json=True)
    answers = apply_sharpen_response(answers, block, events, kind=kind)
    record_assist_pass(devlog, active.root, kind, pass_no, block)
    persist(answers)
    return answers


def run_assist_loop(
    settings: OrderedDict[str, str],
    answers: dict[str, str],
    history: list[RunEntry],
    events: list[str],
    devlog: list[str],
    active: SessionEntry,
    persist,
) -> dict[str, str]:
    """Run the optional copy-paste LLM-assist loop, returning final answers.

    Both sharpen and critique passes return JSON field edits; after each, the
    user is offered another pass with a different LLM, carrying improvements
    forward. Every pass is saved to the development log and to the session draft
    (via persist), so multi-LLM work is reviewable and never lost.
    """
    print(
        "\nLLM assist (optional): copy a request, paste it into any LLM, paste the reply back."
    )
    events.append("assist loop entered")
    pass_no = 0
    while True:
        choice = prompt_menu(
            "assist",
            "Get LLM help refining your answers, or skip to generate.",
            (
                ("sharpen", ("a",), "ask an LLM to sharpen your answers"),
                ("critique", ("c",), "ask an LLM to critique the draft and return edits"),
                ("skip", ("s",), "skip and generate now"),
            ),
            "skip",
        )
        if choice == "skip":
            events.append("assist: skipped to generate")
            return answers
        kind = "sharpen" if choice == "sharpen" else "critique"
        pass_no += 1
        answers = run_assist_pass(
            settings, answers, kind, history, events, devlog, active, persist, pass_no
        )
        while ask_yes_no(
            f"Run another {kind} pass with a different LLM for more development?", "n"
        ):
            pass_no += 1
            events.append(f"assist: another {kind} pass (different LLM)")
            answers = run_assist_pass(
                settings, answers, kind, history, events, devlog, active, persist, pass_no
            )

__all__ = tuple(name for name in globals() if not name.startswith("__"))
