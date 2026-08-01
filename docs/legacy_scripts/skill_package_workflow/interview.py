"""Bounded skill package prompt functions."""

from __future__ import annotations

from .basics import (
    any_large_source,
)
from .prompts import (
    build_intent_menu,
    confirm_or_enter,
    memory_file_policy_menu,
    parallelism_menu,
    prompt_slug,
    risk_menu,
    skill_category_menu,
    source_license_menu,
    subagent_review_policy_menu,
    target_agents_menu,
)
from .sources import (
    manage_source_registry,
)
from skill_package_prompt_base import (
    BACK,
    BUILD_INTENTS,
    DEFAULT_BUILD_INTENT,
    DEFAULT_MEMORY_FILE_POLICY,
    DEFAULT_PARALLELISM,
    DEFAULT_RISK,
    DEFAULT_SKILL_CATEGORY,
    DEFAULT_SKILL_SLUG,
    DEFAULT_SOURCE_LICENSE,
    DEFAULT_SUBAGENT_REVIEW_POLICY,
    DEFAULT_TARGET_AGENTS,
    FIELD_META,
    MEMORY_FILE_POLICIES,
    PARALLELISM_MODES,
    RISK_LEVELS,
    SKILL_CATEGORY_VALUES,
    SOURCE_LICENSES,
    SUBAGENT_REVIEW_POLICIES,
    TARGET_AGENTS,
    category_observation_default,
    datetime,
)
from skill_package_prompt_support import (
    RUN_DEFAULTS,
    RunEntry,
    SCALAR_FIELDS,
)
# ---- Interview engine -------------------------------------------------------
def print_interview_warning() -> None:
    """Warn about multi-line pastes and remind the user of :m/:b/:q."""
    print(
        "\nAnswering tips: type :m for a multi-line answer (paste, then a line with only END). "
        "Type :b to go back to the previous question, :q to quit."
    )
    print(
        "Note: pasting several lines directly will spill into the next questions - use :m for that."
    )


def ask_interview_step(key: str, answers: dict[str, str], sources: list, session_last: RunEntry | None, persist):
    """Ask one step, forwarding ``persist`` for sources and deriving the observation default by category."""
    if key == "skill_slug":
        default = answers.get("skill_slug") or (
            session_last.skill_slug if session_last and session_last.skill_slug else DEFAULT_SKILL_SLUG
        )
        return prompt_slug(default, answers.get("skill_name", ""), allow_back=True)
    if key == "target_agents":
        default = answers.get("target_agents") or (
            session_last.target_agents if session_last and session_last.target_agents in TARGET_AGENTS
            else DEFAULT_TARGET_AGENTS
        )
        return target_agents_menu(default, allow_back=True)
    if key == "skill_category":
        default = answers.get("skill_category") or (
            session_last.skill_category
            if session_last and getattr(session_last, "skill_category", "") in SKILL_CATEGORY_VALUES
            else DEFAULT_SKILL_CATEGORY
        )
        return skill_category_menu(default, allow_back=True)
    if key == "sources":
        return manage_source_registry(sources, persist)
    if key == "risk_level":
        default = answers.get("risk_level") or (
            session_last.risk_level if session_last and session_last.risk_level in RISK_LEVELS else DEFAULT_RISK
        )
        return risk_menu(default, allow_back=True)
    if key == "source_license":
        default = answers.get("source_license") or (
            session_last.source_license
            if session_last and session_last.source_license in SOURCE_LICENSES else DEFAULT_SOURCE_LICENSE
        )
        return source_license_menu(default, allow_back=True)
    if key == "memory_file_policy":
        default = answers.get("memory_file_policy") or (
            session_last.memory_file_policy
            if session_last and getattr(session_last, "memory_file_policy", "") in MEMORY_FILE_POLICIES
            else DEFAULT_MEMORY_FILE_POLICY
        )
        return memory_file_policy_menu(default, allow_back=True)
    if key == "subagent_review_policy":
        default = answers.get("subagent_review_policy") or (
            session_last.subagent_review_policy
            if session_last and getattr(session_last, "subagent_review_policy", "") in SUBAGENT_REVIEW_POLICIES
            else DEFAULT_SUBAGENT_REVIEW_POLICY
        )
        return subagent_review_policy_menu(default, allow_back=True)
    if key == "build_intent":
        default = answers.get("build_intent") or (
            session_last.build_intent
            if session_last and session_last.build_intent in BUILD_INTENTS else DEFAULT_BUILD_INTENT
        )
        return build_intent_menu(default, allow_back=True)
    if key == "parallelism":
        # Only offered when a registered source is large; otherwise transparently 'none'.
        if not any_large_source(sources):
            return DEFAULT_PARALLELISM
        target = answers.get("target_agents") or (
            session_last.target_agents if session_last and session_last.target_agents in TARGET_AGENTS
            else DEFAULT_TARGET_AGENTS
        )
        executor = "Claude" if target in ("Claude", "both") else "Codex"
        default = answers.get("parallelism") or (
            session_last.parallelism
            if session_last and getattr(session_last, "parallelism", "") in PARALLELISM_MODES
            else DEFAULT_PARALLELISM
        )
        return parallelism_menu(executor, default, allow_back=True)
    label, explanation, field_default = FIELD_META[key]
    if key == "observation_method":
        category = answers.get("skill_category") or (
            session_last.skill_category
            if session_last and getattr(session_last, "skill_category", "") in SKILL_CATEGORY_VALUES
            else DEFAULT_SKILL_CATEGORY
        )
        field_default = category_observation_default(category)
    if answers.get(key):
        current = answers[key]
    elif session_last is not None and getattr(session_last, key, ""):
        current = getattr(session_last, key)
    else:
        current = field_default
    return confirm_or_enter(label, explanation, current, allow_back=True)


INTERVIEW_STEPS = (
    "skill_name",
    "skill_slug",
    "build_intent",
    "skill_purpose",
    "target_agents",
    "skill_category",
    "trigger_conditions",
    "example_tasks",
    "negative_triggers",
    "sources",
    "parallelism",
    "source_license",
    "memory_file_policy",
    "subagent_review_policy",
    "user_workflow",
    "files_to_generate",
    "doc_depth",
    "verification_requirements",
    "known_gotchas",
    "quality_rubric",
    "observation_method",
    "privacy_constraints",
    "out_of_scope",
    "risk_level",
)


def run_interview(
    session_last: RunEntry | None, sources: list, persist, answers: dict[str, str] | None = None,
    start_index: int = 0,
) -> dict[str, str]:
    """Run the navigable interview (:b goes back) and return the scalar answers.

    The source registry is edited in place in ``sources``. ``persist(answers)``
    is called after every answer so the session's draft is always current and a
    quit-partway interview resumes exactly (sources included). Re-entrant: pass prior
    ``answers`` and a ``start_index`` to resume (e.g. when a later stage steps back),
    landing on a chosen question with all prior values prefilled as defaults.
    """
    print_interview_warning()
    if answers is None:
        answers = {}
    index = max(0, min(start_index, len(INTERVIEW_STEPS) - 1))
    while index < len(INTERVIEW_STEPS):
        key = INTERVIEW_STEPS[index]
        result = ask_interview_step(key, answers, sources, session_last, lambda: persist(answers))
        if result is BACK:
            if index == 0:
                print("Already at the first question.")
                continue
            index -= 1
            continue
        if key != "sources":
            answers[key] = result
        index += 1
        persist(answers)
    return answers


def entry_from_answers(
    answers: dict[str, str], sources: list, mode: str, timestamp: str, session: str
) -> RunEntry:
    """Build an entry, passing mode/session directly and defaulting the other scalar fields."""
    scalar = {
        attr: answers.get(attr, RUN_DEFAULTS.get(attr, ""))
        for _key, attr in SCALAR_FIELDS.items()
        if attr not in {"mode", "session"}
    }
    return RunEntry(
        timestamp=timestamp,
        mode=mode,
        session=session,
        sources=list(sources),
        **scalar,
    )


def draft_from_answers(
    answers: dict[str, str], sources: list, mode: str, session: str, fallback: RunEntry | None
) -> RunEntry:
    """Build a draft RunEntry from possibly-partial answers plus sources.

    Not-yet-answered scalar fields are filled from the prior draft/run (fallback)
    or built-in defaults, so the draft is always a valid, complete entry that can
    be saved and later reproduced.
    """
    defaults = dict(RUN_DEFAULTS)

    def pick(attr: str) -> str:
        """Return the answer for attr, else the fallback's value, else default."""
        value = answers.get(attr)
        if value:
            return value
        if fallback is not None and getattr(fallback, attr, ""):
            return getattr(fallback, attr)
        return defaults[attr]

    scalar = {
        attr: pick(attr)
        for _key, attr in SCALAR_FIELDS.items()
        if attr not in {"mode", "session"}
    }
    return RunEntry(
        timestamp=datetime.now().strftime("%Y-%m-%d %H:%M"),
        mode=mode,
        session=session,
        sources=list(sources) if sources else (list(fallback.sources) if fallback else []),
        **scalar,
    )

__all__ = tuple(name for name in globals() if not name.startswith("__"))
