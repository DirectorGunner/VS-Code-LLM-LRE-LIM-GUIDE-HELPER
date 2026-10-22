"""Reviewer configuration errors localize without model calls or changes to canonical review evidence."""
import copy
from dataclasses import asdict
import io
import json
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import configuration_settings
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.message_display import render_error
from kaizen_components.savmi import catalogue, runner
from kaizen_components.verify.code_audit import command, reviewer
from kaizen_components.verify.code_line_audit_scan import AuditError


class ReviewerErrorChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.limits = SimpleNamespace(target_name_code_points=32, maximum_name_code_points=64)
        self.root = Path(__file__).resolve().parents[2]

    def _parsed(self):
        return {'schema_version': 1, 'code_audit': {'filename_review': {
            'runtime': 'vllm', 'model': None,
            'filename_gen_prompt': 'opaque prompt {code_path_name_target_code_points} <source>',
        }}}

    def _error(self, operation, kind=AuditError):
        with self.assertRaises(kind) as caught:
            operation()
        return caught.exception

    def test_all_configuration_failures_are_owned_and_stop_before_model_or_cache_access(self):
        cases = [
            ({}, 'configuration.toml declares nothing the filename reviewer can read'),
            ({'schema_version': 2}, 'configuration.toml schema_version must be exactly 1'),
            ({'schema_version': 1, 'code_audit': {'extra': True}}, 'configuration.toml [code_audit] contains unknown reviewer-lane keys'),
        ]
        for field, value, expected in [
            ('extra', True, 'configuration.toml [code_audit.filename_review] contains unknown keys'),
            ('runtime', 'unknown', 'configuration.toml [code_audit.filename_review] runtime must be one of ' + ', '.join(reviewer.RUNTIME_IDS)),
            ('runtime', 'transformers', "configuration.toml [code_audit.filename_review] runtime transformers runs a chat model in process, outside the reviewer's bound"),
            ('model', ' ', 'configuration.toml filename reviewer model must be a nonempty string'),
            ('filename_gen_prompt', '', 'configuration.toml filename_gen_prompt must be a nonempty string'),
            ('filename_gen_prompt', '<source><source> {code_path_name_target_code_points}', 'configuration.toml filename_gen_prompt must contain <source> exactly once'),
            ('filename_gen_prompt', '<source>', 'configuration.toml filename_gen_prompt must contain {code_path_name_target_code_points}'),
        ]:
            parsed = self._parsed()
            parsed['code_audit']['filename_review'][field] = value
            cases.append((parsed, expected))
        parsed = self._parsed()
        parsed['code_audit']['filename_review'].update(runtime='llama_cpp', base_url='http://127.0.0.1:1')
        cases.append((parsed, "configuration.toml [code_audit.filename_review] base_url is not admitted with runtime llama_cpp, whose server address is the active profile's"))
        parsed = self._parsed()
        parsed['code_audit']['filename_review']['base_url'] = 'https://example.invalid'
        cases.append((parsed, 'configuration.toml [code_audit.filename_review] base_url must be a loopback HTTP URL'))
        self.assertEqual(len(cases), 12)
        with patch.object(reviewer, 'served_models') as models, patch.object(reviewer, 'request_json') as request, \
                patch.object(reviewer, 'read_retry') as database:
            for parsed, expected in cases:
                with self.subTest(expected=expected), patch.object(configuration_settings, 'document',
                        return_value=SimpleNamespace(raw=b'unchanged configuration', parsed=parsed)):
                    error = self._error(lambda: reviewer.review_names((), workspace=self.root, devroot=self.root, limits=self.limits))
                self.assertEqual(error.args, (expected,))
                self.assertEqual(error.code, reviewer.CONFIGURATION_DENIAL)
                self.assertFalse(error.uses_default_action)
                with catalogue.using_language('english'):
                    self.assertEqual(render_error(error), expected)
                with catalogue.using_language('spanish'):
                    self.assertNotEqual(render_error(error), expected)
                    self.assertTrue(render_error(error).startswith('configuration.toml'))
                self.assertEqual(str(error), expected)
            models.assert_not_called()
            request.assert_not_called()
            database.assert_not_called()

    def test_literal_prompt_syntax_survives_human_translation(self):
        parsed = self._parsed()
        parsed['code_audit']['filename_review']['filename_gen_prompt'] = '<source>'
        with patch.object(configuration_settings, 'document', return_value=SimpleNamespace(raw=b'opaque', parsed=parsed)):
            error = self._error(lambda: reviewer._configuration(limits=self.limits))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(error), 'configuration.toml filename_gen_prompt debe contener {code_path_name_target_code_points}')

    def test_valid_configuration_and_review_hashes_do_not_depend_on_language(self):
        parsed = self._parsed()
        parsed['code_audit']['filename_review']['model'] = ' model {ñ} '
        raw = b'canonical source bytes'
        results = []
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(configuration_settings, 'document',
                    return_value=SimpleNamespace(raw=raw, parsed=copy.deepcopy(parsed))):
                selected = reviewer._configuration(limits=self.limits)
            results.append(asdict(selected))
        self.assertEqual(*results)
        self.assertEqual(results[0]['configuration_sha256'], reviewer.hashlib.sha256(raw).hexdigest())
        self.assertEqual(results[0]['model_id'], 'model {ñ}')
        self.assertEqual(results[0]['prompt_template'], parsed['code_audit']['filename_review']['filename_gen_prompt'])

    def test_custom_lane_refusal_text_is_opaque_even_when_it_matches_owned_english(self):
        original = 'configuration.toml schema_version must be exactly 1'
        error = reviewer._lane_refusal(original)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(error), original)
        self.assertEqual(error.args, (original,))
        self.assertEqual(error.code, reviewer.CONFIGURATION_DENIAL)

    def test_actual_public_wrapper_translates_only_human_message_and_preserves_json(self):
        parsed = {'schema_version': 2}
        with patch.object(configuration_settings, 'document', return_value=SimpleNamespace(raw=b'original', parsed=parsed)):
            error = self._error(lambda: reviewer._configuration(limits=self.limits))
        with patch.object(command, '_workspace', side_effect=error), patch.object(command, 'begin_run') as begin:
            denied = self._error(lambda: command._run_audit(SimpleNamespace()), KaizenDenied)
        begin.assert_not_called()
        before = denied.payload()
        self.assertEqual(before['message'], str(error))
        self.assertIs(denied.__cause__, error)
        with catalogue.using_language('spanish'):
            self.assertIn('debe ser exactamente 1', render_denial(denied)['message'])
        for structured in (False, True):
            stream = io.StringIO()
            with catalogue.using_language('spanish'), redirect_stderr(stream), \
                    patch.object(runner, '_resolve_service', return_value=Mock(side_effect=denied)):
                arguments = ['verify', 'audit', 'lint'] + (['--output_json'] if structured else [])
                self.assertEqual(runner.savmi_main(arguments), 2)
            if structured:
                self.assertEqual(json.loads(stream.getvalue()), {**before, 'exit_code': 2})
            else:
                self.assertIn('debe ser exactamente 1', stream.getvalue())
        self.assertEqual(denied.payload(), before)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.verify.code_audit.reviewer', 'kaizen_components.verify.code_audit.command'],
}
