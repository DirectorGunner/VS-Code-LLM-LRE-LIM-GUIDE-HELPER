"""Owned exception display preserves canonical data and opaque captures across languages."""
from contextlib import redirect_stderr
import io
import json
import unittest
from unittest.mock import patch

from kaizen_components import message_display as display
from kaizen_components.savmi import catalogue, runner


class ErrorDisplayChecks(unittest.TestCase):
    def test_canonical_args_and_type_do_not_depend_on_selected_language(self):
        with catalogue.using_language("spanish"):
            error = display.exception(ValueError, "runtime.savmi.planning.text_required", field="title")
            self.assertIs(type(error), ValueError)
            self.assertEqual(error.args, ("supply nonblank title",))
            self.assertEqual(str(error), "supply nonblank title")
            self.assertEqual(display.render_error(error), "proporciona un valor no vacío para title")
        self.assertEqual(json.loads(json.dumps({'message': str(error)})), {'message': 'supply nonblank title'})

    def test_constructor_does_not_resolve_language_and_later_display_can_switch(self):
        with patch.object(catalogue, "pack_name", side_effect=AssertionError("configuration read")), \
                patch.object(catalogue, "_pack", side_effect=AssertionError("language selected")):
            error = display.exception(RuntimeError, "runtime.savmi.service.no_records")
        for language, expected in (("english", "this area exposes no records by ID; use its effect verbs"),
                                   ("spanish", "esta área no expone registros por ID; usa sus comandos de acción")):
            with catalogue.using_language(language):
                self.assertEqual(display.render_error(error), expected)

    def test_nested_owned_error_translates_but_external_text_and_braces_remain_exact(self):
        inner = display.exception(ValueError, "runtime.savmi.planning.text_required", field="Owner {text}")
        outer = display.exception(RuntimeError, "runtime.savmi.planning.text_type", field=display.capture(inner))
        external = ValueError("External supply nonblank title {literal}")
        opaque = display.exception(RuntimeError, "runtime.savmi.planning.text_type", field=display.capture(external))
        with catalogue.using_language("spanish"):
            self.assertEqual(display.render_error(outer),
                             "proporciona proporciona un valor no vacío para Owner {text} como una cadena de texto")
            self.assertIn(str(external), display.render_error(opaque))
            self.assertEqual(display.render_error(external), str(external))
        self.assertEqual(str(outer), "supply supply nonblank Owner {text} as a string")

    def test_capture_formats_once_in_original_evaluation_order_and_retains_snapshot(self):
        calls = []

        class Value:
            def __format__(self, spec):
                calls.append(spec)
                return 'opaque{' + str(len(calls)) + '}'

        value = Value()
        first, second = display.capture(value), display.capture(value, specification="custom")
        error = display.exception(ValueError, "runtime.savmi.request.field_required",
                                  field=first, flag_input_json=second)
        with catalogue.using_language("spanish"):
            self.assertEqual(display.render_error(error), "proporciona un valor no vacío para opaque{1} en opaque{2}")
        self.assertEqual(calls, ["", "custom"])

    def test_capture_preserves_conversion_and_numeric_format_specifications(self):
        self.assertEqual(display.capture('á', conversion='r').canonical, repr('á'))
        self.assertEqual(display.capture('á', conversion='a').canonical, ascii('á'))
        self.assertEqual(display.capture(2.5, specification='.2f').canonical, '2.50')
        self.assertEqual(display.capture(12, conversion='s').canonical, '12')

    def test_changed_exception_and_unowned_metadata_do_not_override_current_text(self):
        error = display.exception(ValueError, "runtime.savmi.service.no_records")
        error.args = ('Owner replacement',)
        with catalogue.using_language("spanish"):
            self.assertEqual(display.render_error(error), 'Owner replacement')
            fake = ValueError('Opaque')
            fake._kaizen_message = {'key': 'runtime.savmi.service.no_records'}
            self.assertEqual(display.render_error(fake), 'Opaque')

    def test_custom_exception_can_attach_only_matching_canonical_recipe(self):
        class OwnedError(ValueError):
            def __init__(self, message, field):
                self.field = field
                super().__init__(message)

        message = display.text('runtime.savmi.planning.text_required', field='title')
        error = display.attach(OwnedError(message.canonical, 'title'), message)
        self.assertEqual(error.field, 'title')
        with self.assertRaises(ValueError):
            display.attach(ValueError('Different'), message)

    def test_runner_preserves_json_and_translates_human_unexpected_error(self):
        error = display.exception(ValueError, 'runtime.savmi.planning.text_required', field='title')
        for as_json in (False, True):
            output = io.StringIO()
            argv = ['scope', 'plan', 'search'] + (['--output_json'] if as_json else [])
            with catalogue.using_language('spanish'), redirect_stderr(output), \
                    patch.object(runner, '_resolve_service', side_effect=error):
                self.assertEqual(runner.savmi_main(argv), 1)
            if as_json:
                self.assertEqual(json.loads(output.getvalue())['message'], 'supply nonblank title')
            else:
                self.assertIn('proporciona un valor no vacío para title', output.getvalue())

    def test_clipping_is_immutable_deferred_and_preserves_base_messages(self):
        from dataclasses import FrozenInstanceError
        source = display.text('runtime.savmi.planning.text_required', field='Owner ñ')
        clipped = display.clip(source, 18)
        self.assertEqual(clipped.canonical, source.canonical[:18])
        self.assertEqual(source.canonical, 'supply nonblank Owner ñ')
        with self.assertRaises(FrozenInstanceError):
            clipped.maximum = 99
        with catalogue.using_language('spanish'):
            self.assertEqual(display.render(source), 'proporciona un valor no vacío para Owner ñ')
            self.assertEqual(display.render(clipped), display.render(source)[:18])
        with catalogue.using_language('english'):
            self.assertEqual(display.render(clipped), source.canonical[:18])

    def test_clipping_composes_after_nested_translation_without_promoting_opaque_text(self):
        source = display.text('runtime.savmi.planning.text_required', field='Owner {ñ}')
        outer = display.text('runtime.savmi.planning.text_type', field=display.capture(source))
        clipped = display.clip(outer, 37)
        error = display.attach(ValueError(clipped.canonical), clipped)
        with catalogue.using_language('spanish'):
            self.assertEqual(display.render_error(error), display.render(outer)[:37])
            opaque = display.text('runtime.savmi.planning.text_type', field='supply nonblank Owner {ñ}')
            self.assertIn('supply nonblank Owner {ñ}', display.render(opaque))
            error.args = ('Owner changed',)
            self.assertEqual(display.render_error(error), 'Owner changed')
        self.assertEqual(clipped.canonical, outer.canonical[:37])

    def test_clipping_limits_are_explicit_and_composition_never_expands(self):
        source = display.text('runtime.savmi.planning.text_required', field='Owner')
        for bad in (-1, True, False, 1.5, '3', None):
            with self.subTest(limit=bad), self.assertRaises(ValueError):
                display.clip(source, bad)
        with self.assertRaises(TypeError):
            display.clip('opaque', 4)
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                self.assertEqual(display.render(display.clip(source, 0)), '')
                once = display.clip(source, 7)
                twice = display.clip(once, 20)
                self.assertEqual(display.render(twice), display.render(once))
                self.assertEqual(twice.canonical, once.canonical)
                self.assertEqual(display.render(display.clip(once, 3)), display.render(source)[:3])


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.message_display', 'kaizen_components.savmi.runner'],
}
