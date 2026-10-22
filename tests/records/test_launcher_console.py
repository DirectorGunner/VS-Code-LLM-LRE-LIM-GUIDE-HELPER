"""Private launch consoles preserve their proof grammar under a Spanish public CLI."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from kaizen_components import output, paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.reprose_engine.controllers import launcher_binding, launcher_refusal
from kaizen_components.reprose_engine.controllers.launcher_console import controller_console
from kaizen_components.savmi import catalogue, entrypoint, runner


MARKER = launcher_binding.ENVIRONMENT_KEY
ARGV = ['manage', 'engines', 'reprose', '--campaign', 'owner path/campaign.json', '--workers', '1']


class LauncherConsoleChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.enterContext(patch.dict(os.environ))
        os.environ.pop(MARKER, None)
        self.enterContext(catalogue.using_language('spanish'))
        self.directory = Path('campaign/process/controllers')
        self.row = {'index': 1, 'pid': 202, 'launch_token': '1' * 32,
                    'birth_identity': self.identity(202)}
        self.payload = {'launch_id': '20260924T064003-' + 'a' * 32, 'controllers': [self.row]}
        self.binding = {'launch_id': self.payload['launch_id'], 'index': 1, 'token': '1' * 32,
                        'root_identity': self.identity(202), 'controller_identity': self.identity(404),
                        'relationship': 'parent'}

    @staticmethod
    def identity(pid):
        return {'state': 'ok', 'pid': pid, 'creation_time_100ns': 134334938970000000 + pid,
                'image_path': str(Path('python.exe').absolute())}

    def run_console(self, callback, *, marked=True, argv=None):
        if marked:
            os.environ[MARKER] = 'routing-only-fixture'
        original = list(ARGV if argv is None else argv)
        selected = list(original)
        stream = io.StringIO()
        with patch.object(runner, 'savmi_main', side_effect=callback) as dispatch, \
                redirect_stdout(stream), redirect_stderr(stream):
            result = entrypoint.main(selected)
        dispatch.assert_called_once_with(original)
        self.assertEqual(selected, original)
        self.assertEqual(catalogue.active_language(), 'spanish')
        return result, stream.getvalue()

    def parsed(self, console):
        return launcher_refusal._refusal(self.directory, self.payload, self.row, console.encode('utf-8'))

    def test_bound_denial_uses_canonical_action_label_and_unchanged_proof(self):
        def dispatch(argv):
            self.assertEqual(catalogue.active_language(), 'english')
            self.assertEqual(os.environ[MARKER], 'routing-only-fixture')
            launcher_binding.record_refusal(self.binding, ValueError('owner diagnostic'))
            return output.emit_error({'code': 'DENIED_ENGINE_CAMPAIGN', 'message': 'owner diagnostic',
                                      'required_action': 'inspect', 'exit_code': 2})
        result, console = self.run_console(dispatch)
        self.assertEqual(result, 2)
        self.assertTrue(console.endswith('DENIED_ENGINE_CAMPAIGN: owner diagnostic\nrequired_action: inspect\n'))
        self.assertEqual(self.parsed(console), {'kind': 'bound-startup-refused',
                                              'controller_identity': self.identity(404)})
        self.assertEqual(os.environ[MARKER], 'routing-only-fixture')

    def test_bound_zero_pass_success_matches_exact_controller_suffix(self):
        event = {'event': 'controller-end', 'before_controller_creation': True, 'passes_run': 0,
                 'stop_reason': 'stop-file', 'owner': 'codex-404', 'campaign_completed': 2, 'campaign_total': 5,
                 'launcher_binding': self.binding}
        def dispatch(argv):
            print(json.dumps(event, sort_keys=True))
            return output.emit({'message': catalogue.word('engine.launch.completed', owner='codex-404',
                                stop_reason='stop-file', passes_run=0, campaign_completed=2, campaign_total=5)})
        result, console = self.run_console(dispatch)
        self.assertEqual(result, 0)
        self.assertTrue(console.endswith('controller codex-404 ended: stop-file after 0 pass(es), campaign at 2/5\nOK\n'))
        self.assertIsNotNone(self.parsed(console))
        self.assertIsNone(self.parsed(console.replace('0 pass(es)', '1 pass(es)')))
        self.assertIsNone(self.parsed(console.replace('2/5\nOK\n', '2/5\n')))

    def test_self_admission_form_keeps_exact_recovery_action(self):
        path = self.directory / ('launcher-recovery-' + self.payload['launch_id'] + '.json')
        message = f'launcher admission refused by unresolved recovery: {paths.shown_path(path)} (pids: 202; pid 202 is active)'
        action = launcher_refusal._REQUIRED_ACTION.removeprefix('required_action: ')
        result, console = self.run_console(lambda argv: output.emit_error(
            {'code': 'DENIED_ENGINE_LAUNCH', 'message': message, 'required_action': action, 'exit_code': 2}))
        self.assertEqual(result, 2)
        self.assertEqual(self.parsed(console), {'kind': 'self-admission-refused'})

    def test_unbound_public_call_keeps_spanish(self):
        result, console = self.run_console(lambda argv: output.emit_error(
            {'code': 'DENIED_FIXTURE', 'required_action': 'owner text', 'exit_code': 2}), marked=False)
        self.assertEqual(result, 2)
        self.assertEqual(console, 'DENIED_FIXTURE\nAcción requerida: owner text\n')

    def test_other_selector_triples_and_private_bridges_keep_spanish(self):
        os.environ[MARKER] = 'routing-only-fixture'
        for argv in ([], ['manage'], ['manage', 'engines'], ['manage', 'engines', 'other'],
                     ['scope', 'engines', 'reprose'], ['gestionar', 'motores', 'reprose'],
                     ['daemon'], ['profile-store'], ['capability-snapshot'], ['runtime-availability']):
            with self.subTest(argv=argv), controller_console(argv):
                self.assertEqual(catalogue.active_language(), 'spanish')
        def bridge(argv):
            self.assertEqual(catalogue.active_language(), 'spanish')
            return 7
        with patch.object(entrypoint, '_run_bridge', side_effect=bridge) as dispatch:
            self.assertEqual(entrypoint.main(['profile-store']), 7)
        dispatch.assert_called_once_with(['profile-store'])

    def test_language_scope_includes_entrypoint_denial_emission(self):
        os.environ[MARKER] = 'routing-only-fixture'
        denial = KaizenDenied('DENIED_FIXTURE', {'required_action': 'owner text'}, exit_code=2)
        stream = io.StringIO()
        with patch.object(entrypoint, 'root_matches', side_effect=denial), redirect_stderr(stream):
            self.assertEqual(entrypoint.main(ARGV), 2)
        self.assertEqual(stream.getvalue(), 'DENIED_FIXTURE\nrequired_action: owner text\n')
        self.assertEqual(catalogue.active_language(), 'spanish')

    def test_malformed_marker_reaches_original_validator_and_is_consumed_there(self):
        for marker in ('', 'malformed'):
            with self.subTest(marker=marker):
                os.environ[MARKER] = marker
                def dispatch(argv):
                    self.assertEqual(catalogue.active_language(), 'english')
                    self.assertEqual(os.environ[MARKER], marker)
                    return launcher_binding.capture(Path('.'), None, windows=True)
                with patch.object(runner, 'savmi_main', side_effect=dispatch), \
                        self.assertRaisesRegex(launcher_binding.ControllerError, 'launch binding is malformed'):
                    entrypoint.main(ARGV)
                self.assertNotIn(MARKER, os.environ)
                self.assertEqual(catalogue.active_language(), 'spanish')

    def test_unhandled_error_restores_language_and_does_not_consume_marker(self):
        os.environ[MARKER] = 'routing-only-fixture'
        error = RuntimeError('opaque failure')
        with patch.object(runner, 'savmi_main', side_effect=error), self.assertRaises(RuntimeError) as caught:
            entrypoint.main(ARGV)
        self.assertIs(caught.exception, error)
        self.assertEqual(catalogue.active_language(), 'spanish')
        self.assertEqual(os.environ[MARKER], 'routing-only-fixture')

    def test_none_argv_reads_existing_process_arguments_without_mutation(self):
        os.environ[MARKER] = 'routing-only-fixture'
        selected = ['kaizen.py', *ARGV]
        def dispatch(argv):
            self.assertEqual(argv, ARGV)
            self.assertEqual(catalogue.active_language(), 'english')
            return 4
        with patch.object(sys, 'argv', selected), patch.object(runner, 'savmi_main', side_effect=dispatch):
            self.assertEqual(entrypoint.main(), 4)
            self.assertEqual(sys.argv, ['kaizen.py', *ARGV])
        self.assertEqual(catalogue.active_language(), 'spanish')

    def test_console_language_does_not_relax_token_or_extra_work_validation(self):
        def dispatch(argv):
            launcher_binding.record_refusal(self.binding, ValueError('owner diagnostic'))
            return output.emit_error({'code': 'DENIED_FIXTURE', 'required_action': 'inspect'})
        _, console = self.run_console(dispatch)
        self.assertIsNotNone(self.parsed(console))
        self.assertIsNone(self.parsed(console + '{"event":"controller-start"}\n'))
        lines = console.splitlines(True)
        event = json.loads(lines[0])
        wrong = deepcopy(event)
        wrong['launcher_binding']['token'] = 'f' * 32
        self.assertIsNone(self.parsed(json.dumps(wrong) + '\n' + ''.join(lines[1:])))
        wrong = deepcopy(event)
        wrong['before_cooperative_join'] = False
        self.assertIsNone(self.parsed(json.dumps(wrong) + '\n' + ''.join(lines[1:])))

    def test_redirected_streams_end_lines_with_line_feed_and_others_are_left_alone(self):
        class Terminal(io.BytesIO):
            def isatty(self):
                return True
        def dispatch(argv):
            print('answer')
            return output.emit_error({'code': 'DENIED_FIXTURE', 'exit_code': 2})
        for raw, ending in ((io.BytesIO, b'\n'), (Terminal, b'\r\n')):
            with self.subTest(raw=raw.__name__):
                streams = [io.TextIOWrapper(raw(), encoding='utf-8', newline='\r\n') for _ in range(2)]
                with patch.object(runner, 'savmi_main', side_effect=dispatch), \
                        redirect_stdout(streams[0]), redirect_stderr(streams[1]):
                    self.assertEqual(entrypoint.main(ARGV), 2)
                for stream in streams:
                    stream.flush()
                self.assertEqual([stream.buffer.getvalue() for stream in streams],
                                 [b'answer' + ending, b'DENIED_FIXTURE' + ending])
        with patch.object(runner, 'savmi_main', return_value=0), patch.object(sys, 'stdout', None), \
                patch.object(sys, 'stderr', None):
            self.assertEqual(entrypoint.main(ARGV), 0)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.controllers.launcher_console',
                 'kaizen_components.savmi.entrypoint'],
}
