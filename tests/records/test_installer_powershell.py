"""PowerShell 5.1 pure language and parameter fixtures; policy restrictions are respected."""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[2]


class InstallerPowerShellChecks(TestCase):
    def setUp(self):
        if os.name != 'nt':
            self.skipTest('Windows PowerShell fixture not run on this platform.')
        self.host = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        if not self.host.is_file():
            self.skipTest('Windows PowerShell is unavailable; fixture not run.')
        temporary = tempfile.TemporaryDirectory(dir=os.environ['KAIZEN_TEST_FIXTURE_ROOT'], prefix='installer-ps-')
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def run_fixture(self, source, *arguments, environment=None):
        fixture = self.directory / 'fixture.ps1'
        fixture.write_text(source, encoding='utf-8-sig', newline='\n')
        env = dict(os.environ, AK_LANGUAGE_PACK='english', AK_LOADER=str(ROOT / 'setup/installer-language.ps1'), AK_REPOSITORY=str(ROOT))
        env.update(environment or {})
        result = subprocess.run([str(self.host), '-NoProfile', '-NonInteractive', '-File', str(fixture), *arguments],
                                cwd=self.directory, env=env, capture_output=True, timeout=30)
        output = result.stdout.decode('utf-8', errors='replace')
        errors = result.stderr.decode('utf-8', errors='replace')
        if result.returncode and (
                'PSSecurityException' in errors
                or 'UnauthorizedAccess' in errors and 'ExecutionPolicy' in errors
                or ('running scripts is disabled on this system.' in errors
                    and re.search(r'(?m)^\s*\+\s*CategoryInfo\s*:\s*SecurityError:', errors)
                    and re.search(r'(?m)^\s*\+\s*FullyQualifiedErrorId\s*:\s*UnauthorizedAccess\s*$', errors))):
            self.skipTest('Host execution policy refused the fixture; no bypass attempted.')
        self.assertEqual(result.returncode, 0, errors)
        return output, errors

    def language(self, body, **kwargs):
        return self.run_fixture("$ErrorActionPreference = 'Stop'\n[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false)\n"
                                '. $env:AK_LOADER\n' + body, **kwargs)

    def test_all_powershell_files_parse_without_executing_installer_bodies(self):
        output, _ = self.language('''$files = @(Get-ChildItem -LiteralPath (Join-Path $env:AK_REPOSITORY 'setup') -Filter '*.ps1')
$files += @(Get-ChildItem -LiteralPath (Join-Path $env:AK_REPOSITORY 'setup/install-agent-kaizen-windows') -Filter '*.ps1')
$files += @(Get-ChildItem -LiteralPath (Join-Path $env:AK_REPOSITORY 'setup/installer-common-windows') -Filter '*.ps1')
foreach ($file in $files) {
    $tokens = $null; $errors = $null
    [void][Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$errors)
    if ($errors.Count) { throw ($errors | Out-String) }
}
'PARSED'
''')
        self.assertEqual(output.strip(), 'PARSED')

    def test_selected_capture_once_retained_error_and_unknown_exception(self):
        opaque = 'D:/modelos/{0}%! á & "quoted" $(throw "NO")'
        output, _ = self.language('''Initialize-AkLanguage spanish
$script:captureCalls = 0
function Next-Capture { $script:captureCalls++; return $env:AK_OPAQUE }
$recipe = New-AkLanguageText -Key 'common.step.counter' -Values @((Next-Capture); '2')
$errorValue = New-AkLanguageError -Key 'common.step.counter' -Values @($env:AK_OPAQUE; '2')
$unknown = New-Object Exception($env:AK_OPAQUE)
[ordered]@{calls=$script:captureCalls; canonical=(Get-AkCanonicalText $recipe); display=(Get-AkDisplayText $recipe);
 errorCanonical=$errorValue.Message; errorDisplay=(Get-AkErrorText $errorValue); unknown=(Get-AkErrorText $unknown);
 mismatch=(Get-AkRetainedText $recipe 'different')} | ConvertTo-Json -Compress
''', environment={'AK_OPAQUE': opaque})
        value = json.loads(output)
        self.assertEqual(value, {'calls': 1, 'canonical': 'Step ' + opaque + '/2', 'display': 'Paso ' + opaque + '/2',
                                 'errorCanonical': 'Step ' + opaque + '/2', 'errorDisplay': 'Paso ' + opaque + '/2',
                                 'unknown': opaque, 'mismatch': 'different'})

    def test_parameter_aliases_preserve_canonical_names_and_opaque_values(self):
        source = (ROOT / 'setup/install-agent-kaizen.ps1').read_text(encoding='utf-8-sig')
        parameters = source[:source.index('\n)', source.index('param(')) + 2]
        body = '''
[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false)
. $env:AK_LOADER
Initialize-AkLanguage $LanguagePack
[ordered]@{DevRoot=$DevRoot; Ref=$Ref; GitMode=(Resolve-AkLanguageChoice mode $GitMode);
 GhMode=(Resolve-AkLanguageChoice mode $GhMode); ExtensionMode=(Resolve-AkLanguageChoice extension $ExtensionMode);
 NoPrompt=[bool]$NoPrompt; AssumeYes=[bool]$AssumeYes; keys=@($PSBoundParameters.Keys | Sort-Object)} | ConvertTo-Json -Compress
'''
        opaque = r'X:\dev\{quoted} & %!'
        output, _ = self.run_fixture(parameters + body, '-Idioma', 'spanish', '-RaizDesarrollo', opaque,
                                     '-Referencia', 'literal -Idioma', '-ModoGit', 'administrado', '-ModoGh', 'omitir',
                                     '-ModoExtension', 'copia', '-SinSolicitudes')
        value = json.loads(output)
        self.assertEqual(value['DevRoot'], opaque)
        self.assertEqual((value['GitMode'], value['GhMode'], value['ExtensionMode']), ('managed', 'skip', 'copy'))
        self.assertEqual(value['Ref'], 'literal -Idioma')
        self.assertTrue(value['NoPrompt'])
        self.assertFalse(value['AssumeYes'])
        self.assertIn('LanguagePack', value['keys'])
        self.assertNotIn('Idioma', value['keys'])

    def test_language_selection_default_and_affirmative_aliases(self):
        output, _ = self.language('''Initialize-AkLanguage
$default = $script:AkLanguagePack
Initialize-AkLanguage english
$explicit = $script:AkLanguagePack
Initialize-AkLanguage spanish
[ordered]@{default=$default; explicit=$explicit; yes=@((Test-AkYesAnswer 'Y'); (Test-AkYesAnswer 'yes');
 (Test-AkYesAnswer 'sí'); (Test-AkYesAnswer 'S'); (Test-AkYesAnswer ''); (Test-AkYesAnswer 'no'); (Test-AkYesAnswer 'something'))} | ConvertTo-Json -Compress
''', environment={'AK_LANGUAGE_PACK': 'spanish'})
        self.assertEqual(json.loads(output), {'default': 'spanish', 'explicit': 'english', 'yes': [True, True, True, True, False, False, False]})

    def test_invalid_name_encoding_escape_and_capture_fail_before_effects(self):
        shutil.copytree(ROOT / 'setup/languages', self.directory / 'languages')
        topic = self.directory / 'languages/spanish/spanish_help.tsv'
        original = topic.read_bytes()
        body = '''$script:AkLanguageRoot = $env:AK_PACK_ROOT
try { Initialize-AkLanguage $env:AK_PACK_NAME; throw 'EXPECTED_REFUSAL' }
catch { $_.Exception.Message }
'''
        env = {'AK_PACK_ROOT': str(self.directory / 'languages'), 'AK_PACK_NAME': '../spanish'}
        output, _ = self.language(body, environment=env)
        self.assertIn('AK_LANGUAGE_NAME', output)
        env['AK_PACK_NAME'] = 'spanish'
        for data, code in ((original.split(b'\n', 1)[1], 'AK_LANGUAGE_METADATA'),
                           (original.replace(b'"spanish"', b'"english"', 1), 'AK_LANGUAGE_METADATA'),
                           (original + b'\xff', 'UTF'),
                           (original.replace(b'common.step.counter\t', b'common.step.counter\t{9}', 1), 'AK_LANGUAGE_CAPTURES'),
                           (original.replace(b'common.step.counter\t', b'common.step.counter\t\\x', 1), 'AK_LANGUAGE_ESCAPE')):
            with self.subTest(code=code):
                topic.write_bytes(data)
                output, _ = self.language(body, environment=env)
                self.assertNotIn('EXPECTED_REFUSAL', output)
                if code != 'UTF':
                    self.assertIn(code, output)

    def test_generated_warning_is_quoted_data_and_progress_keeps_format_fields(self):
        source = (ROOT / 'setup/install-agent-kaizen.ps1').read_text(encoding='utf-8-sig')
        start = source.index('$workspaceWarningText =')
        end = source.index('\n$WorkspaceJson =', start)
        output, _ = self.language('Initialize-AkLanguage spanish\n' + source[start:end] + '\n$WorkspaceTerminalCommandTail\n')
        self.assertIn("Write-Warning 'No se encontró", output)
        self.assertIn('if (Test-Path $pythonActivate) { & $pythonActivate }', output)
        self.assertTrue(output.rstrip().endswith('Set-Location $projectRoot'))
        progress, _ = self.language('Initialize-AkLanguage spanish\nGet-AkWord windows.processes.progress\n')
        self.assertIn('paso {1}/{2}', progress)
        self.assertIn('{3:hh\\:mm\\:ss}', progress)
        self.assertIn('{4,-78}', progress)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'subprocess',
    'subjects': ['setup.installer-language.ps1', 'setup.install-agent-kaizen.ps1', 'setup.install-agent-kaizen-windows'],
}
