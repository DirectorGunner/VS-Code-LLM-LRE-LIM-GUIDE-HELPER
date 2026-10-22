# Shared bounded Rust and skill installation helpers.

ak_ensure_rust() {
  # Ensure cargo is available, scoped under DEVROOT so a system Rust is never touched. Persists
  # CARGO_HOME/RUSTUP_HOME + the cargo bin. Returns 0 if cargo is usable afterwards.
  export CARGO_HOME="${CARGO_HOME:-$AK_DEVROOT/rust/.cargo}"
  export RUSTUP_HOME="${RUSTUP_HOME:-$AK_DEVROOT/rust/.rustup}"
  ak_add_path_entry "$CARGO_HOME/bin"
  if command -v cargo >/dev/null 2>&1; then
    ak_persist_env CARGO_HOME "$CARGO_HOME"
    ak_persist_env RUSTUP_HOME "$RUSTUP_HOME"
    printf "$(ak_word 'common.bash.tooling.message_001')" "$(command -v cargo)"
    return 0
  fi
  [ "$AK_NO_NETWORK" -eq 0 ] || return 1
  ak_assert_network_allowed "$(ak_word 'common.bash.tooling.action.rust')"
  mkdir -p "$CARGO_HOME" "$RUSTUP_HOME"
  local init
  init="$AK_REPO_ROOT/setup/downloads/rust/rustup-init.sh"
  # https://sh.rustup.rs is a rolling redirect to the current rustup release, so the repository
  # cannot pin its digest without breaking every install that follows a rustup release. The
  # artifact is shape-verified instead (mirroring the Windows rustup-init fetch, which is likewise
  # shape-verified and unpinned), and an operator who needs a reproducible toolchain pins it per run
  # with AK_RUSTUP_INIT_SHA256. A script that fails verification is never executed.
  local -a verified=(--shape shell --min-bytes 1000)
  [ -z "${AK_RUSTUP_INIT_SHA256:-}" ] || verified+=(--sha256 "$AK_RUSTUP_INIT_SHA256")
  ak_download "${verified[@]}" 'https://sh.rustup.rs' "$init" || return 1
  ak_run --note "Installing the Rust toolchain (rustup, minimal profile) under DEVROOT." -- sh "$init" -y --default-toolchain stable --profile minimal --no-modify-path
  ak_add_path_entry "$CARGO_HOME/bin"
  ak_persist_env CARGO_HOME "$CARGO_HOME"
  ak_persist_env RUSTUP_HOME "$RUSTUP_HOME"
  command -v cargo >/dev/null 2>&1
}

# ---------------------------------------------------------------------------
# Skills: enumerate the owner's published skills from GitHub, install the ones
# selected (skill-drafting always) into the shared DEVROOT store, and link them
# into a project's .agents/.claude. Best-effort, never fatal. Mirrors the
# Windows Ensure-Skills so a normal install offers the same skills menu.
# ---------------------------------------------------------------------------
ak_install_skills() {
  # Best-effort skill discovery/clone/link: args are project root, Python, and shared store; failures remain nonfatal.
  local repo="$1" py="$2" store="$3"
  mkdir -p "$store" "$repo/.agents/skills" "$repo/.claude/skills"
  if [ "$AK_NO_NETWORK" -eq 1 ] || [ "$AK_NO_EXTERNAL" -eq 1 ]; then
    printf "$(ak_word 'common.bash.tooling.message_002')"
    return 0
  fi
  command -v git >/dev/null 2>&1 || { printf "$(ak_word 'common.bash.tooling.message_003')"; return 0; }
  [ -x "$py" ] || py="$(command -v python3 || command -v python || true)"
  [ -n "$py" ] || { printf "$(ak_word 'common.bash.tooling.message_004')"; return 0; }
  ak_assert_network_allowed "$(ak_word 'common.bash.tooling.action.discovery')"

  local list discovery_log discovery_rc
  mkdir -p "$AK_LOG_ROOT"
  discovery_log="$AK_LOG_ROOT/skills-discovery-$(date '+%Y%m%d-%H%M%S').log"
  printf 'COMMAND: GitHub skill repository discovery\nSTARTED: %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" > "$discovery_log"
  if list="$("$py" - <<'PY' 2>>"$discovery_log"
import json,re,sys,urllib.parse,urllib.request
try:
    req=urllib.request.Request("https://api.github.com/users/LevyBytes/repos?per_page=100",headers={"User-Agent":"agent-kaizen"})
    data=json.load(urllib.request.urlopen(req,timeout=20))
except Exception as error:
    print(f"ERROR: {error}", file=sys.stderr)
    sys.exit(1)
if not isinstance(data,list):
    sys.exit(0)
for r in sorted(data,key=lambda x:x.get("name","")):
    n=r.get("name","")
    if re.match(r"^AI-SKILL-",n) or re.match(r"^AI-skill-",n):
        clone_url=r.get("clone_url","")
        parsed=urllib.parse.urlparse(clone_url)
        if parsed.scheme != "https" or parsed.hostname != "github.com":
            continue
        print(re.sub(r"^AI-SKILL-","",re.sub(r"^AI-skill-","skill-",n))+"\t"+clone_url)
PY
)"; then
    discovery_rc=0
  else
    discovery_rc=$?
    list=''
  fi
  printf 'FINISHED: %s\nEXIT CODE: %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "$discovery_rc" >> "$discovery_log"

  local -a names=() urls=() want=()
  local sname surl
  while IFS=$'\t' read -r sname surl; do
    [ -n "$sname" ] || continue
    names+=("$sname"); urls+=("$surl")
  done <<< "$list"
  if [ "${#names[@]}" -eq 0 ]; then
    printf "$(ak_word 'common.bash.tooling.message_007')"
    return 0
  fi

  # skill-drafting is always installed; the rest come from the prompt (or none when headless).
  local i
  for i in "${!names[@]}"; do [ "${names[$i]}" = "skill-drafting" ] && want+=("$i"); done
  if [ "$AK_NO_INPUT" -eq 0 ] && [ -t 0 ]; then
    printf "$(ak_word 'common.bash.tooling.message_008')" >&2
    for i in "${!names[@]}"; do
      [ "${names[$i]}" = "skill-drafting" ] && continue
      local mark='   '
      [ -d "$store/${names[$i]}" ] && mark='[*]'
      printf '  %2d) %s %s\n' "$((i + 1))" "$mark" "${names[$i]}" >&2
    done
    printf "$(ak_word 'common.bash.tooling.message_009')" >&2
    local ans
    read -r ans || ans=""
    case "$(ak_language_choice selection "$ans")" in
      all|ALL|a) for i in "${!names[@]}"; do want+=("$i"); done ;;
      "") : ;;
      *)
        local tok
        local -a sel
        IFS=', ' read -r -a sel <<< "$ans"
        for tok in "${sel[@]}"; do
          case "$tok" in ''|*[!0-9]*) continue ;; esac
          local idx=$((tok - 1))
          [ "$idx" -ge 0 ] && [ "$idx" -lt "${#names[@]}" ] && want+=("$idx")
        done ;;
    esac
  else
    printf "$(ak_word 'common.bash.tooling.message_010')"
  fi

  local n url linked=0 m seen=' '
  for i in "${want[@]}"; do
    case "$seen" in *" $i "*) continue ;; esac
    seen="$seen$i "
    n="${names[$i]}"
    url="${urls[$i]}"
    if [ ! -d "$store/$n" ] && [ -n "$url" ]; then
      ak_run --note "Cloning skill $n into the shared store." -- git clone --depth 1 "$url" "$store/$n" \
        || { printf "$(ak_word 'common.bash.tooling.message_011')" "$n" >&2; continue; }
    fi
    [ -f "$store/$n/SKILL.md" ] || continue
    for m in "$repo/.agents/skills" "$repo/.claude/skills"; do
      if [ -L "$m/$n" ] && [ ! -e "$m/$n" ]; then rm -f "$m/$n"; fi
      [ -e "$m/$n" ] || [ -L "$m/$n" ] || ln -s "$store/$n" "$m/$n"
    done
    linked=$((linked + 1))
  done
  printf "$(ak_word 'common.bash.tooling.message_012')" "$linked" "$store"
}

# ---------------------------------------------------------------------------
# Failure report (mirror of the Windows Write-AkFailureReport)
# ---------------------------------------------------------------------------
ak_failure_report() {
  local rc="${1:-1}"
  printf "$(ak_word 'common.bash.tooling.message_013')" "$AK_C_ERR" "$AK_C_RESET" >&2
  [ -z "$AK_CURRENT_STEP_NAME" ] || printf "$(ak_word 'common.bash.tooling.message_014')" "$AK_CURRENT_STEP" "${#AK_STEPS[@]}" "$(ak_language_step "${AK_LANGUAGE_ACTIVE_STEP_ID:-}" "$AK_CURRENT_STEP_NAME")" >&2
  [ -z "$AK_LOG_ROOT" ] || printf "$(ak_word 'common.bash.tooling.message_015')" "$AK_LOG_ROOT" >&2
  [ -z "$AK_STATE_PATH" ] || printf "$(ak_word 'common.bash.tooling.message_016')" "$AK_STATE_PATH" >&2
  printf "$(ak_word 'common.bash.tooling.message_017')" >&2
}
