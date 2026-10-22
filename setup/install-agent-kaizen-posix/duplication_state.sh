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
  "$python" - "$manifest" "$field" "$AK_LANGUAGE_ROOT/english/english_help.tsv" "$AK_LANGUAGE_ROOT/$AK_SELECTED_LANGUAGE/${AK_SELECTED_LANGUAGE}_help.tsv" <<'PY'
import json
import re
import sys

AK_OWNED_KEYS = ('posix.duplication_state.python_001', 'posix.duplication_state.python_002', 'posix.duplication_state.python_003')
import pathlib
import traceback

_ak_previous_hook = sys.excepthook
_ak_display_words = {}
try:
    def _ak_read_words(filename):
        path = pathlib.Path(filename)
        if not path.is_file() or path.is_symlink():
            raise ValueError("AK_LANGUAGE_PATH")
        raw = path.read_bytes()
        if b"\x00" in raw:
            raise ValueError("AK_LANGUAGE_NUL")
        result = {}
        lines = raw.decode("utf-8").splitlines()
        metadata = {"kind": "language_pack", "language": path.parent.name, "schema_version": 1, "role": "messages"}
        expected = "# kaizen-language-pack " + json.dumps(metadata, separators=(",", ":"))
        if not lines or lines[0] != expected:
            raise ValueError("AK_LANGUAGE_METADATA")
        for line in lines[1:]:
            key, separator, encoded = line.partition("\t")
            if not separator or "\t" in encoded or key in result:
                raise ValueError("AK_LANGUAGE_ROW")
            value, index = [], 0
            while index < len(encoded):
                character = encoded[index]
                if character == "\\":
                    index += 1
                    character = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\"}[encoded[index]]
                value.append(character)
                index += 1
            result[key] = "".join(value)
        return result
    _ak_reference = _ak_read_words(sys.argv[-2])
    _ak_selected = _ak_read_words(sys.argv[-1])
    for _ak_key in AK_OWNED_KEYS:
        _ak_canonical = _ak_reference[_ak_key]
        _ak_selected_value = _ak_selected.get(_ak_key, _ak_canonical)
        if any(character in _ak_canonical + _ak_selected_value for character in "{}"):
            raise ValueError("AK_LANGUAGE_TEMPLATE")
        _ak_display_words[_ak_key] = (_ak_canonical, _ak_selected_value)
except (OSError, UnicodeError, ValueError, KeyError, IndexError):
    _ak_display_words = {}

def _ak_owned(error, key):
    pair = _ak_display_words.get(key)
    if pair is not None and str(error) == pair[0]:
        error._ak_installer_display = pair
    return error

def _ak_hook(kind, error, frames):
    pair = getattr(error, "_ak_installer_display", None)
    if not isinstance(pair, tuple) or len(pair) != 2 or str(error) != pair[0]:
        return _ak_previous_hook(kind, error, frames)
    try:
        rendered = traceback.TracebackException(kind, error, frames)
        rendered._str = pair[1]
        result = "".join(rendered.format(chain=True))
    except Exception:
        return _ak_previous_hook(kind, error, frames)
    sys.stderr.write(result)

sys.excepthook = _ak_hook

with open(sys.argv[1], encoding="utf-8") as stream:
    package = json.load(stream)
publisher, name, display = package.get("publisher"), package.get("name"), package.get("displayName")
if not isinstance(publisher, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", publisher):
    raise _ak_owned(ValueError("invalid publisher"), 'posix.duplication_state.python_001')
if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
    raise _ak_owned(ValueError("invalid name"), 'posix.duplication_state.python_002')
if not isinstance(display, str) or not display.strip() or len(display) > 100 or any(ord(character) < 32 or ord(character) == 127 for character in display):
    raise _ak_owned(ValueError("invalid displayName"), 'posix.duplication_state.python_003')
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
  AK_DUP_REASON=""; AK_EXISTING_EXTENSION_ID=""; AK_EXISTING_EXTENSION_DISPLAY_NAME=""; ak_language_assign AK_COLLISION_AUTHORITY 'posix.duplication_state.reason_001' "$DEVROOT"
  classify_dup_project "$src" "$tgt"
  ext="$tgt/vscode_ext"
  if [ ! -d "$src/vscode_ext" ] || ! master_id="$(read_extension_identity "$src/vscode_ext/package.json")" || ! master_display="$(read_extension_display_name "$src/vscode_ext/package.json")"; then
    AK_EXTENSION_STATE=ABSENT; AK_DUP_ACTION=DENY_MASTER_EXTENSION_UNPROVABLE; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_002' "$src"; return 0
  fi
  if [ ! -e "$ext" ] && [ ! -L "$ext" ]; then
    AK_EXTENSION_STATE=ABSENT
  elif [ -L "$ext" ]; then
    if link_matches "$ext" "$src/vscode_ext"; then AK_EXTENSION_STATE=LINK_CURRENT; else AK_EXTENSION_STATE=FOREIGN; fi
  elif [ -d "$ext" ] && [ "$AK_PROJECT_STATE" = MANAGED ] && existing_id="$(read_extension_identity "$ext/package.json")" && existing_display="$(read_extension_display_name "$ext/package.json")" && [ "$existing_id" != "$master_id" ]; then
    AK_EXTENSION_STATE=COPY_OWNED; AK_EXISTING_EXTENSION_ID="$existing_id"; AK_EXISTING_EXTENSION_DISPLAY_NAME="$existing_display"
  else
    AK_EXTENSION_STATE=FOREIGN
  fi
  if [ "$AK_PROJECT_STATE" = FOREIGN ]; then
    AK_DUP_ACTION=DENY_PROJECT_FOREIGN; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_003'; return 0
  fi
  if [ "$AK_EXTENSION_STATE" = FOREIGN ]; then
    AK_DUP_ACTION=DENY_EXTENSION_FOREIGN; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_004'; return 0
  fi
  if [ "$AK_EXTENSION_MODE" = copy ]; then
    if ! [[ "$AK_EXTENSION_ID" =~ ^[a-z0-9][a-z0-9-]*\.[a-z0-9][a-z0-9-]*$ ]]; then
      AK_DUP_ACTION=DENY_COPY_IDENTITY; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_005'; return 0
    fi
    if [ "$AK_EXTENSION_ID" = "$master_id" ]; then AK_DUP_ACTION=DENY_COPY_IDENTITY; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_006'; return 0; fi
    if ! validate_extension_display_name "$AK_EXTENSION_DISPLAY_NAME"; then AK_DUP_ACTION=DENY_COPY_IDENTITY; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_007'; return 0; fi
    if same_extension_display_name "$AK_EXTENSION_DISPLAY_NAME" "$master_display"; then AK_DUP_ACTION=DENY_COPY_IDENTITY; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_008'; return 0; fi
    while IFS= read -r -d '' project; do
      if [ -L "$project" ]; then AK_DUP_ACTION=DENY_COPY_IDENTITY; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_009' "$project"; return 0; fi
      manifest="$project/vscode_ext/package.json"
      [ -e "$manifest" ] || continue
      [ "$manifest" != "$ext/package.json" ] || continue
      if ! candidate_id="$(read_extension_identity "$manifest")" || ! candidate_display="$(read_extension_display_name "$manifest")"; then
        AK_DUP_ACTION=DENY_COPY_IDENTITY; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_010' "$manifest"; return 0
      fi
      if [ "$candidate_id" = "$AK_EXTENSION_ID" ]; then
        AK_DUP_ACTION=DENY_COPY_IDENTITY; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_011' "$manifest"; return 0
      fi
      if same_extension_display_name "$candidate_display" "$AK_EXTENSION_DISPLAY_NAME"; then
        AK_DUP_ACTION=DENY_COPY_IDENTITY; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_012' "$manifest"; return 0
      fi
    done < <(direct_child_paths)
    if [ "$AK_EXTENSION_STATE" = COPY_OWNED ] && { [ "$AK_EXISTING_EXTENSION_ID" != "$AK_EXTENSION_ID" ] || [ "$AK_EXISTING_EXTENSION_DISPLAY_NAME" != "$AK_EXTENSION_DISPLAY_NAME" ]; }; then
      AK_DUP_ACTION=DENY_COPY_IDENTITY; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_013' "$AK_EXISTING_EXTENSION_ID"; return 0
    fi
    case "$AK_EXTENSION_STATE" in ABSENT) AK_DUP_ACTION=CREATE_COPY ;; LINK_CURRENT) AK_DUP_ACTION=CONVERT_LINK_TO_COPY ;; COPY_OWNED) AK_DUP_ACTION=NOOP_COPY ;; esac
  else
    case "$AK_EXTENSION_STATE" in
      ABSENT) AK_DUP_ACTION=CREATE_LINK ;;
      LINK_CURRENT) AK_DUP_ACTION=NOOP_LINK ;;
      COPY_OWNED) AK_DUP_ACTION=DENY_COPY_TO_LINK; ak_language_assign AK_DUP_REASON 'posix.duplication_state.reason_014' ;;
    esac
  fi
}

assert_duplication_plan_allowed() {
  case "$AK_DUP_ACTION" in DENY_*) die "$(ak_word 'posix.duplication_state.message_001' "$AK_DUP_ACTION" "$(ak_language_retained AK_DUP_REASON "$AK_DUP_REASON")")" 64 ;; esac
}

confirm_duplication_plan() {
  show_plan
  assert_duplication_plan_allowed
  printf "$(ak_word 'posix.duplication_state.message_002')"
  if [ "$AK_ASSUME_YES" -eq 1 ]; then
    printf "$(ak_word 'posix.duplication_state.message_003')"
  elif [ "$AK_NO_INPUT" -eq 1 ] || [ ! -t 0 ]; then
    die "$(ak_word 'posix.duplication_state.message_004')" 64
  elif [ "$(ask_yes_no 'Apply this duplication plan?' n)" != 1 ]; then
    die "$(ak_word 'posix.duplication_state.message_005')" 64
  fi
}

step_dup_preflight() {
  printf 'DEVROOT: %s\n' "$DEVROOT"
  printf "$(ak_word 'posix.duplication_state.message_007')" "$AK_SOURCE_PROJECT"
  printf "$(ak_word 'posix.duplication_state.message_008')" "$(dup_target)"
  [ -n "$AK_SOURCE_PROJECT" ] && [ -f "$AK_SOURCE_PROJECT/kaizen.py" ] || die "$(ak_word 'posix.duplication_state.message_009' "$DEVROOT")" 69
}

step_dup_create() {
  local src="$AK_SOURCE_PROJECT" tgt item; tgt="$(dup_target)"
  resolve_duplication_plan
  assert_duplication_plan_allowed
  if [ "$AK_PROJECT_STATE" = MANAGED ]; then
    AK_DUP_PROJECT_WARM=1
    printf "$(ak_word 'posix.duplication_state.message_010')"
    return 0
  fi
  mkdir -p "$tgt"
  for item in "${DUP_LINK_ITEMS[@]}"; do
    if [ -e "$src/$item" ] && [ ! -e "$tgt/$item" ]; then ln -s "$src/$item" "$tgt/$item"; printf "$(ak_word 'posix.duplication_state.message_011')" "$item"; fi
  done
  for item in "${DUP_COPY_ITEMS[@]}"; do
    if [ -e "$src/$item" ]; then if [ "$item" = setup ]; then copy_setup_folder "$src/$item" "$tgt/$item"; else cp -r "$src/$item" "$tgt/$item"; fi; printf "$(ak_word 'posix.duplication_state.message_012')" "$item"; fi
  done
  mkdir -p "$tgt/.agents/skills" "$tgt/.claude/skills"
  [ -f "$src/.claude/settings.local.json" ] && cp "$src/.claude/settings.local.json" "$tgt/.claude/" 2>/dev/null || true
  printf "$(ak_word 'posix.duplication_state.message_013')" "$tgt"
}

step_dup_venv() {
  if [ -n "$AK_NEW_VENV" ]; then
    DUP_VENV="$DEVROOT/Python/venvs/$AK_NEW_VENV"
    if [ -x "$DUP_VENV/bin/python" ]; then
      printf "$(ak_word 'posix.duplication_state.message_014')" "$DUP_VENV"
    elif [ "$AK_DUP_PROJECT_WARM" -eq 1 ]; then
      die "$(ak_word 'posix.duplication_state.message_015' "$DUP_VENV")" 69
    else
      mkdir -p "$DEVROOT/Python/venvs"
      run_cmd --note "Creating a separate venv for the new project." python3 -m venv "$DUP_VENV"
      assert_network "new-venv dependency installation"
      run_cmd --note "Upgrading pip in the new venv." "$DUP_VENV/bin/python" -m pip install --upgrade pip
      run_cmd --note "Installing pinned dependencies into the new venv (wheel-only)." "$DUP_VENV/bin/python" -m pip install --only-binary=:all: -r "$AK_SOURCE_PROJECT/requirements-kaizen.txt"
    fi
  else
    DUP_VENV="$DEVROOT/Python/venvs/kaizen"
    [ -x "$DUP_VENV/bin/python" ] || die "$(ak_word 'posix.duplication_state.message_016' "$DUP_VENV")" 69
    printf "$(ak_word 'posix.duplication_state.message_017')" "$DUP_VENV"
  fi
}

cleanup_extension_stage() {
  local stage="$1" target="$2"
  case "$stage" in "$target"/.extension.ak-stage-*) : ;; *) die "$(ak_word 'posix.duplication_state.message_018' "$stage")" 70 ;; esac
  [ -d "$target" ] && [ ! -L "$target" ] || die "$(ak_word 'posix.duplication_state.message_019' "$target")" 70
  [ "$(dirname "$stage")" = "$target" ] || die "$(ak_word 'posix.duplication_state.message_020' "$stage")" 70
  if [ -e "$stage" ] || [ -L "$stage" ]; then rm -rf -- "$stage"; fi
}

stage_extension_copy() {
  # Two statements on purpose: bash expands every word of a `local` line before the builtin runs,
  # so a same-line "$target" resolves against the caller's scope and trips `set -u` as unbound.
  local src="$1" target="$2" python="$3" verified
  local stage="$target/.extension.ak-stage-$$"
  [ -d "$target" ] && [ ! -L "$target" ] || die "$(ak_word 'posix.duplication_state.message_021' "$target")" 70
  if [ -e "$stage" ] || [ -L "$stage" ]; then die "$(ak_word 'posix.duplication_state.message_022' "$stage")" 73; fi
  if ! cp -r "$src" "$stage"; then cleanup_extension_stage "$stage" "$target"; die "$(ak_word 'posix.duplication_state.message_023')" 74; fi
  if ! find "$stage" -type d \( -name .git -o -name __pycache__ -o -name node_modules -o -name out \) -prune -exec rm -rf -- {} +; then cleanup_extension_stage "$stage" "$target"; die "$(ak_word 'posix.duplication_state.message_024')" 74; fi
  if ! find "$stage" -type f -name '*.vsix' -delete; then cleanup_extension_stage "$stage" "$target"; die "$(ak_word 'posix.duplication_state.message_025')" 74; fi
  if ! AK_EXTENSION_ID="$AK_EXTENSION_ID" \
    AK_EXTENSION_DISPLAY_NAME="$AK_EXTENSION_DISPLAY_NAME" \
    "$python" -c 'import json,os,sys; f=sys.argv[1]; p=json.load(open(f,encoding="utf-8")); pub,name=os.environ["AK_EXTENSION_ID"].split(".",1); p["publisher"]=pub; p["name"]=name; p["displayName"]=os.environ["AK_EXTENSION_DISPLAY_NAME"]; json.dump(p,open(f,"w",encoding="utf-8"),indent=2,ensure_ascii=False)' \
    "$stage/package.json"
  then
    cleanup_extension_stage "$stage" "$target"
    die "$(ak_word 'posix.duplication_state.message_026')" 74
  fi
  if ! verified="$(read_extension_identity "$stage/package.json")" || [ "$verified" != "$AK_EXTENSION_ID" ]; then cleanup_extension_stage "$stage" "$target"; die "$(ak_word 'posix.duplication_state.message_027')" 74; fi
  if ! verified="$(read_extension_display_name "$stage/package.json")" || [ "$verified" != "$AK_EXTENSION_DISPLAY_NAME" ]; then cleanup_extension_stage "$stage" "$target"; die "$(ak_word 'posix.duplication_state.message_028')" 74; fi
  printf '%s' "$stage"
}

commit_extension_stage() {
  local python="$1" stage="$2" destination="$3"
  "$python" - "$stage" "$destination" "$AK_LANGUAGE_ROOT/english/english_help.tsv" "$AK_LANGUAGE_ROOT/$AK_SELECTED_LANGUAGE/${AK_SELECTED_LANGUAGE}_help.tsv" <<'PY'
import ctypes
import json
import os
import sys

AK_OWNED_KEYS = ('posix.duplication_state.python_004', 'posix.duplication_state.python_005')
import pathlib
import traceback

_ak_previous_hook = sys.excepthook
_ak_display_words = {}
try:
    def _ak_read_words(filename):
        path = pathlib.Path(filename)
        if not path.is_file() or path.is_symlink():
            raise ValueError("AK_LANGUAGE_PATH")
        raw = path.read_bytes()
        if b"\x00" in raw:
            raise ValueError("AK_LANGUAGE_NUL")
        result = {}
        lines = raw.decode("utf-8").splitlines()
        metadata = {"kind": "language_pack", "language": path.parent.name, "schema_version": 1, "role": "messages"}
        expected = "# kaizen-language-pack " + json.dumps(metadata, separators=(",", ":"))
        if not lines or lines[0] != expected:
            raise ValueError("AK_LANGUAGE_METADATA")
        for line in lines[1:]:
            key, separator, encoded = line.partition("\t")
            if not separator or "\t" in encoded or key in result:
                raise ValueError("AK_LANGUAGE_ROW")
            value, index = [], 0
            while index < len(encoded):
                character = encoded[index]
                if character == "\\":
                    index += 1
                    character = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\"}[encoded[index]]
                value.append(character)
                index += 1
            result[key] = "".join(value)
        return result
    _ak_reference = _ak_read_words(sys.argv[-2])
    _ak_selected = _ak_read_words(sys.argv[-1])
    for _ak_key in AK_OWNED_KEYS:
        _ak_canonical = _ak_reference[_ak_key]
        _ak_selected_value = _ak_selected.get(_ak_key, _ak_canonical)
        if any(character in _ak_canonical + _ak_selected_value for character in "{}"):
            raise ValueError("AK_LANGUAGE_TEMPLATE")
        _ak_display_words[_ak_key] = (_ak_canonical, _ak_selected_value)
except (OSError, UnicodeError, ValueError, KeyError, IndexError):
    _ak_display_words = {}

def _ak_owned(error, key):
    pair = _ak_display_words.get(key)
    if pair is not None and str(error) == pair[0]:
        error._ak_installer_display = pair
    return error

def _ak_hook(kind, error, frames):
    pair = getattr(error, "_ak_installer_display", None)
    if not isinstance(pair, tuple) or len(pair) != 2 or str(error) != pair[0]:
        return _ak_previous_hook(kind, error, frames)
    try:
        rendered = traceback.TracebackException(kind, error, frames)
        rendered._str = pair[1]
        result = "".join(rendered.format(chain=True))
    except Exception:
        return _ak_previous_hook(kind, error, frames)
    sys.stderr.write(result)

sys.excepthook = _ak_hook

source, destination = sys.argv[1:3]
if os.path.dirname(os.path.abspath(source)) != os.path.dirname(os.path.abspath(destination)):
    raise _ak_owned(ValueError("extension stage and destination must share one parent"), 'posix.duplication_state.python_004')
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
    raise _ak_owned(RuntimeError("exclusive same-parent directory rename is unavailable"), 'posix.duplication_state.python_005')
if result != 0:
    error = ctypes.get_errno()
    raise OSError(error, os.strerror(error), destination)
PY
}

quarantine_extension_link() {
  # Split for the same reason as stage_extension_copy: a same-line "$target" expands too early.
  local python="$1" link="$2" expected="$3" target="$4"
  local quarantine="$target/.vscode_ext.ak-link-$$-${RANDOM:-0}"
  AK_EXTENSION_QUARANTINE=""; AK_EXTENSION_QUARANTINE_ERROR=""
  if ! commit_extension_stage "$python" "$link" "$quarantine"; then
    ak_language_assign AK_EXTENSION_QUARANTINE_ERROR 'posix.duplication_state.reason_015'
    return 1
  fi
  if link_matches "$quarantine" "$expected"; then AK_EXTENSION_QUARANTINE="$quarantine"; return 0; fi
  if [ ! -e "$link" ] && [ ! -L "$link" ] && commit_extension_stage "$python" "$quarantine" "$link"; then
    ak_language_assign AK_EXTENSION_QUARANTINE_ERROR 'posix.duplication_state.reason_016'
    return 1
  fi
  AK_EXTENSION_QUARANTINE="$quarantine"
  ak_language_assign AK_EXTENSION_QUARANTINE_ERROR 'posix.duplication_state.reason_017' "$quarantine"
  return 1
}

restore_extension_link_quarantine() {
  local python="$1" quarantine="$2" link="$3" expected="$4"
  AK_EXTENSION_QUARANTINE_ERROR=""
  if ! link_matches "$quarantine" "$expected"; then ak_language_assign AK_EXTENSION_QUARANTINE_ERROR 'posix.duplication_state.reason_018' "$quarantine"; return 1; fi
  if [ -e "$link" ] || [ -L "$link" ]; then ak_language_assign AK_EXTENSION_QUARANTINE_ERROR 'posix.duplication_state.reason_019' "$quarantine"; return 1; fi
  if ! commit_extension_stage "$python" "$quarantine" "$link" || ! link_matches "$link" "$expected"; then ak_language_assign AK_EXTENSION_QUARANTINE_ERROR 'posix.duplication_state.reason_020' "$link"; return 1; fi
}

copy_setup_folder() {
  # Copy a setup folder into a new project, leaving out the source project's installer logs, state and downloads.
  local src="$1" tgt="$2" entry
  mkdir -p "$tgt"
  while IFS= read -r -d '' entry; do
    cp -r "$entry" "$tgt/"
  done < <(find "$src" -mindepth 1 -maxdepth 1 ! \( -type d \( -name logs -o -name state -o -name downloads \) \) -print0)
}
