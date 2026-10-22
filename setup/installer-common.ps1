#Requires -Version 5.1
<#
  Shared installer helpers for Agent Kaizen setup scripts.

  Keep this file Windows PowerShell 5.1-compatible. The one-file Windows
  bootstrapper embeds its own copy of the core runner so it can still be
  downloaded and executed alone; repo-local optional setup scripts dot-source
  this helper.
#>

$script:AkInstallerName = 'Agent Kaizen setup'
$script:AkRepoRoot = ''
$script:AkDevRoot = ''
$script:AkLogRoot = ''
$script:AkStatePath = ''
$script:AkSteps = @()
$script:AkStepIndex = @{}
$script:AkStepRecords = New-Object 'System.Collections.Generic.List[object]'
$script:AkCurrentStep = 0
$script:AkCurrentStepName = ''
$script:AkCommandCounter = 0
$script:AkPlanOnly = $false
$script:AkNoProgressHeader = $false
$script:AkNoNetwork = $false
$script:AkNoExternalActions = $false
$script:AkNoUserEnvWrites = $false
$script:AkAssumeYes = $false
$script:AkNoInput = $false
$script:AkSelfTest = $false

function Resolve-AkFullPath {
    param([string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path)) { return '' }
    return [System.IO.Path]::GetFullPath($Path)
}

function Resolve-AkDevRoot {
    # Resolution precedence is explicit DevRoot, DEVROOT, then repo parent; an implicit system-drive parent is denied.
    param(
        [string]$DevRoot,
        [Parameter(Mandatory=$true)][string]$RepoRoot,
        [switch]$NoInput
    )
    if (-not [string]::IsNullOrWhiteSpace($DevRoot)) {
        return (Resolve-AkFullPath $DevRoot)
    }
    if (-not [string]::IsNullOrWhiteSpace($env:DEVROOT)) {
        return (Resolve-AkFullPath $env:DEVROOT)
    }
    $candidate = Resolve-AkFullPath (Split-Path -Parent $RepoRoot)
    $root = [System.IO.Path]::GetPathRoot($candidate)
    $systemDrive = if ([string]::IsNullOrWhiteSpace($env:SystemDrive)) { 'C:' } else { $env:SystemDrive }
    if ($root -and $root.TrimEnd('\') -ieq $systemDrive.TrimEnd('\')) {
        throw (New-AkLanguageError -Key 'common.installer_common.message_001')
    }
    return $candidate
}

function New-AkDirectory {
    param([Parameter(Mandatory=$true)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

function Write-AkFileUtf8NoBom {
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [Parameter(Mandatory=$true)][string]$Text
    )
    $parent = Split-Path -Parent $Path
    if (-not [string]::IsNullOrWhiteSpace($parent)) { New-AkDirectory $parent }
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Text, $utf8)
}

function Format-AkBytes {
    param([Nullable[Int64]]$Bytes)
    if ($null -eq $Bytes) { return (Get-AkWord -Key 'common.bytes_unknown') }
    $b = [double]$Bytes
    if ($b -ge 1GB) { return ('{0:N2} GB' -f ($b / 1GB)) }
    if ($b -ge 1MB) { return ('{0:N1} MB' -f ($b / 1MB)) }
    if ($b -ge 1KB) { return ('{0:N0} KB' -f ($b / 1KB)) }
    return ('{0:N0} B' -f $b)
}

function Get-AkConsoleWidth {
    try {
        $w = $Host.UI.RawUI.WindowSize.Width
        if ($w -lt 60) { return 60 }
        return $w
    } catch {
        return 100
    }
}

function Fit-AkLine {
    param([string]$Text)
    $max = [Math]::Max(20, (Get-AkConsoleWidth) - 1)
    if ($null -eq $Text) { $Text = '' }
    if ($Text.Length -gt $max) { return $Text.Substring(0, $max) }
    return $Text.PadRight($max)
}

function Get-AkSafeTail {
    # Read at most the last MaxLines through a shared-read handle; missing files, errors, and nonpositive limits return empty.
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [int]$MaxLines = 8
    )
    if ($MaxLines -le 0 -or -not (Test-Path -LiteralPath $Path)) { return @() }
    try {
        $fs = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
        try {
            $sr = New-Object System.IO.StreamReader($fs)
            try {
                $lines = New-Object 'System.Collections.Generic.List[string]'
                while (-not $sr.EndOfStream) { [void]$lines.Add($sr.ReadLine()) }
                $arr = @($lines.ToArray())
                if ($arr.Count -le $MaxLines) { return $arr }
                return @($arr[($arr.Count - $MaxLines)..($arr.Count - 1)])
            } finally { $sr.Dispose() }
        } finally { $fs.Dispose() }
    } catch {
        return @()
    }
}

function Initialize-AkInstaller {
    param(
        [Parameter(Mandatory=$true)][string]$Name,
        [string]$NameKey,
        [Parameter(Mandatory=$true)][string]$RepoRoot,
        [Parameter(Mandatory=$true)][string]$DevRoot,
        [object[]]$Steps,
        [switch]$PlanOnly,
        [switch]$NoProgressHeader,
        [switch]$NoNetwork,
        [switch]$NoExternalActions,
        [switch]$NoUserEnvWrites,
        [switch]$AssumeYes,
        [switch]$NoInput,
        [switch]$SelfTest
    )
    $script:AkInstallerName = $Name
    $script:AkInstallerNameKey = $NameKey
    $script:AkRepoRoot = Resolve-AkFullPath $RepoRoot
    $script:AkDevRoot = Resolve-AkFullPath $DevRoot
    $script:AkPlanOnly = [bool]$PlanOnly
    $script:AkNoProgressHeader = [bool]$NoProgressHeader
    $script:AkNoNetwork = [bool]$NoNetwork
    $script:AkNoExternalActions = [bool]$NoExternalActions
    $script:AkNoUserEnvWrites = [bool]$NoUserEnvWrites
    $script:AkAssumeYes = [bool]$AssumeYes
    $script:AkNoInput = [bool]$NoInput
    $script:AkSelfTest = [bool]$SelfTest
    $script:AkLogRoot = Join-Path $script:AkRepoRoot 'setup\logs'
    $script:AkStatePath = Join-Path $script:AkRepoRoot 'setup\state\setup-state.json'
    $script:AkSteps = @($Steps)
    $script:AkStepIndex = @{}
    for ($i = 0; $i -lt $script:AkSteps.Count; $i++) {
        $script:AkStepIndex[[string]$script:AkSteps[$i].Id] = ($i + 1)
    }
    if (-not ($script:AkPlanOnly -or $script:AkSelfTest)) {
        New-AkDirectory $script:AkLogRoot
    }
}

function Show-AkPlan {
    Write-Host ''
    Write-Host (Get-AkDeclaredText -Key $script:AkInstallerNameKey -Canonical $script:AkInstallerName) -ForegroundColor White
    Write-Host ((Get-AkWord -Key 'common.installer_common.message_002') -f $script:AkRepoRoot)
    Write-Host ((Get-AkWord -Key 'common.installer_common.message_003') -f $script:AkDevRoot)
    Write-Host ((Get-AkWord -Key 'common.installer_common.message_004') -f $script:AkLogRoot)
    Write-Host ''
    Write-Host (Get-AkWord -Key 'common.installer_common.message_005') -ForegroundColor Cyan
    $total = [Math]::Max(1, $script:AkSteps.Count)
    for ($i = 0; $i -lt $script:AkSteps.Count; $i++) {
        $from = [int][Math]::Floor(($i / [double]$total) * 100)
        $to = [int][Math]::Floor((($i + 1) / [double]$total) * 100)
        Write-Host ('{0,2}. {1,-58} {2,3}% -> {3,3}%' -f ($i + 1), (Get-AkStepText -Steps $script:AkSteps -Id $script:AkSteps[$i].Id -Canonical $script:AkSteps[$i].Name), $from, $to)
    }
}

function Get-AkPlanSnapshot {
    $items = New-Object 'System.Collections.Generic.List[object]'
    for ($i = 0; $i -lt $script:AkSteps.Count; $i++) {
        [void]$items.Add([ordered]@{
            index = $i + 1
            id = [string]$script:AkSteps[$i].Id
            name = [string]$script:AkSteps[$i].Name
        })
    }
    return [ordered]@{
        generatedAt = (Get-Date).ToString('s')
        installer = $script:AkInstallerName
        repoRoot = $script:AkRepoRoot
        devRoot = $script:AkDevRoot
        logRoot = $script:AkLogRoot
        planOnly = [bool]$script:AkPlanOnly
        selfTest = [bool]$script:AkSelfTest
        safety = [ordered]@{
            noNetwork = [bool]$script:AkNoNetwork
            noExternalActions = [bool]$script:AkNoExternalActions
            noUserEnvWrites = [bool]$script:AkNoUserEnvWrites
            noInput = [bool]$script:AkNoInput
        }
        steps = @($items.ToArray())
    }
}

function Write-AkPlanJson {
    param([Parameter(Mandatory=$true)][string]$Path)
    $json = [string]((Get-AkPlanSnapshot) | ConvertTo-Json -Depth 8)
    Write-AkFileUtf8NoBom -Path $Path -Text $json
    Write-Host ((Get-AkWord -Key 'common.installer_common.message_006') -f $Path) -ForegroundColor Green
}

function Save-AkState {
    if ($script:AkPlanOnly -or $script:AkSelfTest) { return }
    try {
        $state = [ordered]@{
            installer = $script:AkInstallerName
            lastRun = (Get-Date).ToString('s')
            repoRoot = $script:AkRepoRoot
            devRoot = $script:AkDevRoot
            logRoot = $script:AkLogRoot
            steps = @($script:AkStepRecords.ToArray())
        }
        $json = [string]($state | ConvertTo-Json -Depth 8)
        Write-AkFileUtf8NoBom -Path $script:AkStatePath -Text $json
    } catch {
        Write-Warning ((Get-AkWord -Key 'common.installer_common.message_007') -f (Get-AkErrorText $_.Exception))
    }
}

function Write-AkProgress {
    param(
        [int]$Completed,
        [int]$StepNumber,
        [string]$StepName,
        [string]$Status
    )
    if ($script:AkNoProgressHeader) { return }
    $total = [Math]::Max(1, $script:AkSteps.Count)
    $pct = [int][Math]::Floor(([Math]::Max(0, [Math]::Min($total, $Completed)) / [double]$total) * 100)
    Write-Host ('[{0,3}%] [{1}/{2}] {3}: {4}' -f $pct, $StepNumber, $total, (Get-AkStatusText $Status), $StepName) -ForegroundColor Cyan
}

function Invoke-AkStep {
    # Run and record one numbered step, honoring plan/self-test gates and rethrowing failures after state persistence.
    param(
        [Parameter(Mandatory=$true)][string]$Id,
        [Parameter(Mandatory=$true)][string]$Name,
        [Parameter(Mandatory=$true)][scriptblock]$ScriptBlock
    )
    $stepNo = if ($script:AkStepIndex.ContainsKey($Id)) { [int]$script:AkStepIndex[$Id] } else { $script:AkCurrentStep + 1 }
    if ($script:AkSteps.Count -gt 0) { $stepNo = [Math]::Min($script:AkSteps.Count, $stepNo) }
    $script:AkCurrentStep = $stepNo
    $script:AkCurrentStepName = $Name
    $displayName = Get-AkStepText -Steps $script:AkSteps -Id $Id -Canonical $Name
    $before = [Math]::Max(0, $stepNo - 1)
    $start = Get-Date
    Write-AkProgress -Completed $before -StepNumber $stepNo -StepName $displayName -Status 'working'
    Write-Host ''
    Write-Host ('=== [{0}/{1}] {2} ===' -f $stepNo, [Math]::Max(1, $script:AkSteps.Count), $displayName) -ForegroundColor White
    try {
        if ($script:AkPlanOnly) {
            Write-Host (Get-AkWord -Key 'common.installer_common.message_008') -ForegroundColor DarkGray
            $status = 'PLAN'
            $reason = ''
        } elseif ($script:AkSelfTest) {
            Write-Host (Get-AkWord -Key 'common.installer_common.message_009') -ForegroundColor DarkGray
            $status = 'SELFTEST'
            $reason = ''
        } else {
            & $ScriptBlock
            $status = 'OK'
            $reason = ''
        }
    } catch {
        $status = 'FAILED'
        $reason = $_.Exception.Message
        Write-Host ((Get-AkWord -Key 'common.installer_common.message_010') -f (Get-AkErrorText $_.Exception)) -ForegroundColor Red
        throw
    } finally {
        $elapsed = (Get-Date) - $start
        [void]$script:AkStepRecords.Add([ordered]@{
            id = $Id
            name = $Name
            status = $status
            elapsedSeconds = [Math]::Round($elapsed.TotalSeconds, 1)
            reason = $reason
        })
        Save-AkState
        $done = if ($status -eq 'FAILED') { $before } else { $stepNo }
        Write-AkProgress -Completed $done -StepNumber $stepNo -StepName $displayName -Status $status
    }
}

function Assert-AkExternalAllowed {
    param([object]$Display)
    if ($script:AkNoExternalActions -or $script:AkPlanOnly -or $script:AkSelfTest) {
        throw (New-AkLanguageError -Key 'common.installer_common.message_011' -Values @($Display))
    }
}

function Assert-AkNetworkAllowed {
    param([object]$Uri)
    if ($script:AkNoNetwork -or $script:AkPlanOnly -or $script:AkSelfTest) {
        throw (New-AkLanguageError -Key 'common.installer_common.message_012' -Values @($Uri))
    }
}

function Get-AkCommandLogPath {
    param([Parameter(Mandatory=$true)][string]$Exe)
    New-AkDirectory $script:AkLogRoot
    $script:AkCommandCounter += 1
    $leaf = [System.IO.Path]::GetFileNameWithoutExtension($Exe)
    if ([string]::IsNullOrWhiteSpace($leaf)) { $leaf = 'command' }
    $leaf = ($leaf -replace '[^A-Za-z0-9_.-]', '_')
    $name = 'command-{0}-{1:000}-{2}.log' -f (Get-Date -Format 'yyyyMMdd-HHmmss'), $script:AkCommandCounter, $leaf
    return (Join-Path $script:AkLogRoot $name)
}

function Write-AkCommandDashboard {
    param(
        [string]$Display,
        [string]$LogPath,
        [TimeSpan]$Elapsed,
        [string]$Spinner,
        [string]$Status,
        [string]$Note
    )
    if ($script:AkNoProgressHeader) { return }
    $completed = [Math]::Max(0, $script:AkCurrentStep - 1)
    $total = [Math]::Max(1, $script:AkSteps.Count)
    $pct = [int][Math]::Floor(($completed / [double]$total) * 100)
    $elapsedText = '{0:00}:{1:00}:{2:00}' -f [int]$Elapsed.TotalHours, $Elapsed.Minutes, $Elapsed.Seconds
    Write-Host (Fit-AkLine ((Get-AkWord -Key 'common.installer_common.extra_004') -f $pct, $script:AkCurrentStep, $total, (Get-AkStatusText $Status))) -ForegroundColor Cyan
    Write-Host (Fit-AkLine ((Get-AkWord -Key 'common.dashboard.active') -f $Spinner, $elapsedText, $Display)) -ForegroundColor Yellow
    Write-Host (Fit-AkLine ((Get-AkWord -Key 'common.dashboard.log') -f $LogPath)) -ForegroundColor DarkGray
    if (-not [string]::IsNullOrWhiteSpace($Note)) { Write-Host (Fit-AkLine ((Get-AkWord -Key 'common.dashboard.note') -f $Note)) -ForegroundColor DarkYellow }
    if (Test-Path -LiteralPath $LogPath) {
        $item = Get-Item -LiteralPath $LogPath -ErrorAction SilentlyContinue
        if ($item) { Write-Host (Fit-AkLine ((Get-AkWord -Key 'common.installer_common.extra_005') -f (Format-AkBytes $item.Length), $item.LastWriteTime.ToString('HH:mm:ss'))) -ForegroundColor DarkYellow }
    }
    Write-Host ''
    Write-Host (Get-AkWord -Key 'common.installer_common.message_013') -ForegroundColor DarkCyan
    foreach ($line in (Get-AkSafeTail -Path $LogPath -MaxLines 8)) {
        if (-not [string]::IsNullOrWhiteSpace($line)) { Write-Host (Fit-AkLine ('  ' + $line)) -ForegroundColor DarkGray }
    }
}

function Invoke-AkNative {
    # Run a native executable in a background job, stream output to its log, and throw on nonzero unless IgnoreExitCode.
    param(
        [Parameter(Mandatory=$true)][string]$Exe,
        [string[]]$Arguments = @(),
        [string]$ActivityNote = '',
        [string]$WorkingDirectory = '',
        [switch]$IgnoreExitCode
    )
    $display = $Exe
    if ($Arguments.Count -gt 0) {
        $displayArguments = $Arguments | ForEach-Object { if ($_ -match '[\s"]') { '"' + $_.Replace('"', '\"') + '"' } else { $_ } }
        $display = "$Exe $($displayArguments -join ' ')"
    }
    Assert-AkExternalAllowed $display

    $log = Get-AkCommandLogPath $Exe
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($log, "COMMAND: $display`r`nSTARTED: $((Get-Date).ToString('s'))`r`n", $utf8)
    if (-not [string]::IsNullOrWhiteSpace($WorkingDirectory)) {
        Add-Content -LiteralPath $log -Value ("WORKDIR: {0}" -f $WorkingDirectory) -Encoding UTF8
    }
    $exitFile = "$log.exit"
    Remove-Item -LiteralPath $exitFile -Force -ErrorAction SilentlyContinue

    $job = $null
    $exitCode = $null
    try {
        $job = Start-Job -ScriptBlock {
            param([string]$JobExe, [string[]]$JobArguments, [string]$JobLog, [string]$JobExitFile, [string]$JobWorkingDirectory)
            $ErrorActionPreference = 'Continue'
            try {
                if (-not [string]::IsNullOrWhiteSpace($JobWorkingDirectory)) { Set-Location -LiteralPath $JobWorkingDirectory }
                & $JobExe @JobArguments 2>&1 | ForEach-Object {
                    try { Add-Content -LiteralPath $JobLog -Value ($_.ToString()) -Encoding UTF8 } catch {}
                }
                $ec = $LASTEXITCODE
                if ($null -eq $ec) { $ec = 9999 }
            } catch {
                try { Add-Content -LiteralPath $JobLog -Value ('ERROR: ' + $_.Exception.Message) -Encoding UTF8 } catch {}
                $ec = 1
            }
            try { Add-Content -LiteralPath $JobLog -Value "`r`nFINISHED: $((Get-Date).ToString('s'))`r`nEXIT CODE: $ec" -Encoding UTF8 } catch {}
            try { Set-Content -LiteralPath $JobExitFile -Value ([string]$ec) -Encoding ASCII } catch {}
        } -ArgumentList $Exe, ([string[]]$Arguments), $log, $exitFile, $WorkingDirectory

        $frames = @('|','/','-','\')
        $tick = 0
        $start = Get-Date
        while ((Get-Job -Id $job.Id).State -eq 'Running') {
            $elapsed = (Get-Date) - $start
            if ($elapsed.TotalMilliseconds -ge 700) {
                Write-AkCommandDashboard -Display $display -LogPath $log -Elapsed $elapsed -Spinner $frames[$tick % $frames.Count] -Status 'RUNNING' -Note $ActivityNote
                Start-Sleep -Seconds 1
                $tick += 1
            } else {
                Start-Sleep -Milliseconds 100
            }
        }
        Wait-Job -Job $job | Out-Null
        Receive-Job -Job $job -ErrorAction SilentlyContinue | Out-Null
        Remove-Job -Job $job -Force -ErrorAction SilentlyContinue
        $job = $null

        if (Test-Path -LiteralPath $exitFile) {
            try {
                $exitText = Get-Content -LiteralPath $exitFile -ErrorAction Stop | Select-Object -First 1
                if ($null -ne $exitText -and -not [string]::IsNullOrWhiteSpace([string]$exitText)) { $exitCode = [int]$exitText.Trim() }
            } catch {}
        }
        if ($null -eq $exitCode) {
            try {
                $exitMatch = Get-AkSafeTail -Path $log -MaxLines 20 | Select-String -Pattern '^EXIT CODE:\s*(-?\d+)\s*$' | Select-Object -Last 1
                if ($null -ne $exitMatch) { $exitCode = [int]$exitMatch.Matches[0].Groups[1].Value }
            } catch {}
        }
        if ($null -eq $exitCode) { $exitCode = 1 }
        $status = if ($exitCode -eq 0) { 'COMPLETE' } else { 'FAILED' }
        Write-AkCommandDashboard -Display $display -LogPath $log -Elapsed ((Get-Date) - $start) -Spinner '*' -Status $status -Note $ActivityNote
        if ($exitCode -ne 0) {
            Write-Host ((Get-AkWord -Key 'common.installer_common.message_014') -f $exitCode, $log) -ForegroundColor Red
            foreach ($line in (Get-AkSafeTail -Path $log -MaxLines 12)) { Write-Host ('  ' + $line) -ForegroundColor DarkGray }
            if (-not $IgnoreExitCode) { throw (New-AkLanguageError -Key 'common.installer_common.message_015' -Values @("${exitCode}"; "$display")) }
        }
        return $exitCode
    } finally {
        if ($null -ne $job) {
            try { Stop-Job -Job $job -ErrorAction SilentlyContinue | Out-Null } catch {}
            try { Remove-Job -Job $job -Force -ErrorAction SilentlyContinue } catch {}
        }
        try { Remove-Item -LiteralPath $exitFile -Force -ErrorAction SilentlyContinue } catch {}
    }
}

. (Join-Path $PSScriptRoot 'installer-common-windows\network.ps1')

function Resolve-AkPythonExe {
    # Resolve explicit input, shared venv, python, then py; explicit non-path command names are trusted for PATH lookup by the caller.
    param(
        [string]$PythonExe,
        [Parameter(Mandatory=$true)][string]$DevRoot,
        [switch]$RequireShared
    )
    if (-not [string]::IsNullOrWhiteSpace($PythonExe)) {
        if (Test-Path -LiteralPath $PythonExe) { return (Resolve-AkFullPath $PythonExe) }
        return $PythonExe
    }
    $winShared = Join-Path $DevRoot 'Python\venvs\kaizen\Scripts\python.exe'
    if (Test-Path -LiteralPath $winShared) { return $winShared }
    if ($RequireShared) { throw (New-AkLanguageError -Key 'common.installer_common.message_016' -Values @("$winShared")) }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $cmd = Get-Command py -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw (New-AkLanguageError -Key 'common.installer_common.message_017')
}
