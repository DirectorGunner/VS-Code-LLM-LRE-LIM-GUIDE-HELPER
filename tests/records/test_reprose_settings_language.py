"""Settings display translates explicit ownership while retaining canonical errors and safeguards."""
from argparse import Namespace
from contextlib import redirect_stderr
import copy
import io
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.manage import engine_launch_service as launch
from kaizen_components.message_display import render_error
from kaizen_components.reprose_engine import settings
from kaizen_components.savmi import catalogue, runner


LEAF = SimpleNamespace(family='manage', area='engines', verb='reprose')
OPAQUE = 'owner {literal} --workers ñ'


def values():
    provider = {'enabled': True, 'runner_model': 'opaque-runner', 'runner_effort': 'owner-effort',
                'controller_model': 'opaque-controller', 'controller_effort': 'owner-controller-effort',
                'max_workers_per_controller': 3}
    return {'max_total_workers': 6, 'call_timeout_seconds': 90, 'task_timeout_seconds': 300,
            'max_repairs': 2, 'provider_failure_limit': 5, 'automatic_relaunch_limit': 1, 'refresh_ms': 1000,
            'history_limit': 20, 'heartbeat_seconds': 60, 'stale_seconds': 1800,
            'codex': dict(provider), 'claude': dict(provider)}


class SettingsLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.values = values()
        self.document = self.enterContext(patch.object(settings.configuration_settings, 'document',
            side_effect=lambda: SimpleNamespace(parsed={'reprose_engine': self.values})))

    def failure(self, callback, *args, **kwargs):
        with self.assertRaises(settings.SettingsError) as caught:
            callback(*args, **kwargs)
        return caught.exception

    def assert_languages(self, error, requirement, *, field='field'):
        expected_action = f'set {field} in configuration.toml to {requirement}'
        expected = f'{field} must be {requirement}; {expected_action}'
        self.assertEqual((error.field, error.requirement, error.required_action),
                         (field, requirement, expected_action))
        self.assertEqual((str(error), error.args), (expected, (expected,)))
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                rendered = render_error(error)
            self.assertEqual(rendered == expected, language == 'english')
            self.assertIn(field, rendered)
        self.assertEqual((str(error), error.args), (expected, (expected,)))

    def test_scalar_and_table_producer_requirements(self):
        cases = (
            (settings._table, ([], 'field', {'b', 'a'}), {}, 'a table containing a, b', 'field'),
            (settings._table, ({}, 'field', {'required'}), {}, 'declared', 'field.required'),
            (settings._table, ({'extra': 1}, 'field', set()), {}, 'removed; the field is unsupported', 'field.extra'),
            (settings._integer, (False, 'field'), {}, 'an integer >= 1', 'field'),
            (settings._integer, (4, 'field'), {'maximum': 3}, 'an integer >= 1 and <= 3', 'field'),
            (settings._seconds, (float('inf'), 'field'), {}, 'a finite positive number of seconds', 'field'),
            (settings._text, ('bad\nvalue', 'field'), {}, 'a nonempty string without control characters', 'field'),
        )
        for function, args, kwargs, requirement, field in cases:
            with self.subTest(function=function.__name__, requirement=requirement):
                self.assert_languages(self.failure(function, *args, **kwargs), requirement, field=field)

    def test_provider_validation_keeps_identity_and_boolean_tokens(self):
        engine = settings.load_settings()
        self.assert_languages(self.failure(engine.provider, 'unsupported'), 'codex or claude',
                              field='reprose_engine.provider')
        self.values['codex']['enabled'] = False
        self.assert_languages(self.failure(settings.require_provider, 'codex'),
                              'true before starting that provider', field='reprose_engine.codex.enabled')
        self.values['codex']['enabled'] = 'true'
        error = self.failure(settings.load_settings)
        self.assert_languages(error, 'true or false', field='reprose_engine.codex.enabled')
        with catalogue.using_language('spanish'):
            self.assertIn('true o false', render_error(error))

    def test_configuration_heartbeat_relationship(self):
        self.values['stale_seconds'] = self.values['heartbeat_seconds']
        self.assert_languages(self.failure(settings.load_settings), 'greater than heartbeat_seconds',
                              field='reprose_engine.stale_seconds')

    def test_worker_override_preserves_initial_args_and_uses_active_flag(self):
        error = self.failure(settings.resolve_workers, 'codex', 4)
        requirement = 'an integer >= 1 and <= 3'
        expected = ('pass --workers as ' + requirement +
                    ', or update the matching provider and total caps in configuration.toml')
        self.assertEqual(error.required_action, expected)
        self.assertNotEqual(error.args[0], str(error))
        self.assertIn('set reprose_engine.codex.max_workers_per_controller', error.args[0])
        canonical, args = str(error), error.args
        for language in ('spanish', 'english'):
            with catalogue.using_language(language):
                rendered = render_error(error)
                self.assertIn(catalogue.word('flag.workers'), rendered)
            self.assertEqual(rendered == canonical, language == 'english')
        self.assertEqual((str(error), error.args), (canonical, args))

    def test_runner_override_keeps_private_flag_and_atomic_namespace(self):
        args = Namespace(runner_model='', runner_effort=None, scratch=OPAQUE)
        before = copy.deepcopy(vars(args))
        error = self.failure(settings.resolve_runner, 'codex', args)
        self.assertEqual(vars(args), before)
        self.assertEqual(error.required_action,
                         'pass --runner-model as a nonempty string without control characters, '
                         'or omit the override to use configuration.toml')
        self.assertNotEqual(error.args[0], str(error))
        with catalogue.using_language('spanish'):
            rendered = render_error(error)
        self.assertIn('--runner-model', rendered)
        self.assertIn('una cadena no vacía', rendered)
        self.assertEqual(settings.resolve_workers('codex', 2), 2)
        self.assertEqual(settings.load_settings().codex.runner_model, 'opaque-runner')

    def test_upstream_action_is_opaque_inside_owned_outer_message(self):
        denied = KaizenDenied('DENIED_FIXTURE', {'required_action': OPAQUE})
        self.document.side_effect = denied
        error = self.failure(settings.load_settings)
        self.assertIs(error.__cause__, denied)
        self.assertEqual(error.required_action, OPAQUE)
        self.assertIsNone(error.action_message)
        initial = ('reprose_engine must be readable from valid configuration.toml; '
                   'set reprose_engine in configuration.toml to readable from valid configuration.toml')
        self.assertEqual(error.args, (initial,))
        with catalogue.using_language('spanish'):
            rendered = render_error(error)
        self.assertIn('reprose_engine debe ser legible', rendered)
        self.assertTrue(rendered.endswith(OPAQUE))

    def test_empty_upstream_action_keeps_owned_default(self):
        for upstream in (None, '', 0):
            self.document.side_effect = KaizenDenied('DENIED_FIXTURE', {'required_action': upstream})
            error = self.failure(settings.load_settings)
            self.assert_languages(error, 'readable from valid configuration.toml', field='reprose_engine')
            self.assertIsNotNone(error.action_message)

    def test_custom_requirements_and_later_mutations_remain_canonical(self):
        for requirement in (OPAQUE, 'an integer >= 1'):
            custom = settings.SettingsError('field', requirement)
            with catalogue.using_language('spanish'):
                self.assertEqual(render_error(custom), str(custom))
            self.assertIsNone(custom.action_message)
        for field in ('field', 'requirement', 'required_action'):
            error = self.failure(settings._integer, False, 'field')
            args = error.args
            setattr(error, field, OPAQUE)
            with catalogue.using_language('spanish'):
                self.assertEqual(render_error(error), str(error))
            self.assertEqual(error.args, args)
            if field == 'required_action':
                self.assertIsNone(error.action_message)

    def test_raw_custom_formatting_order_matches_original_constructor(self):
        calls = []
        class Changing:
            def __init__(self, name):
                self.name = name
            def __format__(self, spec):
                self.assert_empty(spec)
                calls.append(self.name)
                return self.name + str(len(calls))
            @staticmethod
            def assert_empty(spec):
                if spec:
                    raise AssertionError(spec)
        # A field and a requirement of no declared type, which the error formats in order.
        field: Any = Changing('field')
        requirement: Any = Changing('requirement')
        error = settings.SettingsError(field, requirement)
        self.assertEqual(calls, ['field', 'requirement', 'field', 'requirement'])
        self.assertEqual(error.required_action, 'set field1 in configuration.toml to requirement2')
        self.assertEqual(error.args, ('field3 must be requirement4; set field1 in configuration.toml to requirement2',))
        self.assertIsNone(error.action_message)

    def test_managed_boundary_keeps_saved_refusal_and_json_canonical(self):
        error = self.failure(settings.resolve_workers, 'codex', 4)
        campaign = Path('owner-campaign.json')
        with patch.object(launch, '_engine_campaign', return_value=(campaign, Path('work'))), \
                patch.object(launch, '_provider', return_value=('codex', {})), \
                patch.object(launch.launcher, 'admit_controller', return_value={'binding': OPAQUE}), \
                patch.object(launch.settings, 'load_settings', side_effect=error), \
                patch.object(launch, '_preflight') as preflight, \
                patch.object(launch.launcher, 'launch') as provider, \
                patch.object(launch.launcher.launcher_binding, 'record_refusal') as record:
            with self.assertRaises(KaizenDenied) as caught:
                launch.join(LEAF, {'--campaign': str(campaign)})
        denied = caught.exception
        preflight.assert_not_called()
        provider.assert_not_called()
        record.assert_called_once_with({'binding': OPAQUE}, denied)
        canonical = denied.payload()
        self.assertEqual(canonical['message'], str(error))
        self.assertEqual(canonical['required_action'], error.required_action)
        with catalogue.using_language('spanish'):
            human = render_denial(denied)
            self.assertIn('--trabajadores', human['required_action'])
            self.assertNotEqual(human['message'], canonical['message'])
        for structured in (False, True):
            stderr = io.StringIO()
            argv = ['manage', 'engines', 'reprose', '--campaign', str(campaign)]
            if structured:
                argv.append('--output_json')
            with catalogue.using_language('spanish'), redirect_stderr(stderr), \
                    patch.object(runner, '_resolve_service', side_effect=denied):
                self.assertEqual(runner.savmi_main(argv), 2)
            if structured:
                self.assertEqual(json.loads(stderr.getvalue())['message'], str(error))
            else:
                self.assertIn('--trabajadores', stderr.getvalue())
        self.assertEqual(denied.payload(), canonical)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.settings', 'kaizen_components.manage.engine_launch_service'],
}
