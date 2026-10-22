"""Owned result messages translate only at human boundaries; evidence serialization stays exact."""
import copy
import io
import json
from contextlib import redirect_stderr, redirect_stdout
import unittest
from unittest.mock import patch

from kaizen_components import output
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import attach_denial, render_denial
from kaizen_components.hashing import utc_text_hash
from kaizen_components.message_display import Capture, capture, exception, text
from kaizen_components.payload_display import capture_field, owned_payload, render_payload
from kaizen_components.savmi import catalogue


class PayloadDisplayChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.message = text('runtime.savmi.path_errors.folder_outside', folder='opaque {ñ}')
        self.canonical = {'status': 'DENIED', 'code': 'DENIED_FIXTURE', 'message': self.message.canonical,
                          'nested': {'message': self.message.canonical}, 'exit_code': 1}

    def test_serialization_and_hashes_ignore_display_metadata(self):
        result = owned_payload(self.canonical, message=self.message)
        expected = json.dumps(self.canonical, ensure_ascii=True, sort_keys=True)
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                self.assertEqual(json.dumps(result, ensure_ascii=True, sort_keys=True), expected)
                self.assertEqual(utc_text_hash(result), utc_text_hash(self.canonical))
                shown = render_payload(result)
                self.assertEqual(shown['message'].startswith('la carpeta'), language == 'spanish')
                self.assertIs(shown['nested'], result['nested'])
        self.assertEqual(result, self.canonical)
        self.assertEqual(set(result), set(self.canonical))

    def test_copy_operations_preserve_ownership_and_plain_conversion_strips_it(self):
        result = owned_payload(self.canonical, message=self.message)
        with catalogue.using_language('spanish'):
            for clone in (result.copy(), copy.copy(result), copy.deepcopy(result)):
                self.assertEqual(clone, result)
                self.assertIn('la carpeta', render_payload(clone)['message'])
            for plain in (dict(result), json.loads(json.dumps(result))):
                self.assertEqual(render_payload(plain), self.canonical)

    def test_unowned_strings_stale_fields_and_unknown_nested_data_stay_opaque(self):
        with catalogue.using_language('spanish'):
            unowned = owned_payload(self.canonical, message=self.message.canonical)
            self.assertEqual(render_payload(unowned), self.canonical)
            stale = owned_payload(self.canonical, message=self.message)
            stale['message'] = 'owner replacement {ñ}'
            self.assertEqual(render_payload(stale), dict(stale))
            self.assertIsNone(capture_field(stale, 'message').message)
            self.assertEqual(render_payload(self.canonical), self.canonical)
            mismatched = owned_payload(self.canonical, reason=self.message)
            self.assertEqual(render_payload(mismatched), self.canonical)
        with self.assertRaises(ValueError):
            owned_payload(self.canonical, code=self.message)

    def test_explicit_field_capture_survives_typed_denial_handoff(self):
        result = owned_payload({'reason': self.message.canonical}, reason=self.message)
        field = capture_field(result, 'reason')
        self.assertIsInstance(field, Capture)
        self.assertEqual(field.canonical, self.message.canonical)
        denied = attach_denial(KaizenDenied('DENIED_FIXTURE', dict(result), 2), reason=field)
        with catalogue.using_language('spanish'):
            self.assertIn('la carpeta', render_denial(denied)['reason'])
        self.assertEqual(denied.payload()['reason'], self.message.canonical)
        self.assertIsNone(capture_field(dict(result), 'reason').message)
        self.assertEqual(capture_field({}, 'reason', self.message), capture(self.message))
        self.assertEqual(capture_field({'reason': None}, 'reason', self.message), Capture('None'))

    def test_nested_owned_exception_and_opaque_field_captures(self):
        error = exception(ValueError, 'runtime.savmi.path_errors.folder_outside', folder='original {ñ}')
        outer = text('runtime.savmi.path_errors.folder_outside', folder=capture(error))
        result = owned_payload({'message': outer.canonical, 'reason': str(error)}, message=outer, reason=error)
        with catalogue.using_language('spanish'):
            shown = render_payload(result)
        self.assertEqual(shown['message'].count('la carpeta'), 2)
        self.assertIn('original {ñ}', shown['message'])
        self.assertIn('la carpeta', shown['reason'])
        self.assertEqual(str(error), result['reason'])

    def test_output_keeps_json_streams_exit_codes_and_returned_denial_behavior(self):
        result = owned_payload(self.canonical, message=self.message)
        for emitter, redirect in ((output.emit, redirect_stdout), (output.emit_error, redirect_stderr)):
            for structured in (False, True):
                stream = io.StringIO()
                with catalogue.using_language('spanish'), redirect(stream):
                    self.assertEqual(emitter(result, as_json=structured), 1)
                if structured:
                    self.assertEqual(json.loads(stream.getvalue()), self.canonical)
                else:
                    self.assertIn('la carpeta', stream.getvalue())
                    self.assertIn('opaque {ñ}', stream.getvalue())
        hidden = owned_payload({'status': 'DENIED', 'required_action': self.message.canonical}, required_action=self.message)
        stream = io.StringIO()
        with catalogue.using_language('spanish'), redirect_stdout(stream):
            self.assertEqual(output.emit(hidden), 0)
        self.assertIn('required_action: la carpeta', stream.getvalue())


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
            result = owned_payload({'reason': canonical}, reason=error)
            with catalogue.using_language('spanish'):
                shown = render_payload(result)['reason']
            self.assertEqual(calls, [1])
            self.assertEqual(result['reason'], canonical)
            self.assertEqual(shown.startswith('la carpeta'), owned)
            self.assertEqual(shown == canonical, not owned)

    def test_exception_metadata_must_match_the_existing_canonical_field(self):
        error = exception(ValueError, 'runtime.savmi.path_errors.folder_outside', folder='Owner {ñ}')
        error.args = ('owner replacement',)
        canonical = str(error)
        result = owned_payload({'reason': canonical}, reason=error)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_payload(result)['reason'], canonical)
        self.assertEqual(result['reason'], canonical)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.payload_display', 'kaizen_components.output'],
}
