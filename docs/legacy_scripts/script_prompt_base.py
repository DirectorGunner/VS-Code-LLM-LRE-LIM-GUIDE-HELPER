"""Build paste-ready prompts for creating new prompt-generation scripts.

Deterministic core plus an optional copy-paste LLM-assist loop: the script
composes an assist request you paste into any LLM (ChatGPT, Claude, Codex, ...),
you paste the reply back, and the script turns suggestions into editable
defaults for your interview answers. The final build-prompt is always assembled
deterministically from those answers, so `last` stays byte-reproducible.

The generated prompt is tailored to where it will run: a repo-aware VS Code AI
extension (Claude / Codex) or an online LLM that cannot see your files.
"""

from __future__ import annotations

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
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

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


ENTRY_PATH = Path(__file__).with_name("script_prompt_builder.py")
LOG_PATH = ENTRY_PATH.resolve().with_suffix(".log")
SCRIPT_DIR = ENTRY_PATH.resolve().parent
SCRIPT_STEM = ENTRY_PATH.stem


class QuitRequested(Exception):
    """Raised when the user types q/quit at any prompt to exit cleanly."""


# Sentinel returned by interview prompts when the user types b/back to go to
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


REPO_ROOT = find_repo_root(SCRIPT_DIR)

SETTINGS_MARKER = "# ==== SETTINGS (current defaults; rewritten in place by the script) ===="
SESSIONS_MARKER = "# ==== SESSIONS (root-hash working contexts; newest last) ===="
DRAFTS_MARKER = "# ==== SESSION DRAFTS (latest answers per session; rewritten in place) ===="
HISTORY_MARKER = "# ==== RUN HISTORY (append-only; newest last) ===="
DEVLOG_MARKER = "# ==== DEVELOPMENT LOG (append-only; decisions and actions per run) ===="

MODES = ("new script prompt", "meta prompt")
BACKUP_MODES = ("ask", "always", "never")
RISK_LEVELS = ("low", "medium", "high")
ASSIST_MODES = ("on", "off")
LLM_TARGETS = ("extension", "online")
EXTENSION_NAMES = ("Claude", "Codex")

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
            "editing; do not proceed on unconfirmed assumptions.",
        ),
        (
            "high",
            "require explicit user confirmation for every key decision, and "
            "propose tool-level guardrails (permission rules, hooks, or "
            "sandboxing) before touching anything hard to reverse.",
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
        ("mode", "new script prompt"),
        ("assist_mode", "on"),
        ("copy_to_clipboard", "yes"),
        ("backup_mode", "ask"),
        ("backup_folder", str(REPO_ROOT / "user" / "user-generated-prompts")),
        ("prompt_archive_folder", str(REPO_ROOT / "user" / "prompts-given")),
        ("result_log_folder", str(REPO_ROOT / "user" / "prompt-results-logs")),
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

DEFAULT_DECISION = "doing this by hand is slow and inconsistent; I want reliable, repeatable prompts"
DEFAULT_TASK = "build a new interactive prompt-generation script"
DEFAULT_AUDIENCE = "a developer who runs the script and pastes its prompts into an LLM"
DEFAULT_CONSUMERS_EXTENSION = "the VS Code extension writes the script into the repo, then I run it"
DEFAULT_CONSUMERS_ONLINE = "I paste the LLM's output, save the script myself, then run it"
DEFAULT_PROMPT_OUTPUT = "a complete prompt the user can paste into an LLM"
DEFAULT_SOURCE_REFS = (
    "the Kaizen System (SAVMI) and an existing "
    "prompt-builder script as a reference implementation"
)
DEFAULT_INPUTS = "interactive terminal questions with clear prompts and defaults"
DEFAULT_LOG_BEHAVIOR = "sibling .log with SETTINGS and RUN HISTORY zones; prompts are not stored in the log"
DEFAULT_LOCATION = "ask the user after inspecting the existing script categories"
DEFAULT_CONSTRAINTS = "Python 3.10+, standard library only, UTF-8 file I/O, pathlib paths"
DEFAULT_DONE = (
    "first run ends in a complete prompt with zero unresolved placeholders; "
    "the sibling log has both zones; the unittest suite passes"
)
DEFAULT_VERIFICATION = "real script runs, log inspection, and unittest coverage"
DEFAULT_RISK = "medium"
DEFAULT_ONLINE_NAME = "ChatGPT"

# (attribute, friendly label, one-line explanation, default) for every
# free-text interview field, in question order.
INTERVIEW_FIELDS = (
    (
        "task",
        "What should the new script help you build prompts for?",
        "The kind of prompt-builder you want to create.",
        DEFAULT_TASK,
    ),
    (
        "driving_decision",
        "What problem does that solve for you?",
        "The recurring problem the prompts above should fix - the reason this script is worth building.\n"
        "Describe the pain or goal, not how the script works. A clear objective is fine.\n"
        "Example: getting scattered online and downloaded docs into LLM-optimized markdown an agent can actually use, which is hard to do well by hand.",
        DEFAULT_DECISION,
    ),
    (
        "audience",
        "Who will run this script and use its prompts?",
        "The person who runs the script day to day.",
        DEFAULT_AUDIENCE,
    ),
    (
        "consumers_next_action",
        "After a prompt is generated, what happens next?",
        "Who or what consumes the prompt and the next step they take.",
        DEFAULT_CONSUMERS_EXTENSION,
    ),
    (
        "prompt_output",
        "What should each generated prompt make the LLM produce?",
        "The artifact the LLM should output when given the prompt.",
        DEFAULT_PROMPT_OUTPUT,
    ),
    (
        "source_refs",
        "Any reference material the LLM should follow?",
        "Docs or examples that define the expected output (describe them for online LLMs).",
        DEFAULT_SOURCE_REFS,
    ),
    (
        "inputs",
        "How should the script ask its questions?",
        "How the user interacts with the script.",
        DEFAULT_INPUTS,
    ),
    (
        "log_behavior",
        "How should the script remember settings and history?",
        "Whether and how it keeps a sibling log.",
        DEFAULT_LOG_BEHAVIOR,
    ),
    (
        "target_location",
        "Where should the new script live?",
        "Folder for the new script (used only for a repo-aware extension).",
        DEFAULT_LOCATION,
    ),
    (
        "constraints",
        "Any hard limits?",
        "Language, runtime, or library constraints.",
        DEFAULT_CONSTRAINTS,
    ),
    (
        "done_looks_like",
        "How will you know it's finished and correct?",
        "Your definition of done.",
        DEFAULT_DONE,
    ),
    (
        "verification_signal",
        "How will you verify it actually works?",
        "The real signal you'll check.",
        DEFAULT_VERIFICATION,
    ),
)
LABEL_BY_ATTR = {attr: label for attr, label, _explain, _default in INTERVIEW_FIELDS}
LABEL_BY_ATTR["risk_level"] = "risk level"
# attr -> (label, explanation, default) for the navigable interview steps.
FIELD_META = {attr: (label, explain, default) for attr, label, explain, default in INTERVIEW_FIELDS}
# Field attributes the assist loop may suggest values for (risk_level last).
KNOWN_FIELDS = tuple(attr for attr, _l, _e, _d in INTERVIEW_FIELDS) + ("risk_level",)

OPENING_MARKER = "==== GENERATED PROMPT — paste into your LLM ===="
CLOSING_MARKER = "==== END GENERATED PROMPT ===="
ASSIST_OPEN = "==== ASSIST REQUEST — paste into any LLM, then paste the reply back ===="
ASSIST_CLOSE = "==== END ASSIST REQUEST ===="
PASTE_SENTINEL = "<<END>>"
PASTE_CAP = 100_000
# Tokens an online prompt must never contain (it cannot see repo files).
ONLINE_BANNED_TOKENS = (
    "claude.md",
    "agents.md",
    ".agents",
    "ai/work",
    "user-generated-prompts",
    "repo-relative",
)

KAIZEN_SUMMARY = """Use the Kaizen System (SAVMI) as the operating model. Scale the rigor of each layer to the risk, ambiguity, cost, and blast radius of the work:
- Scope: turn intent and evidence into a compact Iterative Spec before changing anything - goal, consumers, inputs, assumptions and how they will be tested, explicit boundaries, and verifiable acceptance criteria. Do evidence-only research, interview the user to remove risky ambiguity, and pause at decision and approval gates instead of drifting when scope, risk, cost, or behavior changes.
- Adapt: turn the approved scope into bounded execution under a contract that states what may be read, written, and run, what is forbidden, the required capabilities, the expected outputs, and rollback. Work in small increments, push deterministic mechanics (naming, formatting, paths, schemas, ledger writes) into scripts, and revise the plan when evidence changes.
- Verify: answer go or no-go with deterministic evidence first - tests, linters, type checks, schema validators, command output, rendered screenshots, and hashes - and use human or model synthesis only where judgment is needed. Record the result with ordered, evidence-cited findings labeled by severity, scope, and actionability.
- Manage: keep durable, structured records (tasks, plans, ledgers, proof, source locks, artifacts, and GOTCHA/LEARNING/LEARNED lessons) through deterministic write paths instead of relying on chat memory; keep records small and queryable.
- Improve: retrospect on what failed or repeated, what should become a script, an eval, or a quality rule, and what to delete; promote GOTCHA -> LEARNING -> LEARNED and feed better priorities into the next Scope cycle.
Evidence authority: raw upstream evidence - source code, specifications, official docs, test output, logs, hashes, and explicit user decisions - outranks summaries and model synthesis; when they conflict, return to the evidence and record the correction."""

NEW_SCRIPT_EXTENSION_TEMPLATE = """You are working in a VS Code repository as my chosen AI extension: {llm_name}. You can read files in this repository.

Goal
Build or plan a new prompt-generation script for this request: {task}.
Problem it solves: {driving_decision}.

Consumers and next action
- Primary user: {audience}.
- After a prompt is generated: {consumers_next_action}.
- The script should produce: {prompt_output}.

Context and required repo inspection
- Before implementing, inspect the repository structure, existing prompt scripts, README files, tests, and gitignore rules.
- Follow the repo conventions in {memory_file_abs} and the .agents folder if present.
- Review the current user-generated-prompts subfolder layout if it exists. If it does not exist, say that clearly.
- Ask the user where they want the new script placed after inspection, and suggest likely destination folders based on existing script categories.
- Do not invent missing folders silently; only create new repo folders when explicitly asked by the user.
- Treat these source references as starting points: {source_refs}.

Kaizen operating method (SAVMI)
{kaizen_summary}

Scope for the receiving LLM
- Produce the smallest reviewable increment that creates the requested prompt-generation script.
- Keep the script interactive in the terminal: {inputs}.
- Use this log behavior unless the user changes it: {log_behavior}.
- Default placement preference from the user: {target_location}.
- Constraints: {constraints}.
- Cost of error is {risk_level}: {risk_guidance}

Acceptance criteria
- The user's definition of done: {done_looks_like}.
- Before starting, outline the precise evaluation criteria you will use; make each criterion observable and binary where possible.
- Make the user verify key decisions explicitly to ensure nothing is missed.

Implementation requirements
- Use Python 3.10+ and the standard library only.
- Keep the script fully self-contained: one file with all prompt templates embedded as string constants — never read template text from another file at runtime, and never import from sibling scripts.
- Use single number or letter shortcuts for modes and commands; reserve free typing for descriptive values; allow q to quit at any question.
- Copy generated prompts to the clipboard when supported, but always print the prompt between unmistakable markers.
- Protect one-click launches: keep the terminal open at the end when running interactively outside VS Code so the user cannot lose the prompt.
- Add docstrings to every function and helper class so a Python learner can understand the script.
- Never write generated prompt text to a sibling log.
- Keep tests and any other working documents under the repo's gitignored work area (AI/work/); do not add new repo folders for them.
- The script may optionally include the same copy-paste LLM-assist loop this generator uses, but it must stay fully functional without it.

Build in two passes
- Pass 1: draft the script to the spec and the capability decisions above.
- Pass 2: self-review the draft against this rubric before showing it, and fix every gap:
  - input edge cases handled (bracketed, empty, or oversized answers do not corrupt output);
  - interrupted runs (EOF / Ctrl-C / quit) leave the log and any written files valid;
  - the same inputs reproduce the same output;
  - persistence and recall of prior runs where the goal benefits;
  - single number/letter controls, with descriptive values typed in full;
  - the emitted artifact prints between clear markers and is self-contained;
  - tests live under AI/work and pass; every function and class has a docstring.
- Only present the script after this self-review pass.

Prompt/result logging instructions for this run
- Save the exact prompt you received to this repo-relative path: {prompt_archive_path}.
- After completing the work, write a Markdown work log to this repo-relative path: {result_log_path}.
- Use relative repo links or paths when referring to files.

Verification plan
- External signal to use: {verification_signal}.
- Add or update standard-library unittest coverage and run it before claiming success.
- Report what passed, what was not run, and any residual risk.

Checkpoint instruction
Before making non-trivial edits, show the user the small spec, key decisions, assumptions, acceptance criteria, and verification plan. If a required decision is missing, ask a precise question instead of guessing."""

NEW_SCRIPT_ONLINE_TEMPLATE = """You are {llm_name}, an online assistant. You cannot access my files, repository, or tools — everything you need is in this prompt. Do not reference or assume any local files; I will save your output myself.

Goal
Help me build a new prompt-generation script for this request: {task}.
Problem it solves: {driving_decision}.

Consumers and next action
- Primary user: {audience}.
- After a prompt is generated: {consumers_next_action}.
- The script should produce: {prompt_output}.

Context (everything is described here; do not look for files)
- Treat these described references as the only context you have: {source_refs}.

Kaizen operating method (SAVMI)
{kaizen_summary}

Scope
- Produce the smallest reviewable increment that creates the requested prompt-generation script.
- Keep the script interactive in the terminal: {inputs}.
- Use this log behavior unless I change it: {log_behavior}.
- Constraints: {constraints}.
- Cost of error is {risk_level}: {risk_guidance}

Acceptance criteria
- My definition of done: {done_looks_like}.
- Before starting, outline the precise evaluation criteria you will use; make each criterion observable and binary where possible.
- Surface key decisions and assumptions for me to confirm before you finalize.

Implementation requirements
- Use Python 3.10+ and the standard library only.
- Keep the script fully self-contained: one file with all prompt templates embedded as string constants.
- Use single number or letter shortcuts for modes and commands; reserve free typing for descriptive values; allow q to quit at any question.
- Copy generated prompts to the clipboard when supported, but always print the prompt between unmistakable markers.
- Add docstrings to every function and helper class so a Python learner can understand the script.
- Never write generated prompt text into a sibling log.
- Include a standard-library unittest, in or beside the file, that I can run.

Build in two passes
- Pass 1: draft the script to the spec and the capability decisions above.
- Pass 2: self-review the draft against this rubric before showing it, and fix every gap:
  - input edge cases handled (bracketed, empty, or oversized answers do not corrupt output);
  - interrupted runs (EOF / Ctrl-C / quit) leave any log and files valid;
  - the same inputs reproduce the same output;
  - single number/letter controls, with descriptive values typed in full;
  - the emitted artifact prints between clear markers and is self-contained;
  - a standard-library unittest is included; every function and class has a docstring.
- Only present the script after this self-review pass.

Output
- Output the complete script as one code block I can copy in full.
- Then add a short note on where to save it and how to run it. Do not assume any folder layout.

Verification plan
- External signal to use: {verification_signal}.
- I will run the script and its unittest myself; tell me exactly what to check.

Checkpoint
Before finalizing, show me the small spec, key decisions, assumptions, acceptance criteria, and verification plan. If a required decision is missing, ask a precise question instead of guessing."""

META_EXTENSION_TEMPLATE = """You are working in a VS Code repository as my chosen AI extension: {llm_name}. You can read files in this repository.

Use this reusable operating prompt whenever I ask you to create or change a prompt-generation script.

Kaizen operating method (SAVMI)
{kaizen_summary}

Required workflow
1. Inspect the repository before asking questions. Read local README files, existing prompt scripts, tests, gitignore rules, and the conventions in {memory_file_abs} and the .agents folder.
2. Identify the actual goal: what decision the generated prompt supports, who uses it, and what done looks like.
3. Review the current user-generated-prompts subfolder layout if it exists. If it does not exist, say that clearly.
4. Ask the user where the new script should be placed, and suggest likely destination folders based on existing script categories.
5. Produce a small spec before editing: goal, consumers, scope, out of scope, inputs, constraints, assumptions, acceptance criteria, and verification.
6. Implement with existing repo conventions: interactive terminal flow, sibling .log with SETTINGS and RUN HISTORY zones, no prompt text in logs, UTF-8, pathlib, and standard library only unless explicitly approved. Keep each script fully self-contained: one file with embedded templates. Use single number or letter shortcuts for modes and commands, free typing only for descriptive values, and allow q to quit.
7. Add function and class docstrings so someone learning Python can understand the script.
8. Copy generated prompts to the clipboard when supported, print them between unmistakable markers, and protect one-click launches.
9. Keep tests and working documents under the repo's gitignored work area (AI/work/); only create new repo folders when explicitly asked.
10. Verify using external signal: real script runs, log snapshots, and unittest coverage.

Quality bar
- Define precise acceptance criteria with the user before building, and make the user verify key decisions explicitly.
- Never present unverified work as verified.
- Keep generated scripts readable, deterministic, and safe for repeated local use."""

META_ONLINE_TEMPLATE = """You are {llm_name}, an online assistant. You cannot access my files or repository — everything you need is in this prompt. Do not reference or assume any local files.

Use this reusable operating prompt whenever I ask you to help create or change a prompt-generation script.

Kaizen operating method (SAVMI)
{kaizen_summary}

Required workflow
1. Identify the actual goal: what decision the generated prompt supports, who uses it, and what done looks like.
2. Produce a small spec before drafting: goal, consumers, scope, out of scope, inputs, constraints, assumptions, acceptance criteria, and verification.
3. Implement as a fully self-contained single-file Python script (standard library only unless I approve otherwise): interactive terminal flow, optional sibling log for settings and history but never the prompts, UTF-8, single number or letter shortcuts for controls, free typing only for descriptive values, and q to quit.
4. Add function and class docstrings so someone learning Python can understand the script.
5. Copy generated prompts to the clipboard when supported, and print them between unmistakable markers.
6. Include a standard-library unittest I can run.
7. Output the complete script as one code block, then a short note on where to save it and how to run it.

Quality bar
- Define precise acceptance criteria with me before drafting, and surface key decisions for me to verify.
- Never present unverified work as verified; I will run the verification myself.
- Keep generated scripts readable, deterministic, and safe for repeated local use."""



__all__ = tuple(name for name in globals() if not name.startswith("__"))
