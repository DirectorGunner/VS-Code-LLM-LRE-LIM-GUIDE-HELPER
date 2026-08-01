"""Static test mixins for installer_windows_repairs."""

from __future__ import annotations

from tests.installer_repairs.support import (
    _payload,
    _write_wheel_fixture,
    hashlib,
    json,
    os,
    sys,
)
class InstallerRepairBehaviorTestPart3:

    def test_plan_only_without_emit_is_zero_write_under_devroot(self) -> None:
        payload = self.root / "installer-plan-only.ps1"
        payload.write_text(_payload(), encoding="utf-8")
        devroot = self.root / "plan-only-devroot"
        sentinel = devroot / ".seed" / "sentinel.txt"
        sentinel.parent.mkdir(parents=True)
        sentinel.write_text("preserve\n", encoding="utf-8")

        def snapshot() -> dict[str, tuple[int, int, str]]:
            result: dict[str, tuple[int, int, str]] = {}
            for path in sorted(devroot.rglob("*")):
                stat = path.lstat()
                digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "directory"
                result[str(path.relative_to(devroot))] = (stat.st_mtime_ns, stat.st_size, digest)
            return result

        before = snapshot()
        result = self._run_script(
            payload,
            [str(devroot), "-PlanOnly", "-NoPrompt", "-NoNetwork", "-NoExternalActions", "-NoUserEnvWrites", "-NoPause"],
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Plan-only complete; no install actions were run.", result.stdout)
        self.assertEqual(snapshot(), before)

        source = devroot / ".renamed-master"
        (source / ".git").mkdir(parents=True)
        (source / "kaizen_components").mkdir()
        (source / "extension").mkdir()
        (source / "kaizen.py").write_text("# duplicate plan source\n", encoding="utf-8")
        (source / "extension" / "package.json").write_text(json.dumps({"publisher": "agent-kaizen", "name": "controller", "displayName": "Agent Kaizen"}), encoding="utf-8")
        before_duplicate = snapshot()
        duplicate = self._run_script(
            payload,
            [str(devroot), "-Duplicate", "dry-target", "-PlanOnly", "-NoPrompt", "-NoNetwork", "-NoExternalActions", "-NoUserEnvWrites", "-NoPause"],
        )
        self.assertEqual(duplicate.returncode, 0, duplicate.stdout + duplicate.stderr)
        self.assertIn("duplicate an existing Agent Kaizen project", duplicate.stdout)
        self.assertIn("CREATE_LINK", duplicate.stdout)
        self.assertEqual(snapshot(), before_duplicate)

    def test_local_pyturso_wheel_avoids_rust_and_imports_turso(self) -> None:
        repo = self.root / "repo"
        wheel_cache = self.root / "wheels"
        repo.mkdir()
        wheel_cache.mkdir()
        (repo / "requirements-kaizen.txt").write_text("pyturso==0.6.1\n", encoding="utf-8")
        _write_wheel_fixture(wheel_cache / "pyturso-0.6.1-py3-none-any.whl", "py3-none-any")
        body = r'''
$script:RepoPath = $env:AK_TEST_REPO
$script:VenvPython = $env:AK_TEST_FAKE_PYTHON
$script:WheelCache = $env:AK_TEST_WHEELS
$script:ToolRust = $false
$script:ToolBuildTools = $false
$script:SmartAppControl = 'Off'
$script:VsInstallPath = $null
$script:RustRoot = $null
$script:Calls = New-Object System.Collections.Generic.List[object]
$script:DependencyReadyCalls = 0
function Test-AkPythonDependenciesReady {
    $script:DependencyReadyCalls += 1
    return ($script:DependencyReadyCalls -gt 1)
}
function Invoke-Native {
    param(
        [Parameter(Mandatory)][string] $FilePath,
        [string[]] $ArgumentList = @(),
        [string] $WorkingDirectory,
        [string] $Note,
        [switch] $Network
    )
    [void]$script:Calls.Add([ordered]@{ filePath = $FilePath; arguments = @($ArgumentList); note = $Note; network = [bool]$Network })
    return 'stub-command.log'
}
function Enter-AkVsDevEnv { throw '__AK_UNEXPECTED_BUILD_TOOLS__' }
try {
    Step-Dependencies
} catch {
    Write-Output ('__AK_DEPENDENCY_ERROR__:' + $_.Exception.Message)
    exit 51
}
$script:Calls | ConvertTo-Json -Depth 6 -Compress | Write-Output
exit 0
'''
        result = self._run_harness(
            body,
            env={
                "AK_TEST_REPO": str(repo),
                "AK_TEST_WHEELS": str(wheel_cache),
                "AK_TEST_FAKE_PYTHON": sys.executable,
            },
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        json_line = next((line for line in result.stdout.splitlines() if line.startswith("[")), "")
        self.assertTrue(json_line, result.stdout + result.stderr)
        calls = json.loads(json_line)
        flattened = [arg for call in calls for arg in call["arguments"]]
        self.assertIn("--find-links", flattened)
        self.assertIn("--only-binary=:all:", flattened)
        self.assertTrue(any("import turso" in arg for arg in flattened), calls)
        self.assertFalse(any("import pyturso" in arg for arg in flattened), calls)
        self.assertNotIn("__AK_UNEXPECTED_BUILD_TOOLS__", result.stdout + result.stderr)

    def test_remote_pyturso_wheel_requires_matching_sha256_argument(self) -> None:
        url = "https://example.invalid/pyturso-0.6.1.whl"
        missing_hash, missing_plan = self._run_plan(["-PyTursoWheelUrl", url])
        self.assertNotEqual(missing_hash.returncode, 0, missing_hash.stdout + missing_hash.stderr)
        self.assertFalse(missing_plan)
        self.assertIn("PyTursoWheelSha256", missing_hash.stdout + missing_hash.stderr)

        orphan_hash, orphan_plan = self._run_plan(["-PyTursoWheelSha256", "0" * 64])
        self.assertNotEqual(orphan_hash.returncode, 0, orphan_hash.stdout + orphan_hash.stderr)
        self.assertFalse(orphan_plan)
        self.assertIn("PyTursoWheelUrl", orphan_hash.stdout + orphan_hash.stderr)

        bound, plan = self._run_plan(
            ["-PyTursoWheelUrl", url, "-PyTursoWheelSha256", "a" * 64]
        )
        self.assertEqual(bound.returncode, 0, bound.stdout + bound.stderr)
        self.assertTrue(plan)

    def test_dependency_readiness_requires_exact_pyturso_metadata_and_turso_import(self) -> None:
        repo = self.root / "readiness repo"
        probe_site = self.root / "probe site"
        dist_info = probe_site / "pyturso-0.6.1.dist-info"
        repo.mkdir()
        dist_info.mkdir(parents=True)
        (repo / "requirements-kaizen.txt").write_text("pyturso==0.6.1\n", encoding="utf-8")
        for module in ("nacl.py", "turso.py", "typing_extensions.py"):
            (probe_site / module).write_text("READY = True\n", encoding="utf-8")
        metadata = dist_info / "METADATA"
        metadata.write_text(
            "Metadata-Version: 2.1\nName: pyturso\nVersion: 0.6.1\n",
            encoding="utf-8",
        )
        body = r'''
$script:RepoPath = $env:AK_TEST_REPO
$script:VenvPython = $env:AK_TEST_PYTHON
$metadata = $env:AK_TEST_METADATA
$tursoModule = $env:AK_TEST_TURSO_MODULE
if (-not (Test-AkPythonDependenciesReady)) { Write-Output '__AK_EXACT_READY_REJECTED__'; exit 52 }
if (-not (Test-AkTursoImportReady)) { Write-Output '__AK_EXACT_TURSO_REUSE_REJECTED__'; exit 58 }
$utf8 = New-Object Text.UTF8Encoding($false)
[IO.File]::WriteAllText($metadata, "Metadata-Version: 2.1`nName: pyturso`nVersion: 0.6.0`n", $utf8)
if (Test-AkPythonDependenciesReady) { Write-Output '__AK_VERSION_MISMATCH_ACCEPTED__'; exit 53 }
if (Test-AkTursoImportReady) { Write-Output '__AK_TURSO_VERSION_MISMATCH_ACCEPTED__'; exit 59 }
[IO.File]::WriteAllText($metadata, "Metadata-Version: 2.1`nName: pyturso`nVersion: 0.6.1`n", $utf8)
[IO.File]::WriteAllText($tursoModule, "raise RuntimeError('broken turso import')`n", $utf8)
if (Test-AkPythonDependenciesReady) { Write-Output '__AK_BROKEN_TURSO_IMPORT_ACCEPTED__'; exit 54 }
if (Test-AkTursoImportReady) { Write-Output '__AK_BROKEN_TURSO_REUSE_ACCEPTED__'; exit 60 }
Write-Output '__AK_EXACT_DEPENDENCY_READINESS_OK__'
exit 0
'''
        existing_pythonpath = os.environ.get("PYTHONPATH", "")
        pythonpath = str(probe_site) + (os.pathsep + existing_pythonpath if existing_pythonpath else "")
        result = self._run_harness(
            body,
            env={
                "AK_TEST_REPO": str(repo),
                "AK_TEST_PYTHON": sys.executable,
                "AK_TEST_METADATA": str(metadata),
                "AK_TEST_TURSO_MODULE": str(probe_site / "turso.py"),
                "PYTHONPATH": pythonpath,
            },
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_EXACT_DEPENDENCY_READINESS_OK__", result.stdout)

    def test_incompatible_pyturso_wheel_does_not_enable_no_rust_install(self) -> None:
        repo = self.root / "incompatible wheel repo"
        wheel_cache = self.root / "incompatible wheels"
        repo.mkdir()
        (repo / "requirements-kaizen.txt").write_text("pyturso==0.6.1\n", encoding="utf-8")
        _write_wheel_fixture(
            wheel_cache / "pyturso-0.6.1-cp27-cp27m-win32.whl",
            "cp27-cp27m-win32",
        )
        body = r'''
$script:RepoPath = $env:AK_TEST_REPO
$script:VenvPython = $env:AK_TEST_PYTHON
$script:WheelCache = $env:AK_TEST_WHEELS
$script:ToolRust = $false
$script:ToolBuildTools = $false
$script:SmartAppControl = 'Off'
$script:VsInstallPath = $null
$script:RustRoot = $null
$script:Calls = New-Object System.Collections.ArrayList
function Test-AkPythonDependenciesReady { return $false }
function Test-AkTursoImportReady { return $false }
function Resolve-RustCargo { return $null }
function Get-AkVsDevShell { return $null }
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
$rejected = $false
try { Step-Dependencies } catch {
    if ($_.Exception.Message -match 'compatible prebuilt pyturso wheel|build toolchain') { $rejected = $true }
}
if (-not $rejected) {
    $script:Calls | ConvertTo-Json -Depth 5 -Compress | Write-Output
    Write-Output '__AK_INCOMPATIBLE_WHEEL_ACCEPTED__'
    exit 55
}
Write-Output '__AK_INCOMPATIBLE_WHEEL_REJECTED__'
exit 0
'''
        result = self._run_harness(
            body,
            env={
                "AK_TEST_REPO": str(repo),
                "AK_TEST_WHEELS": str(wheel_cache),
                "AK_TEST_PYTHON": sys.executable,
            },
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_INCOMPATIBLE_WHEEL_REJECTED__", result.stdout)

    def test_wheel_compatibility_uses_prospective_python_when_venv_is_absent(self) -> None:
        wheel = self.root / "prospective" / "pyturso-0.6.1-cp313-cp313-win_amd64.whl"
        _write_wheel_fixture(wheel, "cp313-cp313-win_amd64")
        called = self.root / "prospective-python-called.txt"
        fake_python = self.root / "prospective-python.cmd"
        fake_python.write_text(
            "@echo off\r\n"
            ">\"%AK_TEST_PROSPECTIVE_CALLED%\" echo called\r\n"
            "exit /b 0\r\n",
            encoding="utf-8",
        )
        body = r'''
$script:VenvPython = Join-Path $env:AK_TEST_ROOT 'missing-venv-python.exe'
$script:UseProspectivePython = $true
function Get-AkCpuArch { return 'x64' }
function Resolve-RealPython {
    if ($script:UseProspectivePython) { return $env:AK_TEST_PROSPECTIVE_PYTHON }
    return $null
}
if (-not (Test-AkPytursoWheelCompatible -Path $env:AK_TEST_CP313_WHEEL)) {
    Write-Output '__AK_PROSPECTIVE_PYTHON_NOT_USED__'
    exit 61
}
if (-not (Test-Path -LiteralPath $env:AK_TEST_PROSPECTIVE_CALLED)) {
    Write-Output '__AK_PROSPECTIVE_PYTHON_NOT_LAUNCHED__'
    exit 62
}
$script:UseProspectivePython = $false
if (Test-AkPytursoWheelCompatible -Path $env:AK_TEST_CP313_WHEEL) {
    Write-Output '__AK_CP313_PINNED_312_FALLBACK_ACCEPTED__'
    exit 63
}
Write-Output '__AK_PROSPECTIVE_PYTHON_WHEEL_OK__'
exit 0
'''
        result = self._run_harness(
            body,
            env={
                "AK_TEST_ROOT": str(self.root),
                "AK_TEST_CP313_WHEEL": str(wheel),
                "AK_TEST_PROSPECTIVE_PYTHON": str(fake_python),
                "AK_TEST_PROSPECTIVE_CALLED": str(called),
            },
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_PROSPECTIVE_PYTHON_WHEEL_OK__", result.stdout)
        self.assertTrue(called.is_file())

    def test_architecture_routes_rust_vs_components_and_devshell_arguments(self) -> None:
        vs_root = self.root / "vs"
        module = vs_root / "Common7" / "Tools" / "Microsoft.VisualStudio.DevShell.dll"
        module.parent.mkdir(parents=True)
        module.write_bytes(b"stub module")
        body = r'''
$script:VsInstallPath = $env:AK_TEST_VS_ROOT
$script:VsDevShellModule = $env:AK_TEST_VS_MODULE
$script:CapturedVs = $null
function Import-Module { param([string] $Name, [object] $ErrorAction) }
function Enter-VsDevShell {
    param(
        [string] $VsInstallPath,
        [switch] $SkipAutomaticLocation,
        [string] $Arch,
        [string] $HostArch
    )
    $script:CapturedVs = [ordered]@{ arch = $Arch; hostArch = $HostArch; root = $VsInstallPath }
}
function Get-AkCpuArch { return $script:TestArchitecture }
$cases = @(
    [pscustomobject]@{ architecture = 'arm64'; triple = 'aarch64-pc-windows-msvc'; vsComponent = 'Microsoft.VisualStudio.Component.VC.Tools.ARM64'; vsArch = 'arm64' },
    [pscustomobject]@{ architecture = 'x86'; triple = 'i686-pc-windows-msvc'; vsComponent = 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64'; vsArch = 'x86' },
    [pscustomobject]@{ architecture = 'x64'; triple = 'x86_64-pc-windows-msvc'; vsComponent = 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64'; vsArch = 'amd64' }
)
foreach ($case in $cases) {
    $script:TestArchitecture = $case.architecture
    $triple = Get-AkRustHostTriple
    if ($triple -ne $case.triple) { Write-Output ('__AK_RUST_TRIPLE__:' + $case.architecture + ':' + $triple); exit 64 }
    $expectedUri = 'https://static.rust-lang.org/rustup/dist/' + $case.triple + '/rustup-init.exe'
    $uri = Get-AkRustupInitUri
    if ($uri -ne $expectedUri) { Write-Output ('__AK_RUST_URI__:' + $case.architecture + ':' + $uri); exit 65 }
    $component = Get-AkVsToolsComponent
    if ($component -ne $case.vsComponent) { Write-Output ('__AK_VS_COMPONENT__:' + $case.architecture + ':' + $component); exit 66 }
    $script:CapturedVs = $null
    if (-not (Enter-AkVsDevEnv)) { Write-Output ('__AK_VS_ENV_FALSE__:' + $case.architecture); exit 67 }
    if ($null -eq $script:CapturedVs -or $script:CapturedVs.arch -ne $case.vsArch -or $script:CapturedVs.hostArch -ne $case.vsArch) {
        Write-Output ('__AK_VS_ARCH_ARGS__:' + $case.architecture + ':' + ($script:CapturedVs | ConvertTo-Json -Compress))
        exit 68
    }
}
Write-Output '__AK_ARCHITECTURE_ROUTING_OK__'
exit 0
'''
        result = self._run_harness(
            body,
            env={"AK_TEST_VS_ROOT": str(vs_root), "AK_TEST_VS_MODULE": str(module)},
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_ARCHITECTURE_ROUTING_OK__", result.stdout)

    def test_generated_workspace_and_devshell_launchers_follow_cpu_architecture(self) -> None:
        output_root = self.root / "generated launchers"
        vs_root = self.root / "generated launcher vs"
        module = vs_root / "Common7" / "Tools" / "Microsoft.VisualStudio.DevShell.dll"
        module.parent.mkdir(parents=True)
        module.write_bytes(b"stub module")
        body = r'''
$script:DevRoot = $env:AK_TEST_OUTPUT_ROOT
$script:VsInstallPath = $env:AK_TEST_VS_ROOT
$script:VsDevShellModule = $env:AK_TEST_VS_MODULE
$script:VenvPython = Join-Path $script:DevRoot 'Python\venvs\kaizen\Scripts\python.exe'
function Get-AkCpuArch { return $script:TestArchitecture }
function Write-AkMasterConfiguration { param([string] $Master) }
$cases = @(
    [pscustomobject]@{ architecture = 'arm64'; shellArchitecture = 'arm64' },
    [pscustomobject]@{ architecture = 'x86'; shellArchitecture = 'x86' },
    [pscustomobject]@{ architecture = 'x64'; shellArchitecture = 'amd64' }
)
foreach ($case in $cases) {
    $script:TestArchitecture = $case.architecture
    $RepoName = 'project-' + $case.architecture
    $script:RepoPath = Join-Path $script:DevRoot $RepoName
    $script:VenvRoot = Join-Path $script:DevRoot 'Python\venvs\kaizen'
    New-Item -ItemType Directory -Path $script:RepoPath -Force | Out-Null
    Step-Workspace
    $workspace = Join-Path $script:RepoPath ('_workspace\' + $RepoName + '-tools.code-workspace')
    $launcher = Join-Path $script:RepoPath ('open-' + $RepoName + '-devshell.cmd')
    if (-not (Test-Path -LiteralPath $workspace -PathType Leaf)) { Write-Output ('__AK_WORKSPACE_MISSING__:' + $case.architecture); exit 69 }
    if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) { Write-Output ('__AK_DEVSHELL_MISSING__:' + $case.architecture); exit 70 }
    $expected = '-Arch ' + $case.shellArchitecture + ' -HostArch ' + $case.shellArchitecture
    $workspaceText = [IO.File]::ReadAllText($workspace)
    $launcherText = [IO.File]::ReadAllText($launcher)
    if (-not $workspaceText.Contains($expected)) { Write-Output ('__AK_WORKSPACE_ARCH__:' + $case.architecture + ':' + $workspaceText); exit 71 }
    if (-not $launcherText.Contains($expected)) { Write-Output ('__AK_DEVSHELL_ARCH__:' + $case.architecture + ':' + $launcherText); exit 72 }
}
Write-Output '__AK_GENERATED_LAUNCHER_ARCHITECTURES_OK__'
exit 0
'''
        result = self._run_harness(
            body,
            env={
                "AK_TEST_OUTPUT_ROOT": str(output_root),
                "AK_TEST_VS_ROOT": str(vs_root),
                "AK_TEST_VS_MODULE": str(module),
            },
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_GENERATED_LAUNCHER_ARCHITECTURES_OK__", result.stdout)
