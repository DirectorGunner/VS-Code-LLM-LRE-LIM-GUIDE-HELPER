# Bounded Windows installer functions: diagnostics.

function Write-Info { param([string] $Message) Write-Host "      $Message" }
function Write-Ok { param([string] $Message) Write-Host (Get-AkWord -Key 'windows.diagnostics.message_001' -Values @("$Message")) -ForegroundColor Green }
function Write-Warn { param([string] $Message) Write-Host (Get-AkWord -Key 'windows.diagnostics.message_002' -Values @("$Message")) -ForegroundColor Yellow }

function Write-Utf8NoBom {
    param([Parameter(Mandatory)][string] $Path, [Parameter(Mandatory)][string] $Content)
    $parent = Split-Path -Parent $Path
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $enc = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText($Path, $Content, $enc)
}

function Write-Utf8IfChanged {
    # Verify pillar: only write when the content actually differs, so a warm re-run does not churn
    # files (or trigger editor/watch events) for identical output.
    param([Parameter(Mandatory)][string] $Path, [Parameter(Mandatory)][string] $Content)
    if (Test-Path -LiteralPath $Path) {
        try {
            $current = [IO.File]::ReadAllText($Path, (New-Object System.Text.UTF8Encoding($false)))
            if ($current.Length -gt 0 -and $current[0] -eq [char]0xFEFF) { $current = $current.Substring(1) }
            if ($current -ceq $Content) { return }
        } catch {}
    }
    Write-Utf8NoBom -Path $Path -Content $Content
}

function Add-AkSupportLine {
    param([string] $Message = '')
    if ([string]::IsNullOrWhiteSpace($script:SupportBundlePath)) { return }
    try {
        $parent = Split-Path -Parent $script:SupportBundlePath
        if ($parent -and -not (Test-Path -LiteralPath $parent)) {
            New-Item -ItemType Directory -Path $parent -Force | Out-Null
        }
        Add-Content -LiteralPath $script:SupportBundlePath -Value $Message -Encoding UTF8
    } catch {}
}

function Add-AkSupportSection {
    param([Parameter(Mandatory)][string] $Title)
    Add-AkSupportLine ''
    Add-AkSupportLine ("=== {0} ===" -f $Title)
}

function Start-AkTranscriptAndEnvironment {
    if ([string]::IsNullOrWhiteSpace($script:LogRoot)) { return }
    if (-not (Test-Path -LiteralPath $script:LogRoot)) {
        New-Item -ItemType Directory -Path $script:LogRoot -Force | Out-Null
    }
    $stamp = '{0}-{1}' -f (Get-Date -Format 'yyyyMMdd-HHmmss'), $PID
    $script:TranscriptLogPath = Join-Path $script:LogRoot ("setup-$stamp-transcript.log")
    $script:SupportBundlePath = Join-Path $script:LogRoot ("support-$stamp.txt")
    Write-Utf8NoBom -Path $script:SupportBundlePath -Content ("Agent Kaizen setup support bundle`r`nCreated: {0}`r`nDEVROOT: {1}`r`nLogs: {2}`r`n" -f (Get-Date).ToString('s'), $script:DevRoot, $script:LogRoot)
    Add-AkSupportLine ("PowerShell: {0}" -f $PSVersionTable.PSVersion)
    Add-AkSupportLine ("Admin: {0}" -f (Test-IsAdmin))
    Add-AkSupportLine ("Computer: {0}" -f $env:COMPUTERNAME)
    Add-AkSupportLine ("Windows Sandbox: {0}" -f (Test-WindowsSandbox))
    try {
        Start-Transcript -Path $script:TranscriptLogPath -Append | Out-Null
        $script:TranscriptStarted = $true
        Write-Host ((Get-AkWord -Key 'windows.diagnostics.message_003') -f $script:TranscriptLogPath)
        Write-Host ((Get-AkWord -Key 'windows.diagnostics.message_004') -f $script:SupportBundlePath)
    } catch {
        Add-AkSupportLine ("Transcript start failed: {0}" -f $_.Exception.Message)
        Write-Warn (Get-AkWord -Key 'windows.diagnostics.message_005' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
    }
}

function Stop-AkTranscript {
    if (-not $script:TranscriptStarted) { return }
    try { Stop-Transcript | Out-Null } catch {}
    $script:TranscriptStarted = $false
}

function Copy-AkLogMirror {
    # Copy the setup logs to a writable location that survives the run. In Windows Sandbox the
    # setup folder is ephemeral, so a host-mapped folder (via AK_LOG_MIRROR, or C:\ak-logs) is the
    # only way to keep the transcript/support bundle after the sandbox closes.
    if ($PlanOnly -or $SelfTest -or $ListSteps) { return }
    # Driven solely by the AK_LOG_MIRROR environment variable (the .wsb sets it). No hardcoded path.
    $mirror = $env:AK_LOG_MIRROR
    if ([string]::IsNullOrWhiteSpace($mirror)) { return }
    if ([string]::IsNullOrWhiteSpace($script:LogRoot) -or -not (Test-Path -LiteralPath $script:LogRoot)) { return }
    try {
        $dest = Join-Path $mirror ("setup-logs-{0}-{1}" -f (Get-Date -Format 'yyyyMMdd-HHmmss'), $PID)
        New-Item -ItemType Directory -Path $dest -Force | Out-Null
        Copy-Item -Path (Join-Path $script:LogRoot '*') -Destination $dest -Recurse -Force -ErrorAction SilentlyContinue
        if (-not [string]::IsNullOrWhiteSpace($script:StatePath) -and (Test-Path -LiteralPath $script:StatePath)) {
            Copy-Item -LiteralPath $script:StatePath -Destination $dest -Force -ErrorAction SilentlyContinue
        }
        Write-Host ((Get-AkWord -Key 'windows.diagnostics.message_006') -f $dest)
    } catch {
        Write-Warn (Get-AkWord -Key 'windows.diagnostics.message_007' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
    }
}

function Get-AkPackageInventoryLines {
    $names = @('Microsoft.WindowsAppRuntime.1.8', 'Microsoft.DesktopAppInstaller', 'Microsoft.Winget.Source')
    $lines = New-Object System.Collections.Generic.List[string]
    foreach ($name in $names) {
        $packages = @()
        try {
            $packages = @(Get-AppxPackage -Name $name -AllUsers -ErrorAction SilentlyContinue)
        } catch {
            try { $packages = @(Get-AppxPackage -Name $name -ErrorAction SilentlyContinue) } catch { $packages = @() }
        }
        if ($packages.Count -eq 0) {
            [void]$lines.Add(("{0}: not found" -f $name))
        } else {
            foreach ($pkg in $packages) {
                [void]$lines.Add(("{0}: version={1} arch={2} full={3} location={4}" -f $name, [string]$pkg.Version, [string]$pkg.Architecture, [string]$pkg.PackageFullName, [string]$pkg.InstallLocation))
            }
        }
    }
    return @($lines.ToArray())
}

function Write-AkPackageInventory {
    param([Parameter(Mandatory)][string] $Label)
    Add-AkSupportSection ("Package inventory - $Label")
    foreach ($line in (Get-AkPackageInventoryLines)) {
        Add-AkSupportLine $line
    }
}

function Get-AkActivityIdFromText {
    # Return the first labelled AppX ActivityId GUID, else the first bare GUID, or null when absent.
    param([string] $Text)
    if ([string]::IsNullOrWhiteSpace($Text)) { return $null }
    $guid = '[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}'
    $labelled = [regex]::Match($Text, ("(?i)ActivityId[^\r\n]*?(" + $guid + ")"))
    if ($labelled.Success) { return [string]$labelled.Groups[1].Value }
    $bare = [regex]::Match($Text, $guid)
    if ($bare.Success) { return [string]$bare.Value }
    return $null
}

function Add-AkAppxFailureEvidence {
    param([Parameter(Mandatory)] $ErrorRecord)
    $message = [string]$ErrorRecord.Exception.Message
    Add-AkSupportSection 'AppX failure'
    Add-AkSupportLine $message
    $activityId = Get-AkActivityIdFromText -Text $message
    if ([string]::IsNullOrWhiteSpace($activityId)) { return }
    $script:LastAppxActivityId = $activityId
    Add-AkSupportLine ("ActivityId: {0}" -f $activityId)
    try {
        $cmd = Get-Command Get-AppPackageLog -ErrorAction SilentlyContinue
        if ($cmd) {
            Add-AkSupportSection ("Get-AppPackageLog -ActivityID $activityId")
            $logText = Get-AppPackageLog -ActivityID $activityId -ErrorAction SilentlyContinue | Out-String
            if ([string]::IsNullOrWhiteSpace($logText)) {
                Add-AkSupportLine '(no AppX package log output)'
            } else {
                foreach ($line in ($logText -split "`r?`n")) { Add-AkSupportLine $line }
            }
        }
    } catch {
        Add-AkSupportLine ("Get-AppPackageLog failed: {0}" -f $_.Exception.Message)
    }
}

function Test-AppInstallerPresent {
    try {
        $pkg = Get-AppxPackage -Name Microsoft.DesktopAppInstaller -ErrorAction SilentlyContinue | Select-Object -First 1
        return ($null -ne $pkg)
    } catch {
        return $false
    }
}

function Get-AkRecoveryHint {
    param([string] $Reason)
    if ($Reason -match '0x80073CF3' -or $Reason -match 'WindowsAppRuntime') {
        $runtime = $script:WindowsAppRuntimeInstallerPath
        $runtimeText = $runtime
        if ([string]::IsNullOrWhiteSpace($runtime)) { $runtimeText = (New-AkLanguageText -Key 'windows.diagnostics.extra_013'); $runtime = $runtimeText.Canonical }
        return @(
            (New-AkLanguageText -Key 'windows.diagnostics.extra_014'),
            (New-AkLanguageText -Key 'windows.diagnostics.extra_015'),
            (New-AkLanguageText -Key 'windows.diagnostics.extra_016' -Values @($runtimeText)),
            (New-AkLanguageText -Key 'windows.diagnostics.extra_017' -Values @($runtimeText)),
            (New-AkLanguageText -Key 'windows.diagnostics.extra_018')
        )
    }
    if ($Reason -match 'direct download') {
        return @(
            (New-AkLanguageText -Key 'windows.diagnostics.extra_020'),
            (New-AkLanguageText -Key 'windows.diagnostics.extra_021'),
            (New-AkLanguageText -Key 'windows.diagnostics.extra_022'),
            (New-AkLanguageText -Key 'windows.diagnostics.extra_023'),
            (New-AkLanguageText -Key 'windows.diagnostics.extra_024')
        )
    }
    if ($Reason -match 'Windows Package Manager|winget|WinGet') {
        return @(
            (New-AkLanguageText -Key 'windows.diagnostics.extra_026'),
            (New-AkLanguageText -Key 'windows.diagnostics.extra_027'),
            (New-AkLanguageText -Key 'windows.diagnostics.extra_028')
        )
    }
    return @((New-AkLanguageText -Key 'windows.diagnostics.extra_029'))
}

function Write-AkFailureReport {
    param([Parameter(Mandatory)] $ErrorRecord)
    $reason = [string]$ErrorRecord.Exception.Message
    $failedStepName = 'Unknown'
    if ($script:CurrentStep -gt 0 -and $script:CurrentStep -le $script:Steps.Count) {
        $failedStepName = [string]$script:Steps[$script:CurrentStep - 1].Name
    }
    Add-AkSupportSection 'Failure'
    Add-AkSupportLine ("Failed step: {0}/{1} {2}" -f $script:CurrentStep, $script:Steps.Count, $failedStepName)
    Add-AkSupportLine ("Reason: {0}" -f $reason)
    if (-not [string]::IsNullOrWhiteSpace($script:LastCommandLogPath)) {
        Add-AkSupportLine ("Last command log: {0}" -f $script:LastCommandLogPath)
    }
    $displayFailedStep = Get-AkWord -Key 'common.unknown'
    if ($script:CurrentStep -gt 0 -and $script:CurrentStep -le $script:Steps.Count) {
        $displayFailedStep = Get-AkStepText -Steps $script:Steps -Id $script:Steps[$script:CurrentStep - 1].Id -Canonical $failedStepName
    }
    Write-Host ''
    Write-Host '================================================================' -ForegroundColor Red
    Write-Host ((Get-AkWord -Key 'windows.diagnostics.message_008') -f $script:CurrentStep, $script:Steps.Count, $displayFailedStep) -ForegroundColor Red
    Write-Host '================================================================' -ForegroundColor Red
    Write-Host ((Get-AkWord -Key 'windows.diagnostics.message_009') -f (Get-AkErrorText $ErrorRecord.Exception)) -ForegroundColor Red
    if (-not [string]::IsNullOrWhiteSpace($script:LastCommandLogPath)) {
        Write-Host ((Get-AkWord -Key 'windows.diagnostics.message_010') -f $script:LastCommandLogPath) -ForegroundColor Yellow
    }
    if (-not [string]::IsNullOrWhiteSpace($script:TranscriptLogPath)) {
        Write-Host ((Get-AkWord -Key 'windows.diagnostics.message_011') -f $script:TranscriptLogPath) -ForegroundColor Yellow
    }
    if (-not [string]::IsNullOrWhiteSpace($script:SupportBundlePath)) {
        Write-Host ((Get-AkWord -Key 'windows.diagnostics.message_012') -f $script:SupportBundlePath) -ForegroundColor Yellow
        Write-Host ((Get-AkWord -Key 'windows.diagnostics.message_013') -f $script:SupportBundlePath) -ForegroundColor Yellow
    }
    if (-not [string]::IsNullOrWhiteSpace($script:LogRoot)) {
        Write-Host ((Get-AkWord -Key 'windows.diagnostics.message_014') -f $script:LogRoot) -ForegroundColor Yellow
    }
    Write-Host ''
    Write-Host (Get-AkWord -Key 'windows.diagnostics.message_015') -ForegroundColor Yellow
    foreach ($line in (Get-AkRecoveryHint -Reason $reason)) {
        Write-Host ("  {0}" -f (Get-AkDisplayText $line)) -ForegroundColor Yellow
        Add-AkSupportLine ("Recovery: {0}" -f (Get-AkCanonicalText $line))
    }
}

function ConvertTo-JsonText {
    param([Parameter(Mandatory)] $Object)
    return (($Object | ConvertTo-Json -Depth 8) + [Environment]::NewLine)
}

function Resolve-AkFullPath {
    param([Parameter(Mandatory)][string] $Path)
    return [IO.Path]::GetFullPath($Path)
}

function Test-AkPathUnder {
    # Return true when normalized Path equals or is nested under Parent, using a case-insensitive component boundary; blank Parent returns false.
    param(
        [Parameter(Mandatory)][string] $Path,
        [Parameter(Mandatory)][string] $Parent
    )
    if ([string]::IsNullOrWhiteSpace($Parent)) { return $false }
    $childPath = (Resolve-AkFullPath $Path).TrimEnd('\')
    $parentPath = (Resolve-AkFullPath $Parent).TrimEnd('\')
    return ($childPath.Equals($parentPath, [StringComparison]::OrdinalIgnoreCase) -or $childPath.StartsWith(($parentPath + '\'), [StringComparison]::OrdinalIgnoreCase))
}

function Resolve-AkValidatedDevRoot {
    param([Parameter(Mandatory)][string] $Path)
    $candidate = ([string]$Path).Trim()
    $candidate = $candidate.Trim([char]'"')
    if ([string]::IsNullOrWhiteSpace($candidate)) {
        throw (New-AkLanguageError -Key 'windows.diagnostics.message_016')
    }
    $full = (Resolve-AkFullPath $candidate).TrimEnd('\')
    $root = [IO.Path]::GetPathRoot($full)
    if ([string]::IsNullOrWhiteSpace($root) -or -not (Test-Path -LiteralPath $root)) {
        throw (New-AkLanguageError -Key 'windows.diagnostics.message_017' -Values @("$root"))
    }
    if ($full.Equals($root.TrimEnd('\'), [StringComparison]::OrdinalIgnoreCase)) {
        throw (New-AkLanguageError -Key 'windows.diagnostics.message_018')
    }
    $protectedRoots = @($env:WINDIR, $env:ProgramFiles, ${env:ProgramFiles(x86)}) | Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
    foreach ($protectedRoot in $protectedRoots) {
        if (Test-AkPathUnder -Path $full -Parent $protectedRoot) {
            throw (New-AkLanguageError -Key 'windows.diagnostics.message_019' -Values @("$protectedRoot"))
        }
    }
    $exactProtectedRoots = @((Join-Path $env:SystemDrive 'Users'), $env:ProgramData) | Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
    foreach ($protectedRoot in $exactProtectedRoots) {
        if ($full.Equals((Resolve-AkFullPath $protectedRoot).TrimEnd('\'), [StringComparison]::OrdinalIgnoreCase)) {
            throw (New-AkLanguageError -Key 'windows.diagnostics.message_020' -Values @("$protectedRoot"))
        }
    }
    return $full
}
