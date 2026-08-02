#!/usr/bin/env python3
"""yt_transcript.py - pull YouTube-provided transcripts as timestamped JSON.

Fetches the caption tracks YouTube itself serves to its player for a video - the auto-generated
(speech-recognition / "ASR") track and/or a creator-uploaded ("manual") track - and writes each as
timestamped JSON. Transcript extraction selects English tracks; ``--list`` reports all languages.

When BOTH an English manual transcript and an English auto-generated transcript exist for the same
video (uncommon), it downloads both and also writes a short comparison report, so you can see how the
human-authored and machine-generated versions differ and which to trust.

How it works (no official API key, no third-party packages):
  1. GET the watch page and read the page's InnerTube API key out of the HTML.
  2. POST to YouTube's InnerTube `player` endpoint (mobile client context) to get the caption-track list.
  3. GET each caption track's timedtext URL (XML) and parse it into {text, start, duration} snippets.

This is an original, clean-room implementation written from a description of YouTube's public player
endpoints. It contains no third-party code and depends only on the Python standard library (>= 3.8).

Usage:
  python yt_transcript.py <video-id-or-URL> [--list] [--out-dir DIR] [--print]

Output defaults to <repo>/AI/work/<run-id>/yt_transcript/transcripts/ (gitignored). ``--out-dir`` selects
that transcript root; each video is grouped beneath a readable channel and video directory:
  <channel-slug>/<title-slug>_<video_id>/<video_id>.manual.json      creator-uploaded track
  <channel-slug>/<title-slug>_<video_id>/<video_id>.generated.json   auto-generated (ASR) track
  <channel-slug>/<title-slug>_<video_id>/<video_id>.comparison.md    only when both tracks exist
Pulled transcripts are third-party copyrighted content - keep them in the gitignored output area.

Notes for AI agents driving this script
  Invocation
    - Stdlib only, Python >= 3.8, no pip installs. ANY interpreter that has outbound network
      permission on this host works; the repo venv is not required for this script.
    - Accepts a bare 11-char video ID or any watch/youtu.be/shorts/embed/live URL.
    - `--print` echoes each transcript JSON to stdout so you can consume it without a second
      file read; the human-facing summary goes to stderr either way.
    - `--list` enumerates every caption track (all languages) and exits; use it when the
      default English pick fails or you need to see what exists.
  Outputs (`--out-dir` is the transcript root; slugs are pure functions, so re-runs overwrite)
    - <channel>/<title>_<id>/<id>.manual.json     creator-uploaded track (human-punctuated).
    - <channel>/<title>_<id>/<id>.generated.json  auto ASR track (can mis-hear words).
    - <channel>/<title>_<id>/<id>.comparison.md   only when BOTH tracks exist.
    - A channel name becomes a readable slug. A name with no ASCII alphanumerics falls back to
      `channel-<channelId>`, or `channel-<videoId>` only when YouTube supplies no channel ID.
    - A title with no ASCII alphanumerics uses the video ID as its video-directory name. Every
      artifact remains inside a channel/video hierarchy and contains the validated video ID.
    - Root, channel, and video directories must be plain contained directories, not symlinks or
      junctions. All tracks render before same-volume staging; commits reconcile the exact current
      artifact set and restore rollback copies when a replace/remove operation fails.
    - Exact output paths are printed to stderr; parse those instead of re-deriving the slug.
    - Owner convention: ANY video-transcript artifact - including transcript+screenshot/frame
      pipeline folders built on top of this script's output - lives under this same
      AI/work/<run-id>/yt_transcript/transcripts/<channel>/<title>_<video-id>/ hierarchy.
    - JSON shape: {video_id, video_url, title, channel, channel_id, source, is_generated, language,
      language_code, snippet_count, snippets: [{text, start, duration}]} - `start`/`duration`
      are seconds; `source` ("manual"|"generated") matches the file-name suffix; `channel` is
      the uploader's channel name as YouTube reports it.
  Exit codes / failure triage (all errors print one `error: ...` line to stderr, exit 1)
    - "Socket blocked (WinError 10013 / EACCES)": the OS refused the connection for THIS
      interpreter. Causes, in likelihood order: (a) you are in a sandboxed shell that blocks
      child-process networking - rerun without the sandbox; (b) Windows Firewall with a
      default-Block outbound policy and no allow rule matching this exact python.exe. Firewall
      app rules bind to the resolved NT device path, so a disk/volume migration silently
      invalidates a rule even when its displayed path still looks correct - re-save the rule
      (elevated: `Set-NetFirewallRule -DisplayName <rule> -Program <exe>`) or add one for the
      interpreter you are using. Confirm the split with PowerShell `Test-NetConnection
      www.youtube.com -Port 443` (succeeds) vs this script (fails).
    - HTTP 429 / reCAPTCHA / "requires sign-in": YouTube is blocking this IP. Not a code or
      host problem - wait or switch networks; retrying immediately will not help.
    - "no transcripts/captions available": the video genuinely has none (or only non-English);
      run `--list` before concluding failure.
  Etiquette: one video per invocation; do not loop this over many videos rapid-fire - that is
  what triggers the 429/reCAPTCHA path above.
"""
from __future__ import annotations

import argparse
import difflib
import http.cookiejar
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import textwrap
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from html import unescape
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.test_data_store import allocate_tracked_work_directory
from xml.etree import ElementTree

WATCH_URL = "https://www.youtube.com/watch?v={video_id}"
PLAYER_URL = "https://www.youtube.com/youtubei/v1/player?key={api_key}"
# The mobile client context is what YouTube hands caption tracks to without an extra token. YouTube
# periodically retires client versions, so update this value if otherwise-valid player calls fail.
INNERTUBE_CONTEXT = {"client": {"clientName": "ANDROID", "clientVersion": "20.10.38"}}
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "en-US",
}

_API_KEY_RE = re.compile(r'"INNERTUBE_API_KEY":\s*"([A-Za-z0-9_-]+)"')
_CONSENT_V_RE = re.compile(r'name="v" value="(.*?)"')
_TAG_RE = re.compile(r"<[^>]*>")
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_CHANNEL_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_ARTIFACT_SUFFIXES = {
    "manual": ".manual.json",
    "generated": ".generated.json",
    "comparison": ".comparison.md",
}

class TranscriptError(Exception):
    """A user-facing failure (bad input, video unavailable, disabled, IP-blocked, etc.)."""

# --------------------------------------------------------------------------- input

# --------------------------------------------------------------------------- http

# --------------------------------------------------------------------------- fetch flow

# --------------------------------------------------------------------------- comparison

# --------------------------------------------------------------------------- output / cli

def sanitize_title(title: str, max_len: int = 60) -> str:
    """Deterministically slugify a video title for use in output file names.

    Pure function of its input - no timestamps, counters, or randomness - so the same title
    always produces the same slug (re-runs overwrite rather than accumulate). Pipeline:
    NFKD-normalize, drop non-ASCII (emoji, CJK, accents' combining marks), remove apostrophes,
    lowercase, collapse every remaining non-alphanumeric run to a single "-", trim, and cap at
    `max_len` on a word boundary.
    Returns "" for titles with no ASCII alphanumerics; callers fall back to the bare video ID.
    """
    ascii_text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii")
    ascii_text = ascii_text.replace("'", "")
    slug = _SLUG_RE.sub("-", ascii_text.lower()).strip("-")
    if len(slug) > max_len:
        cut = slug[:max_len]
        slug = cut.rsplit("-", 1)[0] if "-" in cut else cut
    return slug
def _require_video_id(video_id: str) -> str:
    if not _ID_RE.match(video_id):
        raise TranscriptError("Output layout requires an 11-character YouTube video ID.")
    return video_id
def channel_directory_name(channel: str, channel_id: str, video_id: str) -> str:
    """Return a readable channel slug, then stable channel-ID or video-ID fallback."""
    _require_video_id(video_id)

    channel_slug = sanitize_title(channel)
    if not channel_slug:
        stable_channel_id = (channel_id or "").strip()
        if not _CHANNEL_ID_RE.match(stable_channel_id):
            stable_channel_id = video_id
        channel_slug = "channel-{0}".format(stable_channel_id)
    return channel_slug
def video_directory_name(title: str, video_id: str) -> str:
    """Return the title slug plus video ID, or the video ID when the title has no slug."""
    _require_video_id(video_id)
    title_slug = sanitize_title(title)
    return "{0}_{1}".format(title_slug, video_id) if title_slug else video_id
def video_output_dir(out_root: Path, channel: str, channel_id: str, title: str,
                     video_id: str) -> Path:
    """Return the canonical channel/video directory beneath a transcript root."""
    return (
        Path(out_root)
        / channel_directory_name(channel, channel_id, video_id)
        / video_directory_name(title, video_id)
    )
def transcript_artifact_name(video_id: str, artifact: str) -> str:
    """Return the canonical file name for a manual, generated, or comparison artifact."""
    _require_video_id(video_id)
    try:
        suffix = _ARTIFACT_SUFFIXES[artifact]
    except KeyError:
        raise TranscriptError("Unknown transcript artifact kind: {0!r}".format(artifact))
    return "{0}{1}".format(video_id, suffix)
def transcript_artifact_path(output_dir: Path, video_id: str, artifact: str) -> Path:
    """Return one canonical artifact path inside an already-authoritative video directory."""
    return Path(output_dir) / transcript_artifact_name(video_id, artifact)
def build_output_paths(transcript_root: Path, video_id: str, title: str, channel: str,
                       channel_id: str = "") -> dict:
    """Return all authoritative nested output paths for one validated YouTube video."""
    video_dir = video_output_dir(transcript_root, channel, channel_id, title, video_id)

    return {
        "directory": video_dir,
        "manual": transcript_artifact_path(video_dir, video_id, "manual"),
        "generated": transcript_artifact_path(video_dir, video_id, "generated"),
        "comparison": transcript_artifact_path(video_dir, video_id, "comparison"),
    }
def _lexists(path: Path) -> bool:
    """Return whether a path entry exists, including a dangling link."""
    return os.path.lexists(os.fspath(path))
def _is_link_or_reparse(path: Path) -> bool:
    """Detect POSIX links and Windows symlink/junction reparse points without following them."""
    try:
        metadata = os.lstat(os.fspath(path))
    except FileNotFoundError:
        return False
    except OSError as err:
        raise TranscriptError("Could not inspect output path {0}: {1}".format(path, err))
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    attributes = getattr(metadata, "st_file_attributes", 0)
    return stat.S_ISLNK(metadata.st_mode) or bool(reparse_flag and attributes & reparse_flag)
def _require_plain_directory(path: Path, label: str) -> None:
    if _is_link_or_reparse(path):
        raise TranscriptError("{0} must not be a symlink or junction: {1}".format(label, path))
    if not path.is_dir():
        raise TranscriptError("{0} is not a directory: {1}".format(label, path))
def _require_contained(root: Path, candidate: Path, label: str) -> None:
    root_resolved = root.resolve()
    candidate_resolved = candidate.resolve()
    if candidate_resolved != root_resolved and root_resolved not in candidate_resolved.parents:
        raise TranscriptError("{0} escapes transcript root: {1}".format(label, candidate))
def _create_plain_directory(path: Path, label: str, root: Optional[Path] = None,
                            parents: bool = False) -> Path:
    try:
        if _lexists(path):
            _require_plain_directory(path, label)
        else:
            path.mkdir(parents=parents, exist_ok=False)
            _require_plain_directory(path, label)
        resolved = path.resolve()
        if root is not None:
            _require_contained(root, resolved, label)
        return resolved
    except TranscriptError:
        raise
    except OSError as err:
        raise TranscriptError("Could not prepare {0} {1}: {2}".format(label, path, err))
def prepare_output_paths(transcript_root: Path, video_id: str, title: str, channel: str,
                         channel_id: str = "") -> dict:
    """Create and validate the plain root/channel/video hierarchy, then return canonical paths."""
    root = _create_plain_directory(Path(transcript_root), "transcript root", parents=True)
    canonical = build_output_paths(root, video_id, title, channel, channel_id)
    channel_dir = _create_plain_directory(
        canonical["directory"].parent, "channel directory", root=root
    )
    video_dir = _create_plain_directory(
        channel_dir / video_directory_name(title, video_id),
        "video directory",
        root=root,
    )
    canonical = build_output_paths(root, video_id, title, channel, channel_id)
    if canonical["directory"].resolve() != video_dir:
        raise TranscriptError("Canonical video directory changed during preparation.")
    return canonical
def _require_plain_artifact_or_missing(path: Path) -> None:
    if not _lexists(path):
        return
    if _is_link_or_reparse(path) or not path.is_file():
        raise TranscriptError("Transcript artifact is not a plain regular file: {0}".format(path))
def _cleanup_paths(paths: list) -> None:
    for path in paths:
        try:
            if _lexists(path):
                os.unlink(os.fspath(path))
        except OSError:
            pass
def _require_existing_output_hierarchy(video_dir: Path) -> None:
    """Recheck root/channel/video entries immediately before staging or committing files."""
    channel_dir = video_dir.parent
    transcript_root = channel_dir.parent
    _require_plain_directory(transcript_root, "transcript root")
    _require_plain_directory(channel_dir, "channel directory")
    _require_contained(transcript_root, channel_dir, "channel directory")
    _require_plain_directory(video_dir, "video directory")
    _require_contained(transcript_root, video_dir, "video directory")
def stage_artifacts(video_dir: Path, rendered: dict,
                    mkstemp_func=tempfile.mkstemp) -> dict:
    """Write every rendered artifact to same-volume temporary files without touching finals."""
    unknown = set(rendered) - set(_ARTIFACT_SUFFIXES)
    if unknown:
        raise TranscriptError("Unknown rendered artifact kind(s): {0}".format(sorted(unknown)))
    staged = {}
    created = []
    try:
        _require_existing_output_hierarchy(Path(video_dir))
        for artifact in ("manual", "generated", "comparison"):
            if artifact not in rendered:
                continue
            fd, name = mkstemp_func(
                prefix=".yt-transcript-stage-{0}-".format(artifact),
                suffix=".tmp",
                dir=os.fspath(video_dir),
            )
            os.close(fd)
            path = Path(name)
            created.append(path)
            path.write_text(rendered[artifact], encoding="utf-8")
            staged[artifact] = path
        return staged
    except Exception as err:
        _cleanup_paths(created)
        raise TranscriptError("Could not stage transcript artifacts: {0}".format(err))
def commit_staged_artifacts(output_paths: dict, staged: dict, replace_func=os.replace,
                            unlink_func=os.unlink, mkstemp_func=tempfile.mkstemp) -> None:
    """Replace the canonical artifact set with rollback copies if any commit operation fails."""
    labels = ("manual", "generated", "comparison")
    unknown = set(staged) - set(labels)
    if unknown:
        _cleanup_paths(list(staged.values()))
        raise TranscriptError("Unknown staged artifact kind(s): {0}".format(sorted(unknown)))

    video_dir = Path(output_paths["directory"])
    finals = {label: Path(output_paths[label]) for label in labels}
    try:
        _require_existing_output_hierarchy(video_dir)
        for final in finals.values():
            _require_contained(video_dir, final, "transcript artifact")
            _require_plain_artifact_or_missing(final)
        for stage in staged.values():
            _require_contained(video_dir, Path(stage), "staged artifact")
            if _is_link_or_reparse(Path(stage)) or not Path(stage).is_file():
                raise TranscriptError("Staged artifact is not a plain regular file: {0}".format(stage))
    except Exception:
        _cleanup_paths(list(staged.values()))
        raise

    backups = {}
    created_backups = []
    try:
        for label in labels:
            final = finals[label]
            if not _lexists(final):
                continue
            fd, name = mkstemp_func(
                prefix=".yt-transcript-backup-{0}-".format(label),
                suffix=".tmp",
                dir=os.fspath(video_dir),
            )
            os.close(fd)
            backup = Path(name)
            created_backups.append(backup)
            shutil.copyfile(os.fspath(final), os.fspath(backup))
            backups[label] = backup
    except Exception as err:
        _cleanup_paths(created_backups + list(staged.values()))
        raise TranscriptError("Could not stage transcript rollback copies: {0}".format(err))

    try:
        for label in labels:
            if label in staged:
                replace_func(os.fspath(staged[label]), os.fspath(finals[label]))
        for label in labels:
            if label not in staged and _lexists(finals[label]):
                unlink_func(os.fspath(finals[label]))
        for label in labels:
            present = _lexists(finals[label])
            if present != (label in staged):
                raise OSError("canonical artifact reconciliation failed for {0}".format(label))
    except Exception as err:
        rollback_errors = []
        for label in labels:
            final = finals[label]
            backup = backups.get(label)
            try:
                if backup is not None and _lexists(backup):
                    replace_func(os.fspath(backup), os.fspath(final))
                elif _lexists(final):
                    unlink_func(os.fspath(final))
            except Exception as rollback_error:
                rollback_errors.append("{0}: {1}".format(label, rollback_error))
        _cleanup_paths(created_backups + list(staged.values()))
        detail = "" if not rollback_errors else "; rollback incomplete: " + ", ".join(rollback_errors)
        raise TranscriptError("Could not commit transcript artifacts: {0}{1}".format(err, detail))

    _cleanup_paths(created_backups + list(staged.values()))
def _blocked_socket_error() -> "TranscriptError":
    """Explain a WinError 10013 / EACCES socket denial instead of echoing the bare errno.

    This is an OS-level per-process denial, not a YouTube-side failure: either the current
    shell is sandboxed (agent harnesses commonly block child-process networking), or a
    per-executable firewall rule does not match this interpreter. On Windows a default-Block
    outbound policy needs an allow rule per exe, and those rules bind to the NT device path -
    a disk/volume migration invalidates them while their displayed path still looks right.
    """
    return TranscriptError(
        "Socket blocked (WinError 10013 / EACCES): this host denied outbound network access to "
        "this interpreter ({0}). Likely causes: a sandboxed shell blocking child-process "
        "networking, or a Windows Firewall default-Block outbound policy whose allow rule does "
        "not match this exe (rules go stale after a disk/volume migration - re-save the rule). "
        "Triage: PowerShell `Test-NetConnection www.youtube.com -Port 443` succeeding while this "
        "script fails confirms a per-exe block.".format(sys.executable)
    )
def _is_blocked_socket(err: OSError) -> bool:
    """Return whether an OS error is a Windows WSAEACCES or POSIX EACCES socket denial."""
    # WSAEACCES on Windows surfaces as winerror 10013; POSIX sandboxes raise plain EACCES (13).
    return getattr(err, "winerror", None) == 10013 or getattr(err, "errno", None) == 13
def extract_video_id(value: str) -> str:
    """Accept a bare 11-char video ID or any common YouTube URL form and return the ID."""
    value = value.strip()
    if _ID_RE.match(value):
        return value
    parsed = urllib.parse.urlparse(value)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    candidate = ""
    if host == "youtu.be":
        candidate = parsed.path.lstrip("/").split("/")[0]
    elif host in ("youtube.com", "m.youtube.com", "music.youtube.com"):
        if parsed.path == "/watch":
            candidate = urllib.parse.parse_qs(parsed.query).get("v", [""])[0]
        else:
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in ("embed", "shorts", "live", "v"):
                candidate = parts[1]
    if _ID_RE.match(candidate):
        return candidate
    raise TranscriptError("Could not read an 11-character video ID from: {0!r}".format(value))
def _build_opener():
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    return opener, jar
def _set_cookie(jar: http.cookiejar.CookieJar, name: str, value: str) -> None:
    jar.set_cookie(http.cookiejar.Cookie(
        version=0, name=name, value=value, port=None, port_specified=False,
        domain=".youtube.com", domain_specified=True, domain_initial_dot=True,
        path="/", path_specified=True, secure=False, expires=None, discard=False,
        comment=None, comment_url=None, rest={},
    ))
def _request(
    opener, url: str, data: Optional[bytes] = None, content_type: Optional[str] = None
) -> str:
    """Issue GET/POST and map HTTP, URL, and socket failures to concise TranscriptError messages."""
    headers = dict(HEADERS)
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if data is not None else "GET")
    try:
        with opener.open(req, timeout=30) as resp:
            return resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        if err.code == 429:
            raise TranscriptError(
                "YouTube is rate-limiting or blocking this IP (HTTP 429). "
                "Try again later or from a different network."
            )
        raise TranscriptError("YouTube request failed (HTTP {0}).".format(err.code))
    except urllib.error.URLError as err:
        if isinstance(err.reason, OSError) and _is_blocked_socket(err.reason):
            raise _blocked_socket_error()
        raise TranscriptError("Network error: {0}".format(err.reason))
    except OSError as err:  # raised directly (not URLError-wrapped) on some connect paths
        if _is_blocked_socket(err):
            raise _blocked_socket_error()
        raise TranscriptError("Network error: {0}".format(err))
def _get(opener, url: str) -> str:
    return _request(opener, url)
def _post_json(opener, url: str, payload: dict) -> dict:
    body = json.dumps(payload).encode("utf-8")
    text = _request(opener, url, data=body, content_type="application/json")
    try:
        return json.loads(text)
    except json.JSONDecodeError as err:
        raise TranscriptError("YouTube returned an unparsable player response: {0}".format(err))
def fetch_watch_html(opener, jar, video_id: str) -> str:
    """Fetch a watch page, retrying once with a derived YouTube consent cookie when required."""
    url = WATCH_URL.format(video_id=video_id)
    html = unescape(_get(opener, url))
    if 'action="https://consent.youtube.com/s"' in html:
        match = _CONSENT_V_RE.search(html)
        if not match:
            raise TranscriptError("Hit YouTube's consent page and could not build a consent cookie.")
        _set_cookie(jar, "CONSENT", "YES+" + match.group(1))
        html = unescape(_get(opener, url))
        if 'action="https://consent.youtube.com/s"' in html:
            raise TranscriptError("Could not get past YouTube's consent page.")
    return html
def extract_api_key(html: str) -> str:
    match = _API_KEY_RE.search(html)
    if match:
        return match.group(1)
    if 'class="g-recaptcha"' in html:
        raise TranscriptError("YouTube served a reCAPTCHA - this IP is being blocked.")
    raise TranscriptError("Could not find the InnerTube API key (YouTube markup may have changed).")
def fetch_player(opener, video_id: str, api_key: str) -> dict:
    return _post_json(opener, PLAYER_URL.format(api_key=api_key),
                      {"context": INNERTUBE_CONTEXT, "videoId": video_id})
def extract_caption_tracks(player: dict, video_id: str) -> list:
    """Return caption tracks or raise for blocking playability states and missing captions."""
    status = player.get("playabilityStatus") or {}
    state = status.get("status")
    reason = status.get("reason")
    if (state and state != "OK") or (not state and reason):
        reason = reason or state
        lowered = reason.lower()
        if "bot" in lowered or (state == "LOGIN_REQUIRED" and "sign in" in lowered):
            raise TranscriptError("YouTube requires sign-in (bot detection) for this video.")
        if "age" in lowered or state == "AGE_CHECK_REQUIRED":
            raise TranscriptError("Video is age-restricted: {0}".format(reason))
        raise TranscriptError("Video is not playable: {0}".format(reason))
    renderer = (player.get("captions") or {}).get("playerCaptionsTracklistRenderer") or {}
    tracks = renderer.get("captionTracks")
    if not tracks:
        raise TranscriptError("This video has no transcripts/captions available (or they are disabled).")
    return tracks

def _track_name(track: dict) -> str:
    try:
        return track["name"]["runs"][0]["text"]
    except (KeyError, IndexError, TypeError):
        return track.get("languageCode", "")
def _english(tracks: list, generated: bool) -> Optional[dict]:
    """Pick the best English track of the requested kind (exact 'en' preferred over 'en-US' etc.).

    Agent note: `kind == "asr"` marks the auto-generated (speech-recognition) track; manual
    creator-uploaded tracks have no `kind`. Returns None when the requested kind has no
    English track - that is normal (most videos carry only one of the two).
    """
    matches = [
        t for t in tracks
        if t.get("languageCode", "").lower().startswith("en")
        and (t.get("kind") == "asr") == generated
    ]
    if not matches:
        return None
    for track in matches:
        if track.get("languageCode", "").lower() == "en":
            return track
    return matches[0]
def _strip_srv3_format(url: str) -> str:
    """Remove an exact fmt=srv3 query item without reordering or decoding signed parameters."""
    return re.sub(
        r"([?&])fmt=srv3(?:&|$)",
        lambda match: match.group(1) if match.group(0).endswith("&") else "",
        url,
    )
def fetch_snippets(opener, track: dict) -> list:
    """Fetch timed-text XML and return text/start/duration snippets, rejecting PoToken tracks."""
    # Strip fmt=srv3 so YouTube serves the plain timedtext XML this parser expects.
    url = track.get("baseUrl")
    if not url:
        raise TranscriptError("The selected caption track has no timedtext URL.")
    url = _strip_srv3_format(url)
    if "&exp=xpe" in url:
        # exp=xpe tracks demand a proof-of-origin token we cannot mint; unrecoverable here.
        raise TranscriptError("This transcript requires a PoToken and cannot be fetched without one.")
    # The timedtext payload is YouTube's own small XML document (no DTD); parse with the stdlib.
    xml = _get(opener, url)
    xml = re.sub(r"^\ufeff?\s*<\?xml[^>]*\?>", "", xml, count=1)
    try:
        root = ElementTree.fromstring(xml)
    except (ElementTree.ParseError, ValueError) as err:
        raise TranscriptError("Could not parse the transcript XML: {0}".format(err))
    snippets = []
    for element in root:
        text = "".join(element.itertext())
        if not text:
            continue
        try:
            start = round(float(element.attrib.get("start", "0.0")), 3)
            duration = round(float(element.attrib.get("dur", "0.0")), 3)
        except (TypeError, ValueError) as err:
            raise TranscriptError("Invalid transcript timing value: {0}".format(err))
        snippets.append({
            "text": _TAG_RE.sub("", unescape(text)),
            "start": start,
            "duration": duration,
        })
    return snippets
def build_transcript(track: dict, snippets: list, video_id: str, source: str,
                     title: str, channel: str, channel_id: str) -> dict:
    return {
        "video_id": video_id,
        "video_url": "https://www.youtube.com/watch?v={0}".format(video_id),
        "title": title,                         # verbatim video title (file names use its slug)
        "channel": channel,                     # uploader's channel name (videoDetails.author)
        "channel_id": channel_id,               # stable uploader identity (videoDetails.channelId)
        "source": source,                       # "manual" (creator-uploaded) or "generated" (ASR)
        "is_generated": track.get("kind") == "asr",
        "language": _track_name(track),
        "language_code": track.get("languageCode", ""),
        "snippet_count": len(snippets),
        "snippets": snippets,
    }
def _plain_text(transcript: dict) -> str:
    return " ".join(s["text"].strip() for s in transcript["snippets"] if s["text"].strip())
def _span(transcript: dict):
    snips = transcript["snippets"]
    if not snips:
        return 0.0, 0.0
    last = snips[-1]
    return snips[0]["start"], round(last["start"] + last["duration"], 3)
def build_comparison(manual: dict, generated: dict, video_id: str) -> str:
    man_text, gen_text = _plain_text(manual), _plain_text(generated)
    man_words, gen_words = man_text.split(), gen_text.split()
    ratio = difflib.SequenceMatcher(None, man_words, gen_words).ratio()
    man_start, man_end = _span(manual)
    gen_start, gen_end = _span(generated)

    lines = [
        "# Transcript comparison - {0}".format(video_id),
        "",
        "This video has **both** an English creator-uploaded (manual) transcript and an English "
        "auto-generated (ASR) transcript. That is uncommon; here is how they compare so you can decide "
        "which to use.",
        "",
        "| Metric | Manual (uploaded) | Generated (ASR) |",
        "| --- | --- | --- |",
        "| Language | {0} | {1} |".format(manual["language"], generated["language"]),
        "| Language code | {0} | {1} |".format(manual["language_code"], generated["language_code"]),
        "| Snippets | {0} | {1} |".format(manual["snippet_count"], generated["snippet_count"]),
        "| Words | {0} | {1} |".format(len(man_words), len(gen_words)),
        "| Time span (s) | {0} -> {1} | {2} -> {3} |".format(man_start, man_end, gen_start, gen_end),
        "",
        "**Word-level similarity:** {0:.1f}% "
        "(difflib SequenceMatcher ratio over whitespace tokens)".format(ratio * 100),
        "",
        "> Manual transcripts are human-authored (usually punctuated and cleaned up); auto-generated "
        "transcripts come from speech recognition and can mis-hear words. Where they disagree, the "
        "manual track is normally the more reliable source.",
        "",
        "## Sample differences",
        "",
        "Unified diff of the two transcripts as wrapped plain text (manual = `-`, generated = `+`), "
        "first 60 changed lines:",
        "",
        "```diff",
    ]
    man_wrapped = textwrap.wrap(man_text, width=90) or [""]
    gen_wrapped = textwrap.wrap(gen_text, width=90) or [""]
    diff = difflib.unified_diff(man_wrapped, gen_wrapped, fromfile="manual", tofile="generated", lineterm="")
    changed = [ln for ln in diff if ln and ln[0] in "+-" and not ln.startswith(("+++", "---"))]
    lines.extend(changed[:60] if changed else ["(no line-level differences in the wrapped text)"])
    lines.append("```")
    return "\n".join(lines) + "\n"
def default_out_dir() -> Path:
    allocation = allocate_tracked_work_directory(
        work_root=REPO_ROOT / "AI" / "work",
        subject="yt_transcript",
    )
    return Path(allocation["path"]) / "transcripts"
def print_languages(tracks: list) -> None:
    print("Available transcript tracks:")
    for track in tracks:
        kind = "generated (ASR)" if track.get("kind") == "asr" else "manual"
        translatable = " [translatable]" if track.get("isTranslatable") else ""
        print("  - {0:<8} {1:<16} {2}{3}".format(
            track.get("languageCode", "?"), kind, _track_name(track), translatable))
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Pull YouTube-provided English transcripts as timestamped JSON.")
    parser.add_argument("video", help="YouTube video ID or full URL")
    parser.add_argument("--list", action="store_true",
                        help="list available transcript languages and exit")
    parser.add_argument(
        "--out-dir",
        default=None,
        help=("transcript root; outputs are grouped under <channel>/<title>_<video-id>/ "
              "(default: <repo>/AI/work/<run-id>/yt_transcript/transcripts)"),
    )
    parser.add_argument("--print", dest="to_stdout", action="store_true",
                        help="also print each transcript JSON to stdout")
    args = parser.parse_args(argv)

    try:
        video_id = extract_video_id(args.video)
        opener, jar = _build_opener()
        html = fetch_watch_html(opener, jar, video_id)
        api_key = extract_api_key(html)
        player = fetch_player(opener, video_id, api_key)
        tracks = extract_caption_tracks(player, video_id)

        if args.list:
            print_languages(tracks)
            return 0

        candidates = [("manual", _english(tracks, generated=False)),
                      ("generated", _english(tracks, generated=True))]
        found = [(label, track) for label, track in candidates if track]
        if not found:
            raise TranscriptError(
                "No English transcript found for this video. Run with --list to see what is available.")

        transcript_root = Path(args.out_dir) if args.out_dir else default_out_dir()
        details = player.get("videoDetails") or {}
        title = (details.get("title") or "").strip()
        channel = (details.get("author") or "").strip()   # uploader's channel name
        channel_id = (details.get("channelId") or "").strip()
        output_paths = prepare_output_paths(
            transcript_root, video_id, title, channel, channel_id
        )

        results, rendered = {}, {}
        for label, track in found:
            transcript = build_transcript(track, fetch_snippets(opener, track), video_id, label,
                                          title, channel, channel_id)
            results[label] = transcript
            rendered[label] = json.dumps(transcript, ensure_ascii=False, indent=2)

        if "manual" in results and "generated" in results:
            rendered["comparison"] = build_comparison(
                results["manual"], results["generated"], video_id
            )

        staged = stage_artifacts(output_paths["directory"], rendered)
        commit_staged_artifacts(output_paths, staged)
        written = [output_paths[label] for label in ("manual", "generated", "comparison")
                   if label in rendered]
        if args.to_stdout:
            for label, _track in found:
                print(rendered[label])

        print("Fetched {0} English transcript(s) for {1}:".format(len(found), video_id),
              file=sys.stderr)
        for label, track in found:
            print("  - {0:<10} {1} snippets ({2})".format(
                label, results[label]["snippet_count"], track.get("languageCode", "")), file=sys.stderr)
        if "manual" in results and "generated" in results:
            print("  - both present -> wrote a comparison report", file=sys.stderr)
        print("Output:", file=sys.stderr)
        for path in written:
            print("  {0}".format(path), file=sys.stderr)
        return 0

    except TranscriptError as err:
        print("error: {0}".format(err), file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
