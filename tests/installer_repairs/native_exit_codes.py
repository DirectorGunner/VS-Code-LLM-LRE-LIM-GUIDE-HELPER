"""Static test mixins for installer_windows_repairs."""

from __future__ import annotations

from tests.installer_repairs.support import (
    POWERSHELL,
    Path,
    TEST_TEMP_ROOT,
    _function_body,
    _payload,
    _payload_without_main,
    hashlib,
    json,
    os,
    shutil,
    subprocess,
    sys,
    tempfile,
)
def _write_script_retrying(path: Path, text: str) -> None:
    """Write a .ps1 fixture, tolerating the same lagging Windows handle tearDown works around.

    Consecutive harness runs rewrite one path, so a just-exited PowerShell child (or an on-access
    scanner reading the previous contents) can still hold it open when the next write starts."""

    import time

    for _ in range(15):
        try:
            path.write_text(text, encoding="utf-8")
            return
        except PermissionError:
            time.sleep(0.2)
    path.write_text(text, encoding="utf-8")


class InstallerRepairBehaviorTestPart1:
    def setUp(self) -> None:
        TEST_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.temp_dir = tempfile.TemporaryDirectory(dir=TEST_TEMP_ROOT)
        self.root = Path(self.temp_dir.name)
        self.prefix = _payload_without_main()

    def tearDown(self) -> None:
        # Windows can still hold a just-executed .ps1 open after its child process exits -- the
        # handle release lags, and an on-access scanner may be reading the freshly written file --
        # so a single rmtree races it and raises PermissionError, failing a test whose ASSERTIONS
        # all passed. Retry briefly, then leave the directory to the runner's temp sweep rather than
        # reporting a teardown artifact as a test error.
        import time

        for _ in range(15):
            try:
                self.temp_dir.cleanup()
                return
            except (PermissionError, OSError):
                time.sleep(0.2)
        shutil.rmtree(self.root, ignore_errors=True)

    def _run_script(
        self,
        script: Path,
        args: list[str],
        *,
        env: dict[str, str] | None = None,
        timeout: int = 40,
    ) -> subprocess.CompletedProcess[str]:
        self.assertIn(
            "-nouserenvwrites",
            {arg.casefold() for arg in args},
            "Installer behavior tests must never run without -NoUserEnvWrites.",
        )
        child_env = os.environ.copy()
        if env:
            child_env.update(env)
        return subprocess.run(
            [
                POWERSHELL,
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                *args,
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=child_env,
        )

    def _run_harness(
        self,
        body: str,
        *,
        env: dict[str, str] | None = None,
        no_prompt: bool = True,
        extra_args: list[str] | None = None,
        timeout: int = 40,
    ) -> subprocess.CompletedProcess[str]:
        harness = self.root / "harness.ps1"
        _write_script_retrying(harness, self.prefix + "\n" + body)
        # Every behavior harness executes installer functions against disposable DEVROOT fixtures. Never
        # let Add-AkPathEntry or another setup helper persist those fixture paths in the real User profile.
        args = ["-NoPause", "-NoProgressHeader"]
        if no_prompt:
            args.append("-NoPrompt")
        if extra_args:
            args.extend(extra_args)
        if "-nouserenvwrites" not in {arg.casefold() for arg in args}:
            args.append("-NoUserEnvWrites")
        return self._run_script(harness, args, env=env, timeout=timeout)

    def _run_plan(self, extra_args: list[str], *, env: dict[str, str] | None = None) -> tuple[subprocess.CompletedProcess[str], dict]:
        payload = self.root / "installer.ps1"
        _write_script_retrying(payload, _payload())
        plan = self.root / f"plan-{len(list(self.root.glob('plan-*.json')))}.json"
        devroot = self.root / "requested devroot"
        args = [
            str(devroot),
            "-PlanOnly",
            "-NoPrompt",
            "-NoNetwork",
            "-NoExternalActions",
            "-NoUserEnvWrites",
            "-NoPause",
            "-EmitPlanJson",
            str(plan),
            *extra_args,
        ]
        result = self._run_script(payload, args, env=env)
        emitted = json.loads(plan.read_text(encoding="utf-8")) if plan.is_file() else {}
        return result, emitted

    def test_native_runner_preserves_real_nonzero_exit_codes(self) -> None:
        logs = self.root / "native logs"
        body = r'''
$script:LogRoot = $env:AK_TEST_LOG_ROOT
$script:CommandCounter = 0
$script:CurrentStep = 1
$script:Steps = @([pscustomobject]@{ Id = 'native'; Name = 'native' })
$script:BannerEnabled = $false
New-Item -ItemType Directory -Path $script:LogRoot -Force | Out-Null
foreach ($code in @(1, 2, 7)) {
    try {
        Invoke-Native -FilePath $env:AK_TEST_PYTHON -ArgumentList @('-c', ('import sys; sys.exit({0})' -f $code)) -Note ('exit ' + $code) | Out-Null
        Write-Output ('__AK_FALSE_SUCCESS__:' + $code)
        exit 41
    } catch {
        if ($_.Exception.Message -notmatch ('exit code {0}' -f $code)) {
            Write-Output ('__AK_WRONG_ERROR__:' + $code + ':' + $_.Exception.Message)
            exit 42
        }
    }
}
$allLogs = ((Get-ChildItem -LiteralPath $script:LogRoot -Filter 'command-*.log' -File | ForEach-Object { [IO.File]::ReadAllText($_.FullName) }) -join "`n")
foreach ($code in @(1, 2, 7)) {
    if ($allLogs -notmatch ('EXIT CODE:\s*{0}(?:\D|$)' -f $code)) {
        Write-Output ('__AK_MISSING_LOG_EXIT__:' + $code)
        exit 43
    }
}
Write-Output '__AK_NATIVE_EXIT_OK__'
exit 0
'''
        result = self._run_harness(
            body,
            env={"AK_TEST_LOG_ROOT": str(logs), "AK_TEST_PYTHON": sys.executable},
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_NATIVE_EXIT_OK__", result.stdout)

    def test_installer_runner_preserves_real_nonzero_exit_code(self) -> None:
        logs = self.root / "installer runner logs"
        body = r'''
$script:LogRoot = $env:AK_TEST_LOG_ROOT
$script:CommandCounter = 0
$script:CurrentStep = 1
$script:Steps = @([pscustomobject]@{ Id = 'installer'; Name = 'installer' })
$script:BannerEnabled = $false
New-Item -ItemType Directory -Path $script:LogRoot -Force | Out-Null
$code = Invoke-AkInstaller -FilePath $env:AK_TEST_PYTHON -ArgumentList @('-c', 'import sys; sys.exit(7)') -Note 'installer exit 7'
if ($code -ne 7) { Write-Output ('__AK_INSTALLER_WRONG_EXIT__:' + $code); exit 45 }
$allLogs = ((Get-ChildItem -LiteralPath $script:LogRoot -Filter 'command-*.log' -File | ForEach-Object { [IO.File]::ReadAllText($_.FullName) }) -join "`n")
if ($allLogs -notmatch 'EXIT CODE:\s*7(?:\D|$)') { Write-Output '__AK_INSTALLER_LOG_MISSING_EXIT__'; exit 46 }
Write-Output '__AK_INSTALLER_EXIT_OK__'
exit 0
'''
        result = self._run_harness(
            body,
            env={"AK_TEST_LOG_ROOT": str(logs), "AK_TEST_PYTHON": sys.executable},
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_INSTALLER_EXIT_OK__", result.stdout)

    def test_installer_runner_waits_for_delayed_descendant_with_space_bearing_paths(self) -> None:
        fixture_root = self.root / "process tree fixtures with spaces"
        fixture_root.mkdir()
        child = fixture_root / "delayed descendant.py"
        child.write_text(
            "import sys, time\n"
            "from pathlib import Path\n"
            "time.sleep(4)\n"
            "Path(sys.argv[1]).write_text('descendant complete', encoding='utf-8')\n",
            encoding="utf-8",
        )
        parent = fixture_root / "spawn descendant and exit.py"
        parent.write_text(
            "import subprocess, sys\n"
            "subprocess.Popen([sys.executable, sys.argv[1], sys.argv[2]], stdin=subprocess.DEVNULL, "
            "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, "
            "creationflags=subprocess.CREATE_NO_WINDOW)\n",
            encoding="utf-8",
        )
        marker = fixture_root / "descendant completed marker.txt"
        logs = self.root / "process tree runner logs"
        body = r'''
$script:LogRoot = $env:AK_TEST_LOG_ROOT
$script:CommandCounter = 0
$script:CurrentStep = 1
$script:Steps = @([pscustomobject]@{ Id = 'installer-tree'; Name = 'installer tree' })
$script:BannerEnabled = $false
New-Item -ItemType Directory -Path $script:LogRoot -Force | Out-Null
$timer = [Diagnostics.Stopwatch]::StartNew()
$code = Invoke-AkInstaller -FilePath $env:AK_TEST_PYTHON -ArgumentList @($env:AK_TEST_PARENT, $env:AK_TEST_CHILD, $env:AK_TEST_MARKER) -Note 'wait for delayed descendant'
$timer.Stop()
if ($code -ne 0) { Write-Output ('__AK_TREE_WRONG_EXIT__:' + $code); exit 47 }
if (-not (Test-Path -LiteralPath $env:AK_TEST_MARKER -PathType Leaf)) { Write-Output ('__AK_DESCENDANT_NOT_WAITED__:' + $timer.ElapsedMilliseconds); exit 48 }
if ([IO.File]::ReadAllText($env:AK_TEST_MARKER) -ne 'descendant complete') { Write-Output '__AK_DESCENDANT_BAD_MARKER__'; exit 49 }
Write-Output ('__AK_DESCENDANT_WAIT_OK__:' + $timer.ElapsedMilliseconds)
exit 0
'''
        result = self._run_harness(
            body,
            env={
                "AK_TEST_LOG_ROOT": str(logs),
                "AK_TEST_PYTHON": sys.executable,
                "AK_TEST_PARENT": str(parent),
                "AK_TEST_CHILD": str(child),
                "AK_TEST_MARKER": str(marker),
            },
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_DESCENDANT_WAIT_OK__", result.stdout)

    def test_warm_download_cache_log_is_complete_without_network(self) -> None:
        cached = self.root / "cache fixture with spaces" / "cached tool.exe"
        cached.parent.mkdir()
        cached.write_bytes(b"MZ" + (b"\0" * 4096))
        expected_sha = hashlib.sha256(cached.read_bytes()).hexdigest()
        logs = self.root / "cache logs"
        body = r'''
$script:LogRoot = $env:AK_TEST_LOG_ROOT
$script:CommandCounter = 0
$script:CurrentStep = 1
$script:Steps = @([pscustomobject]@{ Id = 'cache'; Name = 'cache' })
$script:BannerEnabled = $false
New-Item -ItemType Directory -Path $script:LogRoot -Force | Out-Null
Invoke-AkDownload -Uri 'https://example.invalid/never-requested.exe' -OutFile $env:AK_TEST_CACHED -Label 'cache fixture' -Verify exe -MinimumBytes 2 -ExpectedSha256 $env:AK_TEST_SHA
$log = Get-ChildItem -LiteralPath $script:LogRoot -Filter 'command-*.log' -File | Sort-Object LastWriteTimeUtc | Select-Object -Last 1
if ($null -eq $log) { Write-Output '__AK_CACHE_LOG_MISSING__'; exit 50 }
$content = [IO.File]::ReadAllText($log.FullName)
if ($content -notmatch 'CACHE HIT: validated existing file') { Write-Output '__AK_CACHE_STATUS_MISSING__'; exit 51 }
if ($content -notmatch 'RECEIVED BYTES:\s*4098(?:\D|$)') { Write-Output '__AK_CACHE_LENGTH_MISSING__'; exit 52 }
if ($content -notmatch ('VERIFIED SHA256:\s*' + [regex]::Escape($env:AK_TEST_SHA))) { Write-Output '__AK_CACHE_SHA_MISSING__'; exit 53 }
Write-Output '__AK_CACHE_LOG_COMPLETE__'
exit 0
'''
        result = self._run_harness(
            body,
            env={
                "AK_TEST_LOG_ROOT": str(logs),
                "AK_TEST_CACHED": str(cached),
                "AK_TEST_SHA": expected_sha,
            },
            extra_args=["-NoNetwork"],
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_CACHE_LOG_COMPLETE__", result.stdout)

    # rustup-init.exe comes from a rolling "current release" URL that cannot carry a repository pin
    # (windows_bootstrap.ps1:71-73) and is then EXECUTED (python_tools.ps1:373), so it is the one
    # cached artifact with no pin behind it. ARC-057's standard is that a declared SHA-256 must
    # recompute or the artifact is refused: upstream declares nothing, so the installer declares the
    # digest at promotion and holds the cache to that declaration. These three fixtures are the
    # Windows twin of the POSIX rustup cache rules and need no network -- under -NoNetwork a cache
    # miss throws at Assert-NetworkAllowed, which is exactly what "not reused" looks like here.
    RUSTUP_URI = "https://static.rust-lang.org/rustup/dist/x86_64-pc-windows-msvc/rustup-init.exe"
    RUSTUP_CACHE_BODY = r'''
$script:LogRoot = $env:AK_TEST_LOG_ROOT
$script:CommandCounter = 0
$script:CurrentStep = 1
$script:Steps = @([pscustomobject]@{ Id = 'cache'; Name = 'cache' })
$script:BannerEnabled = $false
New-Item -ItemType Directory -Path $script:LogRoot -Force | Out-Null
$reused = $true
try {
    Invoke-AkDownload -Uri $env:AK_TEST_URI -OutFile $env:AK_TEST_CACHED -Label 'rustup-init' -Verify exe -MinimumBytes 2
} catch {
    $reused = $false
    Write-Output ('__AK_NOT_REUSED__:' + $_.Exception.Message)
}
if ($reused) { Write-Output '__AK_REUSED__' }
exit 0
'''

    def _rustup_cache_fixture(self, name: str, body: bytes, record: str | None):
        cached = self.root / name / "rustup-init.exe"
        cached.parent.mkdir()
        cached.write_bytes(body)
        if record is not None:
            cached.with_name(cached.name + ".sha256").write_text(record, encoding="utf-8")
        result = self._run_harness(
            self.RUSTUP_CACHE_BODY,
            env={
                "AK_TEST_LOG_ROOT": str(self.root / f"{name} logs"),
                "AK_TEST_CACHED": str(cached),
                "AK_TEST_URI": self.RUSTUP_URI,
            },
            extra_args=["-NoNetwork"],
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return cached, result

    def test_a_cached_executable_with_no_recorded_digest_is_not_reused_on_shape_and_size(self) -> None:
        cached, result = self._rustup_cache_fixture("unrecorded cache", b"MZ" + (b"\0" * 4096), None)
        self.assertIn("__AK_NOT_REUSED__", result.stdout)
        self.assertNotIn("__AK_REUSED__", result.stdout)
        # It fell through to a fresh fetch, which -NoNetwork refuses -- it was never accepted.
        self.assertIn("Network action blocked", result.stdout)
        self.assertTrue(cached.exists(), "an unproven cache entry is replaced by a verified fetch, not deleted")

    def test_a_cached_executable_matching_its_recorded_digest_is_reused(self) -> None:
        body = b"MZ" + (b"\0" * 4096)
        digest = hashlib.sha256(body).hexdigest()
        _, result = self._rustup_cache_fixture(
            "recorded cache", body, f"sha256={digest}\nuri={self.RUSTUP_URI}\n"
        )
        self.assertIn("__AK_REUSED__", result.stdout)
        self.assertNotIn("__AK_NOT_REUSED__", result.stdout)

    def test_a_cached_executable_whose_recorded_digest_no_longer_recomputes_is_refused(self) -> None:
        original = b"MZ" + (b"\0" * 4096)
        # Same magic, same length, different bytes: what shape and size acceptance cannot see, and
        # what would otherwise be handed straight to Invoke-Native as rustup-init.exe.
        tampered = b"MZ" + (b"\x90" * 4096)
        self.assertEqual(len(tampered), len(original))
        digest = hashlib.sha256(original).hexdigest()
        cached, result = self._rustup_cache_fixture(
            "tampered cache", tampered, f"sha256={digest}\nuri={self.RUSTUP_URI}\n"
        )
        self.assertIn("__AK_NOT_REUSED__", result.stdout)
        self.assertNotIn("__AK_REUSED__", result.stdout)
        self.assertFalse(cached.exists(), "the artifact the installer would execute must be gone")
        rejected = sorted(cached.parent.glob(f"{cached.name}.rejected-*"))
        self.assertEqual(len(rejected), 1, "the rejected artifact is retained for diagnosis")
        self.assertEqual(rejected[0].read_bytes(), tampered)

    def test_the_download_record_round_trips_and_refuses_a_foreign_or_malformed_declaration(self) -> None:
        """The write half of the record, unit-driven.

        The promotion itself cannot be driven offline -- Invoke-AkDownload builds an HttpWebRequest
        and sets ``UserAgent``, which a ``file://`` FileWebRequest does not carry -- so the writer and
        the reader are exercised directly and the call site is pinned structurally by
        ``test_the_promotion_declares_the_digest_of_the_bytes_it_promoted``.
        """
        artifact = self.root / "record round trip" / "rustup-init.exe"
        artifact.parent.mkdir()
        artifact.write_bytes(b"MZ" + (b"\0" * 4096))
        body = r'''
$uri = 'https://static.rust-lang.org/rustup/dist/x86_64-pc-windows-msvc/rustup-init.exe'
$digest = (Get-FileHash -LiteralPath $env:AK_TEST_ARTIFACT -Algorithm SHA256).Hash.ToLowerInvariant()
Write-AkDownloadRecord -OutFile $env:AK_TEST_ARTIFACT -Uri $uri -Sha256 $digest
$roundTrip = Read-AkDownloadRecordDigest -OutFile $env:AK_TEST_ARTIFACT -Uri $uri
if ($roundTrip -ne $digest) { Write-Output ('__AK_ROUNDTRIP_FAILED__:' + $roundTrip); exit 60 }
$foreign = Read-AkDownloadRecordDigest -OutFile $env:AK_TEST_ARTIFACT -Uri 'https://mirror.invalid/rustup-init.exe'
if ($null -ne $foreign) { Write-Output '__AK_FOREIGN_URI_VOUCHED__'; exit 61 }
Set-Content -LiteralPath ($env:AK_TEST_ARTIFACT + '.sha256') -Value "sha256=not-a-digest`r`nuri=$uri" -Encoding UTF8
$malformed = Read-AkDownloadRecordDigest -OutFile $env:AK_TEST_ARTIFACT -Uri $uri
if ($null -ne $malformed) { Write-Output '__AK_MALFORMED_RECORD_VOUCHED__'; exit 62 }
Write-Output ('__AK_RECORD_OK__:' + $digest)
exit 0
'''
        result = self._run_harness(
            body, env={"AK_TEST_ARTIFACT": str(artifact)}, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_RECORD_OK__", result.stdout)
        self.assertIn(hashlib.sha256(artifact.read_bytes()).hexdigest(), result.stdout)

    def test_the_promotion_declares_the_digest_of_the_bytes_it_promoted(self) -> None:
        download = _function_body(_payload(), "Invoke-AkDownload")
        promote = download.index("Move-Item -LiteralPath $partial")
        record = download.index("Write-AkDownloadRecord")
        # Declared after promotion, so the record only ever describes bytes that reached the cache.
        self.assertLess(promote, record, "the digest must be declared for the promoted artifact")
        self.assertIn("Get-FileHash -LiteralPath $OutFile -Algorithm SHA256", download)
        # And the cache branch consults that declaration before it can print "already downloaded".
        self.assertLess(download.index("Read-AkDownloadRecordDigest"), download.index("already downloaded"))

    def test_already_admin_interactive_parent_still_launches_marked_elevated_child(self) -> None:
        payload = _payload()
        marker = "$automationMode = $SelfTest"
        self.assertIn(marker, payload)
        override = r'''
function Test-AkAdministrator { return $true }
function Start-Process {
    param(
        [string] $FilePath,
        [string] $Verb,
        [string] $ArgumentList,
        [switch] $Wait,
        [switch] $PassThru
    )
    if ($Verb -ne 'RunAs') { throw '__AK_ELEVATION_NOT_RUNAS__' }
    if (-not $Wait -or -not $PassThru) { throw '__AK_ELEVATION_NOT_WAITED__' }
    if ($ArgumentList -notmatch '(?:^|\s)-AkElevatedChild(?:$|\s)') { throw '__AK_CHILD_MARKER_MISSING__' }
    return [pscustomobject]@{ ExitCode = 7 }
}
'''
        instrumented = payload.replace(marker, override + "\n" + marker, 1)
        script = self.root / "elevation-exit.ps1"
        script.write_text(instrumented, encoding="utf-8")
        result = self._run_script(
            script,
            [
                str(self.root / "elevated devroot"),
                "-NoPause",
                "-NoProgressHeader",
                "-NoUserEnvWrites",
            ],
            env={"AK_INTRO_SHOWN": "1"},
        )
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        for failure in ("__AK_ELEVATION_NOT_RUNAS__", "__AK_ELEVATION_NOT_WAITED__", "__AK_CHILD_MARKER_MISSING__"):
            self.assertNotIn(failure, result.stdout + result.stderr)

    def test_internal_elevated_child_marker_prevents_recursive_relaunch(self) -> None:
        payload = _payload()
        automation_marker = "$automationMode = $SelfTest"
        continuation_marker = "# -ProjectName"
        self.assertIn(automation_marker, payload)
        self.assertIn(continuation_marker, payload)
        prelude = r'''
function Test-AkAdministrator { return $true }
function Start-Process { throw '__AK_RECURSIVE_ELEVATION__' }
'''
        continuation = r'''
Write-Output '__AK_MARKED_CHILD_CONTINUED__'
exit 0
'''
        instrumented = payload.replace(automation_marker, prelude + "\n" + automation_marker, 1)
        instrumented = instrumented.replace(continuation_marker, continuation + "\n" + continuation_marker, 1)
        script = self.root / "marked-elevated-child.ps1"
        script.write_text(instrumented, encoding="utf-8")
        result = self._run_script(
            script,
            [
                str(self.root / "marked child devroot"),
                "-AkElevatedChild",
                "-NoPause",
                "-NoProgressHeader",
                "-NoUserEnvWrites",
            ],
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("__AK_MARKED_CHILD_CONTINUED__", result.stdout)
        self.assertNotIn("__AK_RECURSIVE_ELEVATION__", result.stdout + result.stderr)
