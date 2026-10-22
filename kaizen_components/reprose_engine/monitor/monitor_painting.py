"""Refresh and paint a Reprose monitor window without owning its widget layout."""

from __future__ import annotations

from datetime import datetime
from typing import Any, TYPE_CHECKING
from typing import Mapping

from kaizen_components.paths import shown_error
from .group_progress import GroupController
from .monitor_projection_rows import Presentation
from .monitor_projection import ai_controller_view
from .monitor_projection import build_presentation
from .monitor_projection_rows import controller_activity
from .monitor_projection_rows import control_availability
from .monitor_projection_rows import display_state
from .monitor_projection_rows import MONITOR_TEXT
from .monitor_projection import settings_text
from .monitor_spans import SpanProgress, span_progress
from .monitor_projection_rows import status_kind
from .monitor_observer import ObservationResult
from .monitor_styles import footer_colour
from .monitor_styles import stylesheet
from .monitor_theme import _gui_palette
from .monitor_widgets import selected_detail
from .monitor_widgets import set_label
from .monitor_widgets import sync_plain_text
from .monitor_widgets import sync_rows

if TYPE_CHECKING:
    from kaizen_components.reprose_engine.monitor.monitor_window_shared import ProgressWindowShared
else:
    ProgressWindowShared = object


class MonitorPainting(ProgressWindowShared):
    """Project fresh durable state onto the widgets supplied by ``ProgressWindow``."""

    reader: Any
    controller: Any
    _action_notice: str | None
    _discovery_notice: str | None
    _runner_notice: str | None

    def refresh(self) -> None:
        if self._closing:
            return
        if self.reader is None or self.controller is None:
            self._paint_empty()
            return
        if self._observer.busy:
            return
        try:
            sequence = self._observer.request(self.reader, self.controller)
        except BaseException as exc:  # noqa: BLE001 - admission failure must be visible
            self._paint_refresh_failure(
                RuntimeError(f"monitor observation was not started: {shown_error(exc)}"),
                self._last_action_state,
                controls_uncertain=True,
            )
            return
        if sequence is None:
            self._paint_refresh_failure(
                RuntimeError("monitor observation worker is stopped"),
                self._last_action_state,
                controls_uncertain=True,
            )

    def _observation_finished(self, result: ObservationResult) -> None:
        if (
            self._closing
            or result.generation != self._observer.generation
            or result.reader is not self.reader
            or result.controller is not self.controller
        ):
            return
        if result.sequence != self._observer.sequence:
            self._paint_refresh_pending()
            return
        if result.runner_validation_attempted:
            self._runner_notice = (
                str(result.runner_error) if result.runner_error is not None else None
            )
        if result.error is not None:
            action_state = dict(result.action_state)
            self._paint_refresh_failure(
                result.error,
                action_state,
                controls_uncertain=result.failed_stage == "controller" or not action_state,
            )
            return
        try:
            self._paint_sample(
                result.snapshot,
                result.action_state,
                controls_current=True,
            )
        except Exception as exc:
            self._paint_refresh_failure(exc, result.action_state)

    def _paint_sample(
        self,
        snapshot: Any,
        action_state: Mapping[str, Any],
        *,
        controls_current: bool = True,
    ) -> None:
        self._last_action_state = dict(action_state)
        presentation = build_presentation(
            snapshot, action_state, root_text=self._root_text()
        )
        if presentation.read_ok:
            self._last_good_at = datetime.now()
            self._last_presentation = presentation
        self._paint_campaign(presentation)
        observed = display_state(snapshot, action_state)
        self._paint_settings(observed)
        self._paint_ai_controller(observed)
        self._paint_buttons(
            action_state,
            presentation.read_ok and controls_current,
            uncertain=not controls_current,
        )
        self._paint_message(snapshot, presentation)

    def _paint_campaign(self, view: Presentation) -> None:
        self._last_status_kind = view.status_kind
        set_label(self.subtitle, view.subtitle)
        set_label(self.progress_text, view.progress_text)
        self.progress.setMaximum(view.progress_maximum)
        self.progress.setValue(view.progress_value)
        self._paint_spans(view.spans)
        for widget, value in zip(self.metric_values, view.metrics):
            set_label(widget, value)
        set_label(self.status_badge, MONITOR_TEXT["scheduler_status"].format(status=view.status))
        self._last_data_kind = view.data_kind
        if view.data_status == "ok":
            self.data_badge.hide()
        else:
            set_label(self.data_badge, f"Monitor data: {view.data_status}")
            self.data_badge.show()
        self._last_controller_kind = view.last_controller_kind
        if view.last_controller_status:
            controller = f" ({view.last_controller_id})" if view.last_controller_id else ""
            set_label(
                self.controller_badge,
                MONITOR_TEXT["last_scheduler"].format(controller=controller, status=view.last_controller_status),
            )
            self.controller_badge.show()
        else:
            self.controller_badge.hide()
        set_label(self.freshness_badge, view.freshness_text)
        set_label(self.current_text, f"Current work: {view.current_file}")
        set_label(self.phase_text, view.phase_text)
        set_label(self.counts_text, view.counts_text)
        set_label(self.activity_text, view.activity_text)
        sync_rows(self.claims, view.claims)
        sync_rows(self.recent, view.completions)
        changed = sync_rows(self.outcomes, view.outcomes)
        first = self.outcomes.topLevelItem(0)
        if changed and view.outcomes and first is not None and not self.outcomes.selectedItems():
            self.outcomes.setCurrentItem(first)
        self._show_outcome_detail()
        sync_plain_text(self.events, "\n".join(view.event_lines), follow_tail=True)
        sync_plain_text(self.diagnostics, view.diagnostics)
        work_label = "Work"
        if view.claims_truncated:
            work_label += f" [{len(view.claims)}/{view.active_claim_count} claims]"
        self.tabs.setTabText(self.work_tab_index, work_label)
        suffix = f" ({view.attention_count})" if view.attention_count else ""
        if view.outcomes_truncated:
            suffix += f" [{len(view.outcomes)}/{view.outcome_count}]"
        self.tabs.setTabText(self.outcomes_tab_index, f"Outcomes{suffix}")
        self._paint_status()

    def _paint_spans(self, spans: SpanProgress) -> None:
        set_label(self.span_text, spans.text)
        self.span_text.setToolTip(spans.detail)
        self.span_progress.setMaximum(spans.maximum)
        self.span_progress.setValue(spans.value)
        self.span_progress.setToolTip(spans.detail)
        self.span_progress.setVisible(spans.known)

    def _show_outcome_detail(self) -> None:
        sync_plain_text(self.outcome_detail, selected_detail(self.outcomes))

    def _paint_settings(self, observed: Mapping[str, Any]) -> None:
        monitor = {
            "refresh_ms": self.refresh_ms,
            "history_limit": getattr(self.reader, "recent_limit", self._engine_settings.history_limit),
            "workers": getattr(self.controller, "workers", None),
            "task_timeout_seconds": getattr(self.controller, "task_timeout", None),
        }
        sync_plain_text(self.settings_view, settings_text(self._engine_settings, observed, monitor))

    def _paint_ai_controller(self, observed: Mapping[str, Any], *, current: bool = True) -> None:
        view = ai_controller_view(observed, self._engine_settings, current=current)
        self._last_ai_kind = view.kind
        set_label(self.ai_controller_badge, view.text)
        self.ai_controller_badge.setToolTip(view.detail)
        self.ai_controller_badge.setStyleSheet(
            f"color: {footer_colour(_gui_palette(self.theme_name), view.kind)};"
        )

    def _paint_buttons(
        self,
        state: Mapping[str, Any],
        read_ok: bool,
        *,
        uncertain: bool = False,
    ) -> None:
        controllable = getattr(self.controller, "runner_command", None) is not None
        if uncertain:
            for button, enabled in (
                (self.run_button, False),
                (self.pause_button, controllable),
                (self.resume_button, False),
                (self.stop_button, controllable),
            ):
                button.setEnabled(enabled)
            self.found_campaigns.setEnabled(True)
            self.open_button.setEnabled(True)
            return
        available = control_availability(
            state, controllable=controllable, read_ok=read_ok
        )
        for button, enabled in (
            (self.run_button, available.run),
            (self.pause_button, available.pause),
            (self.resume_button, available.resume),
            (self.stop_button, available.stop),
        ):
            button.setEnabled(enabled)
        self.found_campaigns.setEnabled(available.switch_campaign)
        self.open_button.setEnabled(available.switch_campaign)

    def _paint_message(self, snapshot: Any, view: Presentation) -> None:
        data_warnings = tuple(getattr(snapshot, "warnings", ()))
        if self._action_notice:
            context = []
            if snapshot.errors:
                context.append(f"Read issue: {snapshot.errors[0]}")
            if data_warnings:
                context.append(f"Data warning: {data_warnings[0]}")
            suffix = f" | {' | '.join(context)}" if context else ""
            self._set_footer(f"{self._action_notice}{suffix}", "danger")
        elif snapshot.errors:
            extra = len(snapshot.errors) - 1
            suffix = f" (+{extra} more; see Outcomes)" if extra else ""
            self._set_footer(f"Read issue: {snapshot.errors[0]}{suffix}", "danger")
        elif data_warnings:
            self._set_footer(
                f"Data-health warning: {data_warnings[0]}", "warning"
            )
        elif self._discovery_notice:
            self._set_footer(self._discovery_notice, "warning")
        elif self._runner_notice:
            self._set_footer(self._runner_notice, "warning")
        elif isinstance(self.controller, GroupController) and len(self.controller.roots) > 1:
            self._set_footer(
                "Campaign group is read-only. Open one campaign to use execution controls."
            )
        elif getattr(self.controller, "runner_command", None) is None:
            self._set_footer("Monitor-only mode; execution controls are disabled.")
        else:
            self._set_footer(f"Updated {datetime.now().strftime('%H:%M:%S')}", "success")

    def _paint_failure_activity(self, state: Mapping[str, Any] | None) -> None:
        """Refresh controller facts without making retained campaign totals current."""

        unknown = MONITOR_TEXT["unavailable_activity"]
        if state is None:
            metrics, claims = (unknown, unknown, unknown), ()
            current_file = phase = activity_time = unknown
            spans = SpanProgress()
        else:
            activity = controller_activity(state)
            metrics, claims = activity.metrics, activity.claims
            current_file = activity.current_file
            phase = str(state.get("phase") or "-")
            activity_time = str(state.get("last_activity") or "-")
            spans = span_progress(state)
        for widget, value in zip(self.metric_values[2:5], metrics):
            set_label(widget, value)
        sync_rows(self.claims, claims)
        set_label(self.current_text, MONITOR_TEXT["current_work"].format(work=current_file))
        set_label(self.phase_text, MONITOR_TEXT["current_phase"].format(phase=phase))
        set_label(self.activity_text, MONITOR_TEXT["current_activity"].format(activity=activity_time))
        self._paint_spans(spans)
        self._paint_ai_controller(state or {}, current=state is not None)
        if self._last_presentation is not None:
            set_label(self.progress_text, MONITOR_TEXT["last_known_progress"].format(
                progress=self._last_presentation.progress_text,
            ))

    def _paint_refresh_failure(
        self,
        error: Exception,
        action_state: Mapping[str, Any],
        *,
        controls_uncertain: bool = False,
    ) -> None:
        controls_uncertain = controls_uncertain or not action_state
        if not controls_uncertain:
            self._last_action_state = dict(action_state)
        self._paint_failure_activity(None if controls_uncertain else action_state)
        if controls_uncertain:
            previous = self._last_presentation.status if self._last_presentation else "unknown"
            self._last_status_kind = "danger"
            set_label(self.status_badge, MONITOR_TEXT["scheduler_unavailable"])
            self.status_badge.setToolTip(MONITOR_TEXT["scheduler_snapshot_failed"].format(status=previous))
        else:
            current = action_state.get("status")
            if isinstance(current, str) and current:
                self._last_status_kind = status_kind(current)
                set_label(self.status_badge, MONITOR_TEXT["scheduler_local"].format(status=current))
                self.status_badge.setToolTip(MONITOR_TEXT["scheduler_local_detail"])
        self._last_data_kind = "danger"
        set_label(self.data_badge, "Monitor data: read-error")
        self.data_badge.show()
        if self._last_presentation is None:
            self._last_controller_kind = "muted"
            self.controller_badge.hide()
        stamp = self._last_good_at.strftime("%H:%M:%S") if self._last_good_at else "never"
        set_label(self.freshness_badge, f"Read failed; last good sample: {stamp}")
        self._paint_status()
        self._paint_buttons(
            action_state, False, uncertain=controls_uncertain
        )
        message = f"Monitor refresh failed: {error}"
        if self._action_notice:
            message = f"{self._action_notice} | {message}"
        self._set_footer(message, "danger")

    def _paint_refresh_pending(self) -> None:
        """Mark retained widgets as last-known while a newer observation is pending."""

        self._paint_ai_controller({}, current=False)
        stamp = self._last_good_at.strftime("%H:%M:%S") if self._last_good_at else "never"
        self._last_data_kind = "warning"
        set_label(self.data_badge, "Monitor data: refresh-pending")
        self.data_badge.show()
        set_label(self.freshness_badge, f"Refresh pending; last good sample: {stamp}")
        self._paint_status()
        self._paint_buttons(self._last_action_state, False, uncertain=True)
        if not self._action_notice:
            self._set_footer(
                "A newer refresh is pending; displayed campaign data is last-known.",
                "warning",
            )

    def _paint_empty(self) -> None:
        self._last_presentation = None
        self._last_status_kind = "muted"
        self._last_data_kind = "muted"
        set_label(self.subtitle, "No campaign open")
        set_label(self.progress_text, "Recorded completions 0 of 0")
        self.progress.setMaximum(1)
        self.progress.setValue(0)
        self._paint_spans(SpanProgress())
        for widget in self.metric_values:
            set_label(widget, "-")
        for widget, value in (
            (self.status_badge, MONITOR_TEXT["scheduler_status"].format(status="no campaign")),
            (self.freshness_badge, "activity time unavailable"),
            (self.current_text, "Current work: -"),
            (self.phase_text, "Phase: -"),
            (self.counts_text, "Task counts: -"),
            (self.activity_text, "Last activity: -"),
        ):
            set_label(widget, value)
        for widget in (self.status_badge, self.data_badge, self.controller_badge):
            widget.setToolTip("")
        sync_rows(self.claims, ())
        sync_rows(self.recent, ())
        sync_rows(self.outcomes, ())
        sync_plain_text(self.outcome_detail, "")
        sync_plain_text(self.events, "")
        sync_plain_text(self.diagnostics, "")
        self._paint_settings({})
        self._paint_ai_controller({}, current=False)
        self._last_controller_kind = "muted"
        self.data_badge.hide()
        self.controller_badge.hide()
        self.tabs.setTabText(self.work_tab_index, "Work")
        self.tabs.setTabText(self.outcomes_tab_index, "Outcomes")
        self._paint_status()
        self._paint_buttons({}, False)
        if self._discovery_notice:
            self._set_footer(self._discovery_notice, "warning")
        else:
            self._set_footer("No campaign is open. Choose Open campaign to watch one.")

    def _paint_switching(self) -> None:
        self._last_presentation = None
        self._last_good_at = None
        self._last_action_state = {}
        self._paint_empty()
        set_label(self.subtitle, self._root_text())
        set_label(self.progress_text, "Reading selected campaign...")
        set_label(self.status_badge, MONITOR_TEXT["scheduler_status"].format(status="loading"))
        self._set_footer("Reading the selected campaign.")

    def _apply_theme(self) -> None:
        self.setStyleSheet(stylesheet(_gui_palette(self.theme_name)))
        self._paint_status()
        self._paint_footer()

    def _toggle_theme(self, dark: bool) -> None:
        self.theme_name = "dark" if dark else "light"
        self._apply_theme()

    def _paint_status(self) -> None:
        palette = _gui_palette(self.theme_name)
        for widget, kind in (
            (self.status_badge, self._last_status_kind),
            (self.data_badge, self._last_data_kind),
            (self.controller_badge, self._last_controller_kind),
            (self.ai_controller_badge, self._last_ai_kind),
        ):
            widget.setStyleSheet(f"color: {footer_colour(palette, kind)};")

    def _paint_footer(self) -> None:
        palette = _gui_palette(self.theme_name)
        self.footer.setStyleSheet(
            f"color: {footer_colour(palette, self._footer_kind)};"
        )

    def _set_footer(self, text: str, kind: str = "muted") -> None:
        self._footer_kind = kind
        visible = text if len(text) <= 500 else f"{text[:497]}..."
        self.footer.setText(visible)
        self.footer.setToolTip(visible)
        self._paint_footer()


__all__ = ("MonitorPainting",)
