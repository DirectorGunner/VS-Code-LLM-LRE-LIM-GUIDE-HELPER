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
    # RETURNS, unlike the script, which exit()s. Returns $true on success.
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
    if (-not $script:ToolBuildTools) { Set-AkStepSkipped (New-AkLanguageText -Key 'windows.optional_tools.extra_003'); return }
    $devshell = Get-AkVsDevShell
    if ($devshell) {
        $script:VsDevShell = $devshell
        Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_004' -Values @("$devshell"))
        return
    }
    if ($NoNetwork) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_001') }
    Assert-NetworkAllowed (New-AkLanguageText -Key 'windows.optional_tools.extra_005')
    Assert-ExternalAllowed (New-AkLanguageText -Key 'windows.optional_tools.extra_006')
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\buildtools'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    $bootstrapper = Join-Path $downloadRoot 'vs_BuildTools.exe'
    Invoke-AkDownload -Uri $script:PinnedVSBuildToolsUri -OutFile $bootstrapper -Label (New-AkLanguageText -Key 'windows.optional_tools.extra_007') -Verify exe -MinimumBytes 1MB
    Write-Info (Get-AkWord -Key 'windows.optional_tools.message_002')
    try {
        $buildToolsExitCode = Invoke-AkInstaller -FilePath $bootstrapper -ArgumentList @('--passive', '--wait', '--norestart', '--add', 'Microsoft.VisualStudio.Workload.VCTools', '--add', (Get-AkVsToolsComponent), '--add', 'Microsoft.VisualStudio.Component.Windows11SDK.26100') -Network -Note 'Installing Visual Studio Build Tools.'
        if ($buildToolsExitCode -ne 0 -and $buildToolsExitCode -ne 3010) { Write-Warn (Get-AkWord -Key 'windows.optional_tools.message_003' -Values @("$buildToolsExitCode")) }
    } catch {
        Write-Warn (Get-AkWord -Key 'windows.optional_tools.message_004' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
    }
    # Registration can settle briefly after the process tree exits; re-detect the fresh instance a
    # few times instead of failing immediately.
    for ($i = 0; $i -lt 3; $i++) {
        $devshell = Get-AkVsDevShell
        if ($devshell) { break }
        Write-Info ((Get-AkWord -Key 'windows.optional_tools.message_005') -f ($i + 1))
        Start-Sleep -Seconds 10
    }
    if (-not $devshell) {
        throw (New-AkLanguageError -Key 'windows.optional_tools.message_006')
    }
    $script:VsDevShell = $devshell
    Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_009' -Values @("$devshell"))
}

function Ensure-VSCode {
    if (-not $script:ToolVSCode) { Set-AkStepSkipped (New-AkLanguageText -Key 'windows.optional_tools.extra_010'); return }
    $codeCommand = $null
    $existing = Get-Command code -ErrorAction SilentlyContinue
    if ($existing) {
        try {
            Invoke-Native -FilePath $existing.Source -ArgumentList @('--version') -Note 'Validate existing VS Code.' | Out-Null
            Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_012' -Values @("$($existing.Source)"))
            $codeCommand = $existing.Source
        } catch { Write-Warn (Get-AkWord -Key 'windows.optional_tools.message_007' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)"))) }
    }
    $codeCmd = Join-Path $script:VSCodeRoot 'bin\code.cmd'
    if (-not $codeCommand -and (Test-Path -LiteralPath $codeCmd)) {
        try {
            Invoke-Native -FilePath $codeCmd -ArgumentList @('--version') -Note 'Validate managed VS Code.' | Out-Null
            Add-AkPathEntry (Join-Path $script:VSCodeRoot 'bin')
            Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_014' -Values @("$codeCmd"))
            $codeCommand = $codeCmd
        } catch { Write-Warn (Get-AkWord -Key 'windows.optional_tools.message_008' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)"))) }
    }
    if (-not $codeCommand) {
        Install-AkManagedVSCode
        $codeCommand = $codeCmd
    }
    Install-AkCodingAgentExtensions -CodeCommand $codeCommand
}

function Install-AkManagedVSCode {
    # Download, validate, and promote the VS Code archive under DEVROOT, then put its bin folder on PATH.
    if ($NoNetwork) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_009') }
    Assert-NetworkAllowed (New-AkLanguageText -Key 'windows.optional_tools.extra_015')
    Assert-ExternalAllowed (New-AkLanguageText -Key 'windows.optional_tools.extra_016')
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\vscode'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    $zip = Join-Path $downloadRoot 'vscode-win32-x64-archive.zip'
    Invoke-AkDownload -Uri $script:PinnedVSCodeArchiveUri -OutFile $zip -Label (New-AkLanguageText -Key 'windows.optional_tools.extra_018') -Verify zip -MinimumBytes 50MB
    $stage = Join-Path $downloadRoot ("staging-{0}" -f [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $stage -Force | Out-Null
    Expand-Archive -LiteralPath $zip -DestinationPath $stage -Force
    $stagedCode = Join-Path $stage 'bin\code.cmd'
    if (-not (Test-Path -LiteralPath $stagedCode -PathType Leaf)) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_010') }
    Invoke-Native -FilePath $stagedCode -ArgumentList @('--version') -Note 'Validate staged VS Code.' | Out-Null
    Move-AkManagedRootIntoPlace -StagedRoot $stage -Destination $script:VSCodeRoot -Label (New-AkLanguageText -Key 'windows.optional_tools.extra_020')
    Add-AkPathEntry (Join-Path $script:VSCodeRoot 'bin')
    Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_021' -Values @("$script:VSCodeRoot"))
}

function Get-AkVSCodeExtensionIds {
    # List the extension ids a VS Code command line reports, lowercased, and throw when the listing fails.
    param([Parameter(Mandatory)][string] $CodeCommand)
    $argv = @('--list-extensions')
    Assert-ExternalAllowed (Join-NativeCommandLine $CodeCommand $argv)
    try {
        $output = @(& $CodeCommand @argv 2>$null)
        $exitCode = $LASTEXITCODE
    } catch { throw (New-AkLanguageError -Key 'windows.optional_tools.message_011' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)"))) }
    if ($exitCode -ne 0) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_012' -Values @("$exitCode")) }
    return @($output | ForEach-Object { ([string]$_).Trim().ToLowerInvariant() } | Where-Object { $_ })
}

function Install-AkCodingAgentExtensions {
    # Install the Claude Code and Codex extensions through the given VS Code command line. A listed extension is kept, so a warm rerun makes no network call.
    param([Parameter(Mandatory)][string] $CodeCommand)
    $wanted = @('anthropic.claude-code', 'openai.chatgpt')
    $listed = @(Get-AkVSCodeExtensionIds -CodeCommand $CodeCommand)
    $missing = @($wanted | Where-Object { $listed -notcontains $_ })
    if ($missing.Count -eq 0) { Write-Ok ((Get-AkWord -Key 'windows.optional_tools.extra_024') -f ($wanted -join ', ')); return }
    if ($NoNetwork) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_013' -Values @(($missing -join ', '))) }
    foreach ($id in $missing) {
        Invoke-Native -FilePath $CodeCommand -ArgumentList @('--install-extension', $id) -Network -Note "Install the $id VS Code extension." | Out-Null
    }
    $listed = @(Get-AkVSCodeExtensionIds -CodeCommand $CodeCommand)
    $absent = @($wanted | Where-Object { $listed -notcontains $_ })
    if ($absent.Count -gt 0) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_014' -Values @(($absent -join ', '))) }
    Write-Ok ((Get-AkWord -Key 'windows.optional_tools.extra_027') -f ($wanted -join ', '))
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
    if (-not $script:ToolDotNet) { Set-AkStepSkipped (New-AkLanguageText -Key 'windows.optional_tools.extra_028'); return }
    $dotnet = Join-Path $script:DotNetRoot 'dotnet.exe'
    if (Test-AkDotNetChannels) { Add-AkPathEntry $script:DotNetRoot; Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_029' -Values @("$dotnet")); return }
    if ($NoNetwork) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_015') }
    Assert-NetworkAllowed (New-AkLanguageText -Key 'windows.optional_tools.extra_030')
    Assert-ExternalAllowed (New-AkLanguageText -Key 'windows.optional_tools.extra_031')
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
        catch { throw (New-AkLanguageError -Key 'windows.optional_tools.message_016' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)"))) }
    }
    if (-not (Test-Path -LiteralPath $dotnet)) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_017' -Values @("$script:DotNetRoot")) }
    Invoke-Native -FilePath $dotnet -ArgumentList @('--list-sdks') -Note 'Validate .NET SDKs.' | Out-Null
    if (-not (Test-AkDotNetChannels)) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_018' -Values @("$script:DotNetRoot")) }
    Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_038' -Values @("$script:DotNetRoot"))
}

function Ensure-CMake {
    if (-not $script:ToolCMake) { Set-AkStepSkipped (New-AkLanguageText -Key 'windows.optional_tools.extra_039'); return }
    $managed = Join-Path $script:CMakeRoot 'bin\cmake.exe'
    if (Test-Path -LiteralPath $managed -PathType Leaf) {
        try {
            Invoke-Native -FilePath $managed -ArgumentList @('--version') -Note 'Validate managed CMake.' | Out-Null
            Add-AkPathEntry (Join-Path $script:CMakeRoot 'bin')
            Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_041' -Values @("$managed"))
            return
        } catch { Write-Warn (Get-AkWord -Key 'windows.optional_tools.message_019' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)"))) }
    }
    $existing = Get-Command cmake -ErrorAction SilentlyContinue
    if ($existing) {
        try {
            Invoke-Native -FilePath $existing.Source -ArgumentList @('--version') -Note 'Validate existing CMake.' | Out-Null
            Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_043' -Values @("$($existing.Source)"))
            return
        } catch { Write-Warn (Get-AkWord -Key 'windows.optional_tools.message_020' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)"))) }
    }
    if ($NoNetwork) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_021') }
    Assert-NetworkAllowed (New-AkLanguageText -Key 'windows.optional_tools.extra_044')
    Assert-ExternalAllowed (New-AkLanguageText -Key 'windows.optional_tools.extra_045')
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
    if (-not $binDir) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_022') }
    $stagedRoot = Split-Path -Parent $binDir
    $stagedCMake = Join-Path $stagedRoot 'bin\cmake.exe'
    Invoke-Native -FilePath $stagedCMake -ArgumentList @('--version') -Note 'Validate staged CMake.' | Out-Null
    Move-AkManagedRootIntoPlace -StagedRoot $stagedRoot -Destination $script:CMakeRoot -Label (New-AkLanguageText -Key 'windows.optional_tools.extra_047')
    Add-AkPathEntry (Join-Path $script:CMakeRoot 'bin')
    Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_048' -Values @("$script:CMakeRoot"))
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
    if (-not $script:ToolNode) { Set-AkStepSkipped (New-AkLanguageText -Key 'windows.optional_tools.extra_049'); return }
    if (Test-AkManagedNodeTools) {
        Add-AkPathEntry $script:NodeRoot
        Set-AkNpmGlobalPrefix
        Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_050' -Values @("$script:NodeRoot"))
        return
    }
    $existing = Get-Command node -ErrorAction SilentlyContinue
    if ($existing) {
        try {
            Invoke-Native -FilePath $existing.Source -ArgumentList @('--version') -Note 'Validate existing Node.js.' | Out-Null
            $version = Get-AkExecutableVersionText -Path $existing.Source
            if ($version -notmatch '^v\d+\.') { throw (New-AkLanguageError -Key 'windows.optional_tools.message_023' -Values @("$version")) }
            Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_052' -Values @("$($existing.Source)"))
            return
        } catch { Write-Warn (Get-AkWord -Key 'windows.optional_tools.message_024' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)"))) }
    }
    if ($NoNetwork) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_025') }
    Assert-NetworkAllowed (New-AkLanguageText -Key 'windows.optional_tools.extra_053')
    Assert-ExternalAllowed (New-AkLanguageText -Key 'windows.optional_tools.extra_054')
    $v = $script:PinnedNodeVersion
    $nodeArch = Get-AkCpuArch
    if ($nodeArch -ne 'x64' -and $nodeArch -ne 'arm64') { throw (New-AkLanguageError -Key 'windows.optional_tools.message_026' -Values @("$nodeArch")) }
    $uri = "https://nodejs.org/dist/v$v/node-v$v-win-$nodeArch.zip"
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\node'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    $zip = Join-Path $downloadRoot "node-$v.zip"
    Invoke-AkDownload -Uri $uri -OutFile $zip -Label 'Node.js' -Verify zip -MinimumBytes 5MB
    $extract = Join-Path $downloadRoot 'extract'
    if (Test-Path -LiteralPath $extract) { Remove-Item -LiteralPath $extract -Recurse -Force -ErrorAction SilentlyContinue }
    Expand-Archive -LiteralPath $zip -DestinationPath $extract -Force
    $nodeDir = (Get-ChildItem -LiteralPath $extract -Recurse -Filter 'node.exe' -File -ErrorAction SilentlyContinue | Select-Object -First 1).DirectoryName
    if (-not $nodeDir) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_027') }
    $stagedNode = Join-Path $nodeDir 'node.exe'
    $stagedNpm = Join-Path $nodeDir 'npm.cmd'
    Invoke-Native -FilePath $stagedNode -ArgumentList @('--version') -Note 'Validate staged Node.js.' | Out-Null
    Invoke-Native -FilePath $stagedNpm -ArgumentList @('--version') -Note 'Validate staged npm.' | Out-Null
    Move-AkManagedRootIntoPlace -StagedRoot $nodeDir -Destination $script:NodeRoot -Label (New-AkLanguageText -Key 'windows.optional_tools.extra_057')
    if (-not (Test-AkManagedNodeTools)) { throw (New-AkLanguageError -Key 'windows.optional_tools.message_028' -Values @("$script:NodeRoot")) }
    Add-AkPathEntry $script:NodeRoot
    Set-AkNpmGlobalPrefix
    Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_058' -Values @("$script:NodeRoot"))
}

function Test-NetworkRepoSource {
    param([Parameter(Mandatory)][string] $Source)
    # Treat protocol remotes, SCP syntax, UNC/SMB paths, and file://host shares as network. A local
    # drive path or file:///D:/... remains local and can be used with -NoNetwork.
    return ($Source -match '^(https?|ssh|git)://' -or $Source -match '^[^@]+@[^:]+:' -or $Source -match '^[\\/]{2}[^\\/]' -or $Source -match '^file://[^/]')
}

function Step-DevRoot {
    # Verify pillar: only create folders that are missing and only write DEVROOT and KAIZEN when they differ.
    foreach ($d in @($script:DevRoot, $script:WorkRoot, $script:LogRoot)) {
        if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Path $d -Force | Out-Null }
    }
    $roots = [ordered]@{ DEVROOT = $script:DevRoot; KAIZEN = $script:KaizenRoot }
    foreach ($name in $roots.Keys) {
        $value = $roots[$name]
        [Environment]::SetEnvironmentVariable($name, $value, 'Process')
        if ($NoPersistDevRoot -or $NoUserEnvWrites) {
            Write-Info (Get-AkWord -Key 'windows.optional_tools.message_029' -Values @("$name"))
        } elseif ([Environment]::GetEnvironmentVariable($name, 'User') -eq $value) {
            Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_059' -Values @("$name"; "$value"))
        } else {
            Assert-UserEnvWritesAllowed (New-AkLanguageText -Key 'windows.optional_tools.extra_060' -Values @("$name"))
            [Environment]::SetEnvironmentVariable($name, $value, 'User')
            Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_061' -Values @("$name"; "$value"))
        }
    }
    Write-Ok (Get-AkWord -Key 'windows.optional_tools.extra_062' -Values @("$script:LogRoot"))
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
