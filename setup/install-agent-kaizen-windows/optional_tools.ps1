# Bounded Windows installer functions: optional tools.

function Get-AkVsWhere {
    if (${env:ProgramFiles(x86)}) {
        $p = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
        if (Test-Path -LiteralPath $p) { return $p }
    }
    return $null
}

function Get-AkVsDevShell {
    if ($PlanOnly -or $SelfTest -or $NoExternalActions) { return $null }
    $vswhere = Get-AkVsWhere
    if ($vswhere) {
        try {
            $installPath = & $vswhere -latest -products * -requires (Get-AkVsToolsComponent) -property installationPath 2>$null | Select-Object -First 1
            if ($installPath) {
                $c = Join-Path $installPath 'Common7\Tools\Launch-VsDevShell.ps1'
                if (Test-Path -LiteralPath $c) {
                    # Remember the install root and the DevShell module. We DO NOT dot-source
                    # Launch-VsDevShell.ps1 (it calls exit() on success, which kills a dot-source
                    # caller); instead callers use the Enter-VsDevShell cmdlet from this module.
                    $script:VsInstallPath = $installPath
                    $curr = Join-Path $installPath 'Common7\Tools\Microsoft.VisualStudio.DevShell.dll'
                    $prev = Join-Path $installPath 'Common7\Tools\vsdevshell\Microsoft.VisualStudio.DevShell.dll'
                    $script:VsDevShellModule = if (Test-Path -LiteralPath $prev) { $prev } elseif (Test-Path -LiteralPath $curr) { $curr } else { $null }
                    return $c
                }
            }
        } catch {}
    }
    return $null
}

function Enter-AkVsDevEnv {
    # Enter the VS Developer environment in the CURRENT process using the Enter-VsDevShell cmdlet
    # (what Launch-VsDevShell.ps1 calls internally). The cmdlet sets cl.exe/MSVC/SDK on PATH and
    # RETURNS -- unlike the script, which exit()s. Returns $true on success.
    if (-not $script:VsInstallPath -or -not $script:VsDevShellModule) { return $false }
    if (-not (Test-Path -LiteralPath $script:VsDevShellModule)) { return $false }
    try {
        Import-Module $script:VsDevShellModule -ErrorAction Stop
        $vsArchitecture = Get-AkVsShellArchitecture
        Enter-VsDevShell -VsInstallPath $script:VsInstallPath -SkipAutomaticLocation -Arch $vsArchitecture -HostArch $vsArchitecture *> $null
        return $true
    } catch { return $false }
}

function Ensure-BuildTools {
    if (-not $script:ToolBuildTools) { Set-AkStepSkipped 'VS Build Tools not selected'; return }
    $devshell = Get-AkVsDevShell
    if ($devshell) {
        $script:VsDevShell = $devshell
        Write-Ok "VS Build Tools available. Developer PowerShell: $devshell"
        return
    }
    if ($NoNetwork) { throw 'VS Build Tools were selected but are not installed, and -NoNetwork blocks installing them.' }
    Assert-NetworkAllowed 'VS Build Tools download'
    Assert-ExternalAllowed 'VS Build Tools install'
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\buildtools'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    $bootstrapper = Join-Path $downloadRoot 'vs_BuildTools.exe'
    Invoke-AkDownload -Uri $script:PinnedVSBuildToolsUri -OutFile $bootstrapper -Label 'VS Build Tools bootstrapper' -Verify exe -MinimumBytes 1MB
    Write-Info 'Installing VS Build Tools (VCTools + Windows 11 SDK). Multi-GB download; this can take several minutes...'
    try {
        $buildToolsExitCode = Invoke-AkInstaller -FilePath $bootstrapper -ArgumentList @('--passive', '--wait', '--norestart', '--add', 'Microsoft.VisualStudio.Workload.VCTools', '--add', (Get-AkVsToolsComponent), '--add', 'Microsoft.VisualStudio.Component.Windows11SDK.26100') -Network -Note 'Installing Visual Studio Build Tools.'
        if ($buildToolsExitCode -ne 0 -and $buildToolsExitCode -ne 3010) { Write-Warn "VS Build Tools installer returned exit code $buildToolsExitCode; revalidating on disk." }
    } catch {
        Write-Warn "VS Build Tools installer returned an error (3010 = reboot pending); revalidating anyway: $($_.Exception.Message)"
    }
    # Registration can settle briefly after the process tree exits; re-detect the fresh instance a
    # few times instead of failing immediately.
    for ($i = 0; $i -lt 3; $i++) {
        $devshell = Get-AkVsDevShell
        if ($devshell) { break }
        Write-Info ("Bootstrapper returned; re-checking VS Build Tools install ({0}/3)..." -f ($i + 1))
        Start-Sleep -Seconds 10
    }
    if (-not $devshell) {
        throw 'VS Build Tools installed but did not validate (vswhere/VCTools not found). If a reboot was requested, reboot, then relaunch this installer -- it re-checks Build Tools first and will not reinstall if they validate.'
    }
    $script:VsDevShell = $devshell
    Write-Ok "VS Build Tools installed. Developer PowerShell: $devshell"
}

function Ensure-VSCode {
    if (-not $script:ToolVSCode) { Set-AkStepSkipped 'not selected'; return }
    $existing = Get-Command code -ErrorAction SilentlyContinue
    if ($existing) {
        try {
            Invoke-Native -FilePath $existing.Source -ArgumentList @('--version') -Note 'Validate existing VS Code.' | Out-Null
            Write-Ok "VS Code already available and valid: $($existing.Source)"
            return
        } catch { Write-Warn "Detected VS Code did not validate; managed repair will be attempted: $($_.Exception.Message)" }
    }
    $codeCmd = Join-Path $script:VSCodeRoot 'bin\code.cmd'
    if (Test-Path -LiteralPath $codeCmd) {
        try {
            Invoke-Native -FilePath $codeCmd -ArgumentList @('--version') -Note 'Validate managed VS Code.' | Out-Null
            Add-AkPathEntry (Join-Path $script:VSCodeRoot 'bin')
            Write-Ok "Managed VS Code already present and valid: $codeCmd"
            return
        } catch { Write-Warn "Managed VS Code did not validate; repair will be attempted: $($_.Exception.Message)" }
    }
    if ($NoNetwork) { throw 'VS Code was selected but is not installed, and -NoNetwork blocks installing it.' }
    Assert-NetworkAllowed 'VS Code download'
    Assert-ExternalAllowed 'VS Code install'
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\vscode'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    $zip = Join-Path $downloadRoot 'vscode-win32-x64-archive.zip'
    Invoke-AkDownload -Uri $script:PinnedVSCodeArchiveUri -OutFile $zip -Label 'VS Code (archive)' -Verify zip -MinimumBytes 50MB
    $stage = Join-Path $script:WorkRoot ("staging\vscode-{0}" -f [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $stage -Force | Out-Null
    Expand-Archive -LiteralPath $zip -DestinationPath $stage -Force
    $stagedCode = Join-Path $stage 'bin\code.cmd'
    if (-not (Test-Path -LiteralPath $stagedCode -PathType Leaf)) { throw "VS Code archive did not produce bin\code.cmd in its staging root." }
    Invoke-Native -FilePath $stagedCode -ArgumentList @('--version') -Note 'Validate staged VS Code.' | Out-Null
    Move-AkManagedRootIntoPlace -StagedRoot $stage -Destination $script:VSCodeRoot -Label 'managed VS Code'
    Add-AkPathEntry (Join-Path $script:VSCodeRoot 'bin')
    Write-Ok "VS Code installed and validated: $script:VSCodeRoot"
}

function Test-AkDotNetChannels {
    $dotnet = Join-Path $script:DotNetRoot 'dotnet.exe'
    if (-not (Test-Path -LiteralPath $dotnet -PathType Leaf)) { return $false }
    if ($PlanOnly -or $SelfTest -or $NoExternalActions) { return $false }
    try {
        $sdks = @(& $dotnet --list-sdks 2>$null)
        $exitCode = $LASTEXITCODE
        if ($exitCode -ne 0) { return $false }
        return ([bool]($sdks | Where-Object { $_ -match '^8\.' }) -and [bool]($sdks | Where-Object { $_ -match '^9\.' }))
    } catch { return $false }
}

function Ensure-DotNet {
    if (-not $script:ToolDotNet) { Set-AkStepSkipped 'not selected'; return }
    $dotnet = Join-Path $script:DotNetRoot 'dotnet.exe'
    if (Test-AkDotNetChannels) { Add-AkPathEntry $script:DotNetRoot; Write-Ok "Managed .NET SDK channels 8.0 and 9.0 already present: $dotnet"; return }
    if ($NoNetwork) { throw '.NET SDK channels 8.0 and 9.0 were selected but are not both installed, and -NoNetwork blocks repair.' }
    Assert-NetworkAllowed '.NET SDK download'
    Assert-ExternalAllowed '.NET SDK install'
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\dotnet'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    $installScript = Join-Path $downloadRoot 'dotnet-install.ps1'
    Invoke-AkDownload -Uri $script:PinnedDotNetInstallScriptUri -OutFile $installScript -Label 'dotnet-install.ps1' -ExpectedSha256 $script:PinnedDotNetInstallScriptSha256
    Assert-AkPowerShellBootstrap -Path $installScript -Label 'dotnet-install.ps1'
    foreach ($channel in @('8.0', '9.0')) {
        Invoke-Native -FilePath 'powershell.exe' -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $installScript, '-Channel', $channel, '-InstallDir', $script:DotNetRoot, '-NoPath') -Network -Note ("Installing .NET SDK {0}." -f $channel) | Out-Null
    }
    Add-AkPathEntry $script:DotNetRoot
    if (-not $NoUserEnvWrites) {
        try { [Environment]::SetEnvironmentVariable('DOTNET_ROOT', $script:DotNetRoot, 'User') }
        catch { throw "Could not persist DOTNET_ROOT for the current user: $($_.Exception.Message)" }
    }
    if (-not (Test-Path -LiteralPath $dotnet)) { throw ".NET install completed but dotnet.exe was not found under $script:DotNetRoot." }
    Invoke-Native -FilePath $dotnet -ArgumentList @('--list-sdks') -Note 'Validate .NET SDKs.' | Out-Null
    if (-not (Test-AkDotNetChannels)) { throw ".NET SDK channels 8.0 and 9.0 were selected but are not both present under $script:DotNetRoot." }
    Write-Ok ".NET SDKs installed and validated: $script:DotNetRoot"
}

function Ensure-CMake {
    if (-not $script:ToolCMake) { Set-AkStepSkipped 'not selected'; return }
    $managed = Join-Path $script:CMakeRoot 'bin\cmake.exe'
    if (Test-Path -LiteralPath $managed -PathType Leaf) {
        try {
            Invoke-Native -FilePath $managed -ArgumentList @('--version') -Note 'Validate managed CMake.' | Out-Null
            Add-AkPathEntry (Join-Path $script:CMakeRoot 'bin')
            Write-Ok "Managed CMake already available and valid: $managed"
            return
        } catch { Write-Warn "Managed CMake did not validate; repair will be attempted: $($_.Exception.Message)" }
    }
    $existing = Get-Command cmake -ErrorAction SilentlyContinue
    if ($existing) {
        try {
            Invoke-Native -FilePath $existing.Source -ArgumentList @('--version') -Note 'Validate existing CMake.' | Out-Null
            Write-Ok "CMake already available and valid: $($existing.Source)"
            return
        } catch { Write-Warn "Detected CMake did not validate; managed repair will be attempted: $($_.Exception.Message)" }
    }
    if ($NoNetwork) { throw 'CMake was selected but is not installed, and -NoNetwork blocks installing it.' }
    Assert-NetworkAllowed 'CMake download'
    Assert-ExternalAllowed 'CMake install'
    $v = $script:PinnedCMakeVersion
    $uri = "https://github.com/Kitware/CMake/releases/download/v$v/cmake-$v-windows-x86_64.zip"
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\cmake'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    $zip = Join-Path $downloadRoot "cmake-$v.zip"
    Invoke-AkDownload -Uri $uri -OutFile $zip -Label 'CMake' -Verify zip -MinimumBytes 5MB
    $extract = Join-Path $downloadRoot 'extract'
    if (Test-Path -LiteralPath $extract) { Remove-Item -LiteralPath $extract -Recurse -Force -ErrorAction SilentlyContinue }
    Expand-Archive -LiteralPath $zip -DestinationPath $extract -Force
    $binDir = (Get-ChildItem -LiteralPath $extract -Recurse -Filter 'cmake.exe' -File -ErrorAction SilentlyContinue | Select-Object -First 1).DirectoryName
    if (-not $binDir) { throw "cmake.exe not found in the extracted CMake archive." }
    $stagedRoot = Split-Path -Parent $binDir
    $stagedCMake = Join-Path $stagedRoot 'bin\cmake.exe'
    Invoke-Native -FilePath $stagedCMake -ArgumentList @('--version') -Note 'Validate staged CMake.' | Out-Null
    Move-AkManagedRootIntoPlace -StagedRoot $stagedRoot -Destination $script:CMakeRoot -Label 'managed CMake'
    Add-AkPathEntry (Join-Path $script:CMakeRoot 'bin')
    Write-Ok "CMake installed and validated: $script:CMakeRoot"
}

function Test-AkManagedNodeTools {
    try {
        if (-not (Test-AkPathUnder -Path $script:NodeRoot -Parent $script:DevRoot)) { return $false }
        $cursor = (Resolve-AkFullPath $script:NodeRoot).TrimEnd('\')
        $boundary = (Resolve-AkFullPath $script:DevRoot).TrimEnd('\')
        while ($true) {
            $item = Get-Item -LiteralPath $cursor -Force -ErrorAction Stop
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { return $false }
            if ($cursor.Equals($boundary, [StringComparison]::OrdinalIgnoreCase)) { break }
            $parent = Split-Path -Parent $cursor
            if ([string]::IsNullOrWhiteSpace($parent) -or $parent.Equals($cursor, [StringComparison]::OrdinalIgnoreCase)) { return $false }
            $cursor = $parent.TrimEnd('\')
        }
    } catch { return $false }
    foreach ($path in @((Join-Path $script:NodeRoot 'node.exe'), (Join-Path $script:NodeRoot 'npm.cmd'))) {
        try {
            $tool = Get-Item -LiteralPath $path -Force -ErrorAction Stop
            if ($tool.PSIsContainer -or ($tool.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { return $false }
        } catch { return $false }
    }
    if ($PlanOnly -or $SelfTest -or $NoExternalActions) { return $false }
    $nodeVersion = Get-AkExecutableVersionText -Path (Join-Path $script:NodeRoot 'node.exe')
    $npmVersion = Get-AkExecutableVersionText -Path (Join-Path $script:NodeRoot 'npm.cmd')
    return ($nodeVersion -eq ("v{0}" -f $script:PinnedNodeVersion) -and $npmVersion -match '^\d+\.')
}

function Ensure-Node {
    if (-not $script:ToolNode) { Set-AkStepSkipped 'not selected'; return }
    if (Test-AkManagedNodeTools) {
        Add-AkPathEntry $script:NodeRoot
        Set-AkNpmGlobalPrefix
        Write-Ok "Managed Node.js already available: $script:NodeRoot"
        return
    }
    if (-not $script:ClaudeRuntimeSelected) {
        $existing = Get-Command node -ErrorAction SilentlyContinue
        if ($existing) {
            try {
                Invoke-Native -FilePath $existing.Source -ArgumentList @('--version') -Note 'Validate existing Node.js.' | Out-Null
                $version = Get-AkExecutableVersionText -Path $existing.Source
                if ($version -notmatch '^v\d+\.') { throw "Unexpected Node.js version output: $version" }
                Write-Ok "Node.js already available and valid: $($existing.Source)"
                return
            } catch { Write-Warn "Detected Node.js did not validate; managed repair will be attempted: $($_.Exception.Message)" }
        }
    }
    if ($NoNetwork) {
        if ($script:ClaudeRuntimeSelected) {
            throw "Claude provider runtime requires exact managed node.exe and npm.cmd under $script:NodeRoot, and -NoNetwork blocks installing Node.js."
        }
        throw 'Node.js was selected but is not installed, and -NoNetwork blocks installing it.'
    }
    Assert-NetworkAllowed 'Node.js download'
    Assert-ExternalAllowed 'Node.js install'
    $v = $script:PinnedNodeVersion
    $nodeArch = Get-AkCpuArch
    if ($nodeArch -ne 'x64' -and $nodeArch -ne 'arm64') { throw "Managed Node.js supports Windows x64 and arm64, not $nodeArch." }
    $uri = "https://nodejs.org/dist/v$v/node-v$v-win-$nodeArch.zip"
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\node'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    $zip = Join-Path $downloadRoot "node-$v.zip"
    Invoke-AkDownload -Uri $uri -OutFile $zip -Label 'Node.js' -Verify zip -MinimumBytes 5MB
    $extract = Join-Path $downloadRoot 'extract'
    if (Test-Path -LiteralPath $extract) { Remove-Item -LiteralPath $extract -Recurse -Force -ErrorAction SilentlyContinue }
    Expand-Archive -LiteralPath $zip -DestinationPath $extract -Force
    $nodeDir = (Get-ChildItem -LiteralPath $extract -Recurse -Filter 'node.exe' -File -ErrorAction SilentlyContinue | Select-Object -First 1).DirectoryName
    if (-not $nodeDir) { throw "node.exe not found in the extracted Node.js archive." }
    $stagedNode = Join-Path $nodeDir 'node.exe'
    $stagedNpm = Join-Path $nodeDir 'npm.cmd'
    Invoke-Native -FilePath $stagedNode -ArgumentList @('--version') -Note 'Validate staged Node.js.' | Out-Null
    Invoke-Native -FilePath $stagedNpm -ArgumentList @('--version') -Note 'Validate staged npm.' | Out-Null
    Move-AkManagedRootIntoPlace -StagedRoot $nodeDir -Destination $script:NodeRoot -Label 'managed Node.js'
    if (-not (Test-AkManagedNodeTools)) { throw "Managed node.exe/npm.cmd pair was not installed under $script:NodeRoot." }
    Add-AkPathEntry $script:NodeRoot
    Set-AkNpmGlobalPrefix
    Write-Ok "Node.js installed: $script:NodeRoot"
}

function Test-AkClaudeRuntimeReady {
    # Run the repo helper's offline check through shared-venv Python; return true only on exit 0 and throw when the helper or interpreter is absent.
    $helper = Join-Path $script:RepoPath 'setup\claude_runtime_setup.py'
    if (-not (Test-Path -LiteralPath $helper -PathType Leaf)) { throw "Missing Claude runtime setup helper: $helper" }
    if (-not (Test-Path -LiteralPath $script:VenvPython -PathType Leaf)) { throw "Missing shared venv Python: $script:VenvPython" }
    $argv = @($helper, 'check')
    Assert-ExternalAllowed (Join-NativeCommandLine $script:VenvPython $argv)
    & $script:VenvPython @argv
    $exitCode = $LASTEXITCODE
    return ($exitCode -eq 0)
}

function Ensure-AkClaudeRuntime {
    if (-not $script:ClaudeRuntimeSelected) { Set-AkStepSkipped 'not selected'; return }
    if (Test-AkClaudeRuntimeReady) { Write-Ok 'Claude provider runtime is already installed and valid.'; return }
    if ($NoNetwork) { throw 'Claude provider runtime is not ready, and -NoNetwork blocks its installation.' }
    $helper = Join-Path $script:RepoPath 'setup\claude_runtime_setup.py'
    Invoke-Native -FilePath $script:VenvPython -ArgumentList @($helper, 'install') -Network -WorkingDirectory $script:RepoPath -Note 'Install the pinned Claude provider runtime from the audited lock.' | Out-Null
    if (-not (Test-AkClaudeRuntimeReady)) { throw 'Claude provider runtime install completed but offline validation failed.' }
    Write-Ok 'Claude provider runtime installed and validated.'
}

function Test-NetworkRepoSource {
    param([Parameter(Mandatory)][string] $Source)
    # Treat protocol remotes, SCP syntax, UNC/SMB paths, and file://host shares as network. A local
    # drive path or file:///D:/... remains local and can be used with -NoNetwork.
    return ($Source -match '^(https?|ssh|git)://' -or $Source -match '^[^@]+@[^:]+:' -or $Source -match '^[\\/]{2}[^\\/]' -or $Source -match '^file://[^/]')
}

function Step-DevRoot {
    # Verify pillar: only create folders that are missing and only write DEVROOT when it differs.
    foreach ($d in @($script:DevRoot, $script:WorkRoot, $script:LogRoot)) {
        if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Path $d -Force | Out-Null }
    }
    $env:DEVROOT = $script:DevRoot
    if ($NoPersistDevRoot -or $NoUserEnvWrites) {
        Write-Info 'Skipping persisted DEVROOT user environment write.'
    } elseif ([Environment]::GetEnvironmentVariable('DEVROOT', 'User') -eq $script:DevRoot) {
        Write-Ok "DEVROOT already persisted for this user: $script:DevRoot"
    } else {
        Assert-UserEnvWritesAllowed 'persist DEVROOT user environment variable'
        [Environment]::SetEnvironmentVariable('DEVROOT', $script:DevRoot, 'User')
        Write-Ok "Persisted DEVROOT for this user: $script:DevRoot"
    }
    Write-Ok "Setup logs: $script:LogRoot"
}

function Test-WindowsSandbox {
    try {
        $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
        if ($user -match 'WDAGUtilityAccount') { return $true }
    } catch {}
    try {
        $cs = Get-CimInstance Win32_ComputerSystem -ErrorAction Stop
        if ($cs.Model -match 'Virtual Machine' -and $env:USERPROFILE -match 'WDAGUtilityAccount') { return $true }
    } catch {}
    return $false
}

function Get-AkSmartAppControlState {
    # 0 = Off, 1 = Enforce, 2 = Evaluation. When On/Evaluation, Windows may block unsigned
    # helper DLLs (e.g. Git's MSYS runtime) with a "Bad Image" dialog. There is no programmatic
    # bypass; core signed tools (git.exe, python.exe) still install and run.
    try {
        $raw = (Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' -Name 'VerifiedAndReputablePolicyState' -ErrorAction Stop).VerifiedAndReputablePolicyState
        switch ([int]$raw) {
            0 { return 'Off' }
            1 { return 'Enforce' }
            2 { return 'Evaluation' }
            default { return 'Unknown' }
        }
    } catch {
        return 'Unknown'
    }
}
