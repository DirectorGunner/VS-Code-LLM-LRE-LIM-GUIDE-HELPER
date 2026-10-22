@echo off
REM UTF-8 language projections are data; callers pass keys and variable names.
if /i "%~1"=="init" goto initialize
if /i "%~1"=="restore" goto restore
if /i "%~1"=="yes" goto affirmative
if /i "%~1"=="print" goto render
if /i "%~1"=="prompt" goto render
exit /b 78

:initialize
REM The caller owns setlocal. Every exit from that caller restores this page.
set "AK_LANGUAGE_CODEPAGE="
for /f "tokens=2 delims=:" %%C in ('chcp') do for /f "tokens=*" %%D in ("%%C") do set "AK_LANGUAGE_CODEPAGE=%%D"
if not defined AK_LANGUAGE_CODEPAGE exit /b 78
chcp 65001 >nul
if errorlevel 1 goto invalid_loaded_bundle
set "AK_LANGUAGE_DIRECTORY=%~dp0languages"
setlocal EnableDelayedExpansion
set "AK_LANGUAGE_SELECTED=english"
if defined AK_LANGUAGE_PACK set "AK_LANGUAGE_SELECTED=!AK_LANGUAGE_PACK!"
if defined AK_LANGUAGE_REQUEST set "AK_LANGUAGE_SELECTED=!AK_LANGUAGE_REQUEST!"
set "AK_CHECK=!AK_LANGUAGE_SELECTED!"
if not defined AK_CHECK goto invalid_name
set "AK_CHAR=!AK_CHECK:~0,1!"
set "AK_VALID="
for %%C in (a b c d e f g h i j k l m n o p q r s t u v w x y z) do if "!AK_CHAR!"=="%%C" set "AK_VALID=1"
if not defined AK_VALID goto invalid_name
:validate_name_next
set "AK_CHECK=!AK_CHECK:~1!"
if not defined AK_CHECK goto valid_name
set "AK_CHAR=!AK_CHECK:~0,1!"
set "AK_VALID="
for %%C in (a b c d e f g h i j k l m n o p q r s t u v w x y z 0 1 2 3 4 5 6 7 8 9 _) do if "!AK_CHAR!"=="%%C" set "AK_VALID=1"
if not defined AK_VALID goto invalid_name
goto validate_name_next
:valid_name
for %%P in ("!AK_LANGUAGE_DIRECTORY!" "!AK_LANGUAGE_DIRECTORY!\!AK_LANGUAGE_SELECTED!") do (
  if not exist "%%~P" goto invalid_bundle
  set "AK_ATTRIBUTES=%%~aP"
  if not "!AK_ATTRIBUTES:l=!"=="!AK_ATTRIBUTES!" goto invalid_bundle
)
for %%T in (metadata choices help) do for %%P in ("!AK_LANGUAGE_DIRECTORY!\!AK_LANGUAGE_SELECTED!\!AK_LANGUAGE_SELECTED!_cmd_%%T.tsv") do (
  if not exist "%%~P" goto invalid_bundle
  set "AK_ATTRIBUTES=%%~aP"
  if not "!AK_ATTRIBUTES:l=!"=="!AK_ATTRIBUTES!" goto invalid_bundle
)
endlocal & set "AK_LANGUAGE_SELECTED=%AK_LANGUAGE_SELECTED%"
set "AK_LANGUAGE_BINDING_VERSION="
set "AK_BINDING_PENDING=|"
set "AK_BINDING_PENDING=%AK_BINDING_PENDING%AK_LANGUAGE_BINDING_VERSION|AK_MSG_bootstrap.cmd.another_location|AK_MSG_bootstrap.cmd.argument_path|AK_MSG_bootstrap.cmd.blank|AK_MSG_bootstrap.cmd.c|AK_MSG_bootstrap.cmd.cancel|AK_MSG_bootstrap.cmd.cancelled|AK_MSG_bootstrap.cmd.choose|AK_MSG_bootstrap.cmd.cmd_example|"
set "AK_BINDING_PENDING=%AK_BINDING_PENDING%AK_MSG_bootstrap.cmd.confirm_location|AK_MSG_bootstrap.cmd.current|AK_MSG_bootstrap.cmd.current_shell|AK_MSG_bootstrap.cmd.custom|AK_MSG_bootstrap.cmd.custom_blank|AK_MSG_bootstrap.cmd.custom_prompt|AK_MSG_bootstrap.cmd.d_missing|AK_MSG_bootstrap.cmd.d_recommended|"
set "AK_BINDING_PENDING=%AK_BINDING_PENDING%AK_MSG_bootstrap.cmd.d_unavailable|AK_MSG_bootstrap.cmd.detected|AK_MSG_bootstrap.cmd.detecting|AK_MSG_bootstrap.cmd.devroot_heading|AK_MSG_bootstrap.cmd.done|AK_MSG_bootstrap.cmd.drive_missing|AK_MSG_bootstrap.cmd.drive_required|AK_MSG_bootstrap.cmd.error_prefix|"
set "AK_BINDING_PENDING=%AK_BINDING_PENDING%AK_MSG_bootstrap.cmd.explicit_path|AK_MSG_bootstrap.cmd.folder_required|AK_MSG_bootstrap.cmd.found|AK_MSG_bootstrap.cmd.help_aliases|AK_MSG_bootstrap.cmd.help_codes|AK_MSG_bootstrap.cmd.help_effects|AK_MSG_bootstrap.cmd.help_example|AK_MSG_bootstrap.cmd.help_help|"
set "AK_BINDING_PENDING=%AK_BINDING_PENDING%AK_MSG_bootstrap.cmd.help_invocation|AK_MSG_bootstrap.cmd.help_language|AK_MSG_bootstrap.cmd.help_menu|AK_MSG_bootstrap.cmd.help_never_c|AK_MSG_bootstrap.cmd.help_no_path|AK_MSG_bootstrap.cmd.help_nopause|AK_MSG_bootstrap.cmd.help_path|AK_MSG_bootstrap.cmd.help_plan|"
set "AK_BINDING_PENDING=%AK_BINDING_PENDING%AK_MSG_bootstrap.cmd.help_requires_path|AK_MSG_bootstrap.cmd.help_session|AK_MSG_bootstrap.cmd.help_steps|AK_MSG_bootstrap.cmd.help_title|AK_MSG_bootstrap.cmd.help_usage|AK_MSG_bootstrap.cmd.help_yes|AK_MSG_bootstrap.cmd.issues|AK_MSG_bootstrap.cmd.menu_prompt|"
set "AK_BINDING_PENDING=%AK_BINDING_PENDING%AK_MSG_bootstrap.cmd.missing_sibling|AK_MSG_bootstrap.cmd.new_terminals|AK_MSG_bootstrap.cmd.no_d|AK_MSG_bootstrap.cmd.no_siblings|AK_MSG_bootstrap.cmd.nothing_changed|AK_MSG_bootstrap.cmd.overwrite|AK_MSG_bootstrap.cmd.path_example|AK_MSG_bootstrap.cmd.pause|AK_MSG_bootstrap.cmd.plan_only|"
set "AK_BINDING_PENDING=%AK_BINDING_PENDING%AK_MSG_bootstrap.cmd.preview|AK_MSG_bootstrap.cmd.previous|AK_MSG_bootstrap.cmd.proposed|AK_MSG_bootstrap.cmd.protected|AK_MSG_bootstrap.cmd.ps_example|AK_MSG_bootstrap.cmd.required|AK_MSG_bootstrap.cmd.selected|AK_MSG_bootstrap.cmd.session_only|AK_MSG_bootstrap.cmd.setting|"
set "AK_BINDING_PENDING=%AK_BINDING_PENDING%AK_MSG_bootstrap.cmd.setup_folder|AK_MSG_bootstrap.cmd.setx_failed|AK_MSG_bootstrap.cmd.siblings|AK_MSG_bootstrap.cmd.step_five|AK_MSG_bootstrap.cmd.step_four|AK_MSG_bootstrap.cmd.step_one|AK_MSG_bootstrap.cmd.step_three|AK_MSG_bootstrap.cmd.step_two|AK_MSG_bootstrap.cmd.steps|"
set "AK_BINDING_PENDING=%AK_BINDING_PENDING%AK_MSG_bootstrap.cmd.unchanged|AK_MSG_bootstrap.cmd.unset|AK_MSG_bootstrap.cmd.verification_failed|AK_MSG_bootstrap.cmd.verified|AK_CHOICE_YES|AK_CHOICE_YES_ACCENT|AK_CHOICE_YES_SHORT|AK_CHOICE_CONFIRM_KEYS|"
REM Blank lines and semicolon comments are ignored by the fixed FOR file reader.
REM Delayed expansion is disabled by the public caller while FOR captures data.
for %%T in (metadata choices help) do (
  set "AK_METADATA_PENDING=1"
  for /f "usebackq delims=" %%R in ("%~dp0languages\%AK_LANGUAGE_SELECTED%\%AK_LANGUAGE_SELECTED%_cmd_%%T.tsv") do (
    set "AK_BINDING_ROW=%%R"
    call :load_binding_row
    if errorlevel 1 goto invalid_loaded_bundle
  )
  if defined AK_METADATA_PENDING goto invalid_loaded_bundle
)
if not "%AK_BINDING_PENDING%"=="|" goto invalid_loaded_bundle
if not "%AK_LANGUAGE_BINDING_VERSION%"=="1" goto invalid_loaded_bundle
exit /b 0

:load_binding_row
REM Route the first row of each file through inert header validation.
if defined AK_METADATA_PENDING goto load_metadata
REM The only CALL input is this fixed label; row text is never a command argument.
setlocal DisableDelayedExpansion
set "AK_DATA_QUOTE=""
set "AK_DATA_PERCENT=%%"
set "AK_DATA_BANG=!"
set "AK_DATA_CARET=^"
set "AK_DATA_AMPERSAND=&"
set "AK_DATA_LESS=<"
set "AK_DATA_GREATER=>"
set "AK_DATA_PIPE=|"
set "AK_DATA_LEFT=("
set "AK_DATA_RIGHT=)"
setlocal EnableDelayedExpansion
set "AK_DATA_SCAN=!AK_BINDING_ROW!"
set "AK_DATA_KEY="
:binding_key_next
if not defined AK_DATA_SCAN goto binding_row_invalid
set "AK_DATA_CHAR=!AK_DATA_SCAN:~0,1!"
set "AK_DATA_SCAN=!AK_DATA_SCAN:~1!"
if "!AK_DATA_CHAR!"=="	" goto binding_value
set "AK_DATA_KEY=!AK_DATA_KEY!!AK_DATA_CHAR!"
goto binding_key_next
:binding_value
if not defined AK_DATA_SCAN goto binding_row_invalid
set "AK_DATA_VALUE=!AK_DATA_SCAN!"
set "AK_DATA_KNOWN="
for %%K in (AK_LANGUAGE_BINDING_VERSION AK_MSG_bootstrap.cmd.another_location AK_MSG_bootstrap.cmd.argument_path AK_MSG_bootstrap.cmd.blank AK_MSG_bootstrap.cmd.c AK_MSG_bootstrap.cmd.cancel AK_MSG_bootstrap.cmd.cancelled AK_MSG_bootstrap.cmd.choose AK_MSG_bootstrap.cmd.cmd_example) do if "!AK_DATA_KEY!"=="%%K" set "AK_DATA_KNOWN=1"
for %%K in (AK_MSG_bootstrap.cmd.confirm_location AK_MSG_bootstrap.cmd.current AK_MSG_bootstrap.cmd.current_shell AK_MSG_bootstrap.cmd.custom AK_MSG_bootstrap.cmd.custom_blank AK_MSG_bootstrap.cmd.custom_prompt AK_MSG_bootstrap.cmd.d_missing AK_MSG_bootstrap.cmd.d_recommended) do if "!AK_DATA_KEY!"=="%%K" set "AK_DATA_KNOWN=1"
for %%K in (AK_MSG_bootstrap.cmd.d_unavailable AK_MSG_bootstrap.cmd.detected AK_MSG_bootstrap.cmd.detecting AK_MSG_bootstrap.cmd.devroot_heading AK_MSG_bootstrap.cmd.done AK_MSG_bootstrap.cmd.drive_missing AK_MSG_bootstrap.cmd.drive_required AK_MSG_bootstrap.cmd.error_prefix) do if "!AK_DATA_KEY!"=="%%K" set "AK_DATA_KNOWN=1"
for %%K in (AK_MSG_bootstrap.cmd.explicit_path AK_MSG_bootstrap.cmd.folder_required AK_MSG_bootstrap.cmd.found AK_MSG_bootstrap.cmd.help_aliases AK_MSG_bootstrap.cmd.help_codes AK_MSG_bootstrap.cmd.help_effects AK_MSG_bootstrap.cmd.help_example AK_MSG_bootstrap.cmd.help_help) do if "!AK_DATA_KEY!"=="%%K" set "AK_DATA_KNOWN=1"
for %%K in (AK_MSG_bootstrap.cmd.help_invocation AK_MSG_bootstrap.cmd.help_language AK_MSG_bootstrap.cmd.help_menu AK_MSG_bootstrap.cmd.help_never_c AK_MSG_bootstrap.cmd.help_no_path AK_MSG_bootstrap.cmd.help_nopause AK_MSG_bootstrap.cmd.help_path AK_MSG_bootstrap.cmd.help_plan) do if "!AK_DATA_KEY!"=="%%K" set "AK_DATA_KNOWN=1"
for %%K in (AK_MSG_bootstrap.cmd.help_requires_path AK_MSG_bootstrap.cmd.help_session AK_MSG_bootstrap.cmd.help_steps AK_MSG_bootstrap.cmd.help_title AK_MSG_bootstrap.cmd.help_usage AK_MSG_bootstrap.cmd.help_yes AK_MSG_bootstrap.cmd.issues AK_MSG_bootstrap.cmd.menu_prompt) do if "!AK_DATA_KEY!"=="%%K" set "AK_DATA_KNOWN=1"
for %%K in (AK_MSG_bootstrap.cmd.missing_sibling AK_MSG_bootstrap.cmd.new_terminals AK_MSG_bootstrap.cmd.no_d AK_MSG_bootstrap.cmd.no_siblings AK_MSG_bootstrap.cmd.nothing_changed AK_MSG_bootstrap.cmd.overwrite AK_MSG_bootstrap.cmd.path_example AK_MSG_bootstrap.cmd.pause AK_MSG_bootstrap.cmd.plan_only) do if "!AK_DATA_KEY!"=="%%K" set "AK_DATA_KNOWN=1"
for %%K in (AK_MSG_bootstrap.cmd.preview AK_MSG_bootstrap.cmd.previous AK_MSG_bootstrap.cmd.proposed AK_MSG_bootstrap.cmd.protected AK_MSG_bootstrap.cmd.ps_example AK_MSG_bootstrap.cmd.required AK_MSG_bootstrap.cmd.selected AK_MSG_bootstrap.cmd.session_only AK_MSG_bootstrap.cmd.setting) do if "!AK_DATA_KEY!"=="%%K" set "AK_DATA_KNOWN=1"
for %%K in (AK_MSG_bootstrap.cmd.setup_folder AK_MSG_bootstrap.cmd.setx_failed AK_MSG_bootstrap.cmd.siblings AK_MSG_bootstrap.cmd.step_five AK_MSG_bootstrap.cmd.step_four AK_MSG_bootstrap.cmd.step_one AK_MSG_bootstrap.cmd.step_three AK_MSG_bootstrap.cmd.step_two AK_MSG_bootstrap.cmd.steps) do if "!AK_DATA_KEY!"=="%%K" set "AK_DATA_KNOWN=1"
for %%K in (AK_MSG_bootstrap.cmd.unchanged AK_MSG_bootstrap.cmd.unset AK_MSG_bootstrap.cmd.verification_failed AK_MSG_bootstrap.cmd.verified AK_CHOICE_YES AK_CHOICE_YES_ACCENT AK_CHOICE_YES_SHORT AK_CHOICE_CONFIRM_KEYS) do if "!AK_DATA_KEY!"=="%%K" set "AK_DATA_KNOWN=1"
if not defined AK_DATA_KNOWN goto binding_row_invalid
for %%K in ("!AK_DATA_KEY!") do set "AK_PENDING_NEXT=!AK_BINDING_PENDING:|%%~K|=|!"
if "!AK_PENDING_NEXT!"=="!AK_BINDING_PENDING!" goto binding_row_invalid
:binding_value_next
if not defined AK_DATA_SCAN goto binding_row_valid
set "AK_DATA_CHAR=!AK_DATA_SCAN:~0,1!"
set "AK_DATA_SCAN=!AK_DATA_SCAN:~1!"
if "!AK_DATA_CHAR!"=="	" goto binding_row_invalid
if "!AK_DATA_CHAR!" lss " " goto binding_row_invalid
if "!AK_DATA_CHAR!"=="!AK_DATA_QUOTE!" goto binding_row_invalid
if "!AK_DATA_CHAR!"=="!AK_DATA_PERCENT!" goto binding_row_invalid
if "!AK_DATA_CHAR!"=="!AK_DATA_BANG!" goto binding_row_invalid
if "!AK_DATA_CHAR!"=="!AK_DATA_CARET!" goto binding_row_invalid
if "!AK_DATA_CHAR!"=="!AK_DATA_AMPERSAND!" goto binding_row_invalid
if "!AK_DATA_CHAR!"=="!AK_DATA_LESS!" goto binding_row_invalid
if "!AK_DATA_CHAR!"=="!AK_DATA_GREATER!" goto binding_row_invalid
if "!AK_DATA_CHAR!"=="!AK_DATA_PIPE!" goto binding_row_invalid
if "!AK_DATA_CHAR!"=="!AK_DATA_LEFT!" goto binding_row_invalid
if "!AK_DATA_CHAR!"=="!AK_DATA_RIGHT!" goto binding_row_invalid
if "!AK_DATA_CHAR!"=="}" goto binding_row_invalid
if "!AK_DATA_CHAR!"=="~" goto binding_escape
if "!AK_DATA_CHAR!"=="{" goto binding_capture
goto binding_value_next
:binding_escape
if not defined AK_DATA_SCAN goto binding_row_invalid
set "AK_DATA_CHAR=!AK_DATA_SCAN:~0,1!"
set "AK_DATA_SCAN=!AK_DATA_SCAN:~1!"
set "AK_DATA_ESCAPE="
for %%E in (~ q p e c a l g v o r b d) do if "!AK_DATA_CHAR!"=="%%E" set "AK_DATA_ESCAPE=1"
if not defined AK_DATA_ESCAPE goto binding_row_invalid
goto binding_value_next
:binding_capture
set "AK_DATA_CHAR=!AK_DATA_SCAN:~0,1!"
if not "!AK_DATA_SCAN:~1,1!"=="}" goto binding_row_invalid
set "AK_DATA_SCAN=!AK_DATA_SCAN:~2!"
set "AK_DATA_INDEX="
for %%I in (0 1 2 3 4 5 6) do if "!AK_DATA_CHAR!"=="%%I" set "AK_DATA_INDEX=1"
if not defined AK_DATA_INDEX goto binding_row_invalid
goto binding_value_next
:binding_row_valid
if "!AK_DATA_KEY!"=="AK_LANGUAGE_BINDING_VERSION" if not "!AK_DATA_VALUE!"=="1" goto binding_row_invalid
REM CHOICE consumes this field as one unquoted argument; only keys are admitted.
if "!AK_DATA_KEY!"=="AK_CHOICE_CONFIRM_KEYS" (
  if not "!AK_DATA_VALUE:~0,2!"=="YN" goto binding_row_invalid
  if not "!AK_DATA_VALUE:~3!"=="" goto binding_row_invalid
  set "AK_CHOICE_THIRD=!AK_DATA_VALUE:~2,1!"
  if defined AK_CHOICE_THIRD (
    set "AK_CHOICE_VALID="
    for %%C in (A B C D E F G H I J K L M O P Q R S T U V W X Z) do if "!AK_CHOICE_THIRD!"=="%%C" set "AK_CHOICE_VALID=1"
    if not defined AK_CHOICE_VALID goto binding_row_invalid
  )
)
REM Export only an exact admitted key and encoded data with shell tokens rejected.
endlocal & endlocal & set "AK_BINDING_PENDING=%AK_PENDING_NEXT%" & set "%AK_DATA_KEY%=%AK_DATA_VALUE%"
exit /b 0
:binding_row_invalid
endlocal & endlocal & exit /b 78

:invalid_name
endlocal
echo AK_LANGUAGE_NAME: use -LanguagePack english or -LanguagePack spanish; SetDevRoot uses /language-pack.
echo AK_LANGUAGE_NAME: use -Idioma english o -Idioma spanish; SetDevRoot usa /idioma.
call "%~f0" restore
exit /b 78

:invalid_bundle
endlocal
:invalid_loaded_bundle
echo AK_LANGUAGE_BUNDLE: keep the complete setup folder and its languages folder together.
echo AK_LANGUAGE_BUNDLE: conserve juntas la carpeta setup completa y su carpeta languages.
call "%~f0" restore
exit /b 78

:load_metadata
REM Keep the first executable line after the LF label boundary explicit.
setlocal EnableDelayedExpansion
set "AK_METADATA_EXPECTED=# kaizen-language-pack {"kind":"language_pack","language":"!AK_LANGUAGE_SELECTED!","schema_version":1,"role":"messages"}"
if not "!AK_BINDING_ROW!"=="!AK_METADATA_EXPECTED!" (endlocal & exit /b 78)
endlocal & set "AK_METADATA_PENDING="
exit /b 0

:restore
if defined AK_LANGUAGE_CODEPAGE chcp %AK_LANGUAGE_CODEPAGE% >nul
exit /b 0

:affirmative
REM Only explicit aliases extend the original exact Y confirmation.
setlocal EnableDelayedExpansion
set "AK_ANSWER=!%~2!"
if /i "!AK_ANSWER!"=="Y" (endlocal & exit /b 0)
if /i "!AK_ANSWER!"=="!AK_CHOICE_YES_SHORT!" (endlocal & exit /b 0)
if /i "!AK_ANSWER!"=="!AK_CHOICE_YES!" (endlocal & exit /b 0)
if /i "!AK_ANSWER!"=="!AK_CHOICE_YES_ACCENT!" (endlocal & exit /b 0)
endlocal & exit /b 1

:render
setlocal DisableDelayedExpansion
set "AK_QUOTE=""
set "AK_PERCENT=%%"
set "AK_BANG=!"
set "AK_CARET=^"
set "AK_AMPERSAND=&"
set "AK_LESS=<"
set "AK_GREATER=>"
set "AK_PIPE=|"
set "AK_LEFT=("
set "AK_RIGHT=)"
setlocal EnableDelayedExpansion
set "AK_TEMPLATE=!AK_MSG_%~2!"
if not defined AK_TEMPLATE (endlocal & endlocal & exit /b 78)
set "AK_CAPTURE_0=!%~3!"
set "AK_CAPTURE_1=!%~4!"
set "AK_CAPTURE_2=!%~5!"
set "AK_CAPTURE_3=!%~6!"
set "AK_CAPTURE_4=!%~7!"
set "AK_CAPTURE_5=!%~8!"
set "AK_CAPTURE_6=!%~9!"
set "AK_BUFFER="
:render_next
if not defined AK_TEMPLATE goto render_done
set "AK_CHAR=!AK_TEMPLATE:~0,1!"
set "AK_TEMPLATE=!AK_TEMPLATE:~1!"
if "!AK_CHAR!"=="~" goto render_escape
if "!AK_CHAR!"=="{" goto render_capture
set "AK_BUFFER=!AK_BUFFER!!AK_CHAR!"
goto render_next
:render_escape
set "AK_CHAR=!AK_TEMPLATE:~0,1!"
set "AK_TEMPLATE=!AK_TEMPLATE:~1!"
if "!AK_CHAR!"=="q" set "AK_CHAR=!AK_QUOTE!"
if "!AK_CHAR!"=="p" set "AK_CHAR=!AK_PERCENT!"
if "!AK_CHAR!"=="e" set "AK_CHAR=!AK_BANG!"
if "!AK_CHAR!"=="c" set "AK_CHAR=!AK_CARET!"
if "!AK_CHAR!"=="a" set "AK_CHAR=!AK_AMPERSAND!"
if "!AK_CHAR!"=="l" set "AK_CHAR=!AK_LESS!"
if "!AK_CHAR!"=="g" set "AK_CHAR=!AK_GREATER!"
if "!AK_CHAR!"=="v" set "AK_CHAR=!AK_PIPE!"
if "!AK_CHAR!"=="o" set "AK_CHAR=!AK_LEFT!"
if "!AK_CHAR!"=="r" set "AK_CHAR=!AK_RIGHT!"
if "!AK_CHAR!"=="b" set "AK_CHAR={"
if "!AK_CHAR!"=="d" set "AK_CHAR=}"
set "AK_BUFFER=!AK_BUFFER!!AK_CHAR!"
goto render_next
:render_capture
set "AK_INDEX=!AK_TEMPLATE:~0,1!"
if not "!AK_TEMPLATE:~1,1!"=="}" (endlocal & endlocal & exit /b 78)
set "AK_TEMPLATE=!AK_TEMPLATE:~2!"
set "AK_VALID_INDEX="
for %%I in (0 1 2 3 4 5 6) do if "!AK_INDEX!"=="%%I" set "AK_VALID_INDEX=%%I"
if not defined AK_VALID_INDEX (endlocal & endlocal & exit /b 78)
for %%I in (!AK_VALID_INDEX!) do set "AK_BUFFER=!AK_BUFFER!!AK_CAPTURE_%%I!"
goto render_next
:render_done
if /i "%~1"=="prompt" (
  <nul set /p "=!AK_BUFFER!"
) else (
  echo(!AK_BUFFER!
)
endlocal & endlocal & exit /b 0
