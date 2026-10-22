# Bounded Windows installer functions: context ui.

function Test-AkCanPrompt {
    if ($NoPrompt -or $AssumeYes -or $PlanOnly -or $ListSteps -or $SelfTest -or -not [Environment]::UserInteractive) { return $false }
    try {
        if ([Console]::IsInputRedirected) { return $false }
        $null = $Host.UI.RawUI
    } catch {
        return $false
    }
    return $true
}

function Read-AkDevRootMenu {
    while ($true) {
        $dAvailable = Test-Path -LiteralPath 'D:\'
        Write-Host ''
        Write-Host (Get-AkWord -Key 'windows.context_ui.message_001')
        if ($dAvailable) {
            Write-Host (Get-AkWord -Key 'windows.context_ui.message_002')
        } else {
            Write-Host (Get-AkWord -Key 'windows.context_ui.message_003')
        }
        Write-Host '  2) C:\dev'
        Write-Host (Get-AkWord -Key 'windows.context_ui.message_005')
        $choice = Read-Host 'DEVROOT [1/2/3]'
        if ([string]::IsNullOrWhiteSpace($choice)) {
            if ($dAvailable) {
                $choice = '1'
            } else {
                Write-Warn (Get-AkWord -Key 'windows.context_ui.message_007')
                continue
            }
        }

        $candidate = $null
        switch ($choice.Trim()) {
            '1' {
                if (-not $dAvailable) {
                    Write-Warn (Get-AkWord -Key 'windows.context_ui.message_008')
                    continue
                }
                $candidate = 'D:\dev'
            }
            '2' { $candidate = 'C:\dev' }
            '3' {
                $answer = Read-Host (Get-AkWord -Key 'windows.context_ui.message_009')
                if ([string]::IsNullOrWhiteSpace($answer)) {
                    Write-Warn (Get-AkWord -Key 'windows.context_ui.message_010')
                    continue
                }
                $candidate = $answer
            }
            default {
                Write-Warn (Get-AkWord -Key 'windows.context_ui.message_011')
                continue
            }
        }

        try {
            $validated = Resolve-AkValidatedDevRoot $candidate
        } catch {
            Write-Warn (Get-AkErrorText $_.Exception)
            continue
        }

        if ($AssumeYes) { return $validated }
        Write-Host ''
        Write-Host ((Get-AkWord -Key 'windows.context_ui.message_012') -f $validated)
        $confirm = Read-Host (Get-AkWord -Key 'windows.context_ui.message_013')
        if ([string]::IsNullOrWhiteSpace($confirm) -or (Test-AkYesAnswer $confirm)) {
            return $validated
        }
        if ($confirm -match '^[Nn]([Oo])?$') {
            continue
        }
        Write-Warn (Get-AkWord -Key 'windows.context_ui.message_014')
    }
}

function Resolve-AkDevRoot {
    if ($script:RequestedDevRoot) {
        return (Resolve-AkValidatedDevRoot $script:RequestedDevRoot)
    }
    if ($env:DEVROOT) {
        return (Resolve-AkValidatedDevRoot $env:DEVROOT)
    }

    if ($ListSteps -or $PlanOnly -or $SelfTest) {
        return 'D:\dev'
    }

    if ($NoPrompt) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_015')
    }
    if ($AssumeYes) {
        if (Test-Path -LiteralPath 'D:\') {
            return (Resolve-AkValidatedDevRoot 'D:\dev')
        }
        throw (New-AkLanguageError -Key 'windows.context_ui.message_016')
    }

    if (-not (Test-AkCanPrompt)) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_017')
    }
    return (Read-AkDevRootMenu)
}

function Set-AkSetupRoots {
    # Keep installer logs, state, and downloads in the git-ignored setup folders of the Agent Kaizen checkout this run serves.
    param([Parameter(Mandatory)][string] $ToolRoot)
    $script:KaizenRoot = $ToolRoot
    $script:WorkRoot = Join-Path $ToolRoot 'setup'
    $script:LogRoot = Join-Path $script:WorkRoot 'logs'
    $script:StatePath = Join-Path $script:WorkRoot 'state\setup-state.json'
}

function Initialize-AkContext {
    if ([string]::IsNullOrWhiteSpace($RepoName) -or $RepoName -notmatch '^[A-Za-z0-9._-]+$' -or $RepoName -match '^\.+$') {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_018' -Values @("$RepoName"))
    }
    if (-not [string]::IsNullOrWhiteSpace($NewVenv) -and ($NewVenv -notmatch '^[A-Za-z0-9._-]+$' -or $NewVenv -match '^\.+$')) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_019' -Values @("$NewVenv"))
    }
    if (-not [string]::IsNullOrWhiteSpace($Duplicate) -and ($Duplicate -notmatch '^[A-Za-z0-9._-]+$' -or $Duplicate -match '^\.+$')) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_020' -Values @("$Duplicate"))
    }
    if (-not $Ref -and $env:AK_REF) {
        $script:Ref = $env:AK_REF
    }

    $script:DevRoot = Resolve-AkDevRoot
    $explicitNonInteractive = $NoPrompt -or $AssumeYes -or $PlanOnly -or $ListSteps -or $SelfTest
    if (-not $explicitNonInteractive -and -not (Test-AkCanPrompt)) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_021')
    }
    $script:RepoPath = Resolve-AkFullPath (Join-Path $script:DevRoot $RepoName)
    if (-not (Test-AkPathUnder -Path $script:RepoPath -Parent $script:DevRoot) -or $script:RepoPath.Equals($script:DevRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_022' -Values @("$script:RepoPath"))
    }
    $script:VenvRoot = Join-Path $script:DevRoot 'Python\venvs\kaizen'
    $script:VenvPython = Join-Path $script:VenvRoot 'Scripts\python.exe'
    $script:PythonBaseDir = Join-Path $script:DevRoot 'Python\Python312'
    $script:GitRoot = Join-Path $script:DevRoot 'Git'
    $script:GhRoot = Join-Path $script:DevRoot 'GitHubCLI'
    $script:RustRoot = Join-Path $script:DevRoot 'rust'
    $script:VSCodeRoot = Join-Path $script:DevRoot 'vscode'
    $script:DotNetRoot = Join-Path $script:DevRoot 'dotnet'
    $script:CMakeRoot = Join-Path $script:DevRoot 'cmake'
    $script:NodeRoot = Join-Path $script:DevRoot 'node'
    $script:NpmGlobalDir = Join-Path $script:NodeRoot 'npm-global'
    $script:WheelCache = Join-Path $script:DevRoot 'wheels'
    Set-AkSetupRoots -ToolRoot $script:RepoPath
    $script:GitProvenance = if ($script:GitMode -eq 'managed') { 'Agent Kaizen-managed PortableGit' } else { 'explicit external Git path' }
    $script:GhProvenance = if ($script:GhMode -eq 'managed') { 'Agent Kaizen-managed GitHub CLI' } elseif ($script:GhMode -eq 'skip') { 'skipped by user' } else { 'explicit external GitHub CLI path' }
    if ($script:GitMode -eq 'external' -and [string]::IsNullOrWhiteSpace($script:GitPath) -and ($NoPrompt -or $PlanOnly -or -not (Test-AkCanPrompt))) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_023')
    }
    if ($script:GhMode -eq 'external' -and [string]::IsNullOrWhiteSpace($script:GhPath) -and ($NoPrompt -or $PlanOnly -or -not (Test-AkCanPrompt))) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_024')
    }
    if ($script:GitMode -ne 'external' -and -not [string]::IsNullOrWhiteSpace($script:GitPath)) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_025')
    }
    if ($script:GhMode -ne 'external' -and -not [string]::IsNullOrWhiteSpace($script:GhPath)) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_026')
    }
    if ($PyTursoWheelUrl -and [string]::IsNullOrWhiteSpace($PyTursoWheelSha256)) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_027')
    }
    if (-not $PyTursoWheelUrl -and -not [string]::IsNullOrWhiteSpace($PyTursoWheelSha256)) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_028')
    }
    if ($NoDevTools -and ($WithRust -or $WithBuildTools -or $WithDotNet -or $WithCMake -or $WithNode -or $WithVSCode)) {
        throw (New-AkLanguageError -Key 'windows.context_ui.message_029')
    }
}

function Get-StepNumber {
    param([Parameter(Mandatory)][string] $Id)
    for ($i = 0; $i -lt $script:Steps.Count; $i++) {
        if ($script:Steps[$i].Id -eq $Id) { return ($i + 1) }
    }
    return ($script:CurrentStep + 1)
}

function Get-AkStepName {
    param([Parameter(Mandatory)][string] $Id)
    $s = $script:Steps | Where-Object { $_.Id -eq $Id } | Select-Object -First 1
    if ($s) { return $s.Name }
    return $Id
}

function Write-StepProgress {
    param([int] $Completed, [int] $StepNo, [string] $Status, [string] $Name)
    if ($NoProgressHeader) { return }
    $total = [Math]::Max(1, $script:Steps.Count)
    $pct = [Math]::Floor(($Completed * 100) / $total)
    $color = switch ($Status) {
        'OK'      { 'Green' }
        'SKIPPED' { 'DarkGray' }
        'working' { 'Cyan' }
        'FAILED'  { 'Red' }
        'PARTIAL' { 'Yellow' }
        default   { 'Gray' }
    }
    Write-Host ("[{0,3}%] [{1}/{2}] {3}: {4}" -f $pct, $StepNo, $total, (Get-AkStatusText $Status), $Name) -ForegroundColor $color
}

function Set-AkStepSkipped {
    # Mark the current step as user-skipped (e.g. a deselected optional tool). Invoke-AkStep reads
    # $script:StepSkipped in its finally and reports SKIPPED instead of OK, so a skip reads distinctly.
    param([object] $Reason = '')
    $script:StepSkipped = $true
    $script:StepSkipReason = Get-AkCanonicalText $Reason
    $script:StepSkipText = $Reason
    if ($Reason) { Write-Info (Get-AkWord -Key 'windows.context_ui.message_030' -Values @($Reason)) }
}

function Get-AkProgressBar {
    param([int] $Percent)
    $width = 34
    $pct = [Math]::Max(0, [Math]::Min(100, $Percent))
    $filled = [int][Math]::Floor(($pct / 100.0) * $width)
    if ($pct -ge 100) { return '[' + ('=' * $width) + ']' }
    if ($filled -lt 1) { $filled = 1 }
    $left = '=' * ($filled - 1)
    $right = '.' * ($width - $filled)
    return '[' + $left + '>' + $right + ']'
}

function Format-AkBannerLine {
    # Pad/truncate to the console width so each rewrite fully overwrites the prior line (no leftover
    # characters -> no flicker). Falls back to 80 columns if the host does not expose a buffer width.
    param([string] $Text)
    $w = 80
    try { $w = [Math]::Max(20, $Host.UI.RawUI.BufferSize.Width - 1) } catch { $w = 80 }
    if ($null -eq $Text) { $Text = '' }
    if ($Text.Length -gt $w) { return $Text.Substring(0, $w) }
    return $Text.PadRight($w)
}

function Write-AkBanner {
    # Redraw the pinned progress block in place: jump to the reserved region (re-pinned at the visible
    # window top so it stays sticky while output scrolls), rewrite every line in one pass, then restore
    # the cursor so normal output continues below. The whole body is guarded so an unsupported host
    # (redirected output, non-console) silently disables the banner instead of erroring.
    param(
        [int] $Completed = $script:BannerCompleted,
        [int] $StepNo = $script:BannerStepNo,
        [string] $Status = $script:BannerStatus,
        [string] $Name = $script:BannerName,
        [string] $Activity = $script:BannerActivity
    )
    if (-not $script:BannerEnabled) { return }
    $script:BannerCompleted = $Completed
    $script:BannerStepNo = $StepNo
    $script:BannerStatus = $Status
    $script:BannerName = $Name
    $script:BannerActivity = $Activity
    $total = [Math]::Max(1, $script:Steps.Count)
    $done = [Math]::Max(0, [Math]::Min($total, $Completed))
    $pct = [int][Math]::Floor(($done / [double]$total) * 100)
    $bar = Get-AkProgressBar -Percent $pct
    $stepText = Get-AkWord -Key 'common.step.counter' -Values @([Math]::Max(0, $StepNo); $total)
    $activityText = if ([string]::IsNullOrWhiteSpace($Activity)) { (Get-AkWord -Key 'common.waiting') } else { "  $Activity" }
    $lines = @(
        ((Get-AkWord -Key 'common.setup.banner') + ('=' * 40)),
        ('  ' + $bar + ('  {0,3}%' -f $pct)),
        ('  ' + $stepText + '  ' + (Get-AkStatusText $Status) + '  ::  ' + $Name),
        $activityText,
        ('  DEVROOT: ' + [string]$script:DevRoot),
        ('=' * 62)
    )
    try {
        $raw = $Host.UI.RawUI
        $old = $raw.CursorPosition
        $windowTop = $raw.WindowPosition.Y
        $windowBottom = $windowTop + $raw.WindowSize.Height - 1
        if ($script:BannerTop -lt $windowTop -or ($script:BannerTop + $script:BannerHeight - 1) -gt $windowBottom) {
            $script:BannerEnabled = $false
            return
        }
        $target = $old
        $target.X = 0
        $target.Y = $script:BannerTop
        $raw.CursorPosition = $target
        for ($i = 0; $i -lt $script:BannerHeight; $i++) {
            $text = if ($i -lt $lines.Count) { $lines[$i] } else { '' }
            $color = if ($i -eq 0 -or $i -eq ($script:BannerHeight - 1)) { 'DarkCyan' }
                     elseif ($i -eq 1) { 'Cyan' }
                     elseif ($i -eq 2) { 'Gray' }
                     else { 'DarkGray' }
            Write-Host (Format-AkBannerLine $text) -ForegroundColor $color
        }
        $raw.CursorPosition = $old
        $script:BannerLastPaintTicks = (Get-Date).Ticks
    } catch {
        $script:BannerEnabled = $false
    }
}

function Initialize-AkBanner {
    # Reserve the banner block at the current cursor position and enable in-place redraws. No-op under
    # -NoProgressHeader (automation) or on a host without RawUI cursor support.
    if ($NoProgressHeader) { return }
    try {
        $raw = $Host.UI.RawUI
        $null = $raw.CursorPosition
        $script:BannerTop = $raw.CursorPosition.Y
        for ($i = 0; $i -lt $script:BannerHeight; $i++) { Write-Host '' }
        $script:BannerEnabled = $true
        Write-AkBanner -Completed 0 -StepNo 0 -Status 'starting' -Name (Get-AkWord -Key 'common.initializing') -Activity ''
    } catch {
        $script:BannerEnabled = $false
    }
}

function Update-AkBannerActivity {
    # Live activity line (e.g. the current download). Throttled so the pinned block redraws only when
    # the integer percent changes or >=250ms since the last paint -> smooth, never flashing.
    param([string] $Text, [int] $Percent = -1)
    if (-not $script:BannerEnabled) { return }
    $elapsedMs = ((Get-Date).Ticks - $script:BannerLastPaintTicks) / 10000
    $pctChanged = ($Percent -ge 0 -and $Percent -ne $script:BannerLastActivityPct)
    if (-not $pctChanged -and $elapsedMs -lt 250) { return }
    $script:BannerLastActivityPct = $Percent
    Write-AkBanner -Activity $Text
}
