# Bounded Windows installer functions: duplication apply.

function Resolve-AkProjectMode {
    # Decide fresh-install-with-optional-rename vs duplicate-from-existing, before any tool prompt.
    $script:DuplicateMode = $false
    $script:DuplicateName = ''
    $script:SourceProject = $null
    $interactive = Test-AkCanPrompt

    if (-not [string]::IsNullOrWhiteSpace($Duplicate)) {
        $script:DuplicateMode = $true
        $script:DuplicateName = $Duplicate
        $src = Get-AkExistingProject
        if (-not $src -and (Test-Path -LiteralPath (Join-Path $script:RepoPath '.git')) -and (Test-Path -LiteralPath (Join-Path $script:RepoPath 'kaizen.py')) -and (Test-Path -LiteralPath (Join-Path $script:RepoPath 'kaizen_components'))) {
            $src = $script:RepoPath
        }
        if (-not $src) { throw (New-AkLanguageError -Key 'windows.duplication_apply.message_001') }
        $script:SourceProject = $src
        Set-AkSetupRoots -ToolRoot $src
        return
    }

    $existing = Get-AkExistingProject
    if ($existing) {
        if ($interactive) {
            Write-Host ''
            Write-Host (Get-AkWord -Key 'windows.duplication_apply.message_002' -Values @("$existing")) -ForegroundColor Yellow
            Write-Host ''
            Write-Host (Get-AkWord -Key 'windows.duplication_apply.message_003')
            Write-Host (Get-AkWord -Key 'windows.duplication_apply.message_004')
            Write-Host (Get-AkWord -Key 'windows.duplication_apply.message_005')
            Write-Host (Get-AkWord -Key 'windows.duplication_apply.message_006')
            $choice = ''
            while ($choice -notin @('1', '2', '3')) {
                $choice = ([string](Read-Host (Get-AkWord -Key 'windows.duplication_apply.message_007'))).Trim()
                if (-not $choice) { $choice = '3' }
                if ($choice -notin @('1', '2', '3')) { Write-Host (Get-AkWord -Key 'windows.duplication_apply.message_008') -ForegroundColor Yellow }
            }
            if ($choice -eq '3') { return }
            $script:DuplicateName = Read-AkProjectName -Prompt (Get-AkWord -Key 'windows.duplication_apply.extra_001') -Default ''
            $script:DuplicateMode = $true
            $script:SourceProject = $existing
            Set-AkSetupRoots -ToolRoot $existing
            # Option 2 gets its own venv (named after the project); option 1 shares the kaizen venv.
            $script:NewVenv = if ($choice -eq '2') { $script:DuplicateName } else { '' }
            if (-not $script:ExtensionModeExplicit) { Read-AkExtensionChoice }
        }
        return
    }

    # Fresh install: let an interactive user choose the project folder/workspace name (rename).
    if ($interactive -and [string]::IsNullOrWhiteSpace($ProjectName)) {
        Write-Host ''
        Write-Host (Get-AkWord -Key 'windows.duplication_apply.message_009')
        Write-Host (Get-AkWord -Key 'windows.duplication_apply.message_010')
        Write-Host (Get-AkWord -Key 'windows.duplication_apply.message_011')
        $name = Read-AkProjectName -Prompt (Get-AkWord -Key 'windows.duplication_apply.extra_002') -Default $RepoName
        if ($name -ne $RepoName) {
            $script:RepoName = $name
            $script:RepoPath = Join-Path $script:DevRoot $name
            Set-AkSetupRoots -ToolRoot $script:RepoPath
        }
    }
}

function Write-AkWorkspaceArtifacts {
    # Write the shared workspace template and canonical launcher for a project; return whether a Visual Studio developer shell was embedded.
    param(
        [Parameter(Mandatory)][string] $RepoPath,
        [Parameter(Mandatory)][string] $ProjectName,
        [Parameter(Mandatory)][string] $WorkspaceLabel,
        [Parameter(Mandatory)][string] $VenvName,
        [switch] $RefreshVs
    )
    $workspaceDir = Join-Path $RepoPath '_workspace'
    New-Item -ItemType Directory -Path $workspaceDir -Force | Out-Null
    $hasVs = ($script:VsInstallPath -and $script:VsDevShellModule -and (Test-Path -LiteralPath $script:VsDevShellModule))
    if ($RefreshVs -and -not $hasVs) {
        try { $null = Get-AkVsDevShell } catch {}
        $hasVs = ($script:VsInstallPath -and $script:VsDevShellModule -and (Test-Path -LiteralPath $script:VsDevShellModule))
    }
    $devShellPrefix = ''
    if ($hasVs) {
        $dllJson = $script:VsDevShellModule.Replace('\', '\\')
        $rootJson = $script:VsInstallPath.Replace('\', '\\')
        $vsArchitecture = Get-AkVsShellArchitecture
        $devShellPrefix = "Import-Module '$dllJson'; Enter-VsDevShell -VsInstallPath '$rootJson' -SkipAutomaticLocation -Arch $vsArchitecture -HostArch $vsArchitecture; "
    }
    $workspaceFile = "$ProjectName-tools.code-workspace"
    $workspaceContent = $WorkspaceJson.Replace('__AK_DEVSHELL_PREFIX__', $devShellPrefix).Replace('__AK_WS_LABEL__', $WorkspaceLabel).Replace('__AK_VENV_NAME__', $VenvName)
    $launcherContent = $LauncherCmd.Replace('__AK_WS_FILE__', $workspaceFile)
    Write-Utf8IfChanged -Path (Join-Path $workspaceDir $workspaceFile) -Content ($workspaceContent + [Environment]::NewLine)
    Write-Utf8IfChanged -Path (Join-Path $RepoPath "open-$ProjectName-vscode.cmd") -Content ($launcherContent + [Environment]::NewLine)
    return [pscustomobject]@{ HasVs = [bool]$hasVs; WorkspaceDir = $workspaceDir; WorkspaceFile = $workspaceFile }
}

function Invoke-AkDuplication {
    # Build a new project with linked shared engine entries, copied customizable configuration, its own KAIZEN data plane, and an optional separate venv; inline modes may lack file-symlink privilege and report any copy fallback.
    $src = $script:SourceProject
    $name = $script:DuplicateName
    if ([string]::IsNullOrWhiteSpace($name)) { throw (New-AkLanguageError -Key 'windows.duplication_apply.message_012') }
    if ($name -notmatch '^[A-Za-z0-9._-]+$' -or $name -match '^\.+$') { throw (New-AkLanguageError -Key 'windows.duplication_apply.message_013' -Values @("$name")) }
    if (-not $src -or -not (Test-Path -LiteralPath (Join-Path $src 'kaizen.py'))) { throw (New-AkLanguageError -Key 'windows.duplication_apply.message_014') }
    $tgt = Join-Path $script:DevRoot $name
    $initialPlan = Resolve-AkDuplicationPlan -Source $src -Target $tgt
    if ($initialPlan.Action -like 'DENY_*') { throw (New-AkLanguageError -Key 'windows.duplication_apply.message_015' -Values @("$($initialPlan.Action)"; (Get-AkPlanReasonText $initialPlan))) }
    Write-Host ''
    Write-Host ((Get-AkWord -Key 'windows.duplication_apply.message_016') -f $src, $tgt) -ForegroundColor Cyan
    if ($initialPlan.ProjectState -eq 'MANAGED') {
        Write-Host (Get-AkWord -Key 'windows.duplication_apply.message_017')
        Place-AkExtension -Master $src -Target $tgt
        Write-Host ''
        Write-Ok (Get-AkWord -Key 'windows.duplication_apply.extra_005' -Values @("$tgt"))
        Write-Host ((Get-AkWord -Key 'windows.duplication_apply.message_018') -f $initialPlan.Action)
        Write-Host (Get-AkWord -Key 'windows.duplication_apply.message_019')
        return
    }
    New-Item -ItemType Directory -Path $tgt -Force | Out-Null

    # Linked (shared codebase) vs copied (customizable, per-project), same layout, never a blanket copy.
    $copiedEngineItems = New-Object System.Collections.Generic.List[string]
    foreach ($it in @('kaizen.py', 'kaizen_components', 'requirements-kaizen.txt')) {
        $s = Join-Path $src $it
        if (Test-Path -LiteralPath $s) {
            $mode = New-AkLink -Target $s -LinkPath (Join-Path $tgt $it)
            if ($mode -eq 'copy') { [void]$copiedEngineItems.Add($it) }
            Write-Host ("  {0,-8}: {1}" -f $mode, $it)
        }
    }
    foreach ($it in @('AGENTS.md', 'CLAUDE.md', 'README.md', 'setup', 'evals', 'docs', 'LICENSE', '.gitignore', '.gitattributes', '.prettierrc.json', '.prettierignore')) {
        $s = Join-Path $src $it
        if (Test-Path -LiteralPath $s) { if ($it -eq 'setup') { Copy-AkSetupFolder -Source $s -Destination (Join-Path $tgt $it) } else { Copy-Item -LiteralPath $s -Destination (Join-Path $tgt $it) -Recurse -Force }; Write-Host (Get-AkWord -Key 'windows.duplication_apply.message_020' -Values @("$it")) }
    }
    foreach ($d in @('.agents\skills', '.claude\skills')) { New-Item -ItemType Directory -Path (Join-Path $tgt $d) -Force | Out-Null }
    $srcSettings = Join-Path $src '.claude\settings.local.json'
    if (Test-Path -LiteralPath $srcSettings) { Copy-Item -LiteralPath $srcSettings -Destination (Join-Path $tgt '.claude') -Force }

    # Venv: shared kaizen venv, or a fresh one for -NewVenv (recreated, not byte-copied).
    $venvPy = $script:VenvPython
    if (-not [string]::IsNullOrWhiteSpace($NewVenv)) {
        if ($NewVenv -notmatch '^[A-Za-z0-9._-]+$' -or $NewVenv -match '^\.+$') { throw (New-AkLanguageError -Key 'windows.duplication_apply.message_021' -Values @("$NewVenv")) }
        $venvParent = Resolve-AkFullPath (Join-Path $script:DevRoot 'Python\venvs')
        $nvRoot = Resolve-AkFullPath (Join-Path $venvParent $NewVenv)
        if (-not (Test-AkPathUnder -Path $nvRoot -Parent $venvParent) -or $nvRoot.Equals($venvParent, [StringComparison]::OrdinalIgnoreCase)) {
            throw (New-AkLanguageError -Key 'windows.duplication_apply.message_022' -Values @("$nvRoot"))
        }
        $nvPy = Join-Path $nvRoot 'Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $nvPy)) {
            Invoke-Native -FilePath $script:VenvPython -ArgumentList @('-m', 'venv', $nvRoot) -Note "Create a separate venv for $name." | Out-Null
            Invoke-Native -FilePath $nvPy -ArgumentList @('-m', 'pip', 'install', '--upgrade', 'pip') -Note 'Upgrade pip in the new venv.' -Network | Out-Null
            Invoke-Native -FilePath $nvPy -ArgumentList @('-m', 'pip', 'install', '-r', (Join-Path $src 'requirements-kaizen.txt')) -WorkingDirectory $tgt -Note 'Install dependencies into the new venv.' -Network | Out-Null
        }
        $venvPy = $nvPy
    }
    if (-not (Test-Path -LiteralPath $venvPy)) { throw (New-AkLanguageError -Key 'windows.duplication_apply.message_023' -Values @("$venvPy")) }

    Place-AkExtension -Master $src -Target $tgt

    # Wrapper: kaizen.cmd sets KAIZEN so the linked engine keeps THIS project's data plane local.
    $wrapper = "@echo off`r`nsetlocal`r`nset `"KAIZEN=%~dp0`"`r`n`"$venvPy`" `"%~dp0kaizen.py`" %*`r`nendlocal`r`n"
    Write-Utf8IfChanged -Path (Join-Path $tgt 'kaizen.cmd') -Content $wrapper

    # Fresh DB: run the shared engine with KAIZEN pointed at the new project.
    $env:KAIZEN = $tgt
    try {
        Invoke-Native -FilePath $venvPy -ArgumentList @((Join-Path $tgt 'kaizen.py'), 'manage', 'database', 'reconcile', '--output_json') -WorkingDirectory $tgt -Note "Initialize the new project's Kaizen DB." | Out-Null
    } finally {
        Remove-Item Env:\KAIZEN -ErrorAction SilentlyContinue
    }

    # Skills into the new project (shared store; download-if-missing + link) via the shared impl.
    Invoke-AkSkillsInto -RepoPath $tgt

    # Reuse the normal workspace and launcher writer so profile, venv, root, and current-directory semantics cannot drift.
    $venvName = Split-Path -Leaf (Split-Path -Parent (Split-Path -Parent $venvPy))
    $null = Write-AkWorkspaceArtifacts -RepoPath $tgt -ProjectName $name -WorkspaceLabel $name -VenvName $venvName -RefreshVs

    Write-Host ''
    Write-Ok (Get-AkWord -Key 'windows.duplication_apply.extra_013' -Values @("$tgt"))
    if ($copiedEngineItems.Count -eq 0) {
        Write-Host ((Get-AkWord -Key 'windows.duplication_apply.message_024') -f $src)
    } else {
        Write-Warn ((Get-AkWord -Key 'windows.duplication_apply.message_025') -f $src, ($copiedEngineItems -join ', '))
    }
    Write-Host ((Get-AkWord -Key 'windows.duplication_apply.message_026') -f $venvPy)
    Write-Host ((Get-AkWord -Key 'windows.duplication_apply.message_027') -f $tgt)
    Write-Host ((Get-AkWord -Key 'windows.duplication_apply.message_028') -f (Join-Path $tgt 'kaizen.cmd'))
    Write-Host ((Get-AkWord -Key 'windows.duplication_apply.message_029') -f (Join-Path $tgt "open-$name-vscode.cmd"))
}

function Step-Workspace {
    # The build-tools step has already resolved any Visual Studio developer shell; use the shared writer for the workspace and canonical launcher.
    $wsLabel = if ($RepoName -eq 'agent-kaizen') { 'Agent Kaizen' } else { $RepoName }
    $workspace = Write-AkWorkspaceArtifacts -RepoPath $script:RepoPath -ProjectName $RepoName -WorkspaceLabel $wsLabel -VenvName 'kaizen' -RefreshVs
    $hasVs = $workspace.HasVs
    New-Item -ItemType Directory -Path (Join-Path $script:DevRoot 'SKILLS') -Force | Out-Null
    # When VS Build Tools were installed, drop a Developer PowerShell launcher that enters the VS
    # dev environment (cl.exe / MSVC on PATH) and activates the shared venv.
    if ($hasVs) {
        $activate = Join-Path $script:VenvRoot 'Scripts\Activate.ps1'
        $vsArchitecture = Get-AkVsShellArchitecture
        $devShellCmd = @"
@echo off
setlocal
powershell.exe -NoExit -NoProfile -ExecutionPolicy Bypass -Command "Import-Module '$($script:VsDevShellModule)'; Enter-VsDevShell -VsInstallPath '$($script:VsInstallPath)' -SkipAutomaticLocation -Arch $vsArchitecture -HostArch $vsArchitecture; if (Test-Path '$activate') { & '$activate' }; Set-Location '$($script:RepoPath)'"
endlocal
"@
        Write-Utf8IfChanged -Path (Join-Path $script:RepoPath "open-$RepoName-devshell.cmd") -Content ($devShellCmd + [Environment]::NewLine)
        Write-Ok (Get-AkWord -Key 'windows.duplication_apply.extra_016' -Values @("$RepoName"))
    }
    Write-Ok (Get-AkWord -Key 'windows.duplication_apply.extra_017')
}

function Step-Health {
    $kaizen = Join-Path $script:RepoPath 'kaizen.py'
    if (-not (Test-Path -LiteralPath $kaizen)) {
        throw (New-AkLanguageError -Key 'windows.duplication_apply.message_030' -Values @("$kaizen"))
    }
    Invoke-Native -FilePath $script:VenvPython -ArgumentList @($kaizen, 'manage', 'database', 'reconcile', '--output_json') -WorkingDirectory $script:RepoPath -Note 'Initialize/validate Agent Kaizen DB.' | Out-Null
    Invoke-Native -FilePath $script:VenvPython -ArgumentList @($kaizen, 'manage', 'harness', 'status', '--output_json') -WorkingDirectory $script:RepoPath -Note 'Load harness status.' | Out-Null
}

function Pause-IfNeeded {
    if ($ListSteps -or $PlanOnly -or $SelfTest) { return }
    if (-not $NoPause -and (Test-AkCanPrompt)) {
        Write-Host ''
        Read-Host (Get-AkWord -Key 'windows.duplication_apply.message_031') | Out-Null
    }
}

function Copy-AkSetupFolder {
    # Copy a setup folder into a new project, leaving out the source project's installer logs, state and downloads.
    param([Parameter(Mandatory)][string] $Source, [Parameter(Mandatory)][string] $Destination)
    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    foreach ($entry in @(Get-ChildItem -LiteralPath $Source -Force)) {
        if ($entry.PSIsContainer -and $entry.Name -in @('logs', 'state', 'downloads')) { continue }
        Copy-Item -LiteralPath $entry.FullName -Destination (Join-Path $Destination $entry.Name) -Recurse -Force
    }
}
