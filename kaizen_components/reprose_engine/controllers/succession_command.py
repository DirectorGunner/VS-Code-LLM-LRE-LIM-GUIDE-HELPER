"""Validate command paths and run the managed Reprose succession supervisor.

--campaigns-root names the campaigns folder of the selected project's data root, the only folder the
supervisor creates campaigns in: generation/reprose/campaigns in $KAIZEN when Kaizen works on itself,
else in $DEVROOT/PROJECTS/Kaizen_<project folder name>. Any spelling that resolves to that folder is accepted.
Any other folder stops with campaigns-root-mismatch, naming the expected folder, before the other
paths are checked.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from kaizen_components.paths import shown_error
from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from . import cooperative_loop, succession


CAMPAIGNS_ROOT_HELP = (
    "the campaigns folder of the selected project's data root, the only folder the supervisor creates campaigns in: "
    "generation/reprose/campaigns in $KAIZEN when Kaizen works on itself, else in "
    "$DEVROOT/PROJECTS/Kaizen_<project folder name>. "
    "Any spelling that resolves to that folder is accepted: relative to the working directory or absolute, with "
    "either separator, in any letter case the file system ignores, with a trailing separator, or through a link. "
    "Any other folder stops before selection with stop reason campaigns-root-mismatch, which names the expected folder."
)


def _validated_paths(
    staged_root: Path,
    campaigns_root: Path,
    first_campaign: Path,
    supervisor_lock: Path,
) -> tuple[Path, Path, Path, Path]:
    """Resolve command paths and refuse ambiguous or escaped campaign ownership."""

    try:
        staged = Path(staged_root).resolve(strict=True)
        campaigns = Path(campaigns_root).resolve(strict=True)
        first = Path(first_campaign).resolve(strict=True)
        lock = Path(supervisor_lock).resolve(strict=False)
    except (OSError, TypeError, ValueError) as exc:
        raise succession.SuccessionStop("command-path-invalid", {"error": shown_error(exc)}) from exc
    if not staged.is_dir() or not campaigns.is_dir() or not first.is_dir():
        raise succession.SuccessionStop(
            "command-path-invalid",
            {"error": word('runtime.reprose_engine.controllers.answer.staged_root_campaigns_first')},
        )
    if not (first / succession.CAMPAIGN_FILE).is_file() or first.parent != campaigns:
        raise succession.SuccessionStop(
            "command-path-invalid",
            {"error": word('runtime.reprose_engine.controllers.answer.first_campaign_direct_root')},
        )
    try:
        lock.relative_to(campaigns)
    except ValueError as exc:
        raise succession.SuccessionStop(
            "command-path-invalid", {"error": word('runtime.reprose_engine.controllers.answer.supervisor_lock_beneath_campaigns')}
        ) from exc
    if lock == campaigns or not lock.parent.is_dir() or lock.is_dir():
        raise succession.SuccessionStop(
            "command-path-invalid", {"error": word('runtime.reprose_engine.controllers.answer.supervisor_lock_name_file')}
        )
    return staged, campaigns, first, lock


def _parser() -> argparse.ArgumentParser:
    defaults = succession.JoinSettings()
    parser = argparse.ArgumentParser(
        prog="reprose-succession",
        description=word('runtime.reprose_engine.controllers.answer.join_staged_reprose_campaigns'),
    )
    parser.add_argument("--agent", required=True, choices=sorted(cooperative_loop.RUNNER_FILES))
    parser.add_argument("--workers", type=int, default=defaults.workers)
    parser.add_argument("--runner-model", default=defaults.runner_model)
    parser.add_argument("--runner-effort", default=defaults.runner_effort)
    parser.add_argument("--call-timeout", type=float, default=defaults.call_timeout)
    parser.add_argument("--task-timeout", type=float, default=defaults.task_timeout)
    parser.add_argument("--max-repairs", type=int, default=None)
    parser.add_argument("--failure-limit", type=int, default=None)
    parser.add_argument(
        "--dry-run", action="store_true", help="inspect without creating or joining"
    )
    helps = {"campaigns-root": CAMPAIGNS_ROOT_HELP}
    for option in ("staged-root", "campaigns-root", "first-campaign", "supervisor-lock"):
        parser.add_argument(f"--{option}", type=Path, required=True, help=helps.get(option))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse, validate, and run one managed succession command."""

    args = _parser().parse_args(argv)

    def emit(record: dict[str, Any]) -> None:
        sys.stdout.write(json_text(record, sort_keys=True, default=str) + "\n")
        sys.stdout.flush()

    try:
        campaigns_root = succession.require_campaigns_folder(args.campaigns_root)
        staged, campaigns, first, lock = _validated_paths(
            args.staged_root, campaigns_root, args.first_campaign, args.supervisor_lock
        )
    except succession.SuccessionStop as stop:
        emit({"event": "succession-end", "stop_reason": stop.reason, **stop.detail})
        return 2
    result = succession.supervise_campaigns(
        staged_root=staged,
        campaigns_root=campaigns,
        first_campaign=first,
        supervisor_lock=lock,
        harness=args.agent,
        settings=succession.JoinSettings(
            workers=args.workers,
            runner_model=args.runner_model,
            runner_effort=args.runner_effort,
            call_timeout=args.call_timeout,
            task_timeout=args.task_timeout,
            max_repairs=args.max_repairs,
            failure_limit=args.failure_limit,
        ),
        dry_run=args.dry_run,
        emit=emit,
    )
    if result["stop_reason"] in {"complete", "dry-run"}:
        return 0
    return 130 if result["stop_reason"] == "interrupted" else 2


if __name__ == "__main__":
    raise SystemExit(main())
