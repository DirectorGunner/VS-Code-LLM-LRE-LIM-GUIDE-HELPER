"""Run one cooperative controller through an ordered set of Reprose campaigns.

The supervisor owns selection only. Campaign work remains in ``join_campaign`` and campaign
completion remains an authenticated comparison between the manifest and the completion records the
campaign database holds. Each staged skill is worked in the campaign the database holds for it. Two
supervisors may inspect the same missing skill, but creation is serialized by one supplied
cross-process lock, the database is reread while that lock is held, and a missing campaign is
created and registered through ``campaign_init.create_campaign``, the function
``manage engines reprose --create_campaign`` calls.
The campaigns root must be the campaigns folder of the selected project's data root, the only folder
creation allocates in. Any spelling that resolves to that folder names it; any other root stops
before selection with a stop that names the expected folder in its shown form.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from argparse import Namespace
from pathlib import Path
from typing import Any, ContextManager

from kaizen_components.paths import shown_error, shown_path
from kaizen_components.language_text import word
from .. import campaign_init, campaign_layout
from ..campaign import completion_catalog, configuration
from ..database import campaigns as campaign_rows
from ..database.connection import DatabaseError
from ..file_lock import ByteRangeFileLock, FileLockError, FileLockTimeout
from ..settings import SettingsError, load_settings, resolve_runner, resolve_workers, resolve_task_timeout
from ...workspace_allocation import validate_subject
from . import cooperative_loop, cooperative_loop_steps


CAMPAIGN_FILE = "campaign.json"
CREATE_LOCK_TIMEOUT = 3000.0
# Controller ends that an environment outage explains, so one automatic relaunch may finish the campaign.
RELAUNCH_REASONS = frozenset({"blocked"})


class SuccessionStop(RuntimeError):
    """A selection, creation, or validation condition stopped campaign succession."""

    def __init__(self, reason: str, detail: Mapping[str, Any] | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = dict(detail or {})


@dataclass(frozen=True, slots=True)
class SkillSource:
    skill: str
    source_root: Path


@dataclass(frozen=True, slots=True)
class CampaignSelection:
    root: Path
    created: bool


@dataclass(frozen=True, slots=True)
class CompletionState:
    completed: int
    total: int
    complete: bool


@dataclass(frozen=True, slots=True)
class JoinSettings:
    workers: int | None = None
    runner_model: str | None = None
    runner_effort: str | None = None
    call_timeout: float | None = None
    task_timeout: float | None = None
    max_repairs: int | None = None
    failure_limit: int | None = None

    def resolved(self, harness: str) -> JoinSettings:
        engine = load_settings()
        runner = resolve_runner(harness, Namespace(**asdict(self)))
        return JoinSettings(
            workers=resolve_workers(harness, self.workers, engine=engine),
            runner_model=runner.runner_model, runner_effort=runner.runner_effort, call_timeout=runner.call_timeout,
            task_timeout=resolve_task_timeout(self.task_timeout, engine=engine),
            max_repairs=runner.max_repairs, failure_limit=runner.failure_limit,
        )


def _contains_markdown(root: Path) -> bool:
    return any(path.is_file() for path in root.rglob("*.md"))


def first_campaign_skill(first_campaign: Path) -> str:
    """Return the staged skill the first campaign reproses, as its own campaign file records it."""

    root = Path(first_campaign).resolve(strict=False)
    if not (root / CAMPAIGN_FILE).is_file():
        raise SuccessionStop("first-campaign-missing", {"campaign": shown_path(root)})
    try:
        return configuration.load_campaign_for_replay(root).skill
    except (configuration.PipelineError, OSError) as exc:
        raise SuccessionStop("first-campaign-invalid", {"campaign": shown_path(root), "error": shown_error(exc)}) from exc


def staged_skill_sources(
    staged_root: Path, *, first_skill: str
) -> tuple[SkillSource, ...]:
    """Return Markdown-bearing staged skill directories with ``first_skill`` first."""

    root = Path(staged_root)
    try:
        entries = [
            entry
            for entry in root.iterdir()
            if entry.is_dir() and _contains_markdown(entry)
        ]
    except OSError as exc:
        raise SuccessionStop(
            "staged-root-unavailable", {"staged_root": shown_path(root), "error": shown_error(exc)}
        ) from exc
    by_folded: dict[str, SkillSource] = {}
    for entry in entries:
        skill = entry.name
        folded = skill.casefold()
        if folded in by_folded:
            raise SuccessionStop(
                "duplicate-staged-skill",
                {"skills": sorted((by_folded[folded].skill, skill), key=str.casefold)},
            )
        by_folded[folded] = SkillSource(skill=skill, source_root=entry.resolve(strict=False))
    first = by_folded.pop(first_skill.casefold(), None)
    if first is None:
        raise SuccessionStop(
            "first-skill-missing", {"first_skill": first_skill, "staged_root": shown_path(root)}
        )
    ordered = sorted(by_folded.values(), key=lambda item: (item.skill.casefold(), item.skill))
    return (first, *ordered)


def require_campaigns_folder(campaigns_root: str | os.PathLike[str]) -> Path:
    """Return the campaigns folder of the selected project's data root when campaigns_root names it.

    Every spelling that resolves to that folder names it: relative to the working directory or
    absolute, with either separator, in any letter case the file system ignores, with a trailing
    separator, or through a link. Creation allocates only in that folder, and a campaign-files folder
    anywhere else pairs with no work folder, so any other root stops with campaigns-root-mismatch.
    The stop shows both roots through configuration.shown_location, never as absolute paths, and a
    root on another volume than the tool root is shown without raising.
    """

    folder = Path(campaign_layout.CAMPAIGNS_ROOT).resolve(strict=False)
    try:
        named = Path(campaigns_root).resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        named = None
    if named is not None and os.path.normcase(str(named)) == os.path.normcase(str(folder)):
        return folder
    shown = configuration.shown_location(folder)
    raise SuccessionStop(
        "campaigns-root-mismatch",
        {
            "campaigns_root": configuration.shown_location(campaigns_root),
            "campaigns_folder": shown,
            "required_action": word('runtime.reprose_engine.controllers.required_action.pass_campaigns_root_folder', path=shown),
        },
    )


def registered_campaigns(
    campaigns_root: Path, skill: str, *, database: Path | None = None
) -> tuple[Path, ...]:
    """The campaign-files folders directly below ``campaigns_root`` that the campaign database holds for ``skill``.

    A deleted campaign has left the database, and a folder without its campaign.json is not a
    campaign the supervisor can join.
    """

    base = Path(campaigns_root)
    folders = {
        (base / campaign_id).resolve(strict=False)
        for campaign_id, row in campaign_rows.registered(path=database).items()
        if row["skill"] == skill and (base / campaign_id / CAMPAIGN_FILE).is_file()
    }
    return tuple(sorted(folders, key=lambda path: (str(path).casefold(), str(path))))


def _one_registered(campaigns_root: Path, skill: str, database: Path | None) -> Path | None:
    roots = registered_campaigns(campaigns_root, skill, database=database)
    if len(roots) > 1:
        raise SuccessionStop(
            "duplicate-campaigns", {"skill": skill, "campaigns": [shown_path(root) for root in roots]}
        )
    return roots[0] if roots else None


def _campaign_name(skill: str) -> str:
    """The name of the campaign the supervisor creates for a skill: reprose, up to two of the skill's
    lowercase ASCII words, then campaign, or docs when that name is too long."""

    words = re.findall(r"[a-z]+", skill.casefold())[:2]
    for tail in ("campaign", "docs"):
        try:
            return validate_subject("_".join(("reprose", *words, tail)))
        except ValueError:
            continue
    raise SuccessionStop("campaign-name-invalid", {"skill": skill})


def ensure_campaign(
    source: SkillSource,
    *,
    campaigns_root: Path,
    supervisor_lock: Path,
    create_campaign: Callable[..., Mapping[str, Any]] = campaign_init.create_campaign,
    lock_factory: Callable[..., ContextManager[Any]] = ByteRangeFileLock,
    lock_timeout: float = CREATE_LOCK_TIMEOUT,
    database: Path | None = None,
) -> CampaignSelection:
    """Return the sole registered campaign for ``source``, creating and registering it after a locked reread."""

    try:
        with lock_factory(Path(supervisor_lock), timeout=lock_timeout):
            existing = _one_registered(campaigns_root, source.skill, database)
            if existing is not None:
                return CampaignSelection(existing, False)
            name = _campaign_name(source.skill)
            try:
                created = create_campaign(name, source.source_root, source.skill, database=database)
            except Exception as exc:
                existing = _one_registered(campaigns_root, source.skill, database)
                if existing is not None:
                    return CampaignSelection(existing, False)
                raise SuccessionStop(
                    "campaign-creation-failed",
                    {"skill": source.skill, "name": name, "error": shown_error(exc)},
                ) from exc
            existing = _one_registered(campaigns_root, source.skill, database)
            if existing is None:
                raise SuccessionStop(
                    "campaign-creation-failed",
                    {
                        "skill": source.skill,
                        "name": name,
                        "campaign_id": created.get("campaign_id"),
                        "error": word('runtime.reprose_engine.controllers.answer.created_campaign_registered_below'),
                    },
                )
            return CampaignSelection(existing, existing.name == created.get("campaign_id"))
    except SuccessionStop:
        raise
    except FileLockTimeout as exc:
        raise SuccessionStop(
            "supervisor-lock-timeout", {"lock": str(supervisor_lock), "error": shown_error(exc)}
        ) from exc
    except FileLockError as exc:
        raise SuccessionStop(
            "supervisor-lock-failed", {"lock": str(supervisor_lock), "error": shown_error(exc)}
        ) from exc


def validated_completion_state(
    campaign_root: Path,
    *,
    expected_skill: str,
    expected_source_root: Path | None = None,
    database: Path | None = None,
) -> CompletionState:
    """Authenticate every completion record the campaign database holds and compare its rel set exactly with the
    manifest."""

    root = Path(campaign_root).resolve(strict=False)
    campaign = cooperative_loop.load_or_drift(root)
    if campaign.skill != expected_skill:
        raise SuccessionStop(
            "campaign-skill-mismatch",
            {"campaign": shown_path(root), "expected": expected_skill, "actual": campaign.skill},
        )
    if (
        expected_source_root is not None
        and campaign.source_root != Path(expected_source_root).resolve(strict=False)
    ):
        raise SuccessionStop(
            "campaign-source-mismatch",
            {
                "campaign": shown_path(root),
                "expected": shown_path(Path(expected_source_root).resolve(strict=False)),
                "actual": shown_path(campaign.source_root),
            },
        )
    expected = frozenset(configuration._manifest_rels(campaign))
    catalog = completion_catalog.load_completion_catalog(campaign, database=database)
    actual = frozenset(catalog)
    return CompletionState(len(expected & actual), len(expected), actual == expected)


def _inspection(
    sources: Sequence[SkillSource],
    *,
    campaigns_root: Path,
    first_campaign: Path,
    database: Path | None,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for index, source in enumerate(sources):
        roots = (
            (Path(first_campaign).resolve(strict=False),)
            if index == 0
            else registered_campaigns(campaigns_root, source.skill, database=database)
        )
        found = [root for root in roots if (root / CAMPAIGN_FILE).is_file()]
        rows.append(
            {
                "skill": source.skill,
                "source_root": shown_path(source.source_root),
                "campaigns": [shown_path(root) for root in found],
                "names": [campaign_rows.name_of(root.name, path=database) for root in found],
                "missing": not found,
            }
        )
    return {"event": "succession-inspection", "stop_reason": "dry-run", "skills": rows}


def supervise_campaigns(
    *,
    staged_root: Path,
    campaigns_root: str | os.PathLike[str],
    first_campaign: Path,
    supervisor_lock: Path,
    harness: str,
    settings: JoinSettings = JoinSettings(),
    dry_run: bool = False,
    emit: Callable[[dict[str, Any]], None] | None = None,
    join: Callable[..., dict[str, Any]] = cooperative_loop.join_campaign,
    create_campaign: Callable[..., Mapping[str, Any]] = campaign_init.create_campaign,
    lock_factory: Callable[..., ContextManager[Any]] = ByteRangeFileLock,
    completion_probe: Callable[..., CompletionState] = validated_completion_state,
    database: Path | None = None,
) -> dict[str, Any]:
    """Join campaigns in order, returning at the first non-complete controller result."""

    tell = emit or (lambda _record: None)
    validated: list[str] = []
    current_skill = ""
    current_campaign = ""

    def finish(reason: str, **detail: Any) -> dict[str, Any]:
        result = {
            "event": "succession-end",
            "stop_reason": reason,
            "campaigns_validated": list(validated),
            "validated_count": len(validated),
            **detail,
        }
        tell(result)
        return result

    try:
        campaigns_root = require_campaigns_folder(campaigns_root)
        settings = settings.resolved(harness)
        relaunch_limit = load_settings().automatic_relaunch_limit
        sources = staged_skill_sources(staged_root, first_skill=first_campaign_skill(first_campaign))
        if dry_run:
            result = _inspection(
                sources, campaigns_root=campaigns_root, first_campaign=first_campaign, database=database
            )
            tell(result)
            return result
        tell(
            {
                "event": "succession-start",
                "harness": harness,
                "pid": os.getpid(),
                "skills": [source.skill for source in sources],
                "settings": asdict(settings),
            }
        )
        for index, source in enumerate(sources):
            current_skill = source.skill
            if index == 0:
                selection = CampaignSelection(Path(first_campaign).resolve(strict=False), False)
                if not (selection.root / CAMPAIGN_FILE).is_file():
                    raise SuccessionStop(
                        "first-campaign-missing",
                        {"skill": source.skill, "campaign": shown_path(selection.root)},
                    )
            else:
                selection = ensure_campaign(
                    source,
                    campaigns_root=campaigns_root,
                    supervisor_lock=supervisor_lock,
                    create_campaign=create_campaign,
                    lock_factory=lock_factory,
                    database=database,
                )
            current_campaign = str(selection.root)
            state = completion_probe(
                selection.root,
                expected_skill=source.skill,
                expected_source_root=source.source_root,
                database=database,
            )
            tell(
                {
                    "event": "campaign-selected",
                    "skill": source.skill,
                    "campaign": current_campaign,
                    "name": campaign_rows.name_of(selection.root.name, path=database),
                    "created": selection.created,
                    "completed": state.completed,
                    "total": state.total,
                }
            )
            if not state.complete:
                first_reason = ""
                relaunch_result: dict[str, Any] | None = None
                controller_result: Any = {}
                for launch_number in range(1, relaunch_limit + 2):
                    try:
                        controller_result = join(
                            selection.root / CAMPAIGN_FILE,
                            harness=harness,
                            workers=settings.workers,
                            runner_model=settings.runner_model,
                            runner_effort=settings.runner_effort,
                            call_timeout=settings.call_timeout,
                            task_timeout=settings.task_timeout,
                            max_repairs=settings.max_repairs,
                            failure_limit=settings.failure_limit,
                            emit=tell,
                            database=database,
                        )
                    except cooperative_loop_steps.ControllerStop as stop:
                        controller_result = {
                            "event": "controller-end",
                            "stop_reason": stop.reason,
                            **stop.detail,
                        }
                    except SettingsError:
                        raise
                    except Exception as exc:
                        return finish(
                            "controller-failed", skill=source.skill, campaign=current_campaign,
                            error=f"{type(exc).__name__}: {shown_error(exc)}",
                        )
                    if not isinstance(controller_result, Mapping):
                        return finish(
                            "invalid-controller-result", skill=source.skill,
                            campaign=current_campaign, controller_result=repr(controller_result),
                        )
                    reason = str(controller_result.get("stop_reason") or "invalid-controller-result")
                    if reason == "complete":
                        break
                    if launch_number <= relaunch_limit and reason in RELAUNCH_REASONS:
                        first_reason = reason
                        relaunch_result = dict(controller_result)
                        tell({
                            "event": "controller-relaunch",
                            "skill": source.skill,
                            "campaign": current_campaign,
                            "stop_reason": reason,
                            "controller_result": relaunch_result,
                        })
                        continue
                    repeated = launch_number > 1 and reason == first_reason
                    relaunch_detail: dict[str, Any] = {"relaunches": launch_number - 1}
                    if relaunch_result is not None:
                        relaunch_detail["previous_controller_result"] = relaunch_result
                    return finish(
                        reason, skill=source.skill, campaign=current_campaign,
                        controller_result=dict(controller_result), owner_ruling_required=repeated,
                        **relaunch_detail,
                    )
                state = completion_probe(
                    selection.root,
                    expected_skill=source.skill,
                    expected_source_root=source.source_root,
                    database=database,
                )
                if not state.complete:
                    return finish(
                        "completion-not-validated",
                        skill=source.skill,
                        campaign=current_campaign,
                        completed=state.completed,
                        total=state.total,
                        controller_result=dict(controller_result),
                    )
            validated.append(source.skill)
            tell(
                {
                    "event": "campaign-validated",
                    "skill": source.skill,
                    "campaign": current_campaign,
                    "completed": state.completed,
                    "total": state.total,
                }
            )
        return finish("complete", selected_count=len(sources))
    except SettingsError as exc:
        return finish(
            "settings-invalid", skill=current_skill, campaign=current_campaign,
            error=shown_error(exc), required_action=exc.required_action,
        )
    except cooperative_loop_steps.ControllerStop as stop:
        return finish(
            stop.reason,
            **{"skill": current_skill, "campaign": current_campaign, **stop.detail},
        )
    except SuccessionStop as stop:
        return finish(
            stop.reason,
            **{"skill": current_skill, "campaign": current_campaign, **stop.detail},
        )
    except configuration.PipelineError as exc:
        return finish(
            "completion-validation-failed",
            skill=current_skill,
            campaign=current_campaign,
            error=shown_error(exc),
        )
    except DatabaseError as exc:
        return finish(
            "database-unavailable",
            skill=current_skill,
            campaign=current_campaign,
            error=shown_error(exc),
        )
    except FileLockTimeout as exc:
        return finish(
            "completion-lock-timeout",
            skill=current_skill,
            campaign=current_campaign,
            error=shown_error(exc),
        )
    except FileLockError as exc:
        return finish(
            "completion-validation-failed",
            skill=current_skill,
            campaign=current_campaign,
            error=shown_error(exc),
        )


__all__ = (
    "CAMPAIGN_FILE",
    "CREATE_LOCK_TIMEOUT",
    "RELAUNCH_REASONS",
    "CampaignSelection",
    "CompletionState",
    "JoinSettings",
    "SkillSource",
    "SuccessionStop",
    "ensure_campaign",
    "first_campaign_skill",
    "registered_campaigns",
    "require_campaigns_folder",
    "staged_skill_sources",
    "supervise_campaigns",
    "validated_completion_state",
)
