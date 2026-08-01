# Bounded Windows installer functions: plan steps.

function Show-AkPlan {
    Write-Host ''
    Write-Host 'Agent Kaizen installer (Windows)'
    if ($script:DuplicateMode) {
        $duplicateTarget = Join-Path $script:DevRoot $script:DuplicateName
        $duplicateVenv = if ([string]::IsNullOrWhiteSpace($NewVenv)) { $script:VenvRoot } else { Join-Path $script:DevRoot ("Python\venvs\{0}" -f $NewVenv) }
        $duplicatePlan = Update-AkDuplicationPlan
        Write-Host '  Mode    : duplicate an existing Agent Kaizen project'
        Write-Host ("  DEVROOT : {0}" -f $script:DevRoot)
        Write-Host ("  Source  : {0}" -f $script:SourceProject)
        Write-Host ("  Target  : {0}" -f $duplicateTarget)
        Write-Host ("  Venv    : {0} ({1})" -f $duplicateVenv, $(if ([string]::IsNullOrWhiteSpace($NewVenv)) { 'shared' } else { 'separate' }))
        Write-Host ("  Extension: {0}" -f $script:ExtensionMode)
        Write-Host ("  Project state: {0}" -f $duplicatePlan.ProjectState)
        Write-Host ("  Extension state: {0}" -f $duplicatePlan.ExtensionState)
        Write-Host ("  Action  : {0}" -f $duplicatePlan.Action)
        if ($duplicatePlan.Reason) { Write-Host ("  Reason  : {0}" -f $duplicatePlan.Reason) }
        Write-Host ("  Collision authority: {0}" -f $duplicatePlan.CollisionAuthority)
        Write-Host ("  Logs    : {0}" -f $script:LogRoot)
        Write-Host ''
        Write-Host 'Planned setup steps:'
        Write-Host '  1. Create only missing DEVROOT/setup-log folders and run preflight checks.'
        Write-Host '  2. Show and review the project-topology plan; apply only after explicit confirmation.'
        Write-Host '  3. Link shared engine files, copy customizable files, initialize the project DB, and write launchers.'
        return
    }
    Write-Host ("  DEVROOT : {0}" -f $script:DevRoot)
    Write-Host ("  Repo    : {0}" -f $script:RepoPath)
    Write-Host ("  Venv    : {0}" -f $script:VenvRoot)
    Write-Host ("  Logs    : {0}" -f $script:LogRoot)
    Write-Host ("  Git     : {0} ({1})" -f $(if ($script:GitMode -eq 'managed') { Join-Path $script:GitRoot 'cmd\git.exe' } else { $script:GitPath }), $script:GitMode)
    Write-Host ("  gh      : {0} ({1})" -f $(if ($script:GhMode -eq 'managed') { Join-Path $script:GhRoot 'bin\gh.exe' } elseif ($script:GhMode -eq 'skip') { 'not installed' } else { $script:GhPath }), $script:GhMode)
    Write-Host ("  Existing repositories: {0}" -f $(if ($UpdateExisting -or $Ref) { 'update/fetch requested' } else { 'validate and reuse without fetching' }))
    Write-Host ("  Claude runtime: {0} ({1})" -f $(if ($script:ClaudeRuntimeSelected) { 'selected' } else { 'off' }), $script:ClaudeRuntimeSelectionSource)
    $developerTools = New-Object System.Collections.Generic.List[string]
    if ($script:ToolRust) { $developerTools.Add('Rust') }
    if ($script:ToolBuildTools) { $developerTools.Add('VS Build Tools') }
    if ($script:ToolDotNet) { $developerTools.Add('.NET 8 + 9') }
    if ($script:ToolCMake) { $developerTools.Add('CMake') }
    if ($script:ToolNode) { $developerTools.Add('Node.js') }
    if ($script:ToolVSCode) { $developerTools.Add('VS Code') }
    Write-Host ("  Optional tools: {0}" -f $(if ($developerTools.Count) { $developerTools -join ', ' } else { 'none' }))
    if ($RepoSource) { Write-Host ("  Source  : {0}" -f $RepoSource) }
    if ($Ref) { Write-Host ("  Ref     : {0}" -f $Ref) }
    Write-Host ''
    Write-Host 'Planned setup steps:'
    $total = [Math]::Max(1, $script:Steps.Count)
    for ($i = 0; $i -lt $script:Steps.Count; $i++) {
        $from = [Math]::Floor(($i * 100) / $total)
        $to = [Math]::Floor((($i + 1) * 100) / $total)
        Write-Host ("{0,2}. {1,-58} {2,3}% -> {3,3}%" -f ($i + 1), $script:Steps[$i].Name, $from, $to)
    }
}

function Write-AkSelectionSupport {
    Add-AkSupportSection 'Tool ownership selection'
    Add-AkSupportLine ("Git mode: {0}" -f $script:GitMode)
    Add-AkSupportLine ("Git path: {0}" -f $(if ($script:GitMode -eq 'managed') { Join-Path $script:GitRoot 'cmd\git.exe' } else { $script:GitPath }))
    Add-AkSupportLine ("Git provenance: {0}" -f $script:GitProvenance)
    Add-AkSupportLine ("GitHub CLI mode: {0}" -f $script:GhMode)
    Add-AkSupportLine ("GitHub CLI path: {0}" -f $(if ($script:GhMode -eq 'managed') { Join-Path $script:GhRoot 'bin\gh.exe' } elseif ($script:GhMode -eq 'skip') { '(skipped)' } else { $script:GhPath }))
    Add-AkSupportLine ("GitHub CLI provenance: {0}" -f $script:GhProvenance)
    Add-AkSupportLine ("Managed PATH entries are prepended unless -NoUserEnvWrites is set: {0}" -f (-not $NoUserEnvWrites))
    Add-AkSupportLine ("Update existing repositories: {0}" -f [bool]$UpdateExisting)
    if ($PyTursoWheelUrl) { Add-AkSupportLine ("Remote pyturso wheel is SHA-256 bound: {0}" -f (-not [string]::IsNullOrWhiteSpace($PyTursoWheelSha256))) }
}

function Confirm-AkInstallPlan {
    Show-AkPlan
    if ($script:DuplicateMode -and $script:DuplicationPlan.Action -like 'DENY_*') {
        throw "Duplication plan denied ($($script:DuplicationPlan.Action)): $($script:DuplicationPlan.Reason)"
    }
    Write-Host ''
    Write-Host 'Review the paths, ownership, downloads, and environment changes above before installation begins.'
    if (Test-AkCanPrompt) {
        if (-not (Read-AkYesNo -Prompt 'Apply this installation plan?' -Default $true)) {
            throw 'Installation cancelled before tool installation.'
        }
    } else {
        if ($script:DuplicateMode -and -not $AssumeYes) { throw 'Non-interactive duplication apply requires explicit -AssumeYes; use -PlanOnly for a read-only preview.' }
        Write-Info 'Non-interactive selection accepted from explicit flags and documented defaults.'
    }
}

function Write-AkPlanJson {
    param([Parameter(Mandatory)][string] $Path)
    if ($script:DuplicateMode) { $null = Update-AkDuplicationPlan }
    $plan = [ordered]@{
        installer = 'Agent Kaizen installer (Windows)'
        mode = $(if ($script:DuplicateMode) { 'duplicate' } else { 'install' })
        devRoot = $script:DevRoot
        repoPath = $script:RepoPath
        venvPath = $script:VenvRoot
        logRoot = $script:LogRoot
        repoSource = $(if ($RepoSource) { $RepoSource } else { $RepoUrl })
        ref = $Ref
        planOnly = [bool]$PlanOnly
        selfTest = [bool]$SelfTest
        selection = [ordered]@{
            claudeRuntime = [bool]$script:ClaudeRuntimeSelected
            updateExisting = [bool]$UpdateExisting
            gitMode = $script:GitMode
            gitPath = $(if ($script:GitMode -eq 'managed') { Join-Path $script:GitRoot 'cmd\git.exe' } else { $script:GitPath })
            gitProvenance = $script:GitProvenance
            ghMode = $script:GhMode
            ghPath = $(if ($script:GhMode -eq 'managed') { Join-Path $script:GhRoot 'bin\gh.exe' } elseif ($script:GhMode -eq 'skip') { $null } else { $script:GhPath })
            ghProvenance = $script:GhProvenance
        }
        duplication = $(if ($script:DuplicateMode) {
            [ordered]@{
                source = $script:SourceProject
                target = Join-Path $script:DevRoot $script:DuplicateName
                venv = $(if ([string]::IsNullOrWhiteSpace($NewVenv)) { $script:VenvRoot } else { Join-Path $script:DevRoot ("Python\venvs\{0}" -f $NewVenv) })
                extensionMode = $script:ExtensionMode
                projectState = $script:DuplicationPlan.ProjectState
                extensionState = $script:DuplicationPlan.ExtensionState
                action = $script:DuplicationPlan.Action
                reason = $script:DuplicationPlan.Reason
                collisionAuthority = $script:DuplicationPlan.CollisionAuthority
            }
        } else { $null })
        safety = [ordered]@{
            noNetwork = [bool]$NoNetwork
            noExternalActions = [bool]$NoExternalActions
            noUserEnvWrites = [bool]$NoUserEnvWrites
            noInput = [bool]$NoPrompt
        }
        steps = @()
    }
    for ($i = 0; $i -lt $script:Steps.Count; $i++) {
        $plan.steps += [ordered]@{
            index = $i + 1
            id = $script:Steps[$i].Id
            name = $script:Steps[$i].Name
        }
    }
    Write-Utf8NoBom -Path $Path -Content (ConvertTo-JsonText $plan)
    Write-Ok "Plan JSON written: $Path"
}

function Save-AkState {
    if ($PlanOnly -or $SelfTest -or [string]::IsNullOrWhiteSpace($script:StatePath)) { return }
    $state = [ordered]@{
        installer = 'Agent Kaizen installer (Windows)'
        lastRun = (Get-Date).ToString('s')
        devRoot = $script:DevRoot
        repoPath = $script:RepoPath
        logRoot = $script:LogRoot
        status = $script:FinalStatus
        selection = [ordered]@{
            updateExisting = [bool]$UpdateExisting
            gitMode = $script:GitMode
            gitPath = $(if ($script:Git) { $script:Git } elseif ($script:GitMode -eq 'managed') { Join-Path $script:GitRoot 'cmd\git.exe' } else { $script:GitPath })
            ghMode = $script:GhMode
            ghPath = $(if ($script:Gh) { $script:Gh } elseif ($script:GhMode -eq 'managed') { Join-Path $script:GhRoot 'bin\gh.exe' } elseif ($script:GhMode -eq 'skip') { $null } else { $script:GhPath })
        }
        providers = [ordered]@{
            git = [ordered]@{
                mode = $script:GitMode
                path = $script:Git
                version = $script:GitVersion
                source = $script:GitSourceUri
                provenance = $script:GitProvenance
                installerArchitecture = $(if ($script:GitMode -eq 'managed') { Get-AkCpuArch } else { $null })
                validated = [bool]$script:Git
            }
            gh = [ordered]@{
                mode = $script:GhMode
                path = $script:Gh
                version = $script:GhVersion
                source = $script:GhSourceUri
                provenance = $script:GhProvenance
                installerArchitecture = $(if ($script:GhMode -eq 'managed') { Get-AkCpuArch } else { $null })
                validated = [bool]($script:Gh -or $script:GhMode -eq 'skip')
            }
        }
        optionalFailures = @($script:OptionalFailures)
        steps = @($script:StepRecords)
    }
    Write-Utf8NoBom -Path $script:StatePath -Content (ConvertTo-JsonText $state)
}

function Assert-ExternalAllowed {
    param([Parameter(Mandatory)][string] $Action)
    if ($PlanOnly -or $SelfTest -or $NoExternalActions) {
        throw "External action blocked by installer safety mode: $Action"
    }
}

function Assert-NetworkAllowed {
    param([Parameter(Mandatory)][string] $Action)
    if ($PlanOnly -or $SelfTest -or $NoNetwork -or $NoExternalActions) {
        throw "Network action blocked by installer safety mode: $Action"
    }
}

function Assert-UserEnvWritesAllowed {
    param([Parameter(Mandatory)][string] $Action)
    if ($PlanOnly -or $SelfTest -or $NoUserEnvWrites) {
        throw "User environment write blocked by installer safety mode: $Action"
    }
}

function Invoke-AkStep {
    param(
        [Parameter(Mandatory)][string] $Id,
        [Parameter(Mandatory)][string] $Name,
        [Parameter(Mandatory)][scriptblock] $Body
    )
    $stepNo = Get-StepNumber -Id $Id
    $script:CurrentStep = $stepNo
    $before = $stepNo - 1
    $start = Get-Date
    $status = 'OK'
    $reason = ''
    $script:StepSkipped = $false
    $script:StepSkipReason = ''

    Write-StepProgress -Completed $before -StepNo $stepNo -Status 'working' -Name $Name
    Write-AkBanner -Completed $before -StepNo $stepNo -Status 'working' -Name $Name -Activity ''
    Write-Host ''
    Write-Host ("=== [{0}/{1}] {2} ===" -f $stepNo, $script:Steps.Count, $Name) -ForegroundColor Cyan

    try {
        if ($PlanOnly) {
            Write-Info 'Plan-only: step not executed.'
            $status = 'PLAN'
        } elseif ($SelfTest) {
            Write-Info 'Self-test: validating step shape only; no external actions.'
            $status = 'SELFTEST'
        } else {
            & $Body
        }
    } catch {
        $status = 'FAILED'
        $reason = $_.Exception.Message
        throw
    } finally {
        if ($status -eq 'OK' -and $script:StepSkipped) {
            $status = 'SKIPPED'
            if ($script:StepSkipReason) { $reason = $script:StepSkipReason }
        }
        $elapsed = [Math]::Round(((Get-Date) - $start).TotalSeconds, 2)
        [void]$script:StepRecords.Add([ordered]@{
            id = $Id
            name = $Name
            status = $status
            elapsedSeconds = $elapsed
            reason = $reason
        })
        Save-AkState
        if ($status -eq 'FAILED') {
            Write-StepProgress -Completed $before -StepNo $stepNo -Status $status -Name $Name
            Write-AkBanner -Completed $before -StepNo $stepNo -Status $status -Name $Name -Activity ''
        } else {
            Write-StepProgress -Completed $stepNo -StepNo $stepNo -Status $status -Name $Name
            Write-AkBanner -Completed $stepNo -StepNo $stepNo -Status $status -Name $Name -Activity ''
        }
    }
}

function Invoke-AkOptionalStep {
    param(
        [Parameter(Mandatory)][string] $Id,
        [Parameter(Mandatory)][string] $Name,
        [Parameter(Mandatory)][scriptblock] $Body
    )
    try {
        Invoke-AkStep -Id $Id -Name $Name -Body $Body
        return $true
    } catch {
        $failure = [ordered]@{ id = $Id; name = $Name; reason = $_.Exception.Message }
        [void]$script:OptionalFailures.Add($failure)
        Save-AkState
        Add-AkSupportSection ("Optional step failed - $Id")
        Add-AkSupportLine ("Reason: {0}" -f $failure.reason)
        Write-Warn ("Selected optional step failed; continuing with independent steps: {0}: {1}" -f $Name, $failure.reason)
        return $false
    }
}

function Write-AkOptionalFailureSummary {
    if ($script:OptionalFailures.Count -eq 0) { return }
    Add-AkSupportSection 'Partial installation summary'
    Write-Host ''
    Write-Host 'Agent Kaizen core setup is ready, but selected optional components failed:' -ForegroundColor Yellow
    foreach ($failure in $script:OptionalFailures) {
        Write-Host ("  - {0}: {1}" -f $failure.name, $failure.reason) -ForegroundColor Yellow
        Add-AkSupportLine ("{0}: {1}" -f $failure.id, $failure.reason)
    }
    $optionalIds = @('gh', 'skills', 'dotnet', 'cmake', 'node', 'claude-runtime', 'vscode')
    $skipped = @($script:StepRecords | Where-Object { $_.status -eq 'SKIPPED' -and $optionalIds -contains $_.id })
    if ($skipped.Count -gt 0) {
        Write-Host 'Optional components explicitly skipped or not selected:' -ForegroundColor DarkGray
        foreach ($step in $skipped) {
            Write-Host ("  - {0}: {1}" -f $step.name, $step.reason) -ForegroundColor DarkGray
            Add-AkSupportLine ("Skipped {0}: {1}" -f $step.id, $step.reason)
        }
    }
    Write-Host 'Final status: PARTIAL (exit code 1). Rerun after addressing the listed optional components.' -ForegroundColor Yellow
}

function Quote-NativeArg {
    # Apply Windows CommandLineToArgvW-compatible backslash/quote escaping to one joinable token; null or empty becomes `""`.
    param([object] $Value)
    if ($null -eq $Value) { return '""' }
    $s = [string]$Value
    if ($s.Length -eq 0) { return '""' }
    if ($s -notmatch '[\s"]') { return $s }
    $escaped = [regex]::Replace($s, '(\\*)"', '$1$1\"')
    $escaped = [regex]::Replace($escaped, '(\\+)$', '$1$1')
    return '"' + $escaped + '"'
}

function Join-NativeCommandLine {
    # Build a command line for logging and Start-Process -ArgumentList; the result is not cmd.exe /c shell syntax.
    param([Parameter(Mandatory)][string] $FilePath, [string[]] $ArgumentList = @())
    $parts = New-Object System.Collections.Generic.List[string]
    $parts.Add((Quote-NativeArg $FilePath))
    foreach ($arg in $ArgumentList) { $parts.Add((Quote-NativeArg $arg)) }
    return ($parts -join ' ')
}

function New-CommandLogPath {
    param([Parameter(Mandatory)][string] $FilePath)
    if (-not (Test-Path -LiteralPath $script:LogRoot)) {
        New-Item -ItemType Directory -Path $script:LogRoot -Force | Out-Null
    }
    $script:CommandCounter++
    $leaf = [IO.Path]::GetFileNameWithoutExtension($FilePath)
    if (-not $leaf) { $leaf = 'command' }
    $leaf = ($leaf -replace '[^A-Za-z0-9_.-]', '_')
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    return (Join-Path $script:LogRoot ("command-{0}-{1:D3}-{2}.log" -f $stamp, $script:CommandCounter, $leaf))
}

function Get-ShortNativeLine {
    param([string] $Line)
    if (-not $Line) { return '' }
    $clean = $Line -replace '[\r\n]+', ' '
    if ($clean.Length -gt 110) { return ($clean.Substring(0, 107) + '...') }
    return $clean
}

function Get-AkLastCompleteLine {
    # Return the final newline-terminated line while ignoring a child process's partial write.
    param([Parameter(Mandatory)][string] $Path)
    if (-not (Test-Path -LiteralPath $Path)) { return '' }
    try { $text = [IO.File]::ReadAllText($Path) } catch { return '' }
    $end = $text.LastIndexOf("`n", [StringComparison]::Ordinal)
    if ($end -lt 0) { return '' }
    $complete = $text.Substring(0, $end).TrimEnd([char[]]"`r`n")
    if ($complete.Length -eq 0) { return '' }
    $start = $complete.LastIndexOf("`n", [StringComparison]::Ordinal)
    return $complete.Substring($start + 1).TrimEnd([char[]]"`r")
}

function Format-AkExitCodeLine {
    # Footer EXIT CODE line: annotate 9999 only when the sentinel actually survived (no trustworthy child exit code captured); every other code prints plainly.
    param([Parameter(Mandatory)][int] $ExitCode)
    if ($ExitCode -eq 9999) {
        return 'EXIT CODE: 9999 (sentinel: no trustworthy child exit code was captured)'
    }
    return ("EXIT CODE: {0}" -f $ExitCode)
}
