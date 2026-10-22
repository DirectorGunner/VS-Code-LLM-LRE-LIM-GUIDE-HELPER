param(
    [Parameter(Position = 0)]
    [Alias('RaizDesarrollo')] [string] $DevRoot,
    [Alias('NombreRepositorio')] [string] $RepoName = 'agent-kaizen',
    [Alias('UrlRepositorio')] [string] $RepoUrl = 'https://github.com/LevyBytes/agent-kaizen.git',
    [Alias('OrigenRepositorio')] [string] $RepoSource,
    [Alias('Referencia')] [string] $Ref,
    [Alias('NoGuardarDevRoot')] [switch] $NoPersistDevRoot,
    [Alias('SinSolicitudes')] [switch] $NoPrompt,
    [Alias('SinPausa')] [switch] $NoPause,
    [Alias('SoloPlan')] [switch] $PlanOnly,
    [Alias('ListarPasos')] [switch] $ListSteps,
    [Alias('EmitirPlanJson')] [string] $EmitPlanJson,
    [Alias('Autoprueba')] [switch] $SelfTest,
    [Alias('SinCabeceraProgreso')] [switch] $NoProgressHeader,
    [Alias('SinRed')] [switch] $NoNetwork,
    [Alias('SinAccionesExternas')] [switch] $NoExternalActions,
    [Alias('SinEscriturasEntornoUsuario')] [switch] $NoUserEnvWrites,
    [Alias('AsumirSi')] [switch] $AssumeYes,
    [Alias('ConRust')] [switch] $WithRust,
    [Alias('ConHerramientasCompilacion')] [switch] $WithBuildTools,
    [Alias('ConDotNet')] [switch] $WithDotNet,
    [Alias('ConCMake')] [switch] $WithCMake,
    [Alias('ConNode')] [switch] $WithNode,
    [Alias('ConVSCode')] [switch] $WithVSCode,
    [Alias('SinHerramientasDesarrollo')] [switch] $NoDevTools,
    [Alias('UrlWheelPyTurso')] [string] $PyTursoWheelUrl,
    [ValidatePattern('^[0-9a-fA-F]{64}$')]
    [Alias('Sha256WheelPyTurso')] [string] $PyTursoWheelSha256,
    [Alias('ActualizarExistente')] [switch] $UpdateExisting,
    [Alias('NombreProyecto')] [string] $ProjectName,
    [Alias('Duplicar')] [string] $Duplicate,
    [Alias('NuevoEntornoVirtual')] [string] $NewVenv,
    [ValidateSet('link', 'copy', 'enlace', 'copia')]
    [Alias('ModoExtension')] [string] $ExtensionMode = 'link',
    [Alias('IdExtension')] [string] $ExtensionId,
    [Alias('NombreVisibleExtension')] [string] $ExtensionDisplayName,
    [ValidateSet('managed', 'external', 'administrado', 'externo')]
    [Alias('ModoGit')] [string] $GitMode = 'managed',
    [Alias('RutaGit')] [string] $GitPath,
    [ValidateSet('managed', 'external', 'skip', 'administrado', 'externo', 'omitir')]
    [Alias('ModoGh')] [string] $GhMode = 'managed',
    [Alias('RutaGh')] [string] $GhPath,
    [switch] $AkElevatedChild,
    [Alias('Idioma')] [string]$LanguagePack,
    [Alias('Ayuda')] [switch]$Help
)
$akLanguagePreviousErrorAction = $ErrorActionPreference
try {
    $ErrorActionPreference = 'Stop'
    $akLanguageLoader = Join-Path $PSScriptRoot 'installer-language.ps1'
    $akLanguageLoaderItem = Get-Item -LiteralPath $akLanguageLoader -Force -ErrorAction Stop
    if ($akLanguageLoaderItem.PSIsContainer -or ($akLanguageLoaderItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'AK_LANGUAGE_PATH' }
    . $akLanguageLoader
    Initialize-AkLanguage -LanguagePack $LanguagePack
} catch {
    $_.ErrorDetails = New-Object System.Management.Automation.ErrorDetails(('Setup language data is unavailable or invalid. Keep the complete setup/languages folder with the installer. / Los datos de idioma de instalación no están disponibles o no son válidos. Conserve la carpeta setup/languages completa junto al instalador.' + "`n" + $_.Exception.Message))
    throw
} finally {
    $ErrorActionPreference = $akLanguagePreviousErrorAction
}
if ($Help) { Write-Host (Get-AkWord -Key 'windows.install_agent_kaizen.help'); return }


$script:ExtensionModeExplicit = $PSBoundParameters.ContainsKey('ExtensionMode')
$script:ExtensionMode = Resolve-AkLanguageChoice -Domain 'extension' -Value $ExtensionMode.ToLowerInvariant()
$script:ExtensionId = [string]$ExtensionId
$script:ExtensionDisplayName = [string]$ExtensionDisplayName
$script:DuplicationPlan = $null
$script:GitModeExplicit = $PSBoundParameters.ContainsKey('GitMode')
$script:GhModeExplicit = $PSBoundParameters.ContainsKey('GhMode')
$script:GitMode = Resolve-AkLanguageChoice -Domain 'mode' -Value $GitMode.ToLowerInvariant()
$script:GhMode = Resolve-AkLanguageChoice -Domain 'mode' -Value $GhMode.ToLowerInvariant()
$script:GitPath = [string]$GitPath
$script:GhPath = [string]$GhPath
if (-not [string]::IsNullOrWhiteSpace($script:GitPath) -and -not $script:GitModeExplicit) { $script:GitMode = 'external' }
if (-not [string]::IsNullOrWhiteSpace($script:GhPath) -and -not $script:GhModeExplicit) { $script:GhMode = 'external' }

function Write-AkIntroduction {
    Write-Host ''
    Write-Host (Get-AkWord -Key 'windows.install_agent_kaizen.message_001')
    Write-Host (Get-AkWord -Key 'windows.install_agent_kaizen.message_002')
    Write-Host (Get-AkWord -Key 'windows.install_agent_kaizen.message_003')
    Write-Host (Get-AkWord -Key 'windows.install_agent_kaizen.message_004')
    Write-Host (Get-AkWord -Key 'windows.install_agent_kaizen.message_005')
}

function ConvertTo-AkElevationToken {
    param([Parameter(Mandatory)][string] $Value)
    if ($Value.Length -eq 0) { return '""' }
    if ($Value -notmatch '[\s"]') { return $Value }
    $escaped = [regex]::Replace($Value, '(\\*)"', '$1$1\"')
    $escaped = [regex]::Replace($escaped, '(\\+)$', '$1$1')
    return '"' + $escaped + '"'
}

function Test-AkAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    return (New-Object Security.Principal.WindowsPrincipal($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

$automationMode = $SelfTest -or $PlanOnly -or $ListSteps -or $NoPrompt -or $NoNetwork -or $NoExternalActions
if (-not $automationMode -and -not $AkElevatedChild) {
    $elevationArgs = New-Object System.Collections.Generic.List[string]
    foreach ($token in @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (ConvertTo-AkElevationToken $PSCommandPath))) { $elevationArgs.Add($token) }
    foreach ($name in @($PSBoundParameters.Keys | Where-Object { $_ -ne 'AkElevatedChild' } | Sort-Object)) {
        $value = $PSBoundParameters[$name]
        if ($value -is [Management.Automation.SwitchParameter]) {
            if ([bool]$value) { $elevationArgs.Add("-$name") }
            continue
        }
        $elevationArgs.Add("-$name")
        $elevationArgs.Add((ConvertTo-AkElevationToken ([string]$value)))
    }
    $elevationArgs.Add('-AkElevatedChild')
    try {
        $elevated = Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList ($elevationArgs -join ' ') -Wait -PassThru
        exit $elevated.ExitCode
    } catch {
        try { Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue } catch {}
        Write-Error ((Get-AkWord -Key 'windows.install_agent_kaizen.extra_003') -f (Get-AkErrorText $_.Exception))
        exit 1
    }
}
if (-not $automationMode -and -not (Test-AkAdministrator)) {
    Write-Error (Get-AkWord -Key 'windows.install_agent_kaizen.extra_004')
    exit 1
}
if (-not $automationMode) { Write-AkIntroduction }

# -ProjectName is a friendlier alias for the project/folder name; it wins when both are given.
if (-not [string]::IsNullOrWhiteSpace($ProjectName)) { $RepoName = $ProjectName }

$ErrorActionPreference = 'Stop'
# Suppress the built-in Write-Progress banner globally. Add-AppxPackage (winget/appx bootstrap) and
# Expand-Archive (CMake/VS Code/Node) otherwise render a flashing, offset, stale-record sticky banner
# (an epilepsy hazard). The installer's own [n/N] Write-Host step + download output is unaffected.
$ProgressPreference = 'SilentlyContinue'
# Make the normal interactive host unmistakable even when Windows uses the generic console icon.
$akWindowTitle = if ($automationMode) { (Get-AkWord -Key 'windows.install_agent_kaizen.extra_005') } else { (Get-AkWord -Key 'windows.install_agent_kaizen.extra_006') }
try { $Host.UI.RawUI.WindowTitle = $akWindowTitle } catch {}
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}

# A long-running VS Code window can retain a stale process environment after an explicitly authorized
# User PATH repair. Refresh only each generated terminal process from the current persistent values.
$workspaceWarningText = (Get-AkWord -Key 'common.generated.venv_missing').Replace("'", "''")
$WorkspaceTerminalCommandTail = @(
    ('if (Test-Path $pythonActivate) { & $pythonActivate } else { Write-Warning ''' + $workspaceWarningText + ''' }; ')
    'Set-Location $projectRoot'
) -join ''
$WorkspaceJson = @'
{
  "folders": [
    {
      "name": "__AK_WS_LABEL__",
      "path": ".."
    },
    {
      "name": "SKILLS",
      "path": "../../SKILLS"
    }
  ],
  "settings": {
    "terminal.integrated.cwd": "${workspaceFolder:__AK_WS_LABEL__}",
    "terminal.integrated.defaultProfile.windows": "Agent Kaizen Developer PowerShell",
    "terminal.integrated.profiles.windows": {
      "Agent Kaizen Developer PowerShell": {
        "path": "powershell.exe",
        "args": [
          "-NoExit",
          "-ExecutionPolicy",
          "Bypass",
          "-Command",
          "$akMachinePath=[Environment]::GetEnvironmentVariable('Path','Machine'); $akUserPath=[Environment]::GetEnvironmentVariable('Path','User'); $env:Path=(@($akMachinePath,$akUserPath) | Where-Object { -not [string]::IsNullOrWhiteSpace($_) }) -join ';'; __AK_DEVSHELL_PREFIX__$projectRoot=(Resolve-Path '${workspaceFolder:__AK_WS_LABEL__}').Path; $pythonActivate='${workspaceFolder:__AK_WS_LABEL__}/../Python/venvs/__AK_VENV_NAME__/Scripts/Activate.ps1'; __AK_TERMINAL_COMMAND_TAIL__"
        ]
      },
      "PowerShell": {
        "source": "PowerShell"
      }
    },
    "terminal.integrated.env.windows": {
      "AGENT_KAIZEN_ROOT": "${workspaceFolder:__AK_WS_LABEL__}",
      "AGENT_KAIZEN_VENV": "${workspaceFolder:__AK_WS_LABEL__}/../Python/venvs/__AK_VENV_NAME__"
    },
    "python.defaultInterpreterPath": "${workspaceFolder:__AK_WS_LABEL__}/../Python/venvs/__AK_VENV_NAME__/Scripts/python.exe",
    "python.terminal.activateEnvironment": false,
    "files.exclude": {
      "**/__pycache__": true
    },
    "search.exclude": {
      "**/__pycache__": true
    }
  }
}
'@
$WorkspaceJson = $WorkspaceJson.Replace('__AK_TERMINAL_COMMAND_TAIL__', $WorkspaceTerminalCommandTail)

$LauncherCmd = @'
@echo off
setlocal

set "AGENT_KAIZEN_ROOT=%~dp0"
cd /d "%AGENT_KAIZEN_ROOT%"

code "%AGENT_KAIZEN_ROOT%_workspace\__AK_WS_FILE__"

endlocal
'@

$script:Steps = @(
    [pscustomobject]@{ Id = 'devroot'; Name = 'Resolve DEVROOT and create setup folders'; DisplayKey = 'windows.install_agent_kaizen.extra_009' },
    [pscustomobject]@{ Id = 'preflight'; Name = 'Preflight Windows Sandbox, source, and safety mode'; DisplayKey = 'windows.install_agent_kaizen.extra_010' },
    [pscustomobject]@{ Id = 'toolselect'; Name = 'Choose developer tools to install'; DisplayKey = 'windows.install_agent_kaizen.extra_011' },
    [pscustomobject]@{ Id = 'winget'; Name = 'Detect winget (optional; Git/Python fall back to direct downloads)'; DisplayKey = 'windows.install_agent_kaizen.extra_012' },
    [pscustomobject]@{ Id = 'git'; Name = 'Install or validate the selected Git CLI'; DisplayKey = 'windows.install_agent_kaizen.extra_013' },
    [pscustomobject]@{ Id = 'gh'; Name = 'Install, validate, or explicitly skip GitHub CLI (gh)'; DisplayKey = 'windows.install_agent_kaizen.extra_014' },
    [pscustomobject]@{ Id = 'python'; Name = 'Install or validate Python 3.12+'; DisplayKey = 'windows.install_agent_kaizen.extra_015' },
    [pscustomobject]@{ Id = 'rust'; Name = 'Install Rust (needed to compile Turso)'; DisplayKey = 'windows.install_agent_kaizen.extra_016' },
    [pscustomobject]@{ Id = 'buildtools'; Name = 'Install Visual Studio Build Tools (needed to compile Turso)'; DisplayKey = 'windows.install_agent_kaizen.extra_017' },
    [pscustomobject]@{ Id = 'repo'; Name = 'Clone or update Agent Kaizen repository'; DisplayKey = 'windows.install_agent_kaizen.extra_018' },
    [pscustomobject]@{ Id = 'venv'; Name = 'Create or refresh shared Python venv'; DisplayKey = 'windows.install_agent_kaizen.extra_019' },
    [pscustomobject]@{ Id = 'deps'; Name = 'Install Agent Kaizen Python dependencies'; DisplayKey = 'windows.install_agent_kaizen.extra_020' },
    [pscustomobject]@{ Id = 'workspace'; Name = 'Generate workspace, launcher, and skills folder'; DisplayKey = 'windows.install_agent_kaizen.extra_021' },
    [pscustomobject]@{ Id = 'skills'; Name = 'Select and install Agent Kaizen skills'; DisplayKey = 'windows.install_agent_kaizen.extra_022' },
    [pscustomobject]@{ Id = 'health'; Name = 'Initialize DB and run health checks'; DisplayKey = 'windows.install_agent_kaizen.extra_023' },
    [pscustomobject]@{ Id = 'dotnet'; Name = 'Optional: install .NET SDKs (8 and 9)'; DisplayKey = 'windows.install_agent_kaizen.extra_024' },
    [pscustomobject]@{ Id = 'cmake'; Name = 'Optional: install CMake'; DisplayKey = 'windows.install_agent_kaizen.extra_025' },
    [pscustomobject]@{ Id = 'node'; Name = 'Optional: install Node.js'; DisplayKey = 'windows.install_agent_kaizen.extra_026' },
    [pscustomobject]@{ Id = 'vscode'; Name = 'Optional: install VS Code with Claude Code and Codex'; DisplayKey = 'windows.install_agent_kaizen.extra_027' }
)

$script:StepRecords = New-Object System.Collections.ArrayList
$script:CurrentStep = 0
$script:CommandCounter = 0
# User-skipped-step signalling (set by Set-AkStepSkipped; read by Invoke-AkStep).
$script:StepSkipped = $false
$script:StepSkipReason = ''
# Sticky progress banner state (reserved-block cursor rewrite; see Initialize-AkBanner/Write-AkBanner).
$script:BannerEnabled = $false
$script:BannerTop = 0
$script:BannerHeight = 6
$script:BannerCompleted = 0
$script:BannerStepNo = 0
$script:BannerStatus = 'working'
$script:BannerName = ''
$script:BannerActivity = ''
$script:BannerLastPaintTicks = 0
$script:BannerLastActivityPct = -1
$script:RequestedDevRoot = $DevRoot
$script:DevRoot = $null
$script:RepoPath = $null
$script:KaizenRoot = $null
$script:VenvRoot = $null
$script:VenvPython = $null
$script:PythonBaseDir = $null
$script:LogRoot = $null
$script:StatePath = $null
$script:WorkRoot = $null
$script:Winget = $null
$script:Python = $null
$script:Git = $null
$script:Gh = $null
$script:GitVersion = $null
$script:GhVersion = $null
$script:GitSourceUri = $null
$script:GhSourceUri = $null
$script:GitProvenance = 'Agent Kaizen-managed PortableGit'
$script:GhProvenance = 'Agent Kaizen-managed GitHub CLI'
$script:FinalStatus = 'IN_PROGRESS'
$script:WindowsAppRuntimeInstallerPath = $null
$script:LastCommandLogPath = $null
$script:LastCommandLine = $null
$script:LastActivityNote = $null
$script:TranscriptLogPath = $null
$script:TranscriptStarted = $false
$script:SupportBundlePath = $null
$script:LastAppxActivityId = $null
$script:WingetBootstrapAttempted = $false
$script:WingetUnavailable = $false
$script:SmartAppControl = $null
# Optional dev-toolchain roots under DEVROOT (set in Initialize-AkContext).
$script:GitRoot = $null
$script:GhRoot = $null
$script:RustRoot = $null
$script:VSCodeRoot = $null
$script:DotNetRoot = $null
$script:CMakeRoot = $null
$script:NodeRoot = $null
$script:NpmGlobalDir = $null
$script:WheelCache = $null
$script:VsDevShell = $null
$script:VsInstallPath = $null
$script:VsDevShellModule = $null
# Which optional tools to install (resolved by Select-AkDevTools). Rust + Build Tools are needed
# only when the pinned pyturso distribution must be built locally instead of installed from a compatible wheel.
$script:ToolRust = $false
$script:ToolBuildTools = $false
$script:ToolDotNet = $false
$script:ToolCMake = $false
$script:ToolNode = $false
$script:ToolVSCode = $false
$script:OptionalFailures = New-Object System.Collections.ArrayList

# Managed Git, GitHub CLI, and the .NET bootstrap are immutable, hash-pinned inputs. Other
# toolchain constants below remain versioned fallbacks or vendor endpoints and are validated on disk.
# Bump path: refresh version, immutable asset URL, and SHA-256 together.
#   Git for Windows -> https://github.com/git-for-windows/git/releases (PortableGit assets)
#   Python          -> python.org Windows installer (last 3.12.x with a Windows binary installer)
#   Dev toolchain   -> Rust (winget Rustlang.Rustup), VS Build Tools (aka.ms/vs/17), VS Code archive, CMake (Kitware), Node (nodejs.org), .NET (dot.net)
$script:PinnedGitVersion = '2.55.0.2'
$script:PinnedGitPortableUri = 'https://github.com/git-for-windows/git/releases/download/v2.55.0.windows.2/PortableGit-2.55.0.2-64-bit.7z.exe'
$script:PinnedGitPortableSha256 = 'b20d42da3afa228e9fa6174480de820282667e799440d655e308f700dfa0d0df'
$script:PinnedGitPortableUriArm64 = 'https://github.com/git-for-windows/git/releases/download/v2.55.0.windows.2/PortableGit-2.55.0.2-arm64.7z.exe'
$script:PinnedGitPortableSha256Arm64 = '65b913a56a62d7a91fc11a2eecb08422aaa34332d3b2ea39457d2eda02c2f99c'
$script:PinnedGhVersion = '2.96.0'
$script:PinnedGhSha256 = 'c2d6acc935cd2f00e2144d7e036d5cd82e6b6bd5594e8c75aa75ef2a4ed6aac3'
$script:PinnedGhSha256Arm64 = 'c517e0b32c98a4ba90ac95af8d12cc3ac55781ab4ab72f9a91ce3de0541d2b09'
$script:PinnedPythonVersion = '3.12.10'
$script:PinnedVSBuildToolsUri = 'https://aka.ms/vs/17/release/vs_BuildTools.exe'
$script:PinnedVSCodeArchiveUri = 'https://update.code.visualstudio.com/latest/win32-x64-archive/stable'
$script:PinnedDotNetInstallScriptUri = 'https://raw.githubusercontent.com/dotnet/install-scripts/4a37a9f9d1a061fc389d6515100336db4e51710e/src/dotnet-install.ps1'
$script:PinnedDotNetInstallScriptSha256 = '3bb07bc8025211836c1e4f9d3f6a044e55b1fb6eec518a6c78851d04e210442b'
$script:PinnedCMakeVersion = '3.31.6'
$script:PinnedNodeVersion = '22.21.1'
$script:PinnedPyTursoVersion = '0.6.1'


# __AK_FUNCTION_MODULES_BEGIN__
$akFunctionParts = @(
    'diagnostics.ps1',
    'context_ui.ps1',
    'plan_steps.ps1',
    'processes.ps1',
    'windows_bootstrap.ps1',
    'source_tools.ps1',
    'python_tools.ps1',
    'optional_tools.ps1',
    'repository.ps1',
    'duplication_state.ps1',
    'duplication_apply.ps1'
)
foreach ($akFunctionPart in $akFunctionParts) {
    . (Join-Path (Join-Path $PSScriptRoot 'install-agent-kaizen-windows') $akFunctionPart)
}
# __AK_FUNCTION_MODULES_END__


$akExitCode = 0
try {
    Initialize-AkContext

    if ($ListSteps -or $PlanOnly) {
        if ($PlanOnly) {
            Resolve-AkProjectMode
            if (-not $script:DuplicateMode) { Select-AkDevTools }
        }
        Show-AkPlan
        if ($EmitPlanJson) { Write-AkPlanJson -Path $EmitPlanJson }
        if ($PlanOnly) { Write-Host ''; Write-Ok (Get-AkWord -Key 'windows.install_agent_kaizen.extra_034') }
    } elseif ($SelfTest) {
        Write-Host (Get-AkWord -Key 'windows.install_agent_kaizen.message_006')
        Write-Host (Get-AkWord -Key 'windows.install_agent_kaizen.message_007')
        foreach ($step in $script:Steps) {
            Invoke-AkStep -Id $step.Id -Name $step.Name -Body { }
        }
        Write-Host ''
        Write-Ok (Get-AkWord -Key 'windows.install_agent_kaizen.extra_035')
    } else {
        Write-Host (Get-AkWord -Key 'windows.install_agent_kaizen.message_008')
        Write-Host ("DEVROOT: {0}" -f $script:DevRoot)
        Write-Host ((Get-AkWord -Key 'windows.install_agent_kaizen.message_010') -f $script:LogRoot)

        # Resolve every user decision and show the complete plan before creating folders, persisting
        # DEVROOT/PATH, downloading packages, or invoking installers.
        Resolve-AkProjectMode
        if ($script:DuplicateMode) {
            Confirm-AkInstallPlan
        } else {
            Select-AkDevTools
            Confirm-AkInstallPlan
        }

        Initialize-AkBanner

        Invoke-AkStep -Id 'devroot' -Name (Get-AkStepName 'devroot') -Body ${function:Step-DevRoot}
        Start-AkTranscriptAndEnvironment

        Invoke-AkStep -Id 'preflight' -Name (Get-AkStepName 'preflight') -Body ${function:Step-Preflight}

        if ($script:DuplicateMode) {
            Invoke-AkDuplication
            $script:FinalStatus = 'COMPLETE'
            Save-AkState
        } else {
        Invoke-AkStep -Id 'toolselect' -Name (Get-AkStepName 'toolselect') -Body { Write-Ok (Get-AkWord -Key 'windows.install_agent_kaizen.extra_036') }
        if ($EmitPlanJson) { Write-AkPlanJson -Path $EmitPlanJson }
        Write-AkSelectionSupport
        Invoke-AkStep -Id 'winget' -Name (Get-AkStepName 'winget') -Body { Ensure-Winget }
        Invoke-AkStep -Id 'git' -Name (Get-AkStepName 'git') -Body { Ensure-Git }
        $null = Invoke-AkOptionalStep -Id 'gh' -Name (Get-AkStepName 'gh') -Body { Ensure-Gh }
        Invoke-AkStep -Id 'python' -Name (Get-AkStepName 'python') -Body { Ensure-Python }
        Invoke-AkStep -Id 'rust' -Name (Get-AkStepName 'rust') -Body { Ensure-Rust }
        Invoke-AkStep -Id 'buildtools' -Name (Get-AkStepName 'buildtools') -Body { Ensure-BuildTools }
        Invoke-AkStep -Id 'repo' -Name (Get-AkStepName 'repo') -Body ${function:Step-Repo}
        Invoke-AkStep -Id 'venv' -Name (Get-AkStepName 'venv') -Body ${function:Step-Venv}
        Invoke-AkStep -Id 'deps' -Name (Get-AkStepName 'deps') -Body ${function:Step-Dependencies}
        Invoke-AkStep -Id 'workspace' -Name (Get-AkStepName 'workspace') -Body ${function:Step-Workspace}
        $null = Invoke-AkOptionalStep -Id 'skills' -Name (Get-AkStepName 'skills') -Body { Ensure-Skills }
        Invoke-AkStep -Id 'health' -Name (Get-AkStepName 'health') -Body ${function:Step-Health}
        $null = Invoke-AkOptionalStep -Id 'dotnet' -Name (Get-AkStepName 'dotnet') -Body { Ensure-DotNet }
        $null = Invoke-AkOptionalStep -Id 'cmake' -Name (Get-AkStepName 'cmake') -Body { Ensure-CMake }
        $null = Invoke-AkOptionalStep -Id 'node' -Name (Get-AkStepName 'node') -Body { Ensure-Node }
        $null = Invoke-AkOptionalStep -Id 'vscode' -Name (Get-AkStepName 'vscode') -Body { Ensure-VSCode }

        Write-Host ''
        if ($script:OptionalFailures.Count -gt 0) {
            $akExitCode = 1
            $script:FinalStatus = 'PARTIAL'
            Write-AkBanner -Completed $script:Steps.Count -StepNo $script:Steps.Count -Status 'PARTIAL' -Name (Get-AkWord -Key 'windows.install_agent_kaizen.extra_037') -Activity ''
            Write-AkOptionalFailureSummary
        } else {
            $script:FinalStatus = 'COMPLETE'
            Write-AkBanner -Completed $script:Steps.Count -StepNo $script:Steps.Count -Status 'done' -Name 'Complete' -Activity ''
            Write-Host (Get-AkWord -Key 'windows.install_agent_kaizen.message_011') -ForegroundColor Green
        }
        Save-AkState
        Write-Host ((Get-AkWord -Key 'windows.install_agent_kaizen.message_012') -f $script:RepoPath)
        Write-Host ((Get-AkWord -Key 'windows.install_agent_kaizen.message_013') -f $script:VenvRoot)
        Write-Host ((Get-AkWord -Key 'windows.install_agent_kaizen.message_014') -f $script:LogRoot)
        if (-not [string]::IsNullOrWhiteSpace($script:TranscriptLogPath)) { Write-Host ((Get-AkWord -Key 'windows.install_agent_kaizen.message_015') -f $script:TranscriptLogPath) }
        if (-not [string]::IsNullOrWhiteSpace($script:SupportBundlePath)) { Write-Host ((Get-AkWord -Key 'windows.install_agent_kaizen.message_016') -f $script:SupportBundlePath) }
        Write-Host ((Get-AkWord -Key 'windows.install_agent_kaizen.message_017') -f (Join-Path $script:RepoPath "open-$RepoName-vscode.cmd"))
        }
    }
} catch {
    $akExitCode = 1
    $script:FinalStatus = 'FAILED'
    try { Save-AkState } catch {}
    Write-AkFailureReport -ErrorRecord $_
    Write-Host (Get-AkWord -Key 'windows.install_agent_kaizen.message_018')
} finally {
    Stop-AkTranscript
    Copy-AkLogMirror
}

Pause-IfNeeded

exit $akExitCode
