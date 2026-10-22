#Requires -Version 5.1
<#
.SYNOPSIS
Light setup for the Ollama model backend.
.DESCRIPTION
Pulls the selected models and prints the process-scoped environment needed by Agent Kaizen. If an Ollama server is already running, that server keeps the model-store path it inherited at startup; restart it with OLLAMA_MODELS set before relying on DEVROOT relocation.
.PARAMETER DevRoot
DEVROOT containing the external Ollama model store.
.PARAMETER EmbedModel
Embedding model identifier passed to ollama pull.
.PARAMETER ChatModel
Chat model identifier passed to ollama pull.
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
Block model pulls.
.PARAMETER NoExternalActions
Block directory creation and native commands.
.PARAMETER NoUserEnvWrites
Shared installer selector; this script sets process environment only and never persists user variables.
.PARAMETER AssumeYes
Shared non-interactive installer selector; this script has no prompt.
.PARAMETER NoInput
Prevent interactive DEVROOT selection.
.EXAMPLE
setup\install-ollama.ps1 -PlanOnly -NoNetwork -NoExternalActions -NoUserEnvWrites -NoInput
#>
[CmdletBinding()]
param(
    [Alias('RaizDesarrollo')] [string]$DevRoot,
    [Alias('ModeloEmbeddings')] [string]$EmbedModel = 'hf.co/mradermacher/KaLM-embedding-multilingual-mini-instruct-v2.5-GGUF:Q8_0',
    [Alias('ModeloChat')] [string]$ChatModel = 'hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M',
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
if ($Help) { Write-Host (Get-AkWord -Key 'optional.install_ollama.help'); return }

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'installer-common.ps1')

$repoRoot = Split-Path -Parent $PSScriptRoot
$resolvedDevRoot = Resolve-AkDevRoot -DevRoot $DevRoot -RepoRoot $repoRoot -NoInput:$NoInput
$steps = @(
    [pscustomobject]@{ Id='preflight'; Name='Resolve DEVROOT, model store, and ollama command'; DisplayKey = 'optional.install_ollama.extra_003' },
    [pscustomobject]@{ Id='embed'; Name='Pull embedding model'; DisplayKey = 'optional.install_ollama.extra_004' },
    [pscustomobject]@{ Id='chat'; Name='Pull chat model'; DisplayKey = 'optional.install_ollama.extra_005' },
    [pscustomobject]@{ Id='summary'; Name='Print backend environment and verification command'; DisplayKey = 'optional.install_ollama.extra_006' }
)
Initialize-AkInstaller -Name 'Agent Kaizen Ollama backend installer' -NameKey 'optional.install_ollama.extra_007' -RepoRoot $repoRoot -DevRoot $resolvedDevRoot -Steps $steps -PlanOnly:($PlanOnly -or $ListSteps) -NoProgressHeader:$NoProgressHeader -NoNetwork:$NoNetwork -NoExternalActions:$NoExternalActions -NoUserEnvWrites:$NoUserEnvWrites -AssumeYes:$AssumeYes -NoInput:$NoInput -SelfTest:$SelfTest

if ($ListSteps -or $PlanOnly) {
    Show-AkPlan
    if (-not [string]::IsNullOrWhiteSpace($EmitPlanJson)) { Write-AkPlanJson -Path $EmitPlanJson }
    exit 0
}
if ($SelfTest) {
    Show-AkPlan
    if (-not [string]::IsNullOrWhiteSpace($EmitPlanJson)) { Write-AkPlanJson -Path $EmitPlanJson }
}

$script:AkOllama = ''
$script:AkModels = Join-Path $resolvedDevRoot 'Ollama\models'
$script:AkServerWasRunning = $false

Invoke-AkStep -Id 'preflight' -Name 'Resolve DEVROOT, model store, and ollama command' -ScriptBlock {
    if (-not (Test-Path -LiteralPath $script:AkModels)) { Assert-AkExternalAllowed (New-AkLanguageText -Key 'optional.install_ollama.extra_009' -Values @($script:AkModels)) }
    New-AkDirectory $script:AkModels
    $env:OLLAMA_MODELS = $script:AkModels
    $cmd = Get-Command ollama -ErrorAction SilentlyContinue
    if (-not $cmd) { throw (New-AkLanguageError -Key 'optional.install_ollama.message_001') }
    $script:AkOllama = $cmd.Source
    $script:AkServerWasRunning = $null -ne (Get-Process -Name 'ollama' -ErrorAction SilentlyContinue | Select-Object -First 1)
    if ($script:AkServerWasRunning) { Write-Host (Get-AkWord -Key 'optional.install_ollama.message_002') -ForegroundColor Yellow }
    Write-Host ((Get-AkWord -Key 'optional.install_ollama.message_003') -f $script:AkModels) -ForegroundColor Cyan
    Write-Host ("Ollama: {0}" -f $script:AkOllama) -ForegroundColor Cyan
}

Invoke-AkStep -Id 'embed' -Name 'Pull embedding model' -ScriptBlock {
    Assert-AkNetworkAllowed $EmbedModel
    Invoke-AkNative -Exe $script:AkOllama -Arguments @('pull',$EmbedModel) -ActivityNote ((Get-AkWord -Key 'optional.install_ollama.extra_011') -f $EmbedModel) | Out-Null
}

Invoke-AkStep -Id 'chat' -Name 'Pull chat model' -ScriptBlock {
    Assert-AkNetworkAllowed $ChatModel
    Invoke-AkNative -Exe $script:AkOllama -Arguments @('pull',$ChatModel) -ActivityNote ((Get-AkWord -Key 'optional.install_ollama.extra_013') -f $ChatModel) | Out-Null
}

Invoke-AkStep -Id 'summary' -Name 'Print backend environment and verification command' -ScriptBlock {
    Write-Host ''
    Write-Host (Get-AkWord -Key 'optional.install_ollama.message_005') -ForegroundColor Green
    Write-Host ("  `$env:OLLAMA_MODELS      = '{0}'" -f $script:AkModels)
    Write-Host ("  `$env:KAIZEN_EMBED_MODEL = '{0}'" -f $EmbedModel)
    Write-Host ("  `$env:KAIZEN_LLM_MODEL   = '{0}'" -f $ChatModel)
    Write-Host (Get-AkWord -Key 'optional.install_ollama.message_009')
    Write-Host (Get-AkWord -Key 'optional.install_ollama.message_010')
    Write-Host (Get-AkWord -Key 'optional.install_ollama.message_011')
}
