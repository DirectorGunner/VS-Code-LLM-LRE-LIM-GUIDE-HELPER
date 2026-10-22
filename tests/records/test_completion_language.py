"""Translated completion questions preserve latest-question, revision and owner approval checks."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, plan_aggregate_records as plans
from kaizen_components.adapt import completion_authority as authority, completion_questions as questions
from kaizen_components.scope import plan_authoring, plan_qa_records as qa
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue


SPANISH = '¿Está completo este plan?'
ENGLISH = 'Is this plan complete?'


class CompletionLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.fixture = RecordsFixture(db, authority, plans, plan_authoring, qa)
        self.addCleanup(self.fixture.close)
        self.plan = plan_authoring.create_plan(plan_payload())

    def ask(self, prefix, decision=None):
        asked = qa.add_question(SimpleNamespace(id=self.plan['id'], body=prefix + ' Texto del propietario {ñ}.',
            body_file=None, expected_record_revision_id=self.plan['revision_id']))
        if decision is not None:
            return qa.answer_question(SimpleNamespace(id=asked['id'], body='Decisión del propietario.', body_file=None,
                expected_record_revision_id=self.plan['revision_id'], expected_content_hash=asked['content_hash'],
                decision=decision, answered_by='owner'))
        return asked

    def check(self, allowed):
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                if allowed:
                    self.assertIsNone(authority._require_owner_completion_authority(
                        self.fixture, self.plan['id'], self.plan['content_hash']))
                else:
                    with self.assertRaises(KaizenDenied) as caught:
                        authority._require_owner_completion_authority(self.fixture, self.plan['id'], self.plan['content_hash'])
                    self.assertEqual(caught.exception.code, 'DENIED_COMPLETION_NOT_OWNER_AUTHORIZED')

    def test_spanish_approval_survives_language_switch_and_preserves_question_hash(self):
        answered = self.ask(SPANISH, 'approved')
        before = list(self.fixture.db.iterdump())
        self.check(True)
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        self.assertEqual(answered['record']['question'], SPANISH + ' Texto del propietario {ñ}.')
        self.assertEqual(answered['record']['content_hash'], qa._content_hash(answered['record']))
        self.assertEqual(plans.COMPLETION_QUESTION_PREFIX, ENGLISH)

    def test_latest_rejection_wins_across_both_language_orders(self):
        for first, second in ((ENGLISH, SPANISH), (SPANISH, ENGLISH)):
            self.ask(first, 'approved')
            self.check(True)
            self.ask(second, 'rejected')
            self.check(False)

    def test_latest_open_question_blocks_older_approval(self):
        self.ask(ENGLISH, 'approved')
        self.ask(SPANISH)
        self.check(False)

    def test_unknown_phrase_and_missing_explicit_decision_do_not_authorize(self):
        self.ask('¿Terminamos?', 'approved')
        self.check(False)
        self.ask(SPANISH)
        self.check(False)

    def test_exact_revision_and_answered_status_are_still_required(self):
        for row in [('approved', 'answered', 'stale'), ('approved', 'open', self.plan['content_hash']),
                    ('rejected', 'answered', self.plan['content_hash'])]:
            connection = Mock()
            connection.execute.return_value.fetchone.return_value = row
            with self.assertRaises(KaizenDenied):
                authority._require_owner_completion_authority(connection, self.plan['id'], self.plan['content_hash'])
            self.assertEqual(connection.execute.call_count, 1)

    def test_additional_pack_prefix_is_literal_and_context_is_restored(self):
        prefix = '¿Listo_100%\\?'
        load = catalogue._load

        def fixture_load(name):
            return dict(catalogue.ENGLISH_PACK, **{'runtime.adapt.planning.completion_prefix': prefix}) if name == 'fixture' else load(name)

        modules = [SimpleNamespace(name=name, ispkg=True) for name in ('spanish', 'fixture', 'english')]
        with patch.object(questions.pkgutil, 'iter_modules', return_value=modules), patch.object(catalogue, '_load', side_effect=fixture_load):
            with catalogue.using_language('spanish'):
                values = questions.question_prefixes(ENGLISH)
                self.assertEqual(catalogue.active_language(), 'spanish')
                self.assertEqual(values, (ENGLISH, prefix, SPANISH))
                self.assertIn('¿Listo\\_100\\%\\\\?%', questions.question_patterns(ENGLISH))
            self.ask('¿ListoX100anything\\?', 'approved')
            self.check(False)
            self.ask(prefix, 'approved')
            self.check(True)

    def test_empty_and_padded_pack_prefixes_refuse_before_question_lookup(self):
        for value in ('', ' ', ' padded'):
            packet = dict(catalogue.ENGLISH_PACK, **{'runtime.adapt.planning.completion_prefix': value})
            connection = Mock()
            with patch.object(questions.pkgutil, 'iter_modules', return_value=[SimpleNamespace(name='fixture', ispkg=True)]), \
                    patch.object(catalogue, '_load', return_value=packet):
                with self.assertRaises(KaizenDenied) as caught:
                    authority._require_owner_completion_authority(connection, self.plan['id'], self.plan['content_hash'])
            self.assertEqual(caught.exception.code, 'DENIED_COMPLETION_PREFIX_INVALID')
            connection.execute.assert_not_called()


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.completion_questions'],
}
