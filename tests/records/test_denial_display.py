"""Typed denial display preserves canonical payloads, custom fields and explicit ownership."""
from contextlib import redirect_stderr
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import attach_denial, render_denial
from kaizen_components.message_display import capture, exception, text
from kaizen_components.manage.engine_service import _engine_deny
from kaizen_components.savmi import catalogue, entrypoint, runner


class DenialDisplayChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.leaf = SimpleNamespace(family='manage', area='engines', verb='reprose')

    def owned(self):
        return exception(ValueError, 'runtime.savmi.planning.text_required', field='Owner {ñ}')

    def denial(self):
        error = self.owned()
        action = text('runtime.savmi.service.no_records')
        denied = _engine_deny(self.leaf, 'DENIED_FIXTURE', error, action, owner={'body': 'opaque'})
        return denied, error, action

    def test_owned_fields_translate_without_mutating_payload_args_or_nested_data(self):
        denied, error, action = self.denial()
        before = json.dumps(denied.payload(), ensure_ascii=False, sort_keys=True)
        with catalogue.using_language('spanish'):
            rendered = render_denial(denied)
        self.assertIn('proporciona un valor no vacío', rendered['message'])
        self.assertEqual(denied.fields['message'], str(error))
        self.assertEqual(denied.fields['required_action'], action.canonical)
        self.assertNotEqual(rendered['required_action'], action.canonical)
        self.assertEqual(denied.args, ('DENIED_FIXTURE',))
        self.assertEqual(denied.exit_code, 2)
        self.assertEqual(json.dumps(denied.payload(), ensure_ascii=False, sort_keys=True), before)
        self.assertIs(rendered['owner'], denied.fields['owner'])

    def test_opaque_matching_english_text_never_gains_translation_by_content(self):
        owned = self.owned()
        denied = _engine_deny(self.leaf, 'DENIED_FIXTURE', ValueError(str(owned)), 'Owner {action}')
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied), denied.payload())
        self.assertEqual(denied._kaizen_field_messages, ())

    def test_changed_fields_and_explicit_overrides_do_not_reuse_stale_metadata(self):
        denied, error, _ = self.denial()
        denied.fields['message'] = 'owner replacement'
        denied.fields['required_action'] = None
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied), denied.payload())
            overridden = _engine_deny(self.leaf, 'DENIED_FIXTURE', error, 'original', required_action='override')
            self.assertEqual(overridden.fields['required_action'], 'override')
            self.assertEqual(render_denial(overridden)['required_action'], 'override')

    def test_nested_capture_is_frozen_and_language_switching_is_deferred(self):
        inner = self.owned()
        outer = text('runtime.savmi.planning.text_type', field=capture(inner))
        denied = attach_denial(KaizenDenied('DENIED_FIXTURE', {'reason': outer.canonical}), reason=outer)
        inner.args = ('later changed source',)
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                value = render_denial(denied)['reason']
            self.assertEqual(value == outer.canonical, language == 'english')
            self.assertNotIn('later changed source', value)
        self.assertIsInstance(denied._kaizen_field_messages, tuple)

    def test_malformed_metadata_and_nonhuman_fields_never_change_wire_identity(self):
        denied = KaizenDenied('DENIED_FIXTURE', {'message': 'opaque', 'id': 'p_owner'})
        for metadata in ({'message': self.owned()}, (('message', 'unowned'), ('bad',), None)):
            denied._kaizen_field_messages = metadata
            with catalogue.using_language('spanish'):
                self.assertEqual(render_denial(denied), denied.payload())
        with self.assertRaises(ValueError):
            attach_denial(denied, id=text('runtime.savmi.service.no_records'))

    def test_engine_capture_formats_a_custom_exception_once(self):
        calls = []
        class ExternalError(Exception):
            def __str__(self):
                calls.append(1)
                return 'owner ' + str(len(calls))
        denied = _engine_deny(self.leaf, 'DENIED_FIXTURE', ExternalError(), 'action')
        self.assertEqual(denied.fields['message'], 'owner 1')
        self.assertEqual(calls, [1])

    def assert_projection(self, run, structured):
        output = io.StringIO()
        with catalogue.using_language('spanish'), redirect_stderr(output):
            self.assertEqual(run(), 2)
        if structured:
            self.assertEqual(json.loads(output.getvalue())['message'], str(self.owned()))
        else:
            self.assertIn('proporciona un valor no vacío', output.getvalue())

    def test_savmi_typed_catch_keeps_json_and_projects_human_fields(self):
        denied, _, _ = self.denial()
        for structured in (False, True):
            argv = ['scope', 'plan', 'search'] + (['--output_json'] if structured else [])
            with patch.object(runner, '_resolve_service', side_effect=denied):
                self.assert_projection(lambda: runner.savmi_main(argv), structured)

    def test_daemon_local_parser_catch_projects_only_human_fields(self):
        from kaizen_components.orchestration import daemon_cli
        denied, _, _ = self.denial()
        for structured in (False, True):
            argv = ['status'] + (['--output_json'] if structured else [])
            with patch.object(daemon_cli, 'build_daemon_parser', side_effect=denied):
                self.assert_projection(lambda: daemon_cli.daemon_main(argv), structured)

    def test_entrypoint_bridges_preserve_private_payloads(self):
        denied, _, _ = self.denial()
        for structured in (False, True):
            argv = ['daemon', 'status'] + (['--output_json'] if structured else [])
            with patch.object(entrypoint, 'importlib', SimpleNamespace(import_module=Mock(side_effect=denied))):
                self.assert_projection(lambda: entrypoint._run_bridge(argv), structured)
        output = io.StringIO()
        with catalogue.using_language('spanish'), redirect_stderr(output), \
                patch.object(entrypoint, 'importlib', SimpleNamespace(import_module=Mock(side_effect=denied))):
            self.assertEqual(entrypoint._run_bridge(['profile-store']), 2)
        self.assertIn(str(self.owned()), output.getvalue())


    def test_attachment_does_not_repeat_exception_string_or_format_evaluation(self):
        message = text('runtime.savmi.path_errors.folder_outside', folder='Owner {ñ}')
        calls = []
        class ExternalError(Exception):
            def __format__(self, specification):
                raise AssertionError('attachment must not format an exception')
            def __str__(self):
                calls.append(1)
                return self.args[0]
        for owned in (False, True):
            calls.clear()
            error = ExternalError(message.canonical)
            if owned:
                error._kaizen_message = message
            canonical = str(error)
            result = attach_denial(KaizenDenied('DENIED_FIXTURE', {'reason': canonical}), reason=error)
            with catalogue.using_language('spanish'):
                shown = render_denial(result)['reason']
            self.assertEqual(calls, [1])
            self.assertEqual(result.fields['reason'], canonical)
            self.assertEqual(shown.startswith('la carpeta'), owned)
            self.assertEqual(shown == canonical, not owned)

    def test_exception_metadata_must_match_the_existing_canonical_field(self):
        error = exception(ValueError, 'runtime.savmi.path_errors.folder_outside', folder='Owner {ñ}')
        error.args = ('owner replacement',)
        canonical = str(error)
        result = attach_denial(KaizenDenied('DENIED_FIXTURE', {'reason': canonical}), reason=error)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(result)['reason'], canonical)
        self.assertEqual(result.fields['reason'], canonical)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.denial_display', 'kaizen_components.savmi.runner',
                 'kaizen_components.savmi.entrypoint', 'kaizen_components.orchestration.daemon_cli',
                 'kaizen_components.manage.engine_service'],
}
