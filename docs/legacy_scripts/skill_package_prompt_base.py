"""Build paste-ready prompts that make a VS Code extension LLM author a deeply-digested skill package.

This interactive, standard-library-only script interviews you and assembles a
single build-prompt you paste into Codex or Claude. That prompt drives the
extension LLM to research the sources you registered and rewrite them into
concise, attributed, LLM-optimized Markdown under a skill's ``references/``
area, not raw dumps. The script never calls an LLM and never touches the
network; it only interviews, records, validates, and assembles the prompt.

Design mirrors the sibling ``script_prompt_builder.py``: a 5-zone
sibling ``.log`` (SETTINGS, SESSIONS, SESSION DRAFTS, RUN HISTORY, DEVELOPMENT
LOG), named sessions with New/Continue, draft persistence so a quit-partway
interview resumes exactly, an optional copy-paste LLM-assist loop, clipboard
copy with a printed fallback, and verify-before-emit. The genuinely new piece
is an editable source registry whose contents survive quit/Continue.
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import difflib
import importlib
import json
import os
import re
import subprocess
import sys
from collections import OrderedDict
from ctypes import wintypes
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from skill_package_prompt_support import RunEntry

try:
    # Optional: salvages the slightly-broken JSON LLMs commonly emit. The
    # script runs fine without it (stdlib parsing + advisory fallback) and can
    # offer to install it when the assist loop is on.
    import json_repair
except ImportError:  # pragma: no cover - exercised only when the package is absent
    json_repair = None

# (import name, pip name, why it helps) for optional packages the assist loop
# can use. Kept generic so more can be added without reshaping the code.
OPTIONAL_DEPENDENCIES = (
    ("json_repair", "json-repair", "more robust parsing of pasted LLM replies"),
)
OPTIONAL_MODULES = {"json_repair": json_repair}


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")
if hasattr(sys.stdin, "reconfigure"):
    # utf-8-sig strips the BOM that Windows shells can prepend to piped input
    sys.stdin.reconfigure(encoding="utf-8-sig")


ENTRY_PATH = Path(__file__).with_name("skill_package_prompt_builder.py")
LOG_PATH = ENTRY_PATH.with_suffix(".log")
SCRIPT_DIR = ENTRY_PATH.resolve().parent
SCRIPT_STEM = ENTRY_PATH.stem
SCRIPT_VERSION = "0.1.0"


class QuitRequested(Exception):
    """Raised when the user types :q/:quit at any prompt to exit cleanly."""


class CliError(Exception):
    """Raised for noninteractive CLI errors that should print cleanly and exit non-zero."""


# Sentinel returned by interview prompts when the user types :b/:back to go to
# the previous question (only when the prompt was called with allow_back=True).
BACK = object()
MULTILINE_SENTINEL = "END"


def find_repo_root(start: Path) -> Path:
    """Find the repository root by walking upward from a starting folder.

    The repo root gives the script stable defaults without hard-coding one
    person's machine path.
    """
    for candidate in (start, *start.parents):
        if (candidate / "AGENTS.md").is_file() or (candidate / ".git").exists():
            return candidate
    return start


TOOL_ROOT = find_repo_root(SCRIPT_DIR)

SETTINGS_MARKER = "# ==== SETTINGS (current defaults; rewritten in place by the script) ===="
SESSIONS_MARKER = "# ==== SESSIONS (root-hash working contexts; newest last) ===="
DRAFTS_MARKER = "# ==== SESSION DRAFTS (latest answers per session; rewritten in place) ===="
HISTORY_MARKER = "# ==== RUN HISTORY (append-only; newest last) ===="
DEVLOG_MARKER = "# ==== DEVELOPMENT LOG (append-only; decisions and actions per run) ===="

# Single generate mode kept so the mode menu can still host the r/s/:q commands
# and so RUN HISTORY lines stay forward-compatible with the sibling format.
MODES = ("skill build prompt",)
BACKUP_MODES = ("ask", "always", "never")
RISK_LEVELS = ("low", "medium", "high")
ASSIST_MODES = ("on", "off")
TARGET_AGENTS = ("Codex", "Claude", "both")
SOURCE_TYPES = ("official-docs", "local-file", "url", "example", "api", "tutorial", "note")
PRIORITIES = ("high", "medium", "low")
TRUST_LEVELS = ("official", "verified", "community", "unverified")
# License posture of the registered sources, taken collectively. Drives whether the
# generated prompt uses a digest-and-attribute model (safe for permissive/owned text)
# or an inspiration-only original-authoring model (required for copyleft/unknown text,
# the lesson from recontextualizing the copyleft blender/lumberyard mirrors).
SOURCE_LICENSES = ("permissive-or-owned", "copyleft-or-restricted", "unknown")
BUILD_INTENTS = ("new", "update")
# Agent-parallelism mode for the generated prompt. Offered only when a registered source is large
# (a URL doc-site, a big/unknown-page PDF, or a big local file). "none" = sequential build;
# "generic" = model-agnostic parallel subagents (used for Codex / non-Claude executors);
# "haiku"/"opus" = Claude subagents launched with that model (Haiku = fast/cheap bulk fetch+digest,
# Opus = strongest reasoning). The orchestrator always owns writes/ledger/verify (no write races).
PARALLELISM_MODES = ("none", "generic", "haiku", "opus")

# Each risk level maps to a concrete control strength for the receiving LLM,
# so the answer changes behavior instead of just being echoed back.
RISK_GUIDANCE = OrderedDict(
    (
        (
            "low",
            "proceed through the agreed spec on your own, checkpointing after "
            "each reviewable increment.",
        ),
        (
            "medium",
            "confirm key decisions and assumptions with the user before "
            "writing files; do not proceed on unconfirmed assumptions.",
        ),
        (
            "high",
            "require explicit user confirmation for every key decision, and "
            "propose tool-level guardrails (permission rules, hooks, or "
            "sandboxing) before touching anything hard to reverse.",
        ),
    )
)

# Each license posture switches the attribution model the generated prompt enforces.
# "digest" keeps source-map.json + per-file license_note (fine for permissive/owned text);
# "inspiration" forbids reproducing source text, drops source-map.json, and requires an
# `## Inspired by` originality section (the copyleft-safe posture). Unknown is treated as
# inspiration because it is the safe default.
LICENSE_MODE_BY_LICENSE = OrderedDict(
    (
        ("permissive-or-owned", "digest"),
        ("copyleft-or-restricted", "inspiration"),
        ("unknown", "inspiration"),
    )
)
LICENSE_GUIDANCE = OrderedDict(
    (
        (
            "permissive-or-owned",
            "Sources are permissively licensed or owned by the user: you MAY quote or closely "
            "paraphrase, but still digest rather than dump. Produce references/source-map.json "
            "and a per-file license_note.",
        ),
        (
            "copyleft-or-restricted",
            "Sources are copyleft or otherwise restricted: write ORIGINAL content informed by them, "
            "reproduce NO source sentences or structure, OMIT source-map.json/license_note, and add "
            "an `## Inspired by` section listing the sources as inspiration only.",
        ),
        (
            "unknown",
            "Source licensing is unknown: treat it as restricted, so write ORIGINAL content, reproduce "
            "NO source text, OMIT source-map.json/license_note, and add an `## Inspired by` section.",
        ),
    )
)

SETTING_KEYS = (
    "mode",
    "assist_mode",
    "copy_to_clipboard",
    "backup_mode",
    "backup_folder",
    "prompt_archive_folder",
    "result_log_folder",
)

DEFAULT_SETTINGS = OrderedDict(
    (
        ("mode", "skill build prompt"),
        ("assist_mode", "on"),
        ("copy_to_clipboard", "yes"),
        ("backup_mode", "ask"),
        # Declared repo-relative (portable); resolved to absolute when written or emitted.
        ("backup_folder", "user/user-generated-prompts"),
        ("prompt_archive_folder", "user/prompts-given"),
        ("result_log_folder", "user/prompt-results-logs"),
    )
)

FOLDER_EXPLANATIONS = {
    "backup_folder": "Where optional Markdown backups of generated prompts are saved.",
    "prompt_archive_folder": "Repo folder where the extension saves the exact prompt it received.",
    "result_log_folder": "Repo folder where the extension writes its work log after building.",
}
# Folder settings should never be a bare confirm word - guard against the common
# habit of typing y/n at the one-step prompt (which would set the folder to "y").
PATH_SETTINGS = ("backup_folder", "prompt_archive_folder", "result_log_folder")
CONFIRM_TOKENS = {"y", "yes", "n", "no"}

# ---- Interview default values (real text, never placeholders) ----------------
DEFAULT_SKILL_NAME = "Example Skill"
DEFAULT_SKILL_SLUG = "example-skill"
DEFAULT_SKILL_PURPOSE = "give an agent focused, source-backed guidance for one specific task"
DEFAULT_TARGET_AGENTS = "both"
DEFAULT_TRIGGERS = (
    "when the user asks about the skill's topic by name or by describing the task, "
    "or opens files related to it"
)
DEFAULT_WORKFLOW = (
    "the agent loads SKILL.md, follows its steps, and reads only the reference files it needs"
)
DEFAULT_FILES = (
    "SKILL.md plus a references/ folder organized by topic (INDEX.md, topics.json, and one "
    "Markdown file per concern), and a ground-truth verifier script"
)
DEFAULT_DOC_DEPTH = (
    "each reference file at most about 600 words, chunked under H2/H3 headings, "
    "one example per concept, no raw dumps"
)
DEFAULT_VERIFICATION = (
    "every reference is listed in INDEX.md and topics.json and reachable from the SKILL.md task-router; "
    "the preserve-glossary is verified against the references; no unresolved placeholders; no invented facts"
)
DEFAULT_PRIVACY = (
    "do not copy secrets, tokens, credentials, or personal data into any file; "
    "redact sensitive values and note the redaction"
)
DEFAULT_OUT_OF_SCOPE = "anything not directly needed to perform the skill's one task"
DEFAULT_RISK = "high"
DEFAULT_SOURCE_LICENSE = "unknown"
DEFAULT_BUILD_INTENT = "new"
DEFAULT_PARALLELISM = "none"
SKILL_CATEGORIES = OrderedDict(
    (
        ("library-api-reference", "Library and API reference"),
        ("product-verification", "Product verification"),
        ("data-fetching-analysis", "Data fetching and analysis"),
        ("business-process-automation", "Business process and team automation"),
        ("code-scaffolding-templates", "Code scaffolding and templates"),
        ("code-quality-review", "Code quality and review"),
        ("ci-cd-deployment", "CI/CD and deployment"),
        ("runbook", "Runbook"),
        ("infrastructure-operations", "Infrastructure operations"),
    )
)
SKILL_CATEGORY_VALUES = tuple(SKILL_CATEGORIES)
MEMORY_FILE_POLICIES = ("assess-then-ask", "read-only", "edit-with-explicit-approval")
SUBAGENT_REVIEW_POLICIES = ("nontrivial", "high-risk-only", "optional", "none")
DEFAULT_SKILL_CATEGORY = "library-api-reference"
DEFAULT_EXAMPLE_TASKS = (
    "include one direct trigger task, one paraphrased trigger task that omits the skill name, "
    "and one adjacent negative-trigger task"
)
DEFAULT_NEGATIVE_TRIGGERS = "adjacent tasks that should use another skill or no skill at all"
DEFAULT_KNOWN_GOTCHAS = (
    "specific recurring failure modes the skill must prevent; avoid generic cautions"
)
DEFAULT_QUALITY_RUBRIC = (
    "good output triggers correctly, follows the workflow, uses the right references, "
    "asks missing setup questions, verifies with evidence, and rejects shallow or invented output"
)
DEFAULT_OBSERVATION_METHOD = "category-default"
DEFAULT_MEMORY_FILE_POLICY = "assess-then-ask"
DEFAULT_SUBAGENT_REVIEW_POLICY = "nontrivial"


def category_observation_default(category: str) -> str:
    """Return the default observation artifact for a skill category."""
    return {
        "library-api-reference": "runnable examples, import checks, command checks, or minimal API smoke tests",
        "product-verification": "Playwright runs, screenshots, traces, console logs, or rendered UI inspection",
        "data-fetching-analysis": "sample query results, dashboard snapshots, row counts, or reconciled totals",
        "business-process-automation": "completed checklist, generated artifact, approval record, or process log",
        "code-scaffolding-templates": "generated files plus compile/test output, snapshot comparison, or smoke run",
        "code-quality-review": "seeded bad examples, review findings, tests, and before/after diffs",
        "ci-cd-deployment": "dry-run output, CI status, deployment status, logs, or rollback evidence",
        "runbook": "collected evidence, command traces, timeline, or structured incident report",
        "infrastructure-operations": "dry-run plan, resource diff, metrics snapshot, or post-action verification",
    }.get(category, "task-specific tests, logs, traces, screenshots, sample runs, or fixtures")


def category_label(category: str) -> str:
    """Return a human-readable label for a skill category value."""
    return SKILL_CATEGORIES.get(category, category)


def resolved_observation_method(run: "RunEntry") -> str:
    """Return the observation method after applying category defaults."""
    raw = (run.observation_method or "").strip()
    if not raw or raw == DEFAULT_OBSERVATION_METHOD:
        return category_observation_default(run.skill_category)
    return raw

# (attribute, friendly label, one-line explanation, default) for every free-text
# interview field, in question order. Special steps (slug, target_agents,
# sources, risk_level) are handled separately by ask_interview_step.
INTERVIEW_FIELDS = (
    (
        "skill_name",
        "What is the skill's human-readable name?",
        "A short title for the skill (the YAML 'name' is derived from the slug, not this).",
        DEFAULT_SKILL_NAME,
    ),
    (
        "skill_purpose",
        "What does this skill do?",
        "The one task the skill exists to support, in a sentence.",
        DEFAULT_SKILL_PURPOSE,
    ),
    (
        "trigger_conditions",
        "When should an agent reach for this skill?",
        "Trigger-rich 'when to use' text, including phrases and file types that should invoke it.\n"
        "This becomes the pushy SKILL.md description, so be concrete.",
        DEFAULT_TRIGGERS,
    ),
    (
        "example_tasks",
        "What example tasks should prove the trigger behavior?",
        "Include one direct trigger, one paraphrased trigger, and one negative-trigger example.",
        DEFAULT_EXAMPLE_TASKS,
    ),
    (
        "negative_triggers",
        "What adjacent tasks should NOT use this skill?",
        "Names overlap boundaries and nearby work that belongs to another skill or a generic answer.",
        DEFAULT_NEGATIVE_TRIGGERS,
    ),
    (
        "user_workflow",
        "How will the agent use the skill at run time?",
        "The expected workflow the skill supports.",
        DEFAULT_WORKFLOW,
    ),
    (
        "files_to_generate",
        "Which files should the LLM create?",
        "Defaults to the mandated skill-package set; edit only if you need more.",
        DEFAULT_FILES,
    ),
    (
        "doc_depth",
        "How deep should each reference file be?",
        "Sets the per-file word/token budget and digestion style the prompt enforces.",
        DEFAULT_DOC_DEPTH,
    ),
    (
        "verification_requirements",
        "What must be true for the skill to count as done?",
        "The verification requirements the LLM must self-check.",
        DEFAULT_VERIFICATION,
    ),
    (
        "known_gotchas",
        "What recurring gotchas must the skill prevent?",
        "Concrete failure modes and how the skill should steer around them.",
        DEFAULT_KNOWN_GOTCHAS,
    ),
    (
        "quality_rubric",
        "How should good vs bad skill output be judged?",
        "The task-specific rubric the receiving agent must use before claiming success.",
        DEFAULT_QUALITY_RUBRIC,
    ),
    (
        "observation_method",
        "How should the agent observe output while building?",
        "Use category-default, or name tests/logs/screenshots/traces/sample runs/fixtures to inspect.",
        DEFAULT_OBSERVATION_METHOD,
    ),
    (
        "privacy_constraints",
        "Any privacy or secret-handling rules?",
        "How the LLM must handle secrets, credentials, and personal data.",
        DEFAULT_PRIVACY,
    ),
    (
        "out_of_scope",
        "What is explicitly out of scope?",
        "The EXCLUDE boundary - what the skill must NOT cover.",
        DEFAULT_OUT_OF_SCOPE,
    ),
)
# attr -> (label, explanation, default) for the navigable interview steps.
FIELD_META = {attr: (label, explain, default) for attr, label, explain, default in INTERVIEW_FIELDS}
LABEL_BY_ATTR = {attr: label for attr, label, _explain, _default in INTERVIEW_FIELDS}
LABEL_BY_ATTR["skill_slug"] = "skill slug"
LABEL_BY_ATTR["target_agents"] = "target agent(s)"
LABEL_BY_ATTR["risk_level"] = "risk level"
LABEL_BY_ATTR["source_license"] = "source license posture"
LABEL_BY_ATTR["build_intent"] = "build intent"
LABEL_BY_ATTR["parallelism"] = "agent parallelism"
LABEL_BY_ATTR["skill_category"] = "skill category"
LABEL_BY_ATTR["memory_file_policy"] = "memory-file policy"
LABEL_BY_ATTR["subagent_review_policy"] = "subagent review policy"
# Field attributes the assist loop may suggest values for. Slug and sources are
# excluded: the slug is validated separately, and sources are a structured
# registry, not free text.
KNOWN_FIELDS = tuple(attr for attr, _l, _e, _d in INTERVIEW_FIELDS) + (
    "target_agents", "risk_level", "source_license", "build_intent", "parallelism", "skill_category",
    "memory_file_policy", "subagent_review_policy",
)

OPENING_MARKER = "==== GENERATED PROMPT: paste into your LLM ===="
CLOSING_MARKER = "==== END GENERATED PROMPT ===="
ASSIST_OPEN = "==== ASSIST REQUEST: paste into any LLM, then paste the reply back ===="
ASSIST_CLOSE = "==== END ASSIST REQUEST ===="
PASTE_SENTINEL = "<<END>>"
PASTE_CAP = 100_000

KAIZEN_SYSTEM_SUMMARY = """Use the Kaizen System SAVMI loop as the operating model:
- Scope: research evidence, clarify user intent, name assumptions, and define acceptance criteria before editing.
- Adapt: make bounded changes through explicit execution contracts and deterministic scripts where practical.
- Verify: use deterministic checks first, then structured synthesis where judgment is required, and produce a clear go/no-go result.
- Manage: record tasks, plans, proof, artifacts, source locks, evals, and learning records through the local harness.
- Improve: use managed evidence to decide what should feed the next Scope cycle."""

# Fixed JSON shapes, stated verbatim in the generated prompt. Kept as plain
# (non f-string) constants so their braces never collide with str.format.
SOURCE_MAP_SCHEMA = """`references/source-map.json` is a JSON object: {"schema_version": 1, "entries": [ one entry per reference file ]}.
Because references are organized by topic, a single file may draw on MORE THAN ONE source, so each entry lists all sources it used.
Each entry MUST have exactly these keys and nothing else:
{
  "file": "references/<reference-file>.md",
  "sources": [
    {
      "source_label": "the human-readable label from the source registry",
      "source_type": "official-docs | local-file | url | example | api | tutorial | note",
      "source_location": "the URL or repo-relative/local path of the source",
      "retrieved_or_commit": "retrieval date YYYY-MM-DD for URLs, or a commit/path note for local files",
      "attribution": "who authored the source and any required credit",
      "license_note": "license or usage note; if you keep any raw excerpt, justify it here"
    }
  ]
}"""

TOPICS_SCHEMA = """`references/topics.json` is a JSON object: {"schema_version": 1, "topics": [ one entry per reference file ]}.
Each entry MUST have exactly these keys and nothing else:
{
  "topic": "short topic title",
  "file": "references/<reference-file>.md",
  "summary": "one or two sentences on what the file covers",
  "keywords": ["keyword-one", "keyword-two", "keyword-three"]
}"""


__all__ = tuple(name for name in globals() if not name.startswith("__"))
