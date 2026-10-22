"""Campaign selection, validation, and control actions shared by the monitor window."""

from __future__ import annotations

from pathlib import Path
from typing import Any, TYPE_CHECKING
from typing import Callable
from typing import Mapping
from typing import Sequence

from PySide6.QtWidgets import QFileDialog

from kaizen_components.paths import shown_error, shown_path
from .. import campaign_layout
from .campaign_discovery_records import CampaignInventory
from .campaign_discovery import discover_groups
from .controller_bounds import ControllerError
from .group_progress import GroupController
from .group_progress import GroupReader
from .monitor_command_state import MonitorCommandState
from .monitor_command_state import _CleanupRequired
from .monitor_command_state import _PreparedCampaign
from .monitor_action_worker import ActionResult

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.monitor.monitor_window_shared import ProgressWindowShared
else:
    ProgressWindowShared = object


FIND_PLACEHOLDER = "Find campaign"
FIND_LOADING = "Scanning for campaigns..."
RESCAN_LABEL = "Rescan for campaigns"
DISCOVERY_TEXT = {
    "incomplete": (
        "Campaign discovery is incomplete ({count} warnings). "
        "Listed campaigns remain selectable; see discovery details."
    ),
    "warnings": "Campaign discovery has {count} warnings; see discovery details.",
    "details_name": "Campaign discovery details",
    "not_started": "Campaign discovery was not started: {error}",
    "stopped": "Campaign discovery stopped with the monitor",
    "failed": "Campaign discovery failed: {error}",
    "invalid": "Campaign discovery result failed: {error}",
}


class MonitorActions(MonitorCommandState, ProgressWindowShared):
    """Operate on the attributes supplied by ``ProgressWindow`` without owning layout."""

    reader: Any
    controller: Any
    found_campaigns: Any
    discovery_details: Any
    run_button: Any
    build_controller: Any
    _runner_notice: str | None
    _discovery_notice: str | None
    _action_notice: str | None
    _command_sequence: int | None
    _command_kind: str | None
    _command_notice: str | None
    _command_pending_error: str | None
    _deferred_command_cleanups: list[Callable[[], Any]]

    def _action_error(self, message: str) -> None:
        self._action_notice = message
        self._set_footer(message, "danger")

    def _root_text(self) -> str:
        return str(self.reader.root) if self.reader is not None else "No campaign open"

    def refresh(self) -> None:
        """Defer observation while a state-changing command owns controller truth."""

        if self._closing:
            return
        if self._command_sequence is not None:
            return
        if self._deferred_command_cleanups:
            self._resume_deferred_command_cleanups()
            if self._command_sequence is not None or self._deferred_command_cleanups:
                return
        if (
            not self._closing
            and not self._command_worker.busy
            and getattr(self.controller, "runner_command", None) is None
        ):
            self.found_campaigns.setEnabled(True)
            self.open_button.setEnabled(True)
        super().refresh()

    def _paint_buttons(
        self,
        state: Mapping[str, Any],
        read_ok: bool,
        *,
        uncertain: bool = False,
    ) -> None:
        super()._paint_buttons(state, read_ok, uncertain=uncertain)
        if self._command_sequence is not None:
            self._set_command_controls(False)

    def _load_found_campaigns(self) -> None:
        if self._closing:
            return
        self._discovery_notice = None
        self.discovery_details.clear()
        self.discovery_details.setVisible(False)
        self._action_notice = None
        current = self.found_campaigns.currentData() if self.found_campaigns.count() else None
        self.found_campaigns.blockSignals(True)
        self.found_campaigns.clear()
        self.found_campaigns.addItem(FIND_PLACEHOLDER, None)
        self.found_campaigns.addItem(FIND_LOADING, None)
        self.found_campaigns.setCurrentIndex(0)
        self.found_campaigns.blockSignals(False)
        discover = discover_groups
        try:
            sequence = self._action_worker.request(
                "discover",
                lambda: (current, discover()),
            )
        except BaseException as exc:  # noqa: BLE001 - keep the picker operable
            self._discovery_notice = DISCOVERY_TEXT["not_started"].format(error=shown_error(exc))
            self._show_found_campaigns(current, ())
            return
        if sequence is None:
            self._discovery_notice = DISCOVERY_TEXT["stopped"]
            self._show_found_campaigns(current, ())

    def _show_found_campaigns(
        self,
        current: Any,
        groups: Sequence[Any],
        *,
        warnings: Sequence[str] = (),
        complete: bool = True,
    ) -> None:
        """Replace the picker from one completed, bounded discovery result."""

        self.found_campaigns.blockSignals(True)
        self.found_campaigns.clear()
        self.found_campaigns.addItem(FIND_PLACEHOLDER, None)
        discovery_warnings = list(warnings)
        for group in groups:
            roots = [str(root) for root in group.roots]
            self.found_campaigns.addItem(
                group.label,
                roots if len(roots) > 1 else roots[0],
            )
            discovery_warnings.extend(
                f"{group.label}: {warning}" for warning in group.warnings
            )
        discovery_warnings = list(dict.fromkeys(discovery_warnings))
        if (discovery_warnings or not complete) and self._discovery_notice is None:
            key = "warnings" if complete else "incomplete"
            self._discovery_notice = DISCOVERY_TEXT[key].format(
                count=len(discovery_warnings)
            )
        details = [self._discovery_notice] if self._discovery_notice else []
        details.extend(discovery_warnings)
        self.discovery_details.setPlainText("\n".join(details))
        self.discovery_details.setVisible(bool(details))
        self.found_campaigns.addItem(RESCAN_LABEL, None)
        restored = self.found_campaigns.findData(current) if current is not None else -1
        self.found_campaigns.setCurrentIndex(max(0, restored))
        self.found_campaigns.blockSignals(False)

    def _action_finished(self, result: ActionResult) -> None:
        """Apply a current GUI discovery result and ignore every stale delivery."""

        if (
            self._closing
            or result.generation != self._action_worker.generation
            or result.sequence != self._action_worker.sequence
            or result.kind != "discover"
        ):
            return
        self._discovery_notice = None
        if result.error is not None:
            self._discovery_notice = DISCOVERY_TEXT["failed"].format(error=result.error)
            self._show_found_campaigns(None, ())
        else:
            try:
                current, inventory = result.value
                if not isinstance(inventory, CampaignInventory):
                    raise TypeError("expected a campaign inventory")
                self._show_found_campaigns(
                    current, inventory.groups, warnings=inventory.warnings,
                    complete=inventory.complete,
                )
            except Exception as exc:
                self._discovery_notice = DISCOVERY_TEXT["invalid"].format(error=shown_error(exc))
                self._show_found_campaigns(None, ())
        self.refresh()

    def _pick_found_campaign(self, index: int) -> None:
        chosen = self.found_campaigns.itemData(index)
        if chosen is None:
            if self.found_campaigns.itemText(index) == RESCAN_LABEL:
                self._load_found_campaigns()
                self.refresh()
            return
        self.found_campaigns.setCurrentIndex(0)
        if isinstance(chosen, list):
            self._open_group([Path(root) for root in chosen])
        else:
            self._open_campaign(Path(chosen))

    @staticmethod
    def _snapshot(controller: Any) -> Mapping[str, Any]:
        state = controller.snapshot()
        if not isinstance(state, Mapping):
            raise ControllerError("controller snapshot is not an object")
        return dict(state)

    @classmethod
    def _inspect_current(
        cls,
        reader: Any,
        controller: Any,
        *,
        validate: bool | None,
    ) -> _PreparedCampaign:
        runner_error = None
        state = cls._snapshot(controller)
        should_validate = validate is True or (
            validate is None and state.get("runner_validated") is not True
        )
        if should_validate and getattr(controller, "runner_command", None) is not None:
            try:
                controller.validate_runner(timeout=3.0)
            except Exception as exc:
                runner_error = exc
        sample = reader.read()
        try:
            state = cls._snapshot(controller)
        except Exception as exc:
            state, state_error = {}, exc
        else:
            state_error = None
        return _PreparedCampaign(
            reader,
            controller,
            sample,
            state,
            controller,
            False,
            runner_error,
            state_error,
        )

    @classmethod
    def _prepare_candidate(
        cls,
        reader: Any,
        controller: Any,
        previous: Any,
    ) -> _PreparedCampaign:
        try:
            sample = reader.read()
            if getattr(controller, "runner_command", None) is not None and sample.errors:
                raise ControllerError("campaign read failed: " + "; ".join(sample.errors))
            runner_error = None
            if getattr(controller, "runner_command", None) is not None:
                try:
                    controller.validate_runner(timeout=3.0)
                except Exception as exc:
                    runner_error = exc
            try:
                state = cls._snapshot(controller)
            except Exception as exc:
                state, state_error = {}, exc
            else:
                state_error = None
            prepared = _PreparedCampaign(
                reader,
                controller,
                sample,
                state,
                previous,
                True,
                runner_error,
                state_error,
            )
            if previous is not None:
                previous.close()
            return prepared
        except BaseException as exc:  # noqa: BLE001 - retain the current controller on any ending
            try:
                controller.close()
            except BaseException as cleanup:  # noqa: BLE001 - preserve retry ownership
                raise _CleanupRequired(
                    f"{shown_error(exc)}; candidate cleanup failed: {shown_error(cleanup)}", controller.close
                ) from exc
            raise ControllerError(shown_error(exc)) from exc

    def _command_finished(self, result: ActionResult) -> None:
        """Apply one current command result on the Qt thread."""

        if self._closing:
            self._reconcile_completed_command(result)
            return
        if (
            result.generation != self._command_worker.generation
            or result.sequence != self._command_sequence
            or result.kind != self._command_kind
        ):
            self._retire_stale_command_result(result)
            return
        if result.error is not None:
            if isinstance(result.error, _CleanupRequired):
                self._deferred_command_cleanups.append(result.error.cleanup)
            label = result.kind.replace("-", " ").capitalize()
            self._finish_command(f"{label} failed: {result.error}")
            return
        if result.kind in {"open-campaign", "open-group", "validate-runner"}:
            try:
                self._apply_prepared(result.value)
            except Exception as exc:
                self._finish_command(f"Monitor command result failed: {shown_error(exc)}")
            return
        if result.kind == "discard-candidate":
            self._finish_command()
            return
        if result.kind.startswith("control-"):
            self._finish_command()
            return
        self._finish_command(f"Unknown monitor command result: {result.kind}")

    def _apply_prepared(self, prepared: _PreparedCampaign) -> None:
        if prepared.switching:
            if self.controller is not prepared.previous:
                self._continue_command(
                    "discard-candidate",
                    "Discarding a stale campaign selection...",
                    prepared.controller.close,
                )
                return
            self.reader, self.controller = prepared.reader, prepared.controller
            self._runner_notice = (
                str(prepared.runner_error) if prepared.runner_error is not None else None
            )
            self._action_notice = None
            try:
                self._paint_switching()
                if prepared.state_error is not None:
                    self._paint_refresh_failure(
                        prepared.state_error,
                        {},
                        controls_uncertain=True,
                    )
                else:
                    self._paint_sample(prepared.sample, prepared.action_state)
            except Exception as exc:
                self._command_pending_error = f"Cannot present selected campaign: {shown_error(exc)}"
        else:
            if prepared.reader is not self.reader or prepared.controller is not self.controller:
                self._finish_command("Campaign changed before command completion.")
                return
            self._runner_notice = (
                str(prepared.runner_error) if prepared.runner_error is not None else None
            )
            if prepared.state_error is not None:
                self._paint_refresh_failure(
                    prepared.state_error,
                    {},
                    controls_uncertain=True,
                )
            else:
                self._paint_sample(prepared.sample, prepared.action_state)
        self._finish_command()

    def _open_group(self, roots: Sequence[Path]) -> None:
        previous = self.controller

        def prepare() -> _PreparedCampaign:
            candidate = None
            try:
                candidate_reader = GroupReader(tuple(roots), recent_limit=self._history_limit)
                candidate = GroupController(tuple(roots))
                return self._prepare_candidate(candidate_reader, candidate, previous)
            except Exception as exc:
                if candidate is None:
                    raise ControllerError(shown_error(exc)) from exc
                raise

        self._begin_command("open-group", "Reading selected campaign group...", prepare)

    def _open_campaign(self, root: Path) -> None:
        current_reader = self.reader
        current_controller = self.controller
        build = self.build_controller

        def prepare() -> _PreparedCampaign:
            if current_reader is not None and not isinstance(current_reader, GroupReader):
                current = Path(current_reader.root).resolve(strict=False)
                if current == root.resolve(strict=False):
                    return self._inspect_current(
                        current_reader,
                        current_controller,
                        validate=None,
                    )
            candidate_reader, candidate = build(root)
            return self._prepare_candidate(candidate_reader, candidate, current_controller)

        self._begin_command("open-campaign", f"Reading {shown_path(root)}...", prepare)

    def _choose_campaign(self) -> None:
        start = str(self.reader.root) if self.reader is not None else ""
        chosen = QFileDialog.getExistingDirectory(self, "Open campaign", start)
        if not chosen:
            return
        # Either of a campaign's folders opens it; the monitor reads the work folder.
        try:
            root = campaign_layout.work_folder(chosen)
        except campaign_layout.CampaignLayoutError as exc:
            self._set_footer(shown_error(exc), "warning")
            return
        self._open_campaign(root)

    def _validate_runner(self) -> None:
        self._runner_notice = None
        reader, controller = self.reader, self.controller
        command = getattr(controller, "runner_command", None)
        if reader is None or controller is None or command is None:
            return
        self._begin_command(
            "validate-runner",
            "Validating the local runner...",
            lambda: self._inspect_current(reader, controller, validate=True),
        )

    def _control(self, name: str) -> None:
        if self.controller is None:
            self._action_notice = "Open a campaign before running anything."
            self._set_footer(self._action_notice, "warning")
            return
        controller = self.controller
        actions = {
            "run": controller.start_one,
            "pause": getattr(controller, "drain", controller.pause_next_launch),
            "resume": controller.resume_launches,
            "stop": controller.stop_current,
        }
        action = actions.get(name)
        if action is None:
            self._action_error(f"Unknown monitor control: {name}")
            return
        labels = {
            "run": "Starting local work...",
            "pause": "Stopping new local launches...",
            "resume": "Enabling the next local launch...",
            "stop": "Stopping the local run...",
        }
        self._begin_command(f"control-{name}", labels[name], action)


__all__ = ("FIND_LOADING", "FIND_PLACEHOLDER", "MonitorActions", "RESCAN_LABEL")
