#!/usr/bin/env bash
# Shared installer helpers for Agent Kaizen POSIX setup scripts.

AK_NAME="Agent Kaizen setup"
AK_REPO_ROOT=""
AK_DEVROOT=""
AK_LOG_ROOT=""
AK_STATE_PATH=""
AK_PLAN_ONLY="${AK_PLAN_ONLY:-0}"
AK_NO_PROGRESS="${AK_NO_PROGRESS:-0}"
AK_NO_NETWORK="${AK_NO_NETWORK:-0}"
AK_NO_EXTERNAL="${AK_NO_EXTERNAL:-0}"
AK_NO_USER_ENV="${AK_NO_USER_ENV:-0}"
AK_ASSUME_YES="${AK_ASSUME_YES:-0}"
AK_NO_INPUT="${AK_NO_INPUT:-0}"
AK_SELF_TEST="${AK_SELF_TEST:-0}"
AK_COMMAND_COUNTER=0
AK_CURRENT_STEP=0
AK_CURRENT_STEP_NAME=""
AK_STEPS=()
AK_STEP_IDS=()
AK_STEP_RECORDS=()
# Per-step user-skip signal (set by ak_step_skipped; read by ak_run_step).
AK_STEP_SKIPPED=0
AK_STEP_SKIP_REASON=""
# Persisted-env accumulators (written to the generated env file by ak_write_env_file).
AK_ENV_PATHS=()
AK_ENV_VARS=()
# sysexits.h-style codes for scripted callers (see cli-design errors-and-exit-codes).
AK_EX_USAGE=64
AK_EX_UNAVAILABLE=69
AK_EX_SOFTWARE=70
AK_EX_TEMPFAIL=75

# Safety selectors are arithmetic flags. Reject malformed environment values
# before a failed numeric comparison can turn a deny gate into a no-op.
for ak_flag_name in AK_PLAN_ONLY AK_NO_PROGRESS AK_NO_NETWORK AK_NO_EXTERNAL AK_NO_USER_ENV AK_ASSUME_YES AK_NO_INPUT AK_SELF_TEST; do
  ak_flag_value="${!ak_flag_name}"
  case "$ak_flag_value" in
    0|1) ;;
    *)
      printf "ERROR: %s must be 0 or 1, got '%s'.\n" "$ak_flag_name" "$ak_flag_value" >&2
      return "$AK_EX_USAGE" 2>/dev/null || exit "$AK_EX_USAGE"
      ;;
  esac
done
unset ak_flag_name ak_flag_value

# ANSI status colors, only when stderr is a TTY and NO_COLOR is unset (cli-design color rules).
AK_C_OK=""; AK_C_SKIP=""; AK_C_WARN=""; AK_C_ERR=""; AK_C_RESET=""
ak_color_init() {
  if [ -z "${NO_COLOR:-}" ] && [ -t 2 ]; then
    AK_C_OK=$'\033[32m'; AK_C_SKIP=$'\033[90m'; AK_C_WARN=$'\033[33m'; AK_C_ERR=$'\033[31m'; AK_C_RESET=$'\033[0m'
  fi
}
ak_color_init

ak_die() {
  # Optional second arg = exit code (defaults to 1; use the AK_EX_* codes for scripted callers).
  printf 'ERROR: %s\n' "$1" >&2
  exit "${2:-1}"
}

ak_step_skipped() {
  # Mark the current step user-skipped; ak_run_step reports SKIPPED instead of OK.
  AK_STEP_SKIPPED=1
  AK_STEP_SKIP_REASON="${1:-}"
  [ -z "${1:-}" ] || printf 'Skipped: %s\n' "$1"
}

ak_step_obj() {
  # Format the public id|name step entry consumed by ak_init and plan/progress helpers.
  printf '%s|%s' "$1" "$2"
}

ak_resolve_devroot() {
  # Resolve explicit input, DEVROOT, then repo parent; echo a raw candidate if canonicalization fails.
  local supplied="${1:-}"
  local repo_root="${2:?repo root required}"
  if [ -n "$supplied" ]; then
    (cd "$supplied" 2>/dev/null && pwd) || printf '%s\n' "$supplied"
    return
  fi
  if [ -n "${DEVROOT:-}" ]; then
    (cd "$DEVROOT" 2>/dev/null && pwd) || printf '%s\n' "$DEVROOT"
    return
  fi
  (cd "$repo_root/.." 2>/dev/null && pwd) || printf '%s\n' "$repo_root/.."
}

ak_init() {
  AK_NAME="$1"
  AK_REPO_ROOT="$2"
  AK_DEVROOT="$3"
  shift 3
  AK_STEPS=("$@")
  AK_STEP_IDS=()
  local entry id name
  for entry in "${AK_STEPS[@]}"; do
    id="${entry%%|*}"
    name="${entry#*|}"
    AK_STEP_IDS+=("$id")
    [ -n "$name" ] || ak_die "invalid empty setup step name for $id"
  done
  AK_LOG_ROOT="$AK_DEVROOT/agent-kaizen-setup/logs"
  AK_STATE_PATH="$AK_DEVROOT/agent-kaizen-setup/setup-state.json"
  if [ "$AK_PLAN_ONLY" -eq 0 ] && [ "$AK_SELF_TEST" -eq 0 ]; then
    mkdir -p "$AK_LOG_ROOT"
  fi
}

ak_json_escape() {
  # Escape one Bash string for a JSON string value, including every representable control character.
  local value="$1" char code i
  for ((i=0; i<${#value}; i++)); do
    char="${value:i:1}"
    case "$char" in
      '"') printf '\\"' ;;
      '\') printf '\\\\' ;;
      $'\b') printf '\\b' ;;
      $'\f') printf '\\f' ;;
      $'\n') printf '\\n' ;;
      $'\r') printf '\\r' ;;
      $'\t') printf '\\t' ;;
      *)
        printf -v code '%d' "'$char"
        if [ "$code" -lt 32 ]; then printf '\\u%04x' "$code"; else printf '%s' "$char"; fi
        ;;
    esac
  done
}

ak_json_bool() {
  [ "$1" -eq 1 ] && printf true || printf false
}

ak_show_plan() {
  printf '\n%s\n' "$AK_NAME"
  printf '  RepoRoot: %s\n' "$AK_REPO_ROOT"
  printf '  DEVROOT : %s\n' "$AK_DEVROOT"
  printf '  Logs    : %s\n\n' "$AK_LOG_ROOT"
  printf 'Planned setup steps:\n'
  local total="${#AK_STEPS[@]}"
  [ "$total" -gt 0 ] || total=1
  local i entry name from to
  for ((i=0; i<${#AK_STEPS[@]}; i++)); do
    entry="${AK_STEPS[$i]}"
    name="${entry#*|}"
    from=$(( i * 100 / total ))
    to=$(( (i + 1) * 100 / total ))
    printf '%2d. %-58s %3d%% -> %3d%%\n' "$((i + 1))" "$name" "$from" "$to"
  done
}

ak_write_plan_json() {
  local path="$1"
  local dir
  dir="$(dirname "$path")"
  mkdir -p "$dir"
  {
    printf '{\n'
    printf '  "installer": "%s",\n' "$(ak_json_escape "$AK_NAME")"
    printf '  "repoRoot": "%s",\n' "$(ak_json_escape "$AK_REPO_ROOT")"
    printf '  "devRoot": "%s",\n' "$(ak_json_escape "$AK_DEVROOT")"
    printf '  "logRoot": "%s",\n' "$(ak_json_escape "$AK_LOG_ROOT")"
    printf '  "planOnly": %s,\n' "$(ak_json_bool "$AK_PLAN_ONLY")"
    printf '  "selfTest": %s,\n' "$(ak_json_bool "$AK_SELF_TEST")"
    printf '  "safety": {"noNetwork": %s, "noExternalActions": %s, "noUserEnvWrites": %s, "noInput": %s},\n' \
      "$(ak_json_bool "$AK_NO_NETWORK")" \
      "$(ak_json_bool "$AK_NO_EXTERNAL")" \
      "$(ak_json_bool "$AK_NO_USER_ENV")" \
      "$(ak_json_bool "$AK_NO_INPUT")"
    printf '  "steps": [\n'
    local i entry id name comma
    for ((i=0; i<${#AK_STEPS[@]}; i++)); do
      entry="${AK_STEPS[$i]}"
      id="${entry%%|*}"
      name="${entry#*|}"
      comma=","
      [ "$i" -eq "$((${#AK_STEPS[@]} - 1))" ] && comma=""
      printf '    {"index": %d, "id": "%s", "name": "%s"}%s\n' "$((i + 1))" "$(ak_json_escape "$id")" "$(ak_json_escape "$name")" "$comma"
    done
    printf '  ]\n'
    printf '}\n'
  } > "$path"
  printf 'Plan JSON written: %s\n' "$path"
}

ak_save_state() {
  [ "$AK_PLAN_ONLY" -eq 0 ] || return 0
  [ "$AK_SELF_TEST" -eq 0 ] || return 0
  mkdir -p "$(dirname "$AK_STATE_PATH")"
  {
    printf '{\n'
    printf '  "installer": "%s",\n' "$(ak_json_escape "$AK_NAME")"
    printf '  "lastRun": "%s",\n' "$(date '+%Y-%m-%dT%H:%M:%S')"
    printf '  "repoRoot": "%s",\n' "$(ak_json_escape "$AK_REPO_ROOT")"
    printf '  "devRoot": "%s",\n' "$(ak_json_escape "$AK_DEVROOT")"
    printf '  "steps": [\n'
    local i comma
    for ((i=0; i<${#AK_STEP_RECORDS[@]}; i++)); do
      comma=","
      [ "$i" -eq "$((${#AK_STEP_RECORDS[@]} - 1))" ] && comma=""
      printf '    %s%s\n' "${AK_STEP_RECORDS[$i]}" "$comma"
    done
    printf '  ]\n'
    printf '}\n'
  } > "$AK_STATE_PATH"
}

ak_progress() {
  [ "$AK_NO_PROGRESS" -eq 0 ] || return 0
  local completed="$1" step="$2" status="$3" name="$4"
  local total="${#AK_STEPS[@]}"
  [ "$total" -gt 0 ] || total=1
  local pct=$(( completed * 100 / total )) c=""
  case "$status" in
    OK) c="$AK_C_OK" ;;
    SKIPPED) c="$AK_C_SKIP" ;;
    FAILED) c="$AK_C_ERR" ;;
    working) c="$AK_C_WARN" ;;
  esac
  printf '[%3d%%] [%d/%d] %s%s%s: %s\n' "$pct" "$step" "$total" "$c" "$status" "$AK_C_RESET" "$name" >&2
}

ak_step_index() {
  # Return the registered 1-based step index; unknown ids fail instead of reusing stale progress state.
  local needle="$1" i entry id
  for ((i=0; i<${#AK_STEPS[@]}; i++)); do
    entry="${AK_STEPS[$i]}"
    id="${entry%%|*}"
    if [ "$id" = "$needle" ]; then
      printf '%d\n' "$((i + 1))"
      return
    fi
  done
  printf 'ERROR: unregistered setup step id: %s\n' "$needle" >&2
  return "$AK_EX_SOFTWARE"
}

ak_run_step() {
  local id="$1" name="$2"
  shift 2
  local step_no before start end elapsed status reason
  step_no="$(ak_step_index "$id")"
  AK_CURRENT_STEP="$step_no"
  AK_CURRENT_STEP_NAME="$name"
  before=$(( step_no - 1 ))
  start="$(date +%s)"
  ak_progress "$before" "$step_no" "working" "$name"
  printf '\n=== [%d/%d] %s ===\n' "$step_no" "${#AK_STEPS[@]}" "$name"
  status="OK"
  reason=""
  AK_STEP_SKIPPED=0
  AK_STEP_SKIP_REASON=""
  if [ "$AK_PLAN_ONLY" -eq 1 ]; then
    printf 'Plan-only: step not executed.\n'
    status="PLAN"
  elif [ "$AK_SELF_TEST" -eq 1 ]; then
    printf 'Self-test: validating step shape only; no external actions.\n'
    status="SELFTEST"
  else
    if ! "$@"; then
      status="FAILED"
      reason="command returned non-zero"
    elif [ "$AK_STEP_SKIPPED" -eq 1 ]; then
      status="SKIPPED"
      reason="$AK_STEP_SKIP_REASON"
    fi
  fi
  end="$(date +%s)"
  elapsed=$(( end - start ))
  AK_STEP_RECORDS+=("{\"id\":\"$(ak_json_escape "$id")\",\"name\":\"$(ak_json_escape "$name")\",\"status\":\"$status\",\"elapsedSeconds\":$elapsed,\"reason\":\"$(ak_json_escape "$reason")\"}")
  ak_save_state
  if [ "$status" = "FAILED" ]; then
    ak_progress "$before" "$step_no" "$status" "$name"
    return 1
  fi
  ak_progress "$step_no" "$step_no" "$status" "$name"
}

ak_assert_external_allowed() {
  if [ "$AK_PLAN_ONLY" -eq 1 ] || [ "$AK_SELF_TEST" -eq 1 ] || [ "$AK_NO_EXTERNAL" -eq 1 ]; then
    ak_die "External command blocked by installer safety mode: $*"
  fi
}

ak_assert_network_allowed() {
  if [ "$AK_PLAN_ONLY" -eq 1 ] || [ "$AK_SELF_TEST" -eq 1 ] || [ "$AK_NO_NETWORK" -eq 1 ]; then
    ak_die "Network request blocked by installer safety mode: $1"
  fi
}

ak_command_log_path() {
  AK_COMMAND_COUNTER=$((AK_COMMAND_COUNTER + 1))
  mkdir -p "$AK_LOG_ROOT"
  local leaf stamp
  leaf="$(basename "$1")"
  leaf="${leaf%.*}"
  leaf="$(printf '%s' "$leaf" | tr -c 'A-Za-z0-9_.-' '_')"
  stamp="$(date '+%Y%m%d-%H%M%S')"
  printf '%s/command-%s-%03d-%s.log' "$AK_LOG_ROOT" "$stamp" "$AK_COMMAND_COUNTER" "$leaf"
}

ak_tail_log() {
  local log="$1" lines="${2:-8}"
  [ -f "$log" ] || return 0
  tail -n "$lines" "$log" 2>/dev/null || true
}

ak_run() {
  # Parse --note/--cwd/--, run one external command asynchronously with logging/spinner, and return its status.
  local note=""
  local cwd=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --note) note="${2:-}"; shift 2 ;;
      --cwd) cwd="${2:-}"; shift 2 ;;
      --) shift; break ;;
      *) break ;;
    esac
  done
  [ $# -gt 0 ] || ak_die "ak_run called without a command"
  ak_assert_external_allowed "$@"
  local log start pid rc spinner frames elapsed
  log="$(ak_command_log_path "$1")"
  {
    printf 'COMMAND:'
    printf ' %q' "$@"
    printf '\nSTARTED: %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')"
    [ -z "$cwd" ] || printf 'WORKDIR: %s\n' "$cwd"
  } > "$log"
  if [ -n "$cwd" ]; then
    if [ ! -d "$cwd" ]; then
      printf 'ERROR: working directory does not exist: %s\nEXIT CODE: 111\n' "$cwd" >> "$log"
      printf 'Command not started: working directory does not exist: %s. Log: %s\n' "$cwd" "$log" >&2
      return 111
    fi
    (cd "$cwd" && "$@" >> "$log" 2>&1) &
  else
    ("$@" >> "$log" 2>&1) &
  fi
  pid=$!
  start="$(date +%s)"
  frames='|/-\'
  while kill -0 "$pid" 2>/dev/null; do
    if [ "$AK_NO_PROGRESS" -eq 0 ]; then
      elapsed=$(( $(date +%s) - start ))
      spinner="${frames:$((elapsed % 4)):1}"
      printf '\r[%s] step %d/%d elapsed %02d:%02d:%02d %s' "$spinner" "$AK_CURRENT_STEP" "${#AK_STEPS[@]}" "$((elapsed/3600))" "$(((elapsed/60)%60))" "$((elapsed%60))" "$AK_CURRENT_STEP_NAME" >&2
    fi
    sleep 1
  done
  wait "$pid"
  rc=$?
  printf '\nFINISHED: %s\nEXIT CODE: %s\n' "$(date '+%Y-%m-%dT%H:%M:%S')" "$rc" >> "$log"
  [ "$AK_NO_PROGRESS" -eq 1 ] || printf '\n' >&2
  if [ "$rc" -ne 0 ]; then
    printf 'Command failed with exit code %s. Log: %s\n' "$rc" "$log" >&2
    ak_tail_log "$log" 12 >&2
    return "$rc"
  fi
  printf '    command completed successfully. Log: %s\n' "$log"
}

ak_sha256_file() {
  # Emit a file's lowercase SHA-256 hex digest using whichever standard tool the host provides
  # (sha256sum on Linux, shasum on macOS, openssl elsewhere). Status 2 means no tool was found.
  local path="$1" digest=''
  if command -v sha256sum >/dev/null 2>&1; then
    digest="$(sha256sum < "$path")" || return 1
    digest="${digest%% *}"
  elif command -v shasum >/dev/null 2>&1; then
    digest="$(shasum -a 256 < "$path")" || return 1
    digest="${digest%% *}"
  elif command -v openssl >/dev/null 2>&1; then
    digest="$(openssl dgst -sha256 < "$path")" || return 1
    digest="${digest##* }"
  else
    return 2
  fi
  digest="$(printf '%s' "$digest" | tr 'A-F' 'a-f')"
  [ "${#digest}" -eq 64 ] || return 1
  case "$digest" in *[!0-9a-f]*) return 1 ;; esac
  printf '%s\n' "$digest"
}

ak_verify_shape() {
  # Confirm an artifact's leading package magic and size floor (mirror of Test-AkDownloadedFile).
  # An HTML error or redirect page served in place of the artifact fails here before it is trusted.
  local path="$1" kind="${2:-}" min="${3:-1}" size magic
  [ -f "$path" ] || return 1
  size="$(wc -c < "$path" 2>/dev/null)" || size=0
  size="${size//[[:space:]]/}"
  case "$size" in ''|*[!0-9]*) size=0 ;; esac
  [ "$size" -ge "$min" ] || return 1
  [ -n "$kind" ] || return 0
  magic="$(dd if="$path" bs=1 count=2 2>/dev/null)"
  case "$kind" in
    zip)   [ "$magic" = 'PK' ] || return 1 ;;   # wheels and archives
    shell) [ "$magic" = '#!' ] || return 1 ;;   # scripts the installer executes
    *) return 1 ;;
  esac
}

ak_reject_download() {
  # Move an artifact that failed verification out of the path any installer step reads, and emit
  # where it went (mirror of Move-AkRejectedDownload). Retained content is the diagnosis evidence.
  # The quarantine is named after the canonical destination, not the partial, so "no partial file
  # survives" stays a checkable invariant and the retained file reads as a rejection.
  local path="$1" base="$2" reason="$3" rejected
  rejected="$base.rejected-$(date '+%Y%m%d-%H%M%S')-$$"
  if mv -f "$path" "$rejected" 2>/dev/null; then
    printf 'REJECTED DOWNLOAD: %s\n  reason: %s\n' "$rejected" "$reason" >&2
    printf '%s' "$rejected"
  else
    rm -f "$path"
    printf 'REJECTED DOWNLOAD: removed %s\n  reason: %s\n' "$path" "$reason" >&2
    printf '(removed)'
  fi
}

ak_download_record() { printf '%s.sha256' "$1"; }

ak_record_download() {
  # Declare the digest of the bytes this installer just promoted, beside the artifact it promoted.
  # ARC-057 holds a transferred file to a SHA-256 that is *declared alongside it* and refuses
  # anything whose declared hash does not recompute. An upstream rolling redirect declares nothing,
  # so the first fetch cannot meet that standard -- but the installer becomes the declaring party the
  # instant it promotes bytes into its own cache, and from then on the cache path meets it in full.
  local out="$1" uri="$2" digest="$3" record
  record="$(ak_download_record "$out")"
  ( umask 077; printf 'sha256=%s\nuri=%s\n' "$digest" "$uri" > "$record" ) 2>/dev/null \
    || printf 'WARNING: could not record the digest of %s; the next run re-fetches it.\n' "$out" >&2
}

ak_recorded_digest() {
  # Emit the digest previously recorded for this cache path, or nothing when no usable record backs
  # it. A record naming a different URI does not vouch for these bytes, and a malformed record
  # vouches for nothing -- both are "no declaration", which makes the cache entry unusable rather
  # than trusted.
  local out="$1" uri="$2" record line digest='' recorded_uri=''
  record="$(ak_download_record "$out")"
  [ -f "$record" ] || return 1
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
      sha256=*) digest="${line#sha256=}" ;;
      uri=*) recorded_uri="${line#uri=}" ;;
    esac
  done < "$record"
  [ "$recorded_uri" = "$uri" ] || return 1
  digest="$(printf '%s' "$digest" | tr 'A-F' 'a-f')"
  [ "${#digest}" -eq 64 ] || return 1
  case "$digest" in *[!0-9a-f]*) return 1 ;; esac
  printf '%s' "$digest"
}

ak_download() {
  # Verified download (POSIX mirror of the Windows Invoke-AkDownload contract). Every artifact
  # carries a verification basis: a pinned SHA-256, an expected package shape, or both -- an
  # unverified artifact is never fetched. The transfer lands on a unique same-directory partial and
  # is verified there, so only bytes that passed are atomically promoted to the cache path. Size
  # and mere existence never accept an artifact, and neither does shape: a cached artifact is
  # accepted only against a digest -- the caller's pin, or the one recorded at its own promotion.
  # Usage: ak_download [--sha256 <64-hex>] [--shape zip|shell] [--min-bytes <n>] <uri> <out>
  local sha256='' shape='' min=1
  while [ $# -gt 0 ]; do
    case "$1" in
      --sha256) sha256="${2:-}"; shift 2 ;;
      --shape) shape="${2:-}"; shift 2 ;;
      --min-bytes) min="${2:-}"; shift 2 ;;
      --) shift; break ;;
      -*) ak_die "ak_download: unknown option: $1" "$AK_EX_USAGE" ;;
      *) break ;;
    esac
  done
  local uri="${1:-}" out="${2:-}"
  [ -n "$uri" ] && [ -n "$out" ] || ak_die "ak_download requires a URI and an output path." "$AK_EX_USAGE"
  case "$min" in ''|*[!0-9]*) ak_die "ak_download --min-bytes must be a whole number of bytes: $min" "$AK_EX_USAGE" ;; esac
  if [ -n "$sha256" ]; then
    sha256="$(printf '%s' "$sha256" | tr 'A-F' 'a-f')"
    [ "${#sha256}" -eq 64 ] || ak_die "ak_download --sha256 must be 64 hexadecimal characters: $uri" "$AK_EX_USAGE"
    case "$sha256" in
      *[!0-9a-f]*) ak_die "ak_download --sha256 must be 64 hexadecimal characters: $uri" "$AK_EX_USAGE" ;;
    esac
  fi
  case "$shape" in
    ''|zip|shell) ;;
    *) ak_die "ak_download --shape must be zip or shell: $shape" "$AK_EX_USAGE" ;;
  esac
  [ -n "$sha256" ] || [ -n "$shape" ] \
    || ak_die "ak_download needs --sha256 <64-hex> or --shape <zip|shell> for $uri; an unverified artifact is never installed." "$AK_EX_USAGE"

  local rejected='' cached='' expected='' observed='' partial='' rc=0
  # Verify pillar: reuse a cached artifact only when it still passes the checks a fresh download
  # must pass, and only against a declared digest. A digest that does not recompute is a rejected
  # artifact, not a cache miss -- refetching it from the same URI would hide a substitution, so
  # quarantine it and stop. A cache entry with no declaration behind it is not reused at all: it did
  # not come from a verified promotion, so shape and size are all that could vouch for it, and those
  # are exactly what "accepted because it exists and is big enough" already means.
  if [ -f "$out" ]; then
    if ak_verify_shape "$out" "$shape" "$min"; then
      expected="$sha256"
      [ -n "$expected" ] || expected="$(ak_recorded_digest "$out" "$uri" || true)"
      if [ -n "$expected" ]; then
        cached="$(ak_sha256_file "$out")" \
          || ak_die "No SHA-256 tool (sha256sum, shasum, or openssl) is available to verify $out." "$AK_EX_UNAVAILABLE"
        if [ "$cached" != "$expected" ]; then
          rejected="$(ak_reject_download "$out" "$out" "cached SHA-256 mismatch (expected $expected, observed $cached)")"
          ak_die "Cached download SHA-256 mismatch for $out: expected $expected, observed $cached. The cached artifact was quarantined at $rejected and nothing was installed from it. Re-run to fetch $uri again, or correct the expected hash." "$AK_EX_SOFTWARE"
        fi
        printf '%s already downloaded: %s\n' "$(basename "$out")" "$out"
        return 0
      fi
      printf '%s carries no recorded digest, so its shape alone does not qualify it for reuse; re-fetching %s.\n' "$(basename "$out")" "$uri" >&2
    fi
  fi

  ak_assert_network_allowed "$uri"
  mkdir -p "$(dirname "$out")"
  partial="$out.partial-$$-${RANDOM}${RANDOM}"
  rm -f "$partial"
  if command -v curl >/dev/null 2>&1; then
    ak_run --note "Downloading with curl; percent and remaining bytes are shown when the server exposes a total." -- curl -L --fail --progress-bar -o "$partial" "$uri" || rc=$?
  elif command -v wget >/dev/null 2>&1; then
    ak_run --note "Downloading with wget; percent and remaining bytes are shown when the server exposes a total." -- wget -O "$partial" "$uri" || rc=$?
  else
    ak_die "Neither curl nor wget is available for download: $uri" "$AK_EX_UNAVAILABLE"
  fi
  if [ "$rc" -ne 0 ]; then
    # An interrupted transfer leaves only the partial, which is discarded rather than promoted.
    rm -f "$partial"
    printf 'Download failed (exit %s); no partial artifact was promoted to %s.\n' "$rc" "$out" >&2
    return "$rc"
  fi

  if ! ak_verify_shape "$partial" "$shape" "$min"; then
    rejected="$(ak_reject_download "$partial" "$out" "downloaded artifact failed its ${shape:-size} check")"
    ak_die "Downloaded artifact from $uri is not a valid ${shape:-artifact} of at least $min bytes; the server most likely returned an error or redirect page. Nothing was promoted to $out and the rejected download was retained at $rejected." "$AK_EX_SOFTWARE"
  fi
  if [ -n "$sha256" ]; then
    observed="$(ak_sha256_file "$partial")" \
      || ak_die "No SHA-256 tool (sha256sum, shasum, or openssl) is available to verify $partial." "$AK_EX_UNAVAILABLE"
    if [ "$observed" != "$sha256" ]; then
      rejected="$(ak_reject_download "$partial" "$out" "SHA-256 mismatch (expected $sha256, observed $observed)")"
      ak_die "Download SHA-256 mismatch for $uri: expected $sha256, observed $observed. Nothing was promoted to $out and the rejected download was retained at $rejected. Confirm the URL and the expected hash, then re-run." "$AK_EX_SOFTWARE"
    fi
  fi
  # Same-directory rename: the cache path only ever holds verified bytes.
  mv -f "$partial" "$out" || ak_die "Could not promote the verified download to $out." "$AK_EX_SOFTWARE"
  [ -n "$observed" ] || observed="$(ak_sha256_file "$out" || true)"
  if [ -n "$observed" ]; then
    # Reporting the digest is what makes an unpinnable artifact pinnable: an operator who wants a
    # reproducible install pins the value this run observed rather than hunting for one upstream.
    ak_record_download "$out" "$uri" "$observed"
    printf '%s verified and cached: %s\n  sha256: %s\n' "$(basename "$out")" "$out" "$observed"
  else
    rm -f "$(ak_download_record "$out")"
    printf '%s verified and cached: %s\n' "$(basename "$out")" "$out"
    printf 'WARNING: no SHA-256 tool is available, so %s carries no recorded digest and the next run re-fetches it.\n' "$out" >&2
  fi
}

ak_resolve_python() {
  local supplied="${1:-}"
  local devroot="${2:?devroot required}"
  if [ -n "$supplied" ]; then
    printf '%s\n' "$supplied"
    return
  fi
  local shared="$devroot/Python/venvs/kaizen/bin/python"
  if [ -x "$shared" ]; then
    printf '%s\n' "$shared"
    return
  fi
  command -v python3 || command -v python || true
}

# ---------------------------------------------------------------------------
# User environment persistence (mirror of the Windows Add-AkPathEntry contract)
# ---------------------------------------------------------------------------
# A single generated file under DEVROOT holds all exports; each login shell rc
# sources it via one managed line. Rewriting the file each call keeps entries
# deduped and idempotent, and a warm re-run is a no-op.

ak_env_file() { printf '%s/agent-kaizen-setup/env.sh' "$AK_DEVROOT"; }

ak_shell_quote() {
  # Emit one POSIX-shell single-quoted word, including embedded quotes/newlines.
  printf "'"
  printf '%s' "$1" | sed "s/'/'\\\\''/g"
  printf "'"
}

ak_write_env_file() {
  [ "$AK_NO_USER_ENV" -eq 0 ] || return 0
  local f v d name value
  f="$(ak_env_file)"
  mkdir -p "$(dirname "$f")"
  {
    printf '# Generated by Agent Kaizen setup. Safe to delete; regenerated on the next setup run.\n'
    for v in "${AK_ENV_VARS[@]:-}"; do
      [ -z "$v" ] && continue
      name="${v%%=*}"
      value="${v#*=}"
      case "$name" in ''|[!A-Za-z_]*|*[!A-Za-z0-9_]*) ak_die "invalid persisted environment variable name: $name" "$AK_EX_USAGE" ;; esac
      printf 'export %s=' "$name"
      ak_shell_quote "$value"
      printf '\n'
    done
    for d in "${AK_ENV_PATHS[@]:-}"; do
      [ -z "$d" ] && continue
      printf 'case ":$PATH:" in *:'
      ak_shell_quote "$d"
      printf ':*) ;; *) export PATH='
      ak_shell_quote "$d"
      printf ':"$PATH" ;; esac\n'
    done
  } > "$f"
  ak_link_env_file
}

ak_link_env_file() {
  [ "$AK_NO_USER_ENV" -eq 0 ] || return 0
  local f rc line quoted marker rc_line replaced tmp
  f="$(ak_env_file)"
  quoted="$(ak_shell_quote "$f")"
  marker='# agent-kaizen-managed-env'
  line="[ -f $quoted ] && . $quoted  $marker"
  # Always seed ~/.profile; only touch ~/.bashrc / ~/.zshrc if they already exist.
  for rc in "$HOME/.profile" "$HOME/.bashrc" "$HOME/.zshrc"; do
    if [ "$rc" = "$HOME/.profile" ] || [ -f "$rc" ]; then
      if [ ! -f "$rc" ]; then
        printf '\n%s\n' "$line" >> "$rc"
        continue
      fi
      grep -qxF "$line" "$rc" 2>/dev/null && continue
      tmp="$rc.agent-kaizen.$$"
      replaced=0
      : > "$tmp"
      while IFS= read -r rc_line || [ -n "$rc_line" ]; do
        if [[ "$rc_line" == *"$marker" || ( "$rc_line" == "[ -f \""* && "$rc_line" == *"  # agent-kaizen" ) ]]; then
          if [ "$replaced" -eq 0 ]; then printf '%s\n' "$line" >> "$tmp"; replaced=1; fi
        else
          printf '%s\n' "$rc_line" >> "$tmp"
        fi
      done < "$rc"
      if [ "$replaced" -eq 0 ]; then printf '\n%s\n' "$line" >> "$tmp"; fi
      cat "$tmp" > "$rc"
      rm -f "$tmp"
    fi
  done
}

ak_add_path_entry() {
  # Add DIR to the current process PATH now, and persist it (deduped) for future shells.
  # A missing DIR is a no-op, so calling this for a not-yet-created toolchain dir is safe.
  local dir="$1" d
  [ -n "$dir" ] || return 0
  [ -d "$dir" ] || return 0
  case ":$PATH:" in *":$dir:"*) ;; *) PATH="$dir:$PATH"; export PATH ;; esac
  for d in "${AK_ENV_PATHS[@]:-}"; do [ "$d" = "$dir" ] && return 0; done
  AK_ENV_PATHS+=("$dir")
  ak_write_env_file
}

ak_persist_env() {
  # Set NAME=VALUE now and persist it for future shells (replacing any prior value).
  local name="$1" value="$2" e kept=()
  [ -n "$name" ] || return 0
  case "$name" in [!A-Za-z_]*|*[!A-Za-z0-9_]*) ak_die "invalid environment variable name: $name" "$AK_EX_USAGE" ;; esac
  export "$name=$value"
  for e in "${AK_ENV_VARS[@]:-}"; do
    [ -z "$e" ] && continue
    [ "${e%%=*}" = "$name" ] && continue
    kept+=("$e")
  done
  kept+=("$name=$value")
  AK_ENV_VARS=("${kept[@]}")
  ak_write_env_file
}

# ---------------------------------------------------------------------------
# Rust toolchain (for building pyturso from source when no wheel is available)
# ---------------------------------------------------------------------------
AK_COMMON_SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=installer-common-posix/tooling.sh
source "$AK_COMMON_SOURCE_DIR/installer-common-posix/tooling.sh"
unset AK_COMMON_SOURCE_DIR
