"""Bounded Bash parser/render fixtures; no installer body is executed."""
import os
import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[2]


class InstallerBashChecks(TestCase):
    def setUp(self):
        if os.name == 'nt':
            self.skipTest('Native Linux/macOS Bash fixture not run on Windows; WSL is not platform evidence.')
        self.bash = shutil.which('bash')
        if not self.bash:
            self.skipTest('Bash is unavailable; native fixture not run.')
        self.temporary = tempfile.TemporaryDirectory(dir=os.environ['KAIZEN_TEST_FIXTURE_ROOT'], prefix='installer-bash-')
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.loader = ROOT / 'setup/installer-language.sh'

    def run_fixture(self, source, *arguments, environment=None):
        fixture = self.directory / 'fixture.sh'
        fixture.write_text(source, encoding='utf-8', newline='\n')
        env = dict(os.environ, AK_LANGUAGE_PACK='english')
        env.update(environment or {})
        return subprocess.run([self.bash, str(fixture), *arguments], capture_output=True, text=True,
                              encoding='utf-8', errors='strict', cwd=self.directory, env=env, timeout=30)

    def language(self, body, *arguments, environment=None):
        return self.run_fixture('set -euo pipefail\n. ' + shlex.quote(str(self.loader)) + '\n' + body,
                                *arguments, environment=environment)

    def test_actual_native_sources_parse_without_execution(self):
        paths = sorted((ROOT / 'setup').glob('*.sh'))
        paths += sorted((ROOT / 'setup/install-agent-kaizen-posix').glob('*.sh'))
        paths += sorted((ROOT / 'setup/installer-common-posix').glob('*.sh'))
        for path in paths:
            with self.subTest(path=path.name):
                result = subprocess.run([self.bash, '-n', str(path)], capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_explicit_language_beats_environment_and_opaque_tokens_are_not_options(self):
        result = self.language('''ak_language_select_arguments '--ref --referencia' "$@"
printf '%s\\n' "$AK_SELECTED_LANGUAGE" "${AK_LANGUAGE_ARGUMENTS[@]}"
''', '--ref', '--idioma', '--language-pack', 'english', environment={'AK_LANGUAGE_PACK': 'spanish'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ['english', '--ref', '--idioma'])
        result = self.language('ak_language_select_arguments "" "$@"\nprintf "%s" "$AK_SELECTED_LANGUAGE"\n',
                               '--idioma', 'spanish')
        self.assertEqual((result.returncode, result.stdout), (0, 'spanish'))

    def test_capture_bytes_and_canonical_sidecar_are_independent(self):
        opaque = 'D:/modelos/{0}%! á & "quotes" $(touch NO) `echo NO`'
        result = self.language('''ak_language_init spanish
ak_language_assign AK_DUP_REASON posix.duplication_state.reason_002 "$OPAQUE"
printf '%s\\n' "$AK_DUP_REASON"
ak_language_retained AK_DUP_REASON "$AK_DUP_REASON"
printf '\\n'
ak_language_retained AK_DUP_REASON 'opaque replacement'
''', environment={'OPAQUE': opaque})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            'master extension identity is missing or malformed: ' + opaque + '/vscode_ext/package.json',
            'la identidad de la extensión principal falta o está mal formada: ' + opaque + '/vscode_ext/package.json',
            'opaque replacement'])
        self.assertFalse((self.directory / 'NO').exists())

    def test_confirmation_prefix_defaults_and_selected_closed_values(self):
        source = (ROOT / 'setup/install-agent-kaizen-posix/core.sh').read_text(encoding='utf-8')
        function = re.search(r'^ask_yes_no\(\) \{\n.*?^\}', source, re.M | re.S)[0]
        result = self.language('ak_language_init spanish\n' + function + '''
ask_yes_no prompt n </dev/null
ask_yes_no prompt y </dev/null
ask_yes_no prompt n <<< 'sí'
ask_yes_no prompt y <<< 'no'
ak_language_choice extension copia
ak_language_choice selection todos
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '0110copyall')
        self.assertIn('[s/N]', result.stderr)
        self.assertIn('[S/n]', result.stderr)

    def test_selected_aliases_in_actual_parser_prefix_preserve_opaque_values(self):
        source = (ROOT / 'setup/install-agent-kaizen.sh').read_text(encoding='utf-8')
        end = source.index('\ndone', source.index('while [ $# -gt 0 ]; do')) + len('\ndone')
        prefix = source[:end]
        before = 'AK_LANGUAGE_LOADER="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/installer-language.sh"'
        self.assertEqual(prefix.count(before), 1)
        prefix = prefix.replace(before, 'AK_LANGUAGE_LOADER=' + shlex.quote(str(self.loader)))
        prefix += '\nprintf "%s\\n" "$DEVROOT_ARG" "$REF" "$AK_NO_INPUT" "$AK_ASSUME_YES" "$AK_PLAN_ONLY"\n'
        opaque = 'D:/quoted & %! {roots}'
        result = self.run_fixture(prefix, '--idioma', 'spanish', '--raiz-desarrollo', opaque,
                                  '--referencia', '--idioma', '--sin-entrada', '--solo-plan')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [opaque, '--idioma', '1', '0', '1'])
        help_result = self.run_fixture(prefix, '--idioma', 'spanish', '--ayuda')
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn('--raiz-desarrollo', help_result.stdout)
        self.assertEqual(sorted(path.name for path in self.directory.iterdir()), ['fixture.sh'])

    def test_invalid_pack_name_encoding_capture_and_escape_refuse(self):
        shutil.copytree(ROOT / 'setup/languages', self.directory / 'languages')
        topic = self.directory / 'languages/spanish/spanish_help.tsv'
        original = topic.read_bytes()
        prefix = 'AK_LANGUAGE_ROOT=' + shlex.quote(str(self.directory / 'languages')) + '\nak_language_init "$1"\n'
        result = self.language(prefix, '../spanish')
        self.assertEqual(result.returncode, 78)
        self.assertIn('AK_LANGUAGE_NAME', result.stderr)
        for bad, expected in ((original.split(b'\n', 1)[1], 'AK_LANGUAGE_METADATA'),
                              (original.replace(b'"spanish"', b'"english"', 1), 'AK_LANGUAGE_METADATA'),
                              (original + b'\xff', 'AK_LANGUAGE_UTF8'),
                              (original + b'posix.invalid\\tbad\n', 'AK_LANGUAGE_ROW'),
                              (original.replace(b'posix.core.message_001\t', b'posix.core.message_001\t{9}', 1), 'AK_LANGUAGE_CAPTURES'),
                              (original.replace(b'posix.core.message_001\t', b'posix.core.message_001\t\\x', 1), 'AK_LANGUAGE_ESCAPE')):
            with self.subTest(expected=expected):
                topic.write_bytes(bad)
                result = self.language(prefix, 'spanish')
                self.assertEqual(result.returncode, 78, result.stderr)
                self.assertIn(expected, result.stderr)
        topic.write_bytes(original)

    def test_plan_json_and_retained_state_stay_english_under_spanish(self):
        source = (ROOT / 'setup/install-agent-kaizen-posix/core.sh').read_text(encoding='utf-8')
        functions = '\n'.join(re.search(r'^' + name + r'\(\) \{\n.*?^\}', source, re.M | re.S)[0]
                              for name in ('show_plan', 'write_plan_json'))
        result = self.language('''ak_language_init spanish
json_escape() { printf '%s' "$1"; }
DEVROOT=/fixture; REPO_URL=opaque; REF=''; LOG_ROOT=/fixture/logs
AK_DUPLICATE=''; AK_PLAN_ONLY=1; AK_SELF_TEST=0
AK_NO_NETWORK=1; AK_NO_EXTERNAL=1; AK_NO_USER_ENV=1; AK_NO_INPUT=1
STEPS=('preflight|Resolve DEVROOT and installer mode')
AK_LANGUAGE_STEP_IDS=(preflight); AK_LANGUAGE_STEP_KEYS=(posix.step.main.preflight)
''' + functions + '''
show_plan
write_plan_json "$1"
''', str(self.directory / 'plan.json'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Determinar DEVROOT', result.stdout)
        self.assertIn('Resolve DEVROOT and installer mode', (self.directory / 'plan.json').read_text(encoding='utf-8'))


class EmbeddedInstallerPythonChecks(TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=os.environ['KAIZEN_TEST_FIXTURE_ROOT'], prefix='installer-embedded-')
        self.directory = Path(temporary.name)

        def cleanup():
            temporary.cleanup()
            self.assertFalse(self.directory.exists())

        self.addCleanup(cleanup)
        source = (ROOT / 'setup/install-agent-kaizen-posix/duplication_state.sh').read_text(encoding='utf-8')
        self.blocks = re.findall(r"<<'PY'\n(.*?)\nPY", source, re.S)

    def invoke(self, block, first, second):
        marker = 'sys.excepthook = _ak_hook\n'
        self.assertEqual(block.count(marker), 1)
        recorder = '''
import json
_fixture_hook = sys.excepthook
def _record_error(kind, error, frames):
    print(json.dumps({"type": kind.__name__, "args": error.args, "cause": error.__cause__ is None}))
    _fixture_hook(kind, error, frames)
sys.excepthook = _record_error
'''
        block = block.replace(marker, marker + recorder)
        fixture = self.directory / 'embedded.py'
        fixture.write_text(block, encoding='utf-8', newline='\n')
        return subprocess.run([sys.executable, '-B', str(fixture), str(first), str(second),
                               str(ROOT / 'setup/languages/english/english_help.tsv'), str(ROOT / 'setup/languages/spanish/spanish_help.tsv')],
                              cwd=self.directory, capture_output=True, text=True, encoding='utf-8', timeout=30)

    def test_manifest_owned_errors_keep_type_args_and_traceback_with_selected_final_line(self):
        block = next(value for value in self.blocks if 'publisher, name, display =' in value)
        manifest = self.directory / 'package.json'
        for field, canonical, selected in (('publisher', 'invalid publisher', 'publisher no es válido'),
                                            ('name', 'invalid name', 'name no es válido'),
                                            ('displayName', 'invalid displayName', 'displayName no es válido')):
            with self.subTest(field=field):
                value = {'publisher': 'publisher', 'name': 'name', 'displayName': 'Display'}
                value[field] = None
                manifest.write_text(json.dumps(value), encoding='utf-8')
                result = self.invoke(block, manifest, 'id')
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(json.loads(result.stdout), {'type': 'ValueError', 'args': [canonical], 'cause': True})
                self.assertIn('Traceback (most recent call last)', result.stderr)
                self.assertIn('embedded.py', result.stderr)
                self.assertTrue(result.stderr.rstrip().endswith('ValueError: ' + selected), result.stderr)

    def test_commit_owned_errors_and_unknown_error_fallback_have_no_rename_effect(self):
        block = next(value for value in self.blocks if 'source, destination = sys.argv[1:3]' in value)
        different = self.invoke(block, self.directory / 'one/a', self.directory / 'two/b')
        self.assertEqual(json.loads(different.stdout)['args'], ['extension stage and destination must share one parent'])
        self.assertTrue(different.stderr.rstrip().endswith('ValueError: La carpeta de preparación y el destino de la extensión deben compartir el directorio padre'))
        marker = 'source, destination = sys.argv[1:3]'
        self.assertEqual(block.count(marker), 1)
        isolated = block.replace(marker, "sys.platform = 'kaizen-fixture'\nctypes.CDLL = lambda *args, **kwargs: object()\n" + marker)
        unsupported = self.invoke(isolated, self.directory / 'a', self.directory / 'b')
        self.assertEqual(json.loads(unsupported.stdout)['args'], ['exclusive same-parent directory rename is unavailable'])
        self.assertTrue(unsupported.stderr.rstrip().endswith('RuntimeError: No está disponible el cambio de nombre exclusivo de un directorio dentro del mismo directorio padre'))
        occupied = self.directory / 'b'
        occupied.write_bytes(b'opaque retained bytes')
        unknown = self.invoke(isolated, self.directory / 'a', occupied)
        self.assertEqual(json.loads(unknown.stdout)['type'], 'FileExistsError')
        self.assertTrue(unknown.stderr.rstrip().endswith('FileExistsError: ' + str(occupied)))
        self.assertEqual(occupied.read_bytes(), b'opaque retained bytes')
        self.assertFalse((self.directory / 'a').exists())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'subprocess',
    'subjects': ['setup.installer-language.sh', 'setup.install-agent-kaizen-posix', 'setup.installer-common.sh'],
}
