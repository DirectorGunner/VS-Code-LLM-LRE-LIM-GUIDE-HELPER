"""Resolve, preview, and launch Reprose controllers with explicit provider selection."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, overload

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word, flag as display_flag
from kaizen_components.message_display import capture
from kaizen_components.paths import shown_path
from kaizen_components.payload_display import capture_field

from kaizen_components.reprose_engine import campaign_layout, settings
from kaizen_components.reprose_engine.provider_executable import resolve_claude
from kaizen_components.reprose_engine.campaign import configuration
from kaizen_components.reprose_engine.controllers import cooperative_loop, cooperative_loop_steps, harness_identity, launcher, launcher_rollback
from kaizen_components.reprose_engine.database import campaigns as campaign_rows
from kaizen_components.reprose_engine.database.connection import DatabaseError
from kaizen_components.manage.engine_service import _engine_campaign, _engine_deny, _engine_named


@overload
def _positive_count(leaf, options: dict, flag: str, *, default: int) -> int: ...
@overload
def _positive_count(leaf, options: dict, flag: str, *, default: None = None) -> int | None: ...
def _positive_count(leaf, options: dict, flag: str, *, default: int | None = None) -> int | None:
    raw = options.get(flag)
    if raw is None:
        return default
    try:
        value = int(str(raw))
    except ValueError:
        value = 0
    if value < 1:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_" + flag[2:].upper(), word('engine.launch.count_invalid', flag=display_flag(flag), raw=raw),
            word('engine.launch.count_action', flag=display_flag(flag)),
        )
    return value


def _provider(leaf, options: dict) -> tuple[str, dict[str, Any]]:
    explicit = options.get("--provider")
    if explicit is not None and explicit not in ("codex", "claude"):
        raise _engine_deny(
            leaf, "DENIED_ENGINE_PROVIDER", word('engine.launch.provider_invalid', explicit=explicit),
            word('engine.launch.provider_action', flag_provider=display_flag('--provider')),
        )
    try:
        identity = harness_identity.detect()
    except harness_identity.HarnessUnknown as exc:
        if explicit is None:
            raise _engine_deny(
                leaf, "DENIED_HARNESS_UNKNOWN", word('engine.launch.harness_unknown'),
                word('engine.launch.harness_action', flag_provider=display_flag('--provider')), probes=exc.probes,
            ) from exc
        return str(explicit), {"invoking_harness": None, "evidence": "explicit --provider", "provider_source": "explicit"}
    return str(explicit or identity.harness), {
        "invoking_harness": identity.harness, "evidence": identity.evidence,
        "provider_source": "explicit" if explicit is not None else "detected",
    }


def _check_terminal(leaf, record: dict[str, Any]) -> None:
    """Keep complete runs, requested drains and clean file limits successful; preserve failure evidence in denials."""
    reason = record.get("stop_reason")
    if (reason in ("complete", "stop-requested")
            or (reason == "file-limit" and record.get("files_failed", 0) == 0)):
        return
    if reason == "lane-budget":
        holders = record.get("holders") or []
        named = ", ".join(f"{row['owner']} x{row['workers']}" for row in holders)
        free = record.get("available") or 0
        rejoin = (word('engine.launch.fewer_workers', free=free, flag_workers=display_flag('--workers')) if free >= 1
                  else word('engine.launch.wait_for_lanes'))
        raise _engine_deny(
            leaf, "DENIED_ENGINE_LANE_BUDGET",
            word('engine.launch.lane_budget', requested=record.get('requested'), free=free, budget=record.get('budget'), holders=named or word('engine.common.none')),
            (capture_field(record, "required_action") if record.get("required_action") else
                str(word('engine.launch.budget_action', rejoin=rejoin))),
            budget=record.get("budget"), available=free, holders=holders, result=record,
        )
    try:
        campaign = str(campaign_layout.config_for(str(record["campaign"]))) if record.get("campaign") else "<campaign.json>"
    except campaign_layout.CampaignLayoutError:
        campaign = str(record["campaign"])
    commands = word('engine.launch.campaign_command', campaign=campaign, flag_campaign=word('campaign.flag.campaign'))
    remedies = {
        "set-aside": word('engine.terminal.set_aside', commands=commands,
                          command_reprocess=word('campaign.command.reprocess'), flag_rel=word('campaign.flag.rel'),
                          flag_apply=word('campaign.flag.apply')),
        "unregistered": word('engine.terminal.unregistered', flag_list_campaigns=display_flag('--list_campaigns')),
        "tool-hash-drift": word('engine.terminal.tool_hash_drift'),
        "blocked": word('engine.terminal.blocked'),
        "interrupted": word('engine.terminal.interrupted', flag_campaign=display_flag('--campaign')),
        "runner-missing": word('engine.terminal.runner_missing'),
        "controller-unavailable": word('engine.terminal.controller_unavailable'),
        "controller-paused": word('engine.terminal.controller_paused'),
        "controller-stopped": word('engine.terminal.controller_stopped'),
        "file-limit": word('engine.terminal.file_limit'),
        "run-failed": word('engine.terminal.run_failed'),
        "heartbeat-failed": word('engine.terminal.heartbeat_failed'),
        "upkeep-failed": word('engine.terminal.upkeep_failed'),
        "cleanup-unproven": word('engine.terminal.cleanup_unproven'),
        "end-unrecorded": word('engine.terminal.end_unrecorded'),
    }
    action = (capture_field(record, "required_action") if record.get("required_action") else str(remedies.get(
        reason or "", word('engine.terminal.default_action')
    )))
    raise _engine_deny(
        leaf, "DENIED_ENGINE_CONTROLLER", word('engine.terminal.stopped', reason=reason or word('engine.common.unknown_outcome')),
        action, stop_reason=reason, result=record,
    )


def _preflight(leaf, campaign_file: Path) -> None:
    """Check campaign authority and that the campaign database holds the campaign, writing no file and no row."""
    root = campaign_layout.work_folder(campaign_file.parent)
    identifier = campaign_layout.campaign_id(root)
    try:
        cooperative_loop.load_or_drift(root)
        row = campaign_rows.get(identifier)
    except cooperative_loop_steps.ControllerStop as exc:
        _check_terminal(leaf, {"stop_reason": exc.reason, **exc.detail})
        return
    except (configuration.PipelineError, OSError) as exc:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_CAMPAIGN", capture(exc, conversion='s'),
            word('engine.launch.authority_action'), campaign=shown_path(campaign_file),
        ) from exc
    except DatabaseError as exc:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_CAMPAIGN", capture(exc, conversion='s'), word('engine.common.retry_action'),
            campaign=shown_path(campaign_file),
        ) from exc
    if row is None:
        _check_terminal(leaf, {"stop_reason": "unregistered", "campaign": shown_path(root), "campaign_id": identifier})


def join(leaf, options: dict) -> dict[str, Any]:
    campaign_file = _engine_campaign(leaf, str(options.get("--campaign") or ""), "--campaign")[0]
    background, dry_run = bool(options.get("--background")), bool(options.get("--dry_run"))
    if options.get("--controllers") is not None and not background:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_COMPANION", word('engine.launch.background_required', flag_controllers=display_flag('--controllers'), flag_background=display_flag('--background')),
            word('engine.launch.background_action', flag_controllers=display_flag('--controllers'), flag_background=display_flag('--background')),
        )
    controllers = _positive_count(leaf, options, "--controllers", default=1)
    workers = _positive_count(leaf, options, "--workers")
    max_files = _positive_count(leaf, options, "--max_files")
    file_limit: dict[str, Any] = {"max_files": max_files} if max_files is not None else {}
    provider, identity = _provider(leaf, options)
    binding = None
    cooperative_started = False
    try:
        if not background and not dry_run:
            binding = launcher.admit_controller(campaign_file)
        engine = settings.load_settings()
        selected = engine.require_provider(provider)
        workers = settings.resolve_workers(provider, workers, engine=engine)
        _preflight(leaf, campaign_file)
        executable = resolve_claude() if provider == "claude" else None
        if executable is not None:
            identity["provider_executable"] = executable.as_dict()
        if background or dry_run:
            located: dict[str, Any] = {"provider_executable": executable.path} if executable is not None else {}
            rows = launcher.launch(
                campaign_file, controllers=controllers, workers=workers, provider=provider, dry_run=dry_run,
                **file_limit, **located,
            )
            return {
                "status": "PREVIEW" if dry_run else "STARTED", "campaign": shown_path(campaign_file),
                **_engine_named(campaign_file),
                "provider": provider, **identity, "background": background, "dry_run": dry_run,
                "controllers": rows, "controller_count": controllers, "workers_per_controller": workers,
                "requested_workers": workers * controllers, "max_total_workers": engine.max_total_workers,
                "max_files_per_controller": max_files,
                "controller_model": selected.controller_model, "controller_effort": selected.controller_effort,
                "controller_settings_applied": False,
                "runner_model": selected.runner_model, "runner_effort": selected.runner_effort,
                "controller_readiness": word('engine.launch.not_attempted') if dry_run else word('engine.launch.readiness_pending'),
                "launch_recovery": word('engine.recovery.checked') if dry_run else word('engine.recovery.reconciled_before_launch'),
                "admission": word('engine.launch.not_attempted') if dry_run else word('engine.launch.child_admission'),
                "message": (word('engine.launch.preview', controllers=controllers, provider=provider) if dry_run
                            else word('engine.launch.started', controllers=controllers, provider=provider)),
            }
        def emit_line(record: dict[str, Any]) -> None:
            print(json_text(record, sort_keys=True, default=str), flush=True)

        cooperative_started = True
        record = cooperative_loop.join_campaign(
            campaign_file, harness=provider, workers=workers,
            emit=None if options.get("--output_json") else emit_line, **file_limit,
        )
    except settings.SettingsError as exc:
        raise _engine_deny(leaf, "DENIED_ENGINE_SETTINGS", exc,
                           exc.action_message or exc.required_action) from exc
    except configuration.PipelineError as exc:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_CAMPAIGN", capture(exc, conversion='s'),
            word('engine.launch.authority_action'), campaign=shown_path(campaign_file),
        ) from exc
    except DatabaseError as exc:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_LAUNCH", capture(exc, conversion='s'), word('engine.launch.retry_action'),
            campaign=shown_path(campaign_file),
        ) from exc
    except (launcher_rollback.LauncherRollbackError, OSError, ValueError) as exc:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_LAUNCH", capture(exc, conversion='s'),
            (exc.action_message if type(exc) is launcher.launcher_recovery.RecoveryAdmissionError else None)
            or getattr(exc, "required_action", word('engine.launch.retry_action')),
            campaign=shown_path(campaign_file), recovery_findings=list(getattr(exc, "findings", ())),
            details=list(getattr(exc, "__notes__", ())),
        ) from exc
    finally:
        error = sys.exc_info()[1]
        if binding is not None and not cooperative_started and error is not None:
            launcher.launcher_binding.record_refusal(binding, error)
    _check_terminal(leaf, record)
    return {
        **record, **_engine_named(campaign_file), "provider": provider, **identity,
        "launch_recovery": word('engine.recovery.reconciled_before_launch'),
        "message": word('engine.launch.completed', controller_id=record.get('controller_id'),
                        stop_reason=record.get('stop_reason'), files_claimed=record.get('files_claimed') or 0,
                        files_completed=record.get('files_completed') or 0,
                        campaign_completed=record.get('campaign_completed'),
                        campaign_total=record.get('campaign_total')),
    }
