#!/usr/bin/env bash
# Download helpers of the Agent Kaizen POSIX setup scripts: shape checks, rejection records, recorded digests and the
# download itself. Sourced by installer-common.sh, which defines the globals and the helpers these functions call.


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
    printf "$(ak_word 'common.bash.installer_common.message_039')" "$rejected" "$reason" >&2
    printf '%s' "$rejected"
  else
    rm -f "$path"
    printf "$(ak_word 'common.bash.installer_common.message_040')" "$path" "$reason" >&2
    printf '(removed)'
  fi
}

ak_download_shape_text() {
  if [ -n "$1" ]; then printf '%s' "$1"; else ak_word "common.bash.download.$2"; fi
}

ak_rejected_display() {
  # This exact producer's return contract is a generated quarantine pathname or this sentinel.
  if [ "$1" = '(removed)' ]; then ak_word common.bash.download.removed; else printf '%s' "$1"; fi
}

ak_download_record() { printf '%s.sha256' "$1"; }

ak_record_download() {
  # Declare the digest of the bytes this installer just promoted, beside the artifact it promoted.
  # FLT-200 holds a transferred file to a SHA-256 that is *declared alongside it* and refuses
  # anything whose declared hash does not recompute. An upstream rolling redirect declares nothing,
  # so the first fetch cannot meet that standard, but the installer becomes the declaring party the
  # instant it promotes bytes into its own cache, and from then on the cache path meets it in full.
  local out="$1" uri="$2" digest="$3" record
  record="$(ak_download_record "$out")"
  ( umask 077; printf 'sha256=%s\nuri=%s\n' "$digest" "$uri" > "$record" ) 2>/dev/null \
    || printf "$(ak_word 'common.bash.installer_common.message_044')" "$out" >&2
}

ak_recorded_digest() {
  # Emit the digest previously recorded for this cache path, or nothing when no usable record backs
  # it. A record naming a different URI does not vouch for these bytes, and a malformed record
  # vouches for nothing, both are "no declaration", which makes the cache entry unusable rather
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
  # carries a verification basis: a pinned SHA-256, an expected package shape, or both, an
  # unverified artifact is never fetched. The transfer lands on a unique same-directory partial and
  # is verified there, so only bytes that passed are atomically promoted to the cache path. Size
  # and mere existence never accept an artifact, and neither does shape: a cached artifact is
  # accepted only against a digest, the caller's pin, or the one recorded at its own promotion.
  # Usage: ak_download [--sha256 <64-hex>] [--shape zip|shell] [--min-bytes <n>] <uri> <out>
  local sha256='' shape='' min=1
  while [ $# -gt 0 ]; do
    case "$1" in
      --sha256) sha256="${2:-}"; shift 2 ;;
      --shape) shape="${2:-}"; shift 2 ;;
      --min-bytes) min="${2:-}"; shift 2 ;;
      --) shift; break ;;
      -*) ak_die "$(ak_word 'common.bash.installer_common.message_045' "$1")" "$AK_EX_USAGE" ;;
      *) break ;;
    esac
  done
  local uri="${1:-}" out="${2:-}"
  [ -n "$uri" ] && [ -n "$out" ] || ak_die "$(ak_word 'common.bash.installer_common.message_046')" "$AK_EX_USAGE"
  case "$min" in ''|*[!0-9]*) ak_die "$(ak_word 'common.bash.installer_common.message_047' "$min")" "$AK_EX_USAGE" ;; esac
  if [ -n "$sha256" ]; then
    sha256="$(printf '%s' "$sha256" | tr 'A-F' 'a-f')"
    [ "${#sha256}" -eq 64 ] || ak_die "$(ak_word 'common.bash.installer_common.message_048' "$uri")" "$AK_EX_USAGE"
    case "$sha256" in
      *[!0-9a-f]*) ak_die "$(ak_word 'common.bash.installer_common.message_049' "$uri")" "$AK_EX_USAGE" ;;
    esac
  fi
  case "$shape" in
    ''|zip|shell) ;;
    *) ak_die "$(ak_word 'common.bash.installer_common.message_050' "$shape")" "$AK_EX_USAGE" ;;
  esac
  [ -n "$sha256" ] || [ -n "$shape" ] \
    || ak_die "$(ak_word 'common.bash.installer_common.message_051' "$uri")" "$AK_EX_USAGE"

  local rejected='' cached='' expected='' observed='' partial='' rc=0
  # Verify pillar: reuse a cached artifact only when it still passes the checks a fresh download
  # must pass, and only against a declared digest. A digest that does not recompute is a rejected
  # artifact, not a cache miss, refetching it from the same URI would hide a substitution, so
  # quarantine it and stop. A cache entry with no declaration behind it is not reused at all: it did
  # not come from a verified promotion, so shape and size are all that could vouch for it, and those
  # are exactly what "accepted because it exists and is big enough" already means.
  if [ -f "$out" ]; then
    if ak_verify_shape "$out" "$shape" "$min"; then
      expected="$sha256"
      [ -n "$expected" ] || expected="$(ak_recorded_digest "$out" "$uri" || true)"
      if [ -n "$expected" ]; then
        cached="$(ak_sha256_file "$out")" \
          || ak_die "$(ak_word 'common.bash.installer_common.message_052' "$out")" "$AK_EX_UNAVAILABLE"
        if [ "$cached" != "$expected" ]; then
          rejected="$(ak_reject_download "$out" "$out" "$(ak_word 'common.bash.download.cached_mismatch' "$expected" "$cached")")"
          ak_die "$(ak_word 'common.bash.installer_common.message_053' "$out" "$expected" "$cached" "$(ak_rejected_display "$rejected")" "$uri")" "$AK_EX_SOFTWARE"
        fi
        printf "$(ak_word 'common.bash.installer_common.message_054')" "$(basename "$out")" "$out"
        return 0
      fi
      printf "$(ak_word 'common.bash.installer_common.message_055')" "$(basename "$out")" "$uri" >&2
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
    ak_die "$(ak_word 'common.bash.installer_common.message_056' "$uri")" "$AK_EX_UNAVAILABLE"
  fi
  if [ "$rc" -ne 0 ]; then
    # An interrupted transfer leaves only the partial, which is discarded rather than promoted.
    rm -f "$partial"
    printf "$(ak_word 'common.bash.installer_common.message_057')" "$rc" "$out" >&2
    return "$rc"
  fi

  if ! ak_verify_shape "$partial" "$shape" "$min"; then
    rejected="$(ak_reject_download "$partial" "$out" "$(ak_word 'common.bash.download.shape_mismatch' "$(ak_download_shape_text "$shape" size)")")"
    ak_die "$(ak_word 'common.bash.installer_common.message_058' "$uri" "$(ak_download_shape_text "$shape" artifact)" "$min" "$out" "$(ak_rejected_display "$rejected")")" "$AK_EX_SOFTWARE"
  fi
  if [ -n "$sha256" ]; then
    observed="$(ak_sha256_file "$partial")" \
      || ak_die "$(ak_word 'common.bash.installer_common.message_059' "$partial")" "$AK_EX_UNAVAILABLE"
    if [ "$observed" != "$sha256" ]; then
      rejected="$(ak_reject_download "$partial" "$out" "$(ak_word 'common.bash.download.digest_mismatch' "$sha256" "$observed")")"
      ak_die "$(ak_word 'common.bash.installer_common.message_060' "$uri" "$sha256" "$observed" "$out" "$(ak_rejected_display "$rejected")")" "$AK_EX_SOFTWARE"
    fi
  fi
  # Same-directory rename: the cache path only ever holds verified bytes.
  mv -f "$partial" "$out" || ak_die "$(ak_word 'common.bash.installer_common.message_061' "$out")" "$AK_EX_SOFTWARE"
  [ -n "$observed" ] || observed="$(ak_sha256_file "$out" || true)"
  if [ -n "$observed" ]; then
    # Reporting the digest is what makes an unpinnable artifact pinnable: an operator who wants a
    # reproducible install pins the value this run observed rather than hunting for one upstream.
    ak_record_download "$out" "$uri" "$observed"
    printf "$(ak_word 'common.bash.installer_common.message_062')" "$(basename "$out")" "$out" "$observed"
  else
    rm -f "$(ak_download_record "$out")"
    printf "$(ak_word 'common.bash.installer_common.message_063')" "$(basename "$out")" "$out"
    printf "$(ak_word 'common.bash.installer_common.message_064')" "$out" >&2
  fi
}
