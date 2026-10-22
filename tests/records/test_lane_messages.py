"""Worker budget recovery text retains canonical records while fresh human actions follow the active pack."""
from contextlib import ExitStack
import copy
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tests.reprose import campaign_fixture
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.json_text import json_text
from kaizen_components.manage import engine_launch_service as launch
from kaizen_components.paths import shown_path
from kaizen_components.payload_display import capture_field, render_payload
from kaizen_components.reprose_engine.controllers import cooperative_loop as loop
from kaizen_components.reprose_engine.database import campaigns, controllers
from kaizen_components.reprose_engine.database.connection import database_path
from kaizen_components.savmi import catalogue, contract


LEAF = contract.LEAVES[('manage', 'engines', 'reprose')]
OPAQUE = 'owner ñ {literal} --help'
CAMPAIGN = '202610020000_worker_budget_fixture'
CAPACITY = ('wait for live controllers to end or go stale, or adjust reprose_engine.max_total_workers in '
            'configuration.toml')
SPANISH = ('Espere a que los controladores activos terminen o caduquen, o ajuste reprose_engine.max_total_workers en '
           'configuration.toml')


class LaneMessages(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def failure(self, kind, function, *args, **kwargs):
        with self.assertRaises(kind) as caught:
            function(*args, **kwargs)
        return caught.exception

    def capacity(self):
        """The refusal the campaign database raises for a join past the worker budget; the refused join writes no
        row."""

        base = Path(os.environ['KAIZEN_TEST_FIXTURE_ROOT'])
        base.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(temporary.cleanup)
        campaign_fixture.anchor_campaigns(self, temporary.name)
        campaigns.register(CAMPAIGN, 'worker_budget_fixture', 'fixture', None, [(0, 'guide.md', None)])
        error = self.failure(controllers.BudgetDenied, controllers.join, 'codex-2', CAMPAIGN, harness='codex', pid=2,
                             workers=2, max_total_workers=1, stale_seconds=60.0)
        self.assertEqual(controllers.listing(CAMPAIGN), [])
        return error

    def joined(self, refusal):
        """Run the real join loop up to its join, which ``refusal`` refuses, and return its end record and the
        console line the launch service prints for it."""

        lines = []
        resolved = SimpleNamespace(runner_model='owned', runner_effort='high', call_timeout=1,
                                   max_repairs=1, failure_limit=1)
        selected = SimpleNamespace(controller_model='model', controller_effort='high')
        engine = SimpleNamespace(provider=lambda harness: selected, require_provider=lambda harness: selected,
                                 max_total_workers=1, stale_seconds=60.0, heartbeat_seconds=30.0)
        with ExitStack() as stack:
            for owner, name, value in [
                (loop, 'load_settings', Mock(return_value=engine)),
                (loop, 'resolve_workers', Mock(return_value=2)),
                (loop, 'resolve_runner', Mock(return_value=resolved)),
                (loop, 'resolve_task_timeout', Mock(return_value=1)),
                (loop.campaign_layout, 'config_for', Mock(return_value=Path('campaign.json'))),
                (loop.campaign_layout, 'work_folder', Mock(return_value=Path('campaign-work'))),
                (loop.campaign_layout, 'shard_of', Mock(return_value=0)),
                (loop.campaign_layout, 'campaign_id', Mock(return_value=CAMPAIGN)),
                (loop, 'load_or_drift', Mock(return_value=SimpleNamespace(raw={'campaign_id': CAMPAIGN}))),
                (loop, '_standing', Mock(return_value={'completed': 0, 'set_aside': 0, 'total': 1})),
                (loop.controllers, 'join', Mock(side_effect=refusal)),
                (loop.controllers, 'end', Mock(side_effect=AssertionError('no row was joined'))),
                (loop.launcher_binding, 'capture', Mock(return_value=None)),
                (loop.process_identity, 'capture_identity', Mock(return_value={'state': 'unavailable'})),
                (loop, '_now', Mock(return_value='2026-10-02T00:00:00Z')),
            ]:
                stack.enter_context(patch.object(owner, name, value))
            constructor = stack.enter_context(patch.object(loop, 'ReproseController'))
            record = loop.join_campaign(Path('campaign.json'), harness='codex',
                                        emit=lambda event: lines.append(json_text(event, sort_keys=True, default=str)))
            constructor.assert_not_called()
        self.assertEqual(len(lines), 1)
        return record, lines[0]

    def test_capacity_producer_preserves_exception_and_raw_detail(self):
        error = self.capacity()
        self.assertEqual(error.args, ('2 worker(s) requested with 1 of 1 free; holders: none; '
                                      'capacity: configuration.toml reprose_engine.max_total_workers',))
        self.assertEqual(dict(error.detail), {'budget': 1, 'requested': 2, 'held': 0, 'available': 1, 'holders': [],
                                             'path': shown_path(database_path()), 'required_action': CAPACITY})
        for language, expected in [('spanish', SPANISH), ('english', CAPACITY), ('spanish', SPANISH)]:
            with catalogue.using_language(language):
                self.assertEqual(render_payload(error.detail)['required_action'], expected)
            self.assertEqual(error.detail['required_action'], CAPACITY)

    def test_real_join_copies_recipe_without_changing_event_json(self):
        error = self.capacity()
        canonical_detail = copy.deepcopy(dict(error.detail))
        record, emitted = self.joined(error)
        self.assertEqual(record['stop_reason'], 'lane-budget')
        self.assertNotIn('files_claimed', record)
        self.assertEqual(record['required_action'], CAPACITY)
        self.assertEqual(emitted, json_text(record, sort_keys=True, default=str))
        self.assertEqual(dict(error.detail), canonical_detail)
        self.assertNotIn('_messages', emitted)
        self.assertIsNotNone(capture_field(record, 'required_action').message)
        with catalogue.using_language('spanish'):
            denied = self.failure(KaizenDenied, launch._check_terminal, LEAF, record)
            shown = render_denial(denied)
        self.assertEqual(denied.fields['required_action'], CAPACITY)
        self.assertEqual(shown['required_action'], SPANISH)
        self.assertEqual(denied.fields['result'], record)
        self.assertEqual(shown['result'], record)

    def test_falsey_actions_keep_original_terminal_defaults(self):
        for reason in ('lane-budget', 'blocked'):
            with catalogue.using_language('spanish'):
                default = self.failure(KaizenDenied, launch._check_terminal, LEAF,
                                       {'stop_reason': reason}).fields['required_action']
                for value in (None, '', False, 0):
                    with self.subTest(reason=reason, value=value):
                        denied = self.failure(KaizenDenied, launch._check_terminal, LEAF,
                                              {'stop_reason': reason, 'required_action': value})
                        self.assertEqual(denied.fields['required_action'], default)

    def test_unknown_and_edited_action_strings_remain_opaque(self):
        for action in (OPAQUE, CAPACITY):
            record, _ = self.joined(controllers.BudgetDenied('owner error', {'required_action': action}))
            with catalogue.using_language('spanish'):
                denied = self.failure(KaizenDenied, launch._check_terminal, LEAF, record)
                self.assertEqual(render_denial(denied)['required_action'], action)
        record, _ = self.joined(self.capacity())
        record['required_action'] = OPAQUE
        with catalogue.using_language('spanish'):
            denied = self.failure(KaizenDenied, launch._check_terminal, LEAF, record)
            self.assertEqual(render_denial(denied)['required_action'], OPAQUE)

    def test_nonstring_action_formats_at_original_json_and_terminal_boundaries(self):
        calls = []
        class Changing:
            def __str__(self):
                calls.append('str')
                return OPAQUE
        action = Changing()
        record, emitted = self.joined(controllers.BudgetDenied('owner error', {'required_action': action}))
        self.assertEqual(calls, ['str'])
        self.assertIs(record['required_action'], action)
        self.assertIn(OPAQUE, emitted)
        self.assertNotIn('\\u00f1', emitted)
        with catalogue.using_language('spanish'):
            denied = self.failure(KaizenDenied, launch._check_terminal, LEAF, record)
            self.assertEqual(render_denial(denied)['required_action'], OPAQUE)
        self.assertEqual(calls, ['str', 'str'])

    def test_missing_action_copies_without_inventing_a_field(self):
        record, emitted = self.joined(controllers.BudgetDenied('owner error', {'path': 'budget'}))
        self.assertNotIn('required_action', record)
        self.assertNotIn('required_action', emitted)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'filesystem',
    'subjects': ['kaizen_components.reprose_engine.database.controllers',
                 'kaizen_components.reprose_engine.controllers.cooperative_loop',
                 'kaizen_components.reprose_engine.controllers.cooperative_loop_steps',
                 'kaizen_components.manage.engine_launch_service'],
}
