"""Bounded args implementation functions."""

from __future__ import annotations

from ..args_support import (
    HELP_EPILOG,
    _KaizenArgumentParser,
    argparse,
)
def build_parser() -> argparse.ArgumentParser:
    parser = _KaizenArgumentParser(
        prog="kaizen.py",
        description="Agent Kaizen data-plane CLI.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument("operation", nargs="?", help="operation code or named alias, such as K1 or db-check")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--version", action="store_true", help="show tool version")
    parser.add_argument(
        "--integrity",
        action="store_true",
        help="K1: also scan cross-table id references for orphaned rows (read-only)",
    )
    parser.add_argument(
        "--restamp-manifest",
        action="store_true",
        dest="restamp_manifest",
        help="K1: reconcile the stored DDL manifest hash to the current engine (only when schema_ok)",
    )
    parser.add_argument(
        "--migrate-schema",
        action="store_true",
        dest="migrate_schema",
        help="K1: apply a pending forward schema migration; without it a behind database is refused",
    )
    parser.add_argument(
        "--backup-dir",
        dest="backup_dir",
        help="K4: backup directory to restore from, named relative to AI/db/backups (K3 reports it)",
    )
    parser.add_argument("--id", help="record id")
    parser.add_argument("--task-id", help="task id")
    parser.add_argument("--trace-id", help="trace id grouping related events")
    parser.add_argument("--agent-run-id", dest="agent_run_id", help="agent run id (T6/T7/T8)")
    parser.add_argument("--agent-type", dest="agent_type", help="T5: agent_type (codex|claude|other)")
    parser.add_argument("--surface", help="T5: surface (vscode-extension|cli|app-server|cloud|manual)")
    parser.add_argument("--session-id", dest="session_id", help="agent session id (C2/C3/C4/C5)")
    parser.add_argument("--client-request-id", dest="client_request_id", help="C7: exact durable chat submission receipt id")
    parser.add_argument("--controller", help="C1: session controller (observed|kaizen)")
    parser.add_argument("--mode", help="C1: session mode (see orchestration.modes SESSION_MODES)")
    parser.add_argument("--auth-mode", dest="auth_mode", help="C1: billing lane (none|subscription|api-key)")
    parser.add_argument("--engine", help="C1: engine label for the session")
    parser.add_argument("--permission-mode", dest="permission_mode", help="C1: UI permission ceiling (plan|ask|agent|full)")
    parser.add_argument("--requested-model", dest="requested_model", help="C1: owner-selected model")
    parser.add_argument("--requested-reasoning-effort", dest="requested_reasoning_effort", help="C1: owner-selected reasoning effort")
    parser.add_argument("--profile-hash", dest="profile_hash", help="C1: immutable conversation profile hash")
    parser.add_argument("--name", help="C6: mode-profile name (e.g. plan); D10: user-chosen few-word submission name")
    parser.add_argument("--hub-url", dest="hub_url", help="D10: the current main's control_http base URL (http://host:port)")
    parser.add_argument("--paths", help="D10 submit: comma-separated repo-relative file paths to send")
    parser.add_argument("--deletes", help="D10 submit: comma-separated repo-relative paths main should delete")
    parser.add_argument("--submission-id", dest="submission_id", help="D10 apply: staged submission directory name")
    # C8 session/model-io read cursors (C8 reuses the existing --agent-run-id / --limit flags).
    parser.add_argument("--after-id", dest="after_id", help="C8: session/model-io metadata cursor (occurrence id)")
    parser.add_argument("--model-io-id", dest="model_io_id", help="C8: one occurrence id to read a payload chunk")
    parser.add_argument("--index", type=int, help="C8: canonical 192 KiB payload chunk index (with --model-io-id)")
    parser.add_argument("--workspace-root", dest="workspace_root", help="C9/C11/Q11/Q12: workspace root to read, reconcile, audit, or search")
    parser.add_argument("--dev-root", dest="dev_root", help="Q11/Q12: portable DEVROOT path anchor (default: DEVROOT environment, then workspace parent)")
    parser.add_argument("--architecture", help="Q11: ARC authority (default: <workspace>/docs/ARCHITECTURE_main.html)")
    parser.add_argument("--target-id", dest="target_id", help="C11: local provider target id (ollama|llama_cpp|transformers)")
    parser.add_argument("--model-id", dest="model_id", help="C11: exact persisted model id")
    parser.add_argument("--since", type=int, help="C10: durable event sequence cursor")
    parser.add_argument("--chunker", help="chunking strategy: recursive (default) or semantic (needs an embedding backend)")
    parser.add_argument("--contract", help="improvement-lab task contract / signature name")
    parser.add_argument("--metric", help="improvement-lab metric name")
    parser.add_argument("--baseline-score", type=float, dest="baseline_score", help="baseline metric score")
    parser.add_argument("--candidate-score", type=float, dest="candidate_score", help="candidate metric score")
    parser.add_argument("--endpoint", help="backend HTTP endpoint URL (e.g. ComfyUI; default http://127.0.0.1:8188)")
    parser.add_argument("--timeout", type=float, help="max seconds to wait on a backend run")
    parser.add_argument("--probe-timeout", type=float, help="max seconds for a backend reachability probe")
    parser.add_argument("--template", help="generative-run output template / subdir name")
    parser.add_argument("--dry-run", action="store_true", dest="dry_run", help="validate + record without calling the backend")
    parser.add_argument("--prompt", help="prompt text (B2 model-run; Y8/Y9 replaces the {{PROMPT}} placeholder)")
    path_options = parser.add_mutually_exclusive_group()
    path_options.add_argument("--workflow-file", dest="path", help="ComfyUI prompt JSON path (Y1/Y8/Y9; alias of --path)")
    path_options.add_argument("--path", help="file or fixture path")
    parser.add_argument(
        "--max-files",
        type=int,
        dest="max_files",
        help="Q12 vector-update: bound the run to the first N eligible in-scope files, in path order",
    )
    parser.add_argument(
        "--action",
        help=(
            "operation subaction (K4: plan|apply; SK3-SK5: status|plan|apply; SK5 also restore; SK6: plan|apply; "
            "Y6: status|provision|start|stop|doctor; Y7: doctor|bakeoff|run; C11: check|relink|delete; "
            "D10: push|pull|submit|status|apply; "
            "Q11: audit|status|findings|help; "
            "Q12: status|profile-inspect|vector-update|profile-promote|reranker-activate|search|"
            "maintenance|help)"
        ),
    )
    parser.add_argument("--route", choices=["api", "mcp"], help="Y8: generation route (default api)")
    parser.add_argument("--candidate", help="Y7: MCP candidate slug")
    parser.add_argument("--seed", type=int, help="Y8/Y9: override every seed/noise_seed input in the workflow")
    parser.add_argument("--validate", action="store_true", help="Y1/Y8: validate the workflow against live /object_info before submit")
    parser.add_argument("--test", action="store_true", help="mark the written record is_test=1 (removable via K7 purge-test)")
    parser.add_argument("--watch", action="store_true", help="B6: live-refresh the monitor until interrupted (TTY only)")
    parser.add_argument("--interval", type=float, help="B6: --watch refresh seconds (default 2.0, min 0.5)")
    parser.add_argument("--probe", action="store_true", help="B6: also load + probe each backend for its real device (loads weights)")
    parser.add_argument("--hold", type=int, default=0, metavar="SEC", help="B6 --probe: keep the loaded backends resident for SEC seconds (sustained, observable load)")
    parser.add_argument("--model", help="B3/B7: target embedding model id (default: the active model, else the configured backend's)")
    parser.add_argument("--model-revision", dest="model_revision", help="Q12: exact selected embedding-model revision")
    parser.add_argument("--embedding-model-path", dest="embedding_model_path", help="Q12: exact DEVROOT-managed embedding snapshot path")
    parser.add_argument("--reranker-revision", dest="reranker_revision", help="Q12: exact selected reranker-model revision; defaults to the pinned profile")
    parser.add_argument("--reranker-model-path", dest="reranker_model_path", help="Q12: exact DEVROOT-managed reranker snapshot path")
    parser.add_argument("--confirm-projection", dest="confirm_projection", help="Q12: exact owner-approved capacity projection SHA-256")
    parser.add_argument("--lease-token", dest="lease_token", help="Q12: exact durable build lease token returned by the current build")
    parser.add_argument("--confirm-promotion", dest="confirm_promotion", help="Q12: exact validated profile-pair promotion SHA-256")
    parser.add_argument("--batch-size", dest="batch_size", type=int, help="Q12: bounded embedding batch size (1-64; default 16)")
    parser.add_argument("--candidate-limit", dest="candidate_limit", type=int, help="Q12: semantic candidates passed to reranking (result limit through 256)")
    parser.add_argument("--search-mode", dest="search_mode", choices=("semantic", "reranked"), help="Q12: semantic or quality-first reranked search")
    parser.add_argument("--search-scope", dest="search_scope", choices=("file", "line", "both"), help="Q12: separate file, line, or both result sections")
    parser.add_argument("--directory", help="Q12: DEVROOT- or workspace-relative directory search filter")
    parser.add_argument("--extension", help="Q12: file-extension search filter")
    parser.add_argument("--line-kind", dest="line_kind", choices=("code", "comment", "mixed"), help="Q12: line classification search filter")
    parser.add_argument("--activate", action="store_true", help="B3/B7: make --model the active retrieval index (requires it to fully index the corpus)")
    parser.add_argument("--list", action="store_true", dest="list", help="B7: list per-model embedding indexes (the default action)")
    parser.add_argument("--prune", action="store_true", help="B7: delete a model's embedding index (never the active one)")
    parser.add_argument("--previous", action="store_true", help="B7 --prune: drop the previous (most-recent non-active) model index")
    parser.add_argument("--all-but-active", action="store_true", dest="all_but_active", help="B7 --prune: drop every non-active model index")
    parser.add_argument("--keep-all", action="store_true", dest="keep_all", help="B3/B7 --activate: skip retention pruning (keep every model index)")
    parser.add_argument("--semantic", action="store_true", help="E4: vector search via the configured embedding backend")
    parser.add_argument("--hybrid", action="store_true", help="E4: fuse lexical + vector results with Reciprocal Rank Fusion")
    parser.add_argument("--rerank", action="store_true", help="E4: re-score top candidates with the configured cross-encoder reranker")
    parser.add_argument("--proof-id", help="proof or verification id")
    parser.add_argument("--eval-case-id", help="eval case id")
    parser.add_argument("--review-id", help="IRL review id")
    parser.add_argument("--title", help="record title")
    parser.add_argument("--summary", help="required 1-2 sentence summary")
    parser.add_argument("--summary-file", help="read summary from file when inline input is unsafe")
    parser.add_argument("--body", help="record body")
    parser.add_argument("--body-file", help="read body from file when inline input is unsafe")
    parser.add_argument("--scope", help="record scope")
    parser.add_argument("--status", help="record status (W3/W4: draft|active|blocked|completed|canceled)")
    parser.add_argument("--writer-role", help="writer role label")
    parser.add_argument("--trigger", help="policy trigger label")
    parser.add_argument("--priority", help="policy priority label")
    parser.add_argument("--query", help="query text")
    parser.add_argument("--limit", type=int, help="maximum records")
    parser.add_argument("--offset", type=int, help="Q11 findings: zero-based result offset")
    parser.add_argument("--finding-type", dest="finding_type", help="Q11 findings: exact stable finding type")
    parser.add_argument("--audit-target", action="append", help="Q11: additional workspace-relative file or directory target; repeatable")
    parser.add_argument("--exclude", action="append", help="Q11: additional workspace-relative directory exclusion; repeatable")
    parser.add_argument("--relocate", action="append", help="Q11: explicit OLD=NEW file or directory identity mapping; repeatable")
    parser.add_argument("--store-root", dest="store_root", help="SK*: external skills-store root")
    parser.add_argument(
        "--host",
        action="append",
        choices=("codex", "claude", "both"),
        help="SK*: host surface (SK7 requires exactly one of codex|claude; other SK* default both)",
    )
    parser.add_argument("--skill", action="append", help="SK*: skill name; repeatable (required for SK3 plan/apply)")
    parser.add_argument("--confirm-plan", dest="confirm_plan", help="K4/SK3-SK6: SHA-256 of the recomputed plan to apply")
    parser.add_argument(
        "--accept-missing-rescue",
        action="store_true",
        dest="accept_missing_rescue",
        help="K4 --action apply: replace the live control database even though no rollback copy of it could be taken",
    )
    parser.add_argument(
        "--desired",
        choices=("on", "name-only", "user-invocable-only", "off", "default"),
        help="SK5: desired policy for every --skill",
    )
    parser.add_argument("--policy", action="append", help="SK5: desired SKILL=STATE mapping; repeatable")
    parser.add_argument("--threshold", type=float, help="O5: cosine similarity threshold for near-duplicate clustering")
    parser.add_argument(
        "--allow-external",
        action="store_true",
        dest="allow_external",
        help="A2/E1: permit a path outside the repo (stored as a sanitized external: origin, never an absolute path)",
    )
    parser.add_argument("--kind", help="artifact or inspect kind")
    parser.add_argument("--category", help="eval category")
    parser.add_argument("--conclusion", help="verification conclusion")
    parser.add_argument("--severity", help="severity label")
    parser.add_argument("--scope-label", help="verification scope label")
    parser.add_argument("--actionability", help="actionability label")
    parser.add_argument("--evidence", help="JSON evidence locations")
    parser.add_argument("--evidence-file", help="read evidence JSON from file when inline quoting is unsafe")
    parser.add_argument("--findings", help="JSON findings")
    parser.add_argument("--findings-file", help="read findings JSON from file when inline quoting is unsafe")
    parser.add_argument("--remedies", help="JSON remedies")
    parser.add_argument("--remedies-file", help="read remedies JSON from file when inline quoting is unsafe")
    parser.add_argument("--artifact-ids", help="JSON artifact id list")
    parser.add_argument("--artifact-ids-file", help="read artifact id JSON from file when inline quoting is unsafe")
    parser.add_argument("--expected-json", help="expected eval JSON")
    parser.add_argument("--expected-json-file", help="read expected eval JSON from file when inline quoting is unsafe")
    parser.add_argument("--root", action="append", help="migration root; repeatable")
    parser.add_argument("--source-id", help="source lock id")
    parser.add_argument("--authority-tier", help="source authority tier")
    parser.add_argument("--url-or-repository", help="source URL or repository")
    parser.add_argument("--version-or-commit", help="source version or commit")
    parser.add_argument("--retrieved-at", help="source retrieval timestamp")
    parser.add_argument("--content-hash", help="source content hash")
    parser.add_argument("--license", help="source license")
    parser.add_argument("--supersedes", help="superseded source id")
    parser.add_argument("--decision", help="IRL Review decision")
    parser.add_argument("--payload-json", help="structured payload JSON")
    parser.add_argument("--payload-json-file", help="read structured payload JSON from file when inline quoting is unsafe")
    parser.add_argument("--symptom", help="anti-pattern symptom")
    parser.add_argument("--maintainability-harm", help="anti-pattern maintainability harm")
    parser.add_argument("--trigger-evidence", help="anti-pattern trigger evidence")
    parser.add_argument("--preferred-correction", help="anti-pattern preferred correction")
    parser.add_argument("--valid-exceptions", help="anti-pattern valid exceptions")
    parser.add_argument("--verification", help="anti-pattern verification")
    return parser


