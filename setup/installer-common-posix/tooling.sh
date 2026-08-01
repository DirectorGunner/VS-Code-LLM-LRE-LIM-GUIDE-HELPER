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
    printf 'Rust already available: %s\n' "$(command -v cargo)"
    return 0
  fi
  [ "$AK_NO_NETWORK" -eq 0 ] || return 1
  ak_assert_network_allowed 'Rust toolchain (rustup) download'
  mkdir -p "$CARGO_HOME" "$RUSTUP_HOME"
  local init
  init="$AK_DEVROOT/agent-kaizen-setup/downloads/rustup-init.sh"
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
# into a project's .agents/.claude. Best-effort -- never fatal. Mirrors the
# Windows Ensure-Skills so a normal install offers the same skills menu.
# ---------------------------------------------------------------------------
ak_install_skills() {
  # Best-effort skill discovery/clone/link: args are project root, Python, and shared store; failures remain nonfatal.
  local repo="$1" py="$2" store="$3"
  mkdir -p "$store" "$repo/.agents/skills" "$repo/.claude/skills"
  if [ "$AK_NO_NETWORK" -eq 1 ] || [ "$AK_NO_EXTERNAL" -eq 1 ]; then
    printf 'skills: download blocked by safety mode; store left empty (run setup/link-skills.sh later).\n'
    return 0
  fi
  command -v git >/dev/null 2>&1 || { printf 'skills: git not found; skipping.\n'; return 0; }
  [ -x "$py" ] || py="$(command -v python3 || command -v python || true)"
  [ -n "$py" ] || { printf 'skills: python not found; skipping.\n'; return 0; }
  ak_assert_network_allowed 'GitHub skill repository discovery'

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
    printf 'skills: none found (GitHub unreachable?); store left empty.\n'
    return 0
  fi

  # skill-drafting is always installed; the rest come from the prompt (or none when headless).
  local i
  for i in "${!names[@]}"; do [ "${names[$i]}" = "skill-drafting" ] && want+=("$i"); done
  if [ "$AK_NO_INPUT" -eq 0 ] && [ -t 0 ]; then
    printf '\nAgent Kaizen skills (skill-drafting is always installed):\n' >&2
    for i in "${!names[@]}"; do
      [ "${names[$i]}" = "skill-drafting" ] && continue
      local mark='   '
      [ -d "$store/${names[$i]}" ] && mark='[*]'
      printf '  %2d) %s %s\n' "$((i + 1))" "$mark" "${names[$i]}" >&2
    done
    printf "Enter numbers to add (comma-separated), 'all', or Enter for skill-drafting only: " >&2
    local ans
    read -r ans || ans=""
    case "$ans" in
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
    printf 'skills: non-interactive; installing skill-drafting only.\n'
  fi

  local n url linked=0 m seen=' '
  for i in "${want[@]}"; do
    case "$seen" in *" $i "*) continue ;; esac
    seen="$seen$i "
    n="${names[$i]}"
    url="${urls[$i]}"
    if [ ! -d "$store/$n" ] && [ -n "$url" ]; then
      ak_run --note "Cloning skill $n into the shared store." -- git clone --depth 1 "$url" "$store/$n" \
        || { printf '  [warn] clone failed: %s\n' "$n" >&2; continue; }
    fi
    [ -f "$store/$n/SKILL.md" ] || continue
    for m in "$repo/.agents/skills" "$repo/.claude/skills"; do
      if [ -L "$m/$n" ] && [ ! -e "$m/$n" ]; then rm -f "$m/$n"; fi
      [ -e "$m/$n" ] || [ -L "$m/$n" ] || ln -s "$store/$n" "$m/$n"
    done
    linked=$((linked + 1))
  done
  printf '%d skill(s) linked into .agents/skills and .claude/skills (store: %s).\n' "$linked" "$store"

  local builder="$store/skill-drafting/scripts/skill_builder.py"
  if [ -f "$builder" ]; then
    ak_run --note "Previewing skill index reconciliation; this step does not write." -- "$py" "$builder" index plan "$repo/.claude/skills" --mirror "$repo/.agents/skills" \
      || printf '  [warn] skill index reconciliation preview skipped.\n' >&2
    printf 'Apply only after reviewing the plan: %s %s index apply %s --mirror %s --confirm-plan PLAN_SHA256\n' "$py" "$builder" "$repo/.claude/skills" "$repo/.agents/skills"
  fi
}

# ---------------------------------------------------------------------------
# Failure report (mirror of the Windows Write-AkFailureReport)
# ---------------------------------------------------------------------------
ak_failure_report() {
  local rc="${1:-1}"
  printf '\n%sAgent Kaizen setup failed.%s\n' "$AK_C_ERR" "$AK_C_RESET" >&2
  [ -z "$AK_CURRENT_STEP_NAME" ] || printf '  Step  : %d/%d %s\n' "$AK_CURRENT_STEP" "${#AK_STEPS[@]}" "$AK_CURRENT_STEP_NAME" >&2
  [ -z "$AK_LOG_ROOT" ] || printf '  Logs  : %s\n' "$AK_LOG_ROOT" >&2
  [ -z "$AK_STATE_PATH" ] || printf '  State : %s\n' "$AK_STATE_PATH" >&2
  printf '  Nothing was force-overwritten. Fix the issue above and rerun; the installer is safe to repeat.\n' >&2
}
