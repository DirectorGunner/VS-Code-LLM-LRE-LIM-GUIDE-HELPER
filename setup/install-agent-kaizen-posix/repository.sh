# Bounded POSIX installer functions: repository.

step_preflight() {
  printf 'DEVROOT: %s\n' "$DEVROOT"
  printf "$(ak_word 'posix.repository.message_002')" "$REPO_URL"
  [ -z "$REF" ] || printf "$(ak_word 'posix.repository.message_003')" "$REF"
}

step_prereqs() {
  PKG=""
  for c in apt-get dnf yum pacman zypper brew; do
    if have "$c"; then PKG="$c"; break; fi
  done
  if have git && py_ok; then
    printf 'git    : %s\n' "$(git --version)"
    printf 'python : %s\n' "$(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])')"
  else
    [ -n "$PKG" ] || manual_prereqs "$(ak_word 'posix.repository.message_006')"
    install_pkgs
    if [ "$PKG" = "brew" ] && ! have git; then
      [ -x /opt/homebrew/bin/brew ] && eval "$(/opt/homebrew/bin/brew shellenv)"
      [ -x /usr/local/bin/brew ] && eval "$(/usr/local/bin/brew shellenv)"
    fi
    have git || manual_prereqs "git"
    py_ok || manual_prereqs "$(ak_word 'posix.repository.message_008')"
    printf 'git    : %s\n' "$(git --version)"
    printf 'python : %s\n' "$(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])')"
  fi
  ensure_ca_certs
  # The C build toolchain is only needed to compile Turso from source; skip it when Turso will come
  # from its prebuilt wheel (the common case, TOOL_RUST=0).
  if [ "$TOOL_RUST" -eq 1 ]; then ensure_build_toolchain; fi
}

step_devroot() {
  mkdir -p "$DEVROOT"
  mkdir -p "$LOG_ROOT"
  printf "$(ak_word 'posix.repository.message_011')" "$DEVROOT"
}

sync_existing() {
  if [ -n "$REF" ]; then
    assert_network "git fetch"
    run_cmd --note "Fetching tags before checking out the requested ref." git -C "$REPO_PATH" fetch --tags --quiet origin || true
    run_cmd --note "Checking out requested Agent Kaizen ref." git -C "$REPO_PATH" checkout "$REF" || printf "$(ak_word 'posix.repository.message_012')" "$REF"
  else
    assert_network "git pull"
    run_cmd --note "Fast-forwarding an existing Agent Kaizen checkout." git -C "$REPO_PATH" pull --ff-only || printf "$(ak_word 'posix.repository.message_013')"
  fi
}

step_clone() {
  REPO_PATH="$DEVROOT/$REPO_NAME"
  if [ -f "$REPO_PATH/kaizen.py" ]; then
    printf "$(ak_word 'posix.repository.message_014')" "$REPO_PATH"
    [ -d "$REPO_PATH/.git" ] && sync_existing
  elif [ -d "$REPO_PATH/.git" ]; then
    sync_existing
  elif [ -e "$REPO_PATH" ] && ! only_setup_folder "$REPO_PATH"; then
    die "$(ak_word 'posix.repository.message_015' "$REPO_PATH")"
  else
    assert_network "$REPO_URL"
    start_in_place
  fi
  printf "$(ak_word 'posix.repository.message_016')" "$REPO_PATH"
}

# True when a folder holds nothing but the setup folder that earlier installer steps write their logs into.
only_setup_folder() {
  [ -d "$1" ] && [ -z "$(find "$1" -mindepth 1 -maxdepth 1 ! \( -type d -name setup \) -print)" ]
}

# git clone refuses a non-empty folder and the setup folder is already in place, so the repository starts beside it.
# A failed start removes its partial .git folder so a rerun starts over instead of reusing an empty repository.
start_in_place() {
  if run_cmd --note "Starting the Agent Kaizen repository beside its setup folder." git init "$REPO_PATH" &&
    run_cmd --note "Adding the Agent Kaizen source as origin." git -C "$REPO_PATH" remote add origin "$REPO_URL" &&
    run_cmd --note "Fetching Agent Kaizen repository data." git -C "$REPO_PATH" fetch --tags origin &&
    checkout_start_ref; then
    return 0
  fi
  rm -rf "$REPO_PATH/.git"
  die "$(ak_word 'posix.repository.message_017' "$REPO_PATH")"
}

# Check out the requested ref, else the default branch of origin with upstream tracking.
checkout_start_ref() {
  if [ -n "$REF" ]; then
    run_cmd --note "Checking out requested Agent Kaizen ref." git -C "$REPO_PATH" checkout "$REF"
    return
  fi
  local branch
  run_cmd --note "Resolving the default branch of origin." git -C "$REPO_PATH" remote set-head origin --auto || return
  branch="$(git -C "$REPO_PATH" symbolic-ref --short refs/remotes/origin/HEAD)" || return
  run_cmd --note "Checking out the default Agent Kaizen branch with upstream tracking." git -C "$REPO_PATH" checkout --track "$branch"
}

step_handoff() {
  REPO_PATH="$DEVROOT/$REPO_NAME"
  [ -f "$REPO_PATH/setup/setup.sh" ] || die "$(ak_word 'posix.repository.message_018' "$REPO_PATH")"
  args=("$REPO_PATH/setup/setup.sh" "$DEVROOT" --language-pack "$AK_SELECTED_LANGUAGE")
  [ "$AK_NO_PROGRESS" -eq 0 ] || args+=("--no-progress")
  [ "$AK_NO_NETWORK" -eq 0 ] || args+=("--no-network")
  [ "$AK_NO_EXTERNAL" -eq 0 ] || args+=("--no-external-actions")
  [ "$AK_NO_USER_ENV" -eq 0 ] || args+=("--no-user-env-writes")
  [ "$AK_ASSUME_YES" -eq 0 ] || args+=("--assume-yes")
  [ "$AK_NO_INPUT" -eq 0 ] || args+=("--no-input")
  # Pass the resolved Rust/toolchain choice to the repo-local engine (drives its rust + deps steps).
  export AK_TOOL_RUST="$TOOL_RUST"
  export AK_PROJECT_NAME="$REPO_NAME"
  bash "${args[@]}"
}

# --- Duplication (make a new project from an existing agent-kaizen) -----------
# Engine/support = LINKED (shared codebase); customizable files = COPIED (per-project, editable). The
# result has agent-kaizen's layout, each entry either a link or a real copy, never a blanket copy.
DUP_LINK_ITEMS=(kaizen.py kaizen_components requirements-kaizen.txt)
DUP_COPY_ITEMS=(AGENTS.md CLAUDE.md README.md setup evals docs LICENSE .gitignore .gitattributes .prettierrc.json .prettierignore)

direct_child_paths() {
  [ -d "$DEVROOT" ] || return 0
  find "$DEVROOT" -mindepth 1 -maxdepth 1 \( -type d -o -type l \) -print0
}

is_source_project() {
  local p="$1"
  [ -d "$p" ] && [ ! -L "$p" ] && [ -e "$p/.git" ] && [ -f "$p/kaizen.py" ] && [ ! -L "$p/kaizen.py" ] && [ -d "$p/kaizen_components" ]
}

detect_source_project() {
  # Prefer the explicitly named repo, otherwise discover one eligible renamed direct child; ambiguity fails closed.
  local preferred="$DEVROOT/$REPO_NAME" p candidates=()
  if is_source_project "$preferred"; then printf '%s' "$preferred"; return 0; fi
  while IFS= read -r -d '' p; do
    if is_source_project "$p"; then candidates+=("$p"); fi
  done < <(direct_child_paths)
  if [ "${#candidates[@]}" -eq 1 ]; then printf '%s' "${candidates[0]}"; return 0; fi
  if [ "${#candidates[@]}" -gt 1 ]; then die "$(ak_word 'posix.repository.message_019')" 64; fi
}

set_dup_steps() {
  STEPS=(
    "preflight|Resolve DEVROOT and source project"
    "prereqs|Validate git and Python 3.12+"
    "create|Create the new project (link engine, copy customizable files)"
    "venv|Select or create the Python venv"
    "extension|Apply linked or copied extension ownership"
    "wrapper|Write the project wrapper"
    "db|Initialize the new project's Kaizen DB"
    "skills|Select and link skills"
    "workspace|Generate VS Code workspace and launcher"
    "summary|Print completion summary"
  )
  AK_LANGUAGE_STEP_IDS=('preflight' 'prereqs' 'create' 'venv' 'extension' 'wrapper' 'db' 'skills' 'workspace' 'summary')
  AK_LANGUAGE_STEP_KEYS=('posix.step.duplicate.preflight' 'posix.step.duplicate.prereqs' 'posix.step.duplicate.create' 'posix.step.duplicate.venv' 'posix.step.duplicate.extension' 'posix.step.duplicate.wrapper' 'posix.step.duplicate.db' 'posix.step.duplicate.skills' 'posix.step.duplicate.workspace' 'posix.step.duplicate.summary')
}

read_extension_choice() {
  # Collect the reversible extension ownership choice; copied identities are explicit and scriptable.
  local choice=""
  while :; do
    printf "$(ak_word 'posix.repository.message_020')" >&2
    read -r choice || choice=""
    [ -n "$choice" ] || choice=1
    case "$choice" in 1) AK_EXTENSION_MODE=link; return 0 ;; 2) AK_EXTENSION_MODE=copy; break ;; *) printf "$(ak_word 'posix.repository.message_021')" >&2 ;; esac
  done
  if [ -z "$AK_EXTENSION_ID" ]; then printf "$(ak_word 'posix.repository.message_022')" >&2; read -r AK_EXTENSION_ID; fi
  if [ -z "$AK_EXTENSION_DISPLAY_NAME" ]; then printf "$(ak_word 'posix.repository.message_023')" >&2; read -r AK_EXTENSION_DISPLAY_NAME; fi
}

read_project_name() {
  # $1 = prompt, $2 = default (may be empty). Echo a valid name to stdout; prompt/errors to stderr
  # so this can be used in $(...). Mirrors the Windows Read-AkProjectName.
  local prompt="$1" def="$2" name=""
  while [ -z "$name" ]; do
    if [ -n "$def" ]; then printf '%s [%s]: ' "$prompt" "$def" >&2; else printf '%s: ' "$prompt" >&2; fi
    if ! read -r name; then name="$def"; fi
    [ -n "$name" ] || name="$def"
    case "$name" in
      ""|.|..|*[!A-Za-z0-9._-]*) printf "$(ak_word 'posix.repository.message_024')" >&2; name="" ;;
    esac
  done
  printf '%s' "$name"
}

maybe_offer_duplication() {
  # Decide fresh-install-with-optional-rename vs duplicate-from-existing, before the normal steps.
  # Mirrors the Windows Resolve-AkProjectMode (3-option duplication menu + fresh-install rename prompt).
  AK_SOURCE_PROJECT="$(detect_source_project)"
  if [ -n "$AK_DUPLICATE" ]; then
    [ -n "$AK_SOURCE_PROJECT" ] || AK_SOURCE_PROJECT="$DEVROOT/$REPO_NAME"
    return 0
  fi
  if [ "$AK_SELF_TEST" -eq 1 ]; then return 0; fi
  local interactive=0
  if [ "$AK_NO_INPUT" -eq 0 ] && [ -t 0 ]; then interactive=1; fi

  if [ -n "$AK_SOURCE_PROJECT" ]; then
    if [ "$interactive" -eq 0 ]; then return 0; fi
    printf "$(ak_word 'posix.repository.message_025')" "$AK_SOURCE_PROJECT" >&2
    printf "$(ak_word 'posix.repository.message_026')" >&2
    printf "$(ak_word 'posix.repository.message_027')" >&2
    printf "$(ak_word 'posix.repository.message_028')" >&2
    printf "$(ak_word 'posix.repository.message_029')" >&2
    local choice=""
    while :; do
      printf "$(ak_word 'posix.repository.message_030')" >&2
      read -r choice || choice=""
      [ -n "$choice" ] || choice=3
      case "$choice" in 1|2|3) break ;; *) printf "$(ak_word 'posix.repository.message_031')" >&2 ;; esac
    done
    if [ "$choice" = "3" ]; then return 0; fi
    AK_DUPLICATE="$(read_project_name "$(ak_word 'posix.repository.prompt.new_project')" '')"
    # Option 2 gets its own venv (named after the project); option 1 shares the kaizen venv.
    if [ "$choice" = "2" ]; then AK_NEW_VENV="$AK_DUPLICATE"; fi
    if [ "$AK_EXTENSION_MODE_EXPLICIT" -eq 0 ]; then read_extension_choice; fi
    return 0
  fi

  # Fresh install: let an interactive user choose the project folder/workspace name (rename).
  if [ "$interactive" -eq 1 ] && [ "$AK_NAME_EXPLICIT" -eq 0 ]; then
    REPO_NAME="$(read_project_name "$(ak_word 'posix.repository.prompt.project')" "$REPO_NAME")"
  fi
}

