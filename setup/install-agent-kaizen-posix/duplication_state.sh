# Bounded POSIX installer functions: duplication state.

dup_target() { printf '%s/%s' "$DEVROOT" "$AK_DUPLICATE"; }

normalize_existing_path() {
  local path="$1" dir base
  dir="$(dirname "$path")"; base="$(basename "$path")"
  [ -d "$dir" ] || return 1
  (cd "$dir" 2>/dev/null && printf '%s/%s' "$(pwd -P)" "$base")
}

link_matches() {
  local link="$1" expected="$2" raw actual canonical_expected
  [ -L "$link" ] || return 1
  raw="$(readlink "$link")" || return 1
  case "$raw" in /*) actual="$raw" ;; *) actual="$(dirname "$link")/$raw" ;; esac
  actual="$(normalize_existing_path "$actual")" || return 1
  canonical_expected="$(normalize_existing_path "$expected")" || return 1
  [ "$actual" = "$canonical_expected" ]
}

classify_dup_project() {
  local src="$1" tgt="$2" item required=0
  if [ ! -e "$tgt" ] && [ ! -L "$tgt" ]; then AK_PROJECT_STATE=ABSENT; return 0; fi
  if [ -L "$tgt" ]; then AK_PROJECT_STATE=FOREIGN; return 0; fi
  if [ ! -d "$tgt" ]; then AK_PROJECT_STATE=FOREIGN; return 0; fi
  if [ -z "$(ls -A "$tgt" 2>/dev/null)" ]; then AK_PROJECT_STATE=ABSENT; return 0; fi
  for item in "${DUP_LINK_ITEMS[@]}"; do
    if [ -e "$src/$item" ] || [ -L "$src/$item" ]; then
      required=$((required + 1))
      if ! link_matches "$tgt/$item" "$src/$item"; then AK_PROJECT_STATE=FOREIGN; return 0; fi
    fi
  done
  if [ "$required" -lt 2 ]; then AK_PROJECT_STATE=FOREIGN; else AK_PROJECT_STATE=MANAGED; fi
}

extension_manifest_python() {
  if [ -n "$DUP_VENV" ] && [ -x "$DUP_VENV/bin/python" ]; then printf '%s' "$DUP_VENV/bin/python"; return 0; fi
  if [ -x "$DEVROOT/Python/venvs/kaizen/bin/python" ]; then printf '%s' "$DEVROOT/Python/venvs/kaizen/bin/python"; return 0; fi
  command -v python3 2>/dev/null || return 1
}

read_extension_manifest_field() {
  local manifest="$1" field="$2" python
  [ -r "$manifest" ] || return 1
  python="$(extension_manifest_python)" || return 1
  "$python" - "$manifest" "$field" <<'PY'
import json
import re
import sys

with open(sys.argv[1], encoding="utf-8") as stream:
    package = json.load(stream)
publisher, name, display = package.get("publisher"), package.get("name"), package.get("displayName")
if not isinstance(publisher, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", publisher):
    raise ValueError("invalid publisher")
if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
    raise ValueError("invalid name")
if not isinstance(display, str) or not display.strip() or len(display) > 100 or any(ord(character) < 32 or ord(character) == 127 for character in display):
    raise ValueError("invalid displayName")
sys.stdout.write(publisher + "." + name if sys.argv[2] == "id" else display)
PY
}

read_extension_identity() { read_extension_manifest_field "$1" id; }
read_extension_display_name() { read_extension_manifest_field "$1" display; }

validate_extension_display_name() {
  local python; python="$(extension_manifest_python)" || return 1
  "$python" - "$1" <<'PY'
import sys
value = sys.argv[1]
sys.exit(0 if value.strip() and len(value) <= 100 and not any(ord(character) < 32 or ord(character) == 127 for character in value) else 1)
PY
}

same_extension_display_name() {
  local python; python="$(extension_manifest_python)" || return 2
  "$python" - "$1" "$2" <<'PY'
import sys
sys.exit(0 if sys.argv[1].casefold() == sys.argv[2].casefold() else 1)
PY
}

resolve_duplication_plan() {
  local src="$AK_SOURCE_PROJECT" tgt master_id master_display ext existing_id existing_display project manifest candidate_id candidate_display
  tgt="$(dup_target)"
  AK_DUP_REASON=""; AK_EXISTING_EXTENSION_ID=""; AK_EXISTING_EXTENSION_DISPLAY_NAME=""; AK_COLLISION_AUTHORITY="$DEVROOT/<direct-child>/extension/package.json (visible and dot-prefixed projects)"
  classify_dup_project "$src" "$tgt"
  ext="$tgt/extension"
  if [ ! -d "$src/extension" ] || ! master_id="$(read_extension_identity "$src/extension/package.json")" || ! master_display="$(read_extension_display_name "$src/extension/package.json")"; then
    AK_EXTENSION_STATE=ABSENT; AK_DUP_ACTION=DENY_MASTER_EXTENSION_UNPROVABLE; AK_DUP_REASON="master extension identity is missing or malformed: $src/extension/package.json"; return 0
  fi
  if [ ! -e "$ext" ] && [ ! -L "$ext" ]; then
    AK_EXTENSION_STATE=ABSENT
  elif [ -L "$ext" ]; then
    if link_matches "$ext" "$src/extension"; then AK_EXTENSION_STATE=LINK_CURRENT; else AK_EXTENSION_STATE=FOREIGN; fi
  elif [ -d "$ext" ] && [ "$AK_PROJECT_STATE" = MANAGED ] && existing_id="$(read_extension_identity "$ext/package.json")" && existing_display="$(read_extension_display_name "$ext/package.json")" && [ "$existing_id" != "$master_id" ]; then
    AK_EXTENSION_STATE=COPY_OWNED; AK_EXISTING_EXTENSION_ID="$existing_id"; AK_EXISTING_EXTENSION_DISPLAY_NAME="$existing_display"
  else
    AK_EXTENSION_STATE=FOREIGN
  fi
  if [ "$AK_PROJECT_STATE" = FOREIGN ]; then
    AK_DUP_ACTION=DENY_PROJECT_FOREIGN; AK_DUP_REASON='target topology is non-empty but does not exactly match the selected source project'; return 0
  fi
  if [ "$AK_EXTENSION_STATE" = FOREIGN ]; then
    AK_DUP_ACTION=DENY_EXTENSION_FOREIGN; AK_DUP_REASON='existing extension is neither the exact master link nor an owned copied identity'; return 0
  fi
  if [ "$AK_EXTENSION_MODE" = copy ]; then
    if ! [[ "$AK_EXTENSION_ID" =~ ^[a-z0-9][a-z0-9-]*\.[a-z0-9][a-z0-9-]*$ ]]; then
      AK_DUP_ACTION=DENY_COPY_IDENTITY; AK_DUP_REASON='copied extension ID must be lowercase publisher.name (a-z0-9- segments)'; return 0
    fi
    if [ "$AK_EXTENSION_ID" = "$master_id" ]; then AK_DUP_ACTION=DENY_COPY_IDENTITY; AK_DUP_REASON='copied extension ID must differ from the master extension ID'; return 0; fi
    if ! validate_extension_display_name "$AK_EXTENSION_DISPLAY_NAME"; then AK_DUP_ACTION=DENY_COPY_IDENTITY; AK_DUP_REASON='copied extension display name must be printable, non-empty, and at most 100 characters'; return 0; fi
    if same_extension_display_name "$AK_EXTENSION_DISPLAY_NAME" "$master_display"; then AK_DUP_ACTION=DENY_COPY_IDENTITY; AK_DUP_REASON='copied extension display name must differ from the master extension display name'; return 0; fi
    while IFS= read -r -d '' project; do
      if [ -L "$project" ]; then AK_DUP_ACTION=DENY_COPY_IDENTITY; AK_DUP_REASON="extension identity collision is unprovable through reparse-point project root $project"; return 0; fi
      manifest="$project/extension/package.json"
      [ -e "$manifest" ] || continue
      [ "$manifest" != "$ext/package.json" ] || continue
      if ! candidate_id="$(read_extension_identity "$manifest")" || ! candidate_display="$(read_extension_display_name "$manifest")"; then
        AK_DUP_ACTION=DENY_COPY_IDENTITY; AK_DUP_REASON="extension identity collision is unprovable from $manifest"; return 0
      fi
      if [ "$candidate_id" = "$AK_EXTENSION_ID" ]; then
        AK_DUP_ACTION=DENY_COPY_IDENTITY; AK_DUP_REASON="Copied extension ID collides with $manifest"; return 0
      fi
      if same_extension_display_name "$candidate_display" "$AK_EXTENSION_DISPLAY_NAME"; then
        AK_DUP_ACTION=DENY_COPY_IDENTITY; AK_DUP_REASON="Copied extension display name collides with $manifest"; return 0
      fi
    done < <(direct_child_paths)
    if [ "$AK_EXTENSION_STATE" = COPY_OWNED ] && { [ "$AK_EXISTING_EXTENSION_ID" != "$AK_EXTENSION_ID" ] || [ "$AK_EXISTING_EXTENSION_DISPLAY_NAME" != "$AK_EXTENSION_DISPLAY_NAME" ]; }; then
      AK_DUP_ACTION=DENY_COPY_IDENTITY; AK_DUP_REASON="existing copied extension identity is $AK_EXISTING_EXTENSION_ID; warm reruns cannot rewrite it"; return 0
    fi
    case "$AK_EXTENSION_STATE" in ABSENT) AK_DUP_ACTION=CREATE_COPY ;; LINK_CURRENT) AK_DUP_ACTION=CONVERT_LINK_TO_COPY ;; COPY_OWNED) AK_DUP_ACTION=NOOP_COPY ;; esac
  else
    case "$AK_EXTENSION_STATE" in
      ABSENT) AK_DUP_ACTION=CREATE_LINK ;;
      LINK_CURRENT) AK_DUP_ACTION=NOOP_LINK ;;
      COPY_OWNED) AK_DUP_ACTION=DENY_COPY_TO_LINK; AK_DUP_REASON='copy-to-link conversion is denied because it would discard project-owned customization' ;;
    esac
  fi
}

assert_duplication_plan_allowed() {
  case "$AK_DUP_ACTION" in DENY_*) die "duplication plan denied ($AK_DUP_ACTION): $AK_DUP_REASON" 64 ;; esac
}

confirm_duplication_plan() {
  show_plan
  assert_duplication_plan_allowed
  printf '\nReview the source, target, ownership state, action, and collision authority above before mutation.\n'
  if [ "$AK_ASSUME_YES" -eq 1 ]; then
    printf 'Duplication plan accepted by explicit --assume-yes.\n'
  elif [ "$AK_NO_INPUT" -eq 1 ] || [ ! -t 0 ]; then
    die 'duplication apply requires interactive confirmation or explicit --assume-yes; use --plan-only for a read-only preview' 64
  elif [ "$(ask_yes_no 'Apply this duplication plan?' n)" != 1 ]; then
    die 'duplication cancelled before mutation' 64
  fi
}

step_dup_preflight() {
  printf 'DEVROOT: %s\n' "$DEVROOT"
  printf 'Source : %s\n' "$AK_SOURCE_PROJECT"
  printf 'New    : %s\n' "$(dup_target)"
  [ -n "$AK_SOURCE_PROJECT" ] && [ -f "$AK_SOURCE_PROJECT/kaizen.py" ] || die "no source agent-kaizen project found under $DEVROOT" 69
}

step_dup_create() {
  local src="$AK_SOURCE_PROJECT" tgt item; tgt="$(dup_target)"
  resolve_duplication_plan
  assert_duplication_plan_allowed
  if [ "$AK_PROJECT_STATE" = MANAGED ]; then
    AK_DUP_PROJECT_WARM=1
    printf '  no-op: managed project topology (customized files preserved)\n'
    return 0
  fi
  mkdir -p "$tgt"
  for item in "${DUP_LINK_ITEMS[@]}"; do
    if [ -e "$src/$item" ] && [ ! -e "$tgt/$item" ]; then ln -s "$src/$item" "$tgt/$item"; printf '  link : %s\n' "$item"; fi
  done
  for item in "${DUP_COPY_ITEMS[@]}"; do
    if [ -e "$src/$item" ]; then cp -r "$src/$item" "$tgt/$item"; printf '  copy : %s\n' "$item"; fi
  done
  mkdir -p "$tgt/AI" "$tgt/.agents/skills" "$tgt/.claude/skills"
  [ -f "$src/.claude/settings.local.json" ] && cp "$src/.claude/settings.local.json" "$tgt/.claude/" 2>/dev/null || true
  printf 'created: %s\n' "$tgt"
}

step_dup_venv() {
  if [ -n "$AK_NEW_VENV" ]; then
    DUP_VENV="$DEVROOT/Python/venvs/$AK_NEW_VENV"
    if [ -x "$DUP_VENV/bin/python" ]; then
      printf 'new venv already present: %s\n' "$DUP_VENV"
    elif [ "$AK_DUP_PROJECT_WARM" -eq 1 ]; then
      die "managed-project rerun will not create a new venv; expected existing interpreter at $DUP_VENV/bin/python" 69
    else
      mkdir -p "$DEVROOT/Python/venvs"
      run_cmd --note "Creating a separate venv for the new project." python3 -m venv "$DUP_VENV"
      assert_network "new-venv dependency installation"
      run_cmd --note "Upgrading pip in the new venv." "$DUP_VENV/bin/python" -m pip install --upgrade pip
      run_cmd --note "Installing pinned dependencies into the new venv (wheel-only)." "$DUP_VENV/bin/python" -m pip install --only-binary=:all: -r "$AK_SOURCE_PROJECT/requirements-kaizen.txt"
    fi
  else
    DUP_VENV="$DEVROOT/Python/venvs/kaizen"
    [ -x "$DUP_VENV/bin/python" ] || die "shared kaizen venv not found at $DUP_VENV; run a normal install first" 69
    printf 'venv (shared): %s\n' "$DUP_VENV"
  fi
}

write_master_config() {
  # Write the flat version-1 master descriptor the extension reads: {"version":1,"masterProject":"$DEVROOT/<rel>"}.
  # The literal $DEVROOT token stays unexpanded (single-quoted printf format); the tail is $1 relative to DEVROOT.
  local master="$1" dir="$DEVROOT/agent-kaizen-setup" tail path expected actual
  tail="${master#"$DEVROOT"/}"
  [ "$tail" != "$master" ] || die "master project is not a strict child of DEVROOT: $master" 64
  path="$dir/kaizen-extension.json"
  expected="$(printf '{"version": 1, "masterProject": "$DEVROOT/%s"}' "$tail")"
  if [ -f "$path" ]; then
    actual="$(cat "$path")"
    if [ "$actual" = "$expected" ]; then printf 'master config unchanged: %s\n' "$path"; return 0; fi
  fi
  mkdir -p "$dir"
  printf '{"version": 1, "masterProject": "$DEVROOT/%s"}\n' "$tail" > "$path"
  printf 'master config: %s\n' "$path"
}

cleanup_extension_stage() {
  local stage="$1" target="$2"
  case "$stage" in "$target"/.extension.ak-stage-*) : ;; *) die "refusing unsafe extension-stage cleanup: $stage" 70 ;; esac
  [ -d "$target" ] && [ ! -L "$target" ] || die "refusing extension-stage cleanup through an absent or reparse-point project root: $target" 70
  [ "$(dirname "$stage")" = "$target" ] || die "refusing non-sibling extension-stage cleanup: $stage" 70
  if [ -e "$stage" ] || [ -L "$stage" ]; then rm -rf -- "$stage"; fi
}

stage_extension_copy() {
  # Two statements on purpose: bash expands every word of a `local` line before the builtin runs,
  # so a same-line "$target" resolves against the caller's scope and trips `set -u` as unbound.
  local src="$1" target="$2" python="$3" verified
  local stage="$target/.extension.ak-stage-$$"
  [ -d "$target" ] && [ ! -L "$target" ] || die "refusing extension staging through an absent or reparse-point project root: $target" 70
  if [ -e "$stage" ] || [ -L "$stage" ]; then die "extension staging path already exists: $stage" 73; fi
  if ! cp -r "$src" "$stage"; then cleanup_extension_stage "$stage" "$target"; die 'extension copy staging failed before the current extension was touched' 74; fi
  if ! find "$stage" -type d \( -name .git -o -name __pycache__ -o -name node_modules -o -name out \) -prune -exec rm -rf -- {} +; then cleanup_extension_stage "$stage" "$target"; die 'extension staging cleanup failed before the current extension was touched' 74; fi
  if ! find "$stage" -type f -name '*.vsix' -delete; then cleanup_extension_stage "$stage" "$target"; die 'extension VSIX cleanup failed before the current extension was touched' 74; fi
  if ! AK_EXTENSION_ID="$AK_EXTENSION_ID" \
    AK_EXTENSION_DISPLAY_NAME="$AK_EXTENSION_DISPLAY_NAME" \
    "$python" -c 'import json,os,sys; f=sys.argv[1]; p=json.load(open(f,encoding="utf-8")); pub,name=os.environ["AK_EXTENSION_ID"].split(".",1); p["publisher"]=pub; p["name"]=name; p["displayName"]=os.environ["AK_EXTENSION_DISPLAY_NAME"]; json.dump(p,open(f,"w",encoding="utf-8"),indent=2,ensure_ascii=False)' \
    "$stage/package.json"
  then
    cleanup_extension_stage "$stage" "$target"
    die 'extension identity rewrite failed before the current extension was touched' 74
  fi
  if ! verified="$(read_extension_identity "$stage/package.json")" || [ "$verified" != "$AK_EXTENSION_ID" ]; then cleanup_extension_stage "$stage" "$target"; die 'staged extension identity verification failed before the current extension was touched' 74; fi
  if ! verified="$(read_extension_display_name "$stage/package.json")" || [ "$verified" != "$AK_EXTENSION_DISPLAY_NAME" ]; then cleanup_extension_stage "$stage" "$target"; die 'staged extension display-name verification failed before the current extension was touched' 74; fi
  printf '%s' "$stage"
}

commit_extension_stage() {
  local python="$1" stage="$2" destination="$3"
  "$python" - "$stage" "$destination" <<'PY'
import ctypes
import os
import sys

source, destination = sys.argv[1:]
if os.path.dirname(os.path.abspath(source)) != os.path.dirname(os.path.abspath(destination)):
    raise ValueError("extension stage and destination must share one parent")
if os.path.lexists(destination):
    raise FileExistsError(destination)
libc = ctypes.CDLL(None, use_errno=True)
if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
    libc.renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    result = libc.renameat2(-100, os.fsencode(source), -100, os.fsencode(destination), 1)
elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
    libc.renamex_np.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    result = libc.renamex_np(os.fsencode(source), os.fsencode(destination), 4)
else:
    raise RuntimeError("exclusive same-parent directory rename is unavailable")
if result != 0:
    error = ctypes.get_errno()
    raise OSError(error, os.strerror(error), destination)
PY
}

quarantine_extension_link() {
  # Split for the same reason as stage_extension_copy: a same-line "$target" expands too early.
  local python="$1" link="$2" expected="$3" target="$4"
  local quarantine="$target/.extension.ak-link-$$-${RANDOM:-0}"
  AK_EXTENSION_QUARANTINE=""; AK_EXTENSION_QUARANTINE_ERROR=""
  if ! commit_extension_stage "$python" "$link" "$quarantine"; then
    AK_EXTENSION_QUARANTINE_ERROR='extension binding could not be quarantined exclusively; no original-path object was deleted'
    return 1
  fi
  if link_matches "$quarantine" "$expected"; then AK_EXTENSION_QUARANTINE="$quarantine"; return 0; fi
  if [ ! -e "$link" ] && [ ! -L "$link" ] && commit_extension_stage "$python" "$quarantine" "$link"; then
    AK_EXTENSION_QUARANTINE_ERROR='extension binding changed during quarantine; the moved object was restored and no object was deleted'
    return 1
  fi
  AK_EXTENSION_QUARANTINE="$quarantine"
  AK_EXTENSION_QUARANTINE_ERROR="RECOVERY REQUIRED: quarantined extension binding was not the exact master link and the original path is occupied; preserve and inspect $quarantine"
  return 1
}

restore_extension_link_quarantine() {
  local python="$1" quarantine="$2" link="$3" expected="$4"
  AK_EXTENSION_QUARANTINE_ERROR=""
  if ! link_matches "$quarantine" "$expected"; then AK_EXTENSION_QUARANTINE_ERROR="RECOVERY REQUIRED: quarantined extension link is not bound to the expected master; preserve and inspect $quarantine"; return 1; fi
  if [ -e "$link" ] || [ -L "$link" ]; then AK_EXTENSION_QUARANTINE_ERROR="RECOVERY REQUIRED: extension destination is occupied; preserve the current object and exact master-link quarantine at $quarantine"; return 1; fi
  if ! commit_extension_stage "$python" "$quarantine" "$link" || ! link_matches "$link" "$expected"; then AK_EXTENSION_QUARANTINE_ERROR="RECOVERY REQUIRED: exact master-link quarantine could not be restored at $link"; return 1; fi
}
