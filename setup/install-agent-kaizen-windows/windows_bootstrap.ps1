# Bounded Windows installer functions: windows bootstrap.

function Assert-AkPowerShellBootstrap {
    # Apply defense-in-depth after the pinned SHA-256 check: expected structure plus a clean Windows PowerShell 5.1 AST parse.
    param([Parameter(Mandatory)][string] $Path, [string] $Label = 'PowerShell bootstrap')
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw (New-AkLanguageError -Key 'windows.windows_bootstrap.message_001' -Values @("$Label"; "$Path")) }
    $content = [IO.File]::ReadAllText($Path)
    $tokens = $null
    $parseErrors = $null
    [Management.Automation.Language.Parser]::ParseFile($Path, [ref]$tokens, [ref]$parseErrors) | Out-Null
    $valid = ($content.Length -ge 20KB -and $content -match '(?m)^# Copyright \(c\) \.NET Foundation and contributors\. All rights reserved\.\r?$' -and $content.Contains('[cmdletbinding()]') -and $content.Contains('param(') -and $parseErrors.Count -eq 0)
    if (-not $valid) {
        $detail = if ($parseErrors.Count -gt 0) { ($parseErrors | ForEach-Object { "line {0}: {1}" -f $_.Extent.StartLineNumber, $_.Message }) -join '; ' } else { 'expected size/header/cmdletbinding/param markers were not present' }
        $rejected = Move-AkRejectedDownload -Path $Path -Reason ("$Label structural/AST validation failed: $detail")
        throw (New-AkLanguageError -Key 'windows.windows_bootstrap.message_002' -Values @("$Label"; "$rejected"))
    }
}

function Update-ProcessPath {
    # Keep every process-only entry (for example an activated VS Developer Shell) while placing
    # validated DEVROOT-managed providers first. Machine/User PATH values only supplement entries
    # not already present in the current process.
    $preferred = New-Object System.Collections.Generic.List[string]
    if ($script:GitMode -eq 'managed' -and $script:GitRoot) {
        $managedGit = Join-Path $script:GitRoot 'cmd'
        if (Test-Path -LiteralPath $managedGit) { [void]$preferred.Add($managedGit) }
    }
    if ($script:GhMode -eq 'managed' -and $script:GhRoot) {
        $managedGh = Join-Path $script:GhRoot 'bin'
        if (Test-Path -LiteralPath $managedGh) { [void]$preferred.Add($managedGh) }
    }
    $process = @($env:Path -split ';')
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user = [Environment]::GetEnvironmentVariable('Path', 'User')
    $candidates = @($preferred) + $process + @($machine -split ';') + @($user -split ';')
    $seen = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    $parts = New-Object System.Collections.Generic.List[string]
    foreach ($candidate in $candidates) {
        if ([string]::IsNullOrWhiteSpace($candidate)) { continue }
        $entry = ([string]$candidate).Trim()
        if ($seen.Add($entry)) { [void]$parts.Add($entry) }
    }
    if ($parts.Count -gt 0) { $env:Path = ($parts -join ';') }
}

function Test-IsAdmin {
    try {
        $principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
        return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    } catch {
        return $false
    }
}

function Get-AkCpuArch {
    # Map the native OS architecture to arm64/x86/x64; WOW64 exposes the native value through PROCESSOR_ARCHITEW6432.
    $architecture = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($architecture -match 'ARM64') { return 'arm64' }
    if ($architecture -match '86') { return 'x86' }
    return 'x64'
}

function Get-AkRustHostTriple {
    switch (Get-AkCpuArch) {
        'arm64' { return 'aarch64-pc-windows-msvc' }
        'x86' { return 'i686-pc-windows-msvc' }
        default { return 'x86_64-pc-windows-msvc' }
    }
}

function Get-AkRustupInitUri {
    return ("https://static.rust-lang.org/rustup/dist/{0}/rustup-init.exe" -f (Get-AkRustHostTriple))
}

function Get-AkVsToolsComponent {
    if ((Get-AkCpuArch) -eq 'arm64') { return 'Microsoft.VisualStudio.Component.VC.Tools.ARM64' }
    return 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64'
}

function Get-AkVsShellArchitecture {
    switch (Get-AkCpuArch) {
        'arm64' { return 'arm64' }
        'x86' { return 'x86' }
        default { return 'amd64' }
    }
}

function Find-Winget {
    Update-ProcessPath
    $candidates = New-Object System.Collections.Generic.List[string]
    $cmd = Get-Command winget.exe -ErrorAction SilentlyContinue
    if ($cmd) { $candidates.Add($cmd.Source) }
    if ($env:LOCALAPPDATA) {
        $candidates.Add((Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\winget.exe'))
    }
    foreach ($pkg in @('Microsoft.DesktopAppInstaller', 'Microsoft.Winget.Source')) {
        try {
            Get-AppxPackage -Name $pkg -ErrorAction SilentlyContinue |
                Where-Object { $_.InstallLocation } |
                ForEach-Object { $candidates.Add((Join-Path $_.InstallLocation 'winget.exe')) }
        } catch {}
    }
    if ($env:ProgramFiles) {
        $windowsApps = Join-Path $env:ProgramFiles 'WindowsApps'
        if (Test-Path -LiteralPath $windowsApps) {
            try {
                Get-ChildItem -LiteralPath $windowsApps -Filter winget.exe -Recurse -ErrorAction SilentlyContinue |
                    Sort-Object FullName -Descending |
                    ForEach-Object { $candidates.Add($_.FullName) }
            } catch {}
        }
    }
    foreach ($path in $candidates) {
        if ($path -and (Test-Path -LiteralPath $path)) { return $path }
    }
    return $null
}

function Test-WingetNow {
    param([string] $Path)
    if ($PlanOnly -or $SelfTest -or $NoExternalActions) { return $false }
    if (-not $Path) { $Path = Find-Winget }
    if (-not $Path) { return $false }
    try {
        $out = & $Path --version 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) { return $true }
    } catch {}
    return $false
}

function Wait-ForWinget {
    # After registering the App Installer package the winget.exe execution alias / PATH entry can
    # lag by a moment; poll briefly before concluding the register step did not take.
    param([int] $Attempts = 6)
    for ($i = 0; $i -lt $Attempts; $i++) {
        Update-ProcessPath
        if (Test-WingetNow) { return $true }
        Start-Sleep -Milliseconds 800
    }
    return $false
}

function Get-WindowsAppRuntime18Uri {
    # Windows App SDK 1.8 runtime redist (arch-aware aka.ms redirect).
    switch (Get-AkCpuArch) {
        'arm64' { return 'https://aka.ms/windowsappsdk/1.8/latest/windowsappruntimeinstall-arm64.exe' }
        'x86'   { return 'https://aka.ms/windowsappsdk/1.8/latest/windowsappruntimeinstall-x86.exe' }
        default { return 'https://aka.ms/windowsappsdk/1.8/latest/windowsappruntimeinstall-x64.exe' }
    }
}

function Ensure-WindowsAppRuntime18 {
    # Best-effort: the current Microsoft.DesktopAppInstaller bundle depends on the
    # Microsoft.WindowsAppRuntime.1.8 framework. A fresh Windows Sandbox ships App Installer WITHOUT
    # that framework, so both RegisterByFamilyName (0x80073CF9) and the direct VCLibs+UI.Xaml+bundle
    # recipe (0x80073CF3) fail until it is present. Installing the WindowsAppRuntime 1.8 redist first
    # is what let winget install in the sandbox (proven by the earlier build's mirrored logs); soft-
    # fail here since registration/bundle may still succeed if the framework is already present.
    # Pre-flight (Verify pillar): skip the ~100 MB download + install entirely if the framework is
    # already present (warm re-run / already staged).
    try {
        if (Get-AppxPackage -Name 'Microsoft.WindowsAppRuntime.1.8' -ErrorAction SilentlyContinue | Select-Object -First 1) {
            Write-Info (Get-AkWord -Key 'windows.windows_bootstrap.message_003')
            return
        }
    } catch {}
    $arch = Get-AkCpuArch
    $uri = Get-WindowsAppRuntime18Uri
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\winget'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    $installer = Join-Path $downloadRoot ("WindowsAppRuntimeInstall-1.8.$arch.exe")
    try {
        Write-Info (Get-AkWord -Key 'windows.windows_bootstrap.message_004')
        Invoke-AkDownload -Uri $uri -OutFile $installer -Label 'Windows App Runtime 1.8' -Verify exe -MinimumBytes 1MB
        $runtimeExitCode = Invoke-AkInstaller -FilePath $installer -ArgumentList @('--quiet') -Network -Note 'Installing Windows App Runtime 1.8 (App Installer dependency).'
        if ($runtimeExitCode -notin @(0, 3010)) { throw (New-AkLanguageError -Key 'windows.windows_bootstrap.message_005' -Values @("$runtimeExitCode"; "$script:LastCommandLogPath")) }
        $script:WindowsAppRuntimeInstallerPath = $installer
    } catch {
        Write-Warn (Get-AkWord -Key 'windows.windows_bootstrap.message_006' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
    }
}

function Register-AppInstaller {
    Assert-ExternalAllowed (New-AkLanguageText -Key 'windows.windows_bootstrap.extra_012')
    Write-Info (Get-AkWord -Key 'windows.windows_bootstrap.message_007')
    Write-Info '  Add-AppxPackage -RegisterByFamilyName -MainPackage Microsoft.DesktopAppInstaller_8wekyb3d8bbwe'
    Write-AkPackageInventory -Label 'before App Installer registration'
    try {
        Add-AppxPackage -RegisterByFamilyName -MainPackage Microsoft.DesktopAppInstaller_8wekyb3d8bbwe -ErrorAction Stop | Out-Null
        Write-AkPackageInventory -Label 'after App Installer family registration'
        if (Wait-ForWinget) { return $true }
    } catch {
        Add-AkAppxFailureEvidence -ErrorRecord $_
        Write-Warn (Get-AkWord -Key 'windows.windows_bootstrap.message_009' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
        Write-AkPackageInventory -Label 'after failed App Installer family registration'
    }

    try {
        $pkg = Get-AppxPackage -Name Microsoft.DesktopAppInstaller -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($pkg -and $pkg.InstallLocation) {
            $manifest = Join-Path $pkg.InstallLocation 'AppxManifest.xml'
            if (Test-Path -LiteralPath $manifest) {
                Add-AppxPackage -DisableDevelopmentMode -Register $manifest -ErrorAction Stop | Out-Null
                Write-AkPackageInventory -Label 'after App Installer manifest registration'
                if (Wait-ForWinget) { return $true }
            }
        }
    } catch {
        Add-AkAppxFailureEvidence -ErrorRecord $_
        Write-Warn (Get-AkWord -Key 'windows.windows_bootstrap.message_010' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
        Write-AkPackageInventory -Label 'after failed App Installer manifest registration'
    }
    return $false
}

function Invoke-WinGetRepair {
    Assert-NetworkAllowed 'Repair-WinGetPackageManager'
    Assert-ExternalAllowed 'Repair-WinGetPackageManager'
    Write-Info (Get-AkWord -Key 'windows.windows_bootstrap.message_011')
    try {
        Install-PackageProvider -Name NuGet -Force -Scope CurrentUser -ErrorAction Stop | Out-Null
        try { Set-PSRepository -Name PSGallery -InstallationPolicy Trusted -ErrorAction SilentlyContinue } catch {}
        Install-Module -Name Microsoft.WinGet.Client -Force -Repository PSGallery -Scope CurrentUser -AllowClobber -ErrorAction Stop | Out-Null
        Import-Module Microsoft.WinGet.Client -ErrorAction Stop
        $repairCommand = Get-Command Repair-WinGetPackageManager -CommandType Cmdlet -ErrorAction Stop
        try {
            & $repairCommand -ErrorAction Stop
        } catch {
            if (Test-IsAdmin) {
                Write-Warn (Get-AkWord -Key 'windows.windows_bootstrap.message_012' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
                & $repairCommand -AllUsers -ErrorAction Stop
            } else {
                throw
            }
        }
        Update-ProcessPath
        if (Test-WingetNow) { return $true }
    } catch {
        Write-Warn (Get-AkWord -Key 'windows.windows_bootstrap.message_013' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
    }
    return $false
}

function Get-LatestWinGetBundleUri {
    # SC-style: the App Installer bundle from the latest winget-cli release, aka.ms/getwinget fallback.
    Assert-NetworkAllowed (New-AkLanguageText -Key 'windows.windows_bootstrap.extra_020')
    try {
        $release = Invoke-RestMethod -Uri 'https://api.github.com/repos/microsoft/winget-cli/releases/latest' -Headers @{ 'User-Agent' = 'AgentKaizenInstaller' } -ErrorAction Stop
        $bundle = $release.assets | Where-Object { $_.name -eq 'Microsoft.DesktopAppInstaller_8wekyb3d8bbwe.msixbundle' } | Select-Object -First 1
        if ($bundle -and $bundle.browser_download_url) { return $bundle.browser_download_url }
    } catch {
        Write-Warn (Get-AkWord -Key 'windows.windows_bootstrap.message_014' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
    }
    return 'https://aka.ms/getwinget'
}

function Install-WinGetDirect {
    # Last-resort winget bootstrap:
    # download the Desktop VCLibs + UI.Xaml deps and the App Installer bundle, install the deps
    # best-effort (soft-fail), then the bundle. This runs only when registration + Repair both fail;
    # in a warm sandbox the App Installer may already be present, so registration alone can work.
    Assert-NetworkAllowed (New-AkLanguageText -Key 'windows.windows_bootstrap.extra_023')
    Assert-ExternalAllowed (New-AkLanguageText -Key 'windows.windows_bootstrap.extra_024')
    $downloadRoot = Join-Path $script:WorkRoot 'downloads\winget'
    New-Item -ItemType Directory -Path $downloadRoot -Force | Out-Null
    Write-AkPackageInventory -Label 'before direct WinGet/App Installer bootstrap'

    try {
        $arch = Get-AkCpuArch
        $vclibsUri = "https://aka.ms/Microsoft.VCLibs.$arch.14.00.Desktop.appx"
        $xamlUri = "https://github.com/microsoft/microsoft-ui-xaml/releases/download/v2.8.6/Microsoft.UI.Xaml.2.8.$arch.appx"
        $vclibsPath = Join-Path $downloadRoot "Microsoft.VCLibs.$arch.14.00.Desktop.appx"
        $xamlPath = Join-Path $downloadRoot "Microsoft.UI.Xaml.2.8.$arch.appx"
        $bundlePath = Join-Path $downloadRoot 'Microsoft.DesktopAppInstaller_8wekyb3d8bbwe.msixbundle'
        $bundleUri = Get-LatestWinGetBundleUri

        Invoke-AkDownload -Uri $vclibsUri -OutFile $vclibsPath -Label 'VCLibs Desktop' -Verify zip -MinimumBytes 1MB
        Invoke-AkDownload -Uri $xamlUri -OutFile $xamlPath -Label 'UI.Xaml' -Verify zip -MinimumBytes 1MB
        Invoke-AkDownload -Uri $bundleUri -OutFile $bundlePath -Label 'App Installer' -Verify zip -MinimumBytes 20MB

        # Pre-flight (Verify pillar): only install an appx dependency the machine does not already have.
        $deps = @(
            @{ Path = $vclibsPath; Name = 'Microsoft.VCLibs.140.00.UWPDesktop' },
            @{ Path = $xamlPath;   Name = 'Microsoft.UI.Xaml.2.8' }
        )
        foreach ($dep in $deps) {
            try {
                if (Get-AppxPackage -Name $dep.Name -ErrorAction SilentlyContinue | Select-Object -First 1) {
                    Write-Info ((Get-AkWord -Key 'windows.windows_bootstrap.message_015') -f $dep.Name); continue
                }
                Write-Info (Get-AkWord -Key 'windows.windows_bootstrap.message_016' -Values @("$(Split-Path -Leaf $dep.Path)"))
                Add-AppxPackage -Path $dep.Path -ForceApplicationShutdown -ErrorAction Stop | Out-Null
            } catch {
                Write-Warn (Get-AkWord -Key 'windows.windows_bootstrap.message_017' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
            }
        }
        if (Get-AppxPackage -Name 'Microsoft.DesktopAppInstaller' -ErrorAction SilentlyContinue | Select-Object -First 1) {
            Write-Info (Get-AkWord -Key 'windows.windows_bootstrap.message_018')
        } else {
            Write-Info (Get-AkWord -Key 'windows.windows_bootstrap.message_019')
            Add-AppxPackage -Path $bundlePath -ForceApplicationShutdown -ErrorAction Stop | Out-Null
        }
        try { Add-AppxPackage -RegisterByFamilyName -MainPackage Microsoft.DesktopAppInstaller_8wekyb3d8bbwe -ErrorAction SilentlyContinue } catch {}
        Update-ProcessPath
        return (Test-WingetNow)
    } finally {
        Write-AkPackageInventory -Label 'after direct WinGet/App Installer bootstrap'
    }
}

function Write-WingetUnavailable {
    # Non-fatal: winget is optional. Git and Python have direct-download fallbacks, so record the
    # unavailable state and let the run continue instead of aborting the whole installer.
    $script:WingetUnavailable = $true
    $script:Winget = $null
    $appInstaller = $null
    try { $appInstaller = Get-AppxPackage -Name Microsoft.DesktopAppInstaller -ErrorAction SilentlyContinue | Select-Object -First 1 } catch {}
    Write-AkPackageInventory -Label 'winget unavailable final state'
    if ($appInstaller -and -not (Test-WingetNow)) {
        Write-Warn (Get-AkWord -Key 'windows.windows_bootstrap.message_020')
        Write-Info (Get-AkWord -Key 'windows.windows_bootstrap.message_021')
    }
    Write-Warn (Get-AkWord -Key 'windows.windows_bootstrap.message_022')
}

function Ensure-Winget {
    $path = Find-Winget
    if ($path -and (Test-WingetNow $path)) {
        $script:Winget = $path
        Write-Ok (Get-AkWord -Key 'windows.windows_bootstrap.extra_031' -Values @("$path"))
        return
    }
    $script:Winget = $null
    if ($script:WingetBootstrapAttempted) { return }
    $script:WingetBootstrapAttempted = $true

    if ($NoNetwork -or $NoExternalActions) {
        Write-Warn (Get-AkWord -Key 'windows.windows_bootstrap.message_023')
        Write-WingetUnavailable
        return
    }

    Write-Info (Get-AkWord -Key 'windows.windows_bootstrap.message_024')
    try {
        # First, the owner's proven Sandbox winget-enable command with no downloads. In a warm
        # sandbox (framework deps already staged) this alone enables winget.
        if (Register-AppInstaller) {
            $script:Winget = Find-Winget
            Write-Ok (Get-AkWord -Key 'windows.windows_bootstrap.extra_032' -Values @("$script:Winget"))
            return
        }
        # Registration failed because the current App Installer bundle's framework dependencies
        # (WindowsAppRuntime 1.8, VCLibs, UI.Xaml) are not staged in a fresh sandbox. Stage them,
        # then retry the exact same registration command.
        Ensure-WindowsAppRuntime18
        if (Register-AppInstaller) {
            $script:Winget = Find-Winget
            Write-Ok (Get-AkWord -Key 'windows.windows_bootstrap.extra_033' -Values @("$script:Winget"))
            return
        }
        if (-not (Test-WindowsSandbox)) {
            if (Invoke-WinGetRepair) {
                $script:Winget = Find-Winget
                Write-Ok (Get-AkWord -Key 'windows.windows_bootstrap.extra_034' -Values @("$script:Winget"))
                return
            }
        } else {
            Write-Info (Get-AkWord -Key 'windows.windows_bootstrap.message_025')
        }
        if (Install-WinGetDirect) {
            $script:Winget = Find-Winget
            Write-Ok (Get-AkWord -Key 'windows.windows_bootstrap.extra_035' -Values @("$script:Winget"))
            return
        }
    } catch {
        Write-Warn (Get-AkWord -Key 'windows.windows_bootstrap.message_026' -Values @((Get-AkExceptionText -Exception $_.Exception -Canonical "$($_.Exception.Message)")))
    }

    Write-WingetUnavailable
}
