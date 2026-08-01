"""Static test mixins for installer_windows_repairs."""

from __future__ import annotations

from tests.installer_repairs.support import (
    json,
    os,
)
class InstallerRepairBehaviorTestPart2:

    def test_place_extension_copy_mode_copies_files_prunes_excludes_and_rewrites_identity(self) -> None:
        # Copy-mode placement must actually copy the master extension\* tree (the historical
        # -LiteralPath wildcard bug copied zero files, so the later Get-Content on the copied
        # package.json threw PathNotFound), prune every build/vcs/vsix exclude at any depth, and
        # rewrite only publisher/name/displayName while preserving all other package.json fields as
        # valid JSON. Write-Utf8NoBom and New-AkLink are defined in the payload prefix, so
        # Place-AkExtension runs directly.
        body = r'''
$root = $env:AK_TEST_ROOT
$master = Join-Path $root 'master'
$target = Join-Path $root 'target'
$srcExt = Join-Path $master 'extension'
New-Item -ItemType Directory -Path $srcExt -Force | Out-Null
New-Item -ItemType Directory -Path $target -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $master 'kaizen_components') -Force | Out-Null
Write-Utf8NoBom -Path (Join-Path $master 'kaizen.py') -Content "# shared engine`n"
$null = New-AkLink -Target (Join-Path $master 'kaizen.py') -LinkPath (Join-Path $target 'kaizen.py')
$null = New-AkLink -Target (Join-Path $master 'kaizen_components') -LinkPath (Join-Path $target 'kaizen_components')
$masterPkg = [ordered]@{
    publisher   = 'agent-kaizen'
    name        = 'controller'
    displayName = 'Agent Kaizen Controller'
    version     = '0.1.2'
    description = 'preserve me'
    engines     = @{ vscode = '^1.90.0' }
    contributes = @{ commands = @(@{ command = 'ak.open'; title = 'Open' }) }
    keepArray   = @('a', 'b', 'c')
}
Write-Utf8NoBom -Path (Join-Path $srcExt 'package.json') -Content (($masterPkg | ConvertTo-Json -Depth 100) + [Environment]::NewLine)
New-Item -ItemType Directory -Path (Join-Path $srcExt 'src\deep') -Force | Out-Null
Write-Utf8NoBom -Path (Join-Path $srcExt 'src\deep\extension.ts') -Content "export const real = 1;`n"
Write-Utf8NoBom -Path (Join-Path $srcExt 'README.md') -Content "# real readme`n"
New-Item -ItemType Directory -Path (Join-Path $srcExt 'node_modules\pkg') -Force | Out-Null
Write-Utf8NoBom -Path (Join-Path $srcExt 'node_modules\pkg\index.js') -Content "junk`n"
New-Item -ItemType Directory -Path (Join-Path $srcExt 'out\deep') -Force | Out-Null
Write-Utf8NoBom -Path (Join-Path $srcExt 'out\deep\extension.js') -Content "built`n"
New-Item -ItemType Directory -Path (Join-Path $srcExt '.git\objects') -Force | Out-Null
Write-Utf8NoBom -Path (Join-Path $srcExt '.git\objects\deadbeef') -Content "vcs`n"
New-Item -ItemType Directory -Path (Join-Path $srcExt 'src\__pycache__') -Force | Out-Null
Write-Utf8NoBom -Path (Join-Path $srcExt 'src\__pycache__\x.pyc') -Content "pyc`n"
Write-Utf8NoBom -Path (Join-Path $srcExt 'agent-kaizen-controller-0.1.2.vsix') -Content "vsix`n"
$script:ExtensionMode = 'copy'
$script:ExtensionId = 'test-pub.test-copy'
$script:ExtensionDisplayName = 'Test Copy Controller'
$script:DevRoot = $root
Place-AkExtension -Master $master -Target $target
$dstExt = Join-Path $target 'extension'
$pkg = Get-Content -LiteralPath (Join-Path $dstExt 'package.json') -Raw | ConvertFrom-Json
$vsix = @(Get-ChildItem -LiteralPath $dstExt -Recurse -Filter '*.vsix' -File -ErrorAction SilentlyContinue)
$report = [ordered]@{
    packageJsonCopied = [bool](Test-Path -LiteralPath (Join-Path $dstExt 'package.json'))
    nestedSrcCopied   = [bool](Test-Path -LiteralPath (Join-Path $dstExt 'src\deep\extension.ts'))
    readmeCopied      = [bool](Test-Path -LiteralPath (Join-Path $dstExt 'README.md'))
    gitAbsent         = -not (Test-Path -LiteralPath (Join-Path $dstExt '.git'))
    pycacheAbsent     = -not (Test-Path -LiteralPath (Join-Path $dstExt 'src\__pycache__'))
    nodeModulesAbsent = -not (Test-Path -LiteralPath (Join-Path $dstExt 'node_modules'))
    outAbsent         = -not (Test-Path -LiteralPath (Join-Path $dstExt 'out'))
    vsixAbsent        = ($vsix.Count -eq 0)
    publisher         = $pkg.publisher
    name              = $pkg.name
    displayName       = $pkg.displayName
    version           = $pkg.version
    description       = $pkg.description
    engineVscode      = $pkg.engines.vscode
    contributesCmd    = $pkg.contributes.commands[0].command
    keepArray         = ($pkg.keepArray -join ',')
}
Write-Output ('__AK_PLACE_REPORT__:' + ($report | ConvertTo-Json -Depth 6 -Compress))
exit 0
'''
        result = self._run_harness(
            body,
            env={"AK_TEST_ROOT": str(self.root / "place-ext")},
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        marker = "__AK_PLACE_REPORT__:"
        line = next((ln for ln in result.stdout.splitlines() if ln.startswith(marker)), "")
        self.assertTrue(line, result.stdout + result.stderr)
        report = json.loads(line[len(marker):])
        # Files copied (proves the wildcard expanded; the -LiteralPath bug copied zero files).
        self.assertTrue(report["packageJsonCopied"], report)
        self.assertTrue(report["nestedSrcCopied"], report)
        self.assertTrue(report["readmeCopied"], report)
        # Excludes pruned at every depth (.git, nested __pycache__, node_modules, out, *.vsix).
        self.assertTrue(report["gitAbsent"], report)
        self.assertTrue(report["pycacheAbsent"], report)
        self.assertTrue(report["nodeModulesAbsent"], report)
        self.assertTrue(report["outAbsent"], report)
        self.assertTrue(report["vsixAbsent"], report)
        # Identity rewritten from the confirmed id; every other field preserved as valid JSON.
        self.assertEqual(report["publisher"], "test-pub", report)
        self.assertEqual(report["name"], "test-copy", report)
        self.assertEqual(report["displayName"], "Test Copy Controller", report)
        self.assertEqual(report["version"], "0.1.2", report)
        self.assertEqual(report["description"], "preserve me", report)
        self.assertEqual(report["engineVscode"], "^1.90.0", report)
        self.assertEqual(report["contributesCmd"], "ak.open", report)
        self.assertEqual(report["keepArray"], "a,b,c", report)

    def test_duplicate_state_machine_preserves_customization_and_fails_closed_on_races(self) -> None:
        body = r'''
$root = $env:AK_TEST_ROOT
$script:DevRoot = $root
function New-AkManagedFixture {
    param([string] $Name, [switch] $WithExtensionLink)
    $master = Join-Path $root ($Name + '-master')
    $target = Join-Path $root ($Name + '-target')
    New-Item -ItemType Directory -Path (Join-Path $master 'kaizen_components') -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $master 'extension') -Force | Out-Null
    New-Item -ItemType Directory -Path $target -Force | Out-Null
    Write-Utf8NoBom -Path (Join-Path $master 'kaizen.py') -Content "# shared $Name`n"
    $package = [ordered]@{ publisher = 'agent-kaizen'; name = ('controller-' + $Name); displayName = ('Master ' + $Name); version = '1.0.0' }
    Write-Utf8NoBom -Path (Join-Path $master 'extension\package.json') -Content (($package | ConvertTo-Json) + [Environment]::NewLine)
    $null = New-AkLink -Target (Join-Path $master 'kaizen.py') -LinkPath (Join-Path $target 'kaizen.py')
    $null = New-AkLink -Target (Join-Path $master 'kaizen_components') -LinkPath (Join-Path $target 'kaizen_components')
    if ($WithExtensionLink) { $null = New-AkLink -Target (Join-Path $master 'extension') -LinkPath (Join-Path $target 'extension') }
    return [pscustomobject]@{ Master = $master; Target = $target }
}
function Set-AkCopyRequest { param([string] $Id, [string] $Display); $script:ExtensionMode = 'copy'; $script:ExtensionId = $Id; $script:ExtensionDisplayName = $Display }

$warm = New-AkManagedFixture -Name 'warm' -WithExtensionLink
$sentinels = @(
    (Join-Path $warm.Target 'AGENTS.md'),
    (Join-Path $warm.Target 'setup\custom.txt'),
    (Join-Path $warm.Target 'kaizen.cmd'),
    (Join-Path $warm.Target '_workspace\custom.code-workspace'),
    (Join-Path $warm.Target 'AI\db\kaizen.db'),
    (Join-Path $warm.Target '.agents\skills\custom.txt')
)
for ($index = 0; $index -lt $sentinels.Count; $index++) {
    New-Item -ItemType Directory -Path (Split-Path -Parent $sentinels[$index]) -Force | Out-Null
    Write-Utf8NoBom -Path $sentinels[$index] -Content ("sentinel-{0}`n" -f $index)
}
$before = @($sentinels | ForEach-Object { (Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash })
$script:SourceProject = $warm.Master
$script:DuplicateName = Split-Path -Leaf $warm.Target
$script:ExtensionMode = 'link'
Invoke-AkDuplication
$after = @($sentinels | ForEach-Object { (Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash })
$warmPreserved = (($before -join ',') -eq ($after -join ','))

$failure = New-AkManagedFixture -Name 'stagefail' -WithExtensionLink
Set-AkCopyRequest -Id 'copy.stagefail' -Display 'Copy Stage Failure'
$originalStage = ${function:New-AkExtensionCopyStage}
function New-AkExtensionCopyStage { throw '__AK_STAGE_FAILURE__' }
$stageFailureMessage = ''
try { Place-AkExtension -Master $failure.Master -Target $failure.Target } catch { $stageFailureMessage = $_.Exception.Message }
$stageFailurePreserved = (Test-AkExactLink -LinkPath (Join-Path $failure.Target 'extension') -Target (Join-Path $failure.Master 'extension'))
Set-Item -LiteralPath Function:\New-AkExtensionCopyStage -Value $originalStage

$wrong = New-AkManagedFixture -Name 'wrongrace' -WithExtensionLink
$wrongTarget = Join-Path $root 'wrong-extension'
New-Item -ItemType Directory -Path $wrongTarget -Force | Out-Null
Set-AkCopyRequest -Id 'copy.wrongrace' -Display 'Copy Wrong Race'
$script:OriginalStage = ${function:New-AkExtensionCopyStage}
$script:RaceWrongTarget = $wrongTarget
function New-AkExtensionCopyStage {
    param([string] $SourceExtension, [string] $TargetProject, [string] $Id, [string] $DisplayName)
    $stage = & $script:OriginalStage -SourceExtension $SourceExtension -TargetProject $TargetProject -Id $Id -DisplayName $DisplayName
    (Get-Item -LiteralPath (Join-Path $TargetProject 'extension') -Force).Delete()
    New-Item -ItemType Junction -Path (Join-Path $TargetProject 'extension') -Target $script:RaceWrongTarget | Out-Null
    return $stage
}
$wrongRaceMessage = ''
try { Place-AkExtension -Master $wrong.Master -Target $wrong.Target } catch { $wrongRaceMessage = $_.Exception.Message }
$wrongRaceUntouched = (Test-AkExactLink -LinkPath (Join-Path $wrong.Target 'extension') -Target $wrongTarget)
$wrongRaceStages = @(Get-ChildItem -LiteralPath $wrong.Target -Filter '.extension.ak-stage-*' -Force -ErrorAction SilentlyContinue).Count
Set-Item -LiteralPath Function:\New-AkExtensionCopyStage -Value $script:OriginalStage

$createRace = New-AkManagedFixture -Name 'createrace'
Set-AkCopyRequest -Id 'copy.createrace' -Display 'Copy Create Race'
$script:OriginalStage = ${function:New-AkExtensionCopyStage}
function New-AkExtensionCopyStage {
    param([string] $SourceExtension, [string] $TargetProject, [string] $Id, [string] $DisplayName)
    $stage = & $script:OriginalStage -SourceExtension $SourceExtension -TargetProject $TargetProject -Id $Id -DisplayName $DisplayName
    New-Item -ItemType Directory -Path (Join-Path $TargetProject 'extension') -Force | Out-Null
    Write-Utf8NoBom -Path (Join-Path $TargetProject 'extension\racer.txt') -Content "racer`n"
    return $stage
}
$createRaceMessage = ''
try { Place-AkExtension -Master $createRace.Master -Target $createRace.Target } catch { $createRaceMessage = $_.Exception.Message }
$createRaceUntouched = [bool](Test-Path -LiteralPath (Join-Path $createRace.Target 'extension\racer.txt'))
$createRaceStages = @(Get-ChildItem -LiteralPath $createRace.Target -Filter '.extension.ak-stage-*' -Force -ErrorAction SilentlyContinue).Count
Set-Item -LiteralPath Function:\New-AkExtensionCopyStage -Value $script:OriginalStage

$rollback = New-AkManagedFixture -Name 'rollback' -WithExtensionLink
Set-AkCopyRequest -Id 'copy.rollback' -Display 'Copy Rollback'
$originalCommit = ${function:Commit-AkExtensionStage}
function Commit-AkExtensionStage { throw '__AK_COMMIT_FAILURE__' }
$rollbackMessage = ''
try { Place-AkExtension -Master $rollback.Master -Target $rollback.Target } catch { $rollbackMessage = $_.Exception.Message }
$rollbackRestored = (Test-AkExactLink -LinkPath (Join-Path $rollback.Target 'extension') -Target (Join-Path $rollback.Master 'extension'))
$rollbackStages = @(Get-ChildItem -LiteralPath $rollback.Target -Filter '.extension.ak-stage-*' -Force -ErrorAction SilentlyContinue).Count
Set-Item -LiteralPath Function:\Commit-AkExtensionStage -Value $originalCommit

$converted = New-AkManagedFixture -Name 'converted' -WithExtensionLink
Set-AkCopyRequest -Id 'copy.converted' -Display 'Copy Converted'
Place-AkExtension -Master $converted.Master -Target $converted.Target
$convertedBackups = @(Get-ChildItem -LiteralPath $converted.Target -Filter '.extension.ak-link-*' -Force -ErrorAction SilentlyContinue)
$convertedBackupExact = ($convertedBackups.Count -eq 1) -and (Test-AkExactLink -LinkPath $convertedBackups[0].FullName -Target (Join-Path $converted.Master 'extension'))
$convertedIsCopy = -not ((Get-Item -LiteralPath (Join-Path $converted.Target 'extension') -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)
Place-AkExtension -Master $converted.Master -Target $converted.Target
$convertedWarmBackupCount = @(Get-ChildItem -LiteralPath $converted.Target -Filter '.extension.ak-link-*' -Force -ErrorAction SilentlyContinue).Count

$occupied = New-AkManagedFixture -Name 'occupied' -WithExtensionLink
Set-AkCopyRequest -Id 'copy.occupied' -Display 'Copy Occupied'
$originalCommit = ${function:Commit-AkExtensionStage}
function Commit-AkExtensionStage {
    param([string] $Stage, [string] $Destination)
    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    Write-Utf8NoBom -Path (Join-Path $Destination 'racer.txt') -Content "racer`n"
    throw '__AK_OCCUPIED_COMMIT_FAILURE__'
}
$occupiedMessage = ''
try { Place-AkExtension -Master $occupied.Master -Target $occupied.Target } catch { $occupiedMessage = $_.Exception.Message }
$occupiedRacerUntouched = ((Get-Content -LiteralPath (Join-Path $occupied.Target 'extension\racer.txt') -Raw) -eq "racer`n")
$occupiedBackups = @(Get-ChildItem -LiteralPath $occupied.Target -Filter '.extension.ak-link-*' -Force -ErrorAction SilentlyContinue)
$occupiedBackupExact = ($occupiedBackups.Count -eq 1) -and (Test-AkExactLink -LinkPath $occupiedBackups[0].FullName -Target (Join-Path $occupied.Master 'extension'))
$occupiedStages = @(Get-ChildItem -LiteralPath $occupied.Target -Filter '.extension.ak-stage-*' -Force -ErrorAction SilentlyContinue).Count
Set-Item -LiteralPath Function:\Commit-AkExtensionStage -Value $originalCommit

$mismatch = New-AkManagedFixture -Name 'mismatch' -WithExtensionLink
$mismatchExtension = Join-Path $mismatch.Target 'extension'
(Get-Item -LiteralPath $mismatchExtension -Force).Delete()
New-Item -ItemType Directory -Path $mismatchExtension | Out-Null
$mismatchMessage = ''
try { Move-AkExtensionLinkToQuarantine -LinkPath $mismatchExtension -Target (Join-Path $mismatch.Master 'extension') -TargetProject $mismatch.Target | Out-Null } catch { $mismatchMessage = $_.Exception.Message }
$mismatchRestored = (Test-Path -LiteralPath $mismatchExtension -PathType Container) -and -not (((Get-Item -LiteralPath $mismatchExtension -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)
$mismatchBackups = @(Get-ChildItem -LiteralPath $mismatch.Target -Filter '.extension.ak-link-*' -Force -ErrorAction SilentlyContinue).Count

$rootLink = New-AkManagedFixture -Name 'rootlink'
$outside = Join-Path $root 'outside-root'
Remove-Item -LiteralPath $rootLink.Target -Recurse -Force
New-Item -ItemType Directory -Path $outside -Force | Out-Null
Write-Utf8NoBom -Path (Join-Path $outside 'sentinel.txt') -Content "outside`n"
New-Item -ItemType Junction -Path $rootLink.Target -Target $outside | Out-Null
$script:ExtensionMode = 'link'
$rootLinkPlan = Resolve-AkDuplicationPlan -Source $rootLink.Master -Target $rootLink.Target
$rootLinkUntouched = ((Get-Content -LiteralPath (Join-Path $outside 'sentinel.txt') -Raw) -eq "outside`n") -and -not (Test-Path -LiteralPath (Join-Path $outside 'extension'))

$collision = New-AkManagedFixture -Name 'collision'
$peer = Join-Path $root 'collision-peer\extension'
New-Item -ItemType Directory -Path $peer -Force | Out-Null
Set-AkCopyRequest -Id 'copy.collision' -Display 'Copy Collision'
$peerPackage = [ordered]@{ publisher = 'copy'; name = 'collision'; displayName = 'Different Display'; version = '1.0.0' }
Write-Utf8NoBom -Path (Join-Path $peer 'package.json') -Content (($peerPackage | ConvertTo-Json) + [Environment]::NewLine)
$idCollision = Resolve-AkDuplicationPlan -Source $collision.Master -Target $collision.Target
$peerPackage.publisher = 'other'; $peerPackage.name = 'identity'; $peerPackage.displayName = 'copy collision'
Write-Utf8NoBom -Path (Join-Path $peer 'package.json') -Content (($peerPackage | ConvertTo-Json) + [Environment]::NewLine)
$displayCollision = Resolve-AkDuplicationPlan -Source $collision.Master -Target $collision.Target

$report = [ordered]@{
    warmPreserved = $warmPreserved
    stageFailurePreserved = $stageFailurePreserved
    stageFailureMessage = $stageFailureMessage
    wrongRaceUntouched = $wrongRaceUntouched
    wrongRaceStages = $wrongRaceStages
    wrongRaceMessage = $wrongRaceMessage
    createRaceUntouched = $createRaceUntouched
    createRaceStages = $createRaceStages
    createRaceMessage = $createRaceMessage
    rollbackRestored = $rollbackRestored
    rollbackStages = $rollbackStages
    rollbackMessage = $rollbackMessage
    convertedIsCopy = $convertedIsCopy
    convertedBackupExact = $convertedBackupExact
    convertedWarmBackupCount = $convertedWarmBackupCount
    occupiedMessage = $occupiedMessage
    occupiedRacerUntouched = $occupiedRacerUntouched
    occupiedBackupExact = $occupiedBackupExact
    occupiedStages = $occupiedStages
    mismatchMessage = $mismatchMessage
    mismatchRestored = $mismatchRestored
    mismatchBackups = $mismatchBackups
    rootLinkAction = $rootLinkPlan.Action
    rootLinkUntouched = $rootLinkUntouched
    idCollisionAction = $idCollision.Action
    idCollisionReason = $idCollision.Reason
    displayCollisionAction = $displayCollision.Action
    displayCollisionReason = $displayCollision.Reason
}
Write-Output ('__AK_STATE_MACHINE_REPORT__:' + ($report | ConvertTo-Json -Compress))
exit 0
'''
        result = self._run_harness(body, env={"AK_TEST_ROOT": str(self.root / "state-machine")}, timeout=90)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        marker = "__AK_STATE_MACHINE_REPORT__:"
        line = next((entry for entry in result.stdout.splitlines() if entry.startswith(marker)), "")
        self.assertTrue(line, result.stdout + result.stderr)
        report = json.loads(line[len(marker):])
        self.assertTrue(report["warmPreserved"], report)
        self.assertTrue(report["stageFailurePreserved"], report)
        self.assertIn("__AK_STAGE_FAILURE__", report["stageFailureMessage"])
        self.assertTrue(report["wrongRaceUntouched"], report)
        self.assertEqual(report["wrongRaceStages"], 0, report)
        self.assertIn("binding changed", report["wrongRaceMessage"])
        self.assertTrue(report["createRaceUntouched"], report)
        self.assertEqual(report["createRaceStages"], 0, report)
        self.assertIn("binding changed", report["createRaceMessage"])
        self.assertTrue(report["rollbackRestored"], report)
        self.assertEqual(report["rollbackStages"], 0, report)
        self.assertIn("exact master link was restored", report["rollbackMessage"])
        self.assertTrue(report["convertedIsCopy"], report)
        self.assertTrue(report["convertedBackupExact"], report)
        self.assertEqual(report["convertedWarmBackupCount"], 1, report)
        self.assertIn("RECOVERY REQUIRED", report["occupiedMessage"])
        self.assertIn("destination is occupied", report["occupiedMessage"])
        self.assertTrue(report["occupiedRacerUntouched"], report)
        self.assertTrue(report["occupiedBackupExact"], report)
        self.assertEqual(report["occupiedStages"], 0, report)
        self.assertIn("binding changed during quarantine", report["mismatchMessage"])
        self.assertTrue(report["mismatchRestored"], report)
        self.assertEqual(report["mismatchBackups"], 0, report)
        self.assertEqual(report["rootLinkAction"], "DENY_PROJECT_FOREIGN", report)
        self.assertTrue(report["rootLinkUntouched"], report)
        self.assertEqual(report["idCollisionAction"], "DENY_COPY_IDENTITY", report)
        self.assertIn("ID collides", report["idCollisionReason"])
        self.assertEqual(report["displayCollisionAction"], "DENY_COPY_IDENTITY", report)
        self.assertIn("display name collides", report["displayCollisionReason"])

    def test_renamed_master_discovery_includes_dot_children_and_denies_ambiguity(self) -> None:
        body = r'''
$script:DevRoot = $env:AK_TEST_ROOT
$script:RepoPath = Join-Path $script:DevRoot 'agent-kaizen'
function New-AkSourceCandidate {
    param([string] $Name)
    $path = Join-Path $script:DevRoot $Name
    New-Item -ItemType Directory -Path (Join-Path $path '.git') -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $path 'kaizen_components') -Force | Out-Null
    Write-Utf8NoBom -Path (Join-Path $path 'kaizen.py') -Content "# candidate`n"
    return $path
}
$renamed = New-AkSourceCandidate -Name '.renamed-master'
$discovered = Get-AkExistingProject
$ambiguous = ''
$null = New-AkSourceCandidate -Name 'other-master'
try { $null = Get-AkExistingProject } catch { $ambiguous = $_.Exception.Message }
$report = [ordered]@{ discovered = $discovered; renamed = $renamed; ambiguous = $ambiguous }
Write-Output ('__AK_DISCOVERY_REPORT__:' + ($report | ConvertTo-Json -Compress))
exit 0
'''
        result = self._run_harness(body, env={"AK_TEST_ROOT": str(self.root / "renamed-discovery")})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        marker = "__AK_DISCOVERY_REPORT__:"
        line = next((entry for entry in result.stdout.splitlines() if entry.startswith(marker)), "")
        self.assertTrue(line, result.stdout + result.stderr)
        report = json.loads(line[len(marker):])
        self.assertEqual(os.path.normcase(report["discovered"]), os.path.normcase(report["renamed"]))
        self.assertIn("Multiple eligible Agent Kaizen master projects", report["ambiguous"])

    def test_noninteractive_duplicate_confirmation_requires_explicit_assume_yes(self) -> None:
        body = r'''
$script:DuplicateMode = $true
$script:DuplicationPlan = [pscustomobject]@{ Action = 'CREATE_LINK'; Reason = '' }
function Show-AkPlan { Write-Output '__AK_PLAN_SHOWN__' }
$outcome = 'accepted'
try { Confirm-AkInstallPlan } catch { $outcome = $_.Exception.Message }
Write-Output ('__AK_CONFIRM_OUTCOME__:' + $outcome)
exit 0
'''
        denied = self._run_harness(body)
        self.assertEqual(denied.returncode, 0, denied.stdout + denied.stderr)
        self.assertIn("__AK_PLAN_SHOWN__", denied.stdout)
        self.assertIn("Non-interactive duplication apply requires explicit -AssumeYes", denied.stdout)
        accepted = self._run_harness(body, extra_args=["-AssumeYes"])
        self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)
        self.assertIn("__AK_CONFIRM_OUTCOME__:accepted", accepted.stdout)
