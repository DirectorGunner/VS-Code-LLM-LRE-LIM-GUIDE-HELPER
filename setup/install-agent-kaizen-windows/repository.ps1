# Bounded Windows installer functions: repository.

function Step-Preflight {
    $self = $env:AK_SELF
    $sourceDir = if ($self) { Split-Path -Parent $self } else { '<unknown>' }
    Write-Info (Get-AkWord -Key 'windows.repository.message_001' -Values @("$sourceDir"))
    Write-Info (Get-AkWord -Key 'windows.repository.message_002' -Values @("$(if (Test-WindowsSandbox) { 'yes' } else { 'no' })"))
    Write-Info "NoNetwork=$([bool]$NoNetwork); NoExternalActions=$([bool]$NoExternalActions); NoUserEnvWrites=$([bool]$NoUserEnvWrites); NoPrompt=$([bool]$NoPrompt)"
    $sac = Get-AkSmartAppControlState
    $script:SmartAppControl = $sac
    Write-Info (Get-AkWord -Key 'windows.repository.message_004' -Values @("$sac"))
    if ($sac -eq 'Enforce' -or $sac -eq 'Evaluation') {
        Write-Warn (Get-AkWord -Key 'windows.repository.message_005' -Values @("$sac"))
        Write-Info (Get-AkWord -Key 'windows.repository.message_006')
        Write-Info (Get-AkWord -Key 'windows.repository.message_007')
        Add-AkSupportSection 'Smart App Control'
        Add-AkSupportLine "State: $sac (can block unsigned DLLs and installer engines; may cause tool-install failures)"
    }
    if ($RepoSource -and (Test-Path -LiteralPath $RepoSource)) {
        $attrs = (Get-Item -LiteralPath $RepoSource -Force).Attributes
        if (($attrs -band [IO.FileAttributes]::ReadOnly) -ne 0) {
            Write-Warn (Get-AkWord -Key 'windows.repository.message_008')
        }
    }
    if ($script:DevRoot -match '^[A-Za-z]:\\?$') {
        throw (New-AkLanguageError -Key 'windows.repository.message_009')
    }
}

function Step-Repo {
    $source = if ($RepoSource) { $RepoSource } else { $RepoUrl }
    if (Test-Path -LiteralPath (Join-Path $script:RepoPath '.git')) {
        Write-Info (Get-AkWord -Key 'windows.repository.message_010' -Values @("$script:RepoPath"))
        Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'rev-parse', '--is-inside-work-tree') -Note 'Validate existing Agent Kaizen repository.' | Out-Null
        if (-not $UpdateExisting -and -not $Ref) {
            Set-AkStepSkipped (New-AkLanguageText -Key 'windows.repository.extra_006')
            return
        }
        $networkSource = Test-NetworkRepoSource $source
        if ($networkSource -and -not $NoNetwork) {
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'fetch', '--all', '--tags', '--prune') -Network -Note 'Refresh existing repository because update intent was explicit.' | Out-Null
        } elseif ($networkSource -and $NoNetwork) {
            if ($UpdateExisting) {
                throw (New-AkLanguageError -Key 'windows.repository.message_011')
            }
            Write-Warn (Get-AkWord -Key 'windows.repository.message_012')
        } elseif ($UpdateExisting) {
            if (-not (Test-Path -LiteralPath $source)) { throw (New-AkLanguageError -Key 'windows.repository.message_013' -Values @("$source")) }
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'fetch', $source, '--tags', '--prune') -Note 'Refresh existing repository from the explicit local source.' | Out-Null
        }
        if ($Ref) {
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'checkout', $Ref) -Note 'Check out requested Agent Kaizen ref.' | Out-Null
        } elseif ($networkSource -and -not $NoNetwork) {
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'pull', '--ff-only') -Network -Note 'Fast-forward existing repository.' | Out-Null
        } elseif (-not $networkSource -and $UpdateExisting) {
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'merge', '--ff-only', 'FETCH_HEAD') -Note 'Fast-forward existing repository from the explicit local source.' | Out-Null
        } else {
            Set-AkStepSkipped (New-AkLanguageText -Key 'windows.repository.extra_014')
        }
        return
    }
    if (Test-Path -LiteralPath $script:RepoPath) {
        $foreign = @(Get-ChildItem -LiteralPath $script:RepoPath -Force -ErrorAction Stop | Where-Object { -not ($_.PSIsContainer -and $_.Name -eq 'setup') })
        if ($foreign.Count -gt 0) { throw (New-AkLanguageError -Key 'windows.repository.message_014' -Values @("$script:RepoPath")) }
    }
    Initialize-AkRepoInPlace -Source $source
}

function Initialize-AkRepoInPlace {
    # git clone refuses a non-empty folder and the setup folder is already in place, so the repository starts beside it.
    # A failed start removes its partial .git folder so a rerun starts over instead of reusing an empty repository.
    param([Parameter(Mandatory)][string] $Source)
    $network = Test-NetworkRepoSource $Source
    try {
        Invoke-Native -FilePath $script:Git -ArgumentList @('init', $script:RepoPath) -Note 'Start the Agent Kaizen repository beside its setup folder.' | Out-Null
        Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'remote', 'add', 'origin', $Source) -Note 'Add the Agent Kaizen source as origin.' | Out-Null
        Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'fetch', '--tags', 'origin') -Network:$network -Note 'Fetch Agent Kaizen repository data.' | Out-Null
        if ($Ref) {
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'checkout', $Ref) -Note 'Check out requested Agent Kaizen ref.' | Out-Null
        } else {
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'remote', 'set-head', 'origin', '--auto') -Network:$network -Note 'Resolve the default branch of origin.' | Out-Null
            $branch = ''
            try { $branch = ([string](@(& $script:Git -C $script:RepoPath symbolic-ref --short refs/remotes/origin/HEAD 2>$null) | Select-Object -First 1)).Trim() } catch {}
            if (-not $branch) { throw (New-AkLanguageError -Key 'windows.repository.message_015' -Values @("$Source")) }
            Invoke-Native -FilePath $script:Git -ArgumentList @('-C', $script:RepoPath, 'checkout', '--track', $branch) -Note 'Check out the default Agent Kaizen branch with upstream tracking.' | Out-Null
        }
    } catch {
        Remove-Item -LiteralPath (Join-Path $script:RepoPath '.git') -Recurse -Force -ErrorAction SilentlyContinue
        throw
    }
}

function Step-Venv {
    if (-not (Test-Path -LiteralPath $script:VenvPython)) {
        New-Item -ItemType Directory -Path (Split-Path -Parent $script:VenvRoot) -Force | Out-Null
        Invoke-Native -FilePath $script:Python -ArgumentList @('-m', 'venv', $script:VenvRoot) -Note 'Create shared Agent Kaizen Python venv.' | Out-Null
    } else {
        Write-Ok (Get-AkWord -Key 'windows.repository.extra_023' -Values @("$script:VenvRoot"))
    }
    if (-not (Test-Path -LiteralPath $script:VenvPython)) {
        throw (New-AkLanguageError -Key 'windows.repository.message_016' -Values @("$script:VenvPython"))
    }
    Invoke-Native -FilePath $script:VenvPython -ArgumentList @('-c', 'import sys; print(sys.executable)') -Note 'Validate shared venv Python.' | Out-Null
}

function Step-Dependencies {
    $requirements = Join-Path $script:RepoPath 'requirements-kaizen.txt'
    if (-not (Test-Path -LiteralPath $requirements)) {
        throw (New-AkLanguageError -Key 'windows.repository.message_017' -Values @("$requirements"))
    }
    # Pre-flight (Verify pillar): skip only when every exact mandatory pin is installed and the
    # PyNaCl, pyturso/turso, and typing-extensions runtime imports all load.
    if (Test-AkPythonDependenciesReady) {
        Write-Ok (Get-AkWord -Key 'windows.repository.extra_027')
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
        Invoke-AkDownload -Uri $PyTursoWheelUrl -OutFile $whl -Label (New-AkLanguageText -Key 'windows.repository.extra_029') -Verify zip -MinimumBytes 100KB -ExpectedSha256 $PyTursoWheelSha256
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
            Write-Host (Get-AkWord -Key 'windows.repository.message_018') -ForegroundColor Red
            Write-Host (Get-AkWord -Key 'windows.repository.message_019') -ForegroundColor Red
            Write-Host (Get-AkWord -Key 'windows.repository.message_020')
            Write-Host ("  {0}" -f $script:WheelCache)
            Write-Host (Get-AkWord -Key 'windows.repository.message_021')
            throw (New-AkLanguageError -Key 'windows.repository.message_022')
        }
        # Enter the VS Developer environment so cl.exe / link.exe / the Windows SDK are on PATH,
        # and make sure cargo is reachable, before pip drives the maturin build.
        Write-Info (Get-AkWord -Key 'windows.repository.message_023')
        if (-not (Enter-AkVsDevEnv)) {
            throw (New-AkLanguageError -Key 'windows.repository.message_024')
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
        throw (New-AkLanguageError -Key 'windows.repository.message_025')
    }

    if ($needsSourceBuild) {
        # Cache the freshly built wheel so later runs / machines can skip the toolchain.
        try {
            Invoke-Native -FilePath $script:VenvPython -ArgumentList @('-m', 'pip', 'wheel', 'pyturso==0.6.1', '-w', $script:WheelCache) -Network -WorkingDirectory $script:RepoPath -Note 'Cache the built pyturso wheel for reuse.' | Out-Null
        } catch { Write-Warn (Get-AkWord -Key 'windows.repository.message_026' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)"))) }
    }

    # Import smoke check. This is the validation point for whether the native module runs here
    # (e.g. under Smart App Control Enforce), NOT a pre-judgment.
    try {
        Invoke-Native -FilePath $script:VenvPython -ArgumentList @('-c', 'import turso') -WorkingDirectory $script:RepoPath -Note 'Verify the pyturso distribution imports through the turso namespace.' | Out-Null
    } catch {
        Write-Host ''
        Write-Host (Get-AkWord -Key 'windows.repository.message_027') -ForegroundColor Red
        if ($script:SmartAppControl -eq 'Enforce' -or $script:SmartAppControl -eq 'Evaluation') {
            Write-Host (Get-AkWord -Key 'windows.repository.message_028' -Values @("$script:SmartAppControl")) -ForegroundColor Red
            Write-Host (Get-AkWord -Key 'windows.repository.message_029')
        }
        throw
    }
}

function Get-AkAvailableSkills {
    # Live-enumerate the owner's published skill repos: LevyBytes/AI-skill-drafting + AI-SKILL-*.
    # Map each repo to its skill folder name (strip the AI-SKILL- / AI- prefix): AI-SKILL-git -> git,
    # AI-skill-drafting -> skill-drafting. -creplace is case-sensitive so the two forms do not collide. Network/safety/API failures throw; callers must catch.
    Assert-NetworkAllowed (New-AkLanguageText -Key 'windows.repository.extra_039')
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
    # clone each into DEVROOT\SKILLS\<name>, and junction it into the given project's
    # .agents\skills + .claude\skills. Headless/-NoPrompt installs skill-drafting only. Shared by the
    # normal skills step and the duplication flow; NoNetwork/NoExternalActions skip before discovery.
    param([Parameter(Mandatory)][string] $RepoPath)
        $store = Join-Path $script:DevRoot 'SKILLS'
        New-Item -ItemType Directory -Path $store -Force | Out-Null

        if ($NoNetwork -or $NoExternalActions) {
            Write-Warn (Get-AkWord -Key 'windows.repository.message_030')
            Set-AkStepSkipped (New-AkLanguageText -Key 'windows.repository.extra_045')
            return
        }
        $git = Resolve-GitExe
        if (-not $git) { throw (New-AkLanguageError -Key 'windows.repository.message_031') }

        $available = @()
        try { $available = @(Get-AkAvailableSkills) } catch { throw (New-AkLanguageError -Key 'windows.repository.message_032' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)"))) }
        if (-not $available -or $available.Count -eq 0) { throw (New-AkLanguageError -Key 'windows.repository.message_033') }

        # skill-drafting is always installed; the rest come from the prompt (or default headless).
        $selected = New-Object System.Collections.Generic.List[object]
        $drafting = $available | Where-Object { $_.Name -eq 'skill-drafting' } | Select-Object -First 1
        if (-not $drafting) { throw (New-AkLanguageError -Key 'windows.repository.message_034') }
        $selected.Add($drafting)
        $optional = @($available | Where-Object { $_.Name -ne 'skill-drafting' })

        if (Test-AkCanPrompt) {
            Write-Host ''
            Write-Host (Get-AkWord -Key 'windows.repository.message_035')
            Write-Host ((Get-AkWord -Key 'windows.repository.message_036') -f $store)
            Write-Host (Get-AkWord -Key 'windows.repository.message_037')
            for ($i = 0; $i -lt $optional.Count; $i++) { Write-Host ("  {0,2}) {1}" -f ($i + 1), $optional[$i].Name) }
            Write-Host ''
            while ($true) {
                $answer = ([string](Read-Host (Get-AkWord -Key 'windows.repository.message_038'))).Trim()
                if (-not $answer) { break }
                if ((Resolve-AkLanguageChoice -Domain 'selection' -Value $answer) -eq 'all') { foreach ($o in $optional) { $selected.Add($o) }; break }
                $tokens = @($answer -split '[,\s]+' | Where-Object { $_ })
                $indexes = New-Object System.Collections.Generic.List[int]
                $valid = $tokens.Count -gt 0
                foreach ($tok in $tokens) {
                    if ($tok -notmatch '^\d+$') { $valid = $false; break }
                    $idx = [int]$tok - 1
                    if ($idx -lt 0 -or $idx -ge $optional.Count) { $valid = $false; break }
                    $indexes.Add($idx)
                }
                if (-not $valid) { Write-Warn (Get-AkWord -Key 'windows.repository.message_039'); continue }
                foreach ($idx in $indexes) { $selected.Add($optional[$idx]) }
                break
            }
        } else {
            Write-Info (Get-AkWord -Key 'windows.repository.message_040')
        }

        $mirrors = @((Join-Path $RepoPath '.agents\skills'), (Join-Path $RepoPath '.claude\skills'))
        foreach ($m in $mirrors) { New-Item -ItemType Directory -Path $m -Force | Out-Null }
        $linked = 0
        foreach ($skill in ($selected | Sort-Object Name -Unique)) {
            $dest = Join-Path $store $skill.Name
            try {
                if (Test-Path -LiteralPath (Join-Path $dest '.git')) {
                    if ($UpdateExisting) {
                        Invoke-Native -FilePath $git -ArgumentList @('-C', $dest, 'pull', '--ff-only') -Network -Note ("Updating skill {0} because update intent was explicit." -f $skill.Name) | Out-Null
                    } else {
                        Write-Info ((Get-AkWord -Key 'windows.repository.message_041') -f $skill.Name)
                    }
                } elseif (-not (Test-Path -LiteralPath $dest)) {
                    Invoke-Native -FilePath $git -ArgumentList @('clone', '--depth', '1', $skill.CloneUrl, $dest) -Network -Note ("Cloning skill {0}." -f $skill.Name) | Out-Null
                }
                if (-not (Test-Path -LiteralPath (Join-Path $dest 'SKILL.md'))) {
                    if ($skill.Name -eq 'skill-drafting') { throw (New-AkLanguageError -Key 'windows.repository.message_042') }
                    Write-Warn ((Get-AkWord -Key 'windows.repository.message_043') -f $skill.Name)
                    continue
                }
                foreach ($m in $mirrors) {
                    $link = Join-Path $m $skill.Name
                    if (-not (Test-Path -LiteralPath $link)) { New-Item -ItemType Junction -Path $link -Target $dest | Out-Null }
                }
                $linked += 1
                Write-Ok ((Get-AkWord -Key 'windows.repository.extra_052') -f $skill.Name)
            } catch {
                if ($skill.Name -eq 'skill-drafting') { throw }
                Write-Warn ((Get-AkWord -Key 'windows.repository.message_044') -f $skill.Name, (Get-AkErrorText $_.Exception))
            }
        }
        Write-Ok ((Get-AkWord -Key 'windows.repository.extra_054') -f $linked)
}

# Thin wrapper: the normal skills step targets the primary repo.
function Ensure-Skills { Invoke-AkSkillsInto -RepoPath $script:RepoPath }
