#!/usr/bin/env bash
# Sourcing this helper declares pure catalogue functions only.
AK_LANGUAGE_ROOT="${BASH_SOURCE[0]%/*}/languages"
AK_SELECTED_LANGUAGE=english
AK_LANGUAGE_KEYS=()
AK_LANGUAGE_REFERENCE=()
AK_LANGUAGE_WORDS=()
AK_LANGUAGE_RESULT=""
AK_LANGUAGE_FIELDS=""
AK_LANGUAGE_INDEX=-1
AK_LANGUAGE_RETAINED_NAMES=()
AK_LANGUAGE_RETAINED_CANONICAL=()
AK_LANGUAGE_RETAINED_DISPLAY=()
AK_LANGUAGE_STEP_IDS=()
AK_LANGUAGE_STEP_KEYS=()

ak_language_error() {
  printf '%s\n' "$1" >&2
  return 78
}

ak_language_utf8() {
  local LC_ALL=C value="$1" i code remaining=0 low=128 high=191
  for ((i=0; i<${#value}; i++)); do
    printf -v code '%d' "'${value:i:1}"
    if [ "$remaining" -gt 0 ]; then
      [ "$code" -ge "$low" ] && [ "$code" -le "$high" ] || return 1
      remaining=$((remaining - 1)); low=128; high=191
    elif [ "$code" -le 127 ]; then :
    elif [ "$code" -ge 194 ] && [ "$code" -le 223 ]; then remaining=1
    elif [ "$code" -ge 224 ] && [ "$code" -le 239 ]; then
      remaining=2
      [ "$code" -ne 224 ] || low=160
      [ "$code" -ne 237 ] || high=159
    elif [ "$code" -ge 240 ] && [ "$code" -le 244 ]; then
      remaining=3
      [ "$code" -ne 240 ] || low=144
      [ "$code" -ne 244 ] || high=143
    else return 1
    fi
  done
  [ "$remaining" -eq 0 ]
}

ak_language_decode() {
  local value="$1" i character
  AK_LANGUAGE_RESULT=""
  for ((i=0; i<${#value}; i++)); do
    character="${value:i:1}"
    if [ "$character" != '\' ]; then AK_LANGUAGE_RESULT+="$character"; continue; fi
    i=$((i + 1))
    [ "$i" -lt "${#value}" ] || return 1
    case "${value:i:1}" in
      '\') AK_LANGUAGE_RESULT+='\' ;;
      n) AK_LANGUAGE_RESULT+=$'\n' ;;
      r) AK_LANGUAGE_RESULT+=$'\r' ;;
      t) AK_LANGUAGE_RESULT+=$'\t' ;;
      *) return 1 ;;
    esac
  done
}

ak_language_fields() {
  local template="$1" i character next field start
  local present=()
  AK_LANGUAGE_FIELDS=""
  for ((i=0; i<${#template}; i++)); do
    character="${template:i:1}"
    case "$character" in '{'|'}') ;; *) continue ;; esac
    next="${template:$((i + 1)):1}"
    if [ "$next" = "$character" ]; then i=$((i + 1)); continue; fi
    [ "$character" = '{' ] || return 1
    start=$((i + 1)); i=$start
    while [ "$i" -lt "${#template}" ] && [ "${template:i:1}" != '}' ]; do i=$((i + 1)); done
    [ "$i" -lt "${#template}" ] || return 1
    field="${template:start:$((i - start))}"
    case "$field" in ''|*[!0-9]*|0[0-9]*|???*) return 1 ;; esac
    [ "$field" -le 63 ] || return 1
    present[$field]=1
  done
  for ((i=0; i<64; i++)); do
    [ "${present[$i]:-0}" -eq 0 ] || AK_LANGUAGE_FIELDS+="$i,"
  done
}

ak_language_find() {
  local key="$1" i
  AK_LANGUAGE_INDEX=-1
  for ((i=0; i<${#AK_LANGUAGE_KEYS[@]}; i++)); do
    if [ "${AK_LANGUAGE_KEYS[$i]}" = "$key" ]; then AK_LANGUAGE_INDEX=$i; return 0; fi
  done
  return 1
}

ak_language_read() {
  local language="$1" mode="$2" root="$AK_LANGUAGE_ROOT" topic file contents line key value fields expected
  case "$language" in ''|[!a-z]*|*[!a-z0-9_]*) ak_language_error AK_LANGUAGE_NAME; return 78 ;; esac
  [ -d "$root" ] && [ ! -L "$root" ] && [ -d "$root/$language" ] && [ ! -L "$root/$language" ] \
    || { ak_language_error AK_LANGUAGE_PATH; return 78; }
  local loaded=()
  for topic in selectors_arguments choices help; do
    file="$root/$language/${language}_$topic.tsv"
    [ -f "$file" ] && [ ! -L "$file" ] || { ak_language_error AK_LANGUAGE_PATH; return 78; }
    # A successful NUL-delimited read found an unrepresentable byte. EOF is the expected result.
    contents=""
    if IFS= read -r -d '' contents < "$file"; then ak_language_error AK_LANGUAGE_NUL; return 78; fi
    ak_language_utf8 "$contents" || { ak_language_error AK_LANGUAGE_UTF8; return 78; }
    contents="${contents//$'\r\n'/$'\n'}"
    expected='# kaizen-language-pack {"kind":"language_pack","language":"'"$language"'","schema_version":1,"role":"messages"}'
    [ "${contents%%$'\n'*}" = "$expected" ] || { ak_language_error AK_LANGUAGE_METADATA; return 78; }
    contents="${contents#*$'\n'}"
    while IFS= read -r line || [ -n "$line" ]; do
      [ -n "$line" ] || continue
      case "$line" in *$'\t'*) ;; *) ak_language_error AK_LANGUAGE_ROW; return 78 ;; esac
      key="${line%%$'\t'*}"; value="${line#*$'\t'}"
      case "$key" in ''|[!a-z]*|*[!a-z0-9_.-]*) ak_language_error AK_LANGUAGE_KEY; return 78 ;; esac
      case "$value" in *$'\t'*|*$'\r'*) ak_language_error AK_LANGUAGE_ROW; return 78 ;; esac
      ak_language_decode "$value" || { ak_language_error AK_LANGUAGE_ESCAPE; return 78; }
      value="$AK_LANGUAGE_RESULT"
      ak_language_fields "$value" || { ak_language_error AK_LANGUAGE_TEMPLATE; return 78; }
      fields="$AK_LANGUAGE_FIELDS"
      if [ "$mode" = reference ]; then
        if ak_language_find "$key"; then ak_language_error AK_LANGUAGE_KEY; return 78; fi
        AK_LANGUAGE_KEYS+=("$key"); AK_LANGUAGE_REFERENCE+=("$value"); AK_LANGUAGE_WORDS+=("$value")
      else
        ak_language_find "$key" || { ak_language_error AK_LANGUAGE_UNKNOWN_KEY; return 78; }
        [ "${loaded[$AK_LANGUAGE_INDEX]:-0}" -eq 0 ] || { ak_language_error AK_LANGUAGE_KEY; return 78; }
        loaded[$AK_LANGUAGE_INDEX]=1
        ak_language_fields "${AK_LANGUAGE_REFERENCE[$AK_LANGUAGE_INDEX]}" || return 78
        expected="$AK_LANGUAGE_FIELDS"
        [ "$expected" = "$fields" ] || { ak_language_error AK_LANGUAGE_CAPTURES; return 78; }
        AK_LANGUAGE_WORDS[$AK_LANGUAGE_INDEX]="$value"
      fi
    done <<< "$contents"
  done
}

ak_language_domains() {
  local i j key domain value other
  for ((i=0; i<${#AK_LANGUAGE_KEYS[@]}; i++)); do
    key="${AK_LANGUAGE_KEYS[$i]}"
    case "$key" in alias.*|choice.*) ;; *) continue ;; esac
    domain="${key%.*}"
    for value in "${AK_LANGUAGE_REFERENCE[$i]}" "${AK_LANGUAGE_WORDS[$i]}"; do
      case "$value" in ''|*' '*|*$'\t'*|*$'\r'*|*$'\n'*|*'='*|*'\'*|*'{'*|*'}'*)
        ak_language_error AK_LANGUAGE_TOKEN; return 78 ;;
      esac
      for ((j=0; j<i; j++)); do
        other="${AK_LANGUAGE_KEYS[$j]}"
        [ "${other%.*}" = "$domain" ] || continue
        if [ "$value" = "${AK_LANGUAGE_REFERENCE[$j]}" ] || [ "$value" = "${AK_LANGUAGE_WORDS[$j]}" ]; then
          ak_language_error AK_LANGUAGE_COLLISION; return 78
        fi
      done
    done
  done
}

ak_language_init() {
  local selected="${1:-${AK_LANGUAGE_PACK:-english}}"
  AK_LANGUAGE_KEYS=(); AK_LANGUAGE_REFERENCE=(); AK_LANGUAGE_WORDS=()
  ak_language_read english reference || return $?
  [ "${#AK_LANGUAGE_KEYS[@]}" -gt 0 ] || { ak_language_error AK_LANGUAGE_EMPTY; return 78; }
  if [ "$selected" != english ]; then ak_language_read "$selected" selected || return $?; fi
  ak_language_domains || return $?
  AK_SELECTED_LANGUAGE="$selected"
}

ak_language_render() {
  local mode="$1" key="$2" template i character start field
  shift 2
  local captures=("$@")
  ak_language_find "$key" || { ak_language_error AK_LANGUAGE_MISSING_KEY; return 78; }
  template="${AK_LANGUAGE_WORDS[$AK_LANGUAGE_INDEX]}"
  [ "$mode" != reference ] || template="${AK_LANGUAGE_REFERENCE[$AK_LANGUAGE_INDEX]}"
  AK_LANGUAGE_RESULT=""
  for ((i=0; i<${#template}; i++)); do
    character="${template:i:1}"
    case "$character" in '{'|'}') ;; *) AK_LANGUAGE_RESULT+="$character"; continue ;; esac
    if [ "${template:$((i + 1)):1}" = "$character" ]; then
      AK_LANGUAGE_RESULT+="$character"; i=$((i + 1)); continue
    fi
    start=$((i + 1)); i=$start
    while [ "${template:i:1}" != '}' ]; do i=$((i + 1)); done
    field="${template:start:$((i - start))}"
    [ "$field" -lt "${#captures[@]}" ] || { ak_language_error AK_LANGUAGE_CAPTURE_REQUIRED; return 78; }
    AK_LANGUAGE_RESULT+="${captures[$field]}"
  done
}

ak_word() {
  ak_language_render selected "$@" || return $?
  printf '%s' "$AK_LANGUAGE_RESULT"
}

ak_reference_word() {
  ak_language_render reference "$@" || return $?
  printf '%s' "$AK_LANGUAGE_RESULT"
}

ak_language_select_arguments() {
  # The generated entry point supplies its exact value-taking option spellings.
  # Only presentation selectors are removed; every other argument remains opaque.
  local value_options="$1" token selected="${AK_LANGUAGE_PACK:-english}"
  shift
  AK_LANGUAGE_ARGUMENTS=()
  while [ "$#" -gt 0 ]; do
    token="$1"; shift
    case "$token" in
      --language-pack|--idioma)
        [ "$#" -gt 0 ] && [ -n "$1" ] || { ak_language_error AK_LANGUAGE_NAME; return 78; }
        selected="$1"; shift ;;
      --)
        AK_LANGUAGE_ARGUMENTS+=("$token")
        while [ "$#" -gt 0 ]; do AK_LANGUAGE_ARGUMENTS+=("$1"); shift; done ;;
      *)
        AK_LANGUAGE_ARGUMENTS+=("$token")
        case " $value_options " in
          *" $token "*)
            if [ "$#" -gt 0 ]; then AK_LANGUAGE_ARGUMENTS+=("$1"); shift; fi ;;
        esac ;;
    esac
  done
  ak_language_init "$selected"
}

ak_language_choice() {
  local domain="$1" value="$2" i prefix="choice.$1."
  for ((i=0; i<${#AK_LANGUAGE_KEYS[@]}; i++)); do
    case "${AK_LANGUAGE_KEYS[$i]}" in "$prefix"*) ;; *) continue ;; esac
    if [ "$value" = "${AK_LANGUAGE_REFERENCE[$i]}" ] || [ "$value" = "${AK_LANGUAGE_WORDS[$i]}" ]; then
      printf '%s' "${AK_LANGUAGE_REFERENCE[$i]}"
      return 0
    fi
  done
  printf '%s' "$value"
}

ak_language_assign() {
  local ak_retained_name="$1" ak_retained_key="$2" ak_retained_canonical ak_retained_display ak_retained_i
  shift 2
  case "$ak_retained_name" in ''|[!A-Z_]*|*[!A-Z0-9_]*) return 78 ;; esac
  ak_language_render reference "$ak_retained_key" "$@" || return $?
  ak_retained_canonical="$AK_LANGUAGE_RESULT"
  ak_language_render selected "$ak_retained_key" "$@" || return $?
  ak_retained_display="$AK_LANGUAGE_RESULT"
  for ((ak_retained_i=0; ak_retained_i<${#AK_LANGUAGE_RETAINED_NAMES[@]}; ak_retained_i++)); do
    [ "${AK_LANGUAGE_RETAINED_NAMES[$ak_retained_i]}" != "$ak_retained_name" ] || break
  done
  AK_LANGUAGE_RETAINED_NAMES[$ak_retained_i]="$ak_retained_name"
  AK_LANGUAGE_RETAINED_CANONICAL[$ak_retained_i]="$ak_retained_canonical"
  AK_LANGUAGE_RETAINED_DISPLAY[$ak_retained_i]="$ak_retained_display"
  printf -v "$ak_retained_name" '%s' "$ak_retained_canonical"
}

ak_language_retained() {
  local name="$1" canonical="$2" i
  for ((i=0; i<${#AK_LANGUAGE_RETAINED_NAMES[@]}; i++)); do
    if [ "${AK_LANGUAGE_RETAINED_NAMES[$i]}" = "$name" ] && [ "${AK_LANGUAGE_RETAINED_CANONICAL[$i]}" = "$canonical" ]; then
      printf '%s' "${AK_LANGUAGE_RETAINED_DISPLAY[$i]}"
      return 0
    fi
  done
  printf '%s' "$canonical"
}

ak_language_declared() {
  local key="$1" canonical="$2"
  if ak_language_find "$key" && [ "${AK_LANGUAGE_REFERENCE[$AK_LANGUAGE_INDEX]}" = "$canonical" ]; then
    ak_word "$key"
  else
    printf '%s' "$canonical"
  fi
}

ak_language_status() {
  local key=""
  case "$1" in
    OK) key=ok ;; SKIPPED) key=skipped ;; FAILED) key=failed ;; working) key=working ;;
    PLAN) key=plan ;; SELFTEST) key=selftest ;;
  esac
  if [ -n "$key" ]; then ak_word "common.status.$key"; else printf '%s' "$1"; fi
}

ak_language_step() {
  local id="$1" canonical="$2" i
  for ((i=0; i<${#AK_LANGUAGE_STEP_IDS[@]}; i++)); do
    if [ "${AK_LANGUAGE_STEP_IDS[$i]}" = "$id" ]; then
      ak_language_declared "${AK_LANGUAGE_STEP_KEYS[$i]}" "$canonical"
      return $?
    fi
  done
  printf '%s' "$canonical"
}

ak_language_yes_prefix() {
  local value="$1" key prefix
  case "$value" in [Yy]*) return 0 ;; esac
  for key in common.confirm.prefix_lower common.confirm.prefix_upper; do
    ak_language_find "$key" || return 1
    prefix="${AK_LANGUAGE_WORDS[$AK_LANGUAGE_INDEX]}"
    case "$value" in "$prefix"*) return 0 ;; esac
  done
  return 1
}
