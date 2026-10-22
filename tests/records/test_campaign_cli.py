"""Human campaign aliases preserve domain arguments and canonical output without campaign work."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import unicodedata
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.reprose_engine.campaign import campaign_commands as cli, campaign_language as language
from kaizen_components.savmi import catalogue


OPAQUE = 'archivo ñ {field} --ayuda.md'
CASES = (
    ('prepare', ['--rel', OPAQUE], 'preparar', ['--ruta-relativa', OPAQUE]),
    ('verify', ['--rel', OPAQUE, '--patches', 'parches.json'], 'verificar', ['--ruta-relativa', OPAQUE, '--parches', 'parches.json']),
    ('integrate', ['--rel', OPAQUE, '--patches', 'p.json', '--review', 'r.json'], 'integrar',
     ['--ruta-relativa', OPAQUE, '--parches', 'p.json', '--revisión', 'r.json']),
    ('reprocess', ['--rel', OPAQUE, '--completion-sha256', 'a' * 64, '--apply'], 'reprocesar',
     ['--ruta-relativa', OPAQUE, '--sha256-de-finalización', 'a' * 64, '--aplicar']),
    ('status', [], 'estado', []), ('purge', [], 'purgar', []),
    ('scan', ['--limit', '3'], 'explorar', ['--límite', '3']),
    ('contract', [], 'contrato', []), ('repin', [], 'volver-a-fijar', []),
)


class CampaignLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def capture(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_nine_commands_accept_english_spanish_and_mixed_opaque_arguments(self):
        with catalogue.using_language('spanish'):
            for canonical, args, spanish, translated in CASES:
                expected = vars(cli._parser().parse_args(['--campaign', OPAQUE, canonical, *args]))
                for argv in ([canonical, *args], [spanish, *translated], [canonical, *translated]):
                    with self.subTest(command=canonical, argv=argv):
                        result = vars(cli._parser().parse_args(['--campaña', OPAQUE, *argv]))
                        self.assertEqual(result, expected)
                        self.assertEqual(result['command'], canonical)
                        self.assertEqual(result['campaign'], OPAQUE)

    def test_every_dispatch_keeps_exact_requests_and_canonical_json(self):
        campaign = object()
        result = {'schema_version': 1, 'kind': 'unchanged', 'rel': OPAQUE, 'source_sha256': 'a' * 64,
                  'spans': [1, 2], 'report_path': 'report.json', 'state': 'accepted',
                  'verification': {'verdict': 'passed', 'blocking_codes': []}, 'rendered_sha256': 'b' * 64,
                  'working_path': 'work.md', 'task_id': 7}
        purged = {'campaign_id': 'campaign_fixture', 'name': 'Owner name', 'tasks_removed': 2}
        with ExitStack() as stack, catalogue.using_language('spanish'):
            calls = {}
            for owner, name in ((cli, 'prepare_packet'), (cli, 'verify_submission'), (cli, 'integrate_submission'),
                    (cli, 'status_campaign'), (cli.reprocessing, 'reprocess'), (cli.preflight, 'scan_manifest'),
                    (cli.campaign_init, 'repin'), (cli.authoring, 'authoring_payload')):
                calls[name] = stack.enter_context(patch.object(owner, name, return_value=result))
            calls['purge'] = stack.enter_context(patch.object(cli.campaign_rows, 'purge', return_value=purged))
            stack.enter_context(patch.object(cli, 'load_campaign', return_value=campaign))
            stack.enter_context(patch.object(cli, 'load_campaign_for_replay', return_value=campaign))
            stack.enter_context(patch.object(cli.campaign_layout, 'config_for', return_value=Path('fixture/campaign.json')))
            stack.enter_context(patch.object(cli.campaign_layout, 'campaign_id', return_value='campaign_fixture'))
            for canonical, _args, spanish, translated in CASES:
                for item in calls.values():
                    item.reset_mock()
                code, out, err = self.capture(['--campaña', 'fixture/campaign.json', spanish, *translated])
                self.assertEqual((code, err), (0, ''))
                payload = json.loads(out)
                expected = cli._stdout_projection(canonical, result)
                if canonical == 'purge':
                    expected = {'schema_version': cli.SCHEMA_VERSION, 'kind': 'reprose-campaign-purge', **purged}
                self.assertEqual(payload, expected)
                expected_calls = {
                    'prepare': ('prepare_packet', (campaign, OPAQUE), {}),
                    'verify': ('verify_submission', (campaign, OPAQUE, Path('parches.json')), {}),
                    'integrate': ('integrate_submission', (campaign, OPAQUE, Path('p.json'), Path('r.json')), {}),
                    'reprocess': ('reprocess', (campaign, OPAQUE), {'completion_sha256': 'a' * 64, 'apply': True}),
                    'status': ('status_campaign', (campaign,), {}),
                    'purge': ('purge', ('campaign_fixture',), {}),
                    'scan': ('scan_manifest', (campaign,), {'limit': 3}),
                    'contract': ('authoring_payload', (), {}),
                    'repin': ('repin', (Path('fixture/campaign.json'),), {}),
                }
                name, args, kwargs = expected_calls[canonical]
                calls[name].assert_called_once_with(*args, **kwargs)
                self.assertEqual(sum(item.call_count for item in calls.values()), 1)

    def test_all_help_levels_stop_before_campaign_loading(self):
        with catalogue.using_language('spanish'), patch.object(cli, 'load_campaign', side_effect=AssertionError('load')):
            for prefix in [[], *[[entry[2]] for entry in CASES]]:
                for help_flag in ('--help', '--ayuda', '-h'):
                    code, out, err = self.capture([*prefix, help_flag])
                    self.assertEqual((code, err), (0, ''))
                    self.assertIn('uso: reprose-campaign', out)
                    self.assertIn('opciones:', out)
                    self.assertNotIn('show this help', out)
                    self.assertNotIn('{apply}', out)
                    self.assertNotIn('{command}', out)

    def test_usage_errors_show_argument_diagnostic_usage_and_recovery(self):
        with catalogue.using_language('spanish'), patch.object(cli, 'load_campaign') as load:
            for argv in ([], ['desconocido'], ['preparar'], ['estado', '--desconocida'], ['explorar', '--límite', 'x'], ['--camp', 'x', 'estado']):
                with self.subTest(argv=argv):
                    code, out, err = self.capture(argv)
                    self.assertEqual((code, out), (2, ''))
                    self.assertIn('DENIED_CAMPAIGN_USAGE', err)
                    self.assertIn('no son válidos', err)
                    self.assertIn('uso: reprose-campaign', err)
                    self.assertIn('--ayuda', err)
                    self.assertNotIn('Traceback', err)
            self.assertIn('--ruta-relativa', self.capture(['preparar'])[2])
            load.assert_not_called()

    def test_each_command_shows_the_usage_prefix_once_and_names_its_own_help(self):
        names = [(canonical, spanish) for canonical, _args, spanish, _translated in CASES]
        names.append(('conformance', 'conformidad'))
        # The commands whose own parser refuses them when they are given alone.
        refused = {'prepare', 'verify', 'integrate', 'reprocess', 'conformance'}
        for language, prefix, flag, action in (('english', 'usage: ', '--help', 'run reprose-campaign {} --help,'),
                                               ('spanish', 'uso: ', '--ayuda', 'ejecuta reprose-campaign {} --ayuda,')):
            with catalogue.using_language(language), patch.object(cli, 'load_campaign', side_effect=AssertionError):
                for canonical, spanish in names:
                    command = canonical if language == 'english' else spanish
                    with self.subTest(language=language, command=command):
                        code, out, err = self.capture([command, flag])
                        self.assertEqual((code, out.count(prefix), err), (0, 1, ''))
                        self.assertTrue(out.startswith(f'{prefix}reprose-campaign {command} ['), out[:80])
                        if canonical in refused:
                            code, out, err = self.capture([command])
                            self.assertEqual((code, out, err.count(prefix)), (2, '', 1))
                            self.assertIn(f'\n{prefix}reprose-campaign {command} [', err)
                            self.assertIn(action.format(command), err)

    def test_unicode_equal_forms_defaults_and_root_position(self):
        with catalogue.using_language('spanish'):
            argv = [unicodedata.normalize('NFD', '--CAMPAÑA=ñ {raw}'), 'PREPARAR', '--RUTA-RELATIVA=' + OPAQUE]
            result = cli._parser().parse_args(argv)
            self.assertEqual((result.command, result.campaign, result.rel), ('prepare', unicodedata.normalize('NFD', 'ñ {raw}'), OPAQUE))
            self.assertIsNone(cli._parser().parse_args(['estado']).campaign)
            self.assertFalse(cli._parser().parse_args(['reprocesar', '--ruta-relativa', 'r', '--sha256-de-finalización', 'a']).apply)
            with self.assertRaises(KaizenDenied):
                cli._parser().parse_args(['estado', '--campaña', 'x'])

    def test_runtime_errors_and_incomplete_result_keep_existing_contract(self):
        detail = 'provider bytes {literal} --ayuda ñ'
        with catalogue.using_language('spanish'), patch.object(cli, 'load_campaign', side_effect=cli.PipelineError(detail)):
            code, out, err = self.capture(['--campaña', 'fixture-campaign', 'estado'])
            self.assertEqual(code, cli.EXIT_ERROR)
            self.assertEqual(json.loads(out)['error'], detail)
            self.assertEqual(err, 'reprose: ' + detail + '\n')
        rejected = {'schema_version': 1, 'kind': 'check', 'state': 'deterministic-reject',
                    'verification': {'verdict': 'failed', 'blocking_codes': ['CODE']}, 'report_path': 'r'}
        with catalogue.using_language('spanish'), patch.object(cli, 'load_campaign', return_value=object()), \
                patch.object(cli, 'verify_submission', return_value=rejected):
            self.assertEqual(self.capture(['--campaña', 'fixture-campaign', 'verificar',
                                           '--ruta-relativa', 'r', '--parches', 'p'])[0], cli.EXIT_INCOMPLETE)

    def test_collision_domains_and_bad_words_fall_back_to_english_and_the_command_runs(self):
        detail = 'fixture campaign stops here'
        for words in ({'campaign.command.prepare': 'verify'}, {'campaign.flag.rel': '--patches'},
                      {'campaign.flag.campaign': '--help'}, {'campaign.flag.limit': 'limit'}):
            with self.subTest(words=words):
                def imports(owner, language):
                    name = f"{owner}.languages.{language}"
                    if name == 'kaizen_components.manage.languages.campaign_fixture':
                        return (words,)
                    raise ModuleNotFoundError(name=name)
                with patch.object(catalogue, 'load_parts', side_effect=imports), \
                        patch.object(catalogue, 'pack_name', return_value='campaign_fixture'), \
                        patch.object(cli, 'load_campaign', side_effect=cli.PipelineError(detail)) as load:
                    catalogue.forget()
                    code, out, err = self.capture(['--campaign', 'fixture-campaign', 'status'])
                    self.assertEqual(code, cli.EXIT_ERROR)
                    load.assert_called_once()
                    [key] = words
                    warning = next(warning for warning in catalogue.language_warnings() if warning['key'] == key)
                    self.assertEqual(warning['language'], 'campaign_fixture')
                    # The warnings follow the campaign's own lines on stderr and never join its canonical stdout.
                    first, rest = err.split('\n', 1)
                    self.assertEqual(first, 'reprose: ' + detail)
                    self.assertTrue(rest.startswith('language_warnings: '))
                    self.assertIn(json.dumps(key), rest)
                    self.assertNotIn('language_warnings', out)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.campaign.campaign_language',
                 'kaizen_components.reprose_engine.campaign.campaign_commands'],
}
