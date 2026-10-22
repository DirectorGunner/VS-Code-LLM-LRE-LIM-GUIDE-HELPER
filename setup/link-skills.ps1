#Requires -Version 5.1
<#
.SYNOPSIS
  Populate the sibling SKILLS store and link its skills into this repo (Windows).

.DESCRIPTION
  Optionally clones or updates a skills store, then creates per-skill directory
  junctions into both .agents\skills and .claude\skills. Re-running repairs
  dangling junctions but is add-only: removed store skills are not pruned. A
  populated non-git store is never overwritten by a clone.

.PARAMETER StoreUrl
  Optional Git URL used to clone or update the shared skills store.
.PARAMETER DevRoot
  DEVROOT override; defaults through the shared installer resolution contract.
.PARAMETER RepoRoot
  Project receiving .agents and .claude skill junctions.
.PARAMETER PlanOnly
  Print the resolved plan without external actions or writes.
.PARAMETER ListSteps
  Print the static plan and exit.
.PARAMETER EmitPlanJson
  Optional path for the deterministic plan snapshot.
.PARAMETER SelfTest
  Exercise step shape without external actions.
.PARAMETER NoProgressHeader
  Suppress shared progress/dashboard output.
.PARAMETER NoNetwork
  Deny store clone/pull network activity.
.PARAMETER NoExternalActions
  Deny native commands and junction creation through shared safety gates.
.PARAMETER NoUserEnvWrites
  Shared selector; this linker performs no user-environment persistence.
.PARAMETER AssumeYes
  Shared noninteractive selector; this linker has no confirmation prompt.
.PARAMETER NoInput
  Disable interactive input through the shared installer contract.
.PARAMETER NoPause
  Skip the closing prompt.
#>
[CmdletBinding()]
param(
    [Alias('UrlBiblioteca')] [string]$StoreUrl,
    [Alias('RaizDesarrollo')] [string]$DevRoot,
    [Alias('RaizRepositorio')] [string]$RepoRoot,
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
    [Alias('SinPausa')] [switch]$NoPause,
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
if ($Help) { Write-Host (Get-AkWord -Key 'optional.link_skills.help'); return }

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'installer-common.ps1')

$missingSkillsMessage = 'No skills found at {0}. Pass -StoreUrl <git-url> or populate the store first.'

function Wait-AkClose {
    if (-not $NoPause) { Read-Host (Get-AkWord -Key 'optional.link_skills.message_001') | Out-Null }
}

if (-not $RepoRoot) { $RepoRoot = Split-Path $PSScriptRoot -Parent }
$RepoRoot = Resolve-AkFullPath $RepoRoot
$resolvedDevRoot = Resolve-AkDevRoot -DevRoot $DevRoot -RepoRoot $RepoRoot -NoInput:$NoInput
$store = Join-Path $resolvedDevRoot 'SKILLS'
$steps = @(
    [pscustomobject]@{ Id='preflight'; Name='Resolve store paths and validate inputs'; DisplayKey = 'optional.link_skills.extra_003' },
    [pscustomobject]@{ Id='store'; Name='Clone or update optional skills store'; DisplayKey = 'optional.link_skills.extra_004' },
    [pscustomobject]@{ Id='links'; Name='Create .agents and .claude skill junctions'; DisplayKey = 'optional.link_skills.extra_005' }
)
Initialize-AkInstaller -Name 'Agent Kaizen skill linker' -NameKey 'optional.link_skills.extra_006' -RepoRoot $RepoRoot -DevRoot $resolvedDevRoot -Steps $steps -PlanOnly:($PlanOnly -or $ListSteps) -NoProgressHeader:$NoProgressHeader -NoNetwork:$NoNetwork -NoExternalActions:$NoExternalActions -NoUserEnvWrites:$NoUserEnvWrites -AssumeYes:$AssumeYes -NoInput:$NoInput -SelfTest:$SelfTest

if ($ListSteps -or $PlanOnly) {
    Show-AkPlan
    if (-not [string]::IsNullOrWhiteSpace($EmitPlanJson)) { Write-AkPlanJson -Path $EmitPlanJson }
    if (-not $ListSteps) { Wait-AkClose }
    exit 0
}
if ($SelfTest) { Show-AkPlan }

try {
    Invoke-AkStep -Id 'preflight' -Name 'Resolve store paths and validate inputs' -ScriptBlock {
        # Echo resolved roots and fail when neither a URL nor an existing store can supply skills.
        Write-Host ((Get-AkWord -Key 'optional.link_skills.message_002') -f $resolvedDevRoot)
        Write-Host ((Get-AkWord -Key 'optional.link_skills.message_003') -f $RepoRoot)
        Write-Host ((Get-AkWord -Key 'optional.link_skills.message_004') -f $store)
        if ([string]::IsNullOrWhiteSpace($StoreUrl) -and -not (Test-Path -LiteralPath $store)) {
            throw (New-AkLanguageError -Key 'optional.link_skills.extra_002' -Values @($store))
        }
    }

    Invoke-AkStep -Id 'store' -Name 'Clone or update optional skills store' -ScriptBlock {
        # Pull a git store, clone into an empty location, or refuse populated non-git content.
        if ([string]::IsNullOrWhiteSpace($StoreUrl)) {
            Write-Host (Get-AkWord -Key 'optional.link_skills.message_005') -ForegroundColor DarkGray
            return
        }
        Assert-AkNetworkAllowed $StoreUrl
        $git = Get-Command git -ErrorAction SilentlyContinue
        if (-not $git) { throw (New-AkLanguageError -Key 'optional.link_skills.message_006') }
        if (Test-Path -LiteralPath (Join-Path $store '.git')) {
            Invoke-AkNative -Exe $git.Source -Arguments @('-C',$store,'pull','--ff-only') -ActivityNote (Get-AkWord -Key 'optional.link_skills.extra_010')
        } else {
            $hasContent = $false
            if (Test-Path -LiteralPath $store) {
                $real = Get-ChildItem -LiteralPath $store -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -ne '.gitkeep' } | Select-Object -First 1
                if ($null -ne $real) { $hasContent = $true }
            }
            if ($hasContent) { throw (New-AkLanguageError -Key 'optional.link_skills.message_007' -Values @("$store")) }
            New-AkDirectory $store
            Invoke-AkNative -Exe $git.Source -Arguments @('clone',$StoreUrl,$store) -ActivityNote (Get-AkWord -Key 'optional.link_skills.extra_011')
        }
    }

    Invoke-AkStep -Id 'links' -Name 'Create .agents and .claude skill junctions' -ScriptBlock {
        Assert-AkExternalAllowed (New-AkLanguageText -Key 'optional.link_skills.extra_013')
        if (-not (Test-Path -LiteralPath $store)) {
            throw (New-AkLanguageError -Key 'optional.link_skills.extra_002' -Values @($store))
        }
        $mirrors = @((Join-Path (Join-Path $RepoRoot '.agents') 'skills'), (Join-Path (Join-Path $RepoRoot '.claude') 'skills'))
        foreach ($m in $mirrors) { New-AkDirectory $m }
        $eligible = 0
        $created = 0
        $failed = 0
        foreach ($skill in (Get-ChildItem -LiteralPath $store -Directory -ErrorAction Stop)) {
            if (-not (Test-Path -LiteralPath (Join-Path $skill.FullName 'SKILL.md'))) { continue }
            $eligible += 1
            foreach ($m in $mirrors) {
                $link = Join-Path $m $skill.Name
                try {
                    if (Test-Path -LiteralPath $link) { continue }
                    $stale = Get-ChildItem -LiteralPath $m -Force -ErrorAction Stop | Where-Object { $_.Name -ceq $skill.Name } | Select-Object -First 1
                    if ($null -ne $stale) {
                        if (-not ($stale.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) { continue }
                        Remove-Item -LiteralPath $stale.FullName -Force -ErrorAction Stop
                    }
                    New-Item -ItemType Junction -Path $link -Target $skill.FullName -ErrorAction Stop | Out-Null
                    $created += 1
                    Write-Host ((Get-AkWord -Key 'optional.link_skills.message_008') -f $link, $skill.FullName)
                } catch {
                    $failed += 1
                    Write-Warning ((Get-AkWord -Key 'optional.link_skills.message_009') -f $link, (Get-AkErrorText $_.Exception))
                }
            }
        }
        Write-Host ((Get-AkWord -Key 'optional.link_skills.message_010') -f $eligible, $created, $failed) -ForegroundColor Green
    }
} catch {
    Write-Host ''
    Write-Host ((Get-AkWord -Key 'optional.link_skills.message_011') -f (Get-AkErrorText $_.Exception)) -ForegroundColor Red
    Wait-AkClose
    exit 1
}

Wait-AkClose
exit 0
