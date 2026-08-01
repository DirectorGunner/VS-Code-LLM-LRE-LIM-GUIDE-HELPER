# Bounded Windows installer functions: repository.

function Step-Preflight {
    $self = $env:AK_SELF
    $sourceDir = if ($self) { Split-Path -Parent $self } else { '<unknown>' }
    Write-Info "Installer source: $sourceDir"
    Write-Info "Windows Sandbox detected: $(if (Test-WindowsSandbox) { 'yes' } else { 'no' })"
    Write-Info "NoNetwork=$([bool]$NoNetwork); NoExternalActions=$([bool]$NoExternalActions); NoUserEnvWrites=$([bool]$NoUserEnvWrites); NoPrompt=$([bool]$NoPrompt)"
    $sac = Get-AkSmartAppControlState
    $script:SmartAppControl = $sac
    Write-Info "Smart App Control: $sac"
    if ($sac -eq 'Enforce' -or $sac -eq 'Evaluation') {
        Write-Warn "Smart App Control is $sac. It can block unsigned/low-reputation binaries and installer engines, so Git may show a `"Bad Image`" dialog and the Python install may not complete."
        Write-Info 'There is no programmatic bypass. If a tool install fails under Smart App Control,'
        Write-Info 'turn it off in Windows Security > App & browser control > Smart App Control settings, then rerun this installer.'
        Add-AkSupportSection 'Smart App Control'
        Add-AkSupportLine "State: $sac (can block unsigned DLLs and installer engines; may cause tool-install failures)"
    }
    if ($RepoSource -and (Test-Path -LiteralPath $RepoSource)) {
        $attrs = (Get-Item -LiteralPath $RepoSource -Force).Attributes
        if (($attrs -band [IO.FileAttributes]::ReadOnly) -ne 0) {
            Write-Warn 'RepoSource is marked read-only; installer will clone from it and write only under DEVROOT.'
        }
    }
    if ($script:DevRoot -match '^[A-Za-z]:\\?$') {
        throw 'DEVROOT must be a folder path, not only a drive root.'
    }
}

function Step-Repo {
    $source = if ($RepoSource) { $RepoSource } else { $RepoUrl }
    if (Test-Path -LiteralPath (Join-Path $script:RepoPath '.git')) {
        Write-Info "Repository already exists: $script:RepoPath"
        Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'rev-parse', '--is-inside-work-tree') -Note 'Validate existing Agent Kaizen repository.' | Out-Null
        if (-not $UpdateExisting -and -not $Ref) {
            Set-AkStepSkipped 'repository already valid; update not requested (use -UpdateExisting to fetch and fast-forward)'
            return
        }
        $networkSource = Test-NetworkRepoSource $source
        if ($networkSource -and -not $NoNetwork) {
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'fetch', '--all', '--tags', '--prune') -Network -Note 'Refresh existing repository because update intent was explicit.' | Out-Null
        } elseif ($networkSource -and $NoNetwork) {
            if ($UpdateExisting) {
                throw '-UpdateExisting was requested, but -NoNetwork blocks fetching the network repository. Remove one of those flags or provide an explicit local -RepoSource.'
            }
            Write-Warn 'Repository fetch is blocked by -NoNetwork; only already-local refs can be used.'
        } elseif ($UpdateExisting) {
            if (-not (Test-Path -LiteralPath $source)) { throw "Local repository update source is unavailable: $source" }
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'fetch', $source, '--tags', '--prune') -Note 'Refresh existing repository from the explicit local source.' | Out-Null
        }
        if ($Ref) {
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'checkout', $Ref) -Note 'Check out requested Agent Kaizen ref.' | Out-Null
        } elseif ($networkSource -and -not $NoNetwork) {
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'pull', '--ff-only') -Network -Note 'Fast-forward existing repository.' | Out-Null
        } elseif (-not $networkSource -and $UpdateExisting) {
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'merge', '--ff-only', 'FETCH_HEAD') -Note 'Fast-forward existing repository from the explicit local source.' | Out-Null
        } else {
            Set-AkStepSkipped 'repository valid; update requested but network access is disabled'
        }
        return
    }
    if (Test-Path -LiteralPath $script:RepoPath) {
        throw "Target repository folder exists but is not a git repository: $script:RepoPath"
    }
    $cloneArgs = @('clone', $source, $script:RepoPath)
    Invoke-Native -FilePath $script:Git -ArgumentList $cloneArgs -Network:(Test-NetworkRepoSource $source) -Note 'Clone Agent Kaizen repository.' | Out-Null
    if ($Ref) {
        Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'checkout', $Ref) -Note 'Check out requested Agent Kaizen ref.' | Out-Null
    }
}

function Step-Venv {
    if (-not (Test-Path -LiteralPath $script:VenvPython)) {
        New-Item -ItemType Directory -Path (Split-Path -Parent $script:VenvRoot) -Force | Out-Null
        Invoke-Native -FilePath $script:Python -ArgumentList @('-m', 'venv', $script:VenvRoot) -Note 'Create shared Agent Kaizen Python venv.' | Out-Null
    } else {
        Write-Ok "Shared venv already exists: $script:VenvRoot"
    }
    if (-not (Test-Path -LiteralPath $script:VenvPython)) {
        throw "Venv Python was not created: $script:VenvPython"
    }
    Invoke-Native -FilePath $script:VenvPython -ArgumentList @('-c', 'import sys; print(sys.executable)') -Note 'Validate shared venv Python.' | Out-Null
}

function Step-Dependencies {
    $requirements = Join-Path $script:RepoPath 'requirements-kaizen.txt'
    if (-not (Test-Path -LiteralPath $requirements)) {
        throw "Missing requirements file: $requirements"
    }
    # Pre-flight (Verify pillar): skip only when every exact mandatory pin is installed and the
    # PyNaCl, pyturso/turso, and typing-extensions runtime imports all load.
    if (Test-AkPythonDependenciesReady) {
        Write-Ok 'All exact Python dependency pins and runtime imports are already satisfied; skipping.'
        return
    }
    Invoke-Native -FilePath $script:VenvPython -ArgumentList @('-m', 'pip', 'install', '--upgrade', 'pip') -Network -WorkingDirectory $script:RepoPath -Note 'Upgrade pip in shared venv.' | Out-Null

    # Wheel-first: pyturso has no Windows wheel on PyPI, so pip must build it from source unless a
    # prebuilt wheel is provided. Collect local wheel sources for --find-links.
    New-Item -ItemType Directory -Path $script:WheelCache -Force | Out-Null
    $wheelDirs = New-Object System.Collections.Generic.List[string]
    $wheelDirs.Add($script:WheelCache)
    $repoWheels = Join-Path $script:RepoPath 'wheels'
    if (Test-Path -LiteralPath $repoWheels) { $wheelDirs.Add($repoWheels) }
    if ($PyTursoWheelUrl) {
        $whl = Join-Path $script:WheelCache ([IO.Path]::GetFileName(([Uri]$PyTursoWheelUrl).LocalPath))
        Invoke-AkDownload -Uri $PyTursoWheelUrl -OutFile $whl -Label 'pyturso wheel' -Verify zip -MinimumBytes 100KB -ExpectedSha256 $PyTursoWheelSha256
    }
    $compatibleWheel = Get-AkCompatiblePytursoWheel -Directories $wheelDirs.ToArray()
    $haveWheel = -not [string]::IsNullOrWhiteSpace($compatibleWheel)
    $haveInstalledTurso = Test-AkTursoImportReady
    $needsSourceBuild = (-not $haveWheel -and -not $haveInstalledTurso)

    if ($needsSourceBuild) {
        # Source builds need an actually discoverable Rust compiler and VS C/C++ developer shell;
        # merely selecting those earlier steps is not proof that either installation succeeded.
        $cargo = Resolve-RustCargo
        $vsDevShell = Get-AkVsDevShell
        if (-not $cargo -or -not $vsDevShell) {
            Write-Host ''
            Write-Host 'No compatible prebuilt pyturso wheel was found, so this run must compile from source,' -ForegroundColor Red
            Write-Host 'but a complete Rust + Visual Studio C++ build toolchain is not available.' -ForegroundColor Red
            Write-Host 'Rerun and install/repair Rust + Build Tools, or place a compatible prebuilt pyturso wheel in:'
            Write-Host ("  {0}" -f $script:WheelCache)
            Write-Host '(or pass -PyTursoWheelUrl <url> -PyTursoWheelSha256 <sha256>). See setup/SETUP.md.'
            throw 'Cannot install pyturso: no compatible prebuilt wheel, no exact installed binding, and no complete build toolchain.'
        }
        # Enter the VS Developer environment so cl.exe / link.exe / the Windows SDK are on PATH,
        # and make sure cargo is reachable, before pip drives the maturin build.
        Write-Info 'Entering the Visual Studio Developer environment for the native build...'
        if (-not (Enter-AkVsDevEnv)) {
            throw 'Visual Studio Build Tools were found, but the Developer Shell environment could not be activated for the pyturso source build.'
        }
        if ($script:RustRoot) { Add-AkPathEntry (Join-Path $script:RustRoot '.cargo\bin') }
    }

    $pipArgs = New-Object System.Collections.Generic.List[string]
    $pipArgs.AddRange([string[]]@('-m', 'pip', 'install', '--prefer-binary'))
    if ($haveWheel) { $pipArgs.Add('--only-binary=:all:') }
    foreach ($d in $wheelDirs) { $pipArgs.Add('--find-links'); $pipArgs.Add($d) }
    $pipArgs.Add('-r'); $pipArgs.Add($requirements)
    $note = if ($haveWheel) { 'Install Agent Kaizen Python dependencies (pyturso from compatible prebuilt wheel; no local Rust build).' } elseif ($haveInstalledTurso) { 'Repair remaining Agent Kaizen Python dependencies while reusing the exact installed pyturso binding.' } else { 'Install Agent Kaizen Python dependencies (compiling pyturso from source with Rust + VS Build Tools).' }
    Invoke-Native -FilePath $script:VenvPython -ArgumentList $pipArgs.ToArray() -Network -WorkingDirectory $script:RepoPath -Note $note | Out-Null

    if (-not (Test-AkPythonDependenciesReady)) {
        throw 'pip completed, but one or more exact mandatory dependency pins or runtime imports failed validation.'
    }

    if ($needsSourceBuild) {
        # Cache the freshly built wheel so later runs / machines can skip the toolchain.
        try {
            Invoke-Native -FilePath $script:VenvPython -ArgumentList @('-m', 'pip', 'wheel', 'pyturso==0.6.1', '-w', $script:WheelCache) -Network -WorkingDirectory $script:RepoPath -Note 'Cache the built pyturso wheel for reuse.' | Out-Null
        } catch { Write-Warn "Could not cache the built pyturso wheel: $($_.Exception.Message)" }
    }

    # Import smoke check. This is the validation point for whether the native module runs here
    # (e.g. under Smart App Control Enforce), NOT a pre-judgment.
    try {
        Invoke-Native -FilePath $script:VenvPython -ArgumentList @('-c', 'import turso') -WorkingDirectory $script:RepoPath -Note 'Verify the pyturso distribution imports through the turso namespace.' | Out-Null
    } catch {
        Write-Host ''
        Write-Host 'The pyturso distribution installed, but its turso import namespace failed to load.' -ForegroundColor Red
        if ($script:SmartAppControl -eq 'Enforce' -or $script:SmartAppControl -eq 'Evaluation') {
            Write-Host "Smart App Control is $script:SmartAppControl and may be blocking the native module (.pyd)." -ForegroundColor Red
            Write-Host 'The mirrored logs capture the exact error for follow-up.'
        }
        throw
    }
}

function Get-AkAvailableSkills {
    # Live-enumerate the owner's published skill repos: LevyBytes/AI-skill-drafting + AI-SKILL-*.
    # Map each repo to its skill folder name (strip the AI-SKILL- / AI- prefix): AI-SKILL-git -> git,
    # AI-skill-drafting -> skill-drafting. -creplace is case-sensitive so the two forms do not collide. Network/safety/API failures throw; callers must catch.
    Assert-NetworkAllowed 'GitHub skill repo enumeration'
    $repos = Invoke-RestMethod -Uri 'https://api.github.com/users/LevyBytes/repos?per_page=100&type=public' -Headers @{ 'User-Agent' = 'AgentKaizenInstaller'; 'Accept' = 'application/vnd.github+json' } -ErrorAction Stop
    $skills = New-Object System.Collections.Generic.List[object]
    foreach ($r in $repos) {
        $rn = [string]$r.name
        if ($rn -cmatch '^AI-SKILL-' -or $rn -cmatch '^AI-skill-') {
            $name = $rn -creplace '^AI-SKILL-', '' -creplace '^AI-skill-', 'skill-'
            $skills.Add([pscustomobject]@{ Repo = $rn; Name = $name; CloneUrl = [string]$r.clone_url })
        }
    }
    return @($skills | Sort-Object Name)
}

function Invoke-AkSkillsInto {
    # Ask which published skills to install (skill-drafting always). The normal install routes this
    # through the optional-step wrapper, so required skill failures become truthful PARTIAL results.
    # clone each into DEVROOT\SKILLS\skills\<name>, and junction it into the given project's
    # .agents\skills + .claude\skills. Headless/-NoPrompt installs skill-drafting only. Shared by the
    # normal skills step and the duplication flow; NoNetwork/NoExternalActions skip before discovery.
    param([Parameter(Mandatory)][string] $RepoPath, [string] $VenvPython)
        $store = Join-Path $script:DevRoot 'SKILLS'
        $skillsDir = Join-Path $store 'skills'
        New-Item -ItemType Directory -Path $skillsDir -Force | Out-Null

        if ($NoNetwork -or $NoExternalActions) {
            Write-Warn 'Skills download is blocked by installer safety mode; skipping (run setup/link-skills later).'
            Set-AkStepSkipped 'skills download blocked by installer safety mode'
            return
        }
        $git = Resolve-GitExe
        if (-not $git) { throw 'The selected Git provider is unavailable; skills cannot be installed.' }

        $available = @()
        try { $available = @(Get-AkAvailableSkills) } catch { throw "Could not list published skills from GitHub: $($_.Exception.Message)" }
        if (-not $available -or $available.Count -eq 0) { throw 'No published Agent Kaizen skills were returned by GitHub.' }

        # skill-drafting is always installed; the rest come from the prompt (or default headless).
        $selected = New-Object System.Collections.Generic.List[object]
        $drafting = $available | Where-Object { $_.Name -eq 'skill-drafting' } | Select-Object -First 1
        if (-not $drafting) { throw 'The required skill-drafting package was not present in the published skill inventory.' }
        $selected.Add($drafting)
        $optional = @($available | Where-Object { $_.Name -ne 'skill-drafting' })

        if (Test-AkCanPrompt) {
            Write-Host ''
            Write-Host 'Agent Kaizen skills (skill-drafting is always installed):'
            Write-Host ("Skills are reusable agent instruction packages stored once under {0} and linked into this project." -f $skillsDir)
            Write-Host 'Choose only the domains you want agents to discover here; existing skills are validated and are updated only with -UpdateExisting.'
            for ($i = 0; $i -lt $optional.Count; $i++) { Write-Host ("  {0,2}) {1}" -f ($i + 1), $optional[$i].Name) }
            Write-Host ''
            while ($true) {
                $answer = ([string](Read-Host "Enter numbers to add (comma-separated), 'all', or Enter for skill-drafting only")).Trim()
                if (-not $answer) { break }
                if ($answer -eq 'all') { foreach ($o in $optional) { $selected.Add($o) }; break }
                $tokens = @($answer -split '[,\s]+' | Where-Object { $_ })
                $indexes = New-Object System.Collections.Generic.List[int]
                $valid = $tokens.Count -gt 0
                foreach ($tok in $tokens) {
                    if ($tok -notmatch '^\d+$') { $valid = $false; break }
                    $idx = [int]$tok - 1
                    if ($idx -lt 0 -or $idx -ge $optional.Count) { $valid = $false; break }
                    $indexes.Add($idx)
                }
                if (-not $valid) { Write-Warn "Use 'all' or displayed skill numbers only."; continue }
                foreach ($idx in $indexes) { $selected.Add($optional[$idx]) }
                break
            }
        } else {
            Write-Info 'Non-interactive mode: installing skill-drafting only.'
        }

        $mirrors = @((Join-Path $RepoPath '.agents\skills'), (Join-Path $RepoPath '.claude\skills'))
        foreach ($m in $mirrors) { New-Item -ItemType Directory -Path $m -Force | Out-Null }
        $linked = 0
        $changed = $false
        foreach ($skill in ($selected | Sort-Object Name -Unique)) {
            $dest = Join-Path $skillsDir $skill.Name
            try {
                if (Test-Path -LiteralPath (Join-Path $dest '.git')) {
                    if ($UpdateExisting) {
                        Invoke-Native -FilePath $git -ArgumentList @('-C', $dest, 'pull', '--ff-only') -Network -Note ("Updating skill {0} because update intent was explicit." -f $skill.Name) | Out-Null
                        $changed = $true
                    } else {
                        Write-Info ("Skill already present; validating without pulling: {0}" -f $skill.Name)
                    }
                } elseif (-not (Test-Path -LiteralPath $dest)) {
                    Invoke-Native -FilePath $git -ArgumentList @('clone', '--depth', '1', $skill.CloneUrl, $dest) -Network -Note ("Cloning skill {0}." -f $skill.Name) | Out-Null
                    $changed = $true
                }
                if (-not (Test-Path -LiteralPath (Join-Path $dest 'SKILL.md'))) {
                    if ($skill.Name -eq 'skill-drafting') { throw 'The required skill-drafting package has no SKILL.md.' }
                    Write-Warn ("Skill {0} has no SKILL.md; not linking." -f $skill.Name)
                    continue
                }
                foreach ($m in $mirrors) {
                    $link = Join-Path $m $skill.Name
                    if (-not (Test-Path -LiteralPath $link)) { New-Item -ItemType Junction -Path $link -Target $dest | Out-Null; $changed = $true }
                }
                $linked += 1
                Write-Ok ("skill linked: {0}" -f $skill.Name)
            } catch {
                if ($skill.Name -eq 'skill-drafting') { throw }
                Write-Warn ("Skill {0} failed: {1}" -f $skill.Name, $_.Exception.Message)
            }
        }
        Write-Ok ("{0} skill(s) installed and linked into .agents\skills and .claude\skills." -f $linked)

        # Preview the skill index only when something was newly cloned/linked (or the index is
        # missing). Applying the generated plan remains a separate owner-approved action.
        $builder = Join-Path $skillsDir 'skill-drafting\scripts\skill_builder.py'
        $indexMd = Join-Path $RepoPath '.claude\skills\INDEX.md'
        if ($changed -or -not (Test-Path -LiteralPath $indexMd)) {
            if ((Test-Path -LiteralPath $builder) -and $VenvPython -and (Test-Path -LiteralPath $VenvPython)) {
                try {
                    $indexRoot = Join-Path $RepoPath '.claude\skills'
                    $indexMirror = Join-Path $RepoPath '.agents\skills'
                    Invoke-Native -FilePath $VenvPython -ArgumentList @($builder, 'index', $indexRoot, '--mirror', $indexMirror) -WorkingDirectory $RepoPath -Note 'Previewing skill index reconciliation with the cross-version actionless command shape; this step does not write.' | Out-Null
                    Write-Warn ("Apply only after reviewing the plan: {0} {1} index apply {2} --mirror {3} --confirm-plan PLAN_SHA256" -f $VenvPython, $builder, $indexRoot, $indexMirror)
                } catch { Write-Warn "Skill index reconciliation preview skipped: $($_.Exception.Message)" }
            }
        } else {
            Write-Info 'Skill index inputs unchanged; skipping reconciliation preview.'
        }
}

# Thin wrapper: the normal skills step targets the primary repo + shared venv.
function Ensure-Skills { Invoke-AkSkillsInto -RepoPath $script:RepoPath -VenvPython $script:VenvPython }
