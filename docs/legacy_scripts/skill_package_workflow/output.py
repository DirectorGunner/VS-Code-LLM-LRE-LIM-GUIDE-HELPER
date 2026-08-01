"""Bounded skill package prompt functions."""

from __future__ import annotations

from .build import (
    build_prompt,
)
from .run import (
    build_needs_ledger,
)
from skill_package_prompt_base import (
    BUILD_INTENTS,
    CLOSING_MARKER,
    LICENSE_MODE_BY_LICENSE,
    MEMORY_FILE_POLICIES,
    OPENING_MARKER,
    PARALLELISM_MODES,
    SKILL_CATEGORY_VALUES,
    SOURCE_LICENSES,
    SUBAGENT_REVIEW_POLICIES,
    TARGET_AGENTS,
    re,
)
from skill_package_prompt_support import (
    REQUIRED_FIELDS,
    SLUG_RE,
)
def build_output(settings: OrderedDict[str, str], run: RunEntry, run_number: int) -> str:
    """Wrap the generated prompt in terminal markers and verify it."""
    prompt = build_prompt(settings, run, run_number)
    verify_prompt(run, prompt)
    return "\n".join((OPENING_MARKER, prompt, CLOSING_MARKER))


def build_output_safely(settings: OrderedDict[str, str], run: RunEntry, run_number: int) -> str | None:
    """Build the output, or report a verification failure without crashing."""
    try:
        return build_output(settings, run, run_number)
    except RuntimeError as exc:
        print(f"Prompt failed verification and was not emitted: {exc}")
        return None


# Clauses that must appear in EVERY generated prompt regardless of license mode.
REQUIRED_PROMPT_SUBSTRINGS = (
    "savmi",
    "scope:",
    "adapt:",
    "verify:",
    "manage:",
    "improve:",
    "acceptance criteria",
    ".agents/skills/",
    "skill.md",
    "references/index.md",
    "references/topics.json",
    "keywords",
    "stop and ask",
    "exclude",
    "out of scope",
    "privacy",
    "secret",
    "do not invent",
    "todo",
    "discoverab",
    "codex",
    "claude",
    "budget",
    "fidelity",          # the verbatim-preserve block (#1)
    "absolute rule",
    "code is never recontextualized",
    "glossary",          # the Pass-0 preserve-glossary (#7)
    "router",            # the SKILL.md task-router table (#8)
    "frontmatter",
    "description: >-",
    "1024",
    "by topic",          # organize references by topic, not by source (#6)
    "verify_",           # the mandated ground-truth verifier script (#4)
    "second model",      # the output cross-check fragment (#10)
    "usage monitoring",  # the usage-monitoring section (#17)
    "tooling discipline",  # native-tools/no-ad-hoc-shell editing rule (#18)
    "skill-drafting",
    "staged collaboration gates",
    "skill category",
    "paraphrased trigger",
    "negative trigger",
    "overlap boundary",
    "gotchas",
    "quality harness",
    "good-vs-bad",
    "observation artifact",
    "memory-file assessment",
    "subagent review",
    "forward-test",
)
# Clauses required only in digest-and-attribute mode (permissive/owned sources).
DIGEST_ONLY_SUBSTRINGS = (
    "references/source-map.json",
    "source_label",
    "retrieved_or_commit",
    "license_note",
)
# Clauses required only in inspiration-only mode (copyleft/unknown sources).
INSPIRATION_ONLY_SUBSTRINGS = (
    "inspired by",
)

PLACEHOLDER_RE = re.compile(r"\(\s+\)|\{\s+\}|\[\s+\]")
FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)


def verify_prompt(run: RunEntry, prompt: str) -> None:
    """Raise RuntimeError if the run or generated prompt fails a binary check.

    Refuses to emit when a required field is empty, the slug is invalid, the
    registry is empty or has an unusable source, an empty placeholder remains,
    an overwrite/delete instruction lacks a stop-and-ask guard, or any required
    clause/schema substring is missing.
    """
    empty = [attr for attr in REQUIRED_FIELDS if not str(getattr(run, attr, "")).strip()]
    if empty:
        raise RuntimeError("required fields are empty: " + ", ".join(empty))
    if not SLUG_RE.match(run.skill_slug):
        raise RuntimeError(f"skill slug is not valid kebab-case: {run.skill_slug!r}")
    if run.target_agents not in TARGET_AGENTS:
        raise RuntimeError(f"target agent(s) invalid: {run.target_agents!r}")
    if run.skill_category not in SKILL_CATEGORY_VALUES:
        raise RuntimeError(f"skill category invalid: {run.skill_category!r}")
    if run.source_license not in SOURCE_LICENSES:
        raise RuntimeError(f"source license posture invalid: {run.source_license!r}")
    if run.build_intent not in BUILD_INTENTS:
        raise RuntimeError(f"build intent invalid: {run.build_intent!r}")
    if run.parallelism not in PARALLELISM_MODES:
        raise RuntimeError(f"parallelism mode invalid: {run.parallelism!r}")
    if run.memory_file_policy not in MEMORY_FILE_POLICIES:
        raise RuntimeError(f"memory-file policy invalid: {run.memory_file_policy!r}")
    if run.subagent_review_policy not in SUBAGENT_REVIEW_POLICIES:
        raise RuntimeError(f"subagent review policy invalid: {run.subagent_review_policy!r}")

    if not run.sources:
        raise RuntimeError("no sources registered; add at least one usable source")
    unusable = [src.label or src.location for src in run.sources if not src.is_usable()]
    if unusable:
        raise RuntimeError("local source(s) not found on disk: " + ", ".join(unusable))

    placeholder_scan_text = FENCED_CODE_RE.sub("", prompt)
    if PLACEHOLDER_RE.search(placeholder_scan_text):
        raise RuntimeError("generated prompt still contains an empty () / {} / [] placeholder")

    lower = prompt.lower()
    license_mode = LICENSE_MODE_BY_LICENSE.get(run.source_license, "inspiration")
    required = list(REQUIRED_PROMPT_SUBSTRINGS) + list(
        DIGEST_ONLY_SUBSTRINGS if license_mode == "digest" else INSPIRATION_ONLY_SUBSTRINGS
    )
    # Usage method follows the EXECUTING agent (derived from target_agents), not the ship-to set.
    executor = "Claude" if run.target_agents in ("Claude", "both") else "Codex"
    if executor == "Claude":
        required.append("api/oauth/usage")   # Claude usage endpoint (#17)
        required.append("oauth-2025-04-20")  # Claude OAuth beta header for usage endpoint (#17)
        required.append("five_hour")         # known Claude usage window (#17)
    else:
        required.append("ratelimits/read")                    # Codex app-server usage method (#17)
        required.append("codex_usage_check.py")               # bundled Codex usage checker (#17)
        required.append("codex_usage_bridge.cmd")             # one-click user bridge launcher (#17)
        required.append("--login")                            # explicit Codex authentication option (#17)
        required.append("--app-server-url")                   # sandbox-compatible user app-server bridge (#17)
        required.append("--repo-local-home")                  # repo-local credential persistence option (#17)
        required.append("--run-bridge")                       # visible bridge lifecycle mode (#17)
        required.append("--login-if-needed")                  # bridge first-run auth preflight (#17)
        required.append("ai/work/.gitignore")                 # repo-local credential safety guard (#17)
        required.append("usedpercent")                        # Codex usage field (#17)
        required.append("enable device code authorization")   # Codex device-code prerequisite (#17)
    if build_needs_ledger(run):
        required.append("resumable ledger")  # large/multi-batch build progress ledger (#19)
    if any(src.is_url() for src in run.sources):
        required.append("fetch")             # URL sources must be fetched, not invented (#20)
    if run.parallelism != "none":
        required.append("agent parallelism")  # parallel-subagent section for large builds (#21)
        if run.parallelism in ("opus", "haiku"):
            required.append(run.parallelism)  # the chosen Claude subagent model is named
    missing = [token for token in required if token not in lower]
    if missing:
        raise RuntimeError("generated prompt missing required text: " + ", ".join(missing))

    if ("overwrite" in lower or "delete" in lower) and "stop and ask" not in lower:
        raise RuntimeError("overwrite/delete instruction lacks a stop-and-ask guard")

__all__ = tuple(name for name in globals() if not name.startswith("__"))
