#Requires -Version 5.1
<#
  Guided install of ComfyUI as a DEVROOT sibling for Agent Kaizen's ComfyUI backend.

  Usage:
    setup\install-comfyui.ps1 [-Gpu] [-CudaIndex url] [-Repo url] [-DevRoot D:\dev] [-PythonExe path] [-VenvPath path]
    setup\install-comfyui.ps1 -ListSteps|-PlanOnly|-SelfTest [-EmitPlanJson path]
    Safety/automation: -NoNetwork -NoExternalActions -NoUserEnvWrites -AssumeYes -NoInput -NoProgressHeader

  -Gpu selects CUDA torch; -CudaIndex is used only with -Gpu, defaults to the CUDA 12.1 wheel index, and must match the local driver/runtime.
  -Repo overrides the clone source. The first install clones the current unpinned default-branch HEAD; warm re-runs do not update it.
  -VenvPath places the venv outside the default <DevRoot>\ComfyUI\.venv. The installer does not set COMFYUI_VENV; set it manually to the same path so the runtime finds the moved venv.
#>
[CmdletBinding()]
param(
    [Alias('RaizDesarrollo')] [string]$DevRoot,
    [Alias('EjecutablePython')] [string]$PythonExe,
    [Alias('RutaEntornoVirtual')] [string]$VenvPath,
    [switch]$Gpu,
    [Alias('IndiceCuda')] [string]$CudaIndex = 'https://download.pytorch.org/whl/cu121',
    [Alias('Repositorio')] [string]$Repo = 'https://github.com/comfyanonymous/ComfyUI.git',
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
if ($Help) { Write-Host (Get-AkWord -Key 'optional.install_comfyui.help'); return }

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'installer-common.ps1')

$repoRoot = Split-Path -Parent $PSScriptRoot
$resolvedDevRoot = Resolve-AkDevRoot -DevRoot $DevRoot -RepoRoot $repoRoot -NoInput:$NoInput
$steps = @(
    [pscustomobject]@{ Id='preflight'; Name='Resolve DEVROOT, Python, Git, and target paths'; DisplayKey = 'optional.install_comfyui.extra_002' },
    [pscustomobject]@{ Id='clone'; Name='Clone or validate ComfyUI repository'; DisplayKey = 'optional.install_comfyui.extra_003' },
    [pscustomobject]@{ Id='venv'; Name='Create ComfyUI virtual environment'; DisplayKey = 'optional.install_comfyui.extra_004' },
    [pscustomobject]@{ Id='torch'; Name='Install CPU or CUDA torch packages'; DisplayKey = 'optional.install_comfyui.extra_005' },
    [pscustomobject]@{ Id='deps'; Name='Install ComfyUI requirements'; DisplayKey = 'optional.install_comfyui.extra_006' },
    [pscustomobject]@{ Id='summary'; Name='Print start and verification commands'; DisplayKey = 'optional.install_comfyui.extra_007' }
)
Initialize-AkInstaller -Name 'Agent Kaizen ComfyUI installer' -NameKey 'optional.install_comfyui.extra_008' -RepoRoot $repoRoot -DevRoot $resolvedDevRoot -Steps $steps -PlanOnly:($PlanOnly -or $ListSteps) -NoProgressHeader:$NoProgressHeader -NoNetwork:$NoNetwork -NoExternalActions:$NoExternalActions -NoUserEnvWrites:$NoUserEnvWrites -AssumeYes:$AssumeYes -NoInput:$NoInput -SelfTest:$SelfTest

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
$script:AkGit = ''
$script:AkTarget = Join-Path $resolvedDevRoot 'ComfyUI'
$script:AkVenv = if ([string]::IsNullOrWhiteSpace($VenvPath)) { Join-Path $script:AkTarget '.venv' } else { $VenvPath }
$script:AkVenvPython = Join-Path $script:AkVenv 'Scripts\python.exe'

Invoke-AkStep -Id 'preflight' -Name 'Resolve DEVROOT, Python, Git, and target paths' -ScriptBlock {
    $script:AkPython = Resolve-AkPythonExe -PythonExe $PythonExe -DevRoot $resolvedDevRoot
    $git = Get-Command git -ErrorAction SilentlyContinue
    if (-not $git) { throw (New-AkLanguageError -Key 'optional.install_comfyui.message_001') }
    $script:AkGit = $git.Source
    if (-not $Gpu -and (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) {
        Write-Host (Get-AkWord -Key 'optional.install_comfyui.message_002') -ForegroundColor Yellow
    } elseif ($Gpu -and -not (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) {
        Write-Host (Get-AkWord -Key 'optional.install_comfyui.message_003') -ForegroundColor Yellow
    }
    Write-Host ("DEVROOT: {0}" -f $resolvedDevRoot) -ForegroundColor Cyan
    Write-Host ((Get-AkWord -Key 'optional.install_comfyui.message_005') -f $script:AkTarget) -ForegroundColor Cyan
    Write-Host ("Python: {0}" -f $script:AkPython) -ForegroundColor Cyan
}

Invoke-AkStep -Id 'clone' -Name 'Clone or validate ComfyUI repository' -ScriptBlock {
    if (Test-Path -LiteralPath (Join-Path $script:AkTarget 'main.py')) {
        Write-Host ((Get-AkWord -Key 'optional.install_comfyui.message_007') -f $script:AkTarget) -ForegroundColor Green
    } else {
        Assert-AkNetworkAllowed $Repo
        Invoke-AkNative -Exe $script:AkGit -Arguments @('clone','--depth','1',$Repo,$script:AkTarget) -ActivityNote (Get-AkWord -Key 'optional.install_comfyui.extra_011') | Out-Null
    }
}

Invoke-AkStep -Id 'venv' -Name 'Create ComfyUI virtual environment' -ScriptBlock {
    if (Test-Path -LiteralPath $script:AkVenvPython) {
        Write-Host ((Get-AkWord -Key 'optional.install_comfyui.message_008') -f $script:AkVenv) -ForegroundColor Green
    } else {
        Invoke-AkNative -Exe $script:AkPython -Arguments @('-m','venv',$script:AkVenv) -ActivityNote (Get-AkWord -Key 'optional.install_comfyui.extra_013') | Out-Null
        Assert-AkNetworkAllowed (New-AkLanguageText -Key 'optional.install_comfyui.extra_014')
        Invoke-AkNative -Exe $script:AkVenvPython -Arguments @('-m','pip','install','--upgrade','pip') -ActivityNote (Get-AkWord -Key 'optional.install_comfyui.extra_015') | Out-Null
    }
}

Invoke-AkStep -Id 'torch' -Name 'Install CPU or CUDA torch packages' -ScriptBlock {
    Assert-AkNetworkAllowed (New-AkLanguageText -Key 'optional.install_comfyui.extra_017')
    if ($Gpu) {
        Invoke-AkNative -Exe $script:AkVenvPython -Arguments @('-m','pip','install','torch','torchvision','torchaudio','--index-url',$CudaIndex) -ActivityNote ((Get-AkWord -Key 'optional.install_comfyui.extra_019') -f $CudaIndex) | Out-Null
    } else {
        Invoke-AkNative -Exe $script:AkVenvPython -Arguments @('-m','pip','install','torch','torchvision','torchaudio') -ActivityNote (Get-AkWord -Key 'optional.install_comfyui.extra_020') | Out-Null
    }
}

Invoke-AkStep -Id 'deps' -Name 'Install ComfyUI requirements' -ScriptBlock {
    $req = Join-Path $script:AkTarget 'requirements.txt'
    if (-not (Test-Path -LiteralPath $req)) { throw (New-AkLanguageError -Key 'optional.install_comfyui.message_009' -Values @("$req")) }
    Assert-AkNetworkAllowed (New-AkLanguageText -Key 'optional.install_comfyui.extra_022')
    Invoke-AkNative -Exe $script:AkVenvPython -Arguments @('-m','pip','install','-r',$req) -ActivityNote (Get-AkWord -Key 'optional.install_comfyui.extra_023') | Out-Null
}

Invoke-AkStep -Id 'summary' -Name 'Print start and verification commands' -ScriptBlock {
    Write-Host ''
    Write-Host (Get-AkWord -Key 'optional.install_comfyui.message_010') -ForegroundColor Green
    Write-Host ((Get-AkWord -Key 'optional.install_comfyui.message_011') -f (Join-Path $script:AkTarget 'models\checkpoints'))
    Write-Host ((Get-AkWord -Key 'optional.install_comfyui.message_012') -f $script:AkVenvPython, (Join-Path $script:AkTarget 'main.py'))
    Write-Host (Get-AkWord -Key 'optional.install_comfyui.message_013')
    Write-Host (Get-AkWord -Key 'optional.install_comfyui.message_014')
}
