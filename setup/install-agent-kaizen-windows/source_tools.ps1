# Bounded Windows installer functions: source tools.

function Resolve-AkExternalExecutable {
    param([Parameter(Mandatory)][string] $Path, [Parameter(Mandatory)][string] $Label)
    if ([string]::IsNullOrWhiteSpace($Path)) { throw "$Label external mode requires an explicit executable path." }
    if (-not [IO.Path]::IsPathRooted($Path)) { throw "$Label path must be absolute: $Path" }
    $full = Resolve-AkFullPath $Path
    if (-not (Test-Path -LiteralPath $full -PathType Leaf)) { throw "$Label executable was not found: $full" }
    return $full
}

function Get-AkExternalGitCandidates {
    $items = New-Object System.Collections.ArrayList
    $seen = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    $add = {
        param([string] $CandidatePath, [string] $Provenance)
        if ([string]::IsNullOrWhiteSpace($CandidatePath)) { return }
        try { $full = Resolve-AkFullPath $CandidatePath } catch { return }
        if ((Test-AkPathUnder -Path $full -Parent $script:GitRoot) -or -not (Test-Path -LiteralPath $full -PathType Leaf)) { return }
        if ($seen.Add($full)) { [void]$items.Add([pscustomobject]@{ Path = $full; Provenance = $Provenance }) }
    }
    if ($env:ProgramFiles) { & $add (Join-Path $env:ProgramFiles 'Git\cmd\git.exe') 'system Git for Windows' }
    if (${env:ProgramFiles(x86)}) { & $add (Join-Path ${env:ProgramFiles(x86)} 'Git\cmd\git.exe') '32-bit system Git for Windows' }
    if ($env:LOCALAPPDATA) {
        & $add (Join-Path $env:LOCALAPPDATA 'Programs\Git\cmd\git.exe') 'user-installed Git for Windows'
        $desktopRoot = Join-Path $env:LOCALAPPDATA 'GitHubDesktop'
        if (Test-Path -LiteralPath $desktopRoot) {
            foreach ($app in @(Get-ChildItem -LiteralPath $desktopRoot -Directory -Filter 'app-*' -ErrorAction SilentlyContinue | Sort-Object Name -Descending)) {
                & $add (Join-Path $app.FullName 'resources\app\git\cmd\git.exe') 'GitHub Desktop-bundled Git (Desktop-owned and update-coupled)'
            }
        }
    }
    $cmd = Get-Command git.exe -ErrorAction SilentlyContinue
    if ($cmd) { & $add $cmd.Source 'Git found on PATH' }
    return @($items.ToArray())
}

function Get-AkExternalGhCandidates {
    $items = New-Object System.Collections.ArrayList
    $seen = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    $add = {
        param([string] $CandidatePath, [string] $Provenance)
        if ([string]::IsNullOrWhiteSpace($CandidatePath)) { return }
        try { $full = Resolve-AkFullPath $CandidatePath } catch { return }
        if ((Test-AkPathUnder -Path $full -Parent $script:GhRoot) -or -not (Test-Path -LiteralPath $full -PathType Leaf)) { return }
        if ($seen.Add($full)) { [void]$items.Add([pscustomobject]@{ Path = $full; Provenance = $Provenance }) }
    }
    if ($env:ProgramFiles) { & $add (Join-Path $env:ProgramFiles 'GitHub CLI\gh.exe') 'system GitHub CLI' }
    if ($env:LOCALAPPDATA) { & $add (Join-Path $env:LOCALAPPDATA 'Programs\GitHub CLI\gh.exe') 'user-installed GitHub CLI' }
    $cmd = Get-Command gh.exe -ErrorAction SilentlyContinue
    if ($cmd) { & $add $cmd.Source 'GitHub CLI found on PATH' }
    return @($items.ToArray())
}

function Select-AkGitAndGhSources {
    $canPrompt = Test-AkCanPrompt
    $gitCandidates = @()
    if ($canPrompt -or $script:GitMode -eq 'external') { $gitCandidates = @(Get-AkExternalGitCandidates) }
    if (-not $script:GitModeExplicit -and [string]::IsNullOrWhiteSpace($script:GitPath) -and $canPrompt) {
        Write-Host ''
        Write-Host 'Git is the required version-control CLI Agent Kaizen uses to clone and update repositories.'
        Write-Host ("The default is an Agent Kaizen-managed PortableGit copy under: {0}" -f $script:GitRoot)
        Write-Host 'Managed Git is prepended to PATH. External copies remain owned and updated by their other application.'
        Write-Host '  1) Install/use DEVROOT-managed Git [default]'
        for ($i = 0; $i -lt $gitCandidates.Count; $i++) { Write-Host ("  {0}) Reuse {1}: {2}" -f ($i + 2), $gitCandidates[$i].Provenance, $gitCandidates[$i].Path) }
        Write-Host '  C) Reuse a custom absolute git.exe path'
        while ($true) {
            $answer = ([string](Read-Host 'Git source')).Trim()
            if ([string]::IsNullOrWhiteSpace($answer) -or $answer -eq '1') { $script:GitMode = 'managed'; break }
            if ($answer -match '^[Cc]$') {
                $script:GitMode = 'external'
                $script:GitPath = Resolve-AkExternalExecutable -Path ([string](Read-Host 'Absolute git.exe path')).Trim() -Label 'Git'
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
            Write-Warn 'Choose 1, one of the displayed external numbers, or C.'
        }
    }
    if ($script:GitMode -eq 'external') {
        if ([string]::IsNullOrWhiteSpace($script:GitPath)) { throw 'External Git was selected without a path. Pass -GitPath <absolute-git.exe>.' }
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
        Write-Host 'GitHub CLI (gh) is separate from Git and GitHub Desktop. It supports GitHub authentication, pull requests, issues, Actions, and APIs.'
        Write-Host 'Installing gh does not sign you in. GitHub Desktop never satisfies this component.'
        Write-Host ("The default is an Agent Kaizen-managed copy under: {0}" -f $script:GhRoot)
        Write-Host '  1) Install/use DEVROOT-managed GitHub CLI [default]'
        Write-Host '  2) Skip GitHub CLI'
        for ($i = 0; $i -lt $ghCandidates.Count; $i++) { Write-Host ("  {0}) Reuse {1}: {2}" -f ($i + 3), $ghCandidates[$i].Provenance, $ghCandidates[$i].Path) }
        Write-Host '  C) Reuse a custom absolute gh.exe path'
        while ($true) {
            $answer = ([string](Read-Host 'GitHub CLI source')).Trim()
            if ([string]::IsNullOrWhiteSpace($answer) -or $answer -eq '1') { $script:GhMode = 'managed'; break }
            if ($answer -eq '2') { $script:GhMode = 'skip'; break }
            if ($answer -match '^[Cc]$') {
                $script:GhMode = 'external'
                $script:GhPath = Resolve-AkExternalExecutable -Path ([string](Read-Host 'Absolute gh.exe path')).Trim() -Label 'GitHub CLI'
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
            Write-Warn 'Choose 1, 2, one of the displayed external numbers, or C.'
        }
    }
    if ($script:GhMode -eq 'external') {
        if ([string]::IsNullOrWhiteSpace($script:GhPath)) { throw 'External GitHub CLI was selected without a path. Pass -GhPath <absolute-gh.exe>.' }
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
        [Parameter(Mandatory)][string] $Label
    )
    if (-not (Test-AkPathUnder -Path $StagedRoot -Parent $script:WorkRoot)) { throw "$Label staging root is outside the installer work root: $StagedRoot" }
    if (-not (Test-AkPathUnder -Path $Destination -Parent $script:DevRoot)) { throw "$Label destination is outside DEVROOT: $Destination" }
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
                throw "$Label promotion failed and rollback also failed. Promotion: $($promotionError.Exception.Message); rollback: $($_.Exception.Message)"
            }
        }
        throw $promotionError
    }
    if ($backup) { Add-AkSupportLine ("Previous invalid {0} retained at: {1}" -f $Label, $backup) }
}

function Install-GitDirect {
    Assert-ExternalAllowed 'DEVROOT-managed PortableGit extraction'
    $arch = Get-AkCpuArch
    if ($arch -ne 'x64' -and $arch -ne 'arm64') { throw "Managed Git supports Windows x64 and arm64, not $arch." }
    $uri = if ($arch -eq 'arm64') { $script:PinnedGitPortableUriArm64 } else { $script:PinnedGitPortableUri }
    $sha = if ($arch -eq 'arm64') { $script:PinnedGitPortableSha256Arm64 } else { $script:PinnedGitPortableSha256 }
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\git'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    $archive = Join-Path $downloadRoot ([IO.Path]::GetFileName(([Uri]$uri).LocalPath))
    Invoke-AkDownload -Uri $uri -OutFile $archive -Label 'PortableGit' -Verify exe -MinimumBytes 20MB -ExpectedSha256 $sha
    $stage = Join-Path $script:WorkRoot ("staging\git-{0}-{1}" -f $script:PinnedGitVersion, [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $stage -Force | Out-Null
    $extractExitCode = Invoke-AkInstaller -FilePath $archive -ArgumentList @("-o$stage", '-y') -Note 'Extract pinned PortableGit into a DEVROOT staging directory.'
    if ($extractExitCode -ne 0) { throw "PortableGit extraction failed with exit code $extractExitCode. Review: $script:LastCommandLogPath" }
    $stagedGit = Join-Path $stage 'cmd\git.exe'
    if (-not (Test-Path -LiteralPath $stagedGit -PathType Leaf)) { throw "PortableGit archive did not produce the expected executable: $stagedGit" }
    Invoke-Native -FilePath $stagedGit -ArgumentList @('--version') -Note 'Validate staged PortableGit.' | Out-Null
    if (-not (Test-AkManagedGitReady -Path $stagedGit)) { throw "Staged PortableGit does not report the pinned version $script:PinnedGitVersion." }
    Move-AkManagedRootIntoPlace -StagedRoot $stage -Destination $script:GitRoot -Label 'managed Git'
    return (Join-Path $script:GitRoot 'cmd\git.exe')
}

function Ensure-Git {
    $git = Resolve-GitExe
    if ($git -and $script:GitMode -eq 'managed' -and -not (Test-AkManagedGitReady -Path $git)) { $git = $null }
    if (-not $git) {
        if ($script:GitMode -ne 'managed') { throw 'The explicitly selected external Git executable is unavailable.' }
        $git = Install-GitDirect
    }
    if ($script:GitMode -eq 'managed') { Add-AkPathEntry -Dir (Join-Path $script:GitRoot 'cmd') -Prepend }
    Invoke-Native -FilePath $git -ArgumentList @('--version') -Note ("Validate {0} Git." -f $script:GitMode) | Out-Null
    $script:GitVersion = Get-AkExecutableVersionText -Path $git
    if ($script:GitMode -eq 'external' -and -not (Test-AkExternalGitReady -Path $git)) { throw "The selected external executable does not identify itself as Git: $git" }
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
    Write-Ok ("Git provider: {0}; path: {1}; version: {2}" -f $script:GitMode, $git, $script:GitVersion)
}

function Ensure-Gh {
    if ($script:GhMode -eq 'skip') {
        $script:Gh = $null
        $script:GhVersion = $null
        $script:GhSourceUri = 'skipped by user'
        Set-AkStepSkipped 'GitHub CLI explicitly skipped'
        return
    }
    if ($script:GhMode -eq 'external') {
        $gh = Resolve-AkExternalExecutable -Path $script:GhPath -Label 'GitHub CLI'
        Invoke-Native -FilePath $gh -ArgumentList @('--version') -Note 'Validate explicitly selected external GitHub CLI.' | Out-Null
        $script:GhVersion = Get-AkExecutableVersionText -Path $gh
        if (-not (Test-AkExternalGhReady -Path $gh)) { throw "The selected external executable does not identify itself as GitHub CLI: $gh" }
        $script:Gh = $gh
        $script:GhSourceUri = 'external executable selected by user'
        Add-AkSupportSection 'Validated GitHub CLI provider'
        Add-AkSupportLine 'Mode: external'
        Add-AkSupportLine ("Path: {0}" -f $script:Gh)
        Add-AkSupportLine ("Version: {0}" -f $script:GhVersion)
        Add-AkSupportLine ("Source: {0}" -f $script:GhSourceUri)
        Write-Ok ("GitHub CLI provider: external; path: {0}; version: {1}" -f $script:Gh, $script:GhVersion)
        return
    }
    $managed = Join-Path $script:GhRoot 'bin\gh.exe'
    if (-not (Test-AkManagedGhReady -Path $managed)) {
        Assert-ExternalAllowed 'DEVROOT-managed GitHub CLI extraction'
        $arch = Get-AkCpuArch
        if ($arch -ne 'x64' -and $arch -ne 'arm64') { throw "Managed GitHub CLI supports Windows x64 and arm64, not $arch." }
        $assetArch = if ($arch -eq 'arm64') { 'arm64' } else { 'amd64' }
        $sha = if ($arch -eq 'arm64') { $script:PinnedGhSha256Arm64 } else { $script:PinnedGhSha256 }
        $fileName = "gh_{0}_windows_{1}.zip" -f $script:PinnedGhVersion, $assetArch
        $uri = "https://github.com/cli/cli/releases/download/v{0}/{1}" -f $script:PinnedGhVersion, $fileName
        $downloadRoot = Join-Path $script:WorkRoot 'downloads\gh'
        New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
        $zip = Join-Path $downloadRoot $fileName
        Invoke-AkDownload -Uri $uri -OutFile $zip -Label 'GitHub CLI' -Verify zip -MinimumBytes 5MB -ExpectedSha256 $sha
        $stage = Join-Path $script:WorkRoot ("staging\gh-{0}-{1}" -f $script:PinnedGhVersion, [guid]::NewGuid().ToString('N'))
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
            throw "GitHub CLI archive did not produce bin\gh.exe in any recognized layout under $stage. Top-level entries: $entryList"
        }
        $stagedGh = Join-Path $archiveRoot 'bin\gh.exe'
        Invoke-Native -FilePath $stagedGh -ArgumentList @('--version') -Note 'Validate staged GitHub CLI.' | Out-Null
        if (-not (Test-AkManagedGhReady -Path $stagedGh)) { throw "Staged GitHub CLI does not report the pinned version $script:PinnedGhVersion." }
        Move-AkManagedRootIntoPlace -StagedRoot $archiveRoot -Destination $script:GhRoot -Label 'managed GitHub CLI'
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
    Write-Ok ("GitHub CLI provider: managed; path: {0}; version: {1}; authentication is not changed." -f $managed, $script:GhVersion)
}
