"""Parse the progress monitor command and choose headless, single-run, or window mode."""

from __future__ import annotations

import argparse
import math
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any
from typing import Mapping
from kaizen_components.paths import shown_error
from kaizen_components.json_text import json_text
from .. import campaign_root
from .. import settings
from ..campaign import configuration
from .campaign_controller import ReproseController, provider_for_command
from .controller_bounds import ControllerError
from .group_progress import GroupController
from .monitor_view import _run_gui
from .progress_reader import ProgressReader
from .launcher_text import text


MONITOR_REFUSAL = "no runner is configured; monitor-only mode watches without acting"
MAX_QT_TIMER_MS = 2_147_483_647
# Controller statuses a finished run never ends in.
UNFINISHED_STATUSES = frozenset({"unvalidated", "idle", "starting", "running", "draining", "stopping"})


def _smoke(reader: ProgressReader) -> int:
    snapshot = reader.read()
    sys.stdout.write(json_text(asdict(snapshot), indent=2, sort_keys=True) + "\n")
    return 3 if snapshot.errors else 0


def _completed_every_claim(state: Mapping[str, Any]) -> bool:
    """Whether the run's result shows every claim it made completed."""

    result = state.get("last_result")
    if not isinstance(result, Mapping):
        return False
    claimed, completed = result.get("claimed"), result.get("completed")
    return type(claimed) is int and type(completed) is int and claimed == completed


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reprose-monitor", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=text("monitor_examples"),
    )
    parser.add_argument("--campaign-root", type=Path, default=None, help=text("campaign_root"))
    parser.add_argument("--runner", type=Path, default=None, help=text("runner"))
    parser.add_argument("--recent-limit", type=int, help="override configuration.toml history_limit")
    parser.add_argument("--refresh-ms", type=int, help="override configuration.toml refresh_ms")
    parser.add_argument("--task-timeout", type=float, help="override configuration.toml task_timeout_seconds")
    parser.add_argument("--workers", type=int, help="override configured controller capacity; --run-one uses one")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--run-one", action="store_true", help=text("run_one"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        _resolve_options(args)
    except settings.SettingsError as exc:
        sys.stderr.write(f"reprose-monitor: {shown_error(exc)}\n")
        return 2
    if (
        not 100 <= args.refresh_ms <= MAX_QT_TIMER_MS
        or not 1 <= args.recent_limit <= 1000
        or not math.isfinite(args.task_timeout)
        or args.task_timeout < 1
    ):
        sys.stderr.write("reprose-monitor: invalid refresh, history, or timeout value\n")
        return 2
    if args.run_one and args.workers != 1:
        sys.stderr.write("reprose-monitor: --run-one requires --workers 1\n")
        return 2
    runner_command = [str(args.runner)] if args.runner is not None else None

    def build(root: Path) -> tuple[ProgressReader, ReproseController | GroupController]:
        """Return the reader and the surface one campaign root is watched or driven through.

        Without a runner nothing here may write, so the control surface is the read-only group
        view of this one root: it reads every controller's row in the campaign database and
        refuses every action, instead of standing up an idle controller whose blank state would
        hide the controllers actually working the campaign. Each controller built here gets its
        own direct ID, so controllers this monitor opens for different campaigns never share a row.
        """

        reader = ProgressReader(root, recent_limit=args.recent_limit)
        if runner_command is None:
            return reader, GroupController((root,), refusal=MONITOR_REFUSAL)
        configuration.load_campaign(root)
        snapshot = reader.read()
        if snapshot.errors:
            raise ControllerError("campaign read failed: " + "; ".join(snapshot.errors))
        return reader, ReproseController(
            root,
            runner_command=runner_command,
            task_timeout=args.task_timeout,
            workers=args.workers,
        )

    try:
        if args.smoke or args.run_one:
            # Both operate ON a campaign, so each needs one named before it can start.
            root = args.campaign_root or campaign_root.campaign_root()
            if args.smoke:
                return _smoke(ProgressReader(root, recent_limit=args.recent_limit))
            _reader, controller = build(root)
            try:
                if not isinstance(controller, ReproseController):
                    raise ControllerError(MONITOR_REFUSAL)
                # One worker claims one file: a scheduler run limited to one claim.
                controller.start_one(max_files=1)
                state = controller.wait(args.task_timeout + 30.0)
                if state.get("status") in UNFINISHED_STATUSES:
                    raise ControllerError(
                        "--run-one ended without a terminal controller state"
                    )
            finally:
                controller.close()
            sys.stdout.write(json_text(state, indent=2, sort_keys=True) + "\n")
            return 0 if _completed_every_claim(state) else 1
        # The window is a viewer: it opens with or without a campaign, and carries its own
        # action for choosing one.
        root = args.campaign_root or campaign_root.declared_root()
        reader, controller = build(root) if root is not None else (None, None)
        return _run_gui(reader, controller, args.refresh_ms, build, recent_limit=args.recent_limit)
    except (
        campaign_root.CampaignRootError,
        configuration.PipelineError,
        ControllerError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
    ) as exc:
        sys.stderr.write(f"reprose-monitor: {shown_error(exc)}\n")
        return 3

def _resolve_options(args: argparse.Namespace) -> None:
    """Apply explicit overrides above one canonical configuration read."""

    engine = settings.load_settings()
    if args.recent_limit is None:
        args.recent_limit = engine.history_limit
    if args.refresh_ms is None:
        args.refresh_ms = engine.refresh_ms
    args.task_timeout = settings.resolve_task_timeout(args.task_timeout, engine=engine)
    command = [str(args.runner)] if args.runner is not None else None
    provider = provider_for_command(command) if not args.smoke else None
    selected_workers = 1 if args.run_one and args.workers is None else args.workers
    args.workers = settings.resolve_workers(provider, selected_workers, engine=engine)


if __name__ == "__main__":
    raise SystemExit(main())
