from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from . import TOOL_VERSION
from . import db
from .denials import KaizenDenied, remedy_example, usage_denial
from .hashing import file_sha256, utc_text_hash, validate_text_fields
from .output import emit, emit_error
from .paths import EXPORT_ROOT, REPO_ROOT, read_text_file, repo_relative
from .text_search import like_pattern
from .plan_records import add_plan, read_plan, revise_plan
from .policy_records import add_policy, inspect_policy, list_policies, query_policies, session_context
from .proof_artifacts import (
    add_anti_pattern,
    add_artifact,
    add_eval_case,
    add_eval_run,
    add_verification,
    hash_file,
    inspect_artifact,
    inspect_quality,
    list_artifacts,
    query_anti_patterns,
    query_verifications,
    verify_artifact_hash,
)
from .reports import make_report, session_digest
from .task_records import (
    add_ledger_event,
    add_lifecycle_record,
    inspect_record,
    learned_context,
    list_records,
    promote_gotcha_to_learning,
    promote_learning_to_learned,
    query_records,
    update_lifecycle_record,
)
from .task_records import _text_arg
from . import migration_learning


ALIASES = {
    "K0": ["K0", "op-find"],
    "K1": ["K1", "db-check", "check-init"],
    "K2": ["K2", "schema-status"],
    "K3": ["K3", "db-backup"],
    "K4": ["K4", "db-restore"],
    "K6": ["K6", "db-manifest"],
    "K7": ["K7", "purge-test"],
    "W1": ["W1", "task-start"],
    "W2": ["W2", "task-update"],
    "W3": ["W3", "plan-create"],
    "W4": ["W4", "plan-revise"],
    "W5": ["W5", "subagent-packet-create"],
    "W6": ["W6", "subagent-packet-ingest"],
    "W7": ["W7", "diagnostic-packet-create"],
    "W8": ["W8", "diagnostic-result-ingest"],
    "W9": ["W9", "plan-read"],
    "G1": ["G1", "gotcha-add"],
    "G2": ["G2", "gotcha-list"],
    "G3": ["G3", "gotcha-query"],
    "G4": ["G4", "gotcha-inspect"],
    "G5": ["G5", "gotcha-update"],
    "L1": ["L1", "learning-add"],
    "L2": ["L2", "promote-gotcha-learning"],
    "L3": ["L3", "promote-learning-learned"],
    "L4": ["L4", "learning-list"],
    "L5": ["L5", "learning-query"],
    "L6": ["L6", "learning-inspect"],
    "L7": ["L7", "learned-list"],
    "L8": ["L8", "learned-query"],
    "L9": ["L9", "learned-inspect"],
    "L10": ["L10", "learned-context"],
    "Q1": ["Q1", "proof-add"],
    "Q2": ["Q2", "verification-add"],
    "Q3": ["Q3", "eval-case-add"],
    "Q4": ["Q4", "eval-run-add"],
    "Q5": ["Q5", "anti-pattern-add"],
    "Q6": ["Q6", "anti-pattern-query"],
    "Q7": ["Q7", "quality-inspect"],
    "Q8": ["Q8", "output-validate"],
    "Q9": ["Q9", "verify-query"],
    "Q10": ["Q10", "contract-lint"],
    "Q11": ["Q11", "code-audit"],
    "Q12": ["Q12", "code-vectors"],
    "M1": ["M1", "migration-scan"],
    "M2": ["M2", "migration-dry-run"],
    "M3": ["M3", "migration-apply"],
    "M4": ["M4", "migration-verify"],
    "M5": ["M5", "migration-report"],
    "R0": ["R0", "session-digest"],
    "R1": ["R1", "task-report"],
    "R2": ["R2", "ledger-report"],
    "R3": ["R3", "learning-report"],
    "R4": ["R4", "proof-report"],
    "R5": ["R5", "eval-report"],
    "R6": ["R6", "source-report"],
    "R7": ["R7", "anti-pattern-report"],
    "R8": ["R8", "weekly-report"],
    "R9": ["R9", "monthly-report"],
    "R10": ["R10", "yearly-report"],
    "R11": ["R11", "topic-report"],
    "S1": ["S1", "source-add"],
    "S2": ["S2", "source-query"],
    "S3": ["S3", "source-inspect"],
    "S4": ["S4", "source-export"],
    "I1": ["I1", "irl-create"],
    "I2": ["I2", "irl-prediction-add"],
    "I3": ["I3", "irl-correction-add"],
    "I4": ["I4", "irl-outcome-add"],
    "I5": ["I5", "irl-report"],
    "A1": ["A1", "artifact-add"],
    "A2": ["A2", "artifact-hash"],
    "A3": ["A3", "artifact-inspect"],
    "A4": ["A4", "artifact-list"],
    "A5": ["A5", "artifact-verify"],
    "X1": ["X1", "policy-add"],
    "X2": ["X2", "policy-list"],
    "X3": ["X3", "policy-query"],
    "X4": ["X4", "policy-inspect"],
    "X5": ["X5", "policy-session-context"],
    "T1": ["T1", "trace-add"],
    "T2": ["T2", "score-add"],
    "T3": ["T3", "trace-report"],
    "T4": ["T4", "score-query"],
    "T5": ["T5", "agent-run-start"],
    "T6": ["T6", "agent-event-add"],
    "T7": ["T7", "agent-run-inspect"],
    "T8": ["T8", "agent-run-finalize"],
    "E1": ["E1", "evidence-ingest-file"],
    "E3": ["E3", "evidence-chunk"],
    "E4": ["E4", "evidence-query"],
    "E5": ["E5", "evidence-inspect"],
    "O1": ["O1", "lab-assemble"],
    "O2": ["O2", "lab-propose"],
    "O3": ["O3", "lab-report"],
    "O4": ["O4", "lab-evaluate"],
    "O5": ["O5", "lab-dedup"],
    "Y1": ["Y1", "comfy-run"],
    "Y2": ["Y2", "comfy-inspect"],
    "Y3": ["Y3", "comfy-list"],
    "Y4": ["Y4", "comfy-replay"],
    "Y5": ["Y5", "comfy-doctor"],
    "Y6": ["Y6", "comfy-runtime"],
    "Y7": ["Y7", "comfy-mcp"],
    "Y8": ["Y8", "comfy-generate"],
    "Y9": ["Y9", "comfy-ab-run"],
    "B1": ["B1", "model-doctor"],
    "B2": ["B2", "model-run"],
    "B3": ["B3", "reembed"],
    "B4": ["B4", "model-judge"],
    "B5": ["B5", "pii-scan"],
    "B6": ["B6", "model-monitor"],
    "B7": ["B7", "embed-index"],
    "B8": ["B8", "backend-registry"],
    "C1": ["C1", "session-start"],
    "C2": ["C2", "instruction-add"],
    "C3": ["C3", "goal-upsert"],
    "C4": ["C4", "approval-upsert"],
    "C5": ["C5", "session-timeline"],
    "C6": ["C6", "mode-profile"],
    "C7": ["C7", "session-list"],
    "C8": ["C8", "session-model-io"],
    "C9": ["C9", "capability-snapshot"],
    "C10": ["C10", "session-events-read"],
    "C11": ["C11", "model-catalog"],
    "D1": ["D1", "node-register"],
    "D2": ["D2", "node-heartbeat"],
    "D4": ["D4", "coordinator-claim"],
    "D5": ["D5", "lease-request"],
    "D7": ["D7", "remote-dispatch"],
    "D8": ["D8", "fleet-digest"],
    "D9": ["D9", "reconcile"],
    "D10": ["D10", "hub-exchange"],
    "SK1": ["SK1", "skill-inventory"],
    "SK2": ["SK2", "skill-validate"],
    "SK3": ["SK3", "skill-links"],
    "SK4": ["SK4", "skill-index"],
    "SK5": ["SK5", "skill-policy"],
    "SK6": ["SK6", "skill-context-sync"],
    "SK7": ["SK7", "skill-context-query"],
    "SK8": ["SK8", "skill-context-status"],
}

def _build_alias_map() -> dict[str, str]:
    """Build the case-insensitive alias map and fail closed on collisions."""
    mapping: dict[str, str] = {}
    for code, aliases in ALIASES.items():
        for alias in aliases:
            key = alias.lower()
            if key in mapping:
                raise RuntimeError(f"operation alias {alias!r} is assigned to both {mapping[key]} and {code}")
            mapping[key] = code
    return mapping


ALIAS_TO_CODE = _build_alias_map()

RENAMED_OPERATIONS = {
    "code-line-audit": ("Q11", "code-audit"),
}

# One-line purpose per op (kept byte-identical to the README command-index Purpose column —
# a parity test enforces it) plus sparse intent keywords for K0 lookup where user phrasing
# diverges from the purpose text. args.py is the single source of truth; the README follows.
REGISTRY: dict[str, tuple[str, tuple[str, ...]]] = {
    "K0": ("Find the right operation from intent", ("lookup", "discover")),
    "K1": ("Check or initialize the DB", ("init", "setup", "database", "start")),
    "K2": ("Show schema status", ("version", "migration")),
    "K3": ("Back up DB files", ("backup",)),
    "K4": ("Plan or apply a verified database restore", ("recover", "rollback", "backup")),
    "K6": ("Export a DB manifest", ("counts", "tables")),
    "K7": ("Delete is_test-marked records", ("purge", "test", "cleanup", "teardown")),
    "W1": ("Create a task record", ("begin", "new", "start", "work")),
    "W2": ("Add a ledger/status update", ("status", "progress", "decision", "done", "note")),
    "W3": ("Create a plan record", ("plan",)),
    "W4": ("Revise a plan record", ("replan", "revision")),
    "W5": ("Create a subagent packet", ("handoff", "delegate")),
    "W6": ("Ingest a subagent packet", ("result",)),
    "W7": ("Create a diagnostic packet", ("debug",)),
    "W8": ("Ingest a diagnostic result", ()),
    "W9": ("List plan records or read one with its revision chain", ("baseline", "inspect")),
    "G1": ("Add a GOTCHA record", ("pitfall", "failure", "footgun", "mistake", "bug", "problem")),
    "G2": ("List GOTCHA records", ()),
    "G3": ("Query GOTCHA records", ("search",)),
    "G4": ("Inspect a GOTCHA record", ()),
    "G5": ("Update a GOTCHA record", ("resolve", "status", "close")),
    "L1": ("Add a LEARNING record", ()),
    "L2": ("Promote GOTCHA to LEARNING", ("validate", "promote")),
    "L3": ("Promote LEARNING to LEARNED", ("implemented", "promote")),
    "L4": ("List LEARNING records", ()),
    "L5": ("Query LEARNING records", ()),
    "L6": ("Inspect a LEARNING record", ()),
    "L7": ("List LEARNED records", ()),
    "L8": ("Query LEARNED records", ()),
    "L9": ("Inspect a LEARNED record", ()),
    "L10": ("Export LEARNED lessons + source chain", ("lessons", "learned", "history", "chain", "lineage")),
    "Q1": ("Record proof metadata", ("proof", "evidence")),
    "Q2": ("Add a verification result", ("passed", "failed", "verify", "check", "conclusion")),
    "Q3": ("Add an eval case", ()),
    "Q4": ("Record an eval run", ()),
    "Q5": ("Add an anti-pattern record", ()),
    "Q6": ("Query anti-pattern records", ()),
    "Q7": ("Inspect proof, eval, or quality record", ()),
    "Q8": ("Validate a payload against its schema", ("schema", "json")),
    "Q9": ("Query verification conclusions", ("blockers", "failed", "checks")),
    "Q10": ("Lint a contract for filler density", ("terse", "filler", "density", "wordy", "signal", "restatement")),
    "Q11": ("Audit authored-code architecture compliance", ("code", "lines", "comments", "docstrings", "filenames", "paths", "compliance")),
    "Q12": ("Manage code vectors and semantic search", ("code", "vectors", "capacity", "reranking", "semantic", "search")),
    "M1": ("Scan learning surfaces", ()),
    "M2": ("Preview migration actions", ("dry-run",)),
    "M3": ("Apply migration actions", ()),
    "M4": ("Verify migrated surfaces", ()),
    "M5": ("Report migration state", ()),
    "R0": ("Compact session-start digest (read)", ("session", "context", "compaction", "resume", "digest")),
    "R1": ("Generate a task report", ()),
    "R2": ("Generate a ledger report", ("timeline",)),
    "R3": ("Generate a learning report", ()),
    "R4": ("Generate a proof report", ()),
    "R5": ("Generate an eval report", ()),
    "R6": ("Generate a source report", ()),
    "R7": ("Generate an anti-pattern report", ()),
    "R8": ("Generate a weekly report", ()),
    "R9": ("Generate a monthly report", ()),
    "R10": ("Generate a yearly report", ()),
    "R11": ("Generate a topic report", ("topic", "search")),
    "S1": ("Add a source lock", ("source", "provenance", "citation")),
    "S2": ("Query source locks", ()),
    "S3": ("Inspect a source lock", ()),
    "S4": ("Export source locks", ()),
    "I1": ("Create an IRL Review record", ("prediction", "forecast")),
    "I2": ("Add an IRL Review prediction", ("prediction",)),
    "I3": ("Add a user correction", ("correction",)),
    "I4": ("Add an observed outcome", ("outcome", "calibration")),
    "I5": ("Generate an IRL Review report", ()),
    "A1": ("Add an artifact reference", ("file", "output")),
    "A2": ("Hash a file", ("sha256",)),
    "A3": ("Inspect an artifact", ()),
    "A4": ("List or query artifacts", ()),
    "A5": ("Verify an artifact hash", ("integrity",)),
    "X1": ("Add private policy context", ("rule", "policy", "private", "guardrail")),
    "X2": ("List private policy records", ()),
    "X3": ("Query private policy records", ()),
    "X4": ("Inspect a private policy record", ()),
    "X5": ("Load session policy context", ("session", "context", "rules", "compaction")),
    "E1": ("Ingest a file into the evidence plane", ("ingest", "document", "spec", "pdf", "manual")),
    "E3": ("Chunk an evidence document", ("split",)),
    "E4": ("Search evidence chunks", ("retrieve", "semantic", "find")),
    "E5": ("Inspect a document, block, or chunk", ()),
    "T1": ("Record a trace event", ("telemetry",)),
    "T2": ("Record an eval score", ("score",)),
    "T3": ("Generate a trace report", ()),
    "T4": ("Query eval scores with aggregates", ("trends", "mean")),
    "T5": ("Open an authoritative agent run", ("orchestration", "run", "envelope", "subagent")),
    "T6": ("Append an authoritative run event", ("orchestration", "event", "approval", "child", "lifecycle")),
    "T7": ("Inspect one agent run's reduced state", ("orchestration", "children", "approvals", "leak", "inspect")),
    "T8": ("Finalize an agent run, gate live work", ("orchestration", "complete", "terminal", "finalize")),
    "O1": ("Assemble an improvement-lab case set", ("lab", "trainset")),
    "O2": ("Record an improvement proposal", ("candidate", "variant")),
    "O3": ("Rank and report improvement proposals", ("leaderboard",)),
    "O4": ("Evaluate proposals with the judge", ("judge", "evaluate", "score")),
    "O5": ("Cluster near-duplicate records", ("dedup", "duplicate", "cluster")),
    "Y1": ("Run + record a ComfyUI workflow", ("image", "generate", "diffusion")),
    "Y2": ("Inspect one generative run", ()),
    "Y3": ("List recent generative runs", ()),
    "Y4": ("Re-submit a prior run's workflow", ("replay",)),
    "Y5": ("Probe the configured ComfyUI endpoint", ("doctor",)),
    "Y6": ("Manage the local ComfyUI runtime", ("runtime", "start", "stop", "provision", "doctor")),
    "Y7": ("Probe or bake off local MCP servers", ("mcp", "bakeoff", "server")),
    "Y8": ("Generate via the api or mcp route", ("generate", "image", "route", "mcp")),
    "Y9": ("Run an api-vs-mcp A/B parity pair", ("ab", "parity", "compare")),
    "B1": ("Probe configured model backends", ("doctor", "ollama")),
    "B2": ("Advisory text via the LLM backend", ("llm", "model")),
    "B3": ("Backfill evidence-chunk embeddings", ("reembed", "vectors")),
    "B4": ("Advisory LLM-as-judge score", ("judge", "grade", "verdict", "eval")),
    "B5": ("Advisory PII scan (augments regex)", ("pii", "redact", "secret", "ner")),
    "B6": ("Monitor live model backends", ("monitor", "watch", "gpu", "vram", "running", "status")),
    "B7": ("Manage per-model embedding indexes", ("index", "activate", "prune", "rollback", "embedding", "migrate")),
    "B8": ("Manage remote model endpoints", ("backend", "endpoint", "registry", "failover", "remote", "probe")),
    "C1": ("Create or resume an agent session", ("orchestration", "session", "resume", "controller", "mode")),
    "C2": ("Add a session user instruction", ("orchestration", "instruction", "prompt", "session")),
    "C3": ("Create or update a session goal", ("orchestration", "goal", "objective", "session")),
    "C4": ("Create or update an approval request", ("orchestration", "approval", "decision", "session")),
    "C5": ("Read a session's joined timeline", ("orchestration", "timeline", "session", "instructions", "goals", "approvals")),
    "C6": ("Manage owner mode profiles", ("mode", "profile", "permission", "designated", "roots", "plan")),
    "C7": ("Read the session list with zero processes", ("orchestration", "session", "list", "history", "browse", "rating")),
    "C8": ("Read session model-I/O with zero processes", ("orchestration", "session", "model-io", "history", "chunk", "payload")),
    "C9": ("Read the persisted capability snapshot with zero processes", ("orchestration", "capability", "snapshot", "providers", "engines", "catalog", "hydrate")),
    "C10": ("Read durable session events with zero processes", ("orchestration", "session", "events", "history", "replay", "cursor")),
    "C11": ("Check or repair the persisted local-model catalog without a daemon or model runtime", ("model", "catalog", "location", "ollama", "gguf", "safetensors", "transformers", "relink", "delete")),
    "D1": ("Register this node in the fleet", ("fleet", "node", "register")),
    "D2": ("Record a fleet node heartbeat", ("fleet", "heartbeat", "liveness")),
    "D4": ("Claim, transfer, or release the coordinator role", ("fleet", "coordinator", "epoch", "transfer")),
    "D5": ("Request, grant, renew, release, or hand off a lease", ("fleet", "lease", "scope", "handoff", "shadow")),
    "D7": ("Dispatch a run to a fleet node", ("fleet", "dispatch", "remote", "attach", "apply", "patch")),
    "D8": ("Generate the fleet digest", ("fleet", "digest", "nodes", "coordinator")),
    "D9": ("Reconcile after isolation or node loss", ("fleet", "reconcile", "offline", "iso", "orphan", "sweep")),
    "D10": ("Exchange events and submissions with the main hub", ("fleet", "hub", "push", "pull", "submit", "manifest", "star")),
    "SK1": ("Inventory installed skill packages and host surfaces", ("skills", "discover", "packages", "hosts")),
    "SK2": ("Validate skill packages, hashes, links, and indexes", ("skills", "check", "integrity")),
    "SK3": ("Inspect, plan, or reconcile skill links", ("skills", "junctions", "symlinks")),
    "SK4": ("Inspect, plan, or rebuild skill indexes", ("skills", "catalog")),
    "SK5": ("Inspect, plan, apply, or restore host skill policy", ("skills", "visibility", "invocation")),
    "SK6": ("Plan or apply validated skill-context synchronization", ("skills", "context", "sync", "turso")),
    "SK7": ("Query validated skill context for task intent", ("skills", "context", "load", "route", "retrieve")),
    "SK8": ("Inspect skill-context freshness and validation state", ("skills", "context", "status", "stale")),
}

# Ready-to-adapt examples for the ops agents reach for most; everything else gets a generic form.
_K0_EXAMPLES = {
    "K1": 'python kaizen.py K1 --json',
    "K4": 'python kaizen.py K4 --action plan --backup-dir BACKUP_DIR_FROM_K3 --json  (then rerun with --action apply --confirm-plan PLAN_SHA256)',
    "W1": 'python kaizen.py W1 --title "Task" --summary "One sentence." --body "Plan details." --json',
    "W2": 'python kaizen.py W2 --id TASK_ID --status done --summary "One sentence." --json',
    "G1": 'python kaizen.py G1 --title "Pitfall" --summary "One sentence." --body "Evidence-driven note." --json',
    "L2": 'python kaizen.py L2 --id GOTCHA_ID --json',
    "L10": 'python kaizen.py L10 --limit 5 --json',
    "Q2": 'python kaizen.py Q2 --task-id TASK_ID --conclusion VERIFIED_ACCEPTABLE --summary "One sentence." --json',
    "Q9": 'python kaizen.py Q9 --conclusion VERIFICATION_FAILED --json',
    "Q11": "python kaizen.py Q11 --action audit --json",
    "Q12": "python kaizen.py Q12 --action status --json",
    "R0": 'python kaizen.py R0 --json',
    "T4": 'python kaizen.py T4 --trace-id TRACE_EVENT_ID --json',
    "T5": 'python kaizen.py T5 --task-id TASK_ID --summary "Run." --payload-json "{\\"agent_type\\":\\"claude\\",\\"surface\\":\\"cli\\"}" --json',
    "T6": 'python kaizen.py T6 --agent-run-id AGENT_RUN_ID --payload-json "{\\"event_kind\\":\\"subagent\\",\\"marker\\":\\"open\\",\\"correlation_id\\":\\"c1\\",\\"summary\\":\\"child\\"}" --json',
    "T7": 'python kaizen.py T7 --agent-run-id AGENT_RUN_ID --json',
    "T8": 'python kaizen.py T8 --agent-run-id AGENT_RUN_ID --conclusion success --summary "Done." --json',
    "X1": 'python kaizen.py X1 --title "Rule" --summary "One sentence." --body "The rule." --priority high --json',
    "X5": 'python kaizen.py X5 --json',
    "E1": 'python kaizen.py E1 --path docs/spec.md --summary "Ingest the spec." --json',
    "D1": 'python kaizen.py D1 --payload-json "{\\"role\\":\\"worker\\"}" --summary "This node." --json  (needs KAIZEN_DIST_MODE=observe|active)',
    "D2": 'python kaizen.py D2 --json  (needs KAIZEN_DIST_MODE=observe|active)',
    "D4": 'python kaizen.py D4 --action claim --summary "Claim coordinator." --json  (needs KAIZEN_DIST_MODE=observe|active)',
    "D5": 'python kaizen.py D5 --action request --scope PROJECT_ID/kz/task/node --summary "Request lease." --json  (needs KAIZEN_DIST_MODE=observe|active)',
    "D7": 'python kaizen.py D7 --action request --scope PROJECT_ID/kz/task/node --payload-json "{\\"target_node\\":\\"nNODE\\",\\"task\\":\\"refactor\\"}" --summary "Dispatch." --json  (needs a granted lease + KAIZEN_DIST_MODE=observe|active)',
    "D8": 'python kaizen.py D8 --json  (needs KAIZEN_DIST_MODE=observe|active)',
    "D9": 'python kaizen.py D9 --action reconcile --summary "Reconcile after reconnect." --json  (needs KAIZEN_DIST_MODE=observe|active)',
    "D10": 'python kaizen.py D10 --action submit --hub-url http://main:8377 --name "composer fixes" --paths "extension/src/a.ts,extension/src/b.ts" --summary "Send composer fixes to main." --json  (needs KAIZEN_DIST_MODE=observe|active)',
    "B8": 'python kaizen.py B8 --action add --payload-json "{\\"base_url\\":\\"https://gb10.tail1234.ts.net/v1\\",\\"lanes\\":[\\"text\\"],\\"model\\":\\"qwen2.5\\"}" --json',
    "SK6": "python kaizen.py SK6 --json",
    "SK7": 'python kaizen.py SK7 --query "review this installer" --host codex --json',
    "SK8": "python kaizen.py SK8 --json",
}


def _code_sort_key(code: str) -> tuple[str, int]:
    match = re.match(r"([A-Z]+)(\d+)", code)
    return (match.group(1), int(match.group(2))) if match else (code, 0)


def op_lookup(args: argparse.Namespace) -> dict[str, Any]:
    """K0: map intent text to operation codes. Pure lookup -- no DB, works before K1."""
    limit = int(getattr(args, "limit", None) or 5)

    def entry(code: str) -> dict[str, Any]:
        purpose, _keywords = REGISTRY[code]
        return {
            "code": code,
            "alias": ALIASES[code][-1],
            "purpose": purpose,
            "example": _K0_EXAMPLES.get(code, f"python kaizen.py {code} --json"),
        }

    query = getattr(args, "query", None)
    if not query:
        records = [entry(code) for code in sorted(ALIASES, key=_code_sort_key)]
        return {"status": "OK", "count": len(records), "records": records}
    # Normalize trivial plurals so "records"/"checks" match "record"/"check".
    raw_tokens = re.findall(r"[a-z0-9]+", query.lower())
    tokens = [t[:-1] if len(t) > 3 and t.endswith("s") else t for t in raw_tokens]
    scored: list[tuple[int, str]] = []
    for code, aliases in ALIASES.items():
        purpose, keywords = REGISTRY[code]
        haystack = " ".join([*aliases, purpose, *keywords]).lower()
        words = set(re.findall(r"[a-z0-9]+", haystack))
        words |= {w[:-1] for w in words if len(w) > 3 and w.endswith("s")}
        score = sum(2 if token in words else (1 if token in haystack else 0) for token in tokens)
        if score:
            scored.append((score, code))
    scored.sort(key=lambda item: (-item[0], _code_sort_key(item[1])))
    records = [{**entry(code), "score": score} for score, code in scored[:limit]]
    result: dict[str, Any] = {"status": "OK", "query": query, "count": len(records), "records": records}
    if not records:
        result["required_action"] = "no match; run K0 with no --query for the full operation index"
    return result


HELP_EPILOG = """
Examples:
  python kaizen.py K0 --query "record a pitfall" --json
  python kaizen.py K1 --json
  python kaizen.py W1 --title "Task" --summary "One sentence." --body "Plan details."
  python kaizen.py G1 --title "Pitfall" --summary "One sentence." --body "Evidence-driven note."
  python kaizen.py X5 --json
  python kaizen.py R0 --json
  python kaizen.py R2 --limit 20
  python kaizen.py Q11 --action audit --json
  python kaizen.py Q12 --action status --json

Command families:
  K* DB/core | W* work/tasks/plans/packets | G* GOTCHA | L* LEARNING/LEARNED
  Q* quality/evals/verification/proof | M* migration | R* reports | S* sources
  I* IRL Review | A* artifacts | X* private context/policy | T* traces/scores/agent runs | E* evidence ingestion | O* improvement lab
  Y* generative runs (ComfyUI) | B* model/embedding backends | C* sessions | D* fleet | SK* skills/context

Use the code form or named alias. For example, K1 and db-check are identical.
"""


class _KaizenArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:  # noqa: D102 -- argparse hook
        # The classic Windows PowerShell 5.1 failure: quotes inside an inline JSON arg
        # are stripped before argv, so the JSON shatters into "unrecognized arguments"
        # fragments containing { or \. Hint the quoting-proof path before exiting.
        if "unrecognized arguments" in message and any(ch in message for ch in "{\\"):
            print(
                "hint: inline JSON quotes were likely stripped by the shell (Windows PowerShell 5.1 "
                "does this); use the matching *-file flag (e.g. --payload-json-file) or "
                'backslash-escape the quotes: --payload-json "{\\"k\\":\\"v\\"}"',
                file=sys.stderr,
            )
        super().error(message)



__all__ = tuple(name for name in globals() if not name.startswith("__"))
