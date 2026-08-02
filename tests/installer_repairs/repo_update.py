"""Static test mixins for installer_windows_repairs."""

from __future__ import annotations

from tests.installer_repairs.support import (
    Path,
    json,
    sys,
)
class InstallerRepairBehaviorTestPart5:

    def test_existing_repository_fetches_only_when_update_is_explicit(self) -> None:
        repo = self.root / "existing repo"
        (repo / ".git").mkdir(parents=True)
        body = r'''
$script:RepoPath = $env:AK_TEST_REPO
$script:Git = 'stub-git.exe'
$RepoSource = $null
$RepoUrl = 'https://example.invalid/agent-kaizen.git'
$Ref = $null
$NoNetwork = $false
$script:Calls = New-Object System.Collections.Generic.List[object]
$script:Skipped = New-Object System.Collections.Generic.List[string]
function Invoke-Native {
    param(
        [Parameter(Mandatory)][string] $FilePath,
        [string[]] $ArgumentList = @(),
        [string] $WorkingDirectory,
        [string] $Note,
        [switch] $Network
    )
    [void]$script:Calls.Add([ordered]@{ arguments = @($ArgumentList); network = [bool]$Network })
    return 'stub-command.log'
}
function Set-AkStepSkipped { param([string] $Reason); [void]$script:Skipped.Add($Reason) }

$UpdateExisting = $false
Step-Repo
$defaultCalls = @($script:Calls | ForEach-Object { @($_.arguments) -join ' ' })
$defaultSkipped = @($script:Skipped)
$script:Calls.Clear()
$script:Skipped.Clear()
$UpdateExisting = $true
Step-Repo
$updateCalls = @($script:Calls | ForEach-Object { @($_.arguments) -join ' ' })
[ordered]@{
    defaultCalls = @($defaultCalls)
    defaultSkipped = @($defaultSkipped)
    updateCalls = @($updateCalls)
} | ConvertTo-Json -Depth 6 -Compress | Write-Output
exit 0
'''
        result = self._run_harness(body, env={"AK_TEST_REPO": str(repo)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        json_line = next((line for line in result.stdout.splitlines() if line.startswith("{")), "")
        self.assertTrue(json_line, result.stdout + result.stderr)
        calls = json.loads(json_line)
        default_commands = calls["defaultCalls"]
        if isinstance(default_commands, str):
            default_commands = [default_commands]
        self.assertEqual(len(default_commands), 1, calls)
        self.assertIn("rev-parse --is-inside-work-tree", default_commands[0])
        self.assertFalse(any("fetch" in command or "pull" in command for command in default_commands), calls)
        self.assertTrue(calls["defaultSkipped"], calls)
        update_commands = calls["updateCalls"]
        self.assertTrue(any(" fetch " in f" {command} " for command in update_commands), calls)
        self.assertTrue(any(" pull " in f" {command} " for command in update_commands), calls)

        planned, plan = self._run_plan(["-UpdateExisting"])
        self.assertEqual(planned.returncode, 0, planned.stdout + planned.stderr)
        self.assertTrue(plan["selection"]["updateExisting"])

    def test_repository_source_classifies_unc_and_file_uri_authority_as_network(self) -> None:
        body = r'''
$cases = @(
    [pscustomobject]@{ source = '\\server\share\repo'; network = $true },
    [pscustomobject]@{ source = '//server/share/repo'; network = $true },
    [pscustomobject]@{ source = 'file://server/share/repo'; network = $true },
    [pscustomobject]@{ source = 'D:\dev\local-repo'; network = $false },
    [pscustomobject]@{ source = 'file:///D:/dev/local-repo'; network = $false }
)
foreach ($case in $cases) {
    $actual = Test-NetworkRepoSource -Source $case.source
    if ([bool]$actual -ne [bool]$case.network) {
        Write-Output ('__AK_REPO_SOURCE_CLASSIFICATION__:' + $case.source + ':' + $actual)
        exit 106
    }
}
Write-Output '__AK_REPO_SOURCE_CLASSIFICATION_OK__'
exit 0
'''
        result = self._run_harness(body)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_REPO_SOURCE_CLASSIFICATION_OK__", result.stdout)

    def test_explicit_remote_update_fails_when_network_is_blocked(self) -> None:
        repo = self.root / "blocked update repo"
        (repo / ".git").mkdir(parents=True)
        body = r'''
$script:RepoPath = $env:AK_TEST_REPO
$script:Git = 'stub-git.exe'
$RepoSource = $env:AK_TEST_UPDATE_SOURCE
$RepoUrl = 'https://unused.invalid/agent-kaizen.git'
$Ref = $null
$UpdateExisting = $true
$NoNetwork = $true
$script:Calls = New-Object System.Collections.ArrayList
$script:Skipped = New-Object System.Collections.ArrayList
function Invoke-Native {
    param(
        [Parameter(Mandatory)][string] $FilePath,
        [string[]] $ArgumentList = @(),
        [string] $WorkingDirectory,
        [string] $Note,
        [switch] $Network
    )
    [void]$script:Calls.Add(@($ArgumentList) -join ' ')
    return 'stub-command.log'
}
function Set-AkStepSkipped { param([string] $Reason); [void]$script:Skipped.Add($Reason) }
$blocked = $false
try { Step-Repo } catch {
    if ($_.Exception.Message -match 'NoNetwork|network') { $blocked = $true }
}
if (-not $blocked) { Write-Output '__AK_BLOCKED_UPDATE_DID_NOT_FAIL__'; exit 103 }
if ($script:Skipped.Count -ne 0) { Write-Output ('__AK_BLOCKED_UPDATE_SKIPPED__:' + ($script:Skipped -join ',')); exit 104 }
if (@($script:Calls | Where-Object { $_ -match '\b(fetch|pull)\b' }).Count -ne 0) { Write-Output '__AK_BLOCKED_UPDATE_CALLED_NETWORK__'; exit 105 }
Write-Output '__AK_BLOCKED_UPDATE_FAILED__'
exit 0
'''
        for source in ("https://example.invalid/agent-kaizen.git", r"\\server\share\agent-kaizen"):
            with self.subTest(source=source):
                result = self._run_harness(
                    body,
                    env={"AK_TEST_REPO": str(repo), "AK_TEST_UPDATE_SOURCE": source},
                    extra_args=["-NoNetwork"],
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("__AK_BLOCKED_UPDATE_FAILED__", result.stdout)

    def test_git_and_gh_steps_honor_the_selected_provider_paths(self) -> None:
        managed_git = self.root / "devroot" / "Git" / "cmd" / "git.exe"
        managed_gh = self.root / "devroot" / "GitHubCLI" / "bin" / "gh.exe"
        external_git = self.root / "external" / "git.exe"
        external_gh = self.root / "external" / "gh.exe"
        for executable in (managed_git, managed_gh, external_git, external_gh):
            executable.parent.mkdir(parents=True, exist_ok=True)
            executable.write_bytes(b"test executable selected through stubbed Invoke-Native")
        body = r'''
$script:DevRoot = $env:AK_TEST_DEVROOT
$script:GitRoot = Join-Path $script:DevRoot 'Git'
$script:GhRoot = Join-Path $script:DevRoot 'GitHubCLI'
$script:WorkRoot = Join-Path $script:DevRoot 'agent-kaizen-setup'
$script:LogRoot = Join-Path $script:WorkRoot 'logs'
$script:Winget = $null
$script:Calls = New-Object System.Collections.Generic.List[object]
$script:Skipped = New-Object System.Collections.Generic.List[string]
$NoNetwork = $true
function Invoke-Native {
    param(
        [Parameter(Mandatory)][string] $FilePath,
        [string[]] $ArgumentList = @(),
        [string] $WorkingDirectory,
        [string] $Note,
        [switch] $Network
    )
    [void]$script:Calls.Add([ordered]@{ filePath = $FilePath; arguments = @($ArgumentList); note = $Note })
    return 'stub-command.log'
}
function Set-AkStepSkipped { param([string] $Reason); [void]$script:Skipped.Add($Reason) }
function Test-AkManagedGitReady { param([string] $Path); return $true }
function Test-AkManagedGhReady { param([string] $Path); return $true }
function Get-AkExecutableVersionText {
    param([string] $Path, [string[]] $ArgumentList = @('--version'))
    if ([IO.Path]::GetFileName($Path) -ieq 'git.exe') { return 'git version 2.55.0.windows.2' }
    if ([IO.Path]::GetFileName($Path) -ieq 'gh.exe') { return 'gh version 2.96.0' }
    return $null
}

$script:GitMode = 'managed'
$script:GitPath = $null
$GitPath = $null
Ensure-Git
$script:GitMode = 'external'
$script:GitPath = $env:AK_TEST_EXTERNAL_GIT
Ensure-Git

$script:GhMode = 'managed'
$script:GhPath = $null
$GhPath = $null
Ensure-Gh
$script:GhMode = 'external'
$script:GhPath = $env:AK_TEST_EXTERNAL_GH
Ensure-Gh
$callsBeforeSkip = $script:Calls.Count
$script:GhMode = 'skip'
Ensure-Gh
if ($script:Calls.Count -ne $callsBeforeSkip) { Write-Output '__AK_GH_SKIP_INVOKED__'; exit 91 }
if ($script:Skipped.Count -ne 1) { Write-Output ('__AK_GH_SKIP_COUNT__:' + $script:Skipped.Count); exit 92 }
$script:Calls | ConvertTo-Json -Depth 6 -Compress | Write-Output
exit 0
'''
        result = self._run_harness(
            body,
            env={
                "AK_TEST_DEVROOT": str(self.root / "devroot"),
                "AK_TEST_EXTERNAL_GIT": str(external_git),
                "AK_TEST_EXTERNAL_GH": str(external_gh),
            },
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        json_line = next((line for line in result.stdout.splitlines() if line.startswith("[")), "")
        self.assertTrue(json_line, result.stdout + result.stderr)
        calls = json.loads(json_line)
        selected_paths = [Path(call["filePath"]) for call in calls]
        self.assertEqual(selected_paths, [managed_git, external_git, managed_gh, external_gh])

    def test_external_git_and_gh_paths_must_report_matching_identity(self) -> None:
        external_git = self.root / "identity" / "git.exe"
        external_gh = self.root / "identity" / "gh.exe"
        external_git.parent.mkdir(parents=True)
        external_git.write_bytes(b"identity fixture")
        external_gh.write_bytes(b"identity fixture")
        body = r'''
$script:GitMode = 'external'
$script:GitPath = $env:AK_TEST_EXTERNAL_GIT
$script:GhMode = 'external'
$script:GhPath = $env:AK_TEST_EXTERNAL_GH
$script:Calls = New-Object System.Collections.Generic.List[object]
function Invoke-Native {
    param(
        [Parameter(Mandatory)][string] $FilePath,
        [string[]] $ArgumentList = @(),
        [string] $WorkingDirectory,
        [string] $Note,
        [switch] $Network
    )
    [void]$script:Calls.Add([ordered]@{ filePath = $FilePath; arguments = @($ArgumentList) })
    return 'stub-command.log'
}
function Get-AkExecutableVersionText {
    param([string] $Path, [string[]] $ArgumentList = @('--version'))
    if ($Path -eq $env:AK_TEST_EXTERNAL_GIT) { return 'gh version 2.96.0' }
    if ($Path -eq $env:AK_TEST_EXTERNAL_GH) { return 'git version 2.55.0.windows.2' }
    return $null
}
$gitRejected = $false
try { Ensure-Git } catch {
    if ($_.Exception.Message -match 'does not identify itself as Git') { $gitRejected = $true }
}
$ghRejected = $false
try { Ensure-Gh } catch {
    if ($_.Exception.Message -match 'does not identify itself as GitHub CLI') { $ghRejected = $true }
}
if (-not $gitRejected) { Write-Output '__AK_EXTERNAL_GIT_IDENTITY_ACCEPTED__'; exit 101 }
if (-not $ghRejected) { Write-Output '__AK_EXTERNAL_GH_IDENTITY_ACCEPTED__'; exit 102 }
Write-Output '__AK_EXTERNAL_IDENTITIES_REJECTED__'
exit 0
'''
        result = self._run_harness(
            body,
            env={"AK_TEST_EXTERNAL_GIT": str(external_git), "AK_TEST_EXTERNAL_GH": str(external_gh)},
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_EXTERNAL_IDENTITIES_REJECTED__", result.stdout)

    def test_wrong_version_managed_executables_are_rejected_without_network(self) -> None:
        devroot = self.root / "wrong-version-devroot"
        managed_git = devroot / "Git" / "cmd" / "git.exe"
        managed_gh = devroot / "GitHubCLI" / "bin" / "gh.exe"
        managed_git.parent.mkdir(parents=True)
        managed_gh.parent.mkdir(parents=True)
        managed_git.write_bytes(b"invalid warm Git fixture")
        managed_gh.write_bytes(b"invalid warm gh fixture")
        body = r'''
$script:DevRoot = $env:AK_TEST_DEVROOT
$script:GitRoot = Join-Path $script:DevRoot 'Git'
$script:GhRoot = Join-Path $script:DevRoot 'GitHubCLI'
$script:WorkRoot = Join-Path $script:DevRoot 'agent-kaizen-setup'
$script:LogRoot = Join-Path $script:WorkRoot 'logs'
$script:GitMode = 'managed'
$script:GhMode = 'managed'
$script:GitPath = $null
$script:GhPath = $null
$script:CommandCounter = 0
$script:CurrentStep = 1
$script:Steps = @([pscustomobject]@{ Id = 'managed-tools'; Name = 'managed tools' })
$script:BannerEnabled = $false

# Python is a valid process that exits 0 for --version, but its version banner must not satisfy
# either managed provider's pinned-version acceptance check.
if (Test-AkManagedGitReady -Path $env:AK_TEST_PYTHON) { Write-Output '__AK_WRONG_GIT_ACCEPTED__'; exit 97 }
if (Test-AkManagedGhReady -Path $env:AK_TEST_PYTHON) { Write-Output '__AK_WRONG_GH_ACCEPTED__'; exit 98 }
$gitRejected = $false
try { Ensure-Git } catch { $gitRejected = $true }
$ghRejected = $false
try { Ensure-Gh } catch { $ghRejected = $true }
if (-not $gitRejected) { Write-Output '__AK_WRONG_GIT_WARM_ACCEPTED__'; exit 99 }
if (-not $ghRejected) { Write-Output '__AK_WRONG_GH_WARM_ACCEPTED__'; exit 100 }
Write-Output '__AK_WRONG_MANAGED_VERSIONS_REJECTED__'
exit 0
'''
        result = self._run_harness(
            body,
            env={"AK_TEST_DEVROOT": str(devroot), "AK_TEST_PYTHON": sys.executable},
            extra_args=["-NoNetwork", "-NoUserEnvWrites"],
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_WRONG_MANAGED_VERSIONS_REJECTED__", result.stdout)

    def test_interactive_external_git_choice_survives_provider_selection(self) -> None:
        external_git = self.root / "interactive" / "git.exe"
        external_git.parent.mkdir(parents=True)
        external_git.write_bytes(b"candidate fixture")
        body = r'''
$script:GitRoot = Join-Path $env:AK_TEST_DEVROOT 'Git'
$script:GhRoot = Join-Path $env:AK_TEST_DEVROOT 'GitHubCLI'
$script:GitModeExplicit = $false
$script:GhModeExplicit = $false
$script:GitMode = 'managed'
$script:GhMode = 'managed'
$script:GitPath = $null
$script:GhPath = $null
$GitPath = $null
$GhPath = $null
$script:Answers = @('2', '2')
$script:AnswerIndex = 0
function Test-AkCanPrompt { return $true }
function Get-AkExternalGitCandidates {
    return @([pscustomobject]@{ Path = $env:AK_TEST_EXTERNAL_GIT; Provenance = 'test external Git' })
}
function Get-AkExternalGhCandidates { return @() }
function Read-Host {
    param([string] $Prompt)
    $answer = $script:Answers[$script:AnswerIndex]
    $script:AnswerIndex += 1
    return $answer
}
try { Select-AkGitAndGhSources } catch { Write-Output ('__AK_SELECTION_ERROR__:' + $_.Exception.Message); exit 93 }
if ($script:GitMode -ne 'external' -or $script:GitPath -ne $env:AK_TEST_EXTERNAL_GIT) {
    Write-Output ('__AK_GIT_SELECTION__:' + $script:GitMode + ':' + $script:GitPath)
    exit 94
}
if ($script:GhMode -ne 'skip') { Write-Output ('__AK_GH_SELECTION__:' + $script:GhMode); exit 96 }
Write-Output '__AK_INTERACTIVE_SELECTION_OK__'
exit 0
'''
        result = self._run_harness(
            body,
            env={"AK_TEST_DEVROOT": str(self.root / "interactive-devroot"), "AK_TEST_EXTERNAL_GIT": str(external_git)},
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_INTERACTIVE_SELECTION_OK__", result.stdout)

    def test_noninteractive_managed_defaults_do_not_scan_external_tool_sources(self) -> None:
        body = r'''
$script:GitModeExplicit = $false
$script:GhModeExplicit = $false
$script:GitMode = 'managed'
$script:GhMode = 'managed'
$script:GitPath = $null
$script:GhPath = $null
function Test-AkCanPrompt { return $false }
function Get-AkExternalGitCandidates { throw '__AK_GIT_SCAN__' }
function Get-AkExternalGhCandidates { throw '__AK_GH_SCAN__' }
try { Select-AkGitAndGhSources } catch { Write-Output ('__AK_SELECTION_ERROR__:' + $_.Exception.Message); exit 97 }
if ($script:GitProvenance -ne 'Agent Kaizen-managed PortableGit') { exit 98 }
if ($script:GhProvenance -ne 'Agent Kaizen-managed GitHub CLI') { exit 99 }
Write-Output '__AK_MANAGED_SELECTION_NO_SCAN__'
exit 0
'''
        result = self._run_harness(body)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_MANAGED_SELECTION_NO_SCAN__", result.stdout)

    def test_process_path_keeps_managed_git_and_gh_ahead_of_external_tools(self) -> None:
        devroot = self.root / "path-devroot"
        managed_git_dir = devroot / "Git" / "cmd"
        managed_gh_dir = devroot / "GitHubCLI" / "bin"
        process_only_dir = self.root / "process-only" / "bin"
        managed_git_dir.mkdir(parents=True)
        managed_gh_dir.mkdir(parents=True)
        process_only_dir.mkdir(parents=True)
        body = r'''
$script:DevRoot = $env:AK_TEST_DEVROOT
$script:GitRoot = Join-Path $script:DevRoot 'Git'
$script:GhRoot = Join-Path $script:DevRoot 'GitHubCLI'
$script:GitMode = 'managed'
$script:GhMode = 'managed'
$expectedGit = Join-Path $script:GitRoot 'cmd'
$expectedGh = Join-Path $script:GhRoot 'bin'
$processOnly = $env:AK_TEST_PROCESS_ONLY
$env:Path = $processOnly + ';' + $expectedGit + ';' + $expectedGh + ';' + $env:Path
Update-ProcessPath
$parts = @($env:Path -split ';' | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
if ($parts.Count -lt 2 -or $parts[0] -ne $expectedGit -or $parts[1] -ne $expectedGh) {
    Write-Output ('__AK_PATH_ORDER__:' + ($parts -join ';'))
    exit 95
}
if ($parts -notcontains $processOnly) {
    Write-Output ('__AK_PROCESS_PATH_ENTRY_LOST__:' + ($parts -join ';'))
    exit 96
}
Write-Output '__AK_MANAGED_PATH_FIRST__'
exit 0
'''
        result = self._run_harness(
            body,
            env={"AK_TEST_DEVROOT": str(devroot), "AK_TEST_PROCESS_ONLY": str(process_only_dir)},
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_MANAGED_PATH_FIRST__", result.stdout)

    def test_external_modes_require_explicit_paths_without_prompting(self) -> None:
        for args, expected in ((["-GitMode", "external"], "GitPath"), (["-GhMode", "external"], "GhPath")):
            with self.subTest(expected=expected):
                result, plan = self._run_plan(args)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse(plan)
                self.assertIn(expected, result.stdout + result.stderr)
