# Bounded POSIX installer functions: core.

show_plan() {
  printf '\nAgent Kaizen installer (Linux/macOS)\n'
  if [ -n "$AK_DUPLICATE" ]; then
    printf '  Mode   : duplicate an existing Agent Kaizen project\n'
    printf '  Source : %s\n' "$AK_SOURCE_PROJECT"
    printf '  Target : %s\n' "$(dup_target)"
    printf '  Extension: %s\n' "$AK_EXTENSION_MODE"
    printf '  Project state: %s\n' "$AK_PROJECT_STATE"
    printf '  Extension state: %s\n' "$AK_EXTENSION_STATE"
    printf '  Action : %s\n' "$AK_DUP_ACTION"
    [ -z "$AK_DUP_REASON" ] || printf '  Reason : %s\n' "$AK_DUP_REASON"
    printf '  Collision authority: %s\n' "$AK_COLLISION_AUTHORITY"
  fi
  printf '  DEVROOT: %s\n' "$DEVROOT"
  printf '  Source : %s\n' "$REPO_URL"
  [ -z "$REF" ] || printf '  Ref    : %s\n' "$REF"
  printf '  Claude : %s\n' "$([ "$AK_WITH_CLAUDE_RUNTIME" -eq 1 ] && printf selected || printf not-selected)"
  printf '  Logs   : %s\n\n' "$LOG_ROOT"
  printf 'Planned setup steps:\n'
  local total="${#STEPS[@]}" i entry name from to
  for ((i=0; i<${#STEPS[@]}; i++)); do
    entry="${STEPS[$i]}"
    name="${entry#*|}"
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
    printf '  "selection": {"claudeRuntime": %s},\n' \
      "$([ "$AK_WITH_CLAUDE_RUNTIME" -eq 1 ] && printf true || printf false)"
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
  printf 'Plan JSON written: %s\n' "$path"
}

progress() {
  [ "$AK_NO_PROGRESS" -eq 0 ] || return 0
  local done="$1" step="$2" status="$3" name="$4"
  local total="${#STEPS[@]}" pct
  pct=$(( done * 100 / total ))
  printf '[%3d%%] [%d/%d] %s: %s\n' "$pct" "$step" "$total" "$status" "$name" >&2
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
    die "External command blocked by installer safety mode: $*"
  fi
}

assert_network() {
  if [ "$AK_PLAN_ONLY" -eq 1 ] || [ "$AK_SELF_TEST" -eq 1 ] || [ "$AK_NO_NETWORK" -eq 1 ]; then
    die "Network action blocked by installer safety mode: $1"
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
      printf '\r[%s] step %d/%d elapsed %02d:%02d:%02d %s' "$spinner" "$CURRENT_STEP" "${#STEPS[@]}" "$((elapsed/3600))" "$(((elapsed/60)%60))" "$((elapsed%60))" "$CURRENT_STEP_NAME" >&2
    fi
    sleep 1
  done
  if wait "$pid"; then rc=0; else rc=$?; fi
  printf '\nFINISHED: %s\nEXIT CODE: %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "$rc" >> "$log"
  [ "$AK_NO_PROGRESS" -eq 1 ] || printf '\n' >&2
  if [ "$rc" -ne 0 ]; then
    printf 'Command failed with exit code %s. Log: %s\n' "$rc" "$log" >&2
    tail -n 12 "$log" >&2 || true
    return "$rc"
  fi
  printf '    command completed successfully. Log: %s\n' "$log"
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
  progress "$((step - 1))" "$step" "working" "$name"
  printf '\n=== [%d/%d] %s ===\n' "$step" "${#STEPS[@]}" "$name"
  if [ "$AK_PLAN_ONLY" -eq 1 ]; then
    printf 'Plan-only: step not executed.\n'
  elif [ "$AK_SELF_TEST" -eq 1 ]; then
    printf 'Self-test: validating step shape only; no external actions.\n'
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
  # wheels) is missing -- a bare cloud image has the module but cannot build a real venv. Actually
  # create a throwaway venv to confirm venv is usable end to end.
  local probe rc
  probe="$(mktemp -d 2>/dev/null)" || return 1
  python3 -m venv "$probe/v" >/dev/null 2>&1; rc=$?
  rm -rf "$probe" 2>/dev/null || true
  return $rc
}

manual_prereqs() {
  printf 'ERROR: could not auto-install prerequisites (%s).\n' "$1" >&2
  printf 'Install these, then run this installer again:\n' >&2
  printf '  git    : https://git-scm.com/download\n' >&2
  printf '  Python : https://www.python.org/downloads/   (3.12 or newer, with venv + pip)\n' >&2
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
      need_sudo || manual_prereqs "no sudo"
      run_cmd --note "apt-get update downloads package metadata." $SUDO apt-get update
      # --lean (build toolchain): --no-install-recommends drops the ~130 recommended extras (fonts,
      # image libs) build-essential otherwise drags in -- leaner and far fewer fetches to fail. The
      # core git/Python install keeps recommends so python3-venv's full closure (ensurepip) installs.
      if [ "$recommends" -eq 0 ]; then
        run_cmd --note "$note" $SUDO apt-get install -y --no-install-recommends "$@"
      else
        run_cmd --note "$note" $SUDO apt-get install -y "$@"
      fi
      ;;
    dnf) need_sudo || manual_prereqs "no sudo"; run_cmd --note "$note" $SUDO dnf install -y "$@" ;;
    yum) need_sudo || manual_prereqs "no sudo"; run_cmd --note "$note" $SUDO yum install -y "$@" ;;
    pacman) need_sudo || manual_prereqs "no sudo"; run_cmd --note "$note" $SUDO pacman -S --needed --noconfirm "$@" ;;
    zypper) need_sudo || manual_prereqs "no sudo"; run_cmd --note "$note" $SUDO zypper --non-interactive install "$@" ;;
    brew) run_cmd --note "$note" brew install "$@" ;;
    *) manual_prereqs "no supported package manager" ;;
  esac
}

install_pkgs() {
  case "$PKG" in
    apt-get) pkg_install "Installing git, Python, venv, and pip via apt-get." git python3 python3-venv python3-pip ;;
    dnf|yum) pkg_install "Installing git and Python." git python3 python3-pip ;;
    pacman) pkg_install "Installing git and Python via pacman." git python ;;
    zypper) pkg_install "Installing git and Python via zypper." git python3 python3-venv python3-pip ;;
    brew) pkg_install "Installing git and Python 3.12 via Homebrew." git python@3.12 ;;
    *) manual_prereqs "no supported package manager" ;;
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
    brew) printf '  [note] On macOS the Xcode Command Line Tools provide the C toolchain (xcode-select --install).\n' ;;
    *) printf '  [warn] unknown package manager; install a C toolchain + curl manually for the pyturso build.\n' >&2 ;;
  esac
}

ensure_build_toolchain() {
  if have_cc && have curl; then
    printf 'build  : C toolchain present (%s)\n' "$(command -v cc || command -v gcc || command -v clang)"
    return 0
  fi
  if [ -z "$PKG" ]; then
    printf '  [warn] no supported package manager; install a C toolchain + curl manually for the pyturso build.\n' >&2
    return 0
  fi
  install_build_pkgs
}

ensure_ca_certs() {
  # pip talks to PyPI over HTTPS; a bare image can lack the CA bundle. Idempotent -- skip if present.
  if [ -f /etc/ssl/certs/ca-certificates.crt ] || [ -f /etc/pki/tls/certs/ca-bundle.crt ]; then return 0; fi
  [ -n "$PKG" ] || return 0
  if [ "$PKG" = "brew" ]; then return 0; fi
  pkg_install "Installing CA certificates for HTTPS (pip/PyPI)." ca-certificates
}

ask_yes_no() {
  # $1 = prompt, $2 = default (y|n). Prints 1 (yes) or 0 (no); the prompt goes to stderr so this
  # can be used in $(...). Reads from the terminal (works inside command substitution).
  local prompt="$1" def="$2" reply hint='[y/N]'
  if [ "$def" = "y" ]; then hint='[Y/n]'; fi
  printf '%s %s ' "$prompt" "$hint" >&2
  read -r reply || reply=""
  if [ -z "$reply" ]; then reply="$def"; fi
  case "$reply" in [Yy]*) printf '1' ;; *) printf '0' ;; esac
}

resolve_tool() {
  # $1 = explicit flag (empty = ask), $2 = prompt, $3 = interactive(0/1). Prints 0/1.
  if [ -n "$1" ]; then printf '%s' "$1"
  elif [ "$3" -eq 1 ]; then ask_yes_no "$2" n
  else printf '0'; fi
}

select_dev_tools() {
  # Interactive optional-dependency menu (mirrors the Windows dev-tool selection). The core install
  # -- git, Python, venv, and Turso from its prebuilt wheel -- is automatic and not asked about.
  printf 'Claude subscription runtime: %s\n' "$([ "$AK_WITH_CLAUDE_RUNTIME" -eq 1 ] && printf selected || printf not-selected)"
  if [ "$AK_NO_DEV_TOOLS" -eq 1 ]; then
    printf 'Optional-dependency menu disabled (--no-dev-tools); installing the core only.\n'
    return 0
  fi
  local interactive=0
  if [ "$AK_NO_INPUT" -eq 0 ] && [ "$AK_PLAN_ONLY" -eq 0 ] && [ "$LIST_STEPS" -eq 0 ] && [ -t 0 ]; then interactive=1; fi
  if [ "$interactive" -eq 1 ]; then
    printf '\nAgent Kaizen installs git, Python, a virtual environment, and Turso (from a prebuilt\n' >&2
    printf 'wheel) automatically. The items below are OPTIONAL -- press Enter for the default (No):\n' >&2
  fi
  TOOL_RUST=$(resolve_tool "$AK_WITH_RUST" '  Install Rust + C build toolchain (only needed if no Turso wheel matches your platform)?' "$interactive")
  TOOL_NODE=$(resolve_tool "$AK_WITH_NODE" '  Install Node.js?' "$interactive")
  TOOL_CMAKE=$(resolve_tool "$AK_WITH_CMAKE" '  Install CMake?' "$interactive")
  printf 'Optional selections: rust=%s node=%s cmake=%s\n' "$TOOL_RUST" "$TOOL_NODE" "$TOOL_CMAKE"
}

install_optional_tools() {
  local pkgs=()
  if [ "$TOOL_NODE" -eq 1 ]; then pkgs+=(nodejs npm); fi
  if [ "$TOOL_CMAKE" -eq 1 ]; then pkgs+=(cmake); fi
  if [ "${#pkgs[@]}" -eq 0 ]; then printf 'No optional dev tools selected.\n'; return 0; fi
  if [ -z "$PKG" ]; then printf '  [warn] no package manager; cannot install optional tools: %s\n' "${pkgs[*]}" >&2; return 0; fi
  # Package names above are the Debian/Ubuntu (apt) spelling; other managers may differ. Optional tools
  # must never abort the core install: if the package manager fails (e.g. a name not in the base repos
  # on a bare image), warn and continue so the clone, venv, and workspace still complete.
  if ! pkg_install "Installing selected optional dev tools: ${pkgs[*]}." "${pkgs[@]}"; then
    printf '  [warn] optional dev tools failed to install (%s); continuing with the core install.\n' "${pkgs[*]}" >&2
  fi
  return 0
}

