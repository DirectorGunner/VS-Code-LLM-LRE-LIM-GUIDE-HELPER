"""Parse the direct prepare, verify, integrate, reprocess, purge, status and conformance commands and project their
output.

Status, integration, reprocessing, purge and conformance read and write the campaign database; prepare, verify and
scan read the campaign files. ``conformance`` starts the campaign's conformance, shows its status, approves its
reviewed candidate for a target root with the owner's words, or deploys it (``conformance.service``).
"""

from __future__ import annotations

from kaizen_components.paths import shown_error
from .campaign_language import HelpRequested, build_parser, check_conformance
from .message_display import render_error
from kaizen_components.denials import KaizenDenied

import argparse
import sys
from pathlib import Path
from typing import Any
from typing import Mapping
from typing import Sequence
from .. import authoring
from .. import campaign_init
from .. import campaign_layout
from .. import campaign_root
from ..monitor.controller_bounds import ControllerError
from ..conformance.contracts import Failure
from ..database import campaigns as campaign_rows
from ..database.connection import DatabaseError
from . import preflight
from . import reprocessing
from .configuration import (
    EXIT_ERROR,
    EXIT_INCOMPLETE,
    PipelineError,
    SCHEMA_VERSION,
    load_campaign,
    load_campaign_for_replay,
)
from .configuration_files import _canonical_bytes
from .completion_catalog import status_campaign
from .submission import integrate_submission, prepare_packet, verify_submission


def _stdout_projection(command: str, result: Mapping[str, Any]) -> Mapping[str, Any]:
    if command == "prepare":
        return {
            "schema_version": result["schema_version"],
            "kind": result["kind"],
            "rel": result["rel"],
            "source_sha256": result["source_sha256"],
            "span_count": len(result["spans"]),
            "report_path": result["report_path"],
        }
    if command == "verify":
        verification = result["verification"]
        return {
            "schema_version": result["schema_version"],
            "kind": result["kind"],
            "state": result["state"],
            "verdict": verification["verdict"],
            "blocking_codes": verification["blocking_codes"],
            "report_path": result["report_path"],
        }
    if command == "integrate":
        return {
            key: result[key]
            for key in (
                "schema_version",
                "kind",
                "state",
                "rel",
                "rendered_sha256",
                "working_path",
                "task_id",
            )
        }
    return result


def _parser() -> argparse.ArgumentParser:
    return build_parser()


def _conformance(campaign_id: str, args: argparse.Namespace) -> Mapping[str, Any]:
    """One conformance operation of one campaign through the conformance service."""

    from ..conformance import service

    if args.operation == "start":
        return service.start(campaign_id)
    if args.operation == "status":
        return service.status(campaign_id)
    if args.operation == "approve":
        return service.approve(campaign_id, Path(args.target), words=args.words)
    return service.deploy(campaign_id, every=args.all)


def main(argv: Sequence[str] | None = None) -> int:
    """Run one campaign command, then print on stderr each language text that fell back while it answered. Its stdout
    is a canonical JSON contract, so the warnings never join it."""
    from kaizen_components.output import print_warnings

    code = _main(argv)
    print_warnings()
    return code


def _main(argv: Sequence[str] | None) -> int:
    try:
        parser = _parser()
        args = parser.parse_args(argv)
        check_conformance(parser, args)
    except HelpRequested as requested:
        sys.stdout.write(requested.parser.format_help())
        return 0
    except KaizenDenied as denied:
        from kaizen_components.output import emit_error

        payload = denied.payload()
        if payload.get("diagnostic"):
            payload["message"] = "\n".join((payload["message"], payload["diagnostic"], payload["usage"]))
        return emit_error({**payload, "exit_code": denied.exit_code}, as_json=False)
    if args.command == "contract":
        sys.stdout.write(
            _canonical_bytes(authoring.authoring_payload(), newline=True).decode("utf-8")
        )
        return 0
    try:
        if args.command == "repin":
            result = campaign_init.repin(
                Path(args.campaign) if args.campaign else campaign_root.configuration_path()
            )
        elif args.command == "purge":
            config = campaign_layout.config_for(args.campaign or campaign_root.configuration_path())
            result = {"schema_version": SCHEMA_VERSION, "kind": "reprose-campaign-purge",
                      **campaign_rows.purge(campaign_layout.campaign_id(config.parent))}
        elif args.command == "conformance":
            config = campaign_layout.config_for(args.campaign or campaign_root.configuration_path())
            result = {"schema_version": SCHEMA_VERSION, "kind": "reprose-campaign-conformance",
                      "operation": args.operation,
                      **_conformance(campaign_layout.campaign_id(config.parent), args)}
        elif args.command == "reprocess":
            campaign = load_campaign_for_replay(args.campaign or campaign_root.configuration_path())
            result = reprocessing.reprocess(
                campaign, args.rel, completion_sha256=args.completion_sha256, apply=args.apply
            )
        else:
            campaign = load_campaign(args.campaign or campaign_root.configuration_path())
            if args.command == "prepare":
                result = prepare_packet(campaign, args.rel)
            elif args.command == "verify":
                result = verify_submission(campaign, args.rel, Path(args.patches))
            elif args.command == "integrate":
                result = integrate_submission(
                    campaign,
                    args.rel,
                    Path(args.patches),
                    Path(args.review) if args.review else None,
                )
            elif args.command == "scan":
                result = preflight.scan_manifest(campaign, limit=args.limit)
            else:
                result = status_campaign(campaign)
    except (
        PipelineError,
        DatabaseError,
        Failure,
        ControllerError,
        authoring.ParameterError,
        campaign_init.InitError,
        campaign_root.CampaignRootError,
        campaign_layout.CampaignLayoutError,
        OSError,
    ) as exc:
        result = {
            "schema_version": SCHEMA_VERSION,
            "kind": "reprose-lean-error",
            "error": shown_error(exc),
        }
        sys.stdout.write(_canonical_bytes(result, newline=True).decode("utf-8"))
        sys.stderr.write(f"reprose: {render_error(exc)}\n")
        return EXIT_ERROR

    output = _stdout_projection(args.command, result)
    sys.stdout.write(_canonical_bytes(output, newline=True).decode("utf-8"))
    if args.command == "verify" and result["state"] == "deterministic-reject":
        return EXIT_INCOMPLETE
    if args.command == "conformance" and args.operation == "deploy" and result["error"] is not None:
        # A file system error stopped the deployment, and its file's task waits for the next run.
        return EXIT_INCOMPLETE
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
