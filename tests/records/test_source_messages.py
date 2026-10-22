"""Source parsing display preserves document bytes, canonical denial fields and custom maps."""
import copy
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components import output
from kaizen_components.doctrine import document_metadata as document
from kaizen_components.doctrine import exact_packets as packets
from kaizen_components.doctrine import markdown_records as markdown
from kaizen_components.doctrine import portable_discovery as discovery
from kaizen_components.doctrine import portable_metadata as metadata
from kaizen_components.doctrine import published_import
from kaizen_components.doctrine.integrity_manifest import item_entry
from kaizen_components.doctrine.sync_packets import sync_candidates
from kaizen_components.doctrine import source_configuration as configuration
from kaizen_components.manage import rules_service
from kaizen_components.savmi import catalogue


def declaration(**changes):
    return {'schema_version': 2, 'document_id': 'owner_document', 'kind': 'rules',
            'title': 'Owner {ñ}', 'coverage': 'Owner bytes', 'load_when': 'Owner condition',
            'edit_ownership': 'model', 'scope': 'project', 'targets': ['all'], **changes}


def marker(data):
    return '<!-- kaizen-document\n' + json.dumps(data, ensure_ascii=False) + '\n-->\n\n'


def exact_fields(body='Owner {ñ}\r\n', *, entity='rule_owner', order=1, kind='rule', term=''):
    return packets.packet_fields(entity_id=entity, kind=kind, body=body, term=term,
        metadata={'categories': ['docs']}, placement={'document_id': 'owner_document', 'display_id': f'W-{order}', 'order': order},
        predecessor=None)


def exact(body='Owner {ñ}\r\n', **options):
    fields = exact_fields(body, **options)
    kind = options.get('kind', 'rule')
    return packets.render_packet(kind, fields, body)


def initial(body='Owner **bytes**.', identifier='EXT-101'):
    data = {'id': identifier, 'data-categories': 'all'}
    return (marker({'schema_version': 1, 'kind': 'rules'}) + '<!-- kaizen-rule\n' + json.dumps(data) + '\n-->\n\n'
            + f'<a name="{identifier}"></a>\n\n### {identifier}\n\n' + body + '\n\n<!-- /kaizen-rule -->\n')


class SourceMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.root = Path('owner-root')
        self.config = configuration.SourceConfiguration('owner', ('guide',))

    def denied(self, operation):
        with self.assertRaises(KaizenDenied) as caught:
            operation()
        return caught.exception

    def bilingual(self, denied, canonical, spanish):
        before = copy.deepcopy(denied.payload())
        self.assertEqual(before['reason'], canonical)
        with catalogue.using_language('english'):
            self.assertEqual(render_denial(denied)['reason'], canonical)
        with catalogue.using_language('spanish'):
            rendered = render_denial(denied)
            self.assertIn(spanish, rendered['reason'])
            self.assertNotEqual(rendered['required_action'], before['required_action'])
        self.assertEqual(json.loads(json.dumps(denied.payload())), before)

    def discovered(self, raw, *, paths=('guide/owner.md',), config=None, outputs=()):
        location = Mock()
        location.read_bytes.side_effect = raw if isinstance(raw, list) else None
        location.read_bytes.return_value = raw
        entries = {}
        for content in raw if isinstance(raw, list) else [raw]:
            for candidate in sync_candidates(content, 'owner.md', 'rule'):
                if candidate.fields and 'entity_id' in candidate.fields:
                    assert candidate.body is not None
                    fields = candidate.fields
                    entry = exact_fields(candidate.body, entity=fields['entity_id'],
                                         order=int(fields['display_id'].rsplit('-', 1)[1]))
                    entries.setdefault(fields['entity_id'], item_entry(entry))
        manifest = {'owner_document': entries} if entries else {}
        with patch.object(discovery, 'candidates', return_value=paths), \
                patch.object(discovery, 'confined_path', return_value=location), \
                patch.object(discovery, 'load_manifest', return_value=manifest):
            return discovery.discover_sources(self.root, config or self.config, outputs=outputs)

    def test_strict_metadata_json_preserves_duplicate_key_text_and_error_fields(self):
        for raw, canonical, spanish in [('{"ñ{owner}":1,"ñ{owner}":2}', 'duplicate metadata key: ñ{owner}', 'duplicada: ñ{owner}'),
                                        ('{', 'metadata must contain one valid JSON object', 'objeto JSON válido'),
                                        ('[]', 'metadata must be an object', 'deben ser un objeto')]:
            denied = self.denied(lambda: document.strict_object(raw, 'owner {ñ}.md'))
            self.bilingual(denied, canonical, spanish)
            self.assertEqual(denied.fields['source_doc'], 'owner {ñ}.md')
        with catalogue.using_language('spanish'):
            custom = self.denied(lambda: document.invalid('owner', 'metadata must be an object', line=9))
            self.assertEqual(render_denial(custom)['reason'], 'metadata must be an object')
            self.assertEqual(custom.fields['line'], 9)

    def test_document_markers_refuse_at_the_actual_parser_boundary(self):
        cases = [
            ('<!-- kaizen-document\n{}', 'owner.html', 'unterminated document declaration comment', 'sin cerrar'),
            ('<html>' + marker({'schema_version': 1, 'kind': 'rules'}) + '</html>', 'owner.html',
             'place one document marker before the HTML element', 'antes del elemento HTML'),
            (marker({'schema_version': 1, 'kind': 'rules'}) * 2, 'owner.md', 'exactly one document marker is required', 'exactamente un marcador'),
            (marker({'schema_version': True, 'kind': 'rules'}), 'owner.md', 'expected schema_version 1 and kind', 'se esperaban'),
            (marker({'schema_version': 1, 'kind': 'rules'}), 'owner.html', 'document kind does not match its file format', 'formato de archivo'),
        ]
        for raw, path, canonical, spanish in cases:
            self.bilingual(self.denied(lambda: document.document_metadata(raw, path)), canonical, spanish)
        denied = self.denied(lambda: document.markdown_tokens('[name][ref]\n\n[ref]: owner', 'owner.md'))
        self.bilingual(denied, 'use inline links; reference-link definitions are not packet-local', 'enlaces en línea')

    def test_portable_metadata_refusals_keep_schema_values_and_input_unchanged(self):
        cases = [({'unexpected': 1}, 'document metadata contains missing or unknown fields', 'campos faltantes'),
                 ({'schema_version': True}, 'schema_version must be the integer 2', 'entero 2'),
                 ({'document_id': '../owner'}, 'document_id must be a portable stable identifier', 'identificador estable'),
                 ({'title': ' '}, 'title, coverage and load_when must be nonblank single-line strings', 'una sola línea'),
                 ({'kind': 'design-reference'}, 'Markdown declares rules or definitions; HTML declares design-reference', 'Markdown declara'),
                 ({'edit_ownership': 'automatic'}, 'edit_ownership must be human or model', 'human o model'),
                 ({'scope': 'global'}, 'scope must be project or machine', 'project o machine'),
                 ({'scope': 'machine', 'machine_id': 'a' * 64, 'targets': ['claude']},
                  'machine sources require rules, targets ["all"], and a SHA-256 machine_id', 'fuentes de máquina')]
        for changes, canonical, spanish in cases:
            data = declaration(**changes)
            before = copy.deepcopy(data)
            self.bilingual(self.denied(lambda: metadata.validate_document_metadata(data, 'guide.md')), canonical, spanish)
            self.assertEqual(data, before)
        duplicate = self.denied(lambda: metadata.unique_documents([('one.md', declaration()), ('ñ/two.md', declaration())]))
        self.bilingual(duplicate, 'document_id is declared by more than one source', 'más de una fuente')
        self.assertEqual(duplicate.fields['other_source'], 'one.md')

    def test_markdown_dynamic_capture_formats_once_and_keeps_opaque_content(self):
        calls = []

        class TokenType(str):
            def __format__(self, specification):
                calls.append(specification)
                return 'owner{ñ}'

        token = SimpleNamespace(children=[SimpleNamespace(type=TokenType('unknown'))])
        denied = self.denied(lambda: markdown.inline_text(token, 'owner.md'))
        self.bilingual(denied, 'unsupported inline prose: owner{ñ}', 'no admitido: owner{ñ}')
        self.assertEqual(calls, [''])
        raw = initial().replace('<a name="EXT-101"></a>', '<a name="EXT-102"></a>')
        anchor = self.denied(lambda: markdown.parse_records(raw, 'owner.md', 'rule'))
        self.bilingual(anchor, 'EXT-101 requires its matching empty name anchor', 'EXT-101 requiere')

    def test_markdown_packet_failures_keep_line_numbers_and_valid_projection(self):
        raw = initial()
        first = markdown.parse_records(raw, 'owner.md', 'rule')[0]
        self.assertEqual(first.body, 'Owner bytes.')
        for altered, canonical, spanish in [
            (raw.replace('### EXT-101', '### EXT-102'), 'rule heading does not match metadata id', 'no coincide'),
            (raw.replace('Owner **bytes**.', ''), 'record body is empty', 'está vacío'),
            (raw + '<!-- /kaizen-rule -->\n', 'record close has no opening', 'no tiene apertura'),
            (raw.replace('<!-- /kaizen-rule -->', ''), 'unclosed packet or empty marked document', 'sin cerrar'),
        ]:
            self.bilingual(self.denied(lambda: markdown.parse_records(altered, 'owner.md', 'rule')), canonical, spanish)
        with catalogue.using_language('spanish'):
            self.assertEqual(markdown.parse_records(raw, 'owner.md', 'rule')[0], first)

    def test_exact_packet_integrity_and_framing_refusals_preserve_input_bytes(self):
        raw = marker(declaration()).encode('utf-8') + exact('First')
        cases = [(raw.replace(b'First', b'Other'), 'authored body or revision metadata checksum does not match', 'suma de verificación'),
                 (raw + exact('Second'), 'an entity occurs more than once in the document', 'más de una vez'),
                 (raw.replace(b'First', b'F'), 'packet framing or declared body byte boundaries do not match', 'límites de bytes'),
                 (b'\xff', 'invalid exact packet fields or values', 'campos o valores no válidos'),
                 (b'Owner only', 'exact packets require a version 2 rule or definition document', 'versión 2')]
        for altered, canonical, spanish in cases:
            before = hashlib.sha256(altered).hexdigest()
            manifest = {'rule_owner': item_entry(exact_fields('First'))}
            self.bilingual(self.denied(lambda: packets.read_exact_packets(altered, 'owner.md', manifest=manifest)), canonical, spanish)
            self.assertEqual(hashlib.sha256(altered).hexdigest(), before)
        for body, canonical, spanish in [(' ', 'a marked item document requires at least one nonempty item', 'no vacío'),
                                         ('### Heading', 'unsupported body syntax; use supported Markdown without external reference definitions', 'sintaxis de cuerpo')]:
            self.bilingual(self.denied(lambda: packets.validate_body(body, 'owner.md')), canonical, spanish)

    def test_exact_definition_roundtrip_and_hashes_are_language_independent(self):
        body, term = 'Café {owner}\r\nSecond\r\n', '  Término {exacto}  '
        values = []
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                raw = marker(declaration(kind='definitions')).encode('utf-8') + exact(body, kind='definition', term=term)
                record, = packets.read_exact_packets(raw, 'unrelated/name.md', manifest={
                    'rule_owner': item_entry(exact_fields(body, kind='definition', term=term))})
                values.append((raw, record.fields, record.body, record.body_span))
                self.assertEqual(raw[slice(*record.body_span)], body.encode('utf-8'))
                self.assertEqual(record.fields['term'], term)
                self.assertEqual(record.fields['body_sha256'], hashlib.sha256(body.encode('utf-8')).hexdigest())
        self.assertEqual(values[0], values[1])

    def test_discovery_conflicts_refuse_with_original_path_and_identity_metadata(self):
        raw = marker(declaration()).encode('utf-8') + exact()
        cases = [({'raw': raw, 'outputs': ('guide/owner.md',)}, 'a source path is also a rendered instruction file', 'archivo de instrucciones'),
                 ({'raw': raw, 'config': replace(self.config, scope='machine')}, 'source scope does not match the configured namespace', 'espacio de nombres'),
                 ({'raw': raw, 'config': replace(self.config, display_id_pattern='OTHER')}, 'display IDs must match the configured grammar and be unique within their document', 'gramática configurada'),
                 ({'raw': [raw, raw], 'paths': ('one.md', 'two.md')}, 'an entity identity occurs in multiple documents', 'varios documentos'),
                 ({'raw': marker(declaration()).encode() + exact(entity='rule_first', order=2) + exact(entity='rule_second', order=1)},
                  'item positions must be unique and increase in document order', 'orden del documento'),
                 ({'raw': initial().encode()}, 'portable discovery requires version 2 metadata or a configured structural adapter', 'versión 2')]
        for arguments, canonical, spanish in cases:
            denied = self.denied(lambda: self.discovered(**arguments))
            self.bilingual(denied, canonical, spanish)
            self.assertIn('source_doc', denied.fields)
        self.assertEqual(self.discovered(raw)[0].raw, raw)

    def test_configuration_refusals_preserve_paths_and_do_not_traverse_invalid_roots(self):
        with patch.object(Path, 'resolve') as resolve:
            denied = self.denied(lambda: configuration.confined_path(self.root, '../owner {ñ}'))
        resolve.assert_not_called()
        self.bilingual(denied, 'source, exclusion and adapter paths must remain inside the repository without links', 'sin enlaces')
        self.assertEqual(denied.fields['path'], '../owner {ñ}')
        invalid = self.denied(lambda: replace(self.config, namespace_id=' ').validate(self.root))
        self.bilingual(invalid, 'invalid doctrine source configuration fields', 'no válidos o faltantes')
        location = Mock()
        location.is_dir.return_value = False
        with patch.object(configuration, 'confined_path', return_value=location):
            missing = self.denied(lambda: self.config.validate(self.root))
        self.bilingual(missing, 'source_roots must name existing repository directories', 'directorios existentes')
        location.is_dir.return_value = True
        with patch.object(configuration, 'confined_path', return_value=location):
            pattern = self.denied(lambda: replace(self.config, display_id_pattern='[').validate(self.root))
        self.bilingual(pattern, 'display_id_pattern must be a valid bounded pattern', 'válido y acotado')

    def test_custom_map_replacements_and_individual_overrides_stay_opaque(self):
        for module, fail in [(metadata, lambda: metadata.invalid_metadata('owner', 'fields')),
                             (packets, lambda: packets._deny('owner', 'shape')),
                             (discovery, lambda: discovery._deny('owner', 'version')),
                             (configuration, lambda: configuration.invalid_configuration('shape'))]:
            for replacement in (dict(module.TEXT), {name: 'owner {' + name + '} ñ' for name in module.TEXT}):
                with patch.object(module, 'TEXT', replacement), catalogue.using_language('spanish'):
                    denied = self.denied(fail)
                    self.assertEqual(render_denial(denied), denied.payload())
            with patch.dict(module.TEXT, {'action': 'owner action {ñ}'}), catalogue.using_language('spanish'):
                denied = self.denied(fail)
                rendered = render_denial(denied)
                self.assertEqual(rendered['required_action'], 'owner action {ñ}')
                self.assertNotEqual(rendered['reason'], denied.fields['reason'])

    def test_public_snapshot_route_emits_spanish_but_keeps_canonical_json_before_any_transaction(self):
        location = Mock()
        location.read_bytes.return_value = b'\xff'
        with patch.object(rules_service, 'command_context', return_value=(self.root, self.config)), \
                patch.object(rules_service, '_payload', return_value={'request_id': 'owner_request', 'published_snapshot': True}), \
                patch.object(discovery, 'candidates', return_value=('guide/owner.md',)), \
                patch.object(discovery, 'confined_path', return_value=location), patch.object(published_import, 'write_tx') as write:
            denied = self.denied(lambda: rules_service._execute(SimpleNamespace(area='rules'), 'sync', {}))
        write.assert_not_called()
        self.bilingual(denied, 'source must be readable UTF-8', 'poder leerse como UTF-8')
        with catalogue.using_language('spanish'):
            terminal, wire = io.StringIO(), io.StringIO()
            with patch('sys.stderr', terminal):
                self.assertEqual(output.emit_error(render_denial(denied) | {'exit_code': 2}), 2)
            with patch('sys.stderr', wire):
                output.emit_error(denied.payload(), as_json=True)
            self.assertIn('poder leerse como UTF-8', terminal.getvalue())
            self.assertEqual(json.loads(wire.getvalue()), denied.payload())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.doctrine.document_metadata', 'kaizen_components.doctrine.markdown_records',
                 'kaizen_components.doctrine.portable_metadata', 'kaizen_components.doctrine.exact_packets',
                 'kaizen_components.doctrine.portable_discovery', 'kaizen_components.doctrine.source_configuration'],
}
