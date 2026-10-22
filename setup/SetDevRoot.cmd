@echo off
setlocal EnableExtensions DisableDelayedExpansion
REM ============================================================================
REM  SetDevRoot.cmd: Set the DEVROOT user environment variable
REM ----------------------------------------------------------------------------
REM  PURPOSE
REM    DEVROOT names the parent folder that holds this repo (and, in a full
REM    setup, the sibling SKILLS store, the agent-kaizen repo, and the shared
REM    Python venv). Tools, docs, and the VS Code workspace read DEVROOT instead
REM    of hardcoding a drive path, so the tree works wherever you put it. Docs
REM    refer to the value as  %DEVROOT%  (cmd) /  $env:DEVROOT  (PowerShell) /
REM    $DEVROOT  (POSIX).
REM
REM  USAGE
REM    SetDevRoot.cmd [path] [/nopause] [/planonly] [/liststeps] [/no-user-env-writes] [/assumeyes]
REM    SetDevRoot.cmd /?            (show help and exit)
REM      (no path)  interactively choose DEVROOT from:
REM                   1) D:\dev  2) C:\dev  3) Custom path
REM      path       uses that folder instead and skips the confirm prompt, e.g.
REM                 SetDevRoot.cmd X:\your\devroot
REM      /nopause   runs non-interactively: no prompts, no final pause. For
REM                 automation/CI. Requires a path unless DEVROOT is already set.
REM                 Alias: -q
REM      /planonly  show what would be set, but do not write HKCU\Environment.
REM      /liststeps show the DEVROOT setup plan and exit without writes.
REM      /no-user-env-writes
REM                 update only this cmd session; skip persistent user env writes.
REM      /assumeyes accept D:\dev when D: exists, or explicit paths, without
REM                 prompting. It never silently chooses C:\dev.
REM      help       show usage and exit. Aliases: /?  /help  -h  --help
REM
REM  BEHAVIOR
REM    - Auto-detects devroot from this script's location for diagnostics.
REM    - DEVROOT unset      -> interactively choose D:\dev, C:\dev, or custom.
REM    - DEVROOT == target  -> reports and makes no change.
REM    - DEVROOT != target  -> asks before overwriting (interactive only).
REM    - Persists via setx (user scope), then RE-READS the registry to verify
REM      the stored value. Also exports DEVROOT to the calling session.
REM    - Prints a non-fatal check of expected siblings under the chosen devroot.
REM
REM  EXIT CODES
REM    0  DEVROOT set, or already correct.
REM    1  error (invalid DEVROOT, missing drive/root, or setx / verification failed).
REM    2  user declined (kept the existing value / cancelled).
REM
REM  SAFETY
REM    Writes ONLY the DEVROOT user variable (HKCU\Environment). It never reads
REM    or rewrites PATH, so it cannot truncate or corrupt PATH. Needs no admin
REM    rights and changes nothing else. Never destructive without confirmation.
REM ============================================================================

title Set DEVROOT
set "FINAL_RC="
set "FINAL_DEVROOT="
REM  Snapshot this script's own folder BEFORE arg parsing. A plain shift moves
REM  %0, so %~dp0 read after the parse loop would be wrong; capture it now.
set "SCRIPT_DIR=%~dp0"
set "AK_LANGUAGE_LOADER=%~dp0installer-language.cmd"
set "AK_LANGUAGE_REQUEST="
set "SHOWHELP="

REM --- Parse arguments: optional [path], flags, and help ----------------------
set "ARGPATH="
set "NOPAUSE="
set "PLANONLY="
set "LISTSTEPS="
set "NOUSERENV="
set "ASSUMEYES="
:parse_args
if "%~1"=="" goto args_done
if /i "%~1"=="/?" ( set "SHOWHELP=1" & shift /1 & goto parse_args )
if /i "%~1"=="/help" ( set "SHOWHELP=1" & shift /1 & goto parse_args )
if /i "%~1"=="-h" ( set "SHOWHELP=1" & shift /1 & goto parse_args )
if /i "%~1"=="--help" ( set "SHOWHELP=1" & shift /1 & goto parse_args )
if /i "%~1"=="help" ( set "SHOWHELP=1" & shift /1 & goto parse_args )
if /i "%~1"=="/nopause" ( set "NOPAUSE=1" & shift /1 & goto parse_args )
if /i "%~1"=="-q"       ( set "NOPAUSE=1" & shift /1 & goto parse_args )
if /i "%~1"=="/planonly"  ( set "PLANONLY=1" & shift /1 & goto parse_args )
if /i "%~1"=="-planonly"  ( set "PLANONLY=1" & shift /1 & goto parse_args )
if /i "%~1"=="/liststeps" ( set "LISTSTEPS=1" & shift /1 & goto parse_args )
if /i "%~1"=="-liststeps" ( set "LISTSTEPS=1" & shift /1 & goto parse_args )
if /i "%~1"=="/no-user-env-writes" ( set "NOUSERENV=1" & shift /1 & goto parse_args )
if /i "%~1"=="-no-user-env-writes" ( set "NOUSERENV=1" & shift /1 & goto parse_args )
if /i "%~1"=="/assumeyes" ( set "ASSUMEYES=1" & shift /1 & goto parse_args )
if /i "%~1"=="-assumeyes" ( set "ASSUMEYES=1" & shift /1 & goto parse_args )
if /i "%~1"=="/ayuda" ( set "SHOWHELP=1" & shift /1 & goto parse_args )
if /i "%~1"=="/sinpausa" ( set "NOPAUSE=1" & shift /1 & goto parse_args )
if /i "%~1"=="/soloplan" ( set "PLANONLY=1" & shift /1 & goto parse_args )
if /i "%~1"=="/listarpasos" ( set "LISTSTEPS=1" & shift /1 & goto parse_args )
if /i "%~1"=="/sin-escrituras-entorno-usuario" ( set "NOUSERENV=1" & shift /1 & goto parse_args )
if /i "%~1"=="/asumirsi" ( set "ASSUMEYES=1" & shift /1 & goto parse_args )
if /i "%~1"=="/language-pack" goto language_value
if /i "%~1"=="/idioma" goto language_value
if not defined ARGPATH  ( for %%I in ("%~1") do set "ARGPATH=%%~fI" )
shift /1
goto parse_args
goto args_done
:language_value
if "%~2"=="" goto language_incomplete
set "AK_LANGUAGE_REQUEST=%~2"
shift /1
shift /1
goto parse_args
:language_incomplete
echo AK_LANGUAGE_NAME: use -LanguagePack english or -LanguagePack spanish; SetDevRoot uses /language-pack.
echo AK_LANGUAGE_NAME: use -Idioma english o -Idioma spanish; SetDevRoot usa /idioma.
endlocal & exit /b 78
:args_done
if not exist "%AK_LANGUAGE_LOADER%" goto language_missing
call "%AK_LANGUAGE_LOADER%" init
if errorlevel 1 ( endlocal & exit /b 78 )
if defined SHOWHELP goto usage
goto language_loaded
:language_missing
echo AK_LANGUAGE_BUNDLE: keep the complete setup folder and its languages folder together.
echo AK_LANGUAGE_BUNDLE: conserve juntas la carpeta setup completa y su carpeta languages.
endlocal & exit /b 78
:language_loaded

echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.devroot_heading

REM --- Auto-detect devroot = the grandparent of this setup folder -------------
REM  %~dp0 is  <devroot>\<repo>\setup\ ; its grandparent "..\.." (fully
REM  qualified by %%~fI) is <devroot>. Using %%~fI avoids a manual trailing-
REM  backslash strip, which would corrupt a drive-root devroot ("D:\" -> "D:").
for %%I in ("%SCRIPT_DIR%..\..") do set "DETECTED=%%~fI"
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.detecting
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.setup_folder SCRIPT_DIR
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.detected DETECTED

REM --- Read the currently persisted user-scope value, if any ------------------
REM  Read HKCU\Environment directly (the persisted value), not the merged
REM  process value. tokens=2,* -> %%A=type (REG_SZ), %%B=the value.
set "CURRENT="
for /f "tokens=2,*" %%A in ('reg query "HKCU\Environment" /v DEVROOT 2^>nul ^| find /i "DEVROOT"') do set "CURRENT=%%B"
if defined CURRENT (
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.current CURRENT
  for %%I in ("%CURRENT%") do set "CURRENT_N=%%~fI"
) else (
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.unset
)

if defined LISTSTEPS goto liststeps

REM --- Choose the target folder ------------------------------------------------
if defined ARGPATH (
  set "TARGET=%ARGPATH%"
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.argument_path ARGPATH
  goto have_target
)
if defined NOPAUSE (
  if defined CURRENT (
    set "TARGET=%CURRENT%"
    goto have_target
  )
  echo.
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.required
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.path_example
  set "FINAL_RC=1"
  set "FINAL_DEVROOT=%CURRENT%"
  goto end
)
if defined ASSUMEYES (
  if exist "D:\" (
    set "TARGET=D:\dev"
    goto have_target
  )
  if defined CURRENT (
    set "TARGET=%CURRENT%"
    goto have_target
  )
  echo.
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.no_d
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.explicit_path
  set "FINAL_RC=1"
  set "FINAL_DEVROOT=%CURRENT%"
  goto end
)

call :choose_target_menu
if errorlevel 1 goto user_declined

:have_target
call :validate_target
if errorlevel 1 goto end

REM --- Already correct? -------------------------------------------------------
if not defined CURRENT goto check_conflict
if /i "%CURRENT_N%"=="%TARGET%" (
  echo.
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.unchanged CURRENT
  set "FINAL_RC=0"
  set "FINAL_DEVROOT=%CURRENT%"
  goto siblings
)

:check_conflict
REM --- A different existing value: confirm before overwriting (interactive) ---
if not defined CURRENT goto do_set
if defined NOPAUSE     goto do_set
if defined PLANONLY    goto do_set
if defined ASSUMEYES   goto do_set
echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.previous CURRENT
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.proposed TARGET
set "ANS="
call "%AK_LANGUAGE_LOADER%" prompt bootstrap.cmd.overwrite
set /p "ANS="
set "ANS=%ANS:"=%"
call "%AK_LANGUAGE_LOADER%" yes ANS
if errorlevel 1 goto user_declined

:do_set
REM --- Persist via setx (user scope; never touches PATH) ----------------------
echo.
if defined PLANONLY (
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.preview TARGET
  set "FINAL_RC=0"
  set "FINAL_DEVROOT=%TARGET%"
  goto siblings
)
if defined NOUSERENV (
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.session_only TARGET
  set "FINAL_RC=0"
  set "FINAL_DEVROOT=%TARGET%"
  goto siblings
)
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.setting TARGET
setx DEVROOT "%TARGET%" >nul
if errorlevel 1 (
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.setx_failed
  set "FINAL_RC=1"
  set "FINAL_DEVROOT=%CURRENT%"
  goto end
)

REM --- Verify by re-reading the persisted value -------------------------------
set "VERIFY="
for /f "tokens=2,*" %%A in ('reg query "HKCU\Environment" /v DEVROOT 2^>nul ^| find /i "DEVROOT"') do set "VERIFY=%%B"
if /i not "%VERIFY%"=="%TARGET%" (
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.verification_failed VERIFY
  set "FINAL_RC=1"
  set "FINAL_DEVROOT=%VERIFY%"
  goto end
)
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.verified VERIFY
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.new_terminals
echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.current_shell
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.cmd_example TARGET
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.ps_example TARGET
set "FINAL_RC=0"
set "FINAL_DEVROOT=%TARGET%"

:siblings
REM --- Non-fatal diagnostic: which expected siblings exist under the devroot? -
echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.siblings FINAL_DEVROOT
set "ANYSIB="
for %%S in ("SKILLS" "agent-kaizen" "Python\venvs\kaizen") do (
  set "AK_SIBLING=%%~S"
  if exist "%FINAL_DEVROOT%\%%~S\" ( call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.found AK_SIBLING & set "ANYSIB=1" ) else ( call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.missing_sibling AK_SIBLING )
)
if not defined ANYSIB call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.no_siblings
goto end

:choose_target_menu
REM Sets a validated TARGET from D:\dev, C:\dev, or a custom path; Cancel returns 1.
echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.choose
if exist "D:\" (
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.d_recommended
) else (
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.d_missing
)
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.c
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.custom
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.cancel
call "%AK_LANGUAGE_LOADER%" prompt bootstrap.cmd.menu_prompt
choice /C 123C /N
if errorlevel 4 exit /b 1
if errorlevel 3 goto choose_custom_target
if errorlevel 2 (
  set "TARGET=C:\dev"
  goto confirm_target_choice
)
if not exist "D:\" (
  echo.
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.d_unavailable
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.another_location
  goto choose_target_menu
)
set "TARGET=D:\dev"
goto confirm_target_choice

:choose_custom_target
echo.
set "TARGET="
call "%AK_LANGUAGE_LOADER%" prompt bootstrap.cmd.custom_prompt
set /p "TARGET="
set "TARGET=%TARGET:"=%"
if not defined TARGET (
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.custom_blank
  goto choose_target_menu
)

:confirm_target_choice
call :validate_target
if errorlevel 1 (
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.another_location
  goto choose_target_menu
)
echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.selected TARGET
call "%AK_LANGUAGE_LOADER%" prompt bootstrap.cmd.confirm_location
choice /C %AK_CHOICE_CONFIRM_KEYS% /N
if "%ERRORLEVEL%"=="3" exit /b 0
if errorlevel 2 goto choose_target_menu
exit /b 0

:validate_target
REM Fully qualify TARGET; require a non-root drive path outside Windows and Program Files.
if not defined TARGET (
  call :target_invalid bootstrap.cmd.blank
  exit /b 1
)
set "TARGET=%TARGET:"=%"
for %%I in ("%TARGET%") do set "TARGET=%%~fI"
for %%I in ("%TARGET%") do set "TARGET_DRIVE=%%~dI"
if not defined TARGET_DRIVE (
  call :target_invalid bootstrap.cmd.drive_required
  exit /b 1
)
if not exist "%TARGET_DRIVE%\" (
  call :target_invalid bootstrap.cmd.drive_missing TARGET_DRIVE
  exit /b 1
)
if /i "%TARGET%"=="%TARGET_DRIVE%\" (
  call :target_invalid bootstrap.cmd.folder_required
  exit /b 1
)
call :reject_if_under_env "WINDIR" "Windows"
if errorlevel 1 exit /b 1
call :reject_if_under_env "ProgramFiles" "Program Files"
if errorlevel 1 exit /b 1
call :reject_if_under_env "ProgramFiles(x86)" "Program Files"
if errorlevel 1 exit /b 1
exit /b 0

:target_invalid
echo.
call "%AK_LANGUAGE_LOADER%" prompt bootstrap.cmd.error_prefix
call "%AK_LANGUAGE_LOADER%" print %~1 %~2
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.nothing_changed
set "FINAL_RC=1"
set "FINAL_DEVROOT=%CURRENT%"
exit /b 1

:reject_if_under_env
REM Args: environment-variable name and display name. Reject TARGET inside that root.
setlocal
set "ENV_NAME=%~1"
set "DISPLAY_NAME=%~2"
call set "PROTECTED_ROOT=%%%ENV_NAME%%%"
if not defined PROTECTED_ROOT ( endlocal & exit /b 0 )
call :is_under "%TARGET%" "%PROTECTED_ROOT%"
if not errorlevel 1 (
  endlocal & set "AK_PROTECTED_LABEL=%DISPLAY_NAME%" & call :target_invalid bootstrap.cmd.protected AK_PROTECTED_LABEL
  exit /b 1
)
endlocal & exit /b 0

:is_under
REM Exit 0 when arg1 equals or descends from arg2 at a path-component boundary; else 1.
setlocal
set "AK_CHILD=%~f1"
set "AK_PARENT=%~f2"
if not defined AK_PARENT ( endlocal & exit /b 1 )
powershell.exe -NoProfile -NonInteractive -Command "$c=$env:AK_CHILD.TrimEnd('\');$p=$env:AK_PARENT.TrimEnd('\');if($c.Equals($p,[StringComparison]::OrdinalIgnoreCase) -or $c.StartsWith($p+'\',[StringComparison]::OrdinalIgnoreCase)){exit 0};exit 1"
set "AK_UNDER_RC=%ERRORLEVEL%"
endlocal & exit /b %AK_UNDER_RC%

:usage
echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_title
echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_usage
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_invocation
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_help
echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_no_path
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_menu
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_path
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_example
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_nopause
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_requires_path
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_plan
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_steps
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_session
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_yes
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_never_c
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_aliases
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_language
echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_effects
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.help_codes
call "%AK_LANGUAGE_LOADER%" restore
endlocal & exit /b 0

:liststeps
REM /liststeps is static and exits before target selection; /planonly selects and validates.
echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.steps
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.step_one
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.step_two
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.step_three
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.step_four
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.step_five
echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.plan_only
call "%AK_LANGUAGE_LOADER%" restore
endlocal & exit /b 0

:user_declined
echo.
call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.cancelled
set "FINAL_RC=2"
set "FINAL_DEVROOT=%CURRENT%"
goto end

:end
REM --- Single exit point: summarise, pause (unless /nopause), export, exit -----
if not defined FINAL_RC set "FINAL_RC=1"
echo.
if "%FINAL_RC%"=="0" (
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.done
) else (
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.issues FINAL_RC
)
if not defined NOPAUSE (
  echo.
  call "%AK_LANGUAGE_LOADER%" print bootstrap.cmd.pause
  pause >nul
)
REM  Export DEVROOT to the calling session too (survives endlocal). %FINAL_*%
REM  are expanded on this line BEFORE endlocal runs, so the values persist.
call "%AK_LANGUAGE_LOADER%" restore
if defined FINAL_DEVROOT ( endlocal & set "DEVROOT=%FINAL_DEVROOT%" & exit /b %FINAL_RC% )
endlocal & exit /b %FINAL_RC%
