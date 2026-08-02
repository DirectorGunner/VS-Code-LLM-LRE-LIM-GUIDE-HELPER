"""Bounded skill package prompt functions."""

from __future__ import annotations

from .basics import (
    abs_repo_path,
    local_path_exists,
    memory_paths,
)
from .run import (
    build_needs_ledger,
    build_workflow_paths,
    claude_adaptation_note,
    ledger_reasons,
    render_sources_block,
)
from skill_package_prompt_base import (
    DEFAULT_RISK,
    DEFAULT_SOURCE_LICENSE,
    KAIZEN_SYSTEM_SUMMARY,
    LICENSE_GUIDANCE,
    LICENSE_MODE_BY_LICENSE,
    RISK_GUIDANCE,
    SOURCE_MAP_SCHEMA,
    TOPICS_SCHEMA,
    category_label,
    resolved_observation_method,
)
from skill_package_prompt_support import (
    CANONICAL_CLAUDE_USAGE_CHECKER,
    CANONICAL_CODEX_USAGE_CHECKER,
)
def build_prompt(settings: OrderedDict[str, str], run: RunEntry, run_number: int) -> str:
    """Render the paste-ready skill-package build-prompt for a run.

    Assembled by concatenating field-interpolated prose sections with the fixed
    JSON-schema constants, so the schemas' braces never collide with formatting.
    The attribution model and several clauses switch on the source license posture
    (digest-and-attribute vs inspiration-only) and on the build intent (new vs update).
    Deterministic: identical answers produce an identical body (timestamps only
    affect the archive/result filenames).
    """
    slug = run.skill_slug
    slug_us = slug.replace('-', '_')
    agents_abs, claude_abs = memory_paths()
    # The single agent that will EXECUTE this prompt, derived from target_agents:
    # Codex-only -> Codex; Claude-only or both -> Claude. The prompt is tailored to it
    # (identity, memory file, native tools, usage-monitoring method).
    executor = "Claude" if run.target_agents in ("Claude", "both") else "Codex"
    if executor == "Codex":
        memory_line = (
            f"- Follow the repo conventions in {agents_abs} (Codex's memory file) and the aligned "
            f"{claude_abs}, plus the .agents folder."
        )
    else:
        memory_line = (
            f"- Follow the repo conventions in {claude_abs} (Claude's memory file) and the aligned "
            f"{agents_abs}, plus the .agents folder."
        )
    native_tools = "Codex's `apply_patch`" if executor == "Codex" else "your native Write/Edit tools"
    # Repo-anchored locations are DECLARED relative and emitted absolute (POSIX) in the prompt.
    skill_dir = abs_repo_path(f".agents/skills/{slug}")
    claude_skill_dir = abs_repo_path(f".claude/skills/{slug}")
    agents_skills_dir = abs_repo_path(".agents/skills")
    claude_skills_dir = abs_repo_path(".claude/skills")
    skill_drafting_dir = abs_repo_path(".agents/skills/skill-drafting")
    claude_skill_drafting_dir = abs_repo_path(".claude/skills/skill-drafting")
    work_dir = abs_repo_path("AI/work")
    fetch_dir = abs_repo_path(f"AI/work/{slug}-docs")
    # Point at the full Kaizen System file for complete context, but only when it exists at the
    # repo root AND it is not already a registered source (avoid duplicate declarations).
    method_file = "Kaizen_System.md"
    method_in_sources = any(method_file in (src.location or "") for src in run.sources)
    if local_path_exists(method_file) and not method_in_sources:
        kaizen_system_ref = (
            "\n- Full system: READ THIS FILE for the complete Kaizen System (the lines above are only a "
            f"summary) — {abs_repo_path(method_file)}"
        )
    else:
        kaizen_system_ref = ""
    prompt_archive_path, result_log_path = build_workflow_paths(settings, run)
    sources_block = render_sources_block(run.sources, fetch_dir)
    risk_guidance = RISK_GUIDANCE.get(run.risk_level, RISK_GUIDANCE[DEFAULT_RISK])
    license_mode = LICENSE_MODE_BY_LICENSE.get(run.source_license, "inspiration")
    license_guidance = LICENSE_GUIDANCE.get(run.source_license, LICENSE_GUIDANCE[DEFAULT_SOURCE_LICENSE])
    verifier_path = abs_repo_path(f"AI/work/verify_{slug_us}.py")
    ledger_path = abs_repo_path(f"AI/work/{slug_us}_build_ledger.md")
    observation_method = resolved_observation_method(run)
    category = category_label(run.skill_category)

    memory_policy_guidance = {
        "assess-then-ask": (
            "Inspect AGENTS.md and CLAUDE.md, decide whether tool, hook, guardrail, or skill-routing "
            "updates are needed, and PROPOSE those edits only. Do not edit memory files unless I explicitly approve."
        ),
        "read-only": (
            "Read AGENTS.md and CLAUDE.md as context only. Do not propose or make memory-file edits unless a blocker appears."
        ),
        "edit-with-explicit-approval": (
            "Assess AGENTS.md and CLAUDE.md and ask for explicit approval before any memory-file edit."
        ),
    }.get(run.memory_file_policy, "")

    if run.subagent_review_policy == "nontrivial":
        subagent_review_block = (
            "\n## Independent subagent review and forward-testing\n"
            "- This is a nontrivial skill build. If your runtime exposes an explicit subagent/worker mechanism, "
            "use independent reviewers before finalizing: one for skill architecture/trigger boundaries and one "
            "for the quality harness/verification risks. Give them raw artifacts, not your intended fix.\n"
            "- Treat subagents as reviewers or testers. They may produce notes, critique, source digests, or "
            "forward-test results, but the orchestrator owns all shipped file writes.\n"
            "- If no subagent mechanism is available, say so and run separated self-review passes for architecture "
            "and quality. Do not imply that independent review happened.\n"
        )
    elif run.subagent_review_policy == "high-risk-only":
        subagent_review_block = (
            "\n## Independent subagent review and forward-testing\n"
            "- Use independent subagent review when the skill is high-risk, source-heavy, public/team-shared, "
            "or overlaps other skills. Otherwise run a separated self-review pass and report why that was enough.\n"
        )
    elif run.subagent_review_policy == "optional":
        subagent_review_block = (
            "\n## Independent review option\n"
            "- Consider subagent review for architecture or quality risks. If you skip it, state the reason and "
            "compensating self-checks.\n"
        )
    else:
        subagent_review_block = ""

    if build_needs_ledger(run):
        ledger_reasons_text = "; ".join(ledger_reasons(run))
        ledger_block = (
            "\n## Resumable ledger (large / multi-batch ingestion — MANDATORY here)\n"
            f"- This build ingests large sources ({ledger_reasons_text}), so it will not fit in one pass. "
            f"Keep a resumable progress ledger at {ledger_path} (under {work_dir}, gitignored, build-time "
            "only — NOT part of the shipped skill package).\n"
            "- Seed it during Pass 1 with one row per planned reference/topic, then UPDATE it as you go. Each "
            "row records: topic, target reference file, which source section(s) / page-range it covers, and a "
            "status of `pending` -> `drafting` -> `drafted` -> `verified`.\n"
            "- Update the ledger immediately after finishing each reference (and after its fidelity check), "
            "before starting the next, so progress is never held only in your context.\n"
            "- On resume (a new session, or after a usage/context limit) re-read the ledger FIRST and continue "
            "from the first row that is not `verified`; never restart completed work or silently skip a row.\n"
            "- Tie this to Usage monitoring below: as you near a limit, finish the current reference, update its "
            "ledger row, checkpoint, and pause at a clean row boundary.\n"
        )
    else:
        ledger_block = ""

    if run.parallelism == "opus":
        worker = "parallel Opus subagents (launch each with model: opus)"
        worker_note = "Opus subagents give the strongest reasoning for faithful digestion."
    elif run.parallelism == "haiku":
        worker = "parallel Haiku subagents (launch each with model: haiku)"
        worker_note = ("Haiku subagents are fast and cheap for bulk fetch+digest; keep hard "
                       "reasoning and reconciliation for yourself.")
    elif run.parallelism == "generic":
        worker = "parallel subagents/workers"
        worker_note = "Use whatever subagent/worker mechanism your runtime provides."
    else:
        worker = ""
    if worker:
        parallelism_block = (
            "\n## Agent parallelism (a registered source is large — partition and parallelize)\n"
            "- A registered source is large; do not ingest it all yourself in one sequential pass. Act as the "
            "ORCHESTRATOR.\n"
            "- First enumerate the source's table of contents / index, then partition it into DISJOINT topic "
            "batches (roughly one per planned reference file); record the partition in the ledger before dispatching.\n"
            f"- Dispatch {worker}, one per disjoint batch. {worker_note} Each subagent: fetches ONLY its assigned "
            f"pages/sections (and relevant in-domain links) deeply, saves its extracted notes under {fetch_dir} (its "
            "own files, no overlap), obeys the Fidelity + Originality + per-file budget rules above, and RETURNS a "
            "digested, ORIGINAL-prose draft plus its preserve-glossary terms and any TODO gaps. Subagents do NOT "
            "write into the shipped skill package.\n"
            "- The ORCHESTRATOR owns ALL writes: review each draft, write/normalize the reference files, maintain "
            "the ledger, assemble SKILL.md / INDEX.md / topics.json, reconcile cross-references, and run the "
            "verifier — this avoids write races and keeps one consistent voice.\n"
            "- Keep batches disjoint; after each wave, update the ledger, run the verifier on what exists, and "
            "check usage before dispatching the next wave.\n"
        )
    else:
        parallelism_block = ""

    if run.build_intent == "update":
        intent_line = (
            f"Build intent: UPDATE the existing skill at {skill_dir}. Read what is "
            "already there first; extend or refresh only what the sources/changes require; PRESERVE "
            "unrelated existing content, structure, and file names; do not regress working material."
        )
    else:
        intent_line = f"Build intent: author a NEW skill package at {skill_dir}."

    if license_mode == "digest":
        attribution_files_line = (
            "- `references/source-map.json` — attribution metadata (schema below): one entry per "
            "reference file mapping it to the source(s) it draws from."
        )
        attribution_self_check = (
            "Attribution: every reference file maps to its source(s) in `references/source-map.json`; "
            "any retained excerpt is justified in that entry's `license_note`."
        )
        no_dump_clause = "No raw dumps unless you justify the excerpt in that file's `license_note`."
        originality_block = ""
        pass1_sourcemap = ", `references/source-map.json`"
    else:
        attribution_files_line = (
            "- Do NOT create `references/source-map.json` and do NOT add `license_note` fields. "
            "Instead add an `## Inspired by` section to SKILL.md (see Originality below)."
        )
        attribution_self_check = (
            "Originality: no reference reproduces source sentences, headings, ordering, tables, or "
            "example wording; SKILL.md has an `## Inspired by` section listing sources as inspiration "
            "only; there is NO source-map.json and NO license_note anywhere in the package."
        )
        no_dump_clause = "Reproduce no source text at all (inspiration-only mode); write original prose."
        pass1_sourcemap = ""
        originality_block = (
            "\n## Originality (inspiration-only mode — write original content informed by the sources)\n"
            "- Treat the registered sources as inspiration, not copy material (see the license posture "
            "stated above).\n"
            "- This is a HOW-TO-WRITE rule, not a stop: still build the full skill — just express it in "
            "your own words and structure instead of copying the source text. Do not refuse, water down, "
            "or add disclaimers; produce complete, useful references.\n"
            "- Write every reference from understanding, in your own words; reproduce no sentences, "
            "section orderings, tables, or example phrasings from the sources.\n"
            "- This is NOT a license to change facts: re-express PROSE freely, but keep NAMES, "
            "COMMANDS, SIGNATURES, MANIFEST KEYS, PERMISSION STRINGS, ENUM/CONSTANT VALUES, "
            "CONFIG KEYS, and NUMBERS exactly as the source has them, and reproduce runnable "
            "code blocks verbatim. Originality applies to prose, never to code (see Fidelity).\n"
            "- Add an `## Inspired by` section near the end of SKILL.md: a one-line statement that the "
            "content is original, then one bullet per source naming it as inspiration only.\n"
        )

    if executor == "Claude":
        usage_block = (
            "\n## Usage monitoring (for a long or batched build)\n"
            "- This can be a multi-batch job; watch your remaining model usage and checkpoint before you "
            "run out, rather than stopping mid-write.\n"
            "- Prefer a bundled read-only checker if present. Run the first existing script after each "
            "batch/pass: "
            f"`{skill_drafting_dir}/scripts/claude_usage_check.py` or "
            f"`{claude_skill_drafting_dir}/scripts/claude_usage_check.py`.\n"
            f"- If neither bundled script exists, write the fallback below to `{work_dir}/claude_usage_check.py` "
            "and run it after each batch/pass. It calls `https://api.anthropic.com/api/oauth/usage` with "
            "`anthropic-beta: oauth-2025-04-20` and prints only known utilization windows such as "
            "`five_hour` and `seven_day`.\n"
            "- SECURITY (mandatory): the credentials file and token are SECRET. Read them ONLY to call "
            "the usage endpoint. NEVER print, echo, log, commit, or write the token or the raw "
            "credentials into any file or the work log; surface only the resulting percentages. Treat "
            "`~/.claude/.credentials.json` as read-only and follow loaded private policy context.\n"
            "```python\n"
            f"{CANONICAL_CLAUDE_USAGE_CHECKER}\n"
            "```\n"
        )
    else:
        usage_block = (
            "\n## Usage monitoring (for a long or batched build)\n"
            "- This can be a multi-batch job; watch your remaining model usage and checkpoint before you "
            "run out, rather than stopping mid-write.\n"
            "- Prefer a bundled read-only checker if present. Run the first existing script after each "
            "batch/pass: "
            f"`{skill_drafting_dir}/scripts/codex_usage_check.py` or "
            f"`{claude_skill_drafting_dir}/scripts/codex_usage_check.py`.\n"
            f"- If neither bundled script exists, write the fallback below to `{work_dir}/codex_usage_check.py` "
            "and run it after each batch/pass. It launches `codex app-server --listen stdio://`, sends "
            "the JSON-RPC method `account/rateLimits/read`, and prints `usedPercent`, "
            "`windowDurationMins`, `resetsAt`, optional `credits`, and plan metadata from the returned "
            "rate-limit buckets. Ref: https://developers.openai.com/codex/app-server\n"
            "- Default behavior is read-only. Use `--login` only when the user explicitly asks to "
            "authenticate; it runs `codex login --device-auth` first, then retries the read. Device-code "
            "login requires ChatGPT Settings -> Codex -> `Enable device code authorization for Codex` "
            "to be enabled. Use `--login-new-window` only when the user needs a separate Windows Command "
            "Prompt for the login ceremony.\n"
            "- The Codex agent sandbox blocks direct egress to `https://chatgpt.com/backend-api/wham/usage` by default, so an in-sandbox agent cannot read Codex usage on its own; ask the "
            "user to run the sibling `codex_usage_bridge.cmd` launcher or "
            "`python codex_usage_check.py --run-bridge --login-if-needed`. The one-click launcher "
            "uses `--login-if-needed`, so a first-time user gets the device-code login before the "
            "bridge starts. The bridge starts `codex app-server --listen ws://127.0.0.1:17342`, "
            "writes `AI/work/codex-usage-bridge.json`, stays visible so the user can minimize it, "
            "and stops when the user presses any key in that window. Normal checker runs auto-detect "
            "that status file and query the user's authenticated local app-server over loopback; "
            "callers can also pass `--app-server-url ws://127.0.0.1:17342` explicitly.\n"
            "- For a shared repo-local login, the user can run the checker with `--repo-local-home "
            "--login`; the agent can then retry with `--repo-local-home`. This persists Codex state "
            "under `AI/work/codex-home-agent`. Before writing local Codex state, the checker creates "
            "or repairs `AI/work/.gitignore` so `AI/work` contents stay untracked by default.\n"
            "- SECURITY (mandatory): never print, echo, log, commit, or write tokens, raw credentials, "
            "or raw app-server responses. Surface only the formatted utilization fields, or use "
            "`--show-response-shape` for a sanitized shape tree while validating response changes.\n"
            "```python\n"
            f"{CANONICAL_CODEX_USAGE_CHECKER}\n"
            "```\n"
        )

    if run.target_agents == "Codex":
        discoverability_line = f"- Confirm the skill is discoverable by Codex under {agents_skills_dir}."
    elif run.target_agents == "Claude":
        discoverability_line = (
            f"- Confirm the skill is discoverable under {agents_skills_dir}; the same copy is surfaced to "
            f"Claude under {claude_skills_dir} via its per-skill junction."
        )
    else:
        discoverability_line = (
            f"- Confirm the skill is discoverable by Codex (under {agents_skills_dir}) and by Claude "
            f"(under {claude_skills_dir}) — the same copy via per-skill junctions."
        )

    header = f"""You are working in this VS Code repository as {executor}. You can read and write files in this repository.

## Goal
Author a high-quality skill package for "{run.skill_name}" at {skill_dir}. The skill must give an agent {run.skill_purpose}. The core of the work is DEEPLY DIGESTED, TASK-ORGANIZED documentation: study the registered sources and rewrite them into concise, LLM-optimized Markdown references organized by the skill's concerns — never raw dumps, never one flat file per source, never padding.

{intent_line}

## Problem this solves
Generic "make me a skill" output is shallow: a thin SKILL.md and un-digested references that waste tokens and under-inform the agent. Worse, a careless rewrite silently RENAMES real identifiers, invents facts, or flips directions — the failure that ruined earlier documentation skills in this repo. This prompt forces research, faithful re-expression, task organization, and verification instead of copy-paste.

## Context and required repo inspection
{memory_line}
- Inspect the existing skills under {agents_skills_dir} first (for example powershell-vsdevshell and cli-design) to match structure and quality, but do not copy any other skill's internal details into this one.
- Use the skill-drafting contract as the quality bar: read {skill_drafting_dir}/SKILL.md and its relevant references ({claude_skill_drafting_dir} is the same file via Claude's per-skill junction).
- For each URL source below, FETCH it and follow its relevant in-domain links deeply, saving the extracted notes under {fetch_dir}/ before you digest. Use only real content (fetched pages or local files) — do not invent facts, flags, names, or numbers.

## Kaizen System operating model
{KAIZEN_SYSTEM_SUMMARY}{kaizen_system_ref}

You (the agent executing this prompt) are {executor}; ship-to target(s): {run.target_agents}.
Cost of error is {run.risk_level}: {risk_guidance}
Source license posture is {run.source_license}: {license_guidance}
Skill category is {run.skill_category} ({category}). If the skill spans categories, state the primary category and why in the spec.
Memory-file policy is {run.memory_file_policy}: {memory_policy_guidance}
Subagent review policy is {run.subagent_review_policy}.

## Staged collaboration gates (mandatory before nontrivial writes)
- Gate 1: show goal, consumers, scope, out of scope, examples, and cost of error.
- Gate 2: show skill category, positive triggers, paraphrased triggers, negative triggers, and overlap boundaries.
- Gate 3: show package anatomy, reference split, scripts/assets, setup/config, and memory-file impact.
- Gate 4: show quality harness, observation artifact, verifier design, and forward-test/subagent plan.
- Gate 5: show final implementation plan, exact files, acceptance criteria, and preservation/rollback rules.
- Ask precise questions whenever a gate has a real decision. Do not ask me to decide details already answered by repo conventions.

## Registered sources (study each; organize the OUTPUT by topic, not by source)
{sources_block}

## Fidelity — re-express prose, preserve facts verbatim (READ TWICE)
- ABSOLUTE RULE: code is never recontextualized. Recontextualization and condensation apply ONLY to explanatory prose. Reproduce VERBATIM, character-for-character, never paraphrased, modernized, reformatted, re-indented, or pluralized: API/class/method/property/function names; function signatures, parameter names, and parameter order; \
manifest keys; permission strings; enum/constant/config-key/schema-key values; CLI commands/subcommands/flags; environment variables; file paths and extensions; version values; numeric values WITH their units; UI labels; keyboard shortcuts; exit codes; formulas; and ENTIRE runnable code blocks (JS/TS/JSON/HTML/shell/Python or similar). Copy code blocks; do not rewrite them. One altered token is a real coding error.
- You MAY freely rewrite sentences and reorganize. You MUST carry these across UNCHANGED — never renamed, "modernized", pluralized, abbreviated, or paraphrased into a near-synonym: proper names; API/class/method/property names; command names, subcommands, and flags; UI/menu/option/mode labels; keyboard shortcuts; file paths and extensions; environment variables; formulas; numeric values WITH their units; enum/constant values; exit codes; version numbers.
- Never invert or alter a direction, comparison, ordering, default, unit, or cause-and-effect relationship.
- Apply the STRICTEST fidelity to `api` and `official-docs` sources (their names, signatures, and numbers are load-bearing); `tutorial`/`note` sources may be summarized more loosely but still must not rename or fabricate.
- If a source lacks something, write a `TODO:` note — never fill the gap with a plausible-sounding invention.

## Pass 0 — build a preserve-glossary first
Before writing any reference, extract from the sources a "preserve list": every identifier, command/flag, signature, parameter name/order, runnable code block, manifest key, permission string, config key, labelled UI element, enum/constant value, schema key, formula, path, version, and number-with-unit that must appear verbatim. Keep it as a working artifact (record it in the work log). \
Author the references, then in Pass 2 confirm each glossary term still appears unchanged. This is your own ground truth against accidental renaming.

## Files to create under {skill_dir}
- `SKILL.md` — YAML front matter with `name` and a trigger-rich `description`; a body with when-to-use triggers, a task-router table, the runtime workflow, and Verification notes. Keep the body focused and short (aim for ≤ ~500 lines). Respect progressive disclosure: the YAML name+description always load, the SKILL.md body loads when the skill triggers, and references load only when the router points to them — so put routing in SKILL.md and depth in references.
- `references/` — the documentation folder, organized BY TOPIC/CONCERN (one file per coherent concern). A reference may synthesize several sources, and one source may feed several references; do NOT mechanically emit one file per source.
- `references/INDEX.md` — a start-here index listing every reference file with a one-line summary.
- `references/topics.json` — topic metadata (schema below).
{attribution_files_line}
- `{verifier_path}` — a small stdlib-only ground-truth verifier that checks structural invariants (every reference is in INDEX.md and has exactly one topics.json entry; cross-links resolve; each reference has its required sections) and greps the Pass-0 preserve-glossary terms against the shipped references; reference it from SKILL.md "Verification notes".
Requested file set from the user (advisory; the set above is mandatory): {run.files_to_generate}.

## SKILL.md description and triggers
- Make the `description` deliberately pushy and trigger-rich so the agent does not under-trigger the skill. Name the task AND concrete trigger phrases, tool/library names, and file types that should fire it EVEN WHEN the user never says the skill's name.
- Frontmatter must be valid YAML for strict skill loaders. Use `name` as kebab-case matching the folder. Keep the rendered `description` at or below 1024 characters unless the target runtime documents a different limit. Use folded scalar YAML (`description: >-`) for multi-clause descriptions, especially descriptions containing colons, quotes, commas, paths, API names, file names, or negative-trigger boundaries. \
Verify the frontmatter parses cleanly before claiming the skill package is loadable; move excess trigger detail into the body or references instead of overloading `description`.
- Example shape (adapt, do not copy): "Use when <doing X> — <subtask a>, <subtask b>, ...; also fires when working with <concrete tool/library/file-type names>, even when the user never says \\"{run.skill_name}\\"."
- Triggers to encode: {run.trigger_conditions}.
- Trigger examples to use in tests: {run.example_tasks}.
- Negative triggers / overlap boundaries to encode: {run.negative_triggers}.
- Add explicit "Do not use when" or equivalent boundary wording when overlap is likely.
- Add a task-router table to SKILL.md mapping each concern to the reference file to read, so the agent loads only what it needs. Shape:
  | If the task is about... | Read |
  | --- | --- |
  | <a concern> | references/<file>.md |
- Expected runtime workflow: {run.user_workflow}.

## Gotchas and quality harness
- Add a `## Gotchas` section to SKILL.md. It must name concrete recurring failure modes and what the agent should do instead: {run.known_gotchas}.
- Before implementation, define a task-specific quality harness that can reject bad output, not just praise good output.
- Good-vs-bad rubric to apply: {run.quality_rubric}.
- Observation artifact while building: {observation_method}. Capture or describe the artifact in the work log and use it to adjust the skill before finalizing.
- Include trigger tests for direct trigger, paraphrased trigger, and negative trigger; include at least one workflow/output test that exercises the skill's main job.

## Documentation depth and digestion rules (per-file budget)
- {run.doc_depth}.
- Chunk each reference under H2/H3 headings; keep one example per concept; remove boilerplate and repetition.
- {no_dump_clause}
- Stay within this per-file budget; if a topic is large, split it across focused files rather than padding one.
{originality_block}
"""

    if license_mode == "digest":
        schema_block = (
            "## JSON schemas — use these shapes verbatim\n"
            + SOURCE_MAP_SCHEMA
            + "\n\n"
            + TOPICS_SCHEMA
            + "\n"
        )
    else:
        schema_block = (
            "## JSON schema — use this shape verbatim (inspiration mode ships NO source-map.json)\n"
            + TOPICS_SCHEMA
            + "\n"
        )

    checks_block = f"""
## Binary self-checks you MUST perform before finishing
1. Structure: every reference file is listed in `references/INDEX.md` and has exactly one `references/topics.json` entry; references are organized by topic (not one flat file per source); SKILL.md has a task-router table and stays within its length budget.
2. {attribution_self_check}
3. Fidelity diff: re-read each reference against its source AND your Pass-0 preserve-glossary; confirm every glossary term (names, commands, signatures, parameter names/order, runnable code blocks, manifest keys, permission strings, enum/constant/config/schema keys, numbers-with-units, formulas, shortcuts, paths, versions) appears UNCHANGED and with the same meaning, and that no direction, comparison, or cause-and-effect was flipped. \
List any altered token and either revert it or justify it in the work log.
4. Each reference stays within the per-file budget above (chunked H2/H3, one example per concept, no padding).
5. No invention: all content derives ONLY from the supplied sources; gaps are marked `TODO`, never filled with guesses. Zero unresolved placeholders remain in any file.
6. Stop and ask before any overwrite or delete: check whether {skill_dir} already exists; if it does, STOP AND ASK for explicit confirmation before you overwrite, modify, or delete any existing file. Never overwrite or delete user files without confirmation.
7. The verifier script (`{verifier_path}`) exists, runs clean, and its checks are described in SKILL.md "Verification notes".
8. Verification requirements from the user are met: {run.verification_requirements}.
9. Skill-drafting gates: the spec includes staged gates, skill category, positive trigger, paraphrased trigger, negative trigger, overlap boundary, and memory-file assessment.
10. Quality harness: the package includes Gotchas, good-vs-bad rubric, observation artifact, trigger tests, negative trigger test, workflow/output test, and a clear bad-output rejection rule.
11. Independent review: subagent review or the explicit unavailable-subagent self-review fallback is reported according to the policy above.

## EXCLUDE / Out of scope
- Out of scope for this skill: {run.out_of_scope}.
- Do not add anything outside the skill's one task; keep the package focused.

## Privacy and secret handling
- {run.privacy_constraints}.
- Memory-file assessment: inspect AGENTS.md and CLAUDE.md for skill routing, tool enablement, hooks, guardrails, and permission rules. Apply the memory-file policy above; unless explicitly approved, propose memory-file changes in the spec or final report instead of editing them.
- This applies to EVERY file you create — references, metadata, examples, and the work log; never paste a real secret/token/credential into an example, and note any redaction.

## Final discoverability self-check
- Confirm the SKILL.md `description` would trigger for the listed conditions even when the user does not name the skill.
{discoverability_line}
- Confirm `references/INDEX.md` and the SKILL.md task-router table give a clear start-here path into the docs.
{claude_adaptation_note(run.target_agents, slug)}
## Tooling discipline (avoid needless approval prompts)
- Create and edit EVERY file through {native_tools} — NOT by shelling out. Do not pipe or redirect into files or use ad-hoc shell utilities (`sed`, `awk`, `tee`, `echo >`, `Set-Content`, `>`/`>>`) to write or mutate files; those trigger repeated permission prompts and are error-prone.
- Prefer your native Read/search tools over shell `cat`/`grep` for inspection. Use the shell only when genuinely required (e.g., running the verifier script), and batch such commands.
- This keeps edits reviewable and avoids interrupting me for approval on every file operation.

## Build in passes
- Pass 0: extract the preserve-glossary from the sources (see Fidelity above).
- Pass 1: organize references by topic, then draft SKILL.md (with the task-router table), every reference file, `references/topics.json`{pass1_sourcemap}, and the verifier script.
- Pass 2: run the binary self-checks above — including the fidelity diff and the verifier script — and fix every gap before presenting. Report pass/fail per check.
- Pass 3 (for a complex or high-stakes skill): run the finished package past a second model (or this repo's Codex plugin) and reconcile any disagreement before presenting.
{subagent_review_block}{parallelism_block}{ledger_block}{usage_block}
## Prompt/result logging for this run
- Save the exact prompt you received to {prompt_archive_path}.
- After completing the work, write a Markdown work log to {result_log_path} (include the preserve-glossary and the fidelity-diff results).
- When naming repo locations use absolute paths; for links INSIDE the skill package (e.g. references/INDEX.md) use relative links so the shipped skill stays portable.

## Acceptance criteria
- The skill package is complete, concise, discoverable, task-organized, and faithful: every fact traces to a supplied source and every preserved name/number/command is verbatim.
- Before writing files, outline the precise evaluation criteria you will use; make each observable and binary.
- Make me verify key decisions explicitly to ensure nothing is missed.

## Checkpoint
Before non-trivial writes, show me the spec, key decisions, assumptions, acceptance criteria, and verification plan. If a required decision is missing, ask a precise question instead of guessing."""

    return header + schema_block + checks_block

__all__ = tuple(name for name in globals() if not name.startswith("__"))
