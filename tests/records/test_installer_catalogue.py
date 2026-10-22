"""Native setup data contracts, without running installers or native hosts."""
import re
import string
import unicodedata
from pathlib import Path
from unittest import TestCase
from kaizen_components.language_metadata import inspect

ROOT = Path(__file__).resolve().parents[2]
TOPICS = ('selectors_arguments', 'choices', 'help')


def read_pack(language):
    result = {}
    for topic in TOPICS:
        raw = (ROOT / 'setup/languages' / language / (language + '_' + topic + '.tsv')).read_bytes()
        if b'\0' in raw or b'\r' in raw:
            raise ValueError('NUL or non-LF data')
        _, body = inspect(raw, Path(language + '.tsv'), language)
        for line in body.splitlines():
            key, separator, encoded = line.partition('\t')
            if not separator or '\t' in encoded or key in result or not re.fullmatch(r'[a-z][a-z0-9_.-]*', key):
                raise ValueError('row')
            value, position = [], 0
            while position < len(encoded):
                character = encoded[position]
                if character == '\\':
                    position += 1
                    character = {'n': '\n', 'r': '\r', 't': '\t', '\\': '\\'}[encoded[position]]
                value.append(character)
                position += 1
            result[key] = ''.join(value)
    return result


def captures(value):
    return tuple(field for _, field, _, _ in string.Formatter().parse(value) if field is not None)


class InstallerCatalogueChecks(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.english = read_pack('english')
        cls.spanish = read_pack('spanish')

    def test_all_topics_have_exact_keys_captures_and_unicode(self):
        self.assertEqual(self.english.keys(), self.spanish.keys())
        for key, english in self.english.items():
            with self.subTest(key=key):
                self.assertEqual(captures(english), captures(self.spanish[key]))
                self.assertTrue(all(field.isdecimal() and int(field) <= 63 for field in captures(english)))
                for value in (english, self.spanish[key]):
                    self.assertEqual(unicodedata.normalize('NFC', value), value)

    def test_alias_domains_are_unambiguous_across_both_languages(self):
        identities = {}
        for key in self.english:
            if not key.startswith(('alias.', 'choice.')):
                continue
            for value in (self.english[key], self.spanish[key]):
                self.assertFalse(re.search(r'[\s=\\{}]', value), key)
                identity = (key.rsplit('.', 1)[0], unicodedata.normalize('NFKC', value).casefold())
                self.assertIn(identities.get(identity), (None, key))
                identities[identity] = key

    def test_public_entry_options_are_admitted_and_have_real_help(self):
        for name in ('install-agent-kaizen', 'install-comfyui', 'install-ollama', 'install-pytorch', 'link-skills', 'setup'):
            source = (ROOT / 'setup' / (name + '.sh')).read_text(encoding='utf-8')
            parser = source[source.index('while [ $# -gt 0 ]; do'):source.index('\ndone', source.index('while [ $# -gt 0 ]; do'))]
            help_key = 'posix.entry.' + name.replace('-', '_') + '.help'
            self.assertIn('--idioma', self.spanish[help_key])
            self.assertIn('--ayuda', self.spanish[help_key])
            for pattern in re.findall(r'^    ((?:--[a-z-]+|-h)(?:\|--[a-z-]+)*)\)', parser, re.M):
                for token in pattern.split('|'):
                    if token == '-h':
                        continue
                    self.assertIn(token, self.english[help_key] + self.spanish[help_key])
            self.assertLess(source.index('ak_language_select_arguments'), source.index('while [ $# -gt 0 ]; do'))

    def test_powershell_aliases_bind_to_declared_pack_data(self):
        for name in ('install-agent-kaizen', 'install-comfyui', 'install-ollama', 'install-pytorch', 'link-skills'):
            source = (ROOT / 'setup' / (name + '.ps1')).read_text(encoding='utf-8-sig')
            parameters = source[source.index('param('):source.index('\n)', source.index('param('))]
            for match in re.finditer(r"\[Alias\('([^']+)'\)\]\s*\[(?:string|switch)\]\s*\$(\w+)", parameters):
                alias, name = match.groups()
                self.assertEqual('-' + alias, self.spanish['alias.powershell.' + name.lower()])
            self.assertIn("[Alias('Idioma')]", parameters)

    def test_cmd_data_contains_exact_consumed_subset_and_roundtrip(self):
        source = (ROOT / 'setup/SetDevRoot.cmd').read_text(encoding='utf-8')
        used = set(re.findall(r'\b(?:print|prompt) (bootstrap\.cmd\.[a-z_]+)', source))
        used.update(re.findall(r'call :target_invalid (bootstrap\.cmd\.[a-z_]+)', source))
        for language, pack in (('english', self.english), ('spanish', self.spanish)):
            raw = b''.join((ROOT / 'setup/languages' / language / f'{language}_cmd_{topic}.tsv').read_bytes()
                           for topic in ('metadata', 'choices', 'help'))
            self.assertNotIn(b'\r', raw)
            lines = []
            for topic in ('metadata', 'choices', 'help'):
                path = ROOT / 'setup/languages' / language / f'{language}_cmd_{topic}.tsv'
                _, body = inspect(path.read_bytes(), path, language)
                lines.extend(body.splitlines())
            self.assertTrue(all(line.count('\t') == 1 for line in lines))
            fields = dict(line.split('\t') for line in lines)
            self.assertEqual(len(fields), len(lines))
            values = {key.removeprefix('AK_MSG_'): value for key, value in fields.items() if key.startswith('AK_MSG_')}
            self.assertEqual(set(values), used)
            escape = dict(zip('~qpecalgvorbd', '~"%!^&<>|(){}'))
            for key, value in values.items():
                self.assertIsNone(re.search(r'[%!^&<>|()"]', value), key)
                restored = re.sub(r'~(.)', lambda match: escape[match[1]], value)
                self.assertEqual(restored, pack[key], key)
            other = {key: value for key, value in fields.items() if not key.startswith('AK_MSG_')}
            self.assertEqual(other, {
                'AK_LANGUAGE_BINDING_VERSION': '1',
                'AK_CHOICE_YES': 'Y' if language == 'english' else 'si',
                'AK_CHOICE_YES_ACCENT': 'Y' if language == 'english' else 'sí',
                'AK_CHOICE_YES_SHORT': 'Y' if language == 'english' else 's',
                'AK_CHOICE_CONFIRM_KEYS': 'YN' if language == 'english' else 'YNS',
            })

    def test_native_executable_cmd_is_ascii_and_lf(self):
        for name in ('Install-Agent-Kaizen.cmd', 'SetDevRoot.cmd', 'installer-language.cmd'):
            with self.subTest(name=name):
                raw = (ROOT / 'setup' / name).read_bytes()
                self.assertNotIn(b'\r', raw)
                self.assertTrue(raw.isascii())

    def test_bootstrap_forwarder_keeps_opaque_argv_and_original_probe(self):
        source = (ROOT / 'setup/Install-Agent-Kaizen.cmd').read_text(encoding='utf-8')
        payloads = re.findall(r'^powershell.exe .* -File .*$', source, re.M)
        self.assertEqual(len(payloads), 2)
        self.assertTrue(all(line.endswith('%*') for line in payloads))
        self.assertEqual(source.count('powershell.exe -NoProfile -NonInteractive -Command'), 1)
        self.assertNotIn('AK_LANGUAGE_LOADER', source)
        self.assertNotIn('language_scan', source)
        self.assertNotIn('chcp', source.lower())
        self.assertIn('SoloPlan', source)

    def test_canonical_steps_and_skip_state_have_separate_display(self):
        common = (ROOT / 'setup/installer-common.sh').read_text(encoding='utf-8')
        json_begin = common.index('ak_write_plan_json()')
        json_end = common.index('\nak_save_state()', json_begin)
        self.assertNotIn('ak_word', common[json_begin:json_end].split('} > "$path"')[0])
        self.assertIn('AK_STEP_SKIP_REASON="${1:-}"', common)
        self.assertIn('ak_step_skipped "$canonical" "$selected"', common)
        self.assertIn('$(ak_json_escape "$name")', common)
        self.assertIn('$(ak_json_escape "$reason")', common)

    def test_primary_cli_examples_do_not_claim_configuration_changed(self):
        self.assertIn('no modifica', self.spanish['posix.entry.setup.help'].lower())
        selected = '\n'.join(value for value in self.spanish.values() if 'kaizen.py' in value)
        self.assertNotIn('kaizen.py gestionar', selected)
        self.assertIn('conserve', self.spanish['common.language_bundle'].lower())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['setup.languages', 'setup.installer-language', 'setup.Install-Agent-Kaizen', 'setup.SetDevRoot'],
}
