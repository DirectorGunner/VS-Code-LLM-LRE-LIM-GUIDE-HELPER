"""Transcript output paths: the channel and video folder names, artifact names, staging and atomic commit.

The folder and artifact name builders, the plain-directory and containment checks and the staged write with its
rollback live here; the fetch flow in yt_transcript.py uses them through prepare_output_paths, stage_artifacts and
commit_staged_artifacts and raises TranscriptError for every user-facing failure.
"""

from __future__ import annotations

from kaizen_components import message_display as display

import os
import re
import shutil
import stat
import tempfile
import unicodedata
from pathlib import Path
from typing import Optional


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
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.layout.video_id')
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
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.artifact.kind', artifact=display.capture(artifact, conversion='r'))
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
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.path.inspect', path=display.capture(path), error=display.capture(err))
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    attributes = getattr(metadata, "st_file_attributes", 0)
    return stat.S_ISLNK(metadata.st_mode) or bool(reparse_flag and attributes & reparse_flag)
def _require_plain_directory(path: Path, label: str | display.Message) -> None:
    if _is_link_or_reparse(path):
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.path.link', label=display.capture(label), path=display.capture(path))
    if not path.is_dir():
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.path.directory', label=display.capture(label), path=display.capture(path))
def _require_contained(root: Path, candidate: Path, label: str | display.Message) -> None:
    root_resolved = root.resolve()
    candidate_resolved = candidate.resolve()
    if candidate_resolved != root_resolved and root_resolved not in candidate_resolved.parents:
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.path.containment', label=display.capture(label), path=display.capture(candidate))
def _create_plain_directory(path: Path, label: str | display.Message, root: Optional[Path] = None,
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
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.path.prepare', label=display.capture(label), path=display.capture(path), error=display.capture(err))
def prepare_output_paths(transcript_root: Path, video_id: str, title: str, channel: str,
                         channel_id: str = "") -> dict:
    """Create and validate the plain root/channel/video hierarchy, then return canonical paths."""
    root = _create_plain_directory(Path(transcript_root), display.text('runtime.scope.transcript_messages.label.root'), parents=True)
    canonical = build_output_paths(root, video_id, title, channel, channel_id)
    channel_dir = _create_plain_directory(
        canonical["directory"].parent, display.text('runtime.scope.transcript_messages.label.channel'), root=root
    )
    video_dir = _create_plain_directory(
        channel_dir / video_directory_name(title, video_id),
        display.text('runtime.scope.transcript_messages.label.video'),
        root=root,
    )
    canonical = build_output_paths(root, video_id, title, channel, channel_id)
    if canonical["directory"].resolve() != video_dir:
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.path.changed')
    return canonical
def _require_plain_artifact_or_missing(path: Path) -> None:
    if not _lexists(path):
        return
    if _is_link_or_reparse(path) or not path.is_file():
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.artifact.regular', path=display.capture(path))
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
    _require_plain_directory(transcript_root, display.text('runtime.scope.transcript_messages.label.root'))
    _require_plain_directory(channel_dir, display.text('runtime.scope.transcript_messages.label.channel'))
    _require_contained(transcript_root, channel_dir, display.text('runtime.scope.transcript_messages.label.channel'))
    _require_plain_directory(video_dir, display.text('runtime.scope.transcript_messages.label.video'))
    _require_contained(transcript_root, video_dir, display.text('runtime.scope.transcript_messages.label.video'))
def stage_artifacts(video_dir: Path, rendered: dict,
                    mkstemp_func=tempfile.mkstemp) -> dict:
    """Write every rendered artifact to same-volume temporary files without touching finals."""
    unknown = set(rendered) - set(_ARTIFACT_SUFFIXES)
    if unknown:
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.stage.kind', kinds=display.capture(sorted(unknown)))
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
            path.write_text(rendered[artifact], encoding="utf-8", newline="\n")
            staged[artifact] = path
        return staged
    except Exception as err:
        _cleanup_paths(created)
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.stage.failed', error=display.capture(err))
def _rollback_detail(errors):
    """Join explicit rollback recipes while retaining their original diagnostic bytes."""
    if not errors:
        return ""
    combined = errors[0]
    for error in errors[1:]:
        combined = display.text('runtime.scope.transcript_messages.rollback.join', left=display.capture(combined), right=display.capture(error))
    return display.text('runtime.scope.transcript_messages.rollback.incomplete', errors=display.capture(combined))


def commit_staged_artifacts(output_paths: dict, staged: dict, replace_func=os.replace,
                            unlink_func=os.unlink, mkstemp_func=tempfile.mkstemp) -> None:
    """Replace the canonical artifact set with rollback copies if any commit operation fails."""
    labels = ("manual", "generated", "comparison")
    unknown = set(staged) - set(labels)
    if unknown:
        _cleanup_paths(list(staged.values()))
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.commit.kind', kinds=display.capture(sorted(unknown)))

    video_dir = Path(output_paths["directory"])
    finals = {label: Path(output_paths[label]) for label in labels}
    try:
        _require_existing_output_hierarchy(video_dir)
        for final in finals.values():
            _require_contained(video_dir, final, display.text('runtime.scope.transcript_messages.label.artifact'))
            _require_plain_artifact_or_missing(final)
        for stage in staged.values():
            _require_contained(video_dir, Path(stage), display.text('runtime.scope.transcript_messages.label.staged'))
            if _is_link_or_reparse(Path(stage)) or not Path(stage).is_file():
                raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.stage.regular', path=display.capture(stage))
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
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.rollback.stage', error=display.capture(err))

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
                raise display.exception(OSError, 'runtime.scope.transcript_messages.commit.reconcile', label=display.capture(label))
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
                rollback_errors.append(display.text('runtime.scope.transcript_messages.rollback.item', label=display.capture(label), error=display.capture(rollback_error)))
        _cleanup_paths(created_backups + list(staged.values()))
        detail = _rollback_detail(rollback_errors)
        raise display.exception(TranscriptError, 'runtime.scope.transcript_messages.commit.failed', error=display.capture(err), detail=display.capture(detail))

    _cleanup_paths(created_backups + list(staged.values()))
