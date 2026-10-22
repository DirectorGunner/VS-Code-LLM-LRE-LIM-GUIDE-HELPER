"""Template authority refusals translate without changing guards or retained evidence."""
from contextlib import ExitStack, nullcontext
from copy import deepcopy
import json
from pathlib import Path
import stat
from types import SimpleNamespace
import unittest
from unittest.mock import mock_open, patch

from kaizen_components.message_display import render_error
from kaizen_components.reprose_engine import campaign_authority, campaign_init, campaign_layout, tool_identity
from kaizen_components.reprose_engine.campaign import completion_catalog, configuration, configuration_files
from kaizen_components.reprose_engine.classification import activation, comparison, snapshots, ownership
from kaizen_components.reprose_engine.classification import authoring_units as authoring
from kaizen_components.reprose_engine.classification.bounded_regex import ClassificationError
from kaizen_components.reprose_engine.controllers import launcher
from kaizen_components.reprose_engine.database import status as database_status
from kaizen_components.reprose_engine.database.connection import DatabaseError
from kaizen_components.reprose_engine.monitor import controller_files
from kaizen_components.reprose_engine.verification import prose_units
from kaizen_components.savmi import catalogue


OPAQUE = 'owner ñ {literal} --help'


class TemplateAuthorityChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def failure(self, callback, *args, **kwargs):
        with self.assertRaises(ClassificationError) as caught:
            callback(*args, **kwargs)
        self.assertIs(type(caught.exception), ClassificationError)
        return caught.exception

    def languages(self, error, canonical, *opaque):
        self.assertEqual((str(error), error.args), (canonical, (canonical,)))
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                rendered = render_error(error)
            self.assertEqual(rendered == canonical, language == 'english')
            for value in opaque:
                self.assertIn(value, rendered)
            self.assertEqual((str(error), error.args), (canonical, (canonical,)))
        return rendered

    def test_baseline_duplicate_and_hash_guards_are_unchanged(self):
        record = json.dumps({'rel': OPAQUE}) + '\n'
        with patch('builtins.open', mock_open(read_data=record + record)):
            error = self.failure(comparison.load_baseline, Path('baseline.jsonl'))
        self.languages(error, 'duplicate baseline source relation')
        campaign = SimpleNamespace(raw={'content_baseline_sha256': 'a' * 64}, report_root=Path('reports'))
        with patch.object(configuration, '_plain_file', return_value=Path('baseline.jsonl')), \
                patch.object(Path, 'read_bytes', return_value=b'changed baseline'):
            error = self.failure(comparison.baseline_path, campaign)
        self.languages(error, 'retained content baseline hash mismatch')
        self.assertIsNone(comparison.baseline_path(SimpleNamespace(raw={})))

    def preview_context(self, stack, *, failures=(), saved=None, classified=()):
        campaign = SimpleNamespace(raw={'source_manifest_sha256': 'a' * 64}, root=Path('campaign'))
        stack.enter_context(patch.object(configuration, 'load_campaign_for_replay', return_value=campaign))
        stack.enter_context(patch.object(comparison, 'using_catalog', side_effect=lambda selected: nullcontext()))
        stack.enter_context(patch.object(tool_identity, 'engine_tool_hashes', return_value={'parser': 'p', 'verifier': 'v'}))
        stack.enter_context(patch.object(Path, 'read_bytes', return_value=b'canonical config'))
        stack.enter_context(patch.object(comparison, 'validate_fixtures', return_value={'failures': list(failures)}))
        stack.enter_context(patch.object(comparison, 'baseline_path', return_value=Path('baseline') if saved is not None else None))
        stack.enter_context(patch.object(comparison, 'load_baseline', return_value=saved))
        stack.enter_context(patch.object(configuration, '_manifest_rels', return_value=['source.md']))
        return stack.enter_context(patch.object(comparison, '_classified', return_value=classified))

    def test_preview_fixture_and_coverage_refusals_precede_workers(self):
        selected = SimpleNamespace(digest='catalog', profile='common')
        with ExitStack() as stack:
            workers = self.preview_context(stack, failures=[OPAQUE])
            error = self.failure(comparison.preview, Path('campaign.json'), selected=selected)
            workers.assert_not_called()
        self.languages(error, 'content template fixtures failed: ' + repr([OPAQUE]), OPAQUE)
        with ExitStack() as stack:
            workers = self.preview_context(stack, saved={})
            error = self.failure(comparison.preview, Path('campaign.json'), selected=selected)
            workers.assert_not_called()
        self.languages(error, 'baseline coverage differs from the campaign manifest')

    def test_per_file_problem_evidence_remains_canonical_under_spanish(self):
        selected = SimpleNamespace(digest='catalog', profile='common')
        row = {'rel': 'source.md', 'source_sha256': 'new', 'text': 'body', 'prose': []}
        with ExitStack() as stack, catalogue.using_language('spanish'):
            self.preview_context(stack, saved={'source.md': {'source_sha256': 'old', 'prose': []}},
                                 classified=[deepcopy(row)])
            result = comparison.preview(Path('campaign.json'), selected=selected)
        self.assertFalse(result['complete'])
        self.assertEqual(result['errors'], [{'rel': 'source.md', 'problem': 'baseline source identity is unavailable or changed'}])
        self.assertEqual(result['authority']['catalog_sha256'], 'catalog')

    def test_activation_preview_checks_precede_all_writes_and_render_active_flag(self):
        cases = [({'complete': False, 'errors': [OPAQUE]}, 'content preview incomplete: ' + repr([OPAQUE])),
                 ({'complete': True, 'preview_sha256': 'changed'},
                  'content preview changed; rerun --preview_templates before activation')]
        for result, canonical in cases:
            with self.subTest(canonical=canonical), patch.object(activation, 'preview', return_value=result), \
                    patch.object(campaign_init, '_write_new') as write, patch.object(campaign_init, '_replace_file') as replace:
                error = self.failure(activation._activate_settled, Path('campaign.json'), 'expected', None,
                                     baseline=None, selected=None)
                write.assert_not_called()
                replace.assert_not_called()
            rendered = self.languages(error, canonical)
            if result['complete']:
                with catalogue.using_language('spanish'):
                    self.assertIn(catalogue.surface_flag('--preview_templates'), rendered)
                self.assertNotIn('--preview_templates', rendered)
            else:
                self.assertIn(OPAQUE, rendered)

    def test_activation_snapshot_and_baseline_mismatch_never_publish(self):
        catalog = SimpleNamespace(digest='a' * 64)
        preview = {'complete': True, 'preview_sha256': 'expected', '_catalog': catalog, '_ownership': []}
        campaign = SimpleNamespace(report_root=Path('reports'))
        for baseline in (False, True):
            def read(path):
                if path == Path('campaign.json'):
                    return b'{}'
                return b'canonical snapshot' if baseline and path.suffix == '.json' else b'changed bytes'
            with self.subTest(baseline=baseline), patch.object(activation, 'preview', return_value=preview), \
                    patch.object(activation, 'payload', return_value={}), \
                    patch.object(campaign_init, '_canonical_json', return_value=b'canonical snapshot'), \
                    patch.object(Path, 'read_bytes', read), patch.object(Path, 'mkdir'), \
                    patch.object(Path, 'exists', return_value=True), patch.object(campaign_init, '_write_new') as write, \
                    patch.object(campaign_init, '_replace_file') as replace:
                error = self.failure(activation._activate_settled, Path('campaign.json'), 'expected', campaign,
                                     baseline=None, selected=catalog)
                write.assert_not_called()
                replace.assert_not_called()
            self.languages(error, 'existing content baseline bytes differ' if baseline else 'existing catalog snapshot bytes differ')

    def activation(self, stack, *, rows=None, failure=None, health=(True, None)):
        """Run activation on a campaign whose shard's controller rows are ``rows``, or whose campaign database read
        raises ``failure``, and return the settled step's mock."""

        stack.enter_context(patch.object(campaign_layout, 'require_campaign_folder', side_effect=lambda path: path))
        stack.enter_context(patch.object(campaign_layout, 'require_work_folder', side_effect=lambda path: path))
        stack.enter_context(patch.object(campaign_layout, 'work_folder', return_value=Path('work')))
        stack.enter_context(patch.object(campaign_authority, 'lock', return_value=nullcontext()))
        stack.enter_context(patch.object(launcher, 'check_recovery'))
        stack.enter_context(patch.object(configuration, 'load_campaign_for_replay', return_value=object()))
        stack.enter_context(patch.object(completion_catalog, 'campaign_scope', return_value=('campaign-id', 0)))
        stack.enter_context(patch.object(database_status, 'campaign_status', side_effect=failure,
                                         return_value={'controllers': rows or []}))
        stack.enter_context(patch.object(controller_files, '_controller_process_health', return_value=health))
        return stack.enter_context(patch.object(activation, '_activate_settled', return_value='activated'))

    def test_activation_live_controller_refusal_keeps_controller_evidence(self):
        with ExitStack() as stack:
            settled = self.activation(stack, rows=[{'controller_id': OPAQUE, 'live': True},
                                                   {'controller_id': 'codex-2', 'live': False}])
            error = self.failure(activation.activate, Path('campaign.json'), 'expected')
            settled.assert_not_called()
        self.languages(error, 'content activation requires no live controller on the campaign shard: controllers='
                       + repr([OPAQUE]) + '; warnings=[]', OPAQUE)

    def test_activation_proceeds_past_ended_rows_and_rows_whose_process_is_gone(self):
        for rows, health in (([{'controller_id': 'codex-2', 'live': False}], (True, None)),
                             ([{'controller_id': 'codex-3', 'live': True}], (False, 'process gone'))):
            with self.subTest(health=health), ExitStack() as stack:
                settled = self.activation(stack, rows=rows, health=health)
                self.assertEqual(activation.activate(Path('campaign.json'), 'expected'), 'activated')
                settled.assert_called_once()

    def test_activation_refuses_when_the_campaign_database_cannot_be_read(self):
        with ExitStack() as stack:
            settled = self.activation(stack, failure=DatabaseError(OPAQUE))
            error = self.failure(activation.activate, Path('campaign.json'), 'expected')
            settled.assert_not_called()
        self.languages(error, 'content activation requires no live controller on the campaign shard: controllers=[]; '
                       'warnings=' + repr([OPAQUE]), OPAQUE)
        self.assertIsInstance(error.__cause__, DatabaseError)

    def test_snapshot_shape_identity_escape_and_valid_result(self):
        root, path = Path('root'), Path('root/snapshot.json')
        catalog = SimpleNamespace(digest='a' * 64, profile='common')
        data = {'schema_version': 1, 'catalog_sha256': 'a' * 64, 'profile': 'common', 'files': {}}
        cases = [('escape', Path('outside'), data, 'content catalog snapshot escapes the campaign'),
                 ('shape', path, {}, 'invalid content catalog snapshot shape'),
                 ('identity', path, {**data, 'catalog_sha256': 'b' * 64}, 'content catalog snapshot identity mismatch')]
        raw = {'content_catalog_sha256': 'a' * 64, 'content_profile': 'common'}
        for mode, selected, value, message in cases:
            with self.subTest(mode=mode), patch.object(configuration, '_plain_file', return_value=selected), \
                    patch.object(Path, 'resolve', lambda value, **kwargs: value), \
                    patch.object(Path, 'read_text', return_value=json.dumps(value)), patch.object(snapshots, 'load_catalog', return_value=catalog):
                error = self.failure(snapshots.read_campaign_catalog, root, raw)
            self.languages(error, message)
        with patch.object(configuration, '_plain_file', return_value=path), \
                patch.object(Path, 'resolve', lambda value, **kwargs: value), \
                patch.object(Path, 'read_text', return_value=json.dumps(data)), patch.object(snapshots, 'load_catalog', return_value=catalog):
            self.assertIs(snapshots.read_campaign_catalog(root, raw), catalog)

    def test_retained_catalog_profile_and_containment_checks(self):
        for escape in (True, False):
            with self.subTest(escape=escape), patch.object(campaign_layout, 'work_folder', return_value=Path('work')), \
                    patch.object(configuration, '_plain_file', return_value=Path('outside') if escape else Path('work/snapshot')), \
                    patch.object(Path, 'resolve', lambda value, **kwargs: value), \
                    patch.object(Path, 'read_text', side_effect=['{}', '{"profile": 1}']):
                error = self.failure(snapshots.retained_catalog, Path('campaign.json'), 'a' * 64)
            self.languages(error, 'retained catalog escapes the campaign' if escape else 'invalid retained catalog profile')

    def test_semantic_labels_reach_real_configuration_validation(self):
        cases = [('content baseline', lambda: comparison.baseline_path(SimpleNamespace(
                     raw={'content_baseline_sha256': 'a' * 64}, report_root=Path('reports')))),
                 ('retained content catalog', lambda: snapshots.retained_catalog(Path('campaign.json'), 'a' * 64)),
                 ('content catalog snapshot', lambda: snapshots.read_campaign_catalog(Path('root'), {'content_catalog_sha256': 'a' * 64}))]
        for label, callback in cases:
            with self.subTest(label=label), patch.object(configuration.os, 'lstat', return_value=SimpleNamespace(st_mode=stat.S_IFLNK)), \
                    patch.object(configuration_files, 'shown_location', return_value=OPAQUE), \
                    patch.object(Path, 'read_text', return_value='{}'), \
                    patch.object(campaign_layout, 'work_folder', return_value=Path('work')), \
                    self.assertRaises(configuration.PipelineError) as caught:
                callback()
            canonical = catalogue.ENGLISH_PACK['campaign.validation.path.plain_file'].format(label=label, path=OPAQUE)
            self.languages(caught.exception, canonical, OPAQUE)

    def test_review_wrapper_preserves_authoritative_template_reason(self):
        found = ownership.Match(1, 4, 'rule-id', 'review', 'literal', OPAQUE)
        with patch.object(ownership, 'matching_rules', return_value=(found,)):
            error = self.failure(ownership.preserved_ranges, 'source')
            self.assertEqual(ownership.preserved_ranges('source', defer_review=True), [])
        self.languages(error, 'rule-id: review required at 1:4: ' + OPAQUE, OPAQUE)

    def test_authoring_ambiguity_and_unit_bounds_preserve_decisions(self):
        document = SimpleNamespace(rel='source.md', spans=(), text='source')
        unit = {'kind': 'paragraph', 'cell_index': None, 'line_index': 7, 'start': 0, 'end': 10, 'spans': []}
        policy = {'id': OPAQUE, 'priority': 1, 'scope': {'containers': ['paragraph']}, 'max_unit_chars': 2}
        catalog = SimpleNamespace(authoring=(policy,))
        error = self.failure(authoring._select, unit, document, catalog, (policy, {**policy, 'id': 'other'}))
        self.languages(error, 'source.md:7: ambiguous authoring policies ' + repr([OPAQUE, 'other']), OPAQUE)
        decisions = []
        with patch.object(prose_units, '_logical_prose_units', return_value=[unit]), \
                patch.object(authoring, '_select', return_value=policy):
            error = self.failure(authoring.authoring_units, document, catalog=catalog, decisions=decisions)
        self.languages(error, 'source.md:7: ' + OPAQUE + ': authoring unit exceeds max_unit_chars', OPAQUE)
        self.assertEqual(decisions[0]['reason'], 'no authoring policy selects this structural unit')


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.classification.activation',
                 'kaizen_components.reprose_engine.classification.activation_guards',
                 'kaizen_components.reprose_engine.classification.comparison',
                 'kaizen_components.reprose_engine.classification.snapshots',
                 'kaizen_components.reprose_engine.classification.ownership',
                 'kaizen_components.reprose_engine.classification.authoring_units'],
}
