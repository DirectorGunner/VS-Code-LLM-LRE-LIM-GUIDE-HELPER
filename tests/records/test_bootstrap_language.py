"""Configuration diagnostics localize without recursion, mutations or changed admission."""
from pathlib import Path
import unittest
from unittest.mock import patch

from kaizen_components import configuration_settings as settings
from kaizen_components import configuration_generations, language_text, message_display
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue


class BootstrapLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)

    def deny(self, operation, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.exit_code, 2)
        return caught.exception

    def test_declared_types_preserve_setting_data_and_translate_only_remedies(self):
        for language in ('english', 'spanish'):
            with self.subTest(language=language), catalogue.using_language(language):
                for operation, value, phrase in (
                        (settings.integer, 0, 'positive integer' if language == 'english' else 'entero positivo'),
                        (settings.text, '', 'nonempty string' if language == 'english' else 'cadena no vacía'),
                        (settings.boolean, 'true', 'true or false' if language == 'english' else 'true o false')):
                    denied = self.deny(operation, 'owner.{key}', values={'owner.{key}': value})
                    self.assertEqual(denied.code, 'DENIED_SETTING_UNUSABLE')
                    self.assertEqual(denied.fields['setting'], 'owner.{key}')
                    self.assertEqual(denied.fields['value'], value)
                    self.assertIn(phrase, denied.fields['required_action'])
                self.assertEqual(settings.integer('k', values={'k': 4}), 4)
                self.assertEqual(settings.text('k', values={'k': 'Owner {bytes}'}), 'Owner {bytes}')
                self.assertIs(settings.boolean('k', values={'k': False}), False)

    def test_missing_language_recovers_in_english_without_unbounded_recursion(self):
        calls = []

        def absent():
            calls.append(1)
            self.assertLess(len(calls), 8)
            return settings.text('cli.language_pack', values={})

        with patch.object(catalogue, 'pack_name', side_effect=absent):
            denied = self.deny(settings.integer, 'limit', values={'limit': 0})
        self.assertEqual(denied.fields['required_action'], 'declare a positive integer `limit` in configuration.toml')
        self.assertFalse(language_text._BOUNDARY_ACTIVE.get())

    def test_owned_schema_exception_preserves_type_args_and_localizes_fresh_reason(self):
        for document, key, canonical in (
                ({'items': []}, 'unsupported_scalar', 'configuration.toml setting items is not a supported scalar'),
                ({'items': object()}, 'unsupported_type', 'configuration.toml setting items has an unsupported type'),
                ({'': 1}, 'invalid_key', 'configuration.toml contains an invalid key')):
            with self.subTest(key=key), self.assertRaises(RuntimeError) as caught:
                configuration_generations.flatten_configuration(document)
            self.assertIs(type(caught.exception), RuntimeError)
            self.assertEqual(caught.exception.args, (canonical,))
            with catalogue.using_language('spanish'):
                rendered = message_display.render_error(caught.exception, resolver=language_text.boundary_word)
                self.assertNotEqual(rendered, canonical)
                self.assertIn('configuration.toml', rendered)

    def test_read_refusals_keep_paths_bounds_and_opaque_decoder_causes(self):
        path = Path('configuration_fixture.toml')
        with catalogue.using_language('spanish'):
            with patch.object(Path, 'is_symlink', return_value=True):
                denied = self.deny(settings._read, path)
                self.assertEqual(denied.fields['reason'], 'la ruta declarada es un enlace simbólico')
                self.assertEqual(denied.fields['source'], str(path))
            with patch.object(Path, 'is_symlink', return_value=False):
                with patch.object(Path, 'read_bytes', return_value=b'x' * (settings._MAXIMUM_BYTES + 1)):
                    denied = self.deny(settings._read, path)
                    self.assertIn(str(settings._MAXIMUM_BYTES), denied.fields['reason'])
                    self.assertIn('reduce', denied.fields['required_action'])
                with patch.object(Path, 'read_bytes', return_value=b'\xff'):
                    denied = self.deny(settings._read, path)
                    self.assertIsInstance(denied.__cause__, UnicodeDecodeError)
                    self.assertEqual(denied.fields['reason'], str(denied.__cause__))
                    self.assertIn('TOML válido', denied.fields['required_action'])
                with patch.object(Path, 'read_bytes', return_value=b'items = []\n'):
                    denied = self.deny(settings._read, path)
                    self.assertIn('no es un escalar admitido', denied.fields['reason'])
                    self.assertEqual(str(denied.__cause__), 'configuration.toml setting items is not a supported scalar')

    def test_broken_bootstrap_scalar_recovers_without_replacing_its_canonical_exception(self):
        path = Path('configuration_fixture.toml')
        calls = []

        def broken():
            calls.append(1)
            self.assertLess(len(calls), 8)
            return settings._read(path)

        with patch.object(catalogue, 'pack_name', side_effect=broken), \
                patch.object(Path, 'is_symlink', return_value=False), \
                patch.object(Path, 'read_bytes', return_value=b'items = []\n'):
            denied = self.deny(settings._read, path)
        self.assertEqual(denied.fields['reason'], 'configuration.toml setting items is not a supported scalar')
        self.assertEqual(denied.fields['required_action'], 'give every configuration.toml entry a scalar value')
        self.assertFalse(language_text._BOUNDARY_ACTIVE.get())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.configuration_settings', 'kaizen_components.configuration_generations',
                 'kaizen_components.message_display'],
}
