# Bounded POSIX installer functions: duplication apply.

step_dup_extension() {
  # Apply only the classified extension action; link-to-copy stages first, then quarantines and verifies the moved link before commit.
  local tgt python src ext stage quarantine; tgt="$(dup_target)"; python="$DUP_VENV/bin/python"
  src="$AK_SOURCE_PROJECT/vscode_ext"; ext="$tgt/vscode_ext"
  resolve_duplication_plan
  assert_duplication_plan_allowed
  case "$AK_DUP_ACTION" in
    NOOP_LINK|NOOP_COPY) printf "$(ak_word 'posix.duplication_apply.message_001')" "$AK_EXTENSION_STATE" ;;
    CREATE_LINK)
      ln -s "$src" "$ext"
      link_matches "$ext" "$src" || die "$(ak_word 'posix.duplication_apply.message_002' "$ext")" 74
      printf "$(ak_word 'posix.duplication_apply.message_003')"
      ;;
    CREATE_COPY)
      stage="$(stage_extension_copy "$src" "$tgt" "$python")"
      resolve_duplication_plan
      if [ "$AK_DUP_ACTION" != CREATE_COPY ] || [ "$AK_EXTENSION_STATE" != ABSENT ]; then cleanup_extension_stage "$stage" "$tgt"; die "$(ak_word 'posix.duplication_apply.message_004')" 74; fi
      commit_extension_stage "$python" "$stage" "$ext" || { cleanup_extension_stage "$stage" "$tgt"; die "$(ak_word 'posix.duplication_apply.message_005')" 74; }
      printf "$(ak_word 'posix.duplication_apply.message_006')" "$AK_EXTENSION_ID"
      ;;
    CONVERT_LINK_TO_COPY)
      stage="$(stage_extension_copy "$src" "$tgt" "$python")"
      resolve_duplication_plan
      if [ "$AK_DUP_ACTION" != CONVERT_LINK_TO_COPY ] || [ "$AK_EXTENSION_STATE" != LINK_CURRENT ] || ! link_matches "$ext" "$src"; then
        cleanup_extension_stage "$stage" "$tgt"
        die "$(ak_word 'posix.duplication_apply.message_007')" 74
      fi
      if ! quarantine_extension_link "$python" "$ext" "$src" "$tgt"; then
        cleanup_extension_stage "$stage" "$tgt"
        die "$(ak_language_retained AK_EXTENSION_QUARANTINE_ERROR "$AK_EXTENSION_QUARANTINE_ERROR")" 74
      fi
      quarantine="$AK_EXTENSION_QUARANTINE"
      if ! commit_extension_stage "$python" "$stage" "$ext"; then
        cleanup_extension_stage "$stage" "$tgt"
        if restore_extension_link_quarantine "$python" "$quarantine" "$ext" "$src"; then die "$(ak_word 'posix.duplication_apply.message_008')" 74; fi
        die "$(ak_language_retained AK_EXTENSION_QUARANTINE_ERROR "$AK_EXTENSION_QUARANTINE_ERROR")" 74
      fi
      link_matches "$quarantine" "$src" || die "$(ak_word 'posix.duplication_apply.message_009' "$quarantine")" 74
      printf "$(ak_word 'posix.duplication_apply.message_010')" "$quarantine"
      printf "$(ak_word 'posix.duplication_apply.message_011')" "$AK_EXTENSION_ID"
      ;;
  esac
}

step_dup_wrapper() {
  local tgt; tgt="$(dup_target)"
  if [ "$AK_DUP_PROJECT_WARM" -eq 1 ]; then printf "$(ak_word 'posix.duplication_apply.message_012')"; return 0; fi
  local wrapper="$tgt/kaizen.sh"
  {
    printf '#!/usr/bin/env bash\n'
    printf '# Agent Kaizen project wrapper: run the shared engine against THIS project'"'"'s own data plane.\n'
    printf 'export KAIZEN="%s"\n' "$tgt"
    printf 'exec "%s/bin/python" "%s/kaizen.py" "$@"\n' "$DUP_VENV" "$tgt"
  } > "$wrapper"
  chmod +x "$wrapper"
  printf "$(ak_word 'posix.duplication_apply.message_017')" "$wrapper"
}

step_dup_db() {
  local tgt; tgt="$(dup_target)"
  if [ "$AK_DUP_PROJECT_WARM" -eq 1 ]; then printf "$(ak_word 'posix.duplication_apply.message_018')"; return 0; fi
  run_cmd --note "Initializing the new project's own Kaizen DB." bash "$tgt/kaizen.sh" manage database reconcile --output_json
}

step_dup_skills() {
  local tgt; tgt="$(dup_target)"
  if [ "$AK_DUP_PROJECT_WARM" -eq 1 ]; then printf "$(ak_word 'posix.duplication_apply.message_019')"; return 0; fi
  local store="$DEVROOT/SKILLS"
  mkdir -p "$store" "$tgt/.agents/skills" "$tgt/.claude/skills"
  local -a names=() urls=() want=()
  if [ "$AK_NO_INPUT" -eq 0 ] && [ "$AK_NO_NETWORK" -eq 0 ] && [ "$AK_NO_EXTERNAL" -eq 0 ] && [ -t 0 ]; then
    local list
    list="$("$DUP_VENV/bin/python" - <<'PY' 2>/dev/null
import json,re,sys,urllib.request
try:
    req=urllib.request.Request("https://api.github.com/users/LevyBytes/repos?per_page=100",headers={"User-Agent":"agent-kaizen"})
    data=json.load(urllib.request.urlopen(req,timeout=20))
except Exception:
    sys.exit(0)
if not isinstance(data,list):
    sys.exit(0)
for r in sorted(data,key=lambda x:x.get("name","")):
    n=r.get("name","")
    if re.match(r"^AI-SKILL-",n) or re.match(r"^AI-skill-",n):
        print(re.sub(r"^AI-SKILL-","",re.sub(r"^AI-skill-","skill-",n))+"\t"+r.get("clone_url",""))
PY
)" || true
    local sname surl
    while IFS=$'\t' read -r sname surl; do
      [ -n "$sname" ] || continue
      names+=("$sname"); urls+=("$surl")
    done <<< "$list"
    # Fall back to whatever is already in the shared store if GitHub gave nothing.
    if [ "${#names[@]}" -eq 0 ]; then
      local d
      for d in "$store"/*/; do
        [ -d "$d" ] || continue
        names+=("$(basename "$d")"); urls+=("")
      done
    fi
    if [ "${#names[@]}" -gt 0 ]; then
      printf "$(ak_word 'posix.duplication_apply.message_020')" >&2
      local i mark
      for i in "${!names[@]}"; do
        mark='   '; [ -d "$store/${names[$i]}" ] && mark='[*]'
        printf '  %2d) %s %s\n' "$((i+1))" "$mark" "${names[$i]}" >&2
      done
      printf "$(ak_word 'posix.duplication_apply.message_021')" >&2
      local ans; read -r ans || ans=""
      case "$(ak_language_choice selection "$ans")" in
        all|ALL|a) for i in "${!names[@]}"; do want+=("$i"); done ;;
        "") : ;;
        *) local tok; local -a sel; IFS=', ' read -r -a sel <<< "$ans"
           for tok in "${sel[@]}"; do
             case "$tok" in ''|*[!0-9]*) continue ;; esac
             local idx=$((tok-1)); [ "$idx" -ge 0 ] && [ "$idx" -lt "${#names[@]}" ] && want+=("$idx")
           done ;;
      esac
      # Clone any selected skill not yet in the shared store (one store serves all projects).
      if [ "${#want[@]}" -gt 0 ]; then
        for i in "${want[@]}"; do
          if [ ! -d "$store/${names[$i]}" ] && [ -n "${urls[$i]}" ]; then
            assert_network "clone skill ${names[$i]}"
            run_cmd --note "Cloning skill ${names[$i]} into the shared store." git clone --depth 1 "${urls[$i]}" "$store/${names[$i]}" || true
          fi
        done
      fi
    fi
  fi
  # Link the selected skills into the new project's mirrors.
  local i n m linked=0
  if [ "${#want[@]}" -gt 0 ]; then
    for i in "${want[@]}"; do
      n="${names[$i]}"
      [ -d "$store/$n" ] && [ -f "$store/$n/SKILL.md" ] || continue
      for m in "$tgt/.agents/skills" "$tgt/.claude/skills"; do
        [ -e "$m/$n" ] || ln -s "$store/$n" "$m/$n"
      done
      linked=$((linked + 1)); printf "$(ak_word 'posix.duplication_apply.message_022')" "$n"
    done
  fi
  printf "$(ak_word 'posix.duplication_apply.message_023')" "$linked" "$store"
}

step_dup_workspace() {
  local tgt; tgt="$(dup_target)"
  if [ "$AK_DUP_PROJECT_WARM" -eq 1 ]; then printf "$(ak_word 'posix.duplication_apply.message_024')"; return 0; fi
  local name="$AK_DUPLICATE" ws_dir ws_file launcher
  ws_dir="$tgt/_workspace"; ws_file="$ws_dir/${name}-tools.code-workspace"
  mkdir -p "$ws_dir"
  {
    printf '{\n'
    printf '  "folders": [\n'
    printf '    { "name": "%s", "path": ".." },\n' "$name"
    printf '    { "name": "SKILLS", "path": "../../SKILLS" }\n'
    printf '  ],\n'
    printf '  "settings": {\n'
    printf '    "python.defaultInterpreterPath": "%s/bin/python",\n' "$DUP_VENV"
    printf '    "python.terminal.activateEnvironment": false,\n'
    printf '    "terminal.integrated.env.linux": { "KAIZEN": "%s" },\n' "$tgt"
    printf '    "files.exclude": { "**/__pycache__": true },\n'
    printf '    "search.exclude": { "**/__pycache__": true }\n'
    printf '  }\n'
    printf '}\n'
  } > "$ws_file"
  printf "$(ak_word 'posix.duplication_apply.message_034')" "$ws_file"
  launcher="$tgt/open-${name}-vscode.sh"
  { printf '#!/usr/bin/env bash\n'; printf 'exec code -n "%s"\n' "$ws_file"; } > "$launcher"
  chmod +x "$launcher"
  printf "$(ak_word 'posix.duplication_apply.message_037')" "$launcher"
}

step_dup_summary() {
  local tgt; tgt="$(dup_target)"
  printf "$(ak_word 'posix.duplication_apply.message_038')"
  printf "$(ak_word 'posix.duplication_apply.message_039')" "$tgt"
  printf "$(ak_word 'posix.duplication_apply.message_040')" "$AK_SOURCE_PROJECT"
  printf "$(ak_word 'posix.duplication_apply.message_041')" "$DUP_VENV"
  printf "$(ak_word 'posix.duplication_apply.message_042')" "$tgt"
  printf "$(ak_word 'posix.duplication_apply.message_043')" "$tgt"
  printf "$(ak_word 'posix.duplication_apply.message_044')" "$tgt" "$AK_DUPLICATE"
  if [ "$AK_DUP_PROJECT_WARM" -eq 1 ]; then printf "$(ak_word 'posix.duplication_apply.message_045')"; fi
}
