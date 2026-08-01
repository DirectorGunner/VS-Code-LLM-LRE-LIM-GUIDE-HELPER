@echo off
REM ============================================================================
REM  Install-Agent-Kaizen.cmd -- Windows setup bundle launcher
REM ----------------------------------------------------------------------------
REM  Keep this launcher beside install-agent-kaizen.ps1 and its parts directory.
REM  Interactive installs open a dedicated elevated PowerShell console via UAC.
REM  Automation flags run inline so CI and self-test stay headless.
REM
REM  Usage:
REM    Install-Agent-Kaizen.cmd [DEVROOT] [-Ref <git-tag>] [-NoPrompt] [-NoPause]
REM    Install-Agent-Kaizen.cmd X:\dev -PlanOnly -NoNetwork -NoExternalActions
REM    Install-Agent-Kaizen.cmd X:\dev -WithClaudeRuntime
REM ============================================================================
setlocal EnableExtensions DisableDelayedExpansion
title Agent Kaizen Setup Launcher

set "AK_EXIT=0"
set "AK_INLINE=0"
set "AK_PASSTHRU=%*"
set "AK_PAYLOAD=%~dp0install-agent-kaizen.ps1"

where powershell.exe >nul 2>nul
if errorlevel 1 (
  echo Windows PowerShell 5.1+ is required but was not found on PATH.
  exit /b 1
)
if not exist "%AK_PAYLOAD%" (
  echo Agent Kaizen setup bundle is incomplete:
  echo   Missing "%AK_PAYLOAD%"
  endlocal & exit /b 9
)

REM Non-interactive modes run in this console without elevation.
powershell.exe -NoProfile -NonInteractive -Command "if($env:AK_PASSTHRU -match '(?i)(?:^|\s|\x22)-(?:SelfTest|ListSteps|PlanOnly|NoPrompt|NoNetwork|NoExternalActions)(?=$|\s|=|\x22)'){exit 0};exit 1"
if not errorlevel 1 set "AK_INLINE=1"

if "%AK_INLINE%"=="1" goto :RunInline
goto :RunElevated

:RunInline
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%AK_PAYLOAD%" %*
set "AK_EXIT=%ERRORLEVEL%"
endlocal & exit /b %AK_EXIT%

:RunElevated
REM The typed PowerShell entry point performs the one marked UAC relaunch.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%AK_PAYLOAD%" %*
set "AK_EXIT=%ERRORLEVEL%"
if not "%AK_EXIT%"=="0" (
  echo.
  echo Agent Kaizen setup exited with errors. Review the elevated window and
  echo the support logs under DEVROOT\agent-kaizen-setup\logs, then rerun.
  endlocal & exit /b %AK_EXIT%
)
endlocal & exit /b 0
