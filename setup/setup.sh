#!/usr/bin/env bash
# Agent Kaizen setup for Linux / macOS after the repo is cloned.
set -Eeuo pipefail

# Read presentation data before argument diagnostics or installation effects.
AK_LANGUAGE_LOADER="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/installer-language.sh"
if [ ! -f "$AK_LANGUAGE_LOADER" ] || [ -L "$AK_LANGUAGE_LOADER" ]; then
  printf '%s\n' 'Setup language data is unavailable or invalid. Keep the complete setup/languages folder with the installer. / Los datos de idioma de instalación no están disponibles o no son válidos. Conserve la carpeta setup/languages completa junto al instalador.' >&2
  exit 78
fi
. "$AK_LANGUAGE_LOADER"
if ! ak_language_select_arguments '--devroot --emit-plan-json --emitir-plan-json --pyturso-wheel-sha256 --pyturso-wheel-url --raiz-desarrollo --sha256-wheel-pyturso --url-wheel-pyturso' "$@"; then
  printf '%s\n' 'Setup language data is unavailable or invalid. Keep the complete setup/languages folder with the installer. / Los datos de idioma de instalación no están disponibles o no son válidos. Conserve la carpeta setup/languages completa junto al instalador.' >&2
  exit 78
fi
set -- ${AK_LANGUAGE_ARGUMENTS[@]+"${AK_LANGUAGE_ARGUMENTS[@]}"}


DEVROOT_ARG=""
LIST_STEPS=0
EMIT_PLAN_JSON=""
AK_PYTURSO_WHEEL_URL="${AK_PYTURSO_WHEEL_URL:-}"
AK_PYTURSO_WHEEL_SHA256="${AK_PYTURSO_WHEEL_SHA256:-}"

usage() { printf '%s\n' "$(ak_word 'posix.entry.setup.help')"; }

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help|--ayuda) usage; exit 0 ;;
    --devroot|--raiz-desarrollo) DEVROOT_ARG="${2:-}"; shift ;;
    --list-steps|--listar-pasos) LIST_STEPS=1 ;;
    --emit-plan-json|--emitir-plan-json) EMIT_PLAN_JSON="${2:-}"; shift ;;
    --plan-only|--solo-plan) AK_PLAN_ONLY=1 ;;
    --self-test|--autoprueba) AK_SELF_TEST=1 ;;
    --no-progress|--sin-progreso) AK_NO_PROGRESS=1 ;;
    --no-network|--sin-red) AK_NO_NETWORK=1 ;;
    --no-external-actions|--sin-acciones-externas) AK_NO_EXTERNAL=1 ;;
    --no-user-env-writes|--sin-escrituras-entorno-usuario) AK_NO_USER_ENV=1 ;;
    --assume-yes|--asumir-si) AK_ASSUME_YES=1 ;;
    --no-input|--sin-entrada) AK_NO_INPUT=1 ;;
    --pyturso-wheel-url|--url-wheel-pyturso) AK_PYTURSO_WHEEL_URL="${2:-}"; shift ;;
    --pyturso-wheel-sha256|--sha256-wheel-pyturso) AK_PYTURSO_WHEEL_SHA256="${2:-}"; shift ;;
    -* ) printf "$(ak_word 'posix.setup.message_001')" "$1" >&2; exit 64 ;;
    * ) if [ -z "$DEVROOT_ARG" ]; then DEVROOT_ARG="$1"; else printf "$(ak_word 'posix.setup.message_002')" "$1" >&2; exit 2; fi ;;
  esac
  shift
done

# A remote wheel and its expected digest are one decision (parity with the Windows -PyTursoWheelUrl
# / -PyTursoWheelSha256 pair). Validate the pairing before any step runs, so a run that could not be
# verified never starts rather than failing after the download.
if [ -n "$AK_PYTURSO_WHEEL_URL" ] && [ -z "$AK_PYTURSO_WHEEL_SHA256" ]; then
  printf "$(ak_word 'posix.setup.message_003')" >&2
  exit 64
fi
if [ -z "$AK_PYTURSO_WHEEL_URL" ] && [ -n "$AK_PYTURSO_WHEEL_SHA256" ]; then
  printf "$(ak_word 'posix.setup.message_004')" >&2
  exit 64
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOL_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
if [ "$LIST_STEPS" -eq 1 ]; then AK_PLAN_ONLY=1; fi
# shellcheck source=setup/installer-common.sh
source "$SCRIPT_DIR/installer-common.sh"
trap 'ak_failure_report "$?"' ERR

DEVROOT_RESOLVED="$(ak_resolve_devroot "$DEVROOT_ARG" "$TOOL_ROOT")"
AK_LANGUAGE_STEP_IDS=('preflight' 'venv' 'rust' 'deps' 'skills' 'workspace' 'db' 'summary')
AK_LANGUAGE_STEP_KEYS=('posix.step.setup.preflight' 'posix.step.setup.venv' 'posix.step.setup.rust' 'posix.step.setup.deps' 'posix.step.setup.skills' 'posix.step.setup.workspace' 'posix.step.setup.db' 'posix.step.setup.summary')
AK_LANGUAGE_NAME_KEY='posix.heading.setup'
ak_init "Agent Kaizen setup (Linux/macOS)" "$TOOL_ROOT" "$DEVROOT_RESOLVED" \
  "$(ak_step_obj preflight 'Validate git, Python 3.12+, and setup roots')" \
  "$(ak_step_obj venv 'Create or validate shared Python venv')" \
  "$(ak_step_obj rust 'Ensure Rust toolchain for building pyturso')" \
  "$(ak_step_obj deps 'Install pinned Agent Kaizen dependencies')" \
  "$(ak_step_obj skills 'Select and install Agent Kaizen skills')" \
  "$(ak_step_obj workspace 'Generate VS Code workspace')" \
  "$(ak_step_obj db 'Initialize local Kaizen DB')" \
  "$(ak_step_obj summary 'Print completion summary')"

[ -z "$EMIT_PLAN_JSON" ] || ak_write_plan_json "$EMIT_PLAN_JSON"
if [ "$LIST_STEPS" -eq 1 ] || [ "$AK_PLAN_ONLY" -eq 1 ]; then
  ak_show_plan
  exit 0
fi
[ "$AK_SELF_TEST" -eq 0 ] || ak_show_plan

PY=""
VENV="$DEVROOT_RESOLVED/Python/venvs/kaizen"
VENV_PY="$VENV/bin/python"
WS_DIR="$TOOL_ROOT/_workspace"
# Project + workspace naming. The bootstrap may rename the clone (folder + workspace file); the
# canonical name keeps the pretty "Agent Kaizen" label, a renamed project uses its own name.
PROJECT_NAME="${AK_PROJECT_NAME:-$(basename "$TOOL_ROOT")}"
case "$PROJECT_NAME" in ''|*[!A-Za-z0-9._-]*) ak_die "$(ak_word 'posix.setup.message_005')" "$AK_EX_USAGE" ;; esac
if [ "$PROJECT_NAME" = "agent-kaizen" ]; then WS_LABEL="Agent Kaizen"; else WS_LABEL="$PROJECT_NAME"; fi
WS_FILE="$WS_DIR/${PROJECT_NAME}-tools.code-workspace"
WHEEL_CACHE="$DEVROOT_RESOLVED/wheels"
# Whether the user opted into the Rust + C build toolchain (set by the bootstrap's dependency menu).
# Default 0: Turso installs from its prebuilt wheel, so no toolchain and no source build.
TOOL_RUST="${AK_TOOL_RUST:-0}"

ak_have_pyturso_wheel() {
  # Return success when either the shared cache or repo wheel directory contains any pyturso wheel.
  local d
  for d in "$WHEEL_CACHE" "$TOOL_ROOT/wheels"; do
    [ -d "$d" ] || continue
    ls "$d"/pyturso-*.whl >/dev/null 2>&1 && return 0
  done
  return 1
}

step_preflight() {
  command -v git >/dev/null 2>&1 || ak_die "$(ak_word 'posix.setup.message_006')"
  PY="$(command -v python3 || true)"
  [ -n "$PY" ] || ak_die "$(ak_word 'posix.setup.message_007')"
  PYVER="$("$PY" -c 'import sys;print("%d.%d"%sys.version_info[:2])')"
  "$PY" -c 'import sys; sys.exit(0 if sys.version_info[:2] >= (3,12) else 1)' >/dev/null 2>&1 || ak_die "$(ak_word 'posix.setup.message_008' "$PYVER")"
  "$PY" -c 'import venv' >/dev/null 2>&1 || ak_die "$(ak_word 'posix.setup.message_009')"
  printf "$(ak_word 'posix.setup.message_010')" "$TOOL_ROOT"
  printf 'DEVROOT : %s\n' "$DEVROOT_RESOLVED"
  printf 'python  : %s (%s)\n' "$PYVER" "$PY"
}

step_venv() {
  if [ ! -x "$VENV_PY" ]; then
    mkdir -p "$DEVROOT_RESOLVED/Python/venvs"
    ak_run --note "Creating the shared Agent Kaizen Python virtual environment." -- "$PY" -m venv "$VENV"
    ak_assert_network_allowed "$(ak_word 'posix.setup.action.pip')"
    ak_run --note "Upgrading pip in the new shared Agent Kaizen venv." -- "$VENV_PY" -m pip install --upgrade pip
  else
    printf "$(ak_word 'posix.setup.message_013')" "$VENV"
  fi
}

step_rust() {
  # Rust is only needed to compile Turso from source. On Linux Turso installs from a prebuilt wheel,
  # so unless the user opted in (dependency menu / --with-rust) this is skipped.
  if [ "$TOOL_RUST" -ne 1 ]; then
    ak_step_skipped_owned 'common.bash.skip.reason_001'
    return 0
  fi
  if [ -x "$VENV_PY" ] && "$VENV_PY" -c 'import turso' >/dev/null 2>&1; then
    ak_step_skipped_owned 'common.bash.skip.reason_002'
    return 0
  fi
  if ak_have_pyturso_wheel; then
    ak_step_skipped_owned 'common.bash.skip.reason_003'
    return 0
  fi
  if ! command -v cc >/dev/null 2>&1 && ! command -v gcc >/dev/null 2>&1 && ! command -v clang >/dev/null 2>&1; then
    printf "$(ak_word 'posix.setup.message_014')" "$AK_C_WARN" "$AK_C_RESET" >&2
    printf "$(ak_word 'posix.setup.message_015')" >&2
  fi
  ak_ensure_rust || ak_die "$(ak_word 'posix.setup.message_016' "$WHEEL_CACHE")" "$AK_EX_UNAVAILABLE"
}

step_deps() {
  # Verify pillar: if pyturso already imports in the venv, dependencies are satisfied, skip the
  # pip resolve and any pyturso rebuild.
  if "$VENV_PY" -c 'import turso' >/dev/null 2>&1; then
    printf "$(ak_word 'posix.setup.message_017')"
    return 0
  fi
  ak_assert_network_allowed "$(ak_word 'posix.setup.action.dependencies')"

  mkdir -p "$WHEEL_CACHE"
  # Optional prebuilt pyturso wheel (skips the Rust/C source build), mirroring Windows -PyTursoWheelUrl.
  if [ -n "$AK_PYTURSO_WHEEL_URL" ] && [ "$AK_NO_NETWORK" -eq 0 ]; then
    local wheel_url_path="${AK_PYTURSO_WHEEL_URL%%\?*}"
    wheel_url_path="${wheel_url_path%%\#*}"
    local wheel_name
    wheel_name="$(basename "$wheel_url_path")"
    case "$wheel_name" in *.whl) ;; *) ak_die "$(ak_word 'posix.setup.message_018')" "$AK_EX_USAGE" ;; esac
    # A transfer failure stays a warning (the build can still find a local wheel); a digest or shape
    # failure is fatal inside ak_download, because an unverified wheel must never reach pip.
    ak_download --sha256 "$AK_PYTURSO_WHEEL_SHA256" --shape zip --min-bytes 100000 \
      "$AK_PYTURSO_WHEEL_URL" "$WHEEL_CACHE/$wheel_name" \
      || printf "$(ak_word 'posix.setup.message_019')" >&2
  fi

  local find_links=() d
  for d in "$WHEEL_CACHE" "$TOOL_ROOT/wheels"; do
    [ -d "$d" ] && find_links+=(--find-links "$d")
  done

  local built_from_source=0
  if [ "$TOOL_RUST" -eq 1 ] && ! ak_have_pyturso_wheel; then
    # Toolchain selected and no local wheel -> compile from source; make sure cargo is reachable.
    built_from_source=1
    export CARGO_HOME="${CARGO_HOME:-$DEVROOT_RESOLVED/rust/.cargo}"
    ak_add_path_entry "$CARGO_HOME/bin"
    command -v cargo >/dev/null 2>&1 \
      || ak_die "$(ak_word 'posix.setup.message_020')" "$AK_EX_UNAVAILABLE"
  fi

  if [ "$TOOL_RUST" -eq 1 ]; then
    # Toolchain available: prefer a wheel, fall back to a source build.
    ak_run --note "Installing Agent Kaizen dependencies (Turso: prebuilt wheel if available, else source)." -- "$VENV_PY" -m pip install --prefer-binary "${find_links[@]}" -r "$TOOL_ROOT/requirements-kaizen.txt" \
      || ak_die "$(ak_word 'posix.setup.message_021')" "$AK_EX_SOFTWARE"
  else
    # No toolchain: wheel-only, so a missing wheel fails cleanly instead of half-starting a build.
    ak_run --note "Installing Agent Kaizen dependencies (Turso from its prebuilt wheel)." -- "$VENV_PY" -m pip install --only-binary=:all: "${find_links[@]}" -r "$TOOL_ROOT/requirements-kaizen.txt" \
      || ak_die "$(ak_word 'posix.setup.message_022' "$WHEEL_CACHE")" "$AK_EX_UNAVAILABLE"
  fi

  if [ "$built_from_source" -eq 1 ]; then
    local pyturso_version
    pyturso_version="$("$VENV_PY" -c 'from importlib.metadata import version; print(version("pyturso"))')" \
      || ak_die "$(ak_word 'posix.setup.message_023')" "$AK_EX_SOFTWARE"
    ak_run --note "Caching the built Turso wheel so later runs skip the toolchain." -- "$VENV_PY" -m pip wheel "pyturso==$pyturso_version" -w "$WHEEL_CACHE" \
      || printf "$(ak_word 'posix.setup.message_024')" >&2
  fi

  # Import smoke check: the real acceptance test for the native module.
  "$VENV_PY" -c 'import turso; import sys; print(sys.argv[1])' "$(ak_word posix.setup.turso_imported)" \
    || ak_die "$(ak_word 'posix.setup.message_025')" "$AK_EX_SOFTWARE"
}

step_skills() {
  local store="$DEVROOT_RESOLVED/SKILLS"
  mkdir -p "$store"
  if [ ! -f "$DEVROOT_RESOLVED/SKILLS/README.md" ]; then
    printf '# SKILLS store\n\nShared skill store for Agent Kaizen projects, populated by the installer. Add more later with setup/link-skills.sh.\n' > "$DEVROOT_RESOLVED/SKILLS/README.md"
  fi
  ak_install_skills "$TOOL_ROOT" "$VENV_PY" "$store"
}

step_workspace() {
  # Deterministically overwrite the workspace and launcher after validating names and escaping each output format.
  mkdir -p "$WS_DIR"
  {
    printf '{\n'
    printf '  "folders": [\n'
    printf '    { "name": "%s", "path": ".." },\n' "$(ak_json_escape "$WS_LABEL")"
    printf '    { "name": "SKILLS", "path": "../../SKILLS" }\n'
    printf '  ],\n'
    printf '  "settings": {\n'
    printf '    "python.defaultInterpreterPath": "${workspaceFolder:%s}/../Python/venvs/kaizen/bin/python",\n' "$(ak_json_escape "$WS_LABEL")"
    printf '    "python.terminal.activateEnvironment": false,\n'
    printf '    "files.exclude": { "**/__pycache__": true },\n'
    printf '    "search.exclude": { "**/__pycache__": true }\n'
    printf '  }\n'
    printf '}\n'
  } > "$WS_FILE"
  printf "$(ak_word 'posix.setup.message_035')" "$WS_FILE"
  # Convenience launcher (parity with the duplication flow + the Windows installer): open the
  # workspace in a new VS Code window. On native Linux `code` opens locally; over Remote-WSL open
  # from the Windows side with `code --remote wsl+<distro> <workspace>`.
  local launcher="$TOOL_ROOT/open-${PROJECT_NAME}-vscode.sh"
  { printf '#!/usr/bin/env bash\nexec code -n '; ak_shell_quote "$WS_FILE"; printf ' "$@"\n'; } > "$launcher"
  chmod +x "$launcher"
  printf "$(ak_word 'posix.setup.message_037')" "$launcher"
}

step_db() {
  ak_run --note "Initializing/checking the local Kaizen DB." -- "$VENV_PY" "$TOOL_ROOT/kaizen.py" manage database reconcile --output_json
}

step_summary() {
  printf "$(ak_word 'posix.setup.message_038')"
  printf '  DEVROOT : %s\n' "$DEVROOT_RESOLVED"
  printf "$(ak_word 'posix.setup.message_040')" "$TOOL_ROOT"
  printf "$(ak_word 'posix.setup.message_041')" "$VENV"
  printf "$(ak_word 'posix.setup.message_042')" "$WS_FILE"
  printf "$(ak_word 'posix.setup.message_043')" "$DEVROOT_RESOLVED"
}

ak_run_step preflight 'Validate git, Python 3.12+, and setup roots' step_preflight
ak_run_step venv 'Create or validate shared Python venv' step_venv
ak_run_step rust 'Ensure Rust toolchain for building pyturso' step_rust
ak_run_step deps 'Install pinned Agent Kaizen dependencies' step_deps
ak_run_step skills 'Select and install Agent Kaizen skills' step_skills
ak_run_step workspace 'Generate VS Code workspace' step_workspace
ak_run_step db 'Initialize local Kaizen DB' step_db
ak_run_step summary 'Print completion summary' step_summary
