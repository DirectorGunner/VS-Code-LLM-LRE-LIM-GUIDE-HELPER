#Requires -Version 5.1
<#
.SYNOPSIS
Install the opt-in PyTorch extra for in-process sentence-transformers embeddings and semantic chunking.
.DESCRIPTION
Installs into the explicit interpreter or required shared Kaizen venv. CUDA is the default; -Cpu selects CPU-only torch. The CUDA 12.1 index is a conservative compatibility default, not GPU auto-detection; override -CudaIndex when the local driver/GPU requires a newer wheel such as cu128.
.PARAMETER DevRoot
DEVROOT containing the shared Kaizen venv and external model cache.
.PARAMETER PythonExe
Explicit interpreter; otherwise the shared Kaizen venv is required.
.PARAMETER Cpu
Install CPU-only torch instead of the CUDA default.
.PARAMETER CudaIndex
Torch CUDA wheel index used when -Cpu is absent.
.PARAMETER PlanOnly
Print the step plan without running external actions.
.PARAMETER ListSteps
Print the step plan and exit.
.PARAMETER EmitPlanJson
Write the plan JSON when listing, planning, or self-testing.
.PARAMETER SelfTest
Validate step shapes without running external actions.
.PARAMETER NoProgressHeader
Suppress the repainting progress dashboard.
.PARAMETER NoNetwork
Block pip package installation.
.PARAMETER NoExternalActions
Block directory creation and native commands.
.PARAMETER NoUserEnvWrites
Shared installer selector; this script sets HF_HOME only in the current process and never persists user variables. It takes the cache from DEVMODELS1 when that is declared.
.PARAMETER AssumeYes
Shared non-interactive installer selector; this script has no prompt.
.PARAMETER NoInput
Prevent interactive DEVROOT selection.
.EXAMPLE
setup\install-pytorch.ps1 -PlanOnly -NoNetwork -NoExternalActions -NoUserEnvWrites -NoInput
#>
[CmdletBinding()]
param(
    [Alias('RaizDesarrollo')] [string]$DevRoot,
    [Alias('EjecutablePython')] [string]$PythonExe,
    [switch]$Cpu,
    [Alias('IndiceCuda')] [string]$CudaIndex = 'https://download.pytorch.org/whl/cu121',
    [Alias('SoloPlan')] [switch]$PlanOnly,
    [Alias('ListarPasos')] [switch]$ListSteps,
    [Alias('EmitirPlanJson')] [string]$EmitPlanJson,
    [Alias('Autoprueba')] [switch]$SelfTest,
    [Alias('SinCabeceraProgreso')] [switch]$NoProgressHeader,
    [Alias('SinRed')] [switch]$NoNetwork,
    [Alias('SinAccionesExternas')] [switch]$NoExternalActions,
    [Alias('SinEscriturasEntornoUsuario')] [switch]$NoUserEnvWrites,
    [Alias('AsumirSi')] [switch]$AssumeYes,
    [Alias('SinEntrada')] [switch]$NoInput,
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
if ($Help) { Write-Host (Get-AkWord -Key 'optional.install_pytorch.help'); return }

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'installer-common.ps1')

$repoRoot = Split-Path -Parent $PSScriptRoot
$resolvedDevRoot = Resolve-AkDevRoot -DevRoot $DevRoot -RepoRoot $repoRoot -NoInput:$NoInput
$steps = @(
    [pscustomobject]@{ Id='preflight'; Name='Resolve DEVROOT, Python, and model cache'; DisplayKey = 'optional.install_pytorch.extra_002' },
    [pscustomobject]@{ Id='torch'; Name='Install or validate torch wheel'; DisplayKey = 'optional.install_pytorch.extra_003' },
    [pscustomobject]@{ Id='extra'; Name='Install Agent Kaizen PyTorch extra'; DisplayKey = 'optional.install_pytorch.extra_004' },
    [pscustomobject]@{ Id='summary'; Name='Print backend environment and verification command'; DisplayKey = 'optional.install_pytorch.extra_005' }
)
Initialize-AkInstaller -Name 'Agent Kaizen PyTorch extra installer' -NameKey 'optional.install_pytorch.extra_006' -RepoRoot $repoRoot -DevRoot $resolvedDevRoot -Steps $steps -PlanOnly:($PlanOnly -or $ListSteps) -NoProgressHeader:$NoProgressHeader -NoNetwork:$NoNetwork -NoExternalActions:$NoExternalActions -NoUserEnvWrites:$NoUserEnvWrites -AssumeYes:$AssumeYes -NoInput:$NoInput -SelfTest:$SelfTest

if ($ListSteps -or $PlanOnly) {
    Show-AkPlan
    if (-not [string]::IsNullOrWhiteSpace($EmitPlanJson)) { Write-AkPlanJson -Path $EmitPlanJson }
    exit 0
}
if ($SelfTest) {
    Show-AkPlan
    if (-not [string]::IsNullOrWhiteSpace($EmitPlanJson)) { Write-AkPlanJson -Path $EmitPlanJson }
}

$script:AkPython = ''
$script:AkCache = $env:DEVMODELS1

Invoke-AkStep -Id 'preflight' -Name 'Resolve DEVROOT, Python, and model cache' -ScriptBlock {
    $script:AkPython = Resolve-AkPythonExe -PythonExe $PythonExe -DevRoot $resolvedDevRoot -RequireShared
    if (-not $script:AkCache) { throw (New-AkLanguageError -Key 'optional.install_pytorch.message_001') }
    if (-not (Test-Path -LiteralPath $script:AkCache)) { Assert-AkExternalAllowed (New-AkLanguageText -Key 'optional.install_pytorch.extra_008' -Values @($script:AkCache)) }
    New-AkDirectory $script:AkCache
    $env:HF_HOME = $script:AkCache
    Write-Host ((Get-AkWord -Key 'optional.install_pytorch.message_002') -f $script:AkPython) -ForegroundColor Cyan
    Write-Host ((Get-AkWord -Key 'optional.install_pytorch.message_003') -f $script:AkCache) -ForegroundColor Cyan
}

Invoke-AkStep -Id 'torch' -Name 'Install or validate torch wheel' -ScriptBlock {
    Assert-AkNetworkAllowed (New-AkLanguageText -Key 'optional.install_pytorch.extra_010')
    if ($Cpu) {
        Invoke-AkNative -Exe $script:AkPython -Arguments @('-m','pip','install','torch') -ActivityNote (Get-AkWord -Key 'optional.install_pytorch.extra_011') | Out-Null
    } else {
        Invoke-AkNative -Exe $script:AkPython -Arguments @('-m','pip','install','torch','--index-url',$CudaIndex) -ActivityNote ((Get-AkWord -Key 'optional.install_pytorch.extra_013') -f $CudaIndex) | Out-Null
    }
}

Invoke-AkStep -Id 'extra' -Name 'Install Agent Kaizen PyTorch extra' -ScriptBlock {
    $req = Join-Path $repoRoot 'requirements-pytorch.txt'
    if (-not (Test-Path -LiteralPath $req)) { throw (New-AkLanguageError -Key 'optional.install_pytorch.message_004' -Values @("$req")) }
    Assert-AkNetworkAllowed (New-AkLanguageText -Key 'optional.install_pytorch.extra_016')
    Invoke-AkNative -Exe $script:AkPython -Arguments @('-m','pip','install','-r',$req) -ActivityNote (Get-AkWord -Key 'optional.install_pytorch.extra_017') | Out-Null
}

Invoke-AkStep -Id 'summary' -Name 'Print backend environment and verification command' -ScriptBlock {
    Write-Host ''
    Write-Host (Get-AkWord -Key 'optional.install_pytorch.message_005') -ForegroundColor Green
    Write-Host ("  `$env:HF_HOME              = '{0}'" -f $script:AkCache)
    Write-Host "  `$env:KAIZEN_EMBED_BACKEND = 'sentence-transformers'"
    Write-Host "  `$env:KAIZEN_EMBED_MODEL   = 'codefuse-ai/F2LLM-v2-1.7B'"
    Write-Host ((Get-AkWord -Key 'optional.install_pytorch.message_009') -f $script:AkPython, (Join-Path $repoRoot 'kaizen.py'))
}
