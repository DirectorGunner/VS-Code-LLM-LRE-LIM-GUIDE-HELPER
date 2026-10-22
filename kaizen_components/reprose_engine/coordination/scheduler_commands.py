"""Parse the scheduler run command: one controller whose workers work a campaign shard through the campaign database.

The controller is a direct one: it joins its own row in the campaign database for the run, under the worker budget,
and ends the row with the run's stop reason when the run ends.
"""

from __future__ import annotations

import argparse
from kaizen_components.paths import shown_error
from kaizen_components.json_text import json_text
import sys
from pathlib import Path
from .runner_protocol import RunnerProtocolError
from ..campaign import configuration
from ..monitor.campaign_controller import ReproseController
from ..monitor.launcher_text import text
from ..monitor.controller_bounds import ControllerError
from ..database.connection import DatabaseError
from .. import campaign_root
from .scheduler_settings import SchedulerError


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reprose-scheduler", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=text("scheduler_examples"),
    )
    parser.add_argument("--campaign-root", type=Path, default=None, help=text("campaign_root"))
    parser.add_argument("--runner", type=Path, required=True, help=text("runner"))
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--max-files", type=int, default=None, help=text("max_files"))
    parser.add_argument("--task-timeout", type=float, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        controller = ReproseController(
            args.campaign_root or campaign_root.campaign_root(),
            runner_command=[str(args.runner)],
            workers=args.workers,
            task_timeout=args.task_timeout,
        )
        try:
            controller.start_one(max_files=args.max_files)
            state = controller.wait()
            result = state.get("last_result")
            if not isinstance(result, dict) or "claimed" not in result or "completed" not in result:
                raise ControllerError(f"scheduler returned no complete result: {result}")
        finally:
            controller.close()
        sys.stdout.write(json_text(result, indent=2, sort_keys=True) + "\n")
        return 0 if result["completed"] == result["claimed"] else 1
    except (
        campaign_root.CampaignRootError,
        SchedulerError,
        ControllerError,
        DatabaseError,
        RunnerProtocolError,
        configuration.PipelineError,
        OSError,
        ValueError,
    ) as exc:
        sys.stderr.write(f"reprose-scheduler: {shown_error(exc)}\n")
        return 3

if __name__ == "__main__":
    raise SystemExit(main())
