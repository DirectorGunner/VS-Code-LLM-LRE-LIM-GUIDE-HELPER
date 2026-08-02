param(
    [Parameter(Position = 0)]
    [string] $DevRoot,
    [string] $RepoName = 'agent-kaizen',
    [string] $RepoUrl = 'https://github.com/LevyBytes/agent-kaizen.git',
    [string] $RepoSource,
    [string] $Ref,
    [switch] $NoPersistDevRoot,
    [switch] $NoPrompt,
    [switch] $NoPause,
    [switch] $PlanOnly,
    [switch] $ListSteps,
    [string] $EmitPlanJson,
    [switch] $SelfTest,
    [switch] $NoProgressHeader,
    [switch] $NoNetwork,
    [switch] $NoExternalActions,
    [switch] $NoUserEnvWrites,
    [switch] $AssumeYes,
    [switch] $WithRust,
    [switch] $WithBuildTools,
    [switch] $WithDotNet,
    [switch] $WithCMake,
    [switch] $WithNode,
    [switch] $WithClaudeRuntime,
    [switch] $WithVSCode,
    [switch] $NoDevTools,
    [string] $PyTursoWheelUrl,
    [ValidatePattern('^[0-9a-fA-F]{64}$')]
    [string] $PyTursoWheelSha256,
    [switch] $UpdateExisting,
    [string] $ProjectName,
    [string] $Duplicate,
    [string] $NewVenv,
    [ValidateSet('link', 'copy')]
    [string] $ExtensionMode = 'link',
    [string] $ExtensionId,
    [string] $ExtensionDisplayName,
    [ValidateSet('managed', 'external')]
    [string] $GitMode = 'managed',
    [string] $GitPath,
    [ValidateSet('managed', 'external', 'skip')]
    [string] $GhMode = 'managed',
    [string] $GhPath,
    [switch] $AkElevatedChild
)

$script:ExtensionModeExplicit = $PSBoundParameters.ContainsKey('ExtensionMode')
$script:ExtensionMode = $ExtensionMode.ToLowerInvariant()
$script:ExtensionId = [string]$ExtensionId
$script:ExtensionDisplayName = [string]$ExtensionDisplayName
$script:DuplicationPlan = $null
$script:GitModeExplicit = $PSBoundParameters.ContainsKey('GitMode')
$script:GhModeExplicit = $PSBoundParameters.ContainsKey('GhMode')
$script:GitMode = $GitMode.ToLowerInvariant()
$script:GhMode = $GhMode.ToLowerInvariant()
$script:GitPath = [string]$GitPath
$script:GhPath = [string]$GhPath
if (-not [string]::IsNullOrWhiteSpace($script:GitPath) -and -not $script:GitModeExplicit) { $script:GitMode = 'external' }
if (-not [string]::IsNullOrWhiteSpace($script:GhPath) -and -not $script:GhModeExplicit) { $script:GhMode = 'external' }

function Write-AkIntroduction {
    Write-Host ''
    Write-Host 'Running in a dedicated elevated Windows PowerShell 5.1 window.'
    Write-Host 'Agent Kaizen is a local SAVMI/Kaizen system for planning, verifying, recording, and improving AI coding-agent work.'
    Write-Host 'DEVROOT is the parent folder for its managed tools, projects, environments, and setup logs.'
    Write-Host 'Managed tools are used by default; detected external tools are used only when you explicitly select them.'
    Write-Host 'Administrator approval is requested because some optional Windows prerequisites may require it.'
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
        Write-Error ("Could not start the elevated PowerShell installer: {0}" -f $_.Exception.Message)
        exit 1
    }
}
if (-not $automationMode -and -not (Test-AkAdministrator)) {
    Write-Error 'The dedicated Windows PowerShell installer did not receive an administrator token.'
    exit 1
}
if (-not $automationMode) { Write-AkIntroduction }

# -ProjectName is a friendlier alias for the project/folder name; it wins when both are given.
if (-not [string]::IsNullOrWhiteSpace($ProjectName)) { $RepoName = $ProjectName }

$ErrorActionPreference = 'Stop'
$script:ClaudeRuntimeSelected = $false
$script:ClaudeRuntimeSelectionSource = 'default'
if ($PSBoundParameters.ContainsKey('WithClaudeRuntime')) {
    $script:ClaudeRuntimeSelected = [bool]$WithClaudeRuntime
    $script:ClaudeRuntimeSelectionSource = 'cli'
} else {
    $claudeRuntimeEnv = [Environment]::GetEnvironmentVariable('AK_WITH_CLAUDE_RUNTIME', 'Process')
    if ($null -ne $claudeRuntimeEnv) {
        switch ($claudeRuntimeEnv.Trim().ToLowerInvariant()) {
            '1' { $script:ClaudeRuntimeSelected = $true }
            'true' { $script:ClaudeRuntimeSelected = $true }
            'enabled' { $script:ClaudeRuntimeSelected = $true }
            '0' { $script:ClaudeRuntimeSelected = $false }
            'false' { $script:ClaudeRuntimeSelected = $false }
            'disabled' { $script:ClaudeRuntimeSelected = $false }
            default { throw 'AK_WITH_CLAUDE_RUNTIME must be one of: 1, true, enabled, 0, false, disabled.' }
        }
        $script:ClaudeRuntimeSelectionSource = 'environment'
    }
}
# Suppress the built-in Write-Progress banner globally. Add-AppxPackage (winget/appx bootstrap) and
# Expand-Archive (CMake/VS Code/Node) otherwise render a flashing, offset, stale-record sticky banner
# (an epilepsy hazard). The installer's own [n/N] Write-Host step + download output is unaffected.
$ProgressPreference = 'SilentlyContinue'
# Make the normal interactive host unmistakable even when Windows uses the generic console icon.
$akWindowTitle = if ($automationMode) { 'Agent Kaizen Setup - Windows PowerShell 5.1' } else { 'Administrator: Agent Kaizen Setup - Windows PowerShell 5.1' }
try { $Host.UI.RawUI.WindowTitle = $akWindowTitle } catch {}
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}

# A long-running VS Code window can retain a stale process environment after an explicitly authorized
# User PATH repair. Refresh only each generated terminal process from the current persistent values.
$WorkspaceTerminalCommandTail = @(
    'if (Test-Path $pythonActivate) { & $pythonActivate } else { Write-Warning ''Python venv not found. Run the setup script.'' }; '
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
      "AGENT_KAIZEN_VENV": "${workspaceFolder:__AK_WS_LABEL__}/../Python/venvs/__AK_VENV_NAME__",
      "KAIZEN_REPO_ROOT": "${workspaceFolder:__AK_WS_LABEL__}"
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
    [pscustomobject]@{ Id = 'devroot'; Name = 'Resolve DEVROOT and create setup folders' },
    [pscustomobject]@{ Id = 'preflight'; Name = 'Preflight Windows Sandbox, source, and safety mode' },
    [pscustomobject]@{ Id = 'toolselect'; Name = 'Choose developer tools to install' },
    [pscustomobject]@{ Id = 'winget'; Name = 'Detect winget (optional; Git/Python fall back to direct downloads)' },
    [pscustomobject]@{ Id = 'git'; Name = 'Install or validate the selected Git CLI' },
    [pscustomobject]@{ Id = 'gh'; Name = 'Install, validate, or explicitly skip GitHub CLI (gh)' },
    [pscustomobject]@{ Id = 'python'; Name = 'Install or validate Python 3.12+' },
    [pscustomobject]@{ Id = 'rust'; Name = 'Install Rust (needed to compile Turso)' },
    [pscustomobject]@{ Id = 'buildtools'; Name = 'Install Visual Studio Build Tools (needed to compile Turso)' },
    [pscustomobject]@{ Id = 'repo'; Name = 'Clone or update Agent Kaizen repository' },
    [pscustomobject]@{ Id = 'venv'; Name = 'Create or refresh shared Python venv' },
    [pscustomobject]@{ Id = 'deps'; Name = 'Install Agent Kaizen Python dependencies' },
    [pscustomobject]@{ Id = 'workspace'; Name = 'Generate workspace, launcher, and skills folder' },
    [pscustomobject]@{ Id = 'skills'; Name = 'Select and install Agent Kaizen skills' },
    [pscustomobject]@{ Id = 'health'; Name = 'Initialize DB and run health checks' },
    [pscustomobject]@{ Id = 'dotnet'; Name = 'Optional: install .NET SDKs (8 and 9)' },
    [pscustomobject]@{ Id = 'cmake'; Name = 'Optional: install CMake' },
    [pscustomobject]@{ Id = 'node'; Name = 'Optional: install Node.js' },
    [pscustomobject]@{ Id = 'claude-runtime'; Name = 'Optional: install or validate Claude provider runtime' },
    [pscustomobject]@{ Id = 'vscode'; Name = 'Optional: install VS Code' }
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
        if ($PlanOnly) { Write-Host ''; Write-Ok 'Plan-only complete; no install actions were run.' }
    } elseif ($SelfTest) {
        Write-Host '=== Agent Kaizen installer self-test ==='
        Write-Host 'No installers, downloads, repo actions, user environment writes, or GUI launches will run.'
        foreach ($step in $script:Steps) {
            Invoke-AkStep -Id $step.Id -Name $step.Name -Body { }
        }
        Write-Host ''
        Write-Ok 'Self-test complete; step shape validated without install actions.'
    } else {
        Write-Host '=== Agent Kaizen installer ==='
        Write-Host ("DEVROOT: {0}" -f $script:DevRoot)
        Write-Host ("Logs   : {0}" -f $script:LogRoot)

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
        Invoke-AkStep -Id 'toolselect' -Name (Get-AkStepName 'toolselect') -Body { Write-Ok 'Previously reviewed tool ownership and developer-tool choices confirmed.' }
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
        $null = Invoke-AkOptionalStep -Id 'claude-runtime' -Name (Get-AkStepName 'claude-runtime') -Body { Ensure-AkClaudeRuntime }
        $null = Invoke-AkOptionalStep -Id 'vscode' -Name (Get-AkStepName 'vscode') -Body { Ensure-VSCode }

        Write-Host ''
        if ($script:OptionalFailures.Count -gt 0) {
            $akExitCode = 1
            $script:FinalStatus = 'PARTIAL'
            Write-AkBanner -Completed $script:Steps.Count -StepNo $script:Steps.Count -Status 'PARTIAL' -Name 'Core ready; optional failures' -Activity ''
            Write-AkOptionalFailureSummary
        } else {
            $script:FinalStatus = 'COMPLETE'
            Write-AkBanner -Completed $script:Steps.Count -StepNo $script:Steps.Count -Status 'done' -Name 'Complete' -Activity ''
            Write-Host 'Agent Kaizen setup complete.' -ForegroundColor Green
        }
        Save-AkState
        Write-Host ("Repository : {0}" -f $script:RepoPath)
        Write-Host ("Venv       : {0}" -f $script:VenvRoot)
        Write-Host ("Logs       : {0}" -f $script:LogRoot)
        if (-not [string]::IsNullOrWhiteSpace($script:TranscriptLogPath)) { Write-Host ("Transcript : {0}" -f $script:TranscriptLogPath) }
        if (-not [string]::IsNullOrWhiteSpace($script:SupportBundlePath)) { Write-Host ("Support    : {0}" -f $script:SupportBundlePath) }
        Write-Host ("Open VS Code with: {0}" -f (Join-Path $script:RepoPath "open-$RepoName-vscode.cmd"))
        }
    }
} catch {
    $akExitCode = 1
    $script:FinalStatus = 'FAILED'
    try { Save-AkState } catch {}
    Write-AkFailureReport -ErrorRecord $_
    Write-Host 'Setup may have applied earlier validated changes before this failure. Review setup-state.json and the logs. Managed tool replacements retain rollback backups; correct the reported cause before rerunning.'
} finally {
    Stop-AkTranscript
    Copy-AkLogMirror
}

Pause-IfNeeded

exit $akExitCode
