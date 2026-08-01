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
        if (-not $src) { throw '-Duplicate requires an existing git-backed Agent Kaizen project under DEVROOT; install the primary project first.' }
        $script:SourceProject = $src
        return
    }

    $existing = Get-AkExistingProject
    if ($existing) {
        if ($interactive) {
            Write-Host ''
            Write-Host "An Agent Kaizen project already exists at: $existing" -ForegroundColor Yellow
            Write-Host ''
            Write-Host 'Duplicate the framework into a new project? (shared engine + its own database)'
            Write-Host '  1) New project - same shared venv (smaller; dependency changes are shared)'
            Write-Host '  2) New project - a separate venv (isolated; installs another dependency environment)'
            Write-Host '  3) No - skip duplication; do a normal Agent Kaizen install/update'
            $choice = ''
            while ($choice -notin @('1', '2', '3')) {
                $choice = ([string](Read-Host 'Choose [1/2/3] (default 3)')).Trim()
                if (-not $choice) { $choice = '3' }
                if ($choice -notin @('1', '2', '3')) { Write-Host '  Please enter 1, 2, or 3.' -ForegroundColor Yellow }
            }
            if ($choice -eq '3') { return }
            $script:DuplicateName = Read-AkProjectName -Prompt 'New project folder name' -Default ''
            $script:DuplicateMode = $true
            $script:SourceProject = $existing
            # Option 2 gets its own venv (named after the project); option 1 shares the kaizen venv.
            $script:NewVenv = if ($choice -eq '2') { $script:DuplicateName } else { '' }
            if (-not $script:ExtensionModeExplicit) { Read-AkExtensionChoice }
        }
        return
    }

    # Fresh install: let an interactive user choose the project folder/workspace name (rename).
    if ($interactive -and [string]::IsNullOrWhiteSpace($ProjectName)) {
        Write-Host ''
        Write-Host 'The project folder holds the Agent Kaizen source, its local database/work records, and its'
        Write-Host 'VS Code workspace. Managed Git, gh, Python, wheels, and setup logs remain sibling resources'
        Write-Host 'under DEVROOT. Renaming this folder changes the project/workspace name, not DEVROOT.'
        $name = Read-AkProjectName -Prompt 'Project folder name' -Default $RepoName
        if ($name -ne $RepoName) {
            $script:RepoName = $name
            $script:RepoPath = Join-Path $script:DevRoot $name
        }
    }
}

function Write-AkMasterConfiguration {
    # Write the flat DEVROOT-local master descriptor the extension reads (rootContext.parseMasterConfiguration):
    # exactly {version:1, masterProject:"$DEVROOT/<forward-slash relative>"}, version a JSON NUMBER, $DEVROOT literal.
    param([Parameter(Mandatory)][string] $Master)
    $relative = (Resolve-AkFullPath $Master).Substring((Resolve-AkFullPath $script:DevRoot).TrimEnd('\').Length).TrimStart('\').Replace('\', '/')
    if ([string]::IsNullOrWhiteSpace($relative)) { throw "Master project is not under DEVROOT: $Master" }
    $config = [ordered]@{ version = 1; masterProject = ('$DEVROOT/' + $relative) }
    $json = ($config | ConvertTo-Json -Compress) + [Environment]::NewLine
    Write-Utf8IfChanged -Path (Join-Path $script:DevRoot 'agent-kaizen-setup\kaizen-extension.json') -Content $json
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
    # Build a new project with linked shared engine entries, copied customizable configuration, its own KAIZEN_REPO_ROOT database, and an optional separate venv; inline modes may lack file-symlink privilege and report any copy fallback.
    $src = $script:SourceProject
    $name = $script:DuplicateName
    if ([string]::IsNullOrWhiteSpace($name)) { throw 'Duplication requires a project name.' }
    if ($name -notmatch '^[A-Za-z0-9._-]+$' -or $name -match '^\.+$') { throw "Invalid project name: $name" }
    if (-not $src -or -not (Test-Path -LiteralPath (Join-Path $src 'kaizen.py'))) { throw 'No source Agent Kaizen project to duplicate from.' }
    $tgt = Join-Path $script:DevRoot $name
    $initialPlan = Resolve-AkDuplicationPlan -Source $src -Target $tgt
    if ($initialPlan.Action -like 'DENY_*') { throw "Duplication plan denied ($($initialPlan.Action)): $($initialPlan.Reason)" }
    Write-Host ''
    Write-Host ("Duplicating {0} -> {1}" -f $src, $tgt) -ForegroundColor Cyan
    if ($initialPlan.ProjectState -eq 'MANAGED') {
        Write-Host '  no-op   : managed project topology (customized files preserved)'
        Place-AkExtension -Master $src -Target $tgt
        Write-AkMasterConfiguration -Master $src
        Write-Host ''
        Write-Ok "Managed Agent Kaizen project validated: $tgt"
        Write-Host ("  Action : {0}" -f $initialPlan.Action)
        Write-Host '  Other project files, wrapper, DB, skills, and workspace were not rewritten.'
        return
    }
    New-Item -ItemType Directory -Path $tgt -Force | Out-Null

    # Linked (shared codebase) vs copied (customizable, per-project) -- same layout, never a blanket copy.
    $copiedEngineItems = New-Object System.Collections.Generic.List[string]
    foreach ($it in @('kaizen.py', 'kaizen_components', 'support_scripts', 'requirements-kaizen.txt', 'Kaizen_System.md')) {
        $s = Join-Path $src $it
        if (Test-Path -LiteralPath $s) {
            $mode = New-AkLink -Target $s -LinkPath (Join-Path $tgt $it)
            if ($mode -eq 'copy') { [void]$copiedEngineItems.Add($it) }
            Write-Host ("  {0,-8}: {1}" -f $mode, $it)
        }
    }
    foreach ($it in @('AGENTS.md', 'CLAUDE.md', 'README.md', 'setup', 'evals', 'docs', 'LICENSE', '.gitignore', '.gitattributes', '.prettierrc.json', '.prettierignore')) {
        $s = Join-Path $src $it
        if (Test-Path -LiteralPath $s) { Copy-Item -LiteralPath $s -Destination (Join-Path $tgt $it) -Recurse -Force; Write-Host "  copy : $it" }
    }
    foreach ($d in @('AI', '.agents\skills', '.claude\skills')) { New-Item -ItemType Directory -Path (Join-Path $tgt $d) -Force | Out-Null }
    $srcSettings = Join-Path $src '.claude\settings.local.json'
    if (Test-Path -LiteralPath $srcSettings) { Copy-Item -LiteralPath $srcSettings -Destination (Join-Path $tgt '.claude') -Force }

    # Venv: shared kaizen venv, or a fresh one for -NewVenv (recreated, not byte-copied).
    $venvPy = $script:VenvPython
    if (-not [string]::IsNullOrWhiteSpace($NewVenv)) {
        if ($NewVenv -notmatch '^[A-Za-z0-9._-]+$' -or $NewVenv -match '^\.+$') { throw "Invalid venv name: $NewVenv" }
        $venvParent = Resolve-AkFullPath (Join-Path $script:DevRoot 'Python\venvs')
        $nvRoot = Resolve-AkFullPath (Join-Path $venvParent $NewVenv)
        if (-not (Test-AkPathUnder -Path $nvRoot -Parent $venvParent) -or $nvRoot.Equals($venvParent, [StringComparison]::OrdinalIgnoreCase)) {
            throw "Resolved venv path must be a strict child of the DEVROOT venv folder: $nvRoot"
        }
        $nvPy = Join-Path $nvRoot 'Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $nvPy)) {
            Invoke-Native -FilePath $script:VenvPython -ArgumentList @('-m', 'venv', $nvRoot) -Note "Create a separate venv for $name." | Out-Null
            Invoke-Native -FilePath $nvPy -ArgumentList @('-m', 'pip', 'install', '--upgrade', 'pip') -Note 'Upgrade pip in the new venv.' -Network | Out-Null
            Invoke-Native -FilePath $nvPy -ArgumentList @('-m', 'pip', 'install', '-r', (Join-Path $src 'requirements-kaizen.txt')) -WorkingDirectory $tgt -Note 'Install dependencies into the new venv.' -Network | Out-Null
        }
        $venvPy = $nvPy
    }
    if (-not (Test-Path -LiteralPath $venvPy)) { throw "Python venv not found: $venvPy. Run a normal install first." }

    Place-AkExtension -Master $src -Target $tgt
    Write-AkMasterConfiguration -Master $src

    # Wrapper: kaizen.cmd sets KAIZEN_REPO_ROOT so the linked engine writes to THIS project's DB.
    $wrapper = "@echo off`r`nsetlocal`r`nset `"KAIZEN_REPO_ROOT=%~dp0`"`r`n`"$venvPy`" `"%~dp0kaizen.py`" %*`r`nendlocal`r`n"
    Write-Utf8IfChanged -Path (Join-Path $tgt 'kaizen.cmd') -Content $wrapper

    # Fresh DB: run the shared engine with KAIZEN_REPO_ROOT pointed at the new project.
    $env:KAIZEN_REPO_ROOT = $tgt
    try {
        Invoke-Native -FilePath $venvPy -ArgumentList @((Join-Path $tgt 'kaizen.py'), 'K1', '--json') -WorkingDirectory $tgt -Note "Initialize the new project's Kaizen DB." | Out-Null
    } finally {
        Remove-Item Env:\KAIZEN_REPO_ROOT -ErrorAction SilentlyContinue
    }

    # Skills into the new project (shared store; download-if-missing + link) via the shared impl.
    Invoke-AkSkillsInto -RepoPath $tgt -VenvPython $venvPy

    # Reuse the normal workspace and launcher writer so profile, venv, root, and current-directory semantics cannot drift.
    $venvName = Split-Path -Leaf (Split-Path -Parent (Split-Path -Parent $venvPy))
    $null = Write-AkWorkspaceArtifacts -RepoPath $tgt -ProjectName $name -WorkspaceLabel $name -VenvName $venvName -RefreshVs

    Write-Host ''
    Write-Ok "New Agent Kaizen project ready: $tgt"
    if ($copiedEngineItems.Count -eq 0) {
        Write-Host ("  Engine : linked from {0} (shared codebase)" -f $src)
    } else {
        Write-Warn ("Engine : mixed links and copies from {0}; copied entries will not track source replacements: {1}" -f $src, ($copiedEngineItems -join ', '))
    }
    Write-Host ("  Venv   : {0}" -f $venvPy)
    Write-Host ("  DB     : {0}\AI\db\kaizen.db (its own)" -f $tgt)
    Write-Host ("  Run    : {0} K1 --json" -f (Join-Path $tgt 'kaizen.cmd'))
    Write-Host ("  Open   : {0}" -f (Join-Path $tgt "open-$name-vscode.cmd"))
}

function Step-Workspace {
    # The build-tools step has already resolved any Visual Studio developer shell; use the shared writer for the workspace and canonical launcher.
    $wsLabel = if ($RepoName -eq 'agent-kaizen') { 'Agent Kaizen' } else { $RepoName }
    $workspace = Write-AkWorkspaceArtifacts -RepoPath $script:RepoPath -ProjectName $RepoName -WorkspaceLabel $wsLabel -VenvName 'kaizen' -RefreshVs
    $hasVs = $workspace.HasVs
    New-Item -ItemType Directory -Path (Join-Path $script:DevRoot 'SKILLS\skills') -Force | Out-Null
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
        Write-Ok "Developer PowerShell launcher written: open-$RepoName-devshell.cmd"
    }
    Write-AkMasterConfiguration -Master $script:RepoPath
    Write-Ok 'Workspace, launcher, and SKILLS folder are present.'
}

function Step-Health {
    $kaizen = Join-Path $script:RepoPath 'kaizen.py'
    if (-not (Test-Path -LiteralPath $kaizen)) {
        throw "Missing kaizen.py: $kaizen"
    }
    Invoke-Native -FilePath $script:VenvPython -ArgumentList @($kaizen, 'K1', '--json') -WorkingDirectory $script:RepoPath -Note 'Initialize/validate Agent Kaizen DB.' | Out-Null
    Invoke-Native -FilePath $script:VenvPython -ArgumentList @($kaizen, 'X5', '--json') -WorkingDirectory $script:RepoPath -Note 'Load private policy context if present.' | Out-Null
    Invoke-Native -FilePath $script:VenvPython -ArgumentList @($kaizen, 'R0', '--json') -WorkingDirectory $script:RepoPath -Note 'Load session digest.' | Out-Null
}

function Pause-IfNeeded {
    if ($ListSteps -or $PlanOnly -or $SelfTest) { return }
    if (-not $NoPause -and (Test-AkCanPrompt)) {
        Write-Host ''
        Read-Host 'Press Enter to close' | Out-Null
    }
}
