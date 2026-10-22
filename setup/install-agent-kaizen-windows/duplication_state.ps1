# Bounded Windows installer functions: duplication state.

function Test-AkMasterProjectCandidate {
    param([Parameter(Mandatory)][string] $Path)
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    if (-not $item -or -not $item.PSIsContainer -or (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)) { return $false }
    $engine = Get-Item -LiteralPath (Join-Path $Path 'kaizen.py') -Force -ErrorAction SilentlyContinue
    return [bool]((Test-Path -LiteralPath (Join-Path $Path '.git')) -and $engine -and -not $engine.PSIsContainer -and (($engine.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0) -and (Test-Path -LiteralPath (Join-Path $Path 'kaizen_components') -PathType Container))
}

function Get-AkExistingProject {
    # Prefer the explicitly named repo, otherwise discover one eligible renamed direct child; ambiguity fails closed.
    if ($script:RepoPath -and (Test-AkMasterProjectCandidate -Path $script:RepoPath)) { return $script:RepoPath }
    $candidates = @(Get-ChildItem -LiteralPath $script:DevRoot -Directory -Force -ErrorAction SilentlyContinue | Where-Object { Test-AkMasterProjectCandidate -Path $_.FullName } | Sort-Object FullName)
    if ($candidates.Count -eq 1) { return $candidates[0].FullName }
    if ($candidates.Count -gt 1) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_001') }
    return $null
}

function Read-AkProjectName {
    param([string] $Prompt = (Get-AkWord -Key 'windows.duplication_state.extra_001'), [string] $Default = 'agent-kaizen')
    while ($true) {
        $suffix = if ($Default) { " [$Default]" } else { '' }
        $ans = ([string](Read-Host ($Prompt + $suffix))).Trim()
        if (-not $ans) { $ans = $Default }
        if (-not $ans) { Write-Host (Get-AkWord -Key 'windows.duplication_state.message_002') -ForegroundColor Yellow; continue }
        if ($ans -notmatch '^[A-Za-z0-9._-]+$' -or $ans -match '^\.+$') { Write-Host (Get-AkWord -Key 'windows.duplication_state.message_003') -ForegroundColor Yellow; continue }
        return $ans
    }
}

function Read-AkExtensionChoice {
    # Collect the reversible extension ownership choice; copied identities are explicit so VS Code cannot confuse them with the master.
    Write-Host ''
    Write-Host (Get-AkWord -Key 'windows.duplication_state.message_004')
    Write-Host (Get-AkWord -Key 'windows.duplication_state.message_005')
    Write-Host (Get-AkWord -Key 'windows.duplication_state.message_006')
    $mode = ''
    while ($mode -notin @('1', '2')) {
        $mode = ([string](Read-Host (Get-AkWord -Key 'windows.duplication_state.message_007'))).Trim()
        if (-not $mode) { $mode = '1' }
        if ($mode -notin @('1', '2')) { Write-Host (Get-AkWord -Key 'windows.duplication_state.message_008') -ForegroundColor Yellow }
    }
    if ($mode -eq '1') {
        $script:ExtensionMode = 'link'
        return
    }
    $script:ExtensionMode = 'copy'
    if ([string]::IsNullOrWhiteSpace($script:ExtensionId)) {
        $script:ExtensionId = ([string](Read-Host (Get-AkWord -Key 'windows.duplication_state.message_009'))).Trim()
    }
    if ([string]::IsNullOrWhiteSpace($script:ExtensionDisplayName)) {
        $script:ExtensionDisplayName = ([string](Read-Host (Get-AkWord -Key 'windows.duplication_state.message_010'))).Trim()
    }
}

function New-AkLink {
    # Create a directory junction or file symlink and return its mode; a file-symlink failure falls back to an explicit warned copy so callers can report loss of the shared-codebase contract.
    param([Parameter(Mandatory)][string] $Target, [Parameter(Mandatory)][string] $LinkPath)
    if (Test-Path -LiteralPath $LinkPath) { return 'existing' }
    if (Test-Path -LiteralPath $Target -PathType Container) {
        New-Item -ItemType Junction -Path $LinkPath -Target $Target | Out-Null
        return 'junction'
    } else {
        try {
            New-Item -ItemType SymbolicLink -Path $LinkPath -Target $Target -ErrorAction Stop | Out-Null
            return 'symlink'
        } catch {
            Copy-Item -LiteralPath $Target -Destination $LinkPath -Force
            Write-Warn (Get-AkWord -Key 'windows.duplication_state.message_011' -Values @("$LinkPath"))
            return 'copy'
        }
    }
}

function Get-AkLinkTargetPath {
    param([Parameter(Mandatory)][string] $LinkPath)
    $item = Get-Item -LiteralPath $LinkPath -Force -ErrorAction SilentlyContinue
    if (-not $item -or (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0)) { return $null }
    $rawTarget = [string](@($item.Target) | Select-Object -First 1)
    if ([string]::IsNullOrWhiteSpace($rawTarget)) { return $null }
    if (-not [IO.Path]::IsPathRooted($rawTarget)) { $rawTarget = Join-Path (Split-Path -Parent $LinkPath) $rawTarget }
    return (Resolve-AkFullPath $rawTarget)
}

function Test-AkExactLink {
    param([Parameter(Mandatory)][string] $LinkPath, [Parameter(Mandatory)][string] $Target)
    $actual = Get-AkLinkTargetPath -LinkPath $LinkPath
    if ([string]::IsNullOrWhiteSpace($actual)) { return $false }
    return $actual.Equals((Resolve-AkFullPath $Target), [StringComparison]::OrdinalIgnoreCase)
}

function Move-AkExtensionLinkToQuarantine {
    param([Parameter(Mandatory)][string] $LinkPath, [Parameter(Mandatory)][string] $Target, [Parameter(Mandatory)][string] $TargetProject)
    $fullLink = Resolve-AkFullPath $LinkPath
    $fullProject = Resolve-AkFullPath $TargetProject
    $projectItem = Get-Item -LiteralPath $fullProject -Force -ErrorAction Stop
    if (($projectItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or -not (Split-Path -Parent $fullLink).Equals($fullProject, [StringComparison]::OrdinalIgnoreCase)) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_012' -Values @("$LinkPath")) }
    $quarantine = Join-Path $fullProject ('.vscode_ext.ak-link-{0}' -f [Guid]::NewGuid().ToString('N'))
    try { [IO.Directory]::Move($fullLink, $quarantine) } catch { throw (New-AkLanguageError -Key 'windows.duplication_state.message_013' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)"))) }
    if (Test-AkExactLink -LinkPath $quarantine -Target $Target) { return $quarantine }
    if (-not (Get-Item -LiteralPath $fullLink -Force -ErrorAction SilentlyContinue)) {
        try { [IO.Directory]::Move($quarantine, $fullLink) } catch { throw (New-AkLanguageError -Key 'windows.duplication_state.message_014' -Values @("${fullLink}"; (Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)"))) }
        throw (New-AkLanguageError -Key 'windows.duplication_state.message_015')
    }
    throw (New-AkLanguageError -Key 'windows.duplication_state.message_016' -Values @("$quarantine"))
}

function Restore-AkExtensionLinkFromQuarantine {
    param([Parameter(Mandatory)][string] $Quarantine, [Parameter(Mandatory)][string] $LinkPath, [Parameter(Mandatory)][string] $Target)
    if (-not (Test-AkExactLink -LinkPath $Quarantine -Target $Target)) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_017' -Values @("$Quarantine")) }
    if (Get-Item -LiteralPath $LinkPath -Force -ErrorAction SilentlyContinue) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_018' -Values @("$Quarantine")) }
    try { [IO.Directory]::Move((Resolve-AkFullPath $Quarantine), (Resolve-AkFullPath $LinkPath)) } catch { throw (New-AkLanguageError -Key 'windows.duplication_state.message_019' -Values @("${LinkPath}"; (Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)"))) }
    if (-not (Test-AkExactLink -LinkPath $LinkPath -Target $Target)) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_020' -Values @("$LinkPath")) }
}

function Get-AkDuplicateProjectState {
    param([Parameter(Mandatory)][string] $Source, [Parameter(Mandatory)][string] $Target)
    $targetItem = Get-Item -LiteralPath $Target -Force -ErrorAction SilentlyContinue
    if (-not $targetItem) { return 'ABSENT' }
    if (($targetItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { return 'FOREIGN' }
    if (-not $targetItem.PSIsContainer) { return 'FOREIGN' }
    if (-not (Get-ChildItem -LiteralPath $Target -Force -ErrorAction SilentlyContinue | Select-Object -First 1)) { return 'ABSENT' }
    $required = 0
    foreach ($name in @('kaizen.py', 'kaizen_components', 'requirements-kaizen.txt')) {
        $sourceItemPath = Join-Path $Source $name
        $sourceItem = Get-Item -LiteralPath $sourceItemPath -Force -ErrorAction SilentlyContinue
        if (-not $sourceItem) { continue }
        $required += 1
        $targetItemPath = Join-Path $Target $name
        $candidate = Get-Item -LiteralPath $targetItemPath -Force -ErrorAction SilentlyContinue
        if (-not $candidate) { return 'FOREIGN' }
        if (($candidate.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            if (-not (Test-AkExactLink -LinkPath $targetItemPath -Target $sourceItemPath)) { return 'FOREIGN' }
        } elseif ($sourceItem.PSIsContainer -or $candidate.PSIsContainer) {
            return 'FOREIGN'
        } elseif ((Get-AkFileSha256 -Path $sourceItemPath) -ne (Get-AkFileSha256 -Path $targetItemPath)) {
            return 'FOREIGN'
        }
    }
    if ($required -lt 2) { return 'FOREIGN' }
    return 'MANAGED'
}

function Read-AkExtensionIdentity {
    param([Parameter(Mandatory)][string] $ManifestPath)
    try {
        $package = Get-Content -LiteralPath $ManifestPath -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
    } catch {
        throw (New-AkLanguageError -Key 'windows.duplication_state.message_021' -Values @("${ManifestPath}"; (Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
    }
    $publisher = [string]$package.publisher
    $name = [string]$package.name
    $displayName = [string]$package.displayName
    if ($publisher -notmatch '^[a-z0-9][a-z0-9-]*$' -or $name -notmatch '^[a-z0-9][a-z0-9-]*$') {
        throw (New-AkLanguageError -Key 'windows.duplication_state.message_022' -Values @("$ManifestPath"))
    }
    if ([string]::IsNullOrWhiteSpace($displayName) -or $displayName.Length -gt 100 -or ($displayName.ToCharArray() | Where-Object { [char]::IsControl($_) } | Select-Object -First 1)) {
        throw (New-AkLanguageError -Key 'windows.duplication_state.message_023' -Values @("$ManifestPath"))
    }
    return [pscustomobject]@{ Id = "${publisher}.${name}"; DisplayName = $displayName }
}

function Resolve-AkDuplicationPlan {
    param([Parameter(Mandatory)][string] $Source, [Parameter(Mandatory)][string] $Target)
    $devRoot = if ([string]::IsNullOrWhiteSpace($script:DevRoot)) { Split-Path -Parent (Resolve-AkFullPath $Source) } else { $script:DevRoot }
    $authority = Join-Path $devRoot '*\vscode_ext\package.json'
    $projectState = Get-AkDuplicateProjectState -Source $Source -Target $Target
    $extensionState = 'ABSENT'
    $action = ''
    $reason = ''
    $reasonText = $null
    $existingId = ''
    $existingDisplay = ''
    $srcExt = Join-Path $Source 'vscode_ext'
    $srcManifest = Join-Path $srcExt 'package.json'
    try {
        if (-not (Test-Path -LiteralPath $srcExt -PathType Container)) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_024' -Values @("$srcExt")) }
        $masterIdentity = Read-AkExtensionIdentity -ManifestPath $srcManifest
    } catch {
        $reason = $_.Exception.Message
        $reasonText = Get-AkExceptionText -Exception $_.Exception -Canonical $reason
        return [pscustomobject]@{ ProjectState = $projectState; ExtensionState = $extensionState; Action = 'DENY_MASTER_EXTENSION_UNPROVABLE'; Reason = $reason; ReasonText = $reasonText; CollisionAuthority = $authority; ExistingExtensionId = $existingId }
    }
    $dstExt = Join-Path $Target 'vscode_ext'
    $dstItem = Get-Item -LiteralPath $dstExt -Force -ErrorAction SilentlyContinue
    if ($dstItem) {
        if (($dstItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            $extensionState = if (Test-AkExactLink -LinkPath $dstExt -Target $srcExt) { 'LINK_CURRENT' } else { 'FOREIGN' }
        } elseif ($dstItem.PSIsContainer -and $projectState -eq 'MANAGED') {
            try {
                $existingIdentity = Read-AkExtensionIdentity -ManifestPath (Join-Path $dstExt 'package.json')
                if ($existingIdentity.Id -ne $masterIdentity.Id) {
                    $extensionState = 'COPY_OWNED'
                    $existingId = $existingIdentity.Id
                    $existingDisplay = $existingIdentity.DisplayName
                } else {
                    $extensionState = 'FOREIGN'
                }
            } catch {
                $extensionState = 'FOREIGN'
                $reason = $_.Exception.Message; $reasonText = Get-AkExceptionText -Exception $_.Exception -Canonical $reason
            }
        } else {
            $extensionState = 'FOREIGN'
        }
    }
    if ($projectState -eq 'FOREIGN') {
        $reasonText = (New-AkLanguageText -Key 'windows.duplication_state.extra_005')
        return [pscustomobject]@{ ProjectState = $projectState; ExtensionState = $extensionState; Action = 'DENY_PROJECT_FOREIGN'; Reason = $reasonText.Canonical; ReasonText = $reasonText; CollisionAuthority = $authority; ExistingExtensionId = $existingId }
    }
    if ($extensionState -eq 'FOREIGN') {
        if (-not $reason) { $reasonText = (New-AkLanguageText -Key 'windows.duplication_state.extra_006'); $reason = $reasonText.Canonical }
        return [pscustomobject]@{ ProjectState = $projectState; ExtensionState = $extensionState; Action = 'DENY_EXTENSION_FOREIGN'; Reason = $reason; ReasonText = $reasonText; CollisionAuthority = $authority; ExistingExtensionId = $existingId }
    }
    if ($script:ExtensionMode -eq 'copy') {
        $id = ([string]$script:ExtensionId).Trim()
        $display = ([string]$script:ExtensionDisplayName).Trim()
        if ($id -notmatch '^[a-z0-9][a-z0-9-]*\.[a-z0-9][a-z0-9-]*$') { $reasonText = (New-AkLanguageText -Key 'windows.duplication_state.extra_007'); $reason = $reasonText.Canonical }
        elseif ($id -eq $masterIdentity.Id) { $reasonText = (New-AkLanguageText -Key 'windows.duplication_state.extra_008'); $reason = $reasonText.Canonical }
        elseif ($display.Equals($masterIdentity.DisplayName, [StringComparison]::OrdinalIgnoreCase)) { $reasonText = (New-AkLanguageText -Key 'windows.duplication_state.extra_009'); $reason = $reasonText.Canonical }
        elseif ([string]::IsNullOrWhiteSpace($display) -or $display.Length -gt 100 -or ($display.ToCharArray() | Where-Object { [char]::IsControl($_) } | Select-Object -First 1)) { $reasonText = (New-AkLanguageText -Key 'windows.duplication_state.extra_010'); $reason = $reasonText.Canonical }
        if (-not $reason) {
            $targetManifest = Resolve-AkFullPath (Join-Path $dstExt 'package.json')
            foreach ($project in @(Get-ChildItem -LiteralPath $devRoot -Directory -Force -ErrorAction SilentlyContinue)) {
                if (($project.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { $reasonText = (New-AkLanguageText -Key 'windows.duplication_state.extra_011' -Values @("$($project.FullName)")); $reason = $reasonText.Canonical; break }
                $manifest = Join-Path $project.FullName 'vscode_ext\package.json'
                if (-not (Test-Path -LiteralPath $manifest -PathType Leaf)) { continue }
                if ((Resolve-AkFullPath $manifest).Equals($targetManifest, [StringComparison]::OrdinalIgnoreCase)) { continue }
                try { $candidateIdentity = Read-AkExtensionIdentity -ManifestPath $manifest } catch { $reason = $_.Exception.Message; $reasonText = Get-AkExceptionText -Exception $_.Exception -Canonical $reason; break }
                if ($candidateIdentity.Id -eq $id) { $reasonText = (New-AkLanguageText -Key 'windows.duplication_state.extra_012' -Values @("$manifest")); $reason = $reasonText.Canonical; break }
                if ($candidateIdentity.DisplayName.Equals($display, [StringComparison]::OrdinalIgnoreCase)) { $reasonText = (New-AkLanguageText -Key 'windows.duplication_state.extra_013' -Values @("$manifest")); $reason = $reasonText.Canonical; break }
            }
        }
        if (-not $reason -and $extensionState -eq 'COPY_OWNED' -and ($existingId -ne $id -or $existingDisplay -ne $display)) {
            $reasonText = (New-AkLanguageText -Key 'windows.duplication_state.extra_014' -Values @("${existingId}")); $reason = $reasonText.Canonical
        }
        if ($reason) {
            return [pscustomobject]@{ ProjectState = $projectState; ExtensionState = $extensionState; Action = 'DENY_COPY_IDENTITY'; Reason = $reason; ReasonText = $reasonText; CollisionAuthority = $authority; ExistingExtensionId = $existingId }
        }
        $action = switch ($extensionState) { 'ABSENT' { 'CREATE_COPY' } 'LINK_CURRENT' { 'CONVERT_LINK_TO_COPY' } 'COPY_OWNED' { 'NOOP_COPY' } }
    } else {
        $action = switch ($extensionState) { 'ABSENT' { 'CREATE_LINK' } 'LINK_CURRENT' { 'NOOP_LINK' } 'COPY_OWNED' { 'DENY_COPY_TO_LINK' } }
        if ($action -eq 'DENY_COPY_TO_LINK') { $reasonText = (New-AkLanguageText -Key 'windows.duplication_state.extra_015'); $reason = $reasonText.Canonical }
    }
    return [pscustomobject]@{ ProjectState = $projectState; ExtensionState = $extensionState; Action = $action; Reason = $reason; ReasonText = $reasonText; CollisionAuthority = $authority; ExistingExtensionId = $existingId }
}

function Update-AkDuplicationPlan {
    $target = Join-Path $script:DevRoot $script:DuplicateName
    $script:DuplicationPlan = Resolve-AkDuplicationPlan -Source $script:SourceProject -Target $target
    return $script:DuplicationPlan
}

function Remove-AkExtensionStage {
    param([Parameter(Mandatory)][string] $Stage, [Parameter(Mandatory)][string] $TargetProject)
    $fullStage = Resolve-AkFullPath $Stage
    $fullTarget = Resolve-AkFullPath $TargetProject
    $targetItem = Get-Item -LiteralPath $fullTarget -Force -ErrorAction SilentlyContinue
    if (-not $targetItem -or (($targetItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_025' -Values @("$TargetProject")) }
    if ((Split-Path -Parent $fullStage) -ne $fullTarget -or (Split-Path -Leaf $fullStage) -notlike '.extension.ak-stage-*') { throw (New-AkLanguageError -Key 'windows.duplication_state.message_026' -Values @("$Stage")) }
    if (Get-Item -LiteralPath $fullStage -Force -ErrorAction SilentlyContinue) { Remove-Item -LiteralPath $fullStage -Recurse -Force }
}

function New-AkExtensionCopyStage {
    param([Parameter(Mandatory)][string] $SourceExtension, [Parameter(Mandatory)][string] $TargetProject, [Parameter(Mandatory)][string] $Id, [Parameter(Mandatory)][string] $DisplayName)
    $stage = Join-Path $TargetProject ('.extension.ak-stage-{0}' -f [Guid]::NewGuid().ToString('N'))
    try {
        $targetItem = Get-Item -LiteralPath $TargetProject -Force -ErrorAction Stop
        if (($targetItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_027' -Values @("$TargetProject")) }
        New-Item -ItemType Directory -Path $stage -ErrorAction Stop | Out-Null
        $excludes = @('.git', '__pycache__', 'node_modules', 'out')
        Copy-Item -Path (Join-Path $SourceExtension '*') -Destination $stage -Recurse -Force -Exclude ($excludes + '*.vsix') -ErrorAction Stop
        Get-ChildItem -LiteralPath $stage -Recurse -Force -Directory -ErrorAction SilentlyContinue | Where-Object { $excludes -contains $_.Name } | Sort-Object { $_.FullName.Length } -Descending | ForEach-Object { Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction Stop }
        Get-ChildItem -LiteralPath $stage -Recurse -Filter '*.vsix' -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction Stop
        $pkgPath = Join-Path $stage 'package.json'
        $pkg = Get-Content -LiteralPath $pkgPath -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
        $publisher, $name = $Id.Split('.', 2)
        $pkg.publisher = $publisher
        $pkg.name = $name
        $pkg.displayName = $DisplayName
        Write-Utf8NoBom -Path $pkgPath -Content (($pkg | ConvertTo-Json -Depth 100) + [Environment]::NewLine)
        $verified = Read-AkExtensionIdentity -ManifestPath $pkgPath
        if ($verified.Id -ne $Id -or $verified.DisplayName -ne $DisplayName) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_028') }
        return $stage
    } catch {
        try { Remove-AkExtensionStage -Stage $stage -TargetProject $TargetProject } catch {}
        throw
    }
}

function Commit-AkExtensionStage {
    param([Parameter(Mandatory)][string] $Stage, [Parameter(Mandatory)][string] $Destination)
    if (-not (Split-Path -Parent (Resolve-AkFullPath $Stage)).Equals((Split-Path -Parent (Resolve-AkFullPath $Destination)), [StringComparison]::OrdinalIgnoreCase)) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_029') }
    if (Get-Item -LiteralPath $Destination -Force -ErrorAction SilentlyContinue) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_030' -Values @("$Destination")) }
    [IO.Directory]::Move($Stage, $Destination)
}

function Place-AkExtension {
    # Apply only the classified extension action; copied trees are staged and verified before a current link is touched.
    param([Parameter(Mandatory)][string] $Master, [Parameter(Mandatory)][string] $Target)
    $srcExt = Join-Path $Master 'vscode_ext'
    $dstExt = Join-Path $Target 'vscode_ext'
    $plan = Resolve-AkDuplicationPlan -Source $Master -Target $Target
    if ($plan.Action -like 'DENY_*') { throw (New-AkLanguageError -Key 'windows.duplication_state.message_031' -Values @("$($plan.Action)"; "$($plan.Reason)")) }
    if ($plan.Action -eq 'NOOP_LINK' -or $plan.Action -eq 'NOOP_COPY') {
        Write-Host ((Get-AkWord -Key 'windows.duplication_state.message_032') -f $plan.ExtensionState.ToLowerInvariant())
        return
    }
    if ($plan.Action -eq 'CREATE_LINK') {
        $mode = New-AkLink -Target $srcExt -LinkPath $dstExt
        if (-not (Test-AkExactLink -LinkPath $dstExt -Target $srcExt)) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_033' -Values @("$dstExt")) }
        Write-Host ((Get-AkWord -Key 'windows.duplication_state.message_034') -f $mode)
        return
    }
    $id = ([string]$script:ExtensionId).Trim()
    $display = ([string]$script:ExtensionDisplayName).Trim()
    $stage = New-AkExtensionCopyStage -SourceExtension $srcExt -TargetProject $Target -Id $id -DisplayName $display
    $current = Resolve-AkDuplicationPlan -Source $Master -Target $Target
    if ($current.Action -ne $plan.Action -or $current.ExtensionState -ne $plan.ExtensionState) {
        Remove-AkExtensionStage -Stage $stage -TargetProject $Target
        throw (New-AkLanguageError -Key 'windows.duplication_state.message_035')
    }
    $quarantine = $null
    if ($plan.Action -eq 'CONVERT_LINK_TO_COPY') {
        try { $quarantine = Move-AkExtensionLinkToQuarantine -LinkPath $dstExt -Target $srcExt -TargetProject $Target } catch {
            try { Remove-AkExtensionStage -Stage $stage -TargetProject $Target } catch {}
            throw
        }
    }
    try {
        Commit-AkExtensionStage -Stage $stage -Destination $dstExt
    } catch {
        $moveFailure = $_.Exception.Message
        try { Remove-AkExtensionStage -Stage $stage -TargetProject $Target } catch {}
        if ($plan.Action -eq 'CONVERT_LINK_TO_COPY') {
            Restore-AkExtensionLinkFromQuarantine -Quarantine $quarantine -LinkPath $dstExt -Target $srcExt
            throw (New-AkLanguageError -Key 'windows.duplication_state.message_036' -Values @("$moveFailure"))
        }
        throw (New-AkLanguageError -Key 'windows.duplication_state.message_037' -Values @("$moveFailure"))
    }
    if ($plan.Action -eq 'CONVERT_LINK_TO_COPY') {
        if (-not (Test-AkExactLink -LinkPath $quarantine -Target $srcExt)) { throw (New-AkLanguageError -Key 'windows.duplication_state.message_038' -Values @("$quarantine")) }
        Write-Host ((Get-AkWord -Key 'windows.duplication_state.message_039') -f $quarantine)
    }
    Write-Host (Get-AkWord -Key 'windows.duplication_state.message_040')
}
