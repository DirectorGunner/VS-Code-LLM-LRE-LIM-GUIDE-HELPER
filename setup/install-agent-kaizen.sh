#!/usr/bin/env bash
# Linux/macOS entry point for the Agent Kaizen setup bundle.
set -euo pipefail
# Keep apt/dpkg from opening interactive prompts (e.g. tzdata) on a bare machine.
export DEBIAN_FRONTEND=noninteractive

REPO_URL="${AK_REPO_SOURCE:-https://github.com/LevyBytes/agent-kaizen.git}"
# Project folder + workspace name (default agent-kaizen); --project-name or AK_PROJECT_NAME overrides.
REPO_NAME="${AK_PROJECT_NAME:-agent-kaizen}"
# Track whether the name was set explicitly (flag/env) so a fresh install only PROMPTS when it wasn't.
AK_NAME_EXPLICIT=0
[ -n "${AK_PROJECT_NAME:-}" ] && AK_NAME_EXPLICIT=1
REF="${AK_REF:-}"
DEVROOT_ARG=""
LIST_STEPS=0
EMIT_PLAN_JSON=""
AK_PLAN_ONLY=0
AK_SELF_TEST=0
AK_NO_PROGRESS=0
AK_NO_NETWORK=0
AK_NO_EXTERNAL=0
AK_NO_USER_ENV=0
AK_ASSUME_YES=0
AK_NO_INPUT=0
# Optional-dependency selection (empty = ask interactively; 0/1 = explicit via --with-*/env).
AK_NO_DEV_TOOLS="${AK_NO_DEV_TOOLS:-0}"
AK_WITH_RUST="${AK_WITH_RUST:-}"
AK_WITH_NODE="${AK_WITH_NODE:-}"
AK_WITH_CMAKE="${AK_WITH_CMAKE:-}"
# Provider runtime selection is independent of the optional developer-tool menu. The approved
# environment form is normalized after argv parsing so the CLI flag has higher precedence.
AK_WITH_CLAUDE_RUNTIME="${AK_WITH_CLAUDE_RUNTIME:-0}"
TOOL_RUST=0
TOOL_NODE=0
TOOL_CMAKE=0
# In-installer duplication: make a NEW project from an existing agent-kaizen (shared engine + venv,
# own DB). Empty = off; --duplicate NAME (or interactive offer when an existing project is detected).
AK_DUPLICATE="${AK_DUPLICATE:-}"
AK_NEW_VENV="${AK_NEW_VENV:-}"
if [ "${AK_EXTENSION_MODE+x}" = x ]; then AK_EXTENSION_MODE_EXPLICIT=1; else AK_EXTENSION_MODE_EXPLICIT=0; fi
AK_EXTENSION_MODE="${AK_EXTENSION_MODE:-link}"
AK_EXTENSION_ID="${AK_EXTENSION_ID:-}"
AK_EXTENSION_DISPLAY_NAME="${AK_EXTENSION_DISPLAY_NAME:-}"
AK_SOURCE_PROJECT=""
DUP_VENV=""
AK_PROJECT_STATE=""
AK_EXTENSION_STATE=""
AK_DUP_ACTION=""
AK_DUP_REASON=""
AK_EXISTING_EXTENSION_ID=""
AK_EXISTING_EXTENSION_DISPLAY_NAME=""
AK_COLLISION_AUTHORITY=""
AK_DUP_PROJECT_WARM=0
LOG_ROOT=""
COMMAND_COUNTER=0
CURRENT_STEP=0
CURRENT_STEP_NAME=""
STEPS=(
  "preflight|Resolve DEVROOT and installer mode"
  "toolselect|Choose optional dependencies to install"
  "prereqs|Install or validate git and Python 3.12+"
  "devtools|Install selected optional dev tools"
  "devroot|Create DEVROOT folder"
  "clone|Clone or update the Agent Kaizen repository"
  "handoff|Run the repo-local setup engine"
)

usage() {
  cat <<'USAGE'
Usage:
  bash install-agent-kaizen.sh [DEVROOT] [options]

Options:
  --devroot DIR              parent dev folder (default: $DEVROOT, else $HOME/dev)
  --ref REF                  git tag/ref to install (default: $AK_REF, else main)
  --repo-source URL_OR_PATH  clone source (default: $AK_REPO_SOURCE, else GitHub)
  --project-name NAME        project folder + workspace name (default: agent-kaizen)
  --duplicate NAME           make a new project from an existing agent-kaizen (shared engine + venv, own DB)
  --new-venv NAME            with --duplicate: create a separate venv instead of sharing kaizen
  --extension-mode MODE      duplicate extension ownership: link or copy (default: link)
  --extension-id ID          required unique publisher.name for copied extension mode
  --extension-display-name N required unique display name for copied extension mode
  --list-steps               show the step plan and exit
  --emit-plan-json PATH      write a plan snapshot
  --plan-only                show the plan without installers, downloads, clone, or setup
  --self-test                validate the installer shape without external actions
  --no-progress              disable live progress lines
  --no-network               block package installs, downloads, pulls, and clones
  --no-external-actions      block external commands
  --no-user-env-writes       block user environment writes in repo-local setup
  --assume-yes               skip confirmation prompts
  --no-input                 never prompt; fail fast if input is required
  --no-dev-tools             skip the optional-dependency menu (install the core only)
  --with-rust                install Rust + C build toolchain (to build Turso from source)
  --with-node                install Node.js
  --with-cmake               install CMake
  --with-claude-runtime      install the pinned Claude subscription provider runtime (requires DEVROOT-local Node)
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    --devroot) DEVROOT_ARG="${2:-}"; shift ;;
    --ref) REF="${2:-}"; shift ;;
    --repo-source) REPO_URL="${2:-}"; shift ;;
    --project-name) REPO_NAME="${2:-}"; AK_NAME_EXPLICIT=1; shift ;;
    --duplicate) AK_DUPLICATE="${2:-}"; shift ;;
    --new-venv) AK_NEW_VENV="${2:-}"; shift ;;
    --extension-mode) AK_EXTENSION_MODE="${2:-}"; AK_EXTENSION_MODE_EXPLICIT=1; shift ;;
    --extension-id) AK_EXTENSION_ID="${2:-}"; shift ;;
    --extension-display-name) AK_EXTENSION_DISPLAY_NAME="${2:-}"; shift ;;
    --list-steps) LIST_STEPS=1 ;;
    --emit-plan-json) EMIT_PLAN_JSON="${2:-}"; shift ;;
    --plan-only) AK_PLAN_ONLY=1 ;;
    --self-test) AK_SELF_TEST=1 ;;
    --no-progress) AK_NO_PROGRESS=1 ;;
    --no-network) AK_NO_NETWORK=1 ;;
    --no-external-actions) AK_NO_EXTERNAL=1 ;;
    --no-user-env-writes) AK_NO_USER_ENV=1 ;;
    --assume-yes) AK_ASSUME_YES=1 ;;
    --no-input) AK_NO_INPUT=1 ;;
    --no-dev-tools) AK_NO_DEV_TOOLS=1 ;;
    --with-rust) AK_WITH_RUST=1 ;;
    --with-node) AK_WITH_NODE=1 ;;
    --with-cmake) AK_WITH_CMAKE=1 ;;
    --with-claude-runtime) AK_WITH_CLAUDE_RUNTIME=1 ;;
    -h|--help) usage; exit 0 ;;
    -* ) printf 'unknown arg: %s\n' "$1" >&2; usage >&2; exit 64 ;;
    * ) if [ -z "$DEVROOT_ARG" ]; then DEVROOT_ARG="$1"; else printf 'unexpected arg: %s\n' "$1" >&2; exit 64; fi ;;
  esac
  shift
done

DEVROOT_ENV="${DEVROOT:-}"
DEVROOT="${DEVROOT_ARG:-${DEVROOT_ENV:-$HOME/dev}}"
DEVROOT_DEFAULTED=0
[ -n "$DEVROOT_ARG" ] || [ -n "$DEVROOT_ENV" ] || DEVROOT_DEFAULTED=1

validate_devroot() {
  case "$1" in
    ""|"/"|/usr|/usr/*|/bin|/sbin|/lib|/lib/*|/etc|/etc/*|/var|/var/*|/boot|/boot/*|/sys|/sys/*|/proc|/proc/*|/dev|/dev/*)
      die "refusing to use a protected system path as DEVROOT: $1" 64 ;;
  esac
}

# Confirm a defaulted DEVROOT interactively; otherwise state the default plainly (not a silent fallback).
if [ "$DEVROOT_DEFAULTED" -eq 1 ]; then
  if [ "$AK_NO_INPUT" -eq 0 ] && [ "$AK_ASSUME_YES" -eq 0 ] && [ -t 0 ]; then
    printf 'DEVROOT not specified. Install under [%s]? Enter a path or press Enter to accept: ' "$DEVROOT" >&2
    read -r _ak_reply || _ak_reply=""
    [ -z "$_ak_reply" ] || DEVROOT="$_ak_reply"
  else
    printf 'DEVROOT not specified; defaulting to %s (pass --devroot to change).\n' "$DEVROOT" >&2
  fi
fi
validate_devroot "$DEVROOT"
LOG_ROOT="$DEVROOT/agent-kaizen-setup/logs"

# Escape backslashes and quotes for installer-controlled JSON string values; callers reject unsafe path/name control characters.
json_escape() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'; }
have() { command -v "$1" >/dev/null 2>&1; }
have_cc() { have cc || have gcc || have clang; }
die() { printf 'ERROR: %s\n' "$1" >&2; exit "${2:-1}"; }

normalize_bool() {
  # Approved setup booleans are deliberately explicit; typos fail instead of silently enabling.
  case "$2" in
    1|true|enabled) printf '1' ;;
    0|false|disabled|"") printf '0' ;;
    *) die "invalid $1 boolean '$2' (expected 1/true/enabled or 0/false/disabled)" 64 ;;
  esac
}
AK_WITH_CLAUDE_RUNTIME="$(normalize_bool AK_WITH_CLAUDE_RUNTIME "$AK_WITH_CLAUDE_RUNTIME")"

# The project name becomes a folder + workspace-file name; keep it to safe path/JSON characters.
case "$REPO_NAME" in
  *[!A-Za-z0-9._-]*|""|.|..) die "invalid --project-name (letters, digits, '.', '-', '_' only): '$REPO_NAME'" 64 ;;
esac
# --duplicate / --new-venv names (when set) share the same safe folder/JSON rule.
for _ak_nm in "$AK_DUPLICATE" "$AK_NEW_VENV"; do
  [ -z "$_ak_nm" ] && continue
  case "$_ak_nm" in
    *[!A-Za-z0-9._-]*|.|..) die "invalid name (letters, digits, '.', '-', '_' only): '$_ak_nm'" 64 ;;
  esac
done
case "$AK_EXTENSION_MODE" in link|copy) : ;; *) die "invalid --extension-mode (expected link or copy): '$AK_EXTENSION_MODE'" 64 ;; esac


# __AK_FUNCTION_MODULES_BEGIN__
AK_INSTALLER_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
  # shellcheck source=install-agent-kaizen-posix/core.sh
  . "$AK_INSTALLER_DIR/install-agent-kaizen-posix/core.sh"
  # shellcheck source=install-agent-kaizen-posix/repository.sh
  . "$AK_INSTALLER_DIR/install-agent-kaizen-posix/repository.sh"
  # shellcheck source=install-agent-kaizen-posix/duplication_state.sh
  . "$AK_INSTALLER_DIR/install-agent-kaizen-posix/duplication_state.sh"
  # shellcheck source=install-agent-kaizen-posix/duplication_apply.sh
  . "$AK_INSTALLER_DIR/install-agent-kaizen-posix/duplication_apply.sh"
# __AK_FUNCTION_MODULES_END__

# Resolve project mode and the read-only duplicate state before any plan output or setup step.
maybe_offer_duplication
if [ -n "$AK_DUPLICATE" ]; then set_dup_steps; resolve_duplication_plan; fi
if [ "$LIST_STEPS" -eq 1 ] || [ "$AK_PLAN_ONLY" -eq 1 ]; then
  show_plan
  [ -z "$EMIT_PLAN_JSON" ] || write_plan_json "$EMIT_PLAN_JSON"
  exit 0
fi
[ "$AK_SELF_TEST" -eq 0 ] || show_plan

fail_report() {
  local rc="${1:-1}"
  printf '\nAgent Kaizen installer failed (exit %s).\n' "$rc" >&2
  if [ -n "$CURRENT_STEP_NAME" ]; then printf '  Step : %d/%d %s\n' "$CURRENT_STEP" "${#STEPS[@]}" "$CURRENT_STEP_NAME" >&2; fi
  if [ -d "$LOG_ROOT" ]; then printf '  Logs : %s\n' "$LOG_ROOT" >&2; fi
  printf '  Rerun is safe; completed steps are detected and reused.\n' >&2
}
trap 'fail_report "$?"' ERR

if [ -n "$AK_DUPLICATE" ]; then
  confirm_duplication_plan
  set_dup_steps
  run_step preflight "Resolve DEVROOT and source project" step_dup_preflight
  run_step prereqs "Validate git and Python 3.12+" step_prereqs
  run_step create "Create the new project (link engine, copy customizable files)" step_dup_create
  run_step venv "Select or create the Python venv" step_dup_venv
  run_step extension "Apply linked or copied extension ownership" step_dup_extension
  run_step wrapper "Write the project wrapper" step_dup_wrapper
  run_step db "Initialize the new project's Kaizen DB" step_dup_db
  run_step skills "Select and link skills" step_dup_skills
  run_step workspace "Generate VS Code workspace and launcher" step_dup_workspace
  run_step summary "Print completion summary" step_dup_summary
else
  run_step preflight "Resolve DEVROOT and installer mode" step_preflight
  run_step toolselect "Choose optional dependencies to install" select_dev_tools
  run_step prereqs "Install or validate git and Python 3.12+" step_prereqs
  run_step devtools "Install selected optional dev tools" install_optional_tools
  run_step devroot "Create DEVROOT folder" step_devroot
  run_step clone "Clone or update the Agent Kaizen repository" step_clone
  run_step handoff "Run the repo-local setup engine" step_handoff
fi
