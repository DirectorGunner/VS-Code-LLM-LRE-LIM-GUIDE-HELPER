# Bounded POSIX installer functions: core.

show_plan() {
  printf "$(ak_word 'posix.core.message_001')"
  if [ -n "$AK_DUPLICATE" ]; then
    printf "$(ak_word 'posix.core.message_002')"
    printf "$(ak_word 'posix.core.message_003')" "$AK_SOURCE_PROJECT"
    printf "$(ak_word 'posix.core.message_004')" "$(dup_target)"
    printf "$(ak_word 'posix.core.message_005')" "$AK_EXTENSION_MODE"
    printf "$(ak_word 'posix.core.message_006')" "$AK_PROJECT_STATE"
    printf "$(ak_word 'posix.core.message_007')" "$AK_EXTENSION_STATE"
    printf "$(ak_word 'posix.core.message_008')" "$AK_DUP_ACTION"
    [ -z "$AK_DUP_REASON" ] || printf "$(ak_word 'posix.core.message_009')" "$(ak_language_retained AK_DUP_REASON "$AK_DUP_REASON")"
    printf "$(ak_word 'posix.core.message_010')" "$(ak_language_retained AK_COLLISION_AUTHORITY "$AK_COLLISION_AUTHORITY")"
  fi
  printf "$(ak_word 'posix.core.message_011')" "$DEVROOT"
  printf "$(ak_word 'posix.core.message_012')" "$REPO_URL"
  [ -z "$REF" ] || printf "$(ak_word 'posix.core.message_013')" "$REF"
  printf "$(ak_word 'posix.core.message_014')" "$LOG_ROOT"
  printf "$(ak_word 'posix.core.message_015')"
  local total="${#STEPS[@]}" i entry name from to
  for ((i=0; i<${#STEPS[@]}; i++)); do
    entry="${STEPS[$i]}"
    name="${entry#*|}"
    name="$(ak_language_step "${entry%%|*}" "$name")"
    from=$(( i * 100 / total ))
    to=$(( (i + 1) * 100 / total ))
    printf '%2d. %-58s %3d%% -> %3d%%\n' "$((i + 1))" "$name" "$from" "$to"
  done
}

write_plan_json() {
  local path="$1" i entry id name comma
  mkdir -p "$(dirname "$path")"
  {
    printf '{\n'
    printf '  "installer": "Agent Kaizen installer (Linux/macOS)",\n'
    printf '  "mode": "%s",\n' "$([ -n "$AK_DUPLICATE" ] && printf duplicate || printf install)"
    printf '  "devRoot": "%s",\n' "$(json_escape "$DEVROOT")"
    printf '  "repoSource": "%s",\n' "$(json_escape "$REPO_URL")"
    printf '  "ref": "%s",\n' "$(json_escape "$REF")"
    printf '  "logRoot": "%s",\n' "$(json_escape "$LOG_ROOT")"
    printf '  "planOnly": %s,\n' "$([ "$AK_PLAN_ONLY" -eq 1 ] && printf true || printf false)"
    printf '  "selfTest": %s,\n' "$([ "$AK_SELF_TEST" -eq 1 ] && printf true || printf false)"
    if [ -n "$AK_DUPLICATE" ]; then
      printf '  "duplication": {"source": "%s", "target": "%s", "extensionMode": "%s", "projectState": "%s", "extensionState": "%s", "action": "%s", "reason": "%s", "collisionAuthority": "%s"},\n' \
        "$(json_escape "$AK_SOURCE_PROJECT")" "$(json_escape "$(dup_target)")" "$(json_escape "$AK_EXTENSION_MODE")" \
        "$(json_escape "$AK_PROJECT_STATE")" "$(json_escape "$AK_EXTENSION_STATE")" "$(json_escape "$AK_DUP_ACTION")" \
        "$(json_escape "$AK_DUP_REASON")" "$(json_escape "$AK_COLLISION_AUTHORITY")"
    else
      printf '  "duplication": null,\n'
    fi
    printf '  "safety": {"noNetwork": %s, "noExternalActions": %s, "noUserEnvWrites": %s, "noInput": %s},\n' \
      "$([ "$AK_NO_NETWORK" -eq 1 ] && printf true || printf false)" \
      "$([ "$AK_NO_EXTERNAL" -eq 1 ] && printf true || printf false)" \
      "$([ "$AK_NO_USER_ENV" -eq 1 ] && printf true || printf false)" \
      "$([ "$AK_NO_INPUT" -eq 1 ] && printf true || printf false)"
    printf '  "steps": [\n'
    for ((i=0; i<${#STEPS[@]}; i++)); do
      entry="${STEPS[$i]}"
      id="${entry%%|*}"
      name="${entry#*|}"
      comma=","
      [ "$i" -eq "$((${#STEPS[@]} - 1))" ] && comma=""
      printf '    {"index": %d, "id": "%s", "name": "%s"}%s\n' "$((i + 1))" "$(json_escape "$id")" "$(json_escape "$name")" "$comma"
    done
    printf '  ]\n'
    printf '}\n'
  } > "$path"
  printf "$(ak_word 'posix.core.message_029')" "$path"
}

progress() {
  [ "$AK_NO_PROGRESS" -eq 0 ] || return 0
  local done="$1" step="$2" status="$3" name="$4"
  local total="${#STEPS[@]}" pct
  pct=$(( done * 100 / total ))
  printf '[%3d%%] [%d/%d] %s: %s\n' "$pct" "$step" "$total" "$(ak_language_status "$status")" "$(ak_language_step "${AK_LANGUAGE_ACTIVE_STEP_ID:-}" "$name")" >&2
}

command_log_path() {
  COMMAND_COUNTER=$((COMMAND_COUNTER + 1))
  mkdir -p "$LOG_ROOT"
  local leaf stamp
  leaf="$(basename "$1")"
  leaf="${leaf%.*}"
  leaf="$(printf '%s' "$leaf" | tr -c 'A-Za-z0-9_.-' '_')"
  stamp="$(date '+%Y%m%d-%H%M%S')"
  printf '%s/command-%s-%03d-%s.log' "$LOG_ROOT" "$stamp" "$COMMAND_COUNTER" "$leaf"
}

assert_external() {
  if [ "$AK_PLAN_ONLY" -eq 1 ] || [ "$AK_SELF_TEST" -eq 1 ] || [ "$AK_NO_EXTERNAL" -eq 1 ]; then
    die "$(ak_word 'posix.core.message_031' "$*")"
  fi
}

assert_network() {
  if [ "$AK_PLAN_ONLY" -eq 1 ] || [ "$AK_SELF_TEST" -eq 1 ] || [ "$AK_NO_NETWORK" -eq 1 ]; then
    die "$(ak_word 'posix.core.message_032' "$1")"
  fi
}

# Run argv in a background child, log stdout/stderr and timestamps, show progress, and return the child's exit code; accepts optional `--note TEXT`.
run_cmd() {
  local note=""
  if [ "${1:-}" = "--note" ]; then note="${2:-}"; shift 2; fi
  [ $# -gt 0 ] || die "run_cmd called without a command"
  assert_external "$@"
  local log pid start rc elapsed spinner frames
  log="$(command_log_path "$1")"
  {
    printf 'COMMAND:'
    printf ' %q' "$@"
    printf '\nSTARTED: %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')"
    [ -z "$note" ] || printf 'NOTE: %s\n' "$note"
  } > "$log"
  ("$@" >> "$log" 2>&1) &
  pid=$!
  start="$(date +%s)"
  frames='|/-\'
  while kill -0 "$pid" 2>/dev/null; do
    if [ "$AK_NO_PROGRESS" -eq 0 ]; then
      elapsed=$(( $(date +%s) - start ))
      spinner="${frames:$((elapsed % 4)):1}"
      printf "$(ak_word 'posix.core.message_036')" "$spinner" "$CURRENT_STEP" "${#STEPS[@]}" "$((elapsed/3600))" "$(((elapsed/60)%60))" "$((elapsed%60))" "$(ak_language_step "${AK_LANGUAGE_ACTIVE_STEP_ID:-}" "$CURRENT_STEP_NAME")" >&2
    fi
    sleep 1
  done
  if wait "$pid"; then rc=0; else rc=$?; fi
  printf '\nFINISHED: %s\nEXIT CODE: %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "$rc" >> "$log"
  [ "$AK_NO_PROGRESS" -eq 1 ] || printf '\n' >&2
  if [ "$rc" -ne 0 ]; then
    printf "$(ak_word 'posix.core.message_038')" "$rc" "$log" >&2
    tail -n 12 "$log" >&2 || true
    return "$rc"
  fi
  printf "$(ak_word 'posix.core.message_039')" "$log"
}

# Resolve a step id, update progress state, and execute argv unless plan-only or self-test mode suppresses external work.
run_step() {
  local id="$1" name="$2"
  shift 2
  local step=0 i entry
  for ((i=0; i<${#STEPS[@]}; i++)); do
    entry="${STEPS[$i]}"
    [ "${entry%%|*}" = "$id" ] && step=$((i + 1))
  done
  [ "$step" -gt 0 ] || step=$((CURRENT_STEP + 1))
  CURRENT_STEP="$step"
  CURRENT_STEP_NAME="$name"
  AK_LANGUAGE_ACTIVE_STEP_ID="$id"
  progress "$((step - 1))" "$step" "working" "$name"
  printf '\n=== [%d/%d] %s ===\n' "$step" "${#STEPS[@]}" "$(ak_language_step "$id" "$name")"
  if [ "$AK_PLAN_ONLY" -eq 1 ]; then
    printf "$(ak_word 'posix.core.message_040')"
  elif [ "$AK_SELF_TEST" -eq 1 ]; then
    printf "$(ak_word 'posix.core.message_041')"
  else
    "$@"
  fi
  progress "$step" "$step" "OK" "$name"
}

# Set global SUDO to empty for root or `sudo` when available; return 1 without setting it when elevation is unavailable.
need_sudo() {
  if [ "$(id -u)" -eq 0 ]; then SUDO=""; return 0; fi
  if have sudo; then SUDO="sudo"; return 0; fi
  return 1
}

py_ok() {
  have python3 || return 1
  python3 -c 'import sys; sys.exit(0 if sys.version_info[:2] >= (3,12) else 1)' >/dev/null 2>&1 || return 1
  # `import venv` passes even when the Debian/Ubuntu python3.X-venv package (ensurepip's bundled pip
  # wheels) is missing, a bare cloud image has the module but cannot build a real venv. Actually
  # create a throwaway venv to confirm venv is usable end to end.
  local probe rc
  probe="$(mktemp -d 2>/dev/null)" || return 1
  python3 -m venv "$probe/v" >/dev/null 2>&1; rc=$?
  rm -rf "$probe" 2>/dev/null || true
  return $rc
}

manual_prereqs() {
  printf "$(ak_word 'posix.core.message_042')" "$1" >&2
  printf "$(ak_word 'posix.core.message_043')" >&2
  printf "$(ak_word 'posix.core.message_044')" >&2
  printf "$(ak_word 'posix.core.message_045')" >&2
  exit 1
}

# Package-manager dispatch: $1 = human note; optional $2 = --lean (apt --no-install-recommends);
# remaining args = package names.
pkg_install() {
  local note="$1"; shift
  local recommends=1
  if [ "${1:-}" = "--lean" ]; then recommends=0; shift; fi
  assert_network "$PKG package install"
  case "$PKG" in
    apt-get)
      need_sudo || manual_prereqs "$(ak_word 'posix.core.message_046')"
      run_cmd --note "apt-get update downloads package metadata." $SUDO apt-get update
      # --lean (build toolchain): --no-install-recommends drops the ~130 recommended extras (fonts,
      # image libs) build-essential otherwise drags in, leaner and far fewer fetches to fail. The
      # core git/Python install keeps recommends so python3-venv's full closure (ensurepip) installs.
      if [ "$recommends" -eq 0 ]; then
        run_cmd --note "$note" $SUDO apt-get install -y --no-install-recommends "$@"
      else
        run_cmd --note "$note" $SUDO apt-get install -y "$@"
      fi
      ;;
    dnf) need_sudo || manual_prereqs "$(ak_word 'posix.core.message_047')"; run_cmd --note "$note" $SUDO dnf install -y "$@" ;;
    yum) need_sudo || manual_prereqs "$(ak_word 'posix.core.message_048')"; run_cmd --note "$note" $SUDO yum install -y "$@" ;;
    pacman) need_sudo || manual_prereqs "$(ak_word 'posix.core.message_049')"; run_cmd --note "$note" $SUDO pacman -S --needed --noconfirm "$@" ;;
    zypper) need_sudo || manual_prereqs "$(ak_word 'posix.core.message_050')"; run_cmd --note "$note" $SUDO zypper --non-interactive install "$@" ;;
    brew) run_cmd --note "$note" brew install "$@" ;;
    *) manual_prereqs "$(ak_word 'posix.core.message_051')" ;;
  esac
}

install_pkgs() {
  case "$PKG" in
    apt-get) pkg_install "Installing git, Python, venv, and pip via apt-get." git python3 python3-venv python3-pip ;;
    dnf|yum) pkg_install "Installing git and Python." git python3 python3-pip ;;
    pacman) pkg_install "Installing git and Python via pacman." git python ;;
    zypper) pkg_install "Installing git and Python via zypper." git python3 python3-venv python3-pip ;;
    brew) pkg_install "Installing git and Python 3.12 via Homebrew." git python@3.12 ;;
    *) manual_prereqs "$(ak_word 'posix.core.message_052')" ;;
  esac
}

install_build_pkgs() {
  # pyturso has no manylinux wheel in the common case, so it compiles from source. Provide a C
  # toolchain plus curl/CA certs (rustup and the native build both need them) up front.
  case "$PKG" in
    apt-get) pkg_install "Installing the C build toolchain (build-essential, pkg-config, curl)." --lean build-essential pkg-config curl ca-certificates ;;
    dnf|yum) pkg_install "Installing the C build toolchain (gcc, make, pkg-config, curl)." gcc gcc-c++ make pkgconfig curl ca-certificates ;;
    pacman) pkg_install "Installing the C build toolchain (base-devel, curl)." base-devel curl ca-certificates ;;
    zypper) pkg_install "Installing the C build toolchain (gcc, make, pkg-config, curl)." gcc gcc-c++ make pkg-config curl ca-certificates ;;
    brew) printf "$(ak_word 'posix.core.message_053')" ;;
    *) printf "$(ak_word 'posix.core.message_054')" >&2 ;;
  esac
}

ensure_build_toolchain() {
  if have_cc && have curl; then
    printf "$(ak_word 'posix.core.message_055')" "$(command -v cc || command -v gcc || command -v clang)"
    return 0
  fi
  if [ -z "$PKG" ]; then
    printf "$(ak_word 'posix.core.message_056')" >&2
    return 0
  fi
  install_build_pkgs
}

ensure_ca_certs() {
  # pip talks to PyPI over HTTPS; a bare image can lack the CA bundle. Idempotent, skip if present.
  if [ -f /etc/ssl/certs/ca-certificates.crt ] || [ -f /etc/pki/tls/certs/ca-bundle.crt ]; then return 0; fi
  [ -n "$PKG" ] || return 0
  if [ "$PKG" = "brew" ]; then return 0; fi
  pkg_install "Installing CA certificates for HTTPS (pip/PyPI)." ca-certificates
}

ask_yes_no() {
  # $1 = prompt, $2 = default (y|n). Prints 1 (yes) or 0 (no); the prompt goes to stderr so this
  # can be used in $(...). Reads from the terminal (works inside command substitution).
  local prompt="$1" def="$2" reply hint="$(ak_word common.confirm.default_no)"
  if [ "$def" = "y" ]; then hint="$(ak_word common.confirm.default_yes)"; fi
  printf '%s %s ' "$prompt" "$hint" >&2
  read -r reply || reply=""
  if [ -z "$reply" ]; then reply="$def"; fi
  if ak_language_yes_prefix "$reply"; then printf '1'; else printf '0'; fi
}

resolve_tool() {
  # $1 = explicit flag (empty = ask), $2 = prompt, $3 = interactive(0/1). Prints 0/1.
  if [ -n "$1" ]; then printf '%s' "$1"
  elif [ "$3" -eq 1 ]; then ask_yes_no "$2" n
  else printf '0'; fi
}

select_dev_tools() {
  # Interactive optional-dependency menu (mirrors the Windows dev-tool selection). The core install
  # (git, Python, venv, and Turso from its prebuilt wheel) is automatic and not asked about.
  if [ "$AK_NO_DEV_TOOLS" -eq 1 ]; then
    printf "$(ak_word 'posix.core.message_057')"
    return 0
  fi
  local interactive=0
  if [ "$AK_NO_INPUT" -eq 0 ] && [ "$AK_PLAN_ONLY" -eq 0 ] && [ "$LIST_STEPS" -eq 0 ] && [ -t 0 ]; then interactive=1; fi
  if [ "$interactive" -eq 1 ]; then
    printf "$(ak_word 'posix.core.message_058')" >&2
    printf "$(ak_word 'posix.core.message_059')" >&2
  fi
  TOOL_RUST=$(resolve_tool "$AK_WITH_RUST" "$(ak_word 'posix.core.prompt.rust')" "$interactive")
  TOOL_NODE=$(resolve_tool "$AK_WITH_NODE" "$(ak_word 'posix.core.prompt.node')" "$interactive")
  TOOL_CMAKE=$(resolve_tool "$AK_WITH_CMAKE" "$(ak_word 'posix.core.prompt.cmake')" "$interactive")
  printf "$(ak_word 'posix.core.message_060')" "$TOOL_RUST" "$TOOL_NODE" "$TOOL_CMAKE"
}

install_optional_tools() {
  local pkgs=()
  if [ "$TOOL_NODE" -eq 1 ]; then pkgs+=(nodejs npm); fi
  if [ "$TOOL_CMAKE" -eq 1 ]; then pkgs+=(cmake); fi
  if [ "${#pkgs[@]}" -eq 0 ]; then printf "$(ak_word 'posix.core.message_061')"; return 0; fi
  if [ -z "$PKG" ]; then printf "$(ak_word 'posix.core.message_062')" "${pkgs[*]}" >&2; return 0; fi
  # Package names above are the Debian/Ubuntu (apt) spelling; other managers may differ. Optional tools
  # must never abort the core install: if the package manager fails (e.g. a name not in the base repos
  # on a bare image), warn and continue so the clone, venv, and workspace still complete.
  if ! pkg_install "Installing selected optional dev tools: ${pkgs[*]}." "${pkgs[@]}"; then
    printf "$(ak_word 'posix.core.message_063')" "${pkgs[*]}" >&2
  fi
  return 0
}

