#!/usr/bin/env bash
# Guided install of ComfyUI as a DEVROOT sibling for Agent Kaizen's ComfyUI backend.
set -euo pipefail

# Read presentation data before argument diagnostics or installation effects.
AK_LANGUAGE_LOADER="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/installer-language.sh"
if [ ! -f "$AK_LANGUAGE_LOADER" ] || [ -L "$AK_LANGUAGE_LOADER" ]; then
  printf '%s\n' 'Setup language data is unavailable or invalid. Keep the complete setup/languages folder with the installer. / Los datos de idioma de instalación no están disponibles o no son válidos. Conserve la carpeta setup/languages completa junto al instalador.' >&2
  exit 78
fi
. "$AK_LANGUAGE_LOADER"
if ! ak_language_select_arguments '--cuda-index --devroot --ejecutable-python --emit-plan-json --emitir-plan-json --indice-cuda --python-exe --raiz-desarrollo --repo --repositorio' "$@"; then
  printf '%s\n' 'Setup language data is unavailable or invalid. Keep the complete setup/languages folder with the installer. / Los datos de idioma de instalación no están disponibles o no son válidos. Conserve la carpeta setup/languages completa junto al instalador.' >&2
  exit 78
fi
set -- ${AK_LANGUAGE_ARGUMENTS[@]+"${AK_LANGUAGE_ARGUMENTS[@]}"}


GPU=0
CUDA_INDEX="https://download.pytorch.org/whl/cu121"
REPO_URL="https://github.com/comfyanonymous/ComfyUI.git"
DEVROOT_ARG=""
PYTHON_EXE=""
LIST_STEPS=0
EMIT_PLAN_JSON=""

usage() { printf '%s\n' "$(ak_word 'posix.entry.install_comfyui.help')"; }

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help|--ayuda) usage; exit 0 ;;
    --gpu) GPU=1 ;;
    --devroot|--raiz-desarrollo) DEVROOT_ARG="${2:-}"; shift ;;
    --python-exe|--ejecutable-python) PYTHON_EXE="${2:-}"; shift ;;
    --cuda-index|--indice-cuda) CUDA_INDEX="${2:-}"; shift ;;
    --repo|--repositorio) REPO_URL="${2:-}"; shift ;;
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
    *) printf "$(ak_word 'optional.bash.install_comfyui.message_001')" "$1" >&2; exit 2 ;;
  esac
  shift
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOL_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
if [ "$LIST_STEPS" -eq 1 ]; then AK_PLAN_ONLY=1; fi
# installer-common.sh defaults preserve the safety selectors parsed above.
# shellcheck source=setup/installer-common.sh
source "$SCRIPT_DIR/installer-common.sh"

DEVROOT_RESOLVED="$(ak_resolve_devroot "$DEVROOT_ARG" "$TOOL_ROOT")"
AK_LANGUAGE_STEP_IDS=('preflight' 'clone' 'venv' 'torch' 'deps' 'summary')
AK_LANGUAGE_STEP_KEYS=('posix.step.comfyui.preflight' 'posix.step.comfyui.clone' 'posix.step.comfyui.venv' 'posix.step.comfyui.torch' 'posix.step.comfyui.deps' 'posix.step.comfyui.summary')
AK_LANGUAGE_NAME_KEY='posix.heading.comfyui'
ak_init "Agent Kaizen ComfyUI installer" "$TOOL_ROOT" "$DEVROOT_RESOLVED" \
  "$(ak_step_obj preflight 'Resolve DEVROOT, Python, Git, and target paths')" \
  "$(ak_step_obj clone 'Clone or validate ComfyUI repository')" \
  "$(ak_step_obj venv 'Create ComfyUI virtual environment')" \
  "$(ak_step_obj torch 'Install CPU or CUDA torch packages')" \
  "$(ak_step_obj deps 'Install ComfyUI requirements')" \
  "$(ak_step_obj summary 'Print start and verification commands')"

if [ "$LIST_STEPS" -eq 1 ] || [ "$AK_PLAN_ONLY" -eq 1 ]; then
  ak_show_plan
  [ -z "$EMIT_PLAN_JSON" ] || ak_write_plan_json "$EMIT_PLAN_JSON"
  exit 0
fi
[ "$AK_SELF_TEST" -eq 0 ] || ak_show_plan

TARGET="$DEVROOT_RESOLVED/ComfyUI"
VENV="$TARGET/.venv"
VENV_PY="$VENV/bin/python"
PYTHON=""
GIT=""

step_preflight() {
  PYTHON="$(ak_resolve_python "$PYTHON_EXE" "$DEVROOT_RESOLVED")"
  [ -n "$PYTHON" ] || ak_die "$(ak_word 'optional.bash.install_comfyui.message_002')"
  GIT="$(command -v git || true)"
  [ -n "$GIT" ] || ak_die "$(ak_word 'optional.bash.install_comfyui.message_003')"
  if [ "$GPU" -eq 0 ] && command -v nvidia-smi >/dev/null 2>&1; then
    printf "$(ak_word 'optional.bash.install_comfyui.message_004')" >&2
  elif [ "$GPU" -eq 1 ] && ! command -v nvidia-smi >/dev/null 2>&1; then
    printf "$(ak_word 'optional.bash.install_comfyui.message_005')" >&2
  fi
  printf 'DEVROOT: %s\n' "$DEVROOT_RESOLVED"
  printf "$(ak_word 'optional.bash.install_comfyui.message_007')" "$TARGET"
  printf 'Python: %s\n' "$PYTHON"
}

step_clone() {
  if [ -f "$TARGET/main.py" ]; then
    printf "$(ak_word 'optional.bash.install_comfyui.message_009')" "$TARGET"
  else
    ak_assert_network_allowed "$REPO_URL"
    ak_run --note "Git is cloning ComfyUI repository data; network speed controls the duration." -- "$GIT" clone --depth 1 "$REPO_URL" "$TARGET"
  fi
}

step_venv() {
  if [ ! -x "$VENV_PY" ]; then
    ak_run --note "Creating the ComfyUI Python virtual environment." -- "$PYTHON" -m venv "$VENV"
  else
    printf "$(ak_word 'optional.bash.install_comfyui.message_010')" "$VENV"
  fi
  ak_assert_network_allowed "$(ak_word 'optional.bash.install_comfyui.action.pip')"
  ak_run --note "Upgrading pip inside the ComfyUI venv." -- "$VENV_PY" -m pip install --upgrade pip
}

step_torch() {
  ak_assert_network_allowed "$(ak_word 'optional.bash.install_comfyui.action.torch')"
  if [ "$GPU" -eq 1 ]; then
    ak_run --note "Installing CUDA torch packages from $CUDA_INDEX." -- "$VENV_PY" -m pip install torch torchvision torchaudio --index-url "$CUDA_INDEX"
  else
    ak_run --note "Installing CPU torch packages." -- "$VENV_PY" -m pip install torch torchvision torchaudio
  fi
}

step_deps() {
  [ -f "$TARGET/requirements.txt" ] || ak_die "$(ak_word 'optional.bash.install_comfyui.message_011' "$TARGET")"
  ak_assert_network_allowed "$(ak_word 'optional.bash.install_comfyui.action.requirements')"
  ak_run --note "Installing ComfyUI requirements; pip output is logged and tailed while this runs." -- "$VENV_PY" -m pip install -r "$TARGET/requirements.txt"
}

step_summary() {
  printf "$(ak_word 'optional.bash.install_comfyui.message_012')"
  printf "$(ak_word 'optional.bash.install_comfyui.message_013')" "$TARGET"
  printf "$(ak_word 'optional.bash.install_comfyui.message_014')" "$VENV_PY" "$TARGET"
  printf "$(ak_word 'optional.bash.install_comfyui.message_015')"
  printf "$(ak_word 'optional.bash.install_comfyui.message_016')"
}

ak_run_step preflight 'Resolve DEVROOT, Python, Git, and target paths' step_preflight
ak_run_step clone 'Clone or validate ComfyUI repository' step_clone
ak_run_step venv 'Create ComfyUI virtual environment' step_venv
ak_run_step torch 'Install CPU or CUDA torch packages' step_torch
ak_run_step deps 'Install ComfyUI requirements' step_deps
ak_run_step summary 'Print start and verification commands' step_summary
