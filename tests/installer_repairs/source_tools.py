"""Static test mixins for installer_windows_repairs."""

from __future__ import annotations

from tests.installer_repairs.support import (
    Path,
    _is_under,
    hashlib,
    json,
    os,
    re,
    sys,
)
class InstallerRepairBehaviorTestPart4:

    def test_installed_rust_and_build_tools_allow_source_build_when_flags_are_clear(self) -> None:
        repo = self.root / "installed toolchain repo"
        wheel_cache = self.root / "empty wheel cache"
        repo.mkdir()
        wheel_cache.mkdir()
        (repo / "requirements-kaizen.txt").write_text("pyturso==0.6.1\n", encoding="utf-8")
        body = r'''
$script:RepoPath = $env:AK_TEST_REPO
$script:VenvPython = $env:AK_TEST_PYTHON
$script:WheelCache = $env:AK_TEST_WHEELS
$script:ToolRust = $false
$script:ToolBuildTools = $false
$script:SmartAppControl = 'Off'
$script:VsInstallPath = $env:AK_TEST_VS
$script:RustRoot = $env:AK_TEST_RUST
$script:Calls = New-Object System.Collections.ArrayList
$script:ReadyCalls = 0
function Test-AkPythonDependenciesReady { $script:ReadyCalls += 1; return ($script:ReadyCalls -gt 1) }
function Test-AkTursoImportReady { return $false }
function Resolve-RustCargo { return (Join-Path $env:AK_TEST_RUST '.cargo\bin\cargo.exe') }
function Get-AkVsDevShell { return (Join-Path $env:AK_TEST_VS 'Common7\Tools\Launch-VsDevShell.ps1') }
function Enter-AkVsDevEnv { return $true }
function Add-AkPathEntry { param([string] $Dir, [switch] $Prepend) }
function Invoke-Native {
    param(
        [Parameter(Mandatory)][string] $FilePath,
        [string[]] $ArgumentList = @(),
        [string] $WorkingDirectory,
        [string] $Note,
        [switch] $Network
    )
    [void]$script:Calls.Add([ordered]@{ arguments = @($ArgumentList); note = $Note })
    return 'stub-command.log'
}
try { Step-Dependencies } catch { Write-Output ('__AK_INSTALLED_TOOLCHAIN_REJECTED__:' + $_.Exception.Message); exit 56 }
$install = @($script:Calls | Where-Object { @($_.arguments) -contains '-r' })
if ($install.Count -ne 1) { Write-Output ('__AK_REQUIREMENTS_INSTALL_COUNT__:' + $install.Count); exit 57 }
Write-Output '__AK_INSTALLED_TOOLCHAIN_ACCEPTED__'
exit 0
'''
        result = self._run_harness(
            body,
            env={
                "AK_TEST_REPO": str(repo),
                "AK_TEST_WHEELS": str(wheel_cache),
                "AK_TEST_PYTHON": sys.executable,
                "AK_TEST_RUST": str(self.root / "installed rust"),
                "AK_TEST_VS": str(self.root / "installed vs"),
            },
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_INSTALLED_TOOLCHAIN_ACCEPTED__", result.stdout)

    def test_pinned_dotnet_bootstrap_accepts_expected_shape_and_rejects_bad_content(self) -> None:
        header = (
            "#\n"
            "# Copyright (c) .NET Foundation and contributors. All rights reserved.\n"
            "[cmdletbinding()]\n"
            "param([string] $Channel = 'LTS')\n"
            "Write-Output $Channel\n"
        )
        good_text = header + ("# official-shape-padding\n" * 1100)
        good = self.root / "dotnet-good.ps1"
        truncated = self.root / "dotnet-truncated.ps1"
        tampered = self.root / "dotnet-tampered.ps1"
        good.write_text(good_text, encoding="utf-8")
        truncated.write_text(header[:80], encoding="utf-8")
        tampered.write_text(good_text.replace("Write-Output", "Write-Warning", 1), encoding="utf-8")

        def sha(path: Path) -> str:
            return hashlib.sha256(path.read_bytes()).hexdigest()

        body = r'''
$hashValidator = Get-Command Assert-AkFileSha256 -ErrorAction SilentlyContinue
$shapeValidator = Get-Command Assert-AkPowerShellBootstrap -ErrorAction SilentlyContinue
if (-not $hashValidator -or -not $shapeValidator) { Write-Output '__AK_NO_VALIDATOR__'; exit 61 }
try {
    & $hashValidator -Path $env:AK_TEST_DOTNET_GOOD -ExpectedSha256 $env:AK_TEST_DOTNET_GOOD_SHA | Out-Null
    & $shapeValidator -Path $env:AK_TEST_DOTNET_GOOD
} catch {
    Write-Output ('__AK_GOOD_REJECTED__:' + $_.Exception.Message)
    exit 62
}
try {
    & $hashValidator -Path $env:AK_TEST_DOTNET_TRUNCATED -ExpectedSha256 $env:AK_TEST_DOTNET_TRUNCATED_SHA | Out-Null
    & $shapeValidator -Path $env:AK_TEST_DOTNET_TRUNCATED
    Write-Output '__AK_TRUNCATED_ACCEPTED__'
    exit 63
} catch {}
try {
    & $hashValidator -Path $env:AK_TEST_DOTNET_TAMPERED -ExpectedSha256 $env:AK_TEST_DOTNET_GOOD_SHA | Out-Null
    Write-Output '__AK_TAMPER_ACCEPTED__'
    exit 64
} catch {}
Write-Output '__AK_DOTNET_VALIDATION_OK__'
exit 0
'''
        result = self._run_harness(
            body,
            env={
                "AK_TEST_DOTNET_GOOD": str(good),
                "AK_TEST_DOTNET_GOOD_SHA": sha(good),
                "AK_TEST_DOTNET_TRUNCATED": str(truncated),
                "AK_TEST_DOTNET_TRUNCATED_SHA": sha(truncated),
                "AK_TEST_DOTNET_TAMPERED": str(tampered),
            },
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_DOTNET_VALIDATION_OK__", result.stdout)

    def test_failed_forced_download_does_not_replace_canonical_cache_file(self) -> None:
        source = self.root / "source.zip"
        canonical = self.root / "cache" / "package.zip"
        source.write_bytes(b"PK" + (b"new-download" * 32))
        canonical.parent.mkdir(parents=True)
        canonical.write_bytes(b"canonical-cache-must-survive")
        logs = self.root / "download logs"
        body = r'''
$script:LogRoot = $env:AK_TEST_LOG_ROOT
$script:CommandCounter = 0
$script:CurrentStep = 1
$script:Steps = @([pscustomobject]@{ Id = 'download'; Name = 'download' })
$script:BannerEnabled = $false
New-Item -ItemType Directory -Path $script:LogRoot -Force | Out-Null
$before = [Convert]::ToBase64String([IO.File]::ReadAllBytes($env:AK_TEST_CANONICAL))
$rejected = $false
try {
    Invoke-AkDownload -Uri $env:AK_TEST_DOWNLOAD_URI -OutFile $env:AK_TEST_CANONICAL -Label 'atomic-test' -Verify zip -MinimumBytes 2 -ExpectedSha256 ('0' * 64) -Force
} catch {
    $rejected = $true
}
if (-not $rejected) { Write-Output '__AK_BAD_HASH_ACCEPTED__'; exit 65 }
$after = [Convert]::ToBase64String([IO.File]::ReadAllBytes($env:AK_TEST_CANONICAL))
if ($after -ne $before) { Write-Output '__AK_CANONICAL_REPLACED__'; exit 66 }
$partials = @(Get-ChildItem -LiteralPath (Split-Path -Parent $env:AK_TEST_CANONICAL) -Filter 'package.zip.partial-*' -File -ErrorAction SilentlyContinue)
if ($partials.Count -ne 0) { Write-Output ('__AK_PARTIAL_LEFT_BEHIND__:' + $partials.Count); exit 67 }
Write-Output '__AK_ATOMIC_DOWNLOAD_OK__'
exit 0
'''
        result = self._run_harness(
            body,
            env={
                "AK_TEST_LOG_ROOT": str(logs),
                "AK_TEST_DOWNLOAD_URI": source.as_uri(),
                "AK_TEST_CANONICAL": str(canonical),
            },
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_ATOMIC_DOWNLOAD_OK__", result.stdout)
        self.assertEqual(canonical.read_bytes(), b"canonical-cache-must-survive")

    def test_winget_probe_does_not_launch_child_when_external_actions_are_blocked(self) -> None:
        launched = self.root / "winget-launched.txt"
        fixture = self.root / "winget-fixture.cmd"
        fixture.write_text(
            "@echo off\r\n"
            "echo launched>\"%AK_TEST_WINGET_LAUNCHED%\"\r\n"
            "echo v1.99.0\r\n"
            "exit /b 0\r\n",
            encoding="utf-8",
        )
        body = r'''
$ready = Test-WingetNow -Path $env:AK_TEST_WINGET_FIXTURE
if ($ready) { Write-Output '__AK_WINGET_REPORTED_READY__'; exit 68 }
if (Test-Path -LiteralPath $env:AK_TEST_WINGET_LAUNCHED) { Write-Output '__AK_WINGET_CHILD_LAUNCHED__'; exit 69 }
Write-Output '__AK_WINGET_EXTERNAL_BLOCK_OK__'
exit 0
'''
        result = self._run_harness(
            body,
            env={
                "AK_TEST_WINGET_FIXTURE": str(fixture),
                "AK_TEST_WINGET_LAUNCHED": str(launched),
            },
            extra_args=["-NoExternalActions"],
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_WINGET_EXTERNAL_BLOCK_OK__", result.stdout)
        self.assertFalse(launched.exists())

    def test_yes_no_prompt_reprompts_after_invalid_input(self) -> None:
        body = r'''
$script:Answers = @('maybe', 'n')
$script:ReadCount = 0
function Get-AkConsoleInputAvailable { return $true }
function Assert-AkPromptAllowed {}
function Read-Host {
    param([string] $Prompt)
    $value = $script:Answers[$script:ReadCount]
    $script:ReadCount += 1
    return $value
}
$answer = Read-AkYesNo -Prompt 'Install the managed test tool?' -Default $true
if ($answer) { Write-Output '__AK_WRONG_YES__'; exit 71 }
if ($script:ReadCount -ne 2) { Write-Output ('__AK_READ_COUNT__:' + $script:ReadCount); exit 72 }
Write-Output '__AK_REPROMPT_OK__'
exit 0
'''
        # -NoNetwork enters the non-elevating automation surface without setting -NoPrompt;
        # prompt-availability helpers are replaced above so this unit remains deterministic.
        result = self._run_harness(body, no_prompt=False, extra_args=["-NoNetwork"])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_REPROMPT_OK__", result.stdout)

    def test_optional_step_failure_is_recorded_and_later_step_runs(self) -> None:
        body = r'''
$script:OptionalFailures = New-Object System.Collections.Generic.List[object]
$script:LaterStepRan = $false
function Invoke-AkStep {
    param([string] $Id, [string] $Name, [scriptblock] $Body)
    & $Body
}
Invoke-AkOptionalStep -Id 'dotnet' -Name '.NET SDK' -Body { throw '__AK_EXPECTED_OPTIONAL_FAILURE__' }
Invoke-AkOptionalStep -Id 'cmake' -Name 'CMake' -Body { $script:LaterStepRan = $true }
if (-not $script:LaterStepRan) { Write-Output '__AK_DID_NOT_CONTINUE__'; exit 81 }
if ($script:OptionalFailures.Count -ne 1) { Write-Output ('__AK_FAILURE_COUNT__:' + $script:OptionalFailures.Count); exit 82 }
$failureId = [string]$script:OptionalFailures[0].Id
if (-not $failureId) { $failureId = [string]$script:OptionalFailures[0].id }
if ($failureId -ne 'dotnet') { Write-Output ('__AK_FAILURE_ID__:' + $failureId); exit 83 }
Write-Output '__AK_OPTIONAL_CONTINUE_OK__'
exit 0
'''
        result = self._run_harness(body)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_OPTIONAL_CONTINUE_OK__", result.stdout)

    def test_selected_missing_optional_tools_become_partial_in_no_network_mode(self) -> None:
        body = r'''
$script:OptionalFailures = New-Object System.Collections.Generic.List[object]
$script:ToolCMake = $true
$script:ToolNode = $true
$script:ToolVSCode = $true
$script:ClaudeRuntimeSelected = $false
$script:CMakeRoot = Join-Path $env:AK_TEST_EMPTY_ROOT 'cmake'
$script:NodeRoot = Join-Path $env:AK_TEST_EMPTY_ROOT 'node'
$script:VSCodeRoot = Join-Path $env:AK_TEST_EMPTY_ROOT 'vscode'
$NoNetwork = $true
function Invoke-AkStep {
    param([string] $Id, [string] $Name, [scriptblock] $Body)
    & $Body
}
function Get-Command { param([string] $Name, [object] $ErrorAction); return $null }
foreach ($case in @(
    [pscustomobject]@{ Id = 'cmake'; Body = { Ensure-CMake } },
    [pscustomobject]@{ Id = 'node'; Body = { Ensure-Node } },
    [pscustomobject]@{ Id = 'vscode'; Body = { Ensure-VSCode } }
)) {
    Invoke-AkOptionalStep -Id $case.Id -Name $case.Id -Body $case.Body
}
$ids = @($script:OptionalFailures | ForEach-Object { if ($_.Id) { $_.Id } else { $_.id } })
if (($ids -join ',') -ne 'cmake,node,vscode') {
    Write-Output ('__AK_OPTIONAL_IDS__:' + ($ids -join ','))
    exit 86
}
Write-Output '__AK_SELECTED_OPTIONALS_PARTIAL__'
exit 0
'''
        result = self._run_harness(body, env={"AK_TEST_EMPTY_ROOT": str(self.root / "empty tools")})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_SELECTED_OPTIONALS_PARTIAL__", result.stdout)

    def test_state_json_exposes_complete_partial_and_failed_statuses(self) -> None:
        state_root = self.root / "state"
        body = r'''
$script:DevRoot = $env:AK_TEST_STATE_ROOT
$script:RepoPath = Join-Path $script:DevRoot 'agent-kaizen'
$script:LogRoot = Join-Path $script:DevRoot 'logs'
$script:GitRoot = Join-Path $script:DevRoot 'Git'
$script:GhRoot = Join-Path $script:DevRoot 'GitHubCLI'
$script:GitMode = 'external'
$script:GhMode = 'skip'
$script:GitPath = $null
$script:GhPath = $null
$script:Git = $null
$script:Gh = $null
$script:GitVersion = $null
$script:GhVersion = $null
$script:GitSourceUri = $null
$script:GhSourceUri = 'skipped by user'
$script:GitProvenance = 'test'
$script:GhProvenance = 'test'
$script:OptionalFailures = New-Object System.Collections.ArrayList
$script:StepRecords = New-Object System.Collections.ArrayList
New-Item -ItemType Directory -Path $script:DevRoot -Force | Out-Null
foreach ($status in @('COMPLETE', 'PARTIAL', 'FAILED')) {
    $script:FinalStatus = $status
    $script:StatePath = Join-Path $script:DevRoot (('state-{0}.json' -f $status.ToLowerInvariant()))
    Save-AkState
}
Write-Output '__AK_STATE_STATUSES_WRITTEN__'
exit 0
'''
        result = self._run_harness(body, env={"AK_TEST_STATE_ROOT": str(state_root)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_STATE_STATUSES_WRITTEN__", result.stdout)
        for expected in ("COMPLETE", "PARTIAL", "FAILED"):
            state = json.loads((state_root / f"state-{expected.lower()}.json").read_text(encoding="utf-8-sig"))
            self.assertEqual(state["status"], expected)

    def test_repo_name_rejects_dot_segments_and_separators(self) -> None:
        for repo_name in (".", "..", r"nested\child", "nested/child"):
            with self.subTest(repo_name=repo_name):
                result, plan = self._run_plan(["-RepoName", repo_name])
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse(plan)
                self.assertIn("RepoName", result.stdout + result.stderr)

        valid, plan = self._run_plan(["-RepoName", "strict-child"])
        self.assertEqual(valid.returncode, 0, valid.stdout + valid.stderr)
        devroot = os.path.normcase(os.path.abspath(plan["devRoot"]))
        repo_path = os.path.normcase(os.path.abspath(plan["repoPath"]))
        self.assertEqual(os.path.dirname(repo_path), devroot, plan)
        self.assertEqual(os.path.basename(repo_path), "strict-child", plan)

    def test_new_venv_rejects_dot_segments_and_path_traversal(self) -> None:
        for venv_name in (".", "..", r"..\outside", "../outside", r"nested\venv", "nested/venv"):
            with self.subTest(venv_name=venv_name):
                result, plan = self._run_plan(["-Duplicate", "safe-duplicate", "-NewVenv", venv_name])
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse(plan)
                self.assertIn("NewVenv", result.stdout + result.stderr)

    def test_duplicate_plan_reports_mode_source_target_and_venv(self) -> None:
        duplicate_args = ["-Duplicate", "duplicate-target", "-NewVenv", "duplicate-venv"]
        missing, missing_plan = self._run_plan(duplicate_args)
        self.assertNotEqual(missing.returncode, 0, missing.stdout + missing.stderr)
        self.assertFalse(missing_plan)
        self.assertRegex(missing.stdout + missing.stderr, r"(?i)source project|git-backed")

        source = self.root / "requested devroot" / "agent-kaizen"
        (source / ".git").mkdir(parents=True)
        (source / "kaizen_components").mkdir()
        (source / "kaizen.py").write_text("# duplicate-plan fixture\n", encoding="utf-8")
        result, plan = self._run_plan(
            duplicate_args
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(plan["mode"], "duplicate")
        duplication = plan["duplication"]
        devroot = Path(plan["devRoot"])
        self.assertEqual(Path(duplication["source"]), devroot / "agent-kaizen")
        self.assertEqual(Path(duplication["target"]), devroot / "duplicate-target")
        self.assertEqual(Path(duplication["venv"]), devroot / "Python" / "venvs" / "duplicate-venv")
        for label, value in (
            ("Mode", "duplicate an existing Agent Kaizen project"),
            ("Source", str(duplication["source"])),
            ("Target", str(duplication["target"])),
            ("Venv", str(duplication["venv"])),
        ):
            self.assertRegex(result.stdout, rf"(?m)^\s*{label}\s*:.*{re.escape(value)}")

    def test_action_free_plan_defaults_to_managed_git_and_gh_under_devroot(self) -> None:
        fake_local = self.root / "local-app-data"
        desktop_git = fake_local / "GitHubDesktop" / "app-9.9.9" / "resources" / "app" / "git" / "cmd" / "git.exe"
        desktop_git.parent.mkdir(parents=True)
        desktop_git.write_bytes(b"not an executable")
        result, plan = self._run_plan([], env={"LOCALAPPDATA": str(fake_local)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        selection = plan["selection"]
        self.assertEqual(selection["gitMode"].lower(), "managed")
        self.assertEqual(selection["ghMode"].lower(), "managed")
        self.assertFalse(selection["updateExisting"])
        devroot = Path(plan["devRoot"])
        self.assertTrue(_is_under(selection["gitPath"], devroot / "Git"), selection)
        self.assertTrue(_is_under(selection["ghPath"], devroot / "GitHubCLI"), selection)
        self.assertFalse(_is_under(selection["gitPath"], fake_local / "GitHubDesktop"), selection)

    def test_action_free_plan_supports_explicit_external_tools_and_gh_skip(self) -> None:
        external_git = self.root / "external-git.cmd"
        external_gh = self.root / "external-gh.cmd"
        external_git.write_text("@echo git version 2.99.0\r\n", encoding="utf-8")
        external_gh.write_text("@echo gh version 9.99.0\r\n", encoding="utf-8")
        result, plan = self._run_plan(
            ["-GitMode", "external", "-GitPath", str(external_git), "-GhMode", "external", "-GhPath", str(external_gh)]
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        selection = plan["selection"]
        self.assertEqual(selection["gitMode"].lower(), "external")
        self.assertEqual(Path(selection["gitPath"]), external_git)
        self.assertEqual(selection["ghMode"].lower(), "external")
        self.assertEqual(Path(selection["ghPath"]), external_gh)

        skipped, skipped_plan = self._run_plan(["-GhMode", "skip"])
        self.assertEqual(skipped.returncode, 0, skipped.stdout + skipped.stderr)
        self.assertEqual(skipped_plan["selection"]["ghMode"].lower(), "skip")
