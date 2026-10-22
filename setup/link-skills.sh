#!/usr/bin/env bash
# Populate the SKILLS store and create absolute skill links in .agents/.claude.
# Usage: link-skills.sh [STORE_URL|--store-url URL] [--devroot PATH]
#        link-skills.sh --list-steps|--plan-only|--self-test [--emit-plan-json PATH]
# Safety: --no-network --no-external-actions --no-user-env-writes --assume-yes --no-input --no-progress.
# Absolute links are deliberate; rerun after relocating DEVROOT/store to retarget them.
set -euo pipefail

# Read presentation data before argument diagnostics or installation effects.
AK_LANGUAGE_LOADER="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/installer-language.sh"
if [ ! -f "$AK_LANGUAGE_LOADER" ] || [ -L "$AK_LANGUAGE_LOADER" ]; then
  printf '%s\n' 'Setup language data is unavailable or invalid. Keep the complete setup/languages folder with the installer. / Los datos de idioma de instalación no están disponibles o no son válidos. Conserve la carpeta setup/languages completa junto al instalador.' >&2
  exit 78
fi
. "$AK_LANGUAGE_LOADER"
if ! ak_language_select_arguments '--devroot --emit-plan-json --emitir-plan-json --raiz-desarrollo --store-url --url-biblioteca' "$@"; then
  printf '%s\n' 'Setup language data is unavailable or invalid. Keep the complete setup/languages folder with the installer. / Los datos de idioma de instalación no están disponibles o no son válidos. Conserve la carpeta setup/languages completa junto al instalador.' >&2
  exit 78
fi
set -- ${AK_LANGUAGE_ARGUMENTS[@]+"${AK_LANGUAGE_ARGUMENTS[@]}"}


STORE_URL=""
DEVROOT_ARG=""
LIST_STEPS=0
EMIT_PLAN_JSON=""

usage() { printf '%s\n' "$(ak_word 'posix.entry.link_skills.help')"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --store-url|--url-biblioteca) [ $# -ge 2 ] || { printf '%s\n' "$(ak_word 'posix.entry.link_skills.required.store_url')" >&2; exit 2; }; STORE_URL="$2"; shift 2; continue ;;
    --devroot|--raiz-desarrollo) [ $# -ge 2 ] || { printf '%s\n' "$(ak_word 'posix.entry.link_skills.required.devroot')" >&2; exit 2; }; DEVROOT_ARG="$2"; shift 2; continue ;;
    --list-steps|--listar-pasos) LIST_STEPS=1 ;;
    --emit-plan-json|--emitir-plan-json) [ $# -ge 2 ] || { printf '%s\n' "$(ak_word 'posix.entry.link_skills.required.emit_plan_json')" >&2; exit 2; }; EMIT_PLAN_JSON="$2"; shift 2; continue ;;
    --plan-only|--solo-plan) AK_PLAN_ONLY=1 ;;
    --self-test|--autoprueba) AK_SELF_TEST=1 ;;
    --no-progress|--sin-progreso) AK_NO_PROGRESS=1 ;;
    --no-network|--sin-red) AK_NO_NETWORK=1 ;;
    --no-external-actions|--sin-acciones-externas) AK_NO_EXTERNAL=1 ;;
    --no-user-env-writes|--sin-escrituras-entorno-usuario) AK_NO_USER_ENV=1 ;;
    --assume-yes|--asumir-si) AK_ASSUME_YES=1 ;; # accepted for cross-installer parity; this script has no confirmation prompt
    --no-input|--sin-entrada) AK_NO_INPUT=1 ;; # accepted for cross-installer parity; this script has no input prompt
    -h|--help|--ayuda) usage; exit 0 ;;
    -* ) printf "$(ak_word 'optional.bash.link_skills.message_001')" "$1" >&2; exit 2 ;;
    * ) if [ -z "$STORE_URL" ]; then STORE_URL="$1"; else printf "$(ak_word 'optional.bash.link_skills.message_002')" "$1" >&2; exit 2; fi ;;
  esac
  shift
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOL_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
if [ "$LIST_STEPS" -eq 1 ]; then AK_PLAN_ONLY=1; fi
# shellcheck source=setup/installer-common.sh
source "$SCRIPT_DIR/installer-common.sh"

DEVROOT_RESOLVED="$(ak_resolve_devroot "$DEVROOT_ARG" "$TOOL_ROOT")"
STORE="$DEVROOT_RESOLVED/SKILLS"

AK_LANGUAGE_STEP_IDS=('preflight' 'store' 'links')
AK_LANGUAGE_STEP_KEYS=('posix.step.skills.preflight' 'posix.step.skills.store' 'posix.step.skills.links')
AK_LANGUAGE_NAME_KEY='posix.heading.skills'
ak_init "Agent Kaizen skill linker" "$TOOL_ROOT" "$DEVROOT_RESOLVED" \
  "$(ak_step_obj preflight 'Resolve store paths and validate inputs')" \
  "$(ak_step_obj store 'Clone or update optional skills store')" \
  "$(ak_step_obj links 'Create .agents and .claude skill links')"

if [ "$AK_PLAN_ONLY" -eq 1 ]; then
  ak_show_plan
  [ -z "$EMIT_PLAN_JSON" ] || ak_write_plan_json "$EMIT_PLAN_JSON"
  exit 0
fi
[ "$AK_SELF_TEST" -eq 0 ] || ak_show_plan

step_preflight() {
  printf 'DEVROOT : %s\n' "$DEVROOT_RESOLVED"
  printf "$(ak_word 'optional.bash.link_skills.message_004')" "$TOOL_ROOT"
  printf "$(ak_word 'optional.bash.link_skills.message_005')" "$STORE"
  if [ -z "$STORE_URL" ] && [ ! -d "$STORE" ]; then
    ak_die "$(ak_word 'optional.bash.link_skills.message_006' "$STORE")"
  fi
}

step_store() {
  # Pull a git store, clone into an empty location, or refuse populated non-git content.
  if [ -z "$STORE_URL" ]; then
    printf "$(ak_word 'optional.bash.link_skills.message_007')"
    return
  fi
  if [ "$AK_NO_NETWORK" -eq 1 ]; then ak_step_skipped_owned 'common.bash.skip.reason_004'; return; fi
  ak_assert_network_allowed "$STORE_URL"
  command -v git >/dev/null 2>&1 || ak_die "$(ak_word 'optional.bash.link_skills.message_008')"
  if [ -d "$STORE/.git" ]; then
    ak_run --note "Updating existing skills store with git pull --ff-only." -- git -C "$STORE" pull --ff-only
  else
    store_real="$([ -d "$STORE" ] && find "$STORE" -mindepth 1 -maxdepth 1 ! -name .gitkeep -print 2>/dev/null | sed -n '1p' || true)"
    if [ -n "$store_real" ]; then
      ak_die "$(ak_word 'optional.bash.link_skills.message_009' "$STORE")"
    fi
    mkdir -p "$STORE"
    ak_run --note "Cloning the selected skills store." -- git clone "$STORE_URL" "$STORE"
  fi
}

step_links() {
  if [ "$AK_NO_EXTERNAL" -eq 1 ]; then ak_step_skipped_owned 'common.bash.skip.reason_005'; return; fi
  if [ ! -d "$STORE" ]; then ak_step_skipped_owned 'common.bash.skip.reason_006' "$STORE"; return; fi
  local linked=0
  local d name m
  for d in "$STORE"/*/; do
    [ -f "${d}SKILL.md" ] || continue
    name="$(basename "$d")"
    for m in "$TOOL_ROOT/.agents/skills" "$TOOL_ROOT/.claude/skills"; do
      mkdir -p "$m"
      if [ -L "$m/$name" ]; then
        ln -sfn "${d%/}" "$m/$name"
      elif [ ! -e "$m/$name" ]; then
        ln -s "${d%/}" "$m/$name"
      fi
    done
    linked=$((linked + 1))
    printf "$(ak_word 'optional.bash.link_skills.message_010')" "$name"
  done
  if [ "$linked" -eq 0 ]; then ak_step_skipped_owned 'common.bash.skip.reason_007' "$STORE"; return; fi
  printf "$(ak_word 'optional.bash.link_skills.message_011')" "$linked"
}

ak_run_step preflight 'Resolve store paths and validate inputs' step_preflight
ak_run_step store 'Clone or update optional skills store' step_store
ak_run_step links 'Create .agents and .claude skill links' step_links
