#!/usr/bin/env bash
# Install the OPT-IN PyTorch extra (sentence-transformers embeddings).
# Usage: install-pytorch.sh [--cpu] [--cuda-index URL] [--devroot PATH] [--python-exe PATH]
#        install-pytorch.sh --list-steps|--plan-only|--self-test [--emit-plan-json PATH]
# Safety selectors: --no-network --no-external-actions --no-user-env-writes --assume-yes --no-input --no-progress.
# --no-user-env-writes, --assume-yes, and --no-input are accepted for cross-installer parity; this script has no persistence or prompt path.
# CUDA is the default; cu121 is a conservative compatibility index and may be overridden for newer GPUs.
set -euo pipefail

# Read presentation data before argument diagnostics or installation effects.
AK_LANGUAGE_LOADER="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/installer-language.sh"
if [ ! -f "$AK_LANGUAGE_LOADER" ] || [ -L "$AK_LANGUAGE_LOADER" ]; then
  printf '%s\n' 'Setup language data is unavailable or invalid. Keep the complete setup/languages folder with the installer. / Los datos de idioma de instalación no están disponibles o no son válidos. Conserve la carpeta setup/languages completa junto al instalador.' >&2
  exit 78
fi
. "$AK_LANGUAGE_LOADER"
if ! ak_language_select_arguments '--cuda-index --devroot --ejecutable-python --emit-plan-json --emitir-plan-json --indice-cuda --python-exe --raiz-desarrollo' "$@"; then
  printf '%s\n' 'Setup language data is unavailable or invalid. Keep the complete setup/languages folder with the installer. / Los datos de idioma de instalación no están disponibles o no son válidos. Conserve la carpeta setup/languages completa junto al instalador.' >&2
  exit 78
fi
set -- ${AK_LANGUAGE_ARGUMENTS[@]+"${AK_LANGUAGE_ARGUMENTS[@]}"}


CPU=0
CUDA_INDEX="https://download.pytorch.org/whl/cu121"
DEVROOT_ARG=""
PYTHON_EXE=""
LIST_STEPS=0
EMIT_PLAN_JSON=""

usage() { printf '%s\n' "$(ak_word 'posix.entry.install_pytorch.help')"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --cpu) CPU=1 ;;
    --cuda-index|--indice-cuda) [ $# -ge 2 ] || { printf '%s\n' "$(ak_word 'posix.entry.install_pytorch.required.cuda_index')" >&2; exit 2; }; CUDA_INDEX="$2"; shift 2; continue ;;
    --devroot|--raiz-desarrollo) [ $# -ge 2 ] || { printf '%s\n' "$(ak_word 'posix.entry.install_pytorch.required.devroot')" >&2; exit 2; }; DEVROOT_ARG="$2"; shift 2; continue ;;
    --python-exe|--ejecutable-python) [ $# -ge 2 ] || { printf '%s\n' "$(ak_word 'posix.entry.install_pytorch.required.python_exe')" >&2; exit 2; }; PYTHON_EXE="$2"; shift 2; continue ;;
    --list-steps|--listar-pasos) LIST_STEPS=1 ;;
    --emit-plan-json|--emitir-plan-json) [ $# -ge 2 ] || { printf '%s\n' "$(ak_word 'posix.entry.install_pytorch.required.emit_plan_json')" >&2; exit 2; }; EMIT_PLAN_JSON="$2"; shift 2; continue ;;
    --plan-only|--solo-plan) AK_PLAN_ONLY=1 ;;
    --self-test|--autoprueba) AK_SELF_TEST=1 ;;
    --no-progress|--sin-progreso) AK_NO_PROGRESS=1 ;;
    --no-network|--sin-red) AK_NO_NETWORK=1 ;;
    --no-external-actions|--sin-acciones-externas) AK_NO_EXTERNAL=1 ;;
    --no-user-env-writes|--sin-escrituras-entorno-usuario) AK_NO_USER_ENV=1 ;;
    --assume-yes|--asumir-si) AK_ASSUME_YES=1 ;;
    --no-input|--sin-entrada) AK_NO_INPUT=1 ;;
    -h|--help|--ayuda) usage; exit 0 ;;
    *) printf "$(ak_word 'optional.bash.install_pytorch.message_001')" "$1" >&2; exit 2 ;;
  esac
  shift
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOL_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
if [ "$LIST_STEPS" -eq 1 ]; then AK_PLAN_ONLY=1; fi
# shellcheck source=setup/installer-common.sh
source "$SCRIPT_DIR/installer-common.sh"

DEVROOT_RESOLVED="$(ak_resolve_devroot "$DEVROOT_ARG" "$TOOL_ROOT")"
AK_LANGUAGE_STEP_IDS=('preflight' 'torch' 'extra' 'summary')
AK_LANGUAGE_STEP_KEYS=('posix.step.pytorch.preflight' 'posix.step.pytorch.torch' 'posix.step.pytorch.extra' 'posix.step.pytorch.summary')
AK_LANGUAGE_NAME_KEY='posix.heading.pytorch'
ak_init "Agent Kaizen PyTorch extra installer" "$TOOL_ROOT" "$DEVROOT_RESOLVED" \
  "$(ak_step_obj preflight 'Resolve DEVROOT, Python, and model cache')" \
  "$(ak_step_obj torch 'Install or validate torch wheel')" \
  "$(ak_step_obj extra 'Install Agent Kaizen PyTorch extra')" \
  "$(ak_step_obj summary 'Print backend environment and verification command')"

if [ "$AK_PLAN_ONLY" -eq 1 ]; then
  ak_show_plan
  [ -z "$EMIT_PLAN_JSON" ] || ak_write_plan_json "$EMIT_PLAN_JSON"
  exit 0
fi
if [ "$AK_SELF_TEST" -ne 0 ]; then
  ak_show_plan
  [ -z "$EMIT_PLAN_JSON" ] || ak_write_plan_json "$EMIT_PLAN_JSON"
fi

CACHE="${DEVMODELS1:-}"
PYTHON=""

# Resolve the required shared interpreter (or explicit override), then create the process-scoped HF cache.
step_preflight() {
  if [ -z "$CACHE" ]; then
    printf "$(ak_word 'optional.bash.install_pytorch.message_002')" >&2
    exit 2
  fi
  if [ ! -d "$CACHE" ]; then ak_assert_external_allowed "$(ak_word 'optional.bash.install_pytorch.action.cache' "$CACHE")"; fi
  mkdir -p "$CACHE"
  export HF_HOME="$CACHE"
  if [ -n "$PYTHON_EXE" ]; then
    PYTHON="$(ak_resolve_python "$PYTHON_EXE" "$DEVROOT_RESOLVED")"
  else
    PYTHON="$DEVROOT_RESOLVED/Python/venvs/kaizen/bin/python"
    [ -x "$PYTHON" ] || ak_die "$(ak_word 'optional.bash.install_pytorch.message_003' "$PYTHON")" "$AK_EX_UNAVAILABLE"
  fi
  printf "$(ak_word 'optional.bash.install_pytorch.message_004')" "$PYTHON"
  printf "$(ak_word 'optional.bash.install_pytorch.message_005')" "$CACHE"
}

# Install CUDA torch from --cuda-index by default, or CPU-only torch when --cpu is set.
step_torch() {
  ak_assert_network_allowed "$(ak_word 'optional.bash.install_pytorch.action.torch')"
  if [ "$CPU" -eq 1 ]; then
    ak_run --note "Installing CPU-only torch (selected via --cpu); pip output is logged and tailed while this runs." -- "$PYTHON" -m pip install torch
  else
    ak_run --note "Installing CUDA torch (GPU-first default) from $CUDA_INDEX." -- "$PYTHON" -m pip install torch --index-url "$CUDA_INDEX"
  fi
}

# Install the pinned sentence-transformers extra after validating its requirements file.
step_extra() {
  [ -f "$TOOL_ROOT/requirements-pytorch.txt" ] || ak_die "$(ak_word 'optional.bash.install_pytorch.message_006' "$TOOL_ROOT")"
  ak_assert_network_allowed "$(ak_word 'optional.bash.install_pytorch.action.requirements')"
  ak_run --note "Installing sentence-transformers and pinned PyTorch extra dependencies." -- "$PYTHON" -m pip install -r "$TOOL_ROOT/requirements-pytorch.txt"
}

# Print copy-ready current-shell exports and the model probe verification command.
step_summary() {
  printf "$(ak_word 'optional.bash.install_pytorch.message_007')"
  printf '  export HF_HOME="%s"\n' "$CACHE"
  printf '  export KAIZEN_EMBED_BACKEND=sentence-transformers\n'
  printf '  export KAIZEN_EMBED_MODEL=codefuse-ai/F2LLM-v2-1.7B\n'
  printf "$(ak_word 'optional.bash.install_pytorch.message_011')" "$PYTHON" "$TOOL_ROOT"
}

ak_run_step preflight 'Resolve DEVROOT, Python, and model cache' step_preflight
ak_run_step torch 'Install or validate torch wheel' step_torch
ak_run_step extra 'Install Agent Kaizen PyTorch extra' step_extra
ak_run_step summary 'Print backend environment and verification command' step_summary
