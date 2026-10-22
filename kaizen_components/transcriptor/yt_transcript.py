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

Usage (from $KAIZEN, the tool root):
  python -m kaizen_components.transcriptor.yt_transcript <video-id-or-URL> [--list] [--out-dir DIR] [--print]
  kaizen.py scope source transcript -yt <video-id-or-URL>

Output defaults to generation/transcriptor/YT_transcripts/ beneath the selected project's data root: $KAIZEN when Kaizen
works on itself, else $DEVROOT/PROJECTS/Kaizen_<project folder name> (gitignored, created on first fetch). ``--out-dir``
selects another transcript root; each video is grouped beneath a readable channel and video directory:
  <channel-slug>/<title-slug>_<video_id>/<video_id>.manual.json      creator-uploaded track
  <channel-slug>/<title-slug>_<video_id>/<video_id>.generated.json   auto-generated (ASR) track
  <channel-slug>/<title-slug>_<video_id>/<video_id>.comparison.md    only when both tracks exist
Pulled transcripts are third-party copyrighted content - keep them in the gitignored output area.

Notes for AI agents driving this script
  Invocation
    - Standard library plus the kaizen_components path module, no pip installs. Run it as a module from
      $KAIZEN, the tool root; ANY interpreter that has outbound network permission on this host works.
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
      generation/transcriptor/YT_transcripts/<channel>/<title>_<video-id>/ hierarchy.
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

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from kaizen_components import message_display as display

import argparse
import difflib
import http.cookiejar
import json
import re
import sys
import textwrap
import urllib.error
import urllib.parse
import urllib.request
from html import unescape
from pathlib import Path
from typing import Optional

from kaizen_components.paths import YT_TRANSCRIPTS_ROOT, ensure_data_folder, shown_error, shown_path  # noqa: E402
from kaizen_components.transcriptor.yt_transcript_paths import (  # noqa: E402
    TranscriptError,
    _ID_RE,
    commit_staged_artifacts,
    prepare_output_paths,
    stage_artifacts,
)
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


def _blocked_socket_error() -> "TranscriptError":
    """Explain a WinError 10013 / EACCES socket denial instead of echoing the bare errno.

    This is an OS-level per-process denial, not a YouTube-side failure: either the current
    shell is sandboxed (agent harnesses commonly block child-process networking), or a
    per-executable firewall rule does not match this interpreter. On Windows a default-Block
    outbound policy needs an allow rule per exe, and those rules bind to the NT device path -
    a disk/volume migration invalidates them while their displayed path still looks right.
    """
    return display.exception(TranscriptError, 'runtime.scope.transcript_messages.network.blocked', interpreter=display.capture(sys.executable))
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
    raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.input.video_id', value=display.capture(value, conversion='r'))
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
            raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.network.rate_limit')
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.network.http', status=display.capture(err.code))
    except urllib.error.URLError as err:
        if isinstance(err.reason, OSError) and _is_blocked_socket(err.reason):
            raise _blocked_socket_error()
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.network.url', error=display.capture(err.reason))
    except OSError as err:  # raised directly (not URLError-wrapped) on some connect paths
        if _is_blocked_socket(err):
            raise _blocked_socket_error()
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.network.socket', error=display.capture(err))
def _get(opener, url: str) -> str:
    return _request(opener, url)
def _post_json(opener, url: str, payload: dict) -> dict:
    body = json_text(payload).encode("utf-8")
    text = _request(opener, url, data=body, content_type="application/json")
    try:
        return json.loads(text)
    except json.JSONDecodeError as err:
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.player.json', error=display.capture(err))
def fetch_watch_html(opener, jar, video_id: str) -> str:
    """Fetch a watch page, retrying once with a derived YouTube consent cookie when required."""
    url = WATCH_URL.format(video_id=video_id)
    html = unescape(_get(opener, url))
    if 'action="https://consent.youtube.com/s"' in html:
        match = _CONSENT_V_RE.search(html)
        if not match:
            raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.consent.cookie')
        _set_cookie(jar, "CONSENT", "YES+" + match.group(1))
        html = unescape(_get(opener, url))
        if 'action="https://consent.youtube.com/s"' in html:
            raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.consent.page')
    return html
def extract_api_key(html: str) -> str:
    match = _API_KEY_RE.search(html)
    if match:
        return match.group(1)
    if 'class="g-recaptcha"' in html:
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.player.recaptcha')
    raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.player.api_key')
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
        lowered = str(reason).lower()
        if "bot" in lowered or (state == "LOGIN_REQUIRED" and "sign in" in lowered):
            raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.player.sign_in')
        if "age" in lowered or state == "AGE_CHECK_REQUIRED":
            raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.player.age', reason=display.capture(reason))
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.player.unavailable', reason=display.capture(reason))
    renderer = (player.get("captions") or {}).get("playerCaptionsTracklistRenderer") or {}
    tracks = renderer.get("captionTracks")
    if not tracks:
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.captions.unavailable')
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
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.captions.url')
    url = _strip_srv3_format(url)
    if "&exp=xpe" in url:
        # exp=xpe tracks demand a proof-of-origin token we cannot mint; unrecoverable here.
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.captions.token')
    # The timedtext payload is YouTube's own small XML document (no DTD); parse with the stdlib.
    xml = _get(opener, url)
    xml = re.sub(r"^\ufeff?\s*<\?xml[^>]*\?>", "", xml, count=1)
    try:
        root = ElementTree.fromstring(xml)
    except (ElementTree.ParseError, ValueError) as err:
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.captions.xml', error=display.capture(err))
    snippets = []
    for element in root:
        text = "".join(element.itertext())
        if not text:
            continue
        try:
            start = round(float(element.attrib.get("start", "0.0")), 3)
            duration = round(float(element.attrib.get("dur", "0.0")), 3)
        except (TypeError, ValueError) as err:
            raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.captions.timing', error=display.capture(err))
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
def ensure_transcript_root(root: Optional[Path] = None) -> Path:
    """Return the transcript root, creating it when absent.

    The root is generation/transcriptor/YT_transcripts beneath the selected project's data root unless a caller names
    another directory. The default root is made through the data root's binding check. The generation folder's
    .gitignore hides it, so third-party transcripts never become trackable content.
    """
    chosen = Path(root) if root is not None else ensure_data_folder(YT_TRANSCRIPTS_ROOT)
    chosen.mkdir(parents=True, exist_ok=True)
    return chosen


def _caption_tracks(video_id: str) -> tuple:
    """Return (opener, player, caption tracks) for one validated video id."""
    opener, jar = _build_opener()
    html = fetch_watch_html(opener, jar, video_id)
    api_key = extract_api_key(html)
    player = fetch_player(opener, video_id, api_key)
    return opener, player, extract_caption_tracks(player, video_id)


def _missing_english_error():
    """Keep canonical evidence while showing recovery admitted by the public transcript leaf."""
    message = display.text(
        'runtime.scope.transcript_messages.captions.english',
        family=display.capture(display.text('family.scope')),
        area=display.capture(display.text('area.source')),
        verb=display.capture(display.text('verb.transcript')),
        flag=display.capture(display.text('flag.yt')),
    )
    canonical = "No English transcript found for this video. Run with --list to see what is available."
    return display.attach(TranscriptError(canonical), display.Message(message.key, message.captures, canonical))


def fetch_video_transcripts(video: str, out_dir: Optional[Path] = None) -> dict:
    """Fetch every English caption track for one video and commit it beneath the transcript root.

    Returns the video identity, the root and video directory, one entry per written artifact,
    and the rendered artifact text. Raises TranscriptError for a bad identifier, a video with no
    English track, or a blocked or refused fetch, so a caller decides how to report it.
    """
    video_id = extract_video_id(video)
    opener, player, tracks = _caption_tracks(video_id)
    candidates = [("manual", _english(tracks, generated=False)),
                  ("generated", _english(tracks, generated=True))]
    found = [(label, track) for label, track in candidates if track]
    if not found:
        raise _missing_english_error()

    transcript_root = ensure_transcript_root(out_dir)
    details = player.get("videoDetails") or {}
    title = (details.get("title") or "").strip()
    channel = (details.get("author") or "").strip()   # uploader's channel name
    channel_id = (details.get("channelId") or "").strip()
    output_paths = prepare_output_paths(transcript_root, video_id, title, channel, channel_id)

    results, rendered = {}, {}
    for label, track in found:
        transcript = build_transcript(track, fetch_snippets(opener, track), video_id, label,
                                      title, channel, channel_id)
        results[label] = transcript
        rendered[label] = json_text(transcript, indent=2)
    if "manual" in results and "generated" in results:
        rendered["comparison"] = build_comparison(results["manual"], results["generated"], video_id)

    staged = stage_artifacts(output_paths["directory"], rendered)
    commit_staged_artifacts(output_paths, staged)
    artifacts = []
    for label, track in found:
        artifacts.append({
            "artifact": label,
            "path": shown_path(Path(output_paths[label])),
            "language_code": track.get("languageCode", ""),
            "snippet_count": results[label]["snippet_count"],
        })
    if "comparison" in rendered:
        artifacts.append({"artifact": "comparison", "path": shown_path(Path(output_paths["comparison"]))})
    return {
        "video_id": video_id,
        "video_url": "https://www.youtube.com/watch?v={0}".format(video_id),
        "title": title,
        "channel": channel,
        "channel_id": channel_id,
        "transcript_root": shown_path(Path(transcript_root)),
        "directory": shown_path(Path(output_paths["directory"])),
        "artifacts": artifacts,
        "rendered": rendered,
    }


def print_languages(tracks: list) -> None:
    print("Available transcript tracks:")
    for track in tracks:
        kind = "generated (ASR)" if track.get("kind") == "asr" else "manual"
        translatable = " [translatable]" if track.get("isTranslatable") else ""
        print("  - {0:<8} {1:<16} {2}{3}".format(
            track.get("languageCode", "?"), kind, _track_name(track), translatable))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=word('runtime.transcriptor.answer.pull_youtube_provided_english'))
    parser.add_argument("video", help="YouTube video ID or full URL")
    parser.add_argument("--list", action="store_true",
                        help="list available transcript languages and exit")
    parser.add_argument(
        "--out-dir",
        default=None,
        help=("transcript root; outputs are grouped under <channel>/<title>_<video-id>/ "
              "(default: generation/transcriptor/YT_transcripts beneath the selected project's data root)"),
    )
    parser.add_argument("--print", dest="to_stdout", action="store_true",
                        help="also print each transcript JSON to stdout")
    args = parser.parse_args(argv)

    try:
        if args.list:
            _opener, _player, tracks = _caption_tracks(extract_video_id(args.video))
            print_languages(tracks)
            return 0
        fetched = fetch_video_transcripts(args.video, Path(args.out_dir) if args.out_dir else None)
        tracks_written = [entry for entry in fetched["artifacts"] if entry["artifact"] != "comparison"]
        if args.to_stdout:
            for entry in tracks_written:
                print(fetched["rendered"][entry["artifact"]])

        print("Fetched {0} English transcript(s) for {1}:".format(
            len(tracks_written), fetched["video_id"]), file=sys.stderr)
        for entry in tracks_written:
            print("  - {0:<10} {1} snippets ({2})".format(
                entry["artifact"], entry["snippet_count"], entry["language_code"]), file=sys.stderr)
        if len(tracks_written) == 2:
            print("  - both present -> wrote a comparison report", file=sys.stderr)
        print("Output:", file=sys.stderr)
        for entry in fetched["artifacts"]:
            print("  {0}".format(entry["path"]), file=sys.stderr)
        return 0

    except TranscriptError as err:
        print("error: {0}".format(shown_error(err)), file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
