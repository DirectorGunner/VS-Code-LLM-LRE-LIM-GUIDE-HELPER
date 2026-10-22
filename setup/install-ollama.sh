#!/usr/bin/env bash
# Light setup for the Ollama model backend.
set -euo pipefail

# Read presentation data before argument diagnostics or installation effects.
AK_LANGUAGE_LOADER="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/installer-language.sh"
if [ ! -f "$AK_LANGUAGE_LOADER" ] || [ -L "$AK_LANGUAGE_LOADER" ]; then
  printf '%s\n' 'Setup language data is unavailable or invalid. Keep the complete setup/languages folder with the installer. / Los datos de idioma de instalación no están disponibles o no son válidos. Conserve la carpeta setup/languages completa junto al instalador.' >&2
  exit 78
fi
. "$AK_LANGUAGE_LOADER"
if ! ak_language_select_arguments '--chat-model --devroot --embed-model --emit-plan-json --emitir-plan-json --modelo-chat --modelo-embeddings --raiz-desarrollo' "$@"; then
  printf '%s\n' 'Setup language data is unavailable or invalid. Keep the complete setup/languages folder with the installer. / Los datos de idioma de instalación no están disponibles o no son válidos. Conserve la carpeta setup/languages completa junto al instalador.' >&2
  exit 78
fi
set -- ${AK_LANGUAGE_ARGUMENTS[@]+"${AK_LANGUAGE_ARGUMENTS[@]}"}


EMBED_MODEL="hf.co/mradermacher/KaLM-embedding-multilingual-mini-instruct-v2.5-GGUF:Q8_0"
CHAT_MODEL="hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M"
DEVROOT_ARG=""
LIST_STEPS=0
EMIT_PLAN_JSON=""

usage() { printf '%s\n' "$(ak_word 'posix.entry.install_ollama.help')"; }

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help|--ayuda) usage; exit 0 ;;
    --embed-model|--modelo-embeddings) EMBED_MODEL="${2:-}"; shift ;;
    --chat-model|--modelo-chat) CHAT_MODEL="${2:-}"; shift ;;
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
    *) printf "$(ak_word 'optional.bash.install_ollama.message_001')" "$1" >&2; exit 2 ;;
  esac
  shift
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOL_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
if [ "$LIST_STEPS" -eq 1 ]; then AK_PLAN_ONLY=1; fi
# shellcheck source=setup/installer-common.sh
source "$SCRIPT_DIR/installer-common.sh"

DEVROOT_RESOLVED="$(ak_resolve_devroot "$DEVROOT_ARG" "$TOOL_ROOT")"
AK_LANGUAGE_STEP_IDS=('preflight' 'embed' 'chat' 'summary')
AK_LANGUAGE_STEP_KEYS=('posix.step.ollama.preflight' 'posix.step.ollama.embed' 'posix.step.ollama.chat' 'posix.step.ollama.summary')
AK_LANGUAGE_NAME_KEY='posix.heading.ollama'
ak_init "Agent Kaizen Ollama backend installer" "$TOOL_ROOT" "$DEVROOT_RESOLVED" \
  "$(ak_step_obj preflight 'Resolve DEVROOT, model store, and ollama command')" \
  "$(ak_step_obj embed 'Pull embedding model')" \
  "$(ak_step_obj chat 'Pull chat model')" \
  "$(ak_step_obj summary 'Print backend environment and verification command')"

if [ "$LIST_STEPS" -eq 1 ] || [ "$AK_PLAN_ONLY" -eq 1 ]; then
  ak_show_plan
  [ -z "$EMIT_PLAN_JSON" ] || ak_write_plan_json "$EMIT_PLAN_JSON"
  exit 0
fi
[ "$AK_SELF_TEST" -eq 0 ] || ak_show_plan

MODELS="$DEVROOT_RESOLVED/Ollama/models"
OLLAMA=""

step_preflight() {
  if [ ! -d "$MODELS" ]; then ak_assert_external_allowed "$(ak_word 'optional.bash.install_ollama.action.store' "$MODELS")"; fi
  mkdir -p "$MODELS"
  export OLLAMA_MODELS="$MODELS"
  OLLAMA="$(command -v ollama || true)"
  [ -n "$OLLAMA" ] || ak_die "$(ak_word 'optional.bash.install_ollama.message_002')"
  printf "$(ak_word 'optional.bash.install_ollama.message_003')" "$MODELS"
  printf 'Ollama: %s\n' "$OLLAMA"
}

step_embed() {
  ak_assert_network_allowed "$EMBED_MODEL"
  ak_run --note "Ollama is downloading/verifying model data for $EMBED_MODEL." -- "$OLLAMA" pull "$EMBED_MODEL"
}

step_chat() {
  ak_assert_network_allowed "$CHAT_MODEL"
  ak_run --note "Ollama is downloading/verifying model data for $CHAT_MODEL." -- "$OLLAMA" pull "$CHAT_MODEL"
}

step_summary() {
  printf "$(ak_word 'optional.bash.install_ollama.message_005')"
  printf '  export OLLAMA_MODELS="%s"\n' "$MODELS"
  printf '  export KAIZEN_EMBED_MODEL="%s"\n' "$EMBED_MODEL"
  printf '  export KAIZEN_LLM_MODEL="%s"\n' "$CHAT_MODEL"
  printf "$(ak_word 'optional.bash.install_ollama.message_009')"
  printf "$(ak_word 'optional.bash.install_ollama.message_010')"
}

ak_run_step preflight 'Resolve DEVROOT, model store, and ollama command' step_preflight
ak_run_step embed 'Pull embedding model' step_embed
ak_run_step chat 'Pull chat model' step_chat
ak_run_step summary 'Print backend environment and verification command' step_summary
