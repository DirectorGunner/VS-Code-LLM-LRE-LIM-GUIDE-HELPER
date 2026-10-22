"""Campaign human displays preserve canonical exception and retained evidence contracts."""
from contextlib import redirect_stderr, redirect_stdout
import ast
import builtins
import importlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock, patch

from kaizen_components.reprose_engine import campaign_layout, serialization
from kaizen_components.reprose_engine.campaign import campaign_commands as cli
from kaizen_components.reprose_engine.campaign import message_display as display
from kaizen_components.reprose_engine.campaign import reprocessing, reprocessing_text, submission
from kaizen_components.reprose_engine.campaign.configuration import PipelineError
from kaizen_components.reprose_engine.database.campaigns import CampaignRefused
from kaizen_components.reprose_engine.database.connection import DatabaseError
from kaizen_components.savmi import catalogue
from kaizen_components import message_display as shared_display
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.manage import engine_service as engine, engine_launch_service as launch


OPAQUE = "archivo ñ {raw} --help --ayuda"
PREFIX = "campaign.message."
LEAF = SimpleNamespace(family="manage", area="engines", verb="reprose")
HELD = "cannot_reprocess_a_file_a_worker_holds_rel"


class CampaignMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def capture(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_every_canonical_exception_preserves_type_args_and_english_display(self):
        for key, (template, fields) in display.MESSAGES.items():
            values = {field: OPAQUE + ":" + field for field in fields}
            with self.subTest(key=key):
                error = display.exception(PipelineError, key, **values)
                expected = template.format(**values)
                self.assertIs(type(error), PipelineError)
                self.assertEqual((error.args, str(error)), ((expected,), expected))
                self.assertEqual(display.render_error(error), expected)
                with catalogue.using_language("spanish"):
                    translated = display.render_error(error)
                    self.assertNotEqual(translated, expected)
                    for value in values.values():
                        self.assertIn(value, translated)
                    self.assertEqual((error.args, str(error)), ((expected,), expected))

    def test_runtime_switch_after_construction_keeps_canonical_refusal(self):
        key = "a_finished_file_needs_its_completion_sha256"
        error = reprocessing.failure(key)
        expected = reprocessing_text.text(key)
        evidence = serialization.canonical_bytes({"message": str(error), "rel": OPAQUE})
        with catalogue.using_language("spanish"):
            translated = display.render_error(error)
            for value in ("archivo terminado", "--sha256-de-finalización", "registro de finalización"):
                self.assertIn(value, translated)
            self.assertNotIn("--completion-sha256", translated)
            self.assertEqual(serialization.canonical_bytes({"message": str(error), "rel": OPAQUE}), evidence)
        self.assertEqual(display.render_error(error), expected)

    def test_each_capture_formats_once_in_source_order(self):
        calls = []
        class Changing:
            def __init__(self, name):
                self.name = name
            def __format__(self, spec):
                calls.append((self.name, spec))
                return f"{self.name}:{len(calls)} {OPAQUE}"
            def __str__(self):
                raise AssertionError("default formatting must retain __format__ semantics")
        error = display.exception(PipelineError, PREFIX + "submission.report_write",
                                  target=Changing("target"), exc=Changing("cause"))
        self.assertEqual(calls, [("target", ""), ("cause", "")])
        expected = str(error)
        for language in ("english", "spanish", "english"):
            with catalogue.using_language(language):
                rendered = display.render_error(error)
                self.assertIn("target:1", rendered)
                self.assertIn("cause:2", rendered)
                self.assertEqual(str(error), expected)
        self.assertEqual(calls, [("target", ""), ("cause", "")])

    def test_unknown_keys_and_inexact_capture_sets_refuse(self):
        with self.assertRaises(KeyError):
            display.exception(PipelineError, PREFIX + "unreviewed", rel=OPAQUE)
        key = PREFIX + "submission.source_outside"
        for values in ({}, {"rell": OPAQUE}, {"rel": OPAQUE, "extra": OPAQUE}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                display.exception(PipelineError, key, **values)
        with self.assertRaises(KeyError):
            reprocessing.failure("not_a_declared_reprocessing_message")

    def test_custom_map_values_remain_opaque_in_both_languages(self):
        for template in ("Relation active: {rel}", "No captures", "{rel} / {rel}"):
            with patch.dict(reprocessing_text.TEXT, {HELD: template}):
                error = reprocessing.failure(HELD, rel=OPAQUE)
            self.assertFalse(hasattr(error, "_kaizen_message"))
            for language in ("english", "spanish"):
                with catalogue.using_language(language):
                    self.assertEqual(display.render_error(error), template.format(rel=OPAQUE))
                    self.assertEqual(error.args, (template.format(rel=OPAQUE),))

    def test_custom_map_preserves_unused_capture_formatting_semantics(self):
        value = Mock()
        value.__format__ = Mock(side_effect=AssertionError("unused capture formatted"))
        with patch.dict(reprocessing_text.TEXT, {HELD: "custom refusal"}):
            self.assertEqual(str(reprocessing.failure(HELD, rel=value)), "custom refusal")
        value.__format__.assert_not_called()

    def test_replacing_the_map_object_retains_current_custom_text(self):
        replacement = {**reprocessing_text.TEXT, HELD: "Current replacement: {rel}"}
        with patch.object(reprocessing_text, "TEXT", replacement):
            error = reprocessing.failure(HELD, rel=OPAQUE)
        with catalogue.using_language("spanish"):
            self.assertEqual(display.render_error(error), "Current replacement: " + OPAQUE)

    def test_reprocessing_factory_covers_only_the_declared_raised_messages(self):
        excluded = {"exact_current_completion_record_digest", "inspect_a_file_apply_returns_it_to_ready",
                    "return_the_file_to_ready_never_launch_a_runner"}
        self.assertEqual(set(reprocessing_text.TEXT) - set(reprocessing.MESSAGE_KEYS), excluded)
        self.assertEqual(len(reprocessing.MESSAGE_KEYS), 8)
        for old, key in reprocessing.MESSAGE_KEYS.items():
            template, fields = display.MESSAGES[key]
            self.assertEqual(template, reprocessing_text.TEXT[old])
            values = {field: OPAQUE for field in fields}
            self.assertEqual(str(reprocessing.failure(old, **values)), reprocessing_text.text(old, **values))

    def test_owned_labels_translate_and_unknown_labels_remain_opaque(self):
        for label, expected in (("patch submission", "parches"), ("semantic review", "revisión"), (OPAQUE, OPAQUE)):
            error = display.exception(PipelineError, PREFIX + "submission.input_outside", label=label, resolved=OPAQUE)
            with catalogue.using_language("spanish"):
                self.assertIn(expected, display.render_error(error))
            self.assertEqual(str(error), f"{label} must stay below the campaign root: {OPAQUE}")

    def test_helper_import_and_exception_creation_do_not_load_language(self):
        original = builtins.__import__
        def guarded(name, *args, **kwargs):
            if "savmi" in name or "configuration" in name:
                raise AssertionError(name)
            return original(name, *args, **kwargs)
        with patch.object(builtins, "__import__", side_effect=guarded):
            importlib.reload(display)
            error = display.exception(PipelineError, PREFIX + "submission.patch_order")
        self.assertEqual(str(error), "patches must be an ordered array")

    def test_opaque_upstream_exception_has_identical_json_and_stderr(self):
        with catalogue.using_language("spanish"), patch.object(cli, "load_campaign", side_effect=PipelineError(OPAQUE)):
            code, out, err = self.capture(["--campaign", "fixture", "status"])
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertEqual(json.loads(out)["error"], OPAQUE)
        self.assertEqual(err, "reprose: " + OPAQUE + "\n")

    def test_real_submission_schema_refusal_preserves_json(self):
        path = Mock()
        path.read_bytes.return_value = b'{"patches":{}}'
        with patch.object(cli, "load_campaign", return_value=object()), \
                patch.object(submission, "_prepare_source", return_value=object()), \
                patch.object(submission, "_campaign_input", return_value=path), \
                patch.object(submission, "_plain_file", return_value=path), \
                patch.object(submission, "_write_report") as publish:
            english = self.capture(["--campaign", "fixture", "verify", "--rel", OPAQUE, "--patches", "p"])
            with catalogue.using_language("spanish"):
                spanish = self.capture(
                    ["--campaña", "fixture", "verificar", "--ruta-relativa", OPAQUE, "--parches", "p"])
        self.assertEqual(english[:2], spanish[:2])
        self.assertEqual(json.loads(english[1])["error"], "patches must be an ordered array")
        self.assertNotEqual(english[2], spanish[2])
        publish.assert_not_called()

    def test_real_reprocessing_held_file_refuses_before_any_change(self):
        held = SimpleNamespace(state="claimed", task_id=7)
        campaign: Any = SimpleNamespace()
        with patch.object(reprocessing, "canonical_rel", return_value=OPAQUE), \
                patch.object(reprocessing.completion_catalog, "campaign_scope", return_value=("campaign-id", 0)), \
                patch.object(reprocessing.tasks, "find", return_value=held), \
                patch.object(reprocessing.tasks, "reprocess") as returned:
            with self.assertRaises(reprocessing.ReprocessingError) as refused:
                reprocessing.reprocess(campaign, OPAQUE, apply=True)
        returned.assert_not_called()
        self.assertEqual(str(refused.exception), "cannot reprocess a file a worker holds: " + OPAQUE)
        with catalogue.using_language("spanish"):
            self.assertIn(OPAQUE, display.render_error(refused.exception))
            self.assertNotEqual(display.render_error(refused.exception), str(refused.exception))

    def test_purge_refusal_keeps_the_database_message_in_both_languages(self):
        refusal = CampaignRefused(f"campaign {OPAQUE} has 2 unfinished task(s) and cannot be purged", "unfinished",
                                  {"campaign_id": OPAQUE, "unfinished": {"ready": 2}})
        with patch.object(cli.campaign_layout, "config_for", return_value=Path("fixture/campaign.json")), \
                patch.object(cli.campaign_layout, "campaign_id", return_value=OPAQUE), \
                patch.object(cli.campaign_rows, "purge", side_effect=refusal) as purge:
            english = self.capture(["--campaign", "fixture", "purge"])
            with catalogue.using_language("spanish"):
                spanish = self.capture(["--campaña", "fixture", "purgar"])
        self.assertEqual(english, spanish)
        self.assertEqual(english[0], cli.EXIT_ERROR)
        self.assertEqual(json.loads(english[1]),
                         {"schema_version": 1, "kind": "reprose-lean-error", "error": str(refusal)})
        self.assertEqual(english[2], "reprose: " + str(refusal) + "\n")
        self.assertEqual([call.args for call in purge.call_args_list], [(OPAQUE,), (OPAQUE,)])

    def test_purge_result_is_the_same_canonical_contract_in_both_languages(self):
        removed = {"campaign_id": "202609291200_fixture", "name": OPAQUE, "tasks_removed": 3}
        with patch.object(cli.campaign_layout, "config_for", return_value=Path("fixture/campaign.json")), \
                patch.object(cli.campaign_layout, "campaign_id", return_value="202609291200_fixture"), \
                patch.object(cli.campaign_rows, "purge", return_value=removed):
            english = self.capture(["--campaign", "fixture", "purge"])
            with catalogue.using_language("spanish"):
                spanish = self.capture(["--campaña", "fixture", "purgar"])
        self.assertEqual(english, spanish)
        self.assertEqual(english[0], 0)
        self.assertEqual(json.loads(english[1]), {"schema_version": 1, "kind": "reprose-campaign-purge", **removed})
        self.assertEqual(english[2], "")

    def test_purge_help_follows_the_language(self):
        shown = {}
        for language, argv in (("english", ["purge", "--help"]), ("spanish", ["purgar", "--ayuda"])):
            with self.subTest(language=language), catalogue.using_language(language):
                code, out, err = self.capture(argv)
                self.assertEqual((code, err), (0, ""))
                shown[language] = (" ".join(out.split()), " ".join(catalogue.word("campaign.help.purge").split()))
        for language, (output, help_text) in shown.items():
            self.assertIn(help_text, output)
        self.assertNotIn(shown["english"][1], shown["spanish"][0])

    def test_format_contract_rejects_unknown_dynamic_keys_and_capture_typos(self):
        from .test_catalogue_metadata import _campaign_message_consumers
        root = Path(display.__file__).resolve().parents[2]
        base = "reprose_engine/campaign/"
        names = ("message_display.py", "submission.py", "reprocessing.py")
        sources = {base + name: ast.parse((root / base / name).read_text(encoding="utf-8")) for name in names}
        def audit(trees):
            errors, consumers = [], []
            _campaign_message_consumers(trees, lambda *args: consumers.append(args), errors)
            return errors, consumers
        self.assertEqual(audit(sources)[0], [])
        path = base + "submission.py"
        report_write = "display_exception(PipelineError, 'campaign.message.submission.report_write', "
        for fragment in (
                "display_exception(PipelineError, selected_key)",
                "display_exception(PipelineError, 'campaign.message.unknown')",
                report_write + "target=target, excc=exc)",
                report_write + "**values)"):
            changed = dict(sources)
            changed[path] = ast.Module(body=sources[path].body + ast.parse(fragment).body, type_ignores=[])
            with self.subTest(fragment=fragment):
                self.assertTrue(audit(changed)[0])

    def test_nested_owned_messages_cross_both_factories_and_freeze_captures(self):
        inner = shared_display.exception(ValueError, 'runtime.savmi.planning.text_required', field=OPAQUE)
        campaign_error = display.exception(PipelineError, PREFIX + 'reprocessing.authority_unavailable', exc=inner)
        outer = shared_display.exception(ValueError, 'runtime.savmi.planning.text_type',
                                         field=shared_display.capture(campaign_error))
        canonical = str(outer)
        inner.args = ('later replacement',)
        campaign_error.args = ('later campaign replacement',)
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                rendered = display.render_error(outer)
                self.assertEqual(rendered, shared_display.render_error(outer))
            self.assertEqual(rendered == canonical, language == 'english')
            self.assertIn(OPAQUE, rendered)
            self.assertNotIn('later replacement', rendered)
            self.assertNotIn('later campaign replacement', rendered)
        self.assertEqual(str(outer), canonical)

    def test_mutated_campaign_exception_keeps_replacement_bytes(self):
        error = display.exception(PipelineError, PREFIX + 'submission.patch_order')
        error.args = (OPAQUE,)
        with catalogue.using_language('spanish'):
            self.assertEqual(display.render_error(error), OPAQUE)
        self.assertEqual(error.args, (OPAQUE,))

    def test_owned_and_custom_campaign_errors_cross_engine_preflight(self):
        for owned in (True, False):
            error = (display.exception(PipelineError, PREFIX + 'submission.patch_order')
                     if owned else PipelineError(OPAQUE))
            with patch.object(launch.campaign_layout, 'work_folder', return_value=Path('fixture')), \
                    patch.object(launch.campaign_layout, 'campaign_id', return_value='campaign-id'), \
                    patch.object(launch.cooperative_loop, 'load_or_drift', side_effect=error), \
                    patch.object(launch.campaign_rows, 'get', side_effect=AssertionError('campaign row read')):
                with self.assertRaises(KaizenDenied) as caught:
                    launch._preflight(LEAF, Path('fixture/campaign.json'))
            denied = caught.exception
            self.assertIs(denied.__cause__, error)
            canonical = denied.payload()
            self.assertEqual(canonical['message'], str(error))
            with catalogue.using_language('spanish'):
                rendered = render_denial(denied)['message']
            self.assertEqual(rendered == str(error), not owned)
            self.assertEqual(denied.payload(), canonical)

    def test_engine_boundaries_preserve_str_conversion_and_guard_order(self):
        calls = []
        class ExternalError(ValueError):
            def __str__(self):
                calls.append('str')
                return OPAQUE
            def __format__(self, spec):
                raise AssertionError('the original str boundary must not use custom __format__')
        error = ExternalError()
        for target, name in ((launch.cooperative_loop, 'load_or_drift'), (launch.campaign_rows, 'get')):
            failure = OSError(OPAQUE) if name == 'load_or_drift' else DatabaseError(OPAQUE)
            with self.subTest(failure=type(failure).__name__), \
                    patch.object(launch.campaign_layout, 'work_folder', return_value=Path('fixture')), \
                    patch.object(launch.campaign_layout, 'campaign_id', return_value='campaign-id'), \
                    patch.object(launch.cooperative_loop, 'load_or_drift'), \
                    patch.object(target, name, side_effect=failure):
                with self.assertRaises(KaizenDenied) as caught:
                    launch._preflight(LEAF, Path('fixture/campaign.json'))
                self.assertEqual(caught.exception.code, 'DENIED_ENGINE_CAMPAIGN')
                self.assertEqual(caught.exception.fields['message'], OPAQUE)
        with patch.object(launch, '_engine_campaign', return_value=(Path('fixture/campaign.json'), Path('fixture'))), \
                patch.object(launch, '_provider', return_value=('codex', {})), \
                patch.object(launch.settings, 'load_settings', side_effect=error), \
                patch.object(launch.launcher, 'launch') as launch_process:
            with self.assertRaises(KaizenDenied) as caught:
                launch.join(LEAF, {'--campaign': 'fixture', '--dry_run': True})
        self.assertEqual(calls, ['str'])
        self.assertEqual(caught.exception.fields['message'], OPAQUE)
        launch_process.assert_not_called()

    def test_engine_allocation_keeps_owned_and_custom_path_refusals(self):
        from kaizen_components.workspace_allocation import WorkContainmentError
        for owned in (True, False):
            error = (shared_display.exception(WorkContainmentError, 'runtime.savmi.planning.text_required',
                                              field=OPAQUE)
                     if owned else WorkContainmentError(OPAQUE))
            with patch.object(campaign_layout, 'config_for', side_effect=error):
                with self.assertRaises(KaizenDenied) as caught:
                    engine._engine_allocated(LEAF, 'fixture', '--campaign')
            denied = caught.exception
            self.assertEqual(denied.fields['message'], str(error))
            with catalogue.using_language('spanish'):
                shown = render_denial(denied)['message']
            self.assertEqual(shown == str(error), not owned)
            self.assertIn(OPAQUE, shown)

    def test_bridge_factory_metadata_shape_and_tokens_are_audited(self):
        from .test_catalogue_metadata import _campaign_message_consumers
        root = Path(display.__file__).resolve().parents[2]
        base = 'reprose_engine/campaign/'
        names = ('message_display.py', 'submission.py', 'reprocessing.py')
        sources = {base + name: ast.parse((root / base / name).read_text(encoding='utf-8')) for name in names}
        owner = base + 'message_display.py'
        original = (root / owner).read_text(encoding='utf-8')
        for before, after in (
            ('Message(key, tuple(captured.items()), canonical)',
             'Message(unknown_key, tuple(captured.items()), canonical)'),
            ("'campaign.flag.completion-sha256': '--completion-sha256'",
             "'campaign.flag.completion-sha256': '--unknown'"),
        ):
            self.assertEqual(original.count(before), 1)
            changed = dict(sources)
            changed[owner] = ast.parse(original.replace(before, after))
            errors = []
            _campaign_message_consumers(changed, lambda *args: None, errors)
            self.assertTrue(errors)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.reprose_engine.campaign.message_display",
                 "kaizen_components.reprose_engine.campaign.campaign_commands",
                 "kaizen_components.reprose_engine.campaign.submission",
                 "kaizen_components.reprose_engine.campaign.reprocessing",
                 "kaizen_components.manage.engine_service", "kaizen_components.manage.engine_launch_service"],
}
