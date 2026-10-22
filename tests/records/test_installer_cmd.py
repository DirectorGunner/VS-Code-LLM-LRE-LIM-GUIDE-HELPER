"""CMD data rendering fixtures only; installers, registry writes and elevation never run."""
import os
import re
import subprocess
import tempfile
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[2]


class InstallerCmdChecks(TestCase):
    def setUp(self):
        if os.name != 'nt':
            self.skipTest('Native CMD fixture not run on this platform.')
        self.host = Path(os.environ['SystemRoot']) / 'System32/cmd.exe'
        if not self.host.is_file():
            self.skipTest('CMD is unavailable; native fixture not run.')
        temporary = tempfile.TemporaryDirectory(dir=os.environ['KAIZEN_TEST_FIXTURE_ROOT'], prefix='installer-cmd-')
        self.directory = Path(temporary.name)

        def cleanup():
            temporary.cleanup()
            self.assertFalse(self.directory.exists())

        self.addCleanup(cleanup)

    def run_fixture(self, body, *, environment=None, loader=None):
        fixture = self.directory / 'fixture.cmd'
        fixture.write_text('@echo off\nsetlocal DisableDelayedExpansion\n' + body, encoding='utf-8', newline='\n')
        self.assertNotIn(b'\r', fixture.read_bytes())
        env = dict(os.environ, AK_LANGUAGE_PACK='english', AK_LANGUAGE_REQUEST='spanish',
                   AK_TEST_LOADER=str(loader or ROOT / 'setup/installer-language.cmd'))
        env.update(environment or {})
        return subprocess.run([str(self.host), '/d', '/c', str(fixture)], capture_output=True,
                              cwd=self.directory, env=env, timeout=30)

    def test_render_preserves_all_opaque_metacharacters_and_restores_codepage(self):
        body = '''for /f "tokens=2 delims=:" %%C in ('chcp') do for /f "tokens=*" %%D in ("%%C") do set "AK_BEFORE=%%D"
call "%AK_TEST_LOADER%" init
if errorlevel 1 exit /b 78
call "%AK_TEST_LOADER%" print bootstrap.cmd.current AK_TEST_OPAQUE
set "AK_RESULT=%errorlevel%"
call "%AK_TEST_LOADER%" restore
for /f "tokens=2 delims=:" %%C in ('chcp') do for /f "tokens=*" %%D in ("%%C") do set "AK_AFTER=%%D"
if not "%AK_BEFORE%"=="%AK_AFTER%" exit /b 80
if not "%AK_RESULT%"=="0" exit /b 79
exit /b 0
'''
        for opaque in ('', r'X:\á\{0}%NAME%!bang! & | < > ^ ( ) "quote"', '%COMSPEC% & echo NO>NO', '100% !! ~~'):
            with self.subTest(opaque=opaque):
                result = self.run_fixture(body, environment={'AK_TEST_OPAQUE': opaque})
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
                self.assertEqual(result.stdout.decode('utf-8').rstrip('\r\n'), 'DEVROOT guardado actualmente: "' + opaque + '"')
                self.assertFalse((self.directory / 'NO').exists())

    def test_confirmation_accepts_only_explicit_aliases_without_changing_default(self):
        body = '''call "%AK_TEST_LOADER%" init
if errorlevel 1 exit /b 78
call "%AK_TEST_LOADER%" yes AK_TEST_ANSWER
set "AK_RESULT=%errorlevel%"
call "%AK_TEST_LOADER%" restore
exit /b %AK_RESULT%
'''
        for answer, expected in (('Y', 0), ('s', 0), ('si', 0), ('sí', 0), ('', 1), ('n', 1), ('something', 1), ('s & echo NO>NO', 1)):
            with self.subTest(answer=answer):
                result = self.run_fixture(body, environment={'AK_TEST_ANSWER': answer})
                self.assertEqual(result.returncode, expected, result.stderr.decode(errors='replace'))
                self.assertFalse((self.directory / 'NO').exists())

    def test_invalid_language_is_data_and_missing_bundle_has_bilingual_fallback(self):
        for name in ('../spanish', 'spanish" & echo NO>NO', 'spanish!', 'SPANISH'):
            result = self.run_fixture('call "%AK_TEST_LOADER%" init\nexit /b %errorlevel%\n',
                                      environment={'AK_LANGUAGE_REQUEST': name})
            self.assertEqual(result.returncode, 78)
            self.assertIn(b'AK_LANGUAGE_NAME', result.stdout)
            self.assertFalse((self.directory / 'NO').exists())
        copied = self.directory / 'installer-language.cmd'
        copied.write_bytes((ROOT / 'setup/installer-language.cmd').read_bytes())
        result = self.run_fixture('call "%AK_TEST_LOADER%" init\nexit /b %errorlevel%\n', loader=copied)
        self.assertEqual(result.returncode, 78)
        self.assertIn(b'keep the complete setup folder', result.stdout)
        self.assertIn(b'conserve juntas', result.stdout)

    def test_invalid_format_index_refuses_without_expanding_into_command_source(self):
        body = '''call "%AK_TEST_LOADER%" init
if errorlevel 1 exit /b 77
set "AK_MSG_fixture={7}"
call "%AK_TEST_LOADER%" print fixture AK_TEST_OPAQUE
set "AK_RESULT=%errorlevel%"
call "%AK_TEST_LOADER%" restore
exit /b %AK_RESULT%
'''
        result = self.run_fixture(body, environment={'AK_TEST_OPAQUE': 'unused'})
        self.assertEqual(result.returncode, 78)

    def copied_pack(self, text):
        loader = self.directory / 'installer-language.cmd'
        loader.write_bytes((ROOT / 'setup/installer-language.cmd').read_bytes())
        parts = {'metadata': [], 'choices': [], 'help': []}
        for row in text.splitlines(keepends=True):
            if row.startswith('# kaizen-language-pack '):
                continue
            topic = ('metadata' if row.startswith('AK_LANGUAGE_BINDING_VERSION\t') else
                     'choices' if row.startswith('AK_CHOICE_') else 'help')
            parts[topic].append(row)
        for topic, rows in parts.items():
            data = self.directory / f'languages/spanish/spanish_cmd_{topic}.tsv'
            data.parent.mkdir(parents=True, exist_ok=True)
            from kaizen_components.language_metadata import header
            data.write_text(header('spanish', 'messages', '.tsv') + ''.join(rows), encoding='utf-8', newline='\n')
            self.assertNotIn(b'\r', data.read_bytes())
        return loader

    def test_metadata_missing_mismatch_and_injection_are_refused(self):
        original = ''.join((ROOT / f'setup/languages/spanish/spanish_cmd_{topic}.tsv').read_text(encoding='utf-8')
                           for topic in ('metadata', 'choices', 'help'))
        loader = self.copied_pack(original)
        path = self.directory / 'languages/spanish/spanish_cmd_metadata.tsv'
        valid = path.read_bytes()
        for raw in (valid.split(b'\n', 1)[1], valid.replace(b'"spanish"', b'"english"', 1),
                    b'# kaizen-language-pack " & echo INJECTED>injected.txt\n' + valid.split(b'\n', 1)[1]):
            path.write_bytes(raw)
            result = self.run_fixture('call "%AK_TEST_LOADER%" init\nexit /b %errorlevel%\n', loader=loader)
            self.assertEqual(result.returncode, 78)
            self.assertFalse((self.directory / 'injected.txt').exists())

    def test_data_rows_refuse_malformed_keys_values_and_duplicates_without_execution(self):
        original = ''.join((ROOT / f'setup/languages/spanish/spanish_cmd_{topic}.tsv').read_text(encoding='utf-8')
                           for topic in ('metadata', 'choices', 'help'))
        control = self.run_fixture('''call "%AK_TEST_LOADER%" init
if errorlevel 1 exit /b 77
call "%AK_TEST_LOADER%" print bootstrap.cmd.current AK_TEST_OPAQUE
set "AK_RESULT=%errorlevel%"
call "%AK_TEST_LOADER%" restore
exit /b %AK_RESULT%
''', loader=self.copied_pack(original), environment={'AK_TEST_OPAQUE': 'fixture'})
        self.assertEqual(control.returncode, 0, control.stderr.decode(errors='replace'))
        self.assertEqual(control.stdout.decode('utf-8').rstrip('\r\n'), 'DEVROOT guardado actualmente: "fixture"')
        key = 'AK_MSG_bootstrap.cmd.current\t'
        row = next(line for line in original.splitlines() if line.startswith(key)) + '\n'
        self.assertEqual(original.count(row), 1)
        cases = (
            original + 'COMSPEC\tchanged\n',
            original + 'AK_MSG_bootstrap.cmd.bad&echo NO>NO\tx\n',
            original + 'no_separator\n',
            original + 'AK_LANGUAGE_BINDING_VERSION\t1\n',
            original + row,
            original.replace('AK_LANGUAGE_BINDING_VERSION\t1\n', '', 1),
            original.replace('AK_LANGUAGE_BINDING_VERSION\t1\n', 'AK_LANGUAGE_BINDING_VERSION\t2\n', 1),
            original.replace('AK_CHOICE_CONFIRM_KEYS\tYNS\n', 'AK_CHOICE_CONFIRM_KEYS\tYN /T 0 /D Y\n', 1),
            *(original.replace(line + '\n', '', 1) for line in original.splitlines() if line.startswith('AK_CHOICE_')),
            *(original.replace(row, key + value + '\n', 1) for value in (
                '%COMSPEC% & echo NO>NO', '!COMSPEC!', '" & echo NO>NO', '', 'one\ttwo', '{7}', '~z')),
        )
        body = '''for /f "tokens=2 delims=:" %%C in ('chcp') do for /f "tokens=*" %%D in ("%%C") do set "AK_BEFORE=%%D"
call "%AK_TEST_LOADER%" init
set "AK_RESULT=%errorlevel%"
for /f "tokens=2 delims=:" %%C in ('chcp') do for /f "tokens=*" %%D in ("%%C") do set "AK_AFTER=%%D"
if not "%AK_BEFORE%"=="%AK_AFTER%" exit /b 80
exit /b %AK_RESULT%
'''
        for index, data in enumerate(cases):
            with self.subTest(case=index):
                loader = self.copied_pack(data)
                result = self.run_fixture(body, loader=loader)
                self.assertEqual(result.returncode, 78, result.stderr.decode(errors='replace'))
                self.assertIn(b'AK_LANGUAGE_BUNDLE', result.stdout)
                self.assertFalse((self.directory / 'NO').exists())

    def test_prompt_preserves_accents_and_trailing_space(self):
        body = '''call "%AK_TEST_LOADER%" init
if errorlevel 1 exit /b 78
call "%AK_TEST_LOADER%" prompt bootstrap.cmd.custom_prompt
set "AK_RESULT=%errorlevel%"
call "%AK_TEST_LOADER%" restore
exit /b %AK_RESULT%
'''
        result = self.run_fixture(body)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        data = (ROOT / 'setup/languages/spanish/spanish_cmd_help.tsv').read_text(encoding='utf-8')
        value = dict(line.split('\t') for line in data.splitlines()[1:])['AK_MSG_bootstrap.cmd.custom_prompt']
        escapes = dict(zip('~qpecalgvorbd', '~"%!^&<>|(){}'))
        expected = re.sub(r'~(.)', lambda match: escapes[match[1]], value)
        self.assertTrue(expected.endswith(' '))
        self.assertEqual(result.stdout.decode('utf-8'), expected)

    def test_setdevroot_mutation_gates_and_exit_export_remain_declared(self):
        source = (ROOT / 'setup/SetDevRoot.cmd').read_text(encoding='utf-8')
        self.assertIn('setx DEVROOT "%TARGET%" >nul', source)
        self.assertIn('endlocal & set "DEVROOT=%FINAL_DEVROOT%" & exit /b %FINAL_RC%', source)
        self.assertIn('call "%AK_LANGUAGE_LOADER%" restore', source)
        self.assertIn('/idioma', source)
        self.assertIn('/asumirsi', source)
        protected_call = 'powershell.exe -NoProfile -NonInteractive -Command "$c=$env:AK_CHILD.TrimEnd(\'\\\');$p=$env:AK_PARENT.TrimEnd(\'\\\');if($c.Equals($p,[StringComparison]::OrdinalIgnoreCase) -or $c.StartsWith($p+\'\\\',[StringComparison]::OrdinalIgnoreCase)){exit 0};exit 1"'
        calls = [line for line in source.splitlines()
                 if not line.lstrip().lower().startswith('rem ')
                 and any(name in line.lower() for name in ('powershell', 'pwsh'))]
        self.assertEqual(calls, [protected_call])
        loader = (ROOT / 'setup/installer-language.cmd').read_text(encoding='utf-8')
        self.assertNotIn('powershell', loader.lower())
        self.assertNotIn('pwsh', loader.lower())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'subprocess',
    'subjects': ['setup.installer-language.cmd', 'setup.SetDevRoot.cmd', 'setup.Install-Agent-Kaizen.cmd'],
}
