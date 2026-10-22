"""Campaign refusal displays preserve canonical evidence, validation and rollback behavior."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import inspect
import io
import json
from pathlib import Path
from types import CodeType, SimpleNamespace
from typing import TypeVar
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.message_display import render_error
from kaizen_components.reprose_engine import campaign_init as init, campaign_layout as layout, serialization
from kaizen_components.reprose_engine.campaign import campaign_commands as cli, configuration as config
from kaizen_components.reprose_engine.campaign import configuration_files as config_files
from kaizen_components.savmi import catalogue


OPAQUE = 'owner ñ {literal} --help'
# The exception a failure expects and returns.
Caught = TypeVar('Caught', bound=BaseException)


class CampaignValidationChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def failure(self, callback, *args, error_type: type[Caught] = config.PipelineError, **kwargs) -> Caught:
        with self.assertRaises(error_type) as caught:
            callback(*args, **kwargs)
        return caught.exception

    def languages(self, error, expected, *preserved):
        self.assertEqual((str(error), error.args), (expected, (expected,)))
        before = serialization.canonical_bytes({'error': str(error)})
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                rendered = render_error(error)
            self.assertEqual(rendered == expected, language == 'english')
            for value in preserved:
                self.assertIn(value, rendered)
            self.assertEqual(serialization.canonical_bytes({'error': str(error)}), before)
        return rendered

    def test_strict_json_keeps_nested_cause_and_canonical_bytes(self):
        cases = ((b'{"x":1,"x":2}', 'duplicate JSON key: x', 'clave JSON duplicada: x'),
                 (b'{"x":NaN}', 'non-finite JSON number: NaN', 'número JSON no finito: NaN'))
        for raw, detail, translated_detail in cases:
            with self.subTest(raw=raw), patch.object(Path, 'read_bytes', return_value=raw):
                error = self.failure(config_files._load_json, Path('input.json'))
            self.assertIs(type(error.__cause__), ValueError)
            self.assertEqual(str(error.__cause__), detail)
            rendered = self.languages(error, 'cannot load strict JSON from input.json: ' + detail)
            self.assertIn(translated_detail, rendered)

    def test_opaque_io_details_are_not_translated(self):
        upstream = OSError(OPAQUE)
        with patch.object(config_files.serialization, 'file_digest', side_effect=upstream):
            error = self.failure(config_files._sha256_file, Path('hash.json'))
        self.assertIs(error.__cause__, upstream)
        self.languages(error, 'cannot hash hash.json: ' + OPAQUE, OPAQUE)
        upstream.args = ('changed after capture',)
        self.assertIn(OPAQUE, render_error(error))
        self.assertNotIn('changed after capture', render_error(error))

    def test_each_original_capture_formats_once(self):
        calls = []
        class Changing:
            def __format__(self, specification):
                calls.append(specification)
                return 'opaque:' + str(len(calls))
            def __str__(self):
                raise AssertionError('default formatting was changed to str')
        key = Changing()
        error = self.failure(config_files._duplicate_rejecting_object, [(key, 1), (key, 2)], error_type=ValueError)
        self.languages(error, 'duplicate JSON key: opaque:1', 'opaque:1')
        self.assertEqual(calls, [''])

    def test_local_config_label_is_owned_but_external_label_is_opaque(self):
        nonfile = SimpleNamespace(st_mode=0, st_file_attributes=0)
        with patch.object(layout, 'config_for', return_value=Path('campaign.json')), \
                patch.object(layout, 'work_folder', return_value=Path('work')), \
                patch.object(config.os, 'lstat', return_value=nonfile), \
                patch.object(config_files, 'shown_location', return_value='shown.json'):
            error = self.failure(config._campaign_folders, Path('input'))
            external = self.failure(config_files._plain_file, Path('input'), label=OPAQUE)
        rendered = self.languages(error, 'campaign config must be a plain file: shown.json')
        self.assertIn('configuración de la campaña', rendered)
        self.languages(external, OPAQUE + ' must be a plain file: shown.json', OPAQUE)

    def test_path_and_hash_validation_preserve_opaque_field_values(self):
        cases = ((config_files._configured_file, (Path('root'), ''), ' path must be a nonempty string'),
                 (config_files._configured_directory, (Path('root'), 1), ' path must be a nonempty string'),
                 (config._required_hash, ('A' * 64,), ' must be a lowercase SHA-256'))
        for function, args, suffix in cases:
            with self.subTest(function=function.__name__):
                self.languages(self.failure(function, *args, label=OPAQUE), OPAQUE + suffix, OPAQUE)

    def test_owned_source_fallback_does_not_replace_denial_codes(self):
        with patch.object(config.paths, 'resolve_user_path', side_effect=ValueError(OPAQUE)), \
                patch.object(config.paths, 'shown_path', return_value='source'):
            error = self.failure(config.stored_source_root, 'source')
        rendered = self.languages(error, 'source root refused (unresolvable): source')
        self.assertIn('(no se puede resolver)', rendered)
        denied = KaizenDenied('DENIED_OWNER', {'message': OPAQUE})
        with patch.object(config.paths, 'resolve_user_path', side_effect=denied), \
                patch.object(config.paths, 'shown_path', return_value='source'):
            error = self.failure(config.stored_source_root, 'source')
        self.languages(error, 'source root refused (DENIED_OWNER): source', 'DENIED_OWNER')

    def test_pin_shapes_duplicates_and_explicit_hash_labels(self):
        current = {'parser': 'a' * 64}
        cases = (({'superseded_tool_hashes': {}}, 'superseded_tool_hashes must be an array'),
                 ({'superseded_tool_hashes': [{}]}, 'each superseded tool-hash entry declares exactly parser'),
                 ({'superseded_tool_hashes': [current]}, 'a superseded tool-hash entry equals the current pins'),
                 ({'superseded_tool_hashes': [{'parser': 'b' * 64}] * 2},
                  'a superseded tool-hash entry is declared twice'))
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.languages(self.failure(config._superseded_tool_hashes, raw, current), expected)
        error = self.failure(config._superseded_tool_hashes, {'superseded_tool_hashes': [{'parser': 'bad'}]}, current)
        rendered = self.languages(error, 'superseded parser hash must be a lowercase SHA-256', 'parser')
        self.assertIn('hash sustituido de parser', rendered)

    def test_completion_shape_and_boolean_checks_remain_strict(self):
        required = {'kind': 'owner-kind', 'working_root': 'root', 'binds_policy': True, 'binds_tool_hashes': True}
        cases = (({'accepted_completions': {}}, 'accepted_completions must be an array'),
                 ({'accepted_completions': [{}]},
                  'each accepted completion declares exactly binds_policy, binds_tool_hashes, kind, working_root, '
                  'optionally superseded_working_roots'),
                 ({'accepted_completions': [{**required, 'kind': config.ENGINE_COMPLETION_KIND}]},
                  'accepted completion kind must be a nonempty string other than ' + config.ENGINE_COMPLETION_KIND),
                 ({'accepted_completions': [{**required, 'binds_policy': 1}]},
                  'accepted completion binds_policy must be true or false: owner-kind'))
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.languages(self.failure(config._accepted_completions, Path('root'), raw), expected)

    def test_campaign_config_shape_checks_precede_path_work(self):
        cases = (([], 'campaign config must be a JSON object'), ({}, 'campaign config schema_version must be 1'),
                 ({'schema_version': 1}, 'campaign skill must be one path component'),
                 ({'schema_version': 1, 'skill': 'docs', 'authoring_mode': OPAQUE},
                  'campaign authoring_mode must be "file" or "span"'))
        for raw, expected in cases:
            with self.subTest(raw=raw), patch.object(config, '_campaign_folders', return_value=(Path('config'), Path('work'))), \
                    patch.object(config, '_load_json', return_value=raw), patch.object(config, 'stored_source_root') as root:
                error = self.failure(config._load_campaign, Path('config'), replay_tool_drift=False)
                root.assert_not_called()
            self.languages(error, expected)

    def test_manifest_relative_names_and_duplicate_rows(self):
        for value, expected in (('', 'rel must be a nonempty POSIX path'),
                                ('../x', 'rel is not canonical: ../x'), ('other/x', 'rel must begin with docs/')):
            self.languages(self.failure(config._normalise_rel, value, 'docs'), expected)
        campaign = SimpleNamespace(raw={'source_manifest_sha256': 'digest'}, source_manifest=Path('manifest'), skill='docs')
        cases = (({}, 'source manifest must contain an entries array'),
                 ({'entries': []}, 'manifest contains no rows for docs'),
                 ({'entries': [{'skill': 'docs', 'file': 'docs/a'}, {'skill': 'docs', 'file': 'docs/A'}]},
                  'duplicate or case-colliding manifest rel: docs/A'))
        for raw, expected in cases:
            with self.subTest(raw=raw), patch.dict(config._MANIFEST_MEMO, {}, clear=True), \
                    patch.object(config, '_load_json', return_value=raw):
                self.languages(self.failure(config._manifest_rels, campaign), expected)

    def test_verification_findings_and_codes_keep_their_canonical_contract(self):
        findings = [{'span_id': 'span', 'code': 'CODE', 'message': OPAQUE}]
        error = config.VerificationRejected(['CODE', 'OTHER'], findings)
        findings[0]['message'] = 'owner later mutation'
        expected_findings = ['span:CODE:' + OPAQUE]
        self.assertEqual(error.blocking_codes, ('CODE', 'OTHER'))
        self.assertEqual(config.rejection_findings(error), expected_findings)
        self.languages(error, 'submission failed deterministic verification: CODE,OTHER', 'CODE,OTHER')
        with catalogue.using_language('spanish'):
            self.assertEqual(config.rejection_findings(error), expected_findings)
        self.assertEqual(config.rejection_findings(config.VerificationRejected(['CODE'])), ['deterministic:CODE:'])

    def test_layout_refusals_precede_allocation_and_preserve_collision_cleanup(self):
        error = self.failure(layout.pair_for, OPAQUE, error_type=layout.CampaignLayoutError)
        self.languages(error, 'not a campaign ID: ' + repr(OPAQUE), repr(OPAQUE))
        with patch.object(layout, 'validate_subject', return_value='campaign source files'), \
                patch.object(Path, 'mkdir') as mkdir:
            error = self.failure(layout.allocate_campaign_pair, 'name', now=datetime(2026, 1, 1), error_type=ValueError)
            mkdir.assert_not_called()
        self.languages(error, 'allocation time must be timezone-aware')
        with patch.object(layout, 'validate_subject', return_value='campaign_source_files'), \
                patch.object(layout, 'MAX_COLLISION_MINUTES', 0), patch.object(layout, 'format_work_name', return_value='ID'), \
                patch.object(Path, 'mkdir', side_effect=[None, None, None, FileExistsError()]), \
                patch.object(Path, 'rmdir') as remove:
            error = self.failure(layout.allocate_campaign_pair, 'name', now=datetime(2026, 1, 1, tzinfo=timezone.utc),
                                 error_type=FileExistsError)
            remove.assert_called_once_with()
        self.languages(error, 'no free campaign ID remained in the bounded minute allocation window')

    def test_allocated_pair_refusal_keeps_nested_ownership(self):
        folder, work = Path('campaign-a'), Path('campaign-b')
        with patch.object(layout, 'require_campaign_folder', return_value=folder), \
                patch.object(layout, 'require_work_folder', return_value=work), patch.object(layout, 'pair', return_value=()):
            error = self.failure(init._require_allocated, folder, work, error_type=init.InitError)
        self.assertIsInstance(error.__cause__, init.WorkContainmentError)
        rendered = self.languages(error, 'campaign root refused: campaign-files folder and work folder name different campaigns: '
                                  'campaign-a, campaign-b', 'campaign-a', 'campaign-b')
        self.assertIn('nombran campañas distintas', rendered)

    def test_mode_repr_and_success_values_are_unchanged(self):
        self.assertIsNone(init._checked_mode(None))
        self.assertEqual(init._checked_mode('span'), 'span')
        error = self.failure(init._checked_mode, OPAQUE, error_type=init.InitError)
        self.languages(error, "authoring mode must be one of ['file', 'span'], not " + repr(OPAQUE), repr(OPAQUE))
        self.assertEqual(config._normalise_rel('docs/a.md', 'docs'), 'docs/a.md')
        self.assertEqual(config._required_hash('a' * 64, label=OPAQUE), 'a' * 64)
        self.assertEqual(config_files._canonical_bytes({'owner': OPAQUE}),
                         serialization.canonical_bytes({'owner': OPAQUE}, ascii_only=False, newline=False))

    def test_repin_remedy_uses_active_command_tokens_without_changing_evidence(self):
        raw = {'schema_version': 1, 'parser_sha256': 'a' * 64, 'content_catalog_sha256': 'b' * 64}
        with patch.object(config, 'load_campaign_for_replay'), \
                patch.object(Path, 'read_bytes', return_value=b'original'), \
                patch.object(config, '_load_json', return_value=raw), patch.object(init.tool_identity, 'TOOL_PACKAGES', {'parser': 'x'}), \
                patch.object(init.tool_identity, 'engine_tool_hashes', return_value={'parser': 'c' * 64}), \
                patch.object(init, '_replace_file') as replace:
            error = self.failure(init._repin_locked, Path('campaign.json'), error_type=init.InitError)
            replace.assert_not_called()
        expected = ('Use kaizen.py manage engines reprose --preview_templates "campaign.json" --output_json '
                    'and its activation command to update pinned classification.')
        rendered = self.languages(error, expected, 'campaign.json')
        with catalogue.using_language('spanish'):
            for key in ('family.manage', 'area.engines', 'verb.reprose', 'flag.preview_templates', 'flag.output_json'):
                self.assertIn(catalogue.word(key), rendered)

    def test_forwarded_exception_uses_original_str_semantics_and_preserves_custom_text(self):
        calls = []
        class Custom(config.PipelineError):
            def __str__(self):
                calls.append('str')
                return OPAQUE
            def __format__(self, specification):
                raise AssertionError('explicit str conversion was lost')
        upstream = Custom()
        with patch.object(config, 'load_campaign_for_replay'), \
                patch.object(Path, 'read_bytes', return_value=b'original'), \
                patch.object(config, '_load_json', side_effect=upstream):
            error = self.failure(init._repin_locked, Path('campaign.json'), error_type=init.InitError)
        self.assertIs(error.__cause__, upstream)
        self.assertEqual(calls, ['str'])
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                self.assertEqual(render_error(error), OPAQUE)
        self.assertEqual(calls, ['str'])

    def test_initialize_rollback_does_not_replace_the_owned_error(self):
        upstream = self.failure(init._checked_mode, OPAQUE, error_type=init.InitError)
        with patch.object(init, '_require_allocated', return_value=(Path('campaign'), Path('work'))), \
                patch.object(init, '_refuse_occupied'), patch.object(init, '_resolved_source', side_effect=upstream), \
                patch.object(init, '_roll_back') as rollback:
            error = self.failure(init.initialize, Path('source'), 'skill', Path('campaign'), Path('work'), error_type=init.InitError)
        self.assertIs(error, upstream)
        rollback.assert_called_once_with([], Path('campaign'), Path('work'))

    def test_allocated_folders_remain_retained_on_failure(self):
        upstream = self.failure(init._checked_mode, OPAQUE, error_type=init.InitError)
        allocated = layout.CampaignPair('ID', Path('campaign'), Path('work'))
        with patch.object(init, 'validate_subject', return_value='valid_source_files'), \
                patch.object(init, '_resolved_source', return_value=(Path('source'), ())), \
                patch.object(layout, 'allocate_campaign_pair', return_value=allocated), \
                patch.object(init, 'initialize', side_effect=upstream), patch.object(init, '_remove_empty') as remove, \
                patch.object(Path, 'exists', return_value=True), patch.object(init.paths, 'stored_path', side_effect=str), \
                patch.object(init.campaign_rows, 'register') as register:
            error = self.failure(init.create_campaign, 'name', Path('source'), 'skill', error_type=init.InitError)
        self.assertEqual(remove.call_count, 2)
        register.assert_not_called()
        self.assertIs(error.__cause__, upstream)
        self.languages(error, str(upstream) + '; allocated folders kept because they hold files: campaign, work', OPAQUE)

    def test_deal_integrity_refusal_remains_disabled_in_optimized_python(self):
        source = inspect.getsource(init)
        def function_code(optimization):
            module = compile(source, init.__file__, 'exec', optimize=optimization)
            return next(item for item in module.co_consts if isinstance(item, CodeType) and item.co_name == 'initialize_shards')
        key = 'campaign.validation.init.deal_integrity'
        self.assertIn(key, function_code(0).co_consts)
        self.assertNotIn(key, function_code(1).co_consts)

    def test_public_boundary_translates_stderr_and_preserves_stdout_json(self):
        error = self.failure(config._normalise_rel, '', 'skill')
        stdout, stderr = io.StringIO(), io.StringIO()
        with catalogue.using_language('spanish'), patch.object(cli, 'load_campaign', side_effect=error), \
                redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(['--campaign', 'campaign.json', 'status'])
        self.assertEqual(code, config.EXIT_ERROR)
        self.assertEqual(json.loads(stdout.getvalue())['error'], 'rel must be a nonempty POSIX path')
        self.assertIn('rel debe ser una ruta POSIX no vacía', stderr.getvalue())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.campaign.configuration',
                 'kaizen_components.reprose_engine.campaign.configuration_files',
                 'kaizen_components.reprose_engine.campaign_init', 'kaizen_components.reprose_engine.campaign_layout'],
}
