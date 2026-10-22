"""Bilingual engine producers preserve evidence and guard every destructive dependency."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unicodedata
import unittest
from unittest.mock import MagicMock, Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import engine_launch_service as launch
from kaizen_components.manage import engine_service as engine, engine_templates as templates
from kaizen_components.savmi import catalogue
from kaizen_components.savmi.choice_contract import DOMAINS, OPTION_CHOICES, PROMPT_CHOICES
from kaizen_components.savmi.choice_translation import normalize_options
from kaizen_components.savmi.contract import LEAVES


LEAF = SimpleNamespace(family="manage", area="engines", verb="reprose")
OPAQUE = "provider bytes {literal} --ayuda ñ"


class RecoveryError(ValueError):
    """A recovery refusal that carries the action it requires, which the engine reads by name."""

    required_action: str | None


class EngineMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def denial(self, callback, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            callback(*args, **kwargs)
        return caught.exception

    def test_missing_campaign_english_equivalence_and_spanish_flags(self):
        for language in ("english", "spanish"):
            with catalogue.using_language(language):
                denied = self.denial(engine._engine_campaign, LEAF, "", "--campaign")
                self.assertEqual(denied.code, "DENIED_ENGINE_CAMPAIGN")
                self.assertEqual(str(denied), denied.code)
                self.assertEqual(denied.fields["leaf"], "manage engines reprose")
                self.assertIn(catalogue.word("flag.campaign"), denied.fields["required_action"])
                self.assertIn(catalogue.word("flag.list_campaigns"), denied.fields["required_action"])
                if language == "english":
                    self.assertEqual(denied.fields["message"], "campaign file not found: ")
                else:
                    self.assertEqual(denied.fields["message"], "no se encontró el archivo de campaña: ")

    def test_action_denial_keeps_canonical_available_and_selected(self):
        with catalogue.using_language("spanish"):
            denied = self.denial(engine._engine, LEAF, "reprose", {"--list_campaigns": True, "--stop": OPAQUE})
            self.assertEqual(denied.fields["selected"], ["--list_campaigns", "--stop"])
            self.assertEqual(denied.fields["available"], list(engine._ENGINE_ACTIONS))
            self.assertIn("--listar_campañas", denied.fields["message"])
            self.assertIn("--detener", denied.fields["required_action"])

    def test_declared_mode_values_normalize_before_original_validator(self):
        leaf = LEAVES[("manage", "engines", "reprose")]
        self.assertEqual(OPTION_CHOICES[(leaf.family, leaf.area, leaf.verb)]["--mode"], "engine_mode")
        self.assertEqual(DOMAINS["engine_mode"], ("file", "span"))
        with catalogue.using_language("spanish"):
            for human, canonical in (("archivo", "file"), ("fragmento", "span"), ("file", "file"), ("span", "span")):
                self.assertEqual(normalize_options(leaf, {"--mode": human})["--mode"], canonical)
            denied = self.denial(normalize_options, leaf, {"--mode": "fragment"})
            self.assertEqual(denied.code, "DENIED_FLAG_VALUE_INVALID")
            self.assertEqual(denied.fields["canonical_allowed"], ["file", "span"])

    def test_count_and_provider_refusals_keep_supplied_values(self):
        with catalogue.using_language("spanish"):
            count = self.denial(launch._positive_count, LEAF, {"--workers": OPAQUE}, "--workers")
            self.assertIn(repr(OPAQUE), count.fields["message"])
            self.assertIn("--trabajadores", count.fields["required_action"])
            provider = self.denial(launch._provider, LEAF, {"--provider": OPAQUE})
            self.assertIn(repr(OPAQUE), provider.fields["message"])
            self.assertIn("codex", provider.fields["required_action"])
            self.assertIn("claude", provider.fields["required_action"])

    def test_unavailable_language_uses_reference_without_hiding_denial(self):
        with patch.object(catalogue, "word", side_effect=RuntimeError("pack unavailable")):
            denied = self.denial(launch._positive_count, LEAF, {"--workers": "zero"}, "--workers")
        self.assertEqual(denied.code, "DENIED_ENGINE_WORKERS")
        self.assertEqual(denied.fields["message"], "--workers must be a positive integer, not 'zero'")

    def test_recovery_preserves_explicit_empty_or_none_action(self):
        from kaizen_components.reprose_engine.controllers import launcher
        for supplied in (None, "", OPAQUE):
            error = RecoveryError(OPAQUE)
            error.required_action = supplied
            with catalogue.using_language("spanish"), \
                    patch.object(engine, "_engine_campaign", return_value=(Path("campaign.json"), MagicMock(spec=Path))), \
                    patch.object(launcher, "check_recovery", side_effect=error):
                denied = self.denial(engine._engine_recover_launches, LEAF,
                                     {"--recover_launches": "campaign.json", "--dry_run": True})
                self.assertEqual(denied.fields["message"], OPAQUE)
                self.assertEqual(denied.fields["required_action"], supplied)

    def test_terminal_maps_follow_runtime_language_switches(self):
        reason = "cleanup-unproven"
        record = {"stop_reason": reason, "cleanup_problem": OPAQUE}
        for language, expected in (("english", "inspect cleanup_problem"), ("spanish", "inspecciona cleanup_problem"),
                                   ("english", "inspect cleanup_problem")):
            with catalogue.using_language(language):
                denied = self.denial(launch._check_terminal, LEAF, record)
                self.assertTrue(denied.fields["required_action"].startswith(expected))
                self.assertEqual(denied.fields["stop_reason"], reason)
                self.assertIs(denied.fields["result"], record)
                self.assertEqual(record, {"stop_reason": reason, "cleanup_problem": OPAQUE})

    def test_all_terminal_remedies_leave_machine_codes_unchanged(self):
        reasons = ("set-aside", "unregistered", "tool-hash-drift", "blocked", "interrupted", "runner-missing",
                   "controller-unavailable", "controller-paused", "controller-stopped", "file-limit", "run-failed",
                   "heartbeat-failed", "upkeep-failed", "cleanup-unproven", "end-unrecorded")
        with catalogue.using_language("spanish"):
            for reason in reasons:
                record = {"stop_reason": reason, "files_claimed": 1, "files_failed": 1}
                denied = self.denial(launch._check_terminal, LEAF, record)
                self.assertEqual(denied.code, "DENIED_ENGINE_CONTROLLER")
                self.assertIn(reason, denied.fields["message"])
                self.assertIs(denied.fields["result"], record)
                self.assertTrue(denied.fields["required_action"])

    def test_terminal_upstream_action_is_not_retranslated(self):
        with catalogue.using_language("spanish"):
            for reason in ("blocked", "lane-budget"):
                record = {"stop_reason": reason, "required_action": OPAQUE, "holders": []}
                denied = self.denial(launch._check_terminal, LEAF, record)
                self.assertEqual(denied.fields["required_action"], OPAQUE)
                self.assertIs(denied.fields["result"], record)

    def test_lane_budget_formats_numbers_and_keeps_holder_identity(self):
        holders = [{"owner": OPAQUE, "workers": 2}]
        record = {"stop_reason": "lane-budget", "requested": 5, "available": 1, "budget": 3, "holders": holders}
        with catalogue.using_language("spanish"):
            denied = self.denial(launch._check_terminal, LEAF, record)
            self.assertIn(OPAQUE + " x2", denied.fields["message"])
            self.assertIn("--trabajadores 1", denied.fields["required_action"])
            self.assertIs(denied.fields["holders"], holders)
            self.assertIn("reprose_engine.max_total_workers", denied.fields["required_action"])

    def preflight(self, *, drift=None, row=None):
        """Run the preflight on a campaign whose ID it reads, whose drift check raises ``drift`` when given, and
        whose campaign database row is ``row``."""

        with patch.object(launch.campaign_layout, 'work_folder', return_value=Path('fixture')), \
                patch.object(launch.campaign_layout, 'campaign_id', return_value='202609291200_fixture'), \
                patch.object(launch.cooperative_loop, 'load_or_drift', side_effect=drift), \
                patch.object(launch.campaign_rows, 'get', return_value=row) as read:
            result = launch._preflight(LEAF, Path('fixture/campaign.json'))
        return result, read

    def test_a_completed_controller_stop_or_a_registered_campaign_passes_preflight(self):
        result, read = self.preflight(drift=launch.cooperative_loop_steps.ControllerStop("complete"))
        self.assertIsNone(result)
        read.assert_not_called()
        result, read = self.preflight(row={"campaign_id": "202609291200_fixture", "stage": "authoring"})
        self.assertIsNone(result)
        read.assert_called_once_with("202609291200_fixture")

    def test_preflight_refuses_a_campaign_the_database_does_not_hold(self):
        with catalogue.using_language("spanish"):
            denied = self.denial(self.preflight)
        self.assertEqual(denied.code, "DENIED_ENGINE_CONTROLLER")
        self.assertEqual(denied.fields["stop_reason"], "unregistered")
        self.assertEqual(denied.fields["result"]["campaign_id"], "202609291200_fixture")
        self.assertIn("--listar_campañas", denied.fields["required_action"])

    def test_set_aside_remedy_uses_campaign_namespace_tokens(self):
        with catalogue.using_language("spanish"):
            denied = self.denial(launch._check_terminal, LEAF, {"stop_reason": "set-aside"})
            action = denied.fields["required_action"]
            for key in ("campaign.flag.campaign", "campaign.command.reprocess", "campaign.flag.rel",
                        "campaign.flag.apply"):
                self.assertIn(catalogue.word(key), action)
            self.assertIn("-m kaizen_components.reprose_engine.campaign.campaign_commands", action)
            self.assertIn('"<campaign.json>"', action)

    def test_unknown_terminal_reason_and_success_conditions(self):
        with catalogue.using_language("spanish"):
            absent = self.denial(launch._check_terminal, LEAF, {})
            self.assertIn("resultado desconocido", absent.fields["message"])
            self.assertIsNone(absent.fields["stop_reason"])
            supplied = self.denial(launch._check_terminal, LEAF, {"stop_reason": OPAQUE})
            self.assertIn(OPAQUE, supplied.fields["message"])
            for record in ({"stop_reason": "complete"}, {"stop_reason": "stop-requested"},
                           {"stop_reason": "file-limit", "files_claimed": 1, "files_failed": 0}):
                self.assertIsNone(launch._check_terminal(LEAF, record))
            failed = self.denial(launch._check_terminal, LEAF,
                                 {"stop_reason": "file-limit", "files_claimed": 1, "files_failed": 1})
            self.assertEqual(failed.fields["stop_reason"], "file-limit")

    def deletion(self, language, answer, *, live=0):
        import shutil
        import sys
        from kaizen_components import paths
        from kaizen_components.reprose_engine import campaign_layout
        from kaizen_components.reprose_engine.database import campaigns

        folder, work = MagicMock(spec=Path), MagicMock(spec=Path)
        folder.exists.return_value = True
        folder.is_dir.return_value = True
        folder.rglob.return_value = []
        pair = SimpleNamespace(campaign_folder=folder, work_folder=work)
        stream, prompt = io.StringIO(answer), io.StringIO()
        with ExitStack() as stack:
            stack.enter_context(catalogue.using_language(language))
            stack.enter_context(patch.object(engine, "_engine_registered", return_value={"name": OPAQUE}))
            stack.enter_context(patch.object(engine, "_live_controllers", return_value=live))
            stack.enter_context(patch.object(campaign_layout, "pair_for", return_value=pair))
            stack.enter_context(patch.object(campaign_layout, "require_campaign_folder"))
            stack.enter_context(patch.object(paths, "stored_path", side_effect=lambda value: "folder" if value is folder else "work"))
            remove = stack.enter_context(patch.object(shutil, "rmtree"))
            record = stack.enter_context(patch.object(campaigns, "delete", return_value={"tasks_removed": 2}))
            stack.enter_context(patch.object(sys, "stdin", stream))
            stack.enter_context(redirect_stderr(prompt))
            try:
                result = engine._engine_delete(LEAF, {"--delete_campaign": "campaign-id"})
            except KaizenDenied as error:
                result = error
        return result, prompt.getvalue(), remove, record, stream.tell()

    def test_confirmation_has_real_domain_and_only_exact_active_affirmatives(self):
        self.assertEqual(PROMPT_CHOICES[("manage", "engines", "reprose", "delete_campaign")], "engine_confirmation")
        self.assertEqual(DOMAINS["engine_confirmation"], ("yes", "no"))
        for language, answers in (("english", ("yes", " YES ")),
                                  ("spanish", ("yes", "sí", " SÍ ", unicodedata.normalize("NFD", "sí")))):
            for answer in answers:
                result, prompt, remove, record, _ = self.deletion(language, answer + "\n")
                assert isinstance(result, dict), result
                self.assertEqual(result["status"], "DELETED")
                self.assertEqual((result["campaign_id"], result["tasks_removed"]), ("campaign-id", 2))
                self.assertIn("yes", prompt)
                if language == "spanish":
                    self.assertIn("sí o yes", prompt)
                remove.assert_called_once()
                record.assert_called_once_with("campaign-id")

    def test_confirmation_refuses_empty_negative_prefix_and_wrong_language(self):
        for language in ("english", "spanish"):
            for answer in ("", "no", "n", "y", "s", "si", "yes please", "sí ahora"):
                result, prompt, remove, record, _ = self.deletion(language, answer + "\n")
                assert isinstance(result, KaizenDenied)
                self.assertEqual(result.code, "DENIED_ENGINE_DELETE_NOT_CONFIRMED")
                remove.assert_not_called()
                record.assert_not_called()
                self.assertIn(OPAQUE, prompt)
        result, _, remove, record, _ = self.deletion("english", "sí\n")
        self.assertIsInstance(result, KaizenDenied)
        remove.assert_not_called()
        record.assert_not_called()

    def test_live_campaign_guard_remains_before_prompt_and_input(self):
        result, prompt, remove, record, position = self.deletion("spanish", "sí\n", live=1)
        assert isinstance(result, KaizenDenied)
        self.assertEqual(result.code, "DENIED_ENGINE_CAMPAIGN_LIVE")
        self.assertEqual((prompt, position), ("", 0))
        remove.assert_not_called()
        record.assert_not_called()

    def test_listing_translates_labels_and_preserves_json_data(self):
        rows = [{"id": OPAQUE, "name": OPAQUE, "skill": "cpp", "campaign_folder": "c", "work_folder": "w",
                 "missing": True, "registered": True, "stage": "authoring",
                 "tasks": {"ready": 2, "claimed": 1, "done": 3, "set_aside": 1, "skipped": 0}}]
        with catalogue.using_language("spanish"):
            encoded = engine._engine_listing(rows, {"--output_json": True}, warnings=[OPAQUE])
            self.assertIs(encoded["campaigns"], rows)
            self.assertEqual(encoded["warnings"], [OPAQUE])
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err), patch("sys.stdin.isatty", return_value=False):
                result = engine._engine_listing(rows, {}, warnings=[OPAQUE])
            self.assertIn("nombre=" + OPAQUE, out.getvalue())
            self.assertIn("etapa=authoring  tareas=3/7 terminadas (2 listas, 1 reclamadas, 1 apartadas, 0 omitidas)",
                          out.getvalue())
            self.assertIn("[no encontrado]", out.getvalue())
            self.assertIn(OPAQUE, err.getvalue())
            self.assertEqual(result["message"], "se muestran 1 de 1 campañas")

    def test_template_exception_preserves_upstream_bytes(self):
        from kaizen_components.reprose_engine.classification import catalog
        with catalogue.using_language("spanish"), patch.object(catalog, "load_catalog", side_effect=ValueError(OPAQUE)):
            denied = self.denial(templates.dispatch, "--list_templates", {})
            self.assertEqual(denied.fields["message"], OPAQUE)
            self.assertIn("--validar_plantillas", denied.fields["required_action"])

    def test_template_preview_command_uses_active_flags_and_keeps_evidence(self):
        from kaizen_components.reprose_engine.classification import catalog, comparison
        config = MagicMock(spec=Path)
        config.resolve.return_value = Path("campaign.json")
        evidence = {"complete": True, "preview_sha256": "a" * 64, "opaque": OPAQUE, "_ownership": object(), "_catalog": object()}
        with catalogue.using_language("spanish"), patch.object(catalog, "load_catalog", return_value=object()), \
                patch.object(templates, "resolve_declared_path", return_value=config), \
                patch.object(templates.campaign_layout, "config_for", return_value=config), \
                patch.object(comparison, "preview", return_value=evidence):
            result = templates.dispatch("--preview_templates", {"--preview_templates": OPAQUE})
            self.assertEqual(result["opaque"], OPAQUE)
            self.assertIn("kaizen.py gestionar motores reprose", result["next_command"])
            for key in ("flag.activate_templates", "flag.preview_sha256", "flag.output_json"):
                self.assertIn(catalogue.word(key), result["next_command"])
            self.assertIn("a" * 64, result["next_command"])

    def test_launch_preview_only_calls_mocked_dependencies(self):
        selected = SimpleNamespace(controller_model="model-id", controller_effort="high", runner_model="runner-id", runner_effort="low")
        settings = SimpleNamespace(require_provider=Mock(return_value=selected), max_total_workers=8)
        rows = [{"log": OPAQUE}]
        with catalogue.using_language("spanish"), patch.object(launch, "_engine_campaign", return_value=(Path("campaign.json"), None)), \
                patch.object(launch, "_provider", return_value=("codex", {"evidence": "explicit --provider"})), \
                patch.object(launch, "_engine_named", return_value={"campaign_id": "id"}), \
                patch.object(launch, "_preflight"), patch.object(launch.settings, "load_settings", return_value=settings), \
                patch.object(launch.settings, "resolve_workers", return_value=2), \
                patch.object(launch.launcher, "admit_controller", side_effect=AssertionError("preview must not admit")), \
                patch.object(launch.launcher, "launch", return_value=rows) as start:
            result = launch.join(LEAF, {"--campaign": "campaign.json", "--dry_run": True})
            self.assertEqual(result["status"], "PREVIEW")
            self.assertEqual(result["provider"], "codex")
            self.assertEqual(result["evidence"], "explicit --provider")
            self.assertEqual(result["controller_model"], "model-id")
            self.assertIs(result["controllers"], rows)
            self.assertEqual(result["controller_readiness"], "no se intentó")
            self.assertTrue(result["message"].startswith("vista previa de 1"))
            self.assertTrue(start.call_args.kwargs["dry_run"])

    def test_startup_evidence_keeps_denial_code_not_localized_fields(self):
        from kaizen_components.reprose_engine.controllers import launcher_binding
        with catalogue.using_language("spanish"):
            denied = self.denial(launch._provider, LEAF, {"--provider": "invalid"})
            output = io.StringIO()
            with redirect_stderr(output):
                launcher_binding.record_refusal({"token": OPAQUE}, denied)
            result = json.loads(output.getvalue())
            self.assertEqual(result["message"], "DENIED_ENGINE_PROVIDER")
            self.assertEqual(result["launcher_binding"], {"token": OPAQUE})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.manage.engine_service", "kaizen_components.manage.engine_launch_service",
                 "kaizen_components.manage.engine_templates", "kaizen_components.savmi.choice_contract"],
}
