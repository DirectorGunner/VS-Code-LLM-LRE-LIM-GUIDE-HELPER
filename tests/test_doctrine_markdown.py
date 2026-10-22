"""Packet grammar, normalized approval prose, and definition semantics."""

import hashlib
import json
import re
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.definition_itemizer import (
    _parse_definition_doc, _validate_and_hash_definitions,
)
from kaizen_components.doctrine.markdown_records import parse_records
from kaizen_components.doctrine.rule_itemizer import _parse_rule_doc


def marker(kind):
    return '<!-- kaizen-document\n' + json.dumps({'schema_version': 1, 'kind': kind}) + '\n-->\n\n'


def packet(identifier='EXT-101', body='Keep the prose.', *, kind='rule', metadata=None,
           term='Widget', category='system', approved_text=None):
    own = body if kind == 'rule' else term + '\n' + body
    data = {'id': identifier, 'status': 'approved',
            'approved-sha256': hashlib.sha256((own if approved_text is None else approved_text).encode()).hexdigest()}
    if kind == 'definition':
        data.update({'data-semantic-key': 'system.' + identifier.lower(), 'data-category': category})
    else:
        data['data-categories'] = 'all'
    data.update(metadata or {})
    title = identifier if kind == 'rule' else identifier + ': ' + term
    visible_category = '' if kind == 'rule' else '*' + category + '*\n\n'
    return (f'<!-- kaizen-{kind}\n{json.dumps(data)}\n-->\n\n'
            f'<a name="{identifier}"></a>\n\n### {title}\n\n{visible_category}'
            f'{body}\n\n<!-- /kaizen-{kind} -->\n')


def rule_document(body=None):
    return marker('rules') + (packet() if body is None else body)


class MarkdownPacketChecks(unittest.TestCase):
    def parse(self, text):
        return _parse_rule_doc('EXT', text, 'docs/rules.md')

    def test_normalization_hashes_visible_text_and_preserves_angle_brackets(self):
        prose = r'Keep **bold**, *emphasis*, `tools/<name>`, [labels](https://example.invalid), a\_b &amp; &lt;tag&gt;.'
        expected = 'Keep bold, emphasis, tools/<name>, labels, a_b & <tag>.'
        rows, findings = self.parse(rule_document(packet(body=prose, approved_text=expected)))
        self.assertEqual((rows[0]['rule_text'], rows[0]['status'], findings), (expected, 'approved', []))

    def test_wrapping_and_crlf_do_not_change_approval(self):
        source = rule_document(packet(body='Keep the\nprose.', approved_text='Keep the prose.'))
        for text in (source, source.replace('\n', '\r\n'), source.replace('\n', '\r')):
            with self.subTest(newline=repr(text[:30])):
                self.assertEqual(self.parse(text)[0][0]['status'], 'approved')

    def test_unicode_line_separator_does_not_shift_packet_spans(self):
        source = rule_document(packet(body='Keep\u2028the prose.', approved_text='Keep the prose.'))
        self.assertEqual(self.parse(source)[0][0]['status'], 'approved')

    def test_status_is_not_granted_by_a_matching_hash(self):
        for status in ('in-review', 'disabled'):
            rows, _ = self.parse(rule_document(packet(metadata={'status': status})))
            self.assertEqual(rows[0]['status'], status)

    def test_stale_and_missing_stamps_downgrade_without_rewriting(self):
        stale = rule_document(packet(body='Changed prose.', approved_text='Keep the prose.'))
        rows, findings = self.parse(stale)
        self.assertEqual(rows[0]['status'], 'in-review')
        self.assertEqual(len(findings), 1)
        source = rule_document(packet()).replace('"status": "approved", ', '')
        self.assertEqual(self.parse(source)[0][0]['status'], 'in-review')
        missing_hash = re.sub(r'"approved-sha256": "[a-f0-9]+", ', '', rule_document())
        rows, findings = self.parse(missing_hash)
        self.assertEqual(rows[0]['status'], 'in-review')
        self.assertEqual(len(findings), 1)

    def test_category_metadata_does_not_enter_prose_hash(self):
        rows, _ = self.parse(rule_document(packet(metadata={'data-categories': 'docs,testing'})))
        self.assertEqual(rows[0]['status'], 'approved')

    def test_fenced_and_indented_examples_are_not_declarations(self):
        fake = packet('EXT-999')
        for example in ('```markdown\n' + fake + '```\n', '\n'.join('    ' + line for line in fake.splitlines()) + '\n'):
            rows, _ = self.parse(rule_document(packet() + '\n' + example))
            self.assertEqual([row['id'] for row in rows], ['EXT-101'])

    def test_fenced_example_inside_body_is_prose_not_a_record(self):
        source = rule_document(packet(body='Example:\n\n```markdown\n<!-- kaizen-rule\n{}\n-->\n```'))
        rows, _ = self.parse(source)
        self.assertEqual(len(rows), 1)
        self.assertIn('kaizen-rule', rows[0]['rule_text'])

    def test_packet_exposes_exact_source_line_span(self):
        source = rule_document()
        record = parse_records(source, 'docs/rules.md', 'rule')[0]
        start, end = record.line_span
        self.assertEqual('\n'.join(source.splitlines()[start:end]) + '\n', packet())

    def test_multiple_paragraphs_and_lists_are_included(self):
        rows, _ = self.parse(rule_document(packet(body='First.\n\n- Second.\n- Third.')))
        self.assertEqual(rows[0]['rule_text'], 'First. Second. Third.')

    def test_invalid_packet_shapes_are_refused(self):
        source = rule_document()
        cases = {
            'duplicate_key': source.replace('"id": "EXT-101"', '"id": "EXT-101", "id": "EXT-102"'),
            'duplicate_id': rule_document(packet() + '\n' + packet()),
            'unclosed': source.replace('<!-- /kaizen-rule -->', ''),
            'orphan_close': source + '\n<!-- /kaizen-rule -->\n',
            'nested': source.replace('### EXT-101', packet('EXT-102') + '\n### EXT-101'),
            'wrong_heading': source.replace('### EXT-101', '### EXT-102'),
            'wrong_anchor': source.replace('name="EXT-101"', 'name="EXT-102"'),
            'wrong_kind': source.replace('/kaizen-rule', '/kaizen-definition'),
            'wrong_family': source.replace('EXT-101', 'FLT-101'),
            'unknown_metadata': source.replace('"id":', '"unknown": "x", "id":'),
            'metadata_type': source.replace('"status": "approved"', '"status": 1'),
            'invalid_status': source.replace('"status": "approved"', '"status": "yes"'),
            'malformed_json': source.replace('"id":', 'id:'),
            'combined_comment': source.replace('<!-- /kaizen-rule -->', '<!-- /kaizen-rule --><!-- extra -->'),
            'noncanonical_comment': source.replace('<!-- kaizen-rule', '<!--kaizen-rule'),
            'terminator_in_json': source.replace('"all"', '"all --> tail"'),
            'html_body': source.replace('Keep the prose.', '<span>Hidden shape.</span>'),
            'empty_body': source.replace('Keep the prose.', ''),
            'unwrapped_identity': source + '\n<a name="EXT-102"></a>\n',
            'external_reference': source.replace('Keep the prose.', '[Different][label].') + '\n[label]: /target\n',
        }
        for name, text in cases.items():
            with self.subTest(name=name), self.assertRaises(KaizenDenied):
                self.parse(text)

    def test_container_and_inline_declarations_are_refused(self):
        for nested in ('\n'.join('> ' + line for line in packet().splitlines()),
                       '- item\n\n' + '\n'.join('  ' + line for line in packet().splitlines()),
                       'prefix <!-- /kaizen-rule -->'):
            with self.subTest(nested=nested[:30]), self.assertRaises(KaizenDenied):
                self.parse(rule_document(packet() + '\n' + nested))


class ProseFeatureChecks(unittest.TestCase):
    """Each advertised form works as the entire rule or definition body."""

    CASES = {
        'paragraphs': ('First paragraph.\n\nSecond paragraph.', 'First paragraph. Second paragraph.'),
        'emphasis': ('A *light*, **strong**, and ***combined*** phrase.',
                     'A light, strong, and combined phrase.'),
        'nested_emphasis': ('A **strong _nested_** phrase.', 'A strong nested phrase.'),
        'inline_code': ('Use `x < y` and ``a ` b``.', 'Use x < y and a ` b.'),
        'inline_links': ('Read [**the guide**](guide.md#section "Title") and <https://example.invalid>.',
                         'Read the guide and https://example.invalid.'),
        'escaped_and_entities': (r'Use a\_b &amp; &lt;name&gt;.', 'Use a_b & <name>.'),
        'line_breaks': ('First\nsecond.  \nThird.\\\nFourth.', 'First second. Third. Fourth.'),
        'bullet_list': ('- First.\n- Second.', 'First. Second.'),
        'ordered_list': ('3. First.\n4. Second.', 'First. Second.'),
        'nested_list': ('- First.\n  1. Nested *one*.\n  2. Nested `two`.\n- Last.',
                        'First. Nested one. Nested two. Last.'),
        'quotation': ('> A *quoted* paragraph.\n>\n> Another paragraph.',
                      'A quoted paragraph. Another paragraph.'),
        'nested_quotation': ('> Outer.\n>\n> > Inner.', 'Outer. Inner.'),
        'backtick_code_block': ('```python\nx = 1\nprint(x)\n```', 'x = 1 print(x)'),
        'tilde_code_block': ('~~~text\nfirst\nsecond\n~~~', 'first second'),
        'indented_code_block': ('    x = 1\n    print(x)', 'x = 1 print(x)'),
        'quoted_code_block': ('> ```text\n> one\n> two\n> ```', 'one two'),
        'table': ('| Name | Value |\n| :--- | ---: |\n| *First* | `one` |\n| Second | two |',
                  'Name Value First one Second two'),
        'table_escaped_pipe': (r'| Name | Value |' + '\n| --- | --- |\n' + r'| A\|B | [guide](guide.md) |',
                               'Name Value A|B guide'),
        'quoted_table': ('> | Name | Value |\n> | --- | --- |\n> | first | one |',
                         'Name Value first one'),
        'mixed_blocks': ('Intro **text**.\n\n- First `item`.\n\n> Quoted *text*.\n\n'
                         '```text\ncode\n```\n\n| Key | Value |\n| --- | --- |\n| a | b |',
                         'Intro text. First item. Quoted text. code Key Value a b'),
    }

    def test_every_prose_form_extracts_and_matches_its_approval_hash(self):
        for name, (body, expected) in self.CASES.items():
            for kind, identifier in (('rule', 'EXT-101'), ('definition', 'DIC-001')):
                for newline in ('\n', '\r\n'):
                    with self.subTest(feature=name, kind=kind, newline=repr(newline)):
                        own = expected if kind == 'rule' else 'Widget\n' + expected
                        text = marker('rules' if kind == 'rule' else 'definitions') + packet(
                            identifier, body, kind=kind, approved_text=own)
                        text = text.replace('\n', newline)
                        findings = []
                        if kind == 'rule':
                            rows, findings = _parse_rule_doc('EXT', text, 'docs/prose.md')
                            actual = rows[0]['rule_text']
                        else:
                            rows = _parse_definition_doc(text, 'docs/prose.md', findings)
                            actual = rows[0]['definition_text']
                        self.assertEqual(actual, expected)
                        self.assertEqual(rows[0]['status'], 'approved')
                        self.assertEqual(findings, [])

    def test_short_or_empty_packets_raise_structured_denials(self):
        for kind, identifier in (('rule', 'EXT-101'), ('definition', 'DIC-001')):
            text = marker('rules' if kind == 'rule' else 'definitions') + packet(identifier, '', kind=kind)
            for malformed in (text, text.replace('*system*\n\n', ''), text.replace(f'### {identifier}', '')):
                with self.subTest(kind=kind, text=malformed[-100:]), self.assertRaises(KaizenDenied):
                    parse_records(malformed, 'docs/prose.md', kind)


class DefinitionPacketChecks(unittest.TestCase):
    def definitions(self, *packets):
        return _parse_definition_doc(marker('definitions') + '\n'.join(packets), 'docs/definitions.md')

    def test_definition_hash_includes_term_and_body(self):
        rows = self.definitions(packet('DIC-001', 'A `widget`.', kind='definition',
                                      approved_text='Widget\nA widget.'))
        self.assertEqual((rows[0]['term'], rows[0]['definition_text'], rows[0]['status']),
                         ('Widget', 'A widget.', 'approved'))

    def test_definition_validation_is_retained(self):
        cases = [packet('DIC-001', 'It MUST act.', kind='definition'),
                 packet('DIC-001', kind='definition', metadata={'data-category': 'different'}),
                 packet('DIC-001', kind='definition', metadata={'data-semantic-key': 'UpperCase'}),
                 packet('DIC-001', kind='definition') * 2]
        for source in cases:
            with self.subTest(source=source[:40]), self.assertRaises(KaizenDenied):
                self.definitions(source)

    def test_definition_dependency_changes_effective_rule_hash(self):
        hashes = []
        for text in ('A widget.', 'A revised widget.'):
            definitions = self.definitions(packet('DIC-001', text, kind='definition'))
            rules, _ = _parse_rule_doc('EXT', rule_document(packet(body='Use DIC-001.')), 'docs/rules.md')
            _validate_and_hash_definitions(definitions, rules)
            hashes.append((rules[0]['content_hash'], rules[0]['effective_semantic_hash']))
        self.assertEqual(hashes[0][0], hashes[1][0])
        self.assertNotEqual(hashes[0][1], hashes[1][1])

    def test_dangling_and_cyclic_definitions_are_refused(self):
        first = packet('DIC-001', 'A DIC-002.', kind='definition')
        second = packet('DIC-002', 'A DIC-001.', kind='definition', term='Second')
        for sources, code in (((first,), 'DENIED_DOCTRINE_DEFINITION_REFERENCE'),
                              ((first, second), 'DENIED_DOCTRINE_DEFINITION_CYCLE')):
            with self.subTest(code=code), self.assertRaises(KaizenDenied) as denied:
                _validate_and_hash_definitions(self.definitions(*sources), [])
            self.assertEqual(denied.exception.code, code)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.doctrine.document_metadata',
                 'kaizen_components.doctrine.markdown_records',
                 'kaizen_components.doctrine.rule_itemizer',
                 'kaizen_components.doctrine.definition_itemizer',
                 'kaizen_components.doctrine.item_parsing'],
}
