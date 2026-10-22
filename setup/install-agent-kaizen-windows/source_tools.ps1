# Bounded Windows installer functions: source tools.

function Resolve-AkExternalExecutable {
    param([Parameter(Mandatory)][string] $Path, [Parameter(Mandatory)][string] $Label)
    if ([string]::IsNullOrWhiteSpace($Path)) { throw (New-AkLanguageError -Key 'windows.source_tools.message_001' -Values @("$Label")) }
    if (-not [IO.Path]::IsPathRooted($Path)) { throw (New-AkLanguageError -Key 'windows.source_tools.message_002' -Values @("$Label"; "$Path")) }
    $full = Resolve-AkFullPath $Path
    if (-not (Test-Path -LiteralPath $full -PathType Leaf)) { throw (New-AkLanguageError -Key 'windows.source_tools.message_003' -Values @("$Label"; "$full")) }
    return $full
}

function Get-AkExternalGitCandidates {
    $items = New-Object System.Collections.ArrayList
    $seen = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    $add = {
        param([string] $CandidatePath, [object] $Provenance)
        if ([string]::IsNullOrWhiteSpace($CandidatePath)) { return }
        try { $full = Resolve-AkFullPath $CandidatePath } catch { return }
        if ((Test-AkPathUnder -Path $full -Parent $script:GitRoot) -or -not (Test-Path -LiteralPath $full -PathType Leaf)) { return }
        if ($seen.Add($full)) { [void]$items.Add([pscustomobject]@{ Path = $full; Provenance = (Get-AkCanonicalText $Provenance); ProvenanceText = $Provenance }) }
    }
    if ($env:ProgramFiles) { & $add (Join-Path $env:ProgramFiles 'Git\cmd\git.exe') (New-AkLanguageText -Key 'windows.source_tools.extra_001') }
    if (${env:ProgramFiles(x86)}) { & $add (Join-Path ${env:ProgramFiles(x86)} 'Git\cmd\git.exe') (New-AkLanguageText -Key 'windows.source_tools.extra_002') }
    if ($env:LOCALAPPDATA) {
        & $add (Join-Path $env:LOCALAPPDATA 'Programs\Git\cmd\git.exe') (New-AkLanguageText -Key 'windows.source_tools.extra_003')
        $desktopRoot = Join-Path $env:LOCALAPPDATA 'GitHubDesktop'
        if (Test-Path -LiteralPath $desktopRoot) {
            foreach ($app in @(Get-ChildItem -LiteralPath $desktopRoot -Directory -Filter 'app-*' -ErrorAction SilentlyContinue | Sort-Object Name -Descending)) {
                & $add (Join-Path $app.FullName 'resources\app\git\cmd\git.exe') (New-AkLanguageText -Key 'windows.source_tools.extra_004')
            }
        }
    }
    $cmd = Get-Command git.exe -ErrorAction SilentlyContinue
    if ($cmd) { & $add $cmd.Source (New-AkLanguageText -Key 'windows.source_tools.extra_005') }
    return @($items.ToArray())
}

function Get-AkExternalGhCandidates {
    $items = New-Object System.Collections.ArrayList
    $seen = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    $add = {
        param([string] $CandidatePath, [object] $Provenance)
        if ([string]::IsNullOrWhiteSpace($CandidatePath)) { return }
        try { $full = Resolve-AkFullPath $CandidatePath } catch { return }
        if ((Test-AkPathUnder -Path $full -Parent $script:GhRoot) -or -not (Test-Path -LiteralPath $full -PathType Leaf)) { return }
        if ($seen.Add($full)) { [void]$items.Add([pscustomobject]@{ Path = $full; Provenance = (Get-AkCanonicalText $Provenance); ProvenanceText = $Provenance }) }
    }
    if ($env:ProgramFiles) { & $add (Join-Path $env:ProgramFiles 'GitHub CLI\gh.exe') (New-AkLanguageText -Key 'windows.source_tools.extra_007') }
    if ($env:LOCALAPPDATA) { & $add (Join-Path $env:LOCALAPPDATA 'Programs\GitHub CLI\gh.exe') (New-AkLanguageText -Key 'windows.source_tools.extra_009') }
    $cmd = Get-Command gh.exe -ErrorAction SilentlyContinue
    if ($cmd) { & $add $cmd.Source (New-AkLanguageText -Key 'windows.source_tools.extra_010') }
    return @($items.ToArray())
}

function Select-AkGitAndGhSources {
    $canPrompt = Test-AkCanPrompt
    $gitCandidates = @()
    if ($canPrompt -or $script:GitMode -eq 'external') { $gitCandidates = @(Get-AkExternalGitCandidates) }
    if (-not $script:GitModeExplicit -and [string]::IsNullOrWhiteSpace($script:GitPath) -and $canPrompt) {
        Write-Host ''
        Write-Host (Get-AkWord -Key 'windows.source_tools.message_004')
        Write-Host ((Get-AkWord -Key 'windows.source_tools.message_005') -f $script:GitRoot)
        Write-Host (Get-AkWord -Key 'windows.source_tools.message_006')
        Write-Host (Get-AkWord -Key 'windows.source_tools.message_007')
        for ($i = 0; $i -lt $gitCandidates.Count; $i++) { Write-Host ((Get-AkWord -Key 'windows.source_tools.message_008') -f ($i + 2), (Get-AkRetainedText -Value $gitCandidates[$i].ProvenanceText -Canonical $gitCandidates[$i].Provenance), $gitCandidates[$i].Path) }
        Write-Host (Get-AkWord -Key 'windows.source_tools.message_009')
        while ($true) {
            $answer = ([string](Read-Host (Get-AkWord -Key 'windows.source_tools.message_010'))).Trim()
            if ([string]::IsNullOrWhiteSpace($answer) -or $answer -eq '1') { $script:GitMode = 'managed'; break }
            if ($answer -match '^[Cc]$') {
                $script:GitMode = 'external'
                $script:GitPath = Resolve-AkExternalExecutable -Path ([string](Read-Host (Get-AkWord -Key 'windows.source_tools.message_011'))).Trim() -Label 'Git'
                break
            }
            if ($answer -match '^\d+$') {
                $idx = [int]$answer - 2
                if ($idx -ge 0 -and $idx -lt $gitCandidates.Count) {
                    $script:GitMode = 'external'
                    $script:GitPath = $gitCandidates[$idx].Path
                    break
                }
            }
            Write-Warn (Get-AkWord -Key 'windows.source_tools.message_012')
        }
    }
    if ($script:GitMode -eq 'external') {
        if ([string]::IsNullOrWhiteSpace($script:GitPath)) { throw (New-AkLanguageError -Key 'windows.source_tools.message_013') }
        $script:GitPath = Resolve-AkExternalExecutable -Path $script:GitPath -Label 'Git'
        $gitMatch = $gitCandidates | Where-Object { $_.Path.Equals($script:GitPath, [StringComparison]::OrdinalIgnoreCase) } | Select-Object -First 1
        $script:GitProvenance = if ($gitMatch) { [string]$gitMatch.Provenance } else { 'custom external Git path' }
    } else {
        $script:GitProvenance = 'Agent Kaizen-managed PortableGit'
    }

    $ghCandidates = @()
    if ($canPrompt -or $script:GhMode -eq 'external') { $ghCandidates = @(Get-AkExternalGhCandidates) }
    if (-not $script:GhModeExplicit -and [string]::IsNullOrWhiteSpace($script:GhPath) -and $canPrompt) {
        Write-Host ''
        Write-Host (Get-AkWord -Key 'windows.source_tools.message_014')
        Write-Host (Get-AkWord -Key 'windows.source_tools.message_015')
        Write-Host ((Get-AkWord -Key 'windows.source_tools.message_016') -f $script:GhRoot)
        Write-Host (Get-AkWord -Key 'windows.source_tools.message_017')
        Write-Host (Get-AkWord -Key 'windows.source_tools.message_018')
        for ($i = 0; $i -lt $ghCandidates.Count; $i++) { Write-Host ((Get-AkWord -Key 'windows.source_tools.message_019') -f ($i + 3), (Get-AkRetainedText -Value $ghCandidates[$i].ProvenanceText -Canonical $ghCandidates[$i].Provenance), $ghCandidates[$i].Path) }
        Write-Host (Get-AkWord -Key 'windows.source_tools.message_020')
        while ($true) {
            $answer = ([string](Read-Host (Get-AkWord -Key 'windows.source_tools.message_021'))).Trim()
            if ([string]::IsNullOrWhiteSpace($answer) -or $answer -eq '1') { $script:GhMode = 'managed'; break }
            if ($answer -eq '2') { $script:GhMode = 'skip'; break }
            if ($answer -match '^[Cc]$') {
                $script:GhMode = 'external'
                $script:GhPath = Resolve-AkExternalExecutable -Path ([string](Read-Host (Get-AkWord -Key 'windows.source_tools.message_022'))).Trim() -Label 'GitHub CLI'
                break
            }
            if ($answer -match '^\d+$') {
                $idx = [int]$answer - 3
                if ($idx -ge 0 -and $idx -lt $ghCandidates.Count) {
                    $script:GhMode = 'external'
                    $script:GhPath = $ghCandidates[$idx].Path
                    break
                }
            }
            Write-Warn (Get-AkWord -Key 'windows.source_tools.message_023')
        }
    }
    if ($script:GhMode -eq 'external') {
        if ([string]::IsNullOrWhiteSpace($script:GhPath)) { throw (New-AkLanguageError -Key 'windows.source_tools.message_024') }
        $script:GhPath = Resolve-AkExternalExecutable -Path $script:GhPath -Label 'GitHub CLI'
        $ghMatch = $ghCandidates | Where-Object { $_.Path.Equals($script:GhPath, [StringComparison]::OrdinalIgnoreCase) } | Select-Object -First 1
        $script:GhProvenance = if ($ghMatch) { [string]$ghMatch.Provenance } else { 'custom external GitHub CLI path' }
    } elseif ($script:GhMode -eq 'skip') {
        $script:GhProvenance = 'skipped by user'
    } else {
        $script:GhProvenance = 'Agent Kaizen-managed GitHub CLI'
    }
}

function Resolve-GitExe {
    if ($script:GitMode -eq 'external') { return (Resolve-AkExternalExecutable -Path $script:GitPath -Label 'Git') }
    $managed = Join-Path $script:GitRoot 'cmd\git.exe'
    if (Test-AkManagedGitReady -Path $managed) { return $managed }
    return $null
}

function Get-AkExecutableVersionText {
    param([Parameter(Mandatory)][string] $Path, [string[]] $ArgumentList = @('--version'))
    if ($PlanOnly -or $SelfTest -or $NoExternalActions) { return $null }
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $null }
    try {
        $output = @(& $Path @ArgumentList 2>$null)
        $exitCode = $LASTEXITCODE
        if ($exitCode -ne 0 -or $output.Count -eq 0) { return $null }
        return (($output | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ }) -join ' ').Trim()
    } catch {
        return $null
    }
}

function Test-AkManagedGitReady {
    param([Parameter(Mandatory)][string] $Path)
    $version = Get-AkExecutableVersionText -Path $Path
    $reportedVersion = $script:PinnedGitVersion -replace '\.(\d+)$', '.windows.$1'
    $pattern = '(?i)\bgit version ' + [regex]::Escape($reportedVersion) + '\b'
    return (-not [string]::IsNullOrWhiteSpace($version) -and $version -match $pattern)
}

function Test-AkManagedGhReady {
    param([Parameter(Mandatory)][string] $Path)
    $version = Get-AkExecutableVersionText -Path $Path
    $pattern = '(?i)\bgh version ' + [regex]::Escape($script:PinnedGhVersion) + '\b'
    return (-not [string]::IsNullOrWhiteSpace($version) -and $version -match $pattern)
}

function Test-AkExternalGitReady {
    param([Parameter(Mandatory)][string] $Path)
    $version = Get-AkExecutableVersionText -Path $Path
    return (-not [string]::IsNullOrWhiteSpace($version) -and $version -match '(?i)^git version \d')
}

function Test-AkExternalGhReady {
    param([Parameter(Mandatory)][string] $Path)
    $version = Get-AkExecutableVersionText -Path $Path
    return (-not [string]::IsNullOrWhiteSpace($version) -and $version -match '(?i)^gh version \d')
}

function Move-AkManagedRootIntoPlace {
    param(
        [Parameter(Mandatory)][string] $StagedRoot,
        [Parameter(Mandatory)][string] $Destination,
        [Parameter(Mandatory)][object] $Label
    )
    $labelText = $Label
    $Label = Get-AkCanonicalText $Label
    if (-not (Test-AkPathUnder -Path $StagedRoot -Parent $script:WorkRoot)) { throw (New-AkLanguageError -Key 'windows.source_tools.message_025' -Values @($labelText; "$StagedRoot")) }
    if (-not (Test-AkPathUnder -Path $Destination -Parent $script:DevRoot)) { throw (New-AkLanguageError -Key 'windows.source_tools.message_026' -Values @($labelText; "$Destination")) }
    $backup = $null
    try {
        if (Test-Path -LiteralPath $Destination) {
            $backup = "{0}.replaced-{1}-{2}" -f $Destination, (Get-Date -Format 'yyyyMMdd-HHmmss'), [guid]::NewGuid().ToString('N')
            Move-Item -LiteralPath $Destination -Destination $backup
        }
        Move-Item -LiteralPath $StagedRoot -Destination $Destination
    } catch {
        $promotionError = $_
        if ($backup -and -not (Test-Path -LiteralPath $Destination) -and (Test-Path -LiteralPath $backup)) {
            try { Move-Item -LiteralPath $backup -Destination $Destination } catch {
                throw (New-AkLanguageError -Key 'windows.source_tools.message_027' -Values @($labelText; (Get-AkExceptionText -Exception $promotionError.Exception -Canonical "$($promotionError.Exception.Message)"); (Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
            }
        }
        throw $promotionError
    }
    if ($backup) { Add-AkSupportLine ("Previous invalid {0} retained at: {1}" -f $Label, $backup) }
}

function Install-GitDirect {
    Assert-ExternalAllowed (New-AkLanguageText -Key 'windows.source_tools.extra_024')
    $arch = Get-AkCpuArch
    if ($arch -ne 'x64' -and $arch -ne 'arm64') { throw (New-AkLanguageError -Key 'windows.source_tools.message_028' -Values @("$arch")) }
    $uri = if ($arch -eq 'arm64') { $script:PinnedGitPortableUriArm64 } else { $script:PinnedGitPortableUri }
    $sha = if ($arch -eq 'arm64') { $script:PinnedGitPortableSha256Arm64 } else { $script:PinnedGitPortableSha256 }
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\git'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    $archive = Join-Path $downloadRoot ([IO.Path]::GetFileName(([Uri]$uri).LocalPath))
    Invoke-AkDownload -Uri $uri -OutFile $archive -Label 'PortableGit' -Verify exe -MinimumBytes 20MB -ExpectedSha256 $sha
    $stage = Join-Path $downloadRoot ("staging-{0}-{1}" -f $script:PinnedGitVersion, [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $stage -Force | Out-Null
    $extractExitCode = Invoke-AkInstaller -FilePath $archive -ArgumentList @("-o$stage", '-y') -Note 'Extract pinned PortableGit into a DEVROOT staging directory.'
    if ($extractExitCode -ne 0) { throw (New-AkLanguageError -Key 'windows.source_tools.message_029' -Values @("$extractExitCode"; "$script:LastCommandLogPath")) }
    $stagedGit = Join-Path $stage 'cmd\git.exe'
    if (-not (Test-Path -LiteralPath $stagedGit -PathType Leaf)) { throw (New-AkLanguageError -Key 'windows.source_tools.message_030' -Values @("$stagedGit")) }
    Invoke-Native -FilePath $stagedGit -ArgumentList @('--version') -Note 'Validate staged PortableGit.' | Out-Null
    if (-not (Test-AkManagedGitReady -Path $stagedGit)) { throw (New-AkLanguageError -Key 'windows.source_tools.message_031' -Values @("$script:PinnedGitVersion")) }
    Move-AkManagedRootIntoPlace -StagedRoot $stage -Destination $script:GitRoot -Label (New-AkLanguageText -Key 'windows.source_tools.extra_027')
    return (Join-Path $script:GitRoot 'cmd\git.exe')
}

function Ensure-Git {
    $git = Resolve-GitExe
    if ($git -and $script:GitMode -eq 'managed' -and -not (Test-AkManagedGitReady -Path $git)) { $git = $null }
    if (-not $git) {
        if ($script:GitMode -ne 'managed') { throw (New-AkLanguageError -Key 'windows.source_tools.message_032') }
        $git = Install-GitDirect
    }
    if ($script:GitMode -eq 'managed') { Add-AkPathEntry -Dir (Join-Path $script:GitRoot 'cmd') -Prepend }
    Invoke-Native -FilePath $git -ArgumentList @('--version') -Note ("Validate {0} Git." -f $script:GitMode) | Out-Null
    $script:GitVersion = Get-AkExecutableVersionText -Path $git
    if ($script:GitMode -eq 'external' -and -not (Test-AkExternalGitReady -Path $git)) { throw (New-AkLanguageError -Key 'windows.source_tools.message_033' -Values @("$git")) }
    $script:Git = $git
    if ($script:GitMode -eq 'managed') {
        $script:GitSourceUri = if ((Get-AkCpuArch) -eq 'arm64') { $script:PinnedGitPortableUriArm64 } else { $script:PinnedGitPortableUri }
    } else {
        $script:GitSourceUri = 'external executable selected by user'
    }
    Add-AkSupportSection 'Validated Git provider'
    Add-AkSupportLine ("Mode: {0}" -f $script:GitMode)
    Add-AkSupportLine ("Path: {0}" -f $git)
    Add-AkSupportLine ("Version: {0}" -f $script:GitVersion)
    Add-AkSupportLine ("Source: {0}" -f $script:GitSourceUri)
    Write-Ok ((Get-AkWord -Key 'windows.source_tools.extra_030') -f $script:GitMode, $git, $script:GitVersion)
}

function Ensure-Gh {
    if ($script:GhMode -eq 'skip') {
        $script:Gh = $null
        $script:GhVersion = $null
        $script:GhSourceUri = 'skipped by user'
        Set-AkStepSkipped (New-AkLanguageText -Key 'windows.source_tools.extra_032')
        return
    }
    if ($script:GhMode -eq 'external') {
        $gh = Resolve-AkExternalExecutable -Path $script:GhPath -Label 'GitHub CLI'
        Invoke-Native -FilePath $gh -ArgumentList @('--version') -Note 'Validate explicitly selected external GitHub CLI.' | Out-Null
        $script:GhVersion = Get-AkExecutableVersionText -Path $gh
        if (-not (Test-AkExternalGhReady -Path $gh)) { throw (New-AkLanguageError -Key 'windows.source_tools.message_034' -Values @("$gh")) }
        $script:Gh = $gh
        $script:GhSourceUri = 'external executable selected by user'
        Add-AkSupportSection 'Validated GitHub CLI provider'
        Add-AkSupportLine 'Mode: external'
        Add-AkSupportLine ("Path: {0}" -f $script:Gh)
        Add-AkSupportLine ("Version: {0}" -f $script:GhVersion)
        Add-AkSupportLine ("Source: {0}" -f $script:GhSourceUri)
        Write-Ok ((Get-AkWord -Key 'windows.source_tools.extra_037') -f $script:Gh, $script:GhVersion)
        return
    }
    $managed = Join-Path $script:GhRoot 'bin\gh.exe'
    if (-not (Test-AkManagedGhReady -Path $managed)) {
        Assert-ExternalAllowed (New-AkLanguageText -Key 'windows.source_tools.extra_038')
        $arch = Get-AkCpuArch
        if ($arch -ne 'x64' -and $arch -ne 'arm64') { throw (New-AkLanguageError -Key 'windows.source_tools.message_035' -Values @("$arch")) }
        $assetArch = if ($arch -eq 'arm64') { 'arm64' } else { 'amd64' }
        $sha = if ($arch -eq 'arm64') { $script:PinnedGhSha256Arm64 } else { $script:PinnedGhSha256 }
        $fileName = "gh_{0}_windows_{1}.zip" -f $script:PinnedGhVersion, $assetArch
        $uri = "https://github.com/cli/cli/releases/download/v{0}/{1}" -f $script:PinnedGhVersion, $fileName
        $downloadRoot = Join-Path $script:WorkRoot 'downloads\gh'
        New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
        $zip = Join-Path $downloadRoot $fileName
        Invoke-AkDownload -Uri $uri -OutFile $zip -Label 'GitHub CLI' -Verify zip -MinimumBytes 5MB -ExpectedSha256 $sha
        $stage = Join-Path $downloadRoot ("staging-{0}-{1}" -f $script:PinnedGhVersion, [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $stage -Force | Out-Null
        Expand-Archive -LiteralPath $zip -DestinationPath $stage -Force
        # The gh Windows zip layout varies by release: some extract bin\gh.exe at the archive root
        # (flat), older ones nest it under a gh_<version>_windows_<arch>\ wrapper directory. Resolve
        # the layout without assuming either, and keep every candidate under $stage so the
        # Move-AkManagedRootIntoPlace WorkRoot containment check still holds.
        $wrapperRoot = Join-Path $stage ("gh_{0}_windows_{1}" -f $script:PinnedGhVersion, $assetArch)
        $archiveRoot = $null
        if (Test-Path -LiteralPath (Join-Path $stage 'bin\gh.exe') -PathType Leaf) {
            $archiveRoot = $stage
        } elseif (Test-Path -LiteralPath (Join-Path $wrapperRoot 'bin\gh.exe') -PathType Leaf) {
            $archiveRoot = $wrapperRoot
        } else {
            $topDirs = @(Get-ChildItem -LiteralPath $stage -Directory -ErrorAction SilentlyContinue | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'bin\gh.exe') -PathType Leaf })
            if ($topDirs.Count -eq 1) { $archiveRoot = $topDirs[0].FullName }
        }
        if (-not $archiveRoot) {
            $entries = @(Get-ChildItem -LiteralPath $stage -Force -ErrorAction SilentlyContinue | ForEach-Object { $_.Name })
            $entryList = if ($entries.Count -gt 0) { $entries -join ', ' } else { '(none)' }
            throw (New-AkLanguageError -Key 'windows.source_tools.message_036' -Values @("$stage"; "$entryList"))
        }
        $stagedGh = Join-Path $archiveRoot 'bin\gh.exe'
        Invoke-Native -FilePath $stagedGh -ArgumentList @('--version') -Note 'Validate staged GitHub CLI.' | Out-Null
        if (-not (Test-AkManagedGhReady -Path $stagedGh)) { throw (New-AkLanguageError -Key 'windows.source_tools.message_037' -Values @("$script:PinnedGhVersion")) }
        Move-AkManagedRootIntoPlace -StagedRoot $archiveRoot -Destination $script:GhRoot -Label (New-AkLanguageText -Key 'windows.source_tools.extra_041')
        # When the archive was flat, $archiveRoot -eq $stage and the stage was moved into place, so
        # it no longer exists; only clean up the stage when it survived as a separate wrapper parent.
        if (-not ($archiveRoot -eq $stage) -and (Test-Path -LiteralPath $stage)) {
            Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
        }
        $managed = Join-Path $script:GhRoot 'bin\gh.exe'
    }
    $script:Gh = $managed
    Add-AkPathEntry -Dir (Join-Path $script:GhRoot 'bin') -Prepend
    Invoke-Native -FilePath $managed -ArgumentList @('--version') -Note 'Validate managed GitHub CLI.' | Out-Null
    $script:GhVersion = Get-AkExecutableVersionText -Path $managed
    $assetArch = if ((Get-AkCpuArch) -eq 'arm64') { 'arm64' } else { 'amd64' }
    $script:GhSourceUri = "https://github.com/cli/cli/releases/download/v{0}/gh_{0}_windows_{1}.zip" -f $script:PinnedGhVersion, $assetArch
    Add-AkSupportSection 'Validated GitHub CLI provider'
    Add-AkSupportLine 'Mode: managed'
    Add-AkSupportLine ("Path: {0}" -f $managed)
    Add-AkSupportLine ("Version: {0}" -f $script:GhVersion)
    Add-AkSupportLine ("Source: {0}" -f $script:GhSourceUri)
    Write-Ok ((Get-AkWord -Key 'windows.source_tools.extra_044') -f $managed, $script:GhVersion)
}
