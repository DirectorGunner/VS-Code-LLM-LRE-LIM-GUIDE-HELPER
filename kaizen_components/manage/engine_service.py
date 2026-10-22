"""MANAGE engine: create, rename, delete, discover, recover, run, and stop reprose campaigns."""

from __future__ import annotations

from kaizen_components import message_display as display
from dataclasses import replace

from typing import Any

from kaizen_components.language_text import word, flag as display_flag

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import attach_denial
from kaizen_components.message_display import Capture, Message, capture, render as render_message
from kaizen_components.manage.engine_templates import TEMPLATE_ACTIONS


# Exactly one of these selects what `manage engines reprose` does per invocation.
_ENGINE_ACTIONS = ("--create_campaign", "--rename_campaign", "--delete_campaign", "--list_campaigns",
                   "--search_campaigns", "--campaign", "--recover_launches", "--shutdown", "--stop", *TEMPLATE_ACTIONS)


def _engine_deny(leaf, code: str, message: str | BaseException | Message | Capture,
                 action: str | Message | Capture, **extra: Any) -> KaizenDenied:
    message = capture(message) if isinstance(message, (BaseException, Message)) else message
    action = capture(action) if isinstance(action, Message) else action
    denied = KaizenDenied(
        code,
        {"leaf": f"{leaf.family} {leaf.area} {leaf.verb}",
         "message": message.canonical if isinstance(message, Capture) else message,
         "required_action": action.canonical if isinstance(action, Capture) else action, **extra},
        exit_code=2,
    )
    return attach_denial(denied, message=message, required_action=action)


def _engine_allocated(leaf, location, flag: str):
    """Return a campaign's campaign.json and work folder, refusing either folder outside every allocated
    folder of its anchor before anything writes beneath it.

    The location is the campaign.json, the campaign-files folder, the work folder, or a shard of either.
    """

    from kaizen_components.reprose_engine import campaign_layout
    from kaizen_components.workspace_allocation import WorkContainmentError

    try:
        config = campaign_layout.config_for(location)
        campaign_layout.require_campaign_folder(config.parent)
        work = campaign_layout.require_work_folder(campaign_layout.work_folder(config.parent))
    except WorkContainmentError as exc:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_CAMPAIGN", capture(exc, conversion='s'),
            word('engine.campaign.folder_action', flag=display_flag(flag), flag_list_campaigns=display_flag('--list_campaigns')),
        ) from exc
    return config, work


def _engine_campaign(leaf, value: str, flag: str):
    """Resolve a campaign value to its existing campaign.json and its work folder, or refuse."""

    from kaizen_components.paths import resolve_declared_path

    missing = _engine_deny(
        leaf, "DENIED_ENGINE_CAMPAIGN", word('engine.campaign.missing', value=value),
        word('engine.campaign.existing_action', flag=display_flag(flag), flag_list_campaigns=display_flag('--list_campaigns')),
    )
    if not value:
        raise missing
    config, work = _engine_allocated(leaf, resolve_declared_path(value, field=flag), flag)
    if not config.is_file():
        raise missing
    return config.resolve(), work


def _engine_named(config) -> dict[str, str]:
    """The ID of the campaign a campaign.json belongs to and the name the campaign database holds for it, empty
    when the database holds none or cannot be read."""

    from kaizen_components.reprose_engine import campaign_layout
    from kaizen_components.reprose_engine.database import campaigns
    from kaizen_components.reprose_engine.database.connection import DatabaseError

    identifier = campaign_layout.campaign_id(config.parent)
    try:
        name = campaigns.name_of(identifier)
    except DatabaseError:
        name = ""
    return {"campaign_id": identifier, "name": name}


def _engine_database(leaf, error: BaseException) -> KaizenDenied:
    """A campaign database that cannot be read or written, or that refused the change, as this leaf's denial."""

    return _engine_deny(
        leaf, "DENIED_ENGINE_CAMPAIGN", capture(error, conversion='s'), word('engine.common.retry_action'),
    )


def _engine_name(leaf, name: str, form: str) -> str:
    """Refuse a campaign name that is not 3 to 4 lowercase ASCII nouns joined by underscores."""

    from kaizen_components.workspace_allocation import validate_subject

    try:
        return validate_subject(name)
    except ValueError as exc:
        name_capture = display.capture(name, conversion='r')
        error_capture = display.capture(exc)
        message = display.text('core.savmi.allocation_errors.campaign.name', name=name_capture, error=error_capture)
        snapshot = word('core.savmi.allocation_errors.campaign.name', name=name_capture.canonical, error=error_capture.canonical)
        raise _engine_deny(
            leaf, "DENIED_ENGINE_CAMPAIGN_NAME", replace(message, canonical=snapshot),
            word('engine.campaign.name_action', form=form),
        ) from exc


def _engine_registered(leaf, identifier: str, flag: str) -> dict[str, Any]:
    """The campaign database's row for a campaign ID; an ID with no row refuses."""

    from kaizen_components.reprose_engine.database import campaigns
    from kaizen_components.reprose_engine.database.connection import DatabaseError

    try:
        row = campaigns.get(identifier)
    except DatabaseError as exc:
        raise _engine_database(leaf, exc) from exc
    if row is None:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_CAMPAIGN", word('engine.campaign.unregistered', identifier=identifier),
            word('engine.campaign.registered_action', flag=display_flag(flag), flag_list_campaigns=display_flag('--list_campaigns')),
        )
    return row


def _live_controllers(leaf, identifier: str) -> int:
    """Count the campaign database's live controllers of one campaign, across all of its shards."""

    from kaizen_components.reprose_engine.database import controllers
    from kaizen_components.reprose_engine.database.connection import DatabaseError

    try:
        return len(controllers.live(campaign_id=identifier))
    except DatabaseError as exc:
        raise _engine_database(leaf, exc) from exc


def _engine_listing(
    entries: list[dict[str, Any]], options: dict, *, warnings: list[str] | None = None,
    warning_messages: dict[int, Message] | None = None,
) -> dict[str, Any]:
    """Render campaign entries: full data under --output_json, ten lines at a time on a terminal."""

    import sys

    from kaizen_components.savmi.request import _limit

    limit = _limit(options)
    if limit is not None:
        entries = entries[:limit]
    warnings = warnings or []
    health = {"complete": not warnings, "warnings": warnings}
    if options.get("--output_json"):
        return {"count": len(entries), "campaigns": entries, **health}
    for index, warning in enumerate(warnings):
        message = (warning_messages or {}).get(index)
        shown_warning = warning
        if isinstance(message, Message) and message.canonical == warning:
            shown_warning = "".join(char if char.isprintable() else "?" for char in render_message(message))
        print(word('engine.listing.incomplete', warning=shown_warning), file=sys.stderr)

    def line(entry: dict[str, Any]) -> str:
        marker = (word('engine.listing.missing') if entry["missing"]
                  else word('engine.listing.unregistered') if not entry.get("registered", True) else "")
        counts = entry.get("tasks") or {}
        shown = word('engine.listing.row', id=entry['id'], name=entry['name'], skill=entry['skill'] or '-',
                     stage=entry.get('stage') or '-', total=sum(counts.values()), ready=counts.get('ready', 0),
                     claimed=counts.get('claimed', 0), done=counts.get('done', 0),
                     set_aside=counts.get('set_aside', 0), skipped=counts.get('skipped', 0),
                     campaign_folder=entry['campaign_folder'], work_folder=entry['work_folder'], marker=marker)
        judged = entry.get("units") or {}
        if sum(judged.values()):
            # A campaign with judged units shows them under its row: the two passes' standing.
            shown += "\n" + word('engine.listing.units', accepted=judged.get('accepted', 0),
                                 flagged=judged.get('flagged', 0), set_aside=judged.get('set_aside', 0),
                                 pass_two=entry.get('pass_two_files', 0))
        return shown

    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    shown = 0
    while shown < len(entries):
        step = 10 if interactive else len(entries)
        for entry in entries[shown:shown + step]:
            print(line(entry))
        shown = min(shown + step, len(entries))
        if shown >= len(entries):
            break
        answer = input(word('engine.listing.prompt', shown=shown, total=len(entries))).strip().casefold()
        if answer.startswith("q"):
            break
    return {"status": "WARNING" if warnings else "OK", "count": len(entries), "shown": shown, **health,
            "message": word('engine.listing.summary', shown=shown, total=len(entries))}


def _engine_create(leaf, options: dict) -> dict[str, Any]:
    """Create one campaign through campaign_init.create_campaign, the creation path the succession
    supervisor also takes, after checking the name, --mode, --shards and --input_dir."""

    from pathlib import Path

    from kaizen_components.paths import resolve_declared_path, shown_path, stored_path
    from kaizen_components.reprose_engine import campaign_init

    name = _engine_name(leaf, str(options.get("--create_campaign") or ""), word('engine.campaign.create_form', flag_create_campaign=display_flag('--create_campaign')))
    mode_raw = options.get("--mode")
    mode = None if mode_raw is None else str(mode_raw)
    if mode is not None and mode not in ("file", "span"):
        raise _engine_deny(
            leaf, "DENIED_ENGINE_MODE",
            word('engine.campaign.mode_invalid', mode_raw=mode_raw, flag_mode=display_flag('--mode'), mode_file=word('choice.engine_mode.file'), mode_span=word('choice.engine_mode.span')),
            word('engine.campaign.mode_action', flag_mode=display_flag('--mode'), mode_file=word('choice.engine_mode.file'), mode_span=word('choice.engine_mode.span')),
        )
    shards_raw = options.get("--shards")
    shards = None
    if shards_raw is not None:
        try:
            shards = int(str(shards_raw))
        except ValueError:
            shards = 0
        if shards < 1:
            raise _engine_deny(
                leaf, "DENIED_ENGINE_SHARDS",
                word('engine.campaign.shards_invalid', shards_raw=shards_raw, flag_shards=display_flag('--shards')),
                word('engine.campaign.shards_action', flag_shards=display_flag('--shards')),
            )
    input_dir = options.get("--input_dir")
    if not input_dir:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_COMPANION", word('engine.campaign.input_required', flag_create_campaign=display_flag('--create_campaign'), flag_input_dir=display_flag('--input_dir')),
            word('engine.campaign.input_action', flag_input_dir=display_flag('--input_dir')),
        )
    try:
        source = resolve_declared_path(str(input_dir), field="--input_dir").resolve(strict=True)
    except KaizenDenied as exc:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_INPUT",
            word('engine.campaign.input_outside', path=shown_path(Path(str(input_dir)))),
            word('engine.campaign.input_root_action', flag_input_dir=display_flag('--input_dir')),
        ) from exc
    except OSError as exc:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_INPUT",
            word('engine.campaign.input_unavailable', path=shown_path(Path(str(input_dir))), detail=exc.strerror or type(exc).__name__),
            word('engine.campaign.input_readable_action', flag_input_dir=display_flag('--input_dir')),
        ) from exc
    if not source.is_dir():
        raise _engine_deny(
            leaf, "DENIED_ENGINE_INPUT", word('engine.campaign.input_not_directory', path=shown_path(source)),
            word('engine.campaign.input_readable_action', flag_input_dir=display_flag('--input_dir')),
        )
    try:
        result = campaign_init.create_campaign(
            name, source, campaign_init.declared_skill(source), shards=shards, authoring_mode=mode
        )
    except (campaign_init.InitError, OSError, ValueError) as exc:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_CAMPAIGN", capture(exc, conversion='s'),
            word('engine.common.retry_action'),
        ) from exc
    folder = stored_path(Path(result["campaign_folder"]))
    work = stored_path(Path(result["work_folder"]))
    return {
        "status": "CREATED", "campaign_id": result["campaign_id"], "name": result["name"], "skill": result["skill"],
        "campaign_folder": folder, "work_folder": work, "shards": shards,
        "markdown_files": result["markdown_files"], "authoring_mode": result["authoring_mode"],
        "message": (word('engine.campaign.created', campaign_id=result['campaign_id'], folder=folder, work=work, markdown_files=result['markdown_files'], authoring_mode=word('choice.engine_mode.' + result['authoring_mode']))),
    }


def _engine_rename(leaf, options: dict) -> dict[str, Any]:
    """Rename one registered campaign in the campaign database, the only store of its name.

    The ID, both folders and every campaign file keep their bytes.
    """

    from kaizen_components.paths import stored_path
    from kaizen_components.reprose_engine import campaign_layout
    from kaizen_components.reprose_engine.database import campaigns
    from kaizen_components.reprose_engine.database.connection import DatabaseError

    identifier, requested = options["--rename_campaign"]
    _engine_registered(leaf, identifier, "--rename_campaign")
    name = _engine_name(leaf, requested, word('engine.campaign.rename_form', flag_rename_campaign=display_flag('--rename_campaign')))
    try:
        renamed = campaigns.rename(identifier, name)
    except DatabaseError as exc:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_CAMPAIGN", word('engine.campaign.rename_failed', exc=exc),
            word('engine.common.retry_action'),
        ) from exc
    pair = campaign_layout.pair_for(identifier)
    return {
        "status": "RENAMED", "campaign_id": identifier, "name": name, "previous_name": str(renamed["previous_name"]),
        "campaign_folder": stored_path(pair.campaign_folder), "work_folder": stored_path(pair.work_folder),
        "message": word('engine.campaign.renamed', identifier=identifier, name=name),
    }


def _engine_delete(leaf, options: dict) -> dict[str, Any]:
    """Remove one registered campaign's campaign-files folder after a typed yes, then its campaign database rows.

    The work folder and the source documents stay. A live controller of the campaign, or a source root inside its
    campaign-files folder, refuses before the question is asked, and the live controllers are counted again after
    the answer, before anything is removed. Each stored source root is read back as the campaign loader reads it.
    """

    import json
    import shutil
    import sys

    from kaizen_components import paths
    from kaizen_components.reprose_engine import campaign_layout
    from kaizen_components.reprose_engine.campaign import configuration
    from kaizen_components.reprose_engine.database import campaigns
    from kaizen_components.reprose_engine.database.connection import DatabaseError
    from kaizen_components.savmi.catalogue import canonical
    from kaizen_components.savmi.catalogue.validation import normalize_token
    from kaizen_components.savmi.choice_contract import DOMAINS, PROMPT_CHOICES
    from kaizen_components.workspace_allocation import WorkContainmentError

    identifier = str(options.get("--delete_campaign") or "")
    row = _engine_registered(leaf, identifier, "--delete_campaign")
    pair = campaign_layout.pair_for(identifier)
    folder, work = pair.campaign_folder, pair.work_folder
    shown = {"identifier": identifier, "name": str(row.get("name") or ""),
             "folder": paths.stored_path(folder), "work": paths.stored_path(work)}
    try:
        if folder.exists():
            campaign_layout.require_campaign_folder(folder)
    except WorkContainmentError as exc:
        raise _engine_deny(leaf, "DENIED_ENGINE_CAMPAIGN", capture(exc, conversion='s'), word('engine.campaign.folder_retry')) from exc

    def refuse_live() -> None:
        live = _live_controllers(leaf, identifier)
        if live:
            raise _engine_deny(
                leaf, "DENIED_ENGINE_CAMPAIGN_LIVE", word('engine.campaign.live', live=live, identifier=identifier),
                word('engine.campaign.stop_before_delete', work=shown['work'], identifier=identifier,
                     flag_delete_campaign=display_flag('--delete_campaign'), flag_shutdown=display_flag('--shutdown'),
                     flag_stop=display_flag('--stop')),
            )

    refuse_live()
    for config in sorted(folder.rglob(campaign_layout.CAMPAIGN_FILE)) if folder.is_dir() else ():
        try:
            stored = json.loads(config.read_text(encoding="utf-8")).get("source_root")
            source = configuration.stored_source_root(stored)
        except (OSError, ValueError, AttributeError, configuration.PipelineError):
            continue
        if paths.path_in_root(folder, source):
            raise _engine_deny(
                leaf, "DENIED_ENGINE_CAMPAIGN_SOURCE",
                word('engine.campaign.source_inside', identifier=identifier, folder=shown['folder']),
                word('engine.campaign.source_move_action'),
            )
    files = sum(1 for path in folder.rglob("*") if path.is_file()) if folder.is_dir() else 0
    domain = PROMPT_CHOICES[("manage", "engines", "reprose", "delete_campaign")]
    affirmative = word("choice." + domain + ".yes")
    answers = [affirmative]
    if normalize_token(affirmative) != normalize_token("yes"):
        answers.append("yes")
    affirmative_text = word("engine.common.or").join(answers)
    sys.stderr.write(word("prompt.engine.delete_campaign", files=files, **shown,
                          affirmative=affirmative_text, negative=word("choice." + domain + ".no")) + "\n")
    sys.stderr.flush()
    if canonical("choice." + domain, sys.stdin.readline().strip(), DOMAINS[domain]) != "yes":
        raise _engine_deny(
            leaf, "DENIED_ENGINE_DELETE_NOT_CONFIRMED", word('engine.campaign.kept', identifier=identifier, affirmative=affirmative_text),
            word("deny.engine_delete_not_confirmed", identifier=identifier, affirmative=affirmative_text),
        )
    refuse_live()
    try:
        if folder.is_dir():
            shutil.rmtree(folder)
        removed = campaigns.delete(identifier)
    except (OSError, DatabaseError) as exc:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_CAMPAIGN", word('engine.campaign.delete_failed', identifier=identifier, exc=exc),
            word('engine.campaign.delete_retry', folder=shown['folder'], identifier=identifier, flag_delete_campaign=display_flag('--delete_campaign')),
        ) from exc
    return {
        "status": "DELETED", "campaign_id": identifier, "name": shown["name"], "campaign_folder": shown["folder"],
        "files_removed": files, "tasks_removed": removed["tasks_removed"], "work_folder": shown["work"],
        "message": (word('engine.campaign.deleted', identifier=identifier, folder=shown['folder'], files=files, work=shown['work'])),
    }


def _engine_join(leaf, options: dict) -> dict[str, Any]:
    from kaizen_components.manage.engine_launch_service import join

    return join(leaf, options)


def _engine_recover_launches(leaf, options: dict) -> dict[str, Any]:
    """Reconcile launch journals without admitting controllers or loading provider settings."""
    from kaizen_components.paths import shown_path
    from kaizen_components.reprose_engine.controllers import launcher, launcher_recovery

    value = str(options.get("--recover_launches") or "")
    campaign_file, work = _engine_campaign(leaf, value, "--recover_launches")
    dry_run = bool(options.get("--dry_run"))
    try:
        journals = [path for name in ("controllers", "sessions")
                    for path in (work / "process" / name).glob(launcher_recovery.RECOVERY_GLOB)]
        if dry_run:
            launcher.check_recovery(campaign_file)
        else:
            launcher.reconcile_launches(campaign_file)
        receipts = [] if dry_run else [shown_path(path.parent / "launcher-receipts" / path.name) for path in journals
                                      if not path.exists() and (path.parent / "launcher-receipts" / path.name).is_file()]
    except (OSError, ValueError) as exc:
        raise _engine_deny(
            leaf, "DENIED_ENGINE_LAUNCH", capture(exc, conversion='s'),
            (exc.action_message if type(exc) is launcher_recovery.RecoveryAdmissionError else None)
            or getattr(exc, "required_action", word('engine.recovery.retry_action')),
            campaign=shown_path(campaign_file), recovery_findings=list(getattr(exc, "findings", ())),
        ) from exc
    return {
        "status": "PREVIEW" if dry_run else "RECOVERED", "campaign": shown_path(campaign_file), **_engine_named(campaign_file),
        "dry_run": dry_run, "journals_checked": len(journals), "retired_receipts": receipts,
        "launch_recovery": word('engine.recovery.checked') if dry_run else word('engine.recovery.reconciled_without_launch'),
        "message": (word('engine.recovery.preview') if dry_run
                    else word('engine.recovery.completed', receipts=len(receipts))),
    }


def _engine_stop(leaf, options: dict, *, hard: bool) -> dict[str, Any]:
    """Stop the controller rows of one campaign shard now, or ask them to shut down after their files in flight."""

    from kaizen_components.reprose_engine.controllers import stop_control, stop_now
    from kaizen_components.reprose_engine.database.connection import DatabaseError

    flag = "--stop" if hard else "--shutdown"
    value = str(options.get(flag) or "")
    campaign_file, root = _engine_campaign(leaf, value, flag)
    try:
        result = stop_now.stop_now(root) if hard else stop_control.request_shutdown(root)
    except DatabaseError as exc:
        raise _engine_database(leaf, exc) from exc
    if hard:
        total = len(result["controllers"])
        message = (
            word('engine.stop.terminated', terminated=result['terminated'], total=total, root=root)
            if total else word('engine.stop.none_recorded', root=root)
        )
        ended = result.get("controllers_ended") or 0
        if ended:
            message += word('engine.stop.leases_released', released=ended)
    else:
        count = result["live_controllers"]
        message = (
            word('engine.stop.shutdown_requested', count=count, root=root, flag_campaign=display_flag('--campaign'))
            if count else word('engine.stop.none_live', root=root)
        )
    return {**result, **_engine_named(campaign_file), "message": message}


def _engine(leaf, verb: str, options: dict) -> dict[str, Any]:
    """Select one campaign action, including recovery without launching work.

    Explicit provider selection controls runner admission; otherwise the invoking harness
    is detected. Background starts and previews share the detached launcher.
    """

    selected = [flag for flag in _ENGINE_ACTIONS if options.get(flag) not in (None, False)]
    if len(selected) != 1:
        described = (
            word('engine.action.none') if not selected
            else word('engine.action.multiple', count=len(selected), selected=', '.join(display_flag(value) for value in selected))
        )
        raise _engine_deny(
            leaf, "DENIED_ENGINE_ACTION",
            word('engine.action.one', described=described),
            word('engine.action.choose', actions=', '.join(display_flag(value) for value in _ENGINE_ACTIONS)),
            selected=selected, available=list(_ENGINE_ACTIONS),
        )
    action = selected[0]
    for flag, owners in {
        "--rel": ("--explain_content",),
        "--baseline_report": ("--preview_templates", "--activate_templates"),
        "--catalog_sha256": ("--preview_templates", "--activate_templates"),
        "--preview_sha256": ("--activate_templates",),
    }.items():
        if options.get(flag) is not None and action not in owners:
            raise _engine_deny(leaf, "DENIED_ENGINE_COMPANION", word('engine.companion.not_allowed', flag=display_flag(flag), action=display_flag(action)),
                               word('engine.companion.allowed', flag=display_flag(flag), owners=word('engine.common.or').join(display_flag(value) for value in owners)))
    companions = {"--input_dir": "--create_campaign", "--shards": "--create_campaign", "--mode": "--create_campaign",
                  "--workers": "--campaign", "--provider": "--campaign",
                  "--background": "--campaign", "--controllers": "--campaign", "--max_files": "--campaign"}
    for flag, owner_flag in companions.items():
        if options.get(flag) is not None and action != owner_flag:
            raise _engine_deny(
                leaf, "DENIED_ENGINE_COMPANION",
                word('engine.companion.wrong_action', flag=display_flag(flag), owner_flag=display_flag(owner_flag), action=display_flag(action)),
                word('engine.companion.switch_action', flag=display_flag(flag), owner_flag=display_flag(owner_flag)),
            )
    if options.get("--dry_run") is not None and action not in ("--campaign", "--recover_launches"):
        raise _engine_deny(
            leaf, "DENIED_ENGINE_COMPANION", word('engine.companion.dry_run', action=display_flag(action), flag_recover_launches=display_flag('--recover_launches'), flag_campaign=display_flag('--campaign'), flag_dry_run=display_flag('--dry_run')),
            word('engine.companion.dry_run_action', flag_recover_launches=display_flag('--recover_launches'), flag_campaign=display_flag('--campaign'), flag_dry_run=display_flag('--dry_run')),
        )
    if options.get("--limit") is not None and action not in ("--list_campaigns",
                                                              "--search_campaigns"):
        raise _engine_deny(
            leaf, "DENIED_ENGINE_COMPANION",
            word('engine.companion.limit', action=display_flag(action), flag_search_campaigns=display_flag('--search_campaigns'), flag_list_campaigns=display_flag('--list_campaigns'), flag_limit=display_flag('--limit')),
            word('engine.companion.limit_action', flag_limit=display_flag('--limit')),
        )
    if action == "--create_campaign":
        return _engine_create(leaf, options)
    if action == "--rename_campaign":
        return _engine_rename(leaf, options)
    if action == "--delete_campaign":
        return _engine_delete(leaf, options)
    if action in TEMPLATE_ACTIONS:
        from kaizen_components.manage.engine_templates import dispatch

        return dispatch(action, options)
    if action == "--recover_launches":
        return _engine_recover_launches(leaf, options)
    if action in ("--list_campaigns", "--search_campaigns"):
        from kaizen_components.reprose_engine.database import campaigns
        from kaizen_components.reprose_engine.database.connection import DatabaseError

        warnings: list[str] = []
        warning_messages: dict[int, Message] = {}
        try:
            if action == "--list_campaigns":
                entries = campaigns.known(warnings=warnings, warning_messages=warning_messages)
            else:
                terms = str(options.get("--search_campaigns") or "").split()
                entries = campaigns.search(terms, warnings=warnings, warning_messages=warning_messages)
        except DatabaseError as exc:
            raise _engine_database(leaf, exc) from exc
        return _engine_listing(entries, options, warnings=warnings, warning_messages=warning_messages)
    if action in ("--shutdown", "--stop"):
        return _engine_stop(leaf, options, hard=action == "--stop")
    return _engine_join(leaf, options)
