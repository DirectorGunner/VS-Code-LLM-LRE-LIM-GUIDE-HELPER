# Bounded Windows installer functions: python tools.

function Resolve-RealPython {
    if ($PlanOnly -or $SelfTest -or $NoExternalActions) { return $null }
    Update-ProcessPath
    $candidates = New-Object System.Collections.Generic.List[string]
    if ($script:PythonBaseDir) { $candidates.Add((Join-Path $script:PythonBaseDir 'python.exe')) }
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($cmd) { $candidates.Add($cmd.Source) }
    if ($env:LOCALAPPDATA) {
        $programs = Join-Path $env:LOCALAPPDATA 'Programs\Python'
        if (Test-Path -LiteralPath $programs) {
            Get-ChildItem -LiteralPath $programs -Filter 'Python3*' -Directory -ErrorAction SilentlyContinue |
                Sort-Object Name -Descending |
                ForEach-Object { $candidates.Add((Join-Path $_.FullName 'python.exe')) }
        }
    }
    foreach ($candidate in $candidates) {
        if (-not $candidate -or -not (Test-Path -LiteralPath $candidate)) { continue }
        if ($candidate -like '*\WindowsApps\*') { continue }
        try {
            $v = & $candidate -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($LASTEXITCODE -eq 0 -and $v) {
                $parts = $v.Trim().Split('.')
                if ([int]$parts[0] -gt 3 -or ([int]$parts[0] -eq 3 -and [int]$parts[1] -ge 12)) {
                    return $candidate
                }
            }
        } catch {}
    }
    return $null
}

function Get-PythonInstallerUri {
    # Official python.org Windows installer.
    $v = $script:PinnedPythonVersion
    switch (Get-AkCpuArch) {
        'arm64' { return "https://www.python.org/ftp/python/$v/python-$v-arm64.exe" }
        'x86' { return "https://www.python.org/ftp/python/$v/python-$v.exe" }
        default { return "https://www.python.org/ftp/python/$v/python-$v-amd64.exe" }
    }
}

function Install-PythonDirect {
    Assert-NetworkAllowed 'Python download'
    Assert-ExternalAllowed 'Python install'
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\python'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    $target = $script:PythonBaseDir
    $py = Join-Path $target 'python.exe'
    $uri = Get-PythonInstallerUri
    $installerPath = Join-Path $downloadRoot ([IO.Path]::GetFileName(([Uri]$uri).LocalPath))
    Invoke-AkDownload -Uri $uri -OutFile $installerPath -Label ("Python {0}" -f $script:PinnedPythonVersion) -Verify exe -MinimumBytes 10MB
    # Install into an explicit per-user DEVROOT target with PrependPath=0; the installer resolves this managed interpreter directly.
    # python.org's .exe is a WiX-burn bootstrapper, so use the process-tree runner and pass /log so a
    # sandbox MSI failure (e.g. exit 2147946951) writes a legible diagnostic that AK_LOG_MIRROR ships
    # to the host instead of allowing a detached child to outlive this step.
    New-Item -ItemType Directory -Path $script:LogRoot -Force | Out-Null
    $installLog = Join-Path $script:LogRoot ('python-install-{0}-{1}.log' -f (Get-Date -Format 'yyyyMMdd-HHmmss'), $PID)
    $exitCode = Invoke-AkInstaller -FilePath $installerPath -ArgumentList @('/quiet', '/log', $installLog, 'InstallAllUsers=0', "TargetDir=$target", 'Include_pip=1', 'Include_launcher=1', 'InstallLauncherAllUsers=0', 'PrependPath=0', 'Include_test=0', 'Shortcuts=0') -Network -Note "Installing Python into $target (python.org installer)."
    if ($exitCode -eq 3010) { Write-Info 'Python installer reported reboot-pending (3010); validating on disk.' }
    Update-ProcessPath
    # Antivirus/filesystem finalization can briefly delay python.exe after the process tree exits;
    # give it up to ~30s to appear before declaring failure.
    if (-not (Test-Path -LiteralPath $py)) {
        for ($i = 0; $i -lt 30; $i++) {
            Start-Sleep -Seconds 1
            if (Test-Path -LiteralPath $py) { break }
        }
    }
    if (-not (Test-Path -LiteralPath $py)) {
        Write-Warn ("Python installer exit code {0}; python.exe not found at {1}." -f $exitCode, $py)
        Write-Info ("Python install diagnostic log: {0}" -f $installLog)
    }
    return (Test-Path -LiteralPath $py)
}

function Ensure-Python {
    # Python is installed from the python.org Windows installer into an explicit DEVROOT target,
    # without winget or NuGet.
    $python = Resolve-RealPython
    if (-not $python) {
        if ($NoNetwork) {
            throw 'Python 3.12+ is not installed and -NoNetwork blocks installing it. Install Python 3.12+ (https://www.python.org/downloads/) and rerun.'
        }
        try {
            if (Install-PythonDirect) { $python = Resolve-RealPython }
        } catch {
            Write-Warn "Python install did not complete: $($_.Exception.Message)"
        }
    }
    if (-not $python) {
        Write-Host ''
        Write-Host 'Python 3.12+ could not be installed.' -ForegroundColor Red
        Write-Host 'Manual install: https://www.python.org/downloads/  (tick "Add python.exe to PATH", then rerun)'
        Write-Host 'If Python was just installed, open a fresh terminal and rerun.'
        throw 'Python 3.12+ could not be installed.'
    }
    $script:Python = $python
    Invoke-Native -FilePath $python -ArgumentList @('-c', 'import sys,venv; print(sys.version)') -Note 'Validate Python 3.12+ and venv module.' | Out-Null
}

function Read-AkYesNo {
    param([Parameter(Mandatory)][string] $Prompt, [bool] $Default = $false)
    $suffix = if ($Default) { '[Y/n]' } else { '[y/N]' }
    while ($true) {
        $ans = ([string](Read-Host ("{0} {1}" -f $Prompt, $suffix))).Trim().ToLowerInvariant()
        if ($ans -eq '') { return $Default }
        if ($ans -eq 'y' -or $ans -eq 'yes') { return $true }
        if ($ans -eq 'n' -or $ans -eq 'no') { return $false }
        Write-Warn 'Please answer Y or N.'
    }
}

function Test-AkPythonDependenciesReady {
    # A warm dependency step is complete only when every exact pin is installed and all runtime
    # import namespaces used by the mandatory core load successfully.
    if ($PlanOnly -or $SelfTest -or $NoExternalActions) { return $false }
    if (-not $script:VenvPython -or -not (Test-Path -LiteralPath $script:VenvPython -PathType Leaf)) { return $false }
    $requirements = Join-Path $script:RepoPath 'requirements-kaizen.txt'
    if (-not (Test-Path -LiteralPath $requirements -PathType Leaf)) { return $false }
    $pins = @(
        Get-Content -LiteralPath $requirements -ErrorAction Stop |
            ForEach-Object { if ($_ -match '^\s*([A-Za-z0-9_.-]+)==([^\s#]+)') { '{0}=={1}' -f $matches[1], $matches[2] } }
    )
    if ($pins.Count -eq 0) { return $false }
    # Keep the -c program free of string-literal quotes: Windows PowerShell 5.1 can remove embedded
    # double quotes while constructing a native command line.
    $probe = 'import importlib.metadata as m,sys;import nacl,turso,typing_extensions;bad=[p for p in sys.argv[1:] if m.version(p.partition(chr(61)*2)[0])!=p.partition(chr(61)*2)[2]];raise SystemExit(len(bad)>0)'
    try {
        & $script:VenvPython -c $probe @pins 2>$null
        $exitCode = $LASTEXITCODE
        return ($exitCode -eq 0)
    } catch {
        return $false
    }
}

function Test-AkTursoImportReady {
    # pyturso is the distribution name; turso is its runtime import namespace. Both the import and
    # the exact pinned distribution version must match before a partial dependency repair can reuse it.
    if ($PlanOnly -or $SelfTest -or $NoExternalActions) { return $false }
    if (-not $script:VenvPython -or -not (Test-Path -LiteralPath $script:VenvPython -PathType Leaf)) { return $false }
    $probe = 'import importlib.metadata as m,sys;import turso;raise SystemExit(m.version(sys.argv[1])!=sys.argv[2])'
    try {
        & $script:VenvPython -c $probe 'pyturso' $script:PinnedPyTursoVersion 2>$null
        $exitCode = $LASTEXITCODE
        return ($exitCode -eq 0)
    } catch {}
    return $false
}

function Test-AkPytursoWheelCompatible {
    # Prefer the supported tags of the venv or the Python interpreter that this run will reuse. Only
    # when no interpreter exists yet do we fall back to the managed CPython 3.12 installation pin.
    param([Parameter(Mandatory)][string] $Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    $name = [IO.Path]::GetFileName($Path)
    $version = [regex]::Escape($script:PinnedPyTursoVersion)
    if ($name -notmatch ("(?i)^pyturso-{0}-.*\.whl$" -f $version)) { return $false }
    if ($name -match '(?i)-py3-none-any\.whl$') { return $true }

    $tagPython = $null
    if (-not ($PlanOnly -or $SelfTest -or $NoExternalActions)) {
        if ($script:VenvPython -and (Test-Path -LiteralPath $script:VenvPython -PathType Leaf)) {
            $tagPython = $script:VenvPython
        } else {
            $tagPython = Resolve-RealPython
        }
    }
    if ($tagPython) {
        $probe = 'from pathlib import Path; from pip._vendor.packaging.tags import sys_tags; from pip._vendor.packaging.utils import parse_wheel_filename; import sys; tags=parse_wheel_filename(Path(sys.argv[1]).name)[3]; raise SystemExit(0 if tags & set(sys_tags()) else 1)'
        try {
            & $tagPython -c $probe $Path 2>$null
            $exitCode = $LASTEXITCODE
            return ($exitCode -eq 0)
        } catch { return $false }
    }

    $platformTag = switch (Get-AkCpuArch) {
        'arm64' { 'win_arm64' }
        'x86' { 'win32' }
        default { 'win_amd64' }
    }
    return ($name -match ("(?i)-(?:cp312|py3)-(?:cp312|abi3)-{0}\.whl$" -f [regex]::Escape($platformTag)))
}

function Get-AkCompatiblePytursoWheel {
    param([string[]] $Directories = @($script:WheelCache, (Join-Path $script:RepoPath 'wheels')))
    foreach ($directory in $Directories) {
        if (-not $directory -or -not (Test-Path -LiteralPath $directory -PathType Container)) { continue }
        foreach ($wheel in (Get-ChildItem -LiteralPath $directory -Filter 'pyturso-*.whl' -File -ErrorAction SilentlyContinue | Sort-Object FullName)) {
            if (Test-AkPytursoWheelCompatible -Path $wheel.FullName) { return $wheel.FullName }
        }
    }
    return $null
}

function Test-AkTursoSatisfied {
    # True when no new local Rust/C++ setup is needed: an exact compatible wheel is cached, the
    # exact pyturso distribution already provides the turso import, or a complete build toolchain exists.
    try {
        if (Get-AkCompatiblePytursoWheel) { return $true }
        if (Test-AkTursoImportReady) { return $true }
        if ($PlanOnly -or $SelfTest -or $NoExternalActions) { return $false }
        if ((Resolve-RustCargo) -and (Get-AkVsDevShell)) { return $true }
    } catch {}
    return $false
}

function Select-AkDevTools {
    Select-AkGitAndGhSources
    if ($NoDevTools) {
        Write-Info 'Developer tool installs disabled (-NoDevTools). Turso then needs a prebuilt wheel.'
        if ($script:ClaudeRuntimeSelected) {
            $script:ToolNode = $true
            Write-Info 'Claude provider runtime remains selected and requires managed Node.js.'
        }
        return
    }
    $scripted = (-not (Test-AkCanPrompt)) -or $WithRust -or $WithBuildTools -or $WithDotNet -or $WithCMake -or $WithNode -or $script:ClaudeRuntimeSelected -or $WithVSCode

    if ($scripted) {
        if ($WithRust -or $WithBuildTools) {
            # Explicit flags win exactly.
            $script:ToolRust = [bool]$WithRust
            $script:ToolBuildTools = [bool]$WithBuildTools
        } elseif ($PyTursoWheelUrl -or (Test-AkTursoSatisfied)) {
            # A supplied/cached compatible wheel (or an already-working install) is the no-local-Rust path.
            $script:ToolRust = $false
            $script:ToolBuildTools = $false
        } else {
            # Scripted with no explicit Rust/Build-Tools choice -> default ON (Turso must compile).
            $script:ToolRust = $true
            $script:ToolBuildTools = $true
        }
        $script:ToolDotNet = [bool]$WithDotNet
        $script:ToolCMake = [bool]$WithCMake
        $script:ToolNode = [bool]$WithNode
        $script:ToolVSCode = [bool]$WithVSCode
    } else {
        if (Test-AkTursoSatisfied) {
            Write-Ok 'Turso is already satisfied (compatible wheel, exact installed binding, or complete build toolchain) -- skipping the Rust + VS Build Tools prompt.'
            $script:ToolRust = $false
            $script:ToolBuildTools = $false
        } else {
            Write-Host ''
            Write-Host 'The pyturso distribution provides the turso import used by Agent Kaizen. A compatible'
            Write-Host 'prebuilt wheel avoids local compilation. Without one, pip builds pyturso from source,'
            Write-Host 'which requires Rust + Visual Studio Build Tools (a multi-GB download and several minutes).'
            Write-Host 'Use DEVROOT\wheels or -PyTursoWheelUrl plus -PyTursoWheelSha256 for the no-Rust path.'
            $rustBt = Read-AkYesNo -Prompt 'Install Rust + VS Build Tools to compile Turso?' -Default $true
            $script:ToolRust = $rustBt
            $script:ToolBuildTools = $rustBt
        }
        Write-Host ''
        Write-Host 'Optional developer tools (independent; a selected failure is reported as PARTIAL while later tools continue):'
        Write-Host ("  VS Code: editor archive under {0}; adds its bin folder to user PATH unless -NoUserEnvWrites." -f $script:VSCodeRoot)
        $script:ToolVSCode = Read-AkYesNo -Prompt '  Install managed VS Code?' -Default $false
        Write-Host ("  .NET: SDK channels 8.0 and 9.0 under {0}; adds DOTNET_ROOT and PATH unless disabled." -f $script:DotNetRoot)
        $script:ToolDotNet = Read-AkYesNo -Prompt '  Install managed .NET SDKs 8 + 9?' -Default $false
        Write-Host ("  CMake: native-build generator under {0}; skip if your work does not require CMake projects." -f $script:CMakeRoot)
        $script:ToolCMake = Read-AkYesNo -Prompt '  Install managed CMake?' -Default $false
        Write-Host ("  Node.js: JavaScript runtime under {0}; required automatically for the Claude provider runtime." -f $script:NodeRoot)
        $script:ToolNode = Read-AkYesNo -Prompt '  Install managed Node.js?' -Default $false
    }

    if ($script:ClaudeRuntimeSelected) { $script:ToolNode = $true }

    $selected = New-Object System.Collections.Generic.List[string]
    if ($script:ToolRust) { $selected.Add('Rust') }
    if ($script:ToolBuildTools) { $selected.Add('BuildTools') }
    if ($script:ToolVSCode) { $selected.Add('VSCode') }
    if ($script:ToolDotNet) { $selected.Add('DotNet') }
    if ($script:ToolCMake) { $selected.Add('CMake') }
    if ($script:ToolNode) { $selected.Add('Node') }
    $sel = if ($selected.Count) { ($selected -join ', ') } else { 'none' }
    Write-Ok "Developer tools selected: $sel"
    Add-AkSupportSection 'Developer tool selection'
    Add-AkSupportLine "Selected: $sel"
}

function Add-AkPathEntry {
    param([Parameter(Mandatory)][string] $Dir, [switch] $Prepend)
    if (-not (Test-Path -LiteralPath $Dir)) { return }
    $processParts = @($env:Path -split ';' | Where-Object { -not [string]::IsNullOrWhiteSpace($_) -and -not $_.Equals($Dir, [StringComparison]::OrdinalIgnoreCase) })
    $env:Path = (@($Dir) + $processParts) -join ';'
    if (-not $NoUserEnvWrites) {
        try {
            $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
            if ([string]::IsNullOrEmpty($userPath)) { $userPath = '' }
            $userParts = @($userPath -split ';' | Where-Object { -not [string]::IsNullOrWhiteSpace($_) -and -not $_.Equals($Dir, [StringComparison]::OrdinalIgnoreCase) })
            $ordered = if ($Prepend) { @($Dir) + $userParts } else { $userParts + @($Dir) }
            $joined = $ordered -join ';'
            if ($joined -cne $userPath) { [Environment]::SetEnvironmentVariable('Path', $joined, 'User') }
        } catch {
            throw "Could not persist managed PATH entry '$Dir' for the current user: $($_.Exception.Message)"
        }
    }
}

function Set-AkNpmGlobalPrefix {
    # Point npm's global prefix at a DEVROOT directory and put it on PATH so global tools are reachable; only the AK-managed npm.cmd is modified.
    if ([string]::IsNullOrWhiteSpace($script:NpmGlobalDir)) { return }
    New-Item -ItemType Directory -Path $script:NpmGlobalDir -Force | Out-Null
    Add-AkPathEntry $script:NpmGlobalDir
    $npmCmd = Join-Path $script:NodeRoot 'npm.cmd'
    if (Test-Path -LiteralPath $npmCmd) {
        Invoke-Native -FilePath $npmCmd -ArgumentList @('config', 'set', 'prefix', $script:NpmGlobalDir, '--location=user') -Note 'Set npm global prefix to the DEVROOT npm-global dir.' | Out-Null
    }
}

function Resolve-RustCargo {
    Update-ProcessPath
    if ($script:RustRoot) {
        $c = Join-Path $script:RustRoot '.cargo\bin\cargo.exe'
        if (Test-Path -LiteralPath $c) { return $c }
    }
    $cmd = Get-Command cargo.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

function Ensure-Rust {
    if (-not $script:ToolRust) { Set-AkStepSkipped 'Rust not selected'; return }
    $cargo = Resolve-RustCargo
    if ($cargo) {
        Write-Ok "Rust already available: $cargo"
        # Re-persist PATH + CARGO_HOME/RUSTUP_HOME when this is AK's DEVROOT toolchain, so a fresh
        # terminal keeps working even if a prior run's user-env writes were interrupted/lost. A system
        # cargo is left untouched (its DEVROOT .cargo path won't exist).
        $akCargo = Join-Path $script:RustRoot '.cargo\bin\cargo.exe'
        if (Test-Path -LiteralPath $akCargo) {
            Add-AkPathEntry (Join-Path $script:RustRoot '.cargo\bin')
            if (-not $NoUserEnvWrites) {
                try {
                    [Environment]::SetEnvironmentVariable('CARGO_HOME', (Join-Path $script:RustRoot '.cargo'), 'User')
                    [Environment]::SetEnvironmentVariable('RUSTUP_HOME', (Join-Path $script:RustRoot '.rustup'), 'User')
                } catch { throw "Could not persist the managed Rust environment roots: $($_.Exception.Message)" }
            }
        }
        Invoke-Native -FilePath $cargo -ArgumentList @('--version') -Note 'Validate Rust (cargo).' | Out-Null
        return
    }
    if ($NoNetwork) { throw 'Rust was selected but is not installed, and -NoNetwork blocks installing it.' }
    Assert-NetworkAllowed 'Rust toolchain download'
    Assert-ExternalAllowed 'Rust toolchain install'
    $env:CARGO_HOME = Join-Path $script:RustRoot '.cargo'
    $env:RUSTUP_HOME = Join-Path $script:RustRoot '.rustup'
    New-Item -ItemType Directory -Path $env:CARGO_HOME -Force | Out-Null
    New-Item -ItemType Directory -Path $env:RUSTUP_HOME -Force | Out-Null
    if (-not $NoUserEnvWrites) {
        try {
            [Environment]::SetEnvironmentVariable('CARGO_HOME', $env:CARGO_HOME, 'User')
            [Environment]::SetEnvironmentVariable('RUSTUP_HOME', $env:RUSTUP_HOME, 'User')
        } catch { throw "Could not persist the managed Rust environment roots: $($_.Exception.Message)" }
    }
    # Primary: winget. Fallback: rustup-init direct when winget is unavailable.
    $installed = $false
    if ($script:Winget) {
        try {
            Invoke-Native -FilePath $script:Winget -ArgumentList @('install', '--id', 'Rustlang.Rustup', '-e', '--source', 'winget', '--accept-package-agreements', '--accept-source-agreements', '--silent') -Network -Note 'Installing Rust (rustup) via winget.' | Out-Null
            Update-ProcessPath
            $installed = $true
        } catch { Write-Warn "winget install of Rust did not complete; falling back to rustup-init: $($_.Exception.Message)" }
    }
    if (-not (Resolve-RustCargo) -and -not $installed) {
        $downloadRoot = Join-Path $script:WorkRoot 'downloads\rust'
        New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
        $rustHost = Get-AkRustHostTriple
        $rustupInit = Join-Path $downloadRoot ("rustup-init-{0}.exe" -f (Get-AkCpuArch))
        Invoke-AkDownload -Uri (Get-AkRustupInitUri) -OutFile $rustupInit -Label "rustup-init ($rustHost)" -Verify exe -MinimumBytes 1MB
        Invoke-Native -FilePath $rustupInit -ArgumentList @('-y', '--default-host', $rustHost, '--default-toolchain', 'stable', '--profile', 'minimal', '--no-modify-path') -Network -Note "Installing Rust (rustup, stable $rustHost toolchain)." | Out-Null
    }
    Add-AkPathEntry (Join-Path $env:CARGO_HOME 'bin')
    $cargo = Resolve-RustCargo
    if (-not $cargo) { throw 'Rust was installed but cargo.exe is not available in this process. Open a fresh terminal and rerun.' }
    Invoke-Native -FilePath $cargo -ArgumentList @('--version') -Note 'Validate Rust (cargo) after install.' | Out-Null
}
