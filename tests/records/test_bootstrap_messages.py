"""Bootstrap human wording changes without altering approval callbacks or doctrine bytes."""
import copy
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.doctrine import application_authorization as authorization
from kaizen_components.doctrine import bootstrap_sync as sync
from kaizen_components.doctrine import bootstrap_template as template
from kaizen_components.doctrine import disclosure_render as disclosure
from kaizen_components.savmi import catalogue

REGION = b'<!-- kaizen-disclosure -->\n<!-- /kaizen-disclosure -->\n'
BASE = b'# Owner\n\n## Shared\n\nOwner {opaque}.\n\n' + REGION


class BootstrapMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def denied(self, operation):
        with self.assertRaises(KaizenDenied) as caught:
            operation()
        return caught.exception

    def bilingual(self, denied, canonical, fragment):
        before = copy.deepcopy(denied.payload())
        self.assertEqual(before['reason'], canonical)
        with catalogue.using_language('english'):
            self.assertEqual(render_denial(denied)['reason'], canonical)
        with catalogue.using_language('spanish'):
            self.assertIn(fragment, render_denial(denied)['reason'])
        self.assertEqual(json.loads(json.dumps(denied.payload())), before)

    def record(self, **changes):
        values = dict.fromkeys(authorization._ROW_FIELDS)
        values.update(id='qa_opaque', record_id='p_opaque', content_hash='h', status='answered', decision='approved',
                      answered_by='owner', answered_at_revision_id='r', answered_at_revision_content_hash='rh',
                      question='```kaizen-selection\n{}\n```', answer='')
        values.update(changes)
        return values

    def connection(self, record):
        connection = Mock()
        connection.execute.return_value.fetchone.return_value = tuple(record[field] for field in authorization._ROW_FIELDS)
        return connection

    def test_target_validation_branches_have_localized_reasons_and_exact_json_marker_recovery(self):
        cases = [(b'not json', 'section marker is not a JSON object', 'objeto JSON'),
                 (b'[]', 'section marker must carry only a targets list', 'lista targets'),
                 (b'{"targets": []}', 'targets must be a non-empty list', 'lista no vacía'),
                 (b'{"targets": ["Agents"]}', 'a target is all or a lowercase output stem', 'minúscula'),
                 (b'{"targets": ["agents", "agents"]}', 'repeated target', 'repetido'),
                 (b'{"targets": ["all", "agents"]}', 'all stands alone', 'aparecer solo')]
        for raw, reason, fragment in cases:
            denied = self.denied(lambda: template._targets(raw, 'owner {ñ}.md', 7))
            self.bilingual(denied, reason, fragment)
            self.assertEqual(denied.fields['line'], 7)
            for language in ('english', 'spanish'):
                with catalogue.using_language(language):
                    self.assertIn('<!-- kaizen-section {"targets": ["all"]} -->', render_denial(denied)['required_action'])

    def test_template_layout_failures_keep_source_lines_and_critical_syntax(self):
        cases = [(b'# Owner\n', 'exactly one progressive disclosure region is required', 'exactamente una región'),
                 (REGION.replace(b'<!-- kaizen-disclosure -->', b'<!-- temporary -->').replace(
                     b'<!-- /kaizen-disclosure -->', b'<!-- kaizen-disclosure -->').replace(
                     b'<!-- temporary -->', b'<!-- /kaizen-disclosure -->'), 'progressive disclosure region is reversed', 'invertida'),
                 (REGION.replace(b'-->\n', b'-->\ncontent\n', 1), 'progressive disclosure region must be empty', 'vacía'),
                 (BASE + b'{{critical}}\n', template.CRITICAL_REASON, 'tipo crítico'),
                 (BASE.replace(b'\n', b'\r\n', 1), 'template must use LF line endings', 'finales de línea LF'),
                 (BASE + b'<!-- kaizen-section {"targets": ["all"]} -->\n', 'section marker must be the first non-blank line after a level-two heading', 'primera línea no vacía')]
        for raw, reason, fragment in cases:
            self.bilingual(self.denied(lambda: template.read_template(raw, 'owner {ñ}.md')), reason, fragment)

    def test_disclosure_refusals_and_recovery_preserve_literal_kind_selectors(self):
        documents = [('manual/Rules.md', {'document_id': 'rules', 'kind': 'rules', 'scope': 'project', 'targets': ['all']})]
        records = {'rule_a': {'kind': 'rule', 'audience': 'project', 'body': 'Owner bytes',
                            'metadata': {'categories': ['all'], 'critical': ['all']}, 'placement': {'document_id': 'rules', 'order': 1}}}
        cases = [(lambda: disclosure.render_disclosure_list(b'', [], 'claude'), 'progressive disclosure region is missing or repeated', 'falta o está repetida'),
                 (lambda: disclosure.render_disclosure_list(b'<!-- /kaizen-disclosure -->\n<!-- kaizen-disclosure -->', [], 'claude'), 'progressive disclosure region is reversed', 'invertida'),
                 (lambda: disclosure.render_instructions(b'- {{critical:rules}}\n', {}, [], 'claude'), disclosure.CRITICAL_TEXT['selector'], 'tipo crítico'),
                 (lambda: disclosure.render_instructions(b'Owner\n', records, documents, 'claude'), disclosure.CRITICAL_TEXT['missing'], 'elementos críticos')]
        for operation, reason, fragment in cases:
            denied = self.denied(operation)
            self.bilingual(denied, reason, fragment)
            with catalogue.using_language('spanish'):
                action = render_denial(denied)['required_action']
                self.assertIn('{{critical:definitions}}', action)
                self.assertIn('{{critical:rules}}', action)

    def test_sync_file_admission_and_confirmation_fail_before_database_or_id_effects(self):
        location = Mock()
        location.is_file.return_value = False
        with patch.object(sync, 'confined_path', return_value=location):
            missing = self.denied(lambda: sync.plan_sync(root=Path('.'), namespace_id='n'))
        self.bilingual(missing, 'template is missing', 'falta la plantilla')
        location.is_file.return_value = True
        location.read_bytes.return_value = b'\xff'
        with patch.object(sync, 'confined_path', return_value=location):
            encoding = self.denied(lambda: sync.plan_sync(root=Path('.'), namespace_id='n'))
        self.bilingual(encoding, 'template is not UTF-8', 'UTF-8')
        envelope = {'namespace_id': 'n', 'template': {'path': 'owner', 'sha256': 'h'}, 'sections': [], 'outputs': []}
        with patch.object(sync, '_read', return_value=(b'', SimpleNamespace(), envelope)), \
                patch.object(sync, 'write_tx') as write, patch.object(sync, 'new_id') as mint:
            exclusive = self.denied(lambda: sync.apply_sync(root=Path('.'), namespace_id='n'))
            stale = self.denied(lambda: sync.apply_sync(root=Path('.'), namespace_id='n', confirm_plan='wrong'))
        self.bilingual(exclusive, 'apply takes confirm_plan or authorization, one of the two', 'uno de los dos')
        self.bilingual(stale, 'confirm_plan differs from the current plan', 'plan actual')
        write.assert_not_called()
        mint.assert_not_called()
        with catalogue.using_language('spanish'):
            action = render_denial(stale)['required_action']
            self.assertIn(' '.join(catalogue.word(key) for key in ('family.manage', 'area.bootstrap', 'verb.sync')), action)
            self.assertIn(catalogue.word('field.confirm_plan'), action)

    def test_sync_authorization_shapes_fallback_and_missing_generation_have_owned_reasons(self):
        for value, reason, fragment in [([], 'authorization names exactly one Scope answer', 'exactamente una'),
                                         ([{}], 'each authorization is qa_id plus content_hash', 'qa_id y content_hash')]:
            denied = self.denied(lambda: sync._scope_authorization(Mock(), value, namespace_id='n', path='owner', sha256='h'))
            self.bilingual(denied, reason, fragment)
        source = [{'qa_id': 'qa_opaque', 'content_hash': 'h'}]

        def missing(connection, value, *, deny, owned_deny=None):
            deny(qa_id='qa_opaque')

        with patch.object(sync, 'approved_selection', side_effect=missing):
            fallback = self.denied(lambda: sync._scope_authorization(Mock(), source, namespace_id='n', path='owner', sha256='h'))
        self.bilingual(fallback, 'Scope answer does not authorize this sync', 'no autoriza')
        with patch.object(sync, 'approved_selection', return_value=({'id': 'qa_opaque'}, {})):
            mismatch = self.denied(lambda: sync._scope_authorization(Mock(), source, namespace_id='n', path='owner', sha256='h'))
        self.bilingual(mismatch, 'selection differs from the current template', 'plantilla actual')
        with patch.object(sync, 'read_retry', side_effect=lambda operation: operation(Mock())), patch.object(sync, 'read_latest', return_value=None):
            absent = self.denied(lambda: sync.return_sync(namespace_id='n'))
        self.bilingual(absent, 'no sync generation exists', 'ninguna generación')

    def test_custom_authorization_callbacks_keep_exact_plain_reason_kwargs_and_explicit_opt_in_translates(self):
        class Stop(Exception):
            pass

        for record, anchor, reason, fragment in [
            (self.record(), ('changed', 'rh'), 'Scope revision changed', 'revisión de alcance cambió'),
            (self.record(question='no block'), ('r', 'rh'), 'exact selection missing or ambiguous', 'falta o es ambigua'),
        ]:
            captured = []

            def callback(**details):
                captured.append(details)
                raise Stop()

            with patch.object(authorization, 'plan_qa_content_hash', return_value='h'), \
                    patch.object(authorization, '_record_anchor_conn', return_value=anchor):
                with self.assertRaises(Stop):
                    authorization.approved_selection(self.connection(record), {'qa_id': 'qa_opaque', 'content_hash': 'h'}, deny=callback)
                denied = self.denied(lambda: authorization.approved_selection(
                    self.connection(record), {'qa_id': 'qa_opaque', 'content_hash': 'h'}, deny=callback, owned_deny=authorization._deny))
            self.assertEqual(captured, [{'qa_id': 'qa_opaque', 'reason': reason}])
            self.assertIs(type(captured[0]['reason']), str)
            self.bilingual(denied, reason, fragment)
        with patch.object(authorization, 'approved_selection', return_value=({'id': 'qa_opaque'}, {'namespace_id': 'n', 'items': [], 'documents': []})):
            denied = self.denied(lambda: authorization.consume_authorization(Mock(), [{'qa_id': 'q', 'content_hash': 'h'}],
                namespace_id='n', items=[{'opaque': 'owner'}], documents=[]))
        self.bilingual(denied, 'selection differs from the recorded approved revisions', 'revisiones aprobadas')

    def test_bootstrap_known_authorization_callback_preserves_owned_reason_without_changing_record_fields(self):
        record = self.record()
        before = copy.deepcopy(record)
        with patch.object(authorization, 'plan_qa_content_hash', return_value='h'), \
                patch.object(authorization, '_record_anchor_conn', return_value=('changed', 'rh')):
            denied = self.denied(lambda: sync._scope_authorization(self.connection(record),
                [{'qa_id': 'qa_opaque', 'content_hash': 'h'}], namespace_id='n', path='owner', sha256='h'))
        self.assertEqual(denied.code, 'DENIED_BOOTSTRAP_SYNC')
        self.bilingual(denied, 'Scope revision changed', 'revisión de alcance cambió')
        self.assertEqual(record, before)

    def test_custom_actions_and_critical_map_replacement_remain_opaque(self):
        for module, operation in [(sync, lambda: sync._deny('opaque reason')),
                                  (template, lambda: template._deny('opaque reason', 'owner')),
                                  (disclosure, lambda: disclosure._deny('opaque reason')),
                                  (authorization, lambda: authorization._deny(reason='opaque reason'))]:
            with patch.object(module, 'ACTION', 'owner custom {ñ}'), catalogue.using_language('spanish'):
                denied = self.denied(operation)
                self.assertEqual(render_denial(denied)['required_action'], 'owner custom {ñ}')
                self.assertEqual(render_denial(denied)['reason'], 'opaque reason')
        with patch.object(template, 'CRITICAL_REASON', 'owner critical {ñ}'), catalogue.using_language('spanish'):
            denied = self.denied(lambda: template.read_template(BASE + b'{{critical}}\n', 'owner'))
            self.assertEqual(render_denial(denied)['reason'], 'owner critical {ñ}')
        with patch.object(disclosure, 'CRITICAL_TEXT', dict(disclosure.CRITICAL_TEXT)), catalogue.using_language('spanish'):
            denied = self.denied(lambda: disclosure.render_instructions(b'- {{critical:rules}}\n', {}, [], 'claude'))
            self.assertEqual(render_denial(denied)['reason'], disclosure.CRITICAL_TEXT['selector'])

    def test_valid_template_and_generated_output_bytes_are_equal_across_languages(self):
        results = []
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                parsed = template.read_template(BASE + b'```\n{{critical}}\n```\n', 'owner {ñ}.md')
                synced = {'sections': [asdict(section) | {'body': section.body.decode('utf-8')} for section in parsed.sections]}
                outputs = disclosure.render_outputs(synced, [], {})
                results.append((parsed.sha256, [section.body for section in parsed.sections], outputs))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0][0], hashlib.sha256(BASE + b'```\n{{critical}}\n```\n').hexdigest())
        self.assertEqual(set(results[0][2]), {'AGENTS.md', 'CLAUDE.md'})
        self.assertIn(b'Owner {opaque}', results[0][2]['AGENTS.md'])


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.doctrine.bootstrap_maintenance', 'kaizen_components.doctrine.bootstrap_sync',
                 'kaizen_components.doctrine.bootstrap_template', 'kaizen_components.doctrine.disclosure_render',
                 'kaizen_components.doctrine.application_authorization'],
}
