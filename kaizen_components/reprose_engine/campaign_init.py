"""Initialize a reprose campaign from a Markdown source tree.

A campaign has two folders named by one ID (campaign_layout). Its campaign-files folder holds the
manifest, the configuration and the policy bytes it is bound to; its work folder holds the attempt,
report and working directories. The engine lives outside both and is authenticated by package
digest, so initialization never writes beside the engine. Either folder outside every allocated
folder of its anchor refuses before anything is written.

create_campaign is the one way a campaign comes into being: the CLI's --create_campaign and the
succession supervisor both call it. It allocates the pair, initializes it, and registers the
campaign and one ready author task per manifest file in the campaign database; a campaign the
database refuses leaves no folder behind.
"""

from __future__ import annotations

from kaizen_components.paths import shown_path
from kaizen_components.message_display import (
    capture, exception as display_exception, text as display_text,
)

from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import stat
from typing import Any
from typing import Mapping

from . import campaign_authority
from . import campaign_layout
from .campaign import configuration, configuration_files
from .database import campaigns as campaign_rows
from .database.connection import DatabaseError
from . import serialization
from . import subject_marker
from . import tool_identity
from .file_lock import FileLockError
from .. import paths
from ..denials import KaizenDenied
from ..workspace_allocation import WorkContainmentError, validate_subject


# This module's own directory. It is not paths.ENGINE_ROOT, which names the tree the package
# sits in, while this names the reprose engine package inside that tree.
MODULE_DIR = Path(__file__).resolve().parent
DEFAULT_POLICY = MODULE_DIR / "default_policy.json"
MANIFEST_NAME = "manifest.json"
CAMPAIGN_NAME = "campaign.json"
POLICY_NAME = "policy.json"


class InitError(RuntimeError):
    pass


def _require_allocated(campaign_folder: Path, work_folder: Path) -> tuple[Path, Path]:
    """Refuse either folder outside every allocated folder of its anchor, or two folders of different campaigns."""

    try:
        folder = campaign_layout.require_campaign_folder(campaign_folder)
        work = campaign_layout.require_work_folder(work_folder)
        if campaign_layout.pair(folder) != (folder, work):
            raise display_exception(
                WorkContainmentError,
                'campaign.validation.init.folder_pair',
                campaign=capture(folder.name),
                work=capture(work.name),
            )
    except WorkContainmentError as exc:
        raise display_exception(InitError, 'campaign.validation.init.root_refused', error=capture(exc)) from exc
    return folder, work


def _remove_empty(folder: Path) -> None:
    """Remove a folder and its subfolders bottom-up while each is empty; a folder holding a file stays."""

    for current, _folders, _files in os.walk(folder, topdown=False):
        try:
            Path(current).rmdir()
        except OSError:
            pass


def _roll_back(written: list[Path], *folders: Path) -> None:
    """Remove the files one initialization wrote, then each folder while it is empty."""

    for path in written:
        path.unlink(missing_ok=True)
    for folder in folders:
        _remove_empty(folder)


def _stored_source(source: Path) -> str:
    """The source root as campaign.json stores it, in paths.stored_path's form, which the loader reads back.

    That form is tool-root-relative, or $SOURCE_ROOT/<path> for a source in the selected project folder on another
    volume than the tool root. A source outside every declared root, or on another volume outside the selected project
    folder, refuses and is named in its shown form.
    """

    try:
        paths.resolve_declared_path(str(source), field="source_root")
    except KaizenDenied as exc:
        raise display_exception(InitError, 'campaign.validation.init.source_declared', path=capture(paths.shown_path(source))) from exc
    try:
        return paths.stored_path(source)
    except KaizenDenied as exc:
        raise display_exception(InitError, 'campaign.validation.init.source_volume', path=capture(paths.shown_path(source))) from exc


def _sha256_file(path: Path) -> str:
    """Return a file's SHA-256 over its exact bytes."""

    return serialization.file_digest(path)


def _plain_markdown(path: Path, source_root: Path) -> Path:
    try:
        info = os.lstat(path)
        resolved = path.resolve(strict=True)
        resolved.relative_to(source_root)
    except (OSError, ValueError) as exc:
        raise display_exception(
            InitError,
            'campaign.validation.init.entry_unavailable',
            path=capture(paths.shown_path(path)),
            reason=capture(configuration.error_reason(exc)),
        ) from exc
    reparse = bool(
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )
    if reparse or not stat.S_ISREG(info.st_mode):
        raise display_exception(InitError, 'campaign.validation.init.entry_plain', path=capture(paths.shown_path(path)))
    return resolved


def _canonical_json(value: Any) -> bytes:
    """Return campaign-configuration bytes: indented, key-sorted, authored text kept as UTF-8."""

    return serialization.canonical_bytes(value, ascii_only=False, indent=2)


def _write_new(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError as exc:
        raise display_exception(InitError, 'campaign.validation.init.no_clobber', path=capture(path)) from exc


def _replace_file(path: Path, raw: bytes) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("xb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        raise display_exception(InitError, 'campaign.validation.init.replace', path=capture(path), error=capture(exc)) from exc


def repin(config_path: Path) -> dict[str, Any]:
    """Re-bind one campaign configuration to the running engine packages.

    An engine edit moves a package digest, and every campaign pinned to the previous digest
    refuses to load. Re-pinning writes the running digests as the campaign's pins and moves the
    displaced set into superseded_tool_hashes, where the completion audit keeps accepting the
    completion records that set produced. The rewritten configuration is proven by loading it; a
    configuration that does not load is restored to its original bytes and refused. A
    configuration outside every allocated folder of the campaigns folder refuses before the lock,
    which is held in the campaign's work folder.
    """

    try:
        work = campaign_layout.work_folder(campaign_layout.require_campaign_folder(Path(config_path).parent))
    except WorkContainmentError as exc:
        raise display_exception(InitError, 'campaign.validation.init.root_refused', error=capture(exc)) from exc
    path = configuration._plain_file(Path(config_path), label=display_text('campaign.validation.label.config'))
    try:
        with campaign_authority.lock(work):
            return _repin_locked(path)
    except FileLockError as exc:
        raise display_exception(InitError, 'campaign.validation.init.lock', error=capture(exc)) from exc


def _repin_locked(path: Path) -> dict[str, Any]:
    # The configuration authenticates, with any tool drift, before its pins move.
    configuration.load_campaign_for_replay(path)
    original = path.read_bytes()
    try:
        raw = configuration._load_json(path)
        if not isinstance(raw, Mapping) or raw.get("schema_version") != 1:
            raise display_exception(configuration.PipelineError, 'campaign.validation.init.config_version', path=capture(path))
        pinned = {
            name: configuration._required_hash(
                raw.get(f"{name}_sha256"), label=f"{name}_sha256"
            )
            for name in sorted(tool_identity.TOOL_PACKAGES)
        }
        former = [
            dict(entry) for entry in configuration._superseded_tool_hashes(raw, pinned)
        ]
    except configuration.PipelineError as exc:
        raise display_exception(InitError, 'campaign.validation.forward', detail=capture(exc, conversion='s')) from exc
    running = tool_identity.engine_tool_hashes()
    changed = pinned != running
    if changed and raw.get("content_catalog_sha256"):
        raise display_exception(
            InitError,
            'campaign.validation.init.repin_classification',
            path=capture(path),
            manage=capture(display_text('family.manage')),
            engines=capture(display_text('area.engines')),
            reprose=capture(display_text('verb.reprose')),
            preview=capture(display_text('flag.preview_templates')),
            output=capture(display_text('flag.output_json')),
        )
    if changed:
        value = {key: item for key, item in raw.items() if key != "superseded_tool_hashes"}
        for name, digest in running.items():
            value[f"{name}_sha256"] = digest
        retained = [entry for entry in former if entry != running]
        retained.append(pinned)
        value["superseded_tool_hashes"] = retained
        _replace_file(path, _canonical_json(value))
    try:
        campaign = configuration.load_campaign(path)
    except configuration.PipelineError as exc:
        if changed:
            _replace_file(path, original)
        raise display_exception(InitError, 'campaign.validation.init.repin_load', error=capture(exc)) from exc
    return {
        "campaign": shown_path(path),
        "changed": changed,
        "parser_sha256": campaign.tool_hashes["parser"],
        "verifier_sha256": campaign.tool_hashes["verifier"],
        "superseded_count": len(campaign.superseded_tool_hashes),
    }


def _manifest(source_root: Path, skill: str, exclude: tuple[str, ...] = ()) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for discovered in sorted(source_root.rglob("*.md"), key=lambda item: item.as_posix().casefold()):
        rel_below_source = discovered.relative_to(source_root).as_posix()
        # Excluded before the file is inspected, so a tree can exclude something the inspection
        # would refuse rather than being unable to enroll the rest of the tree because of it.
        if subject_marker.excluded(rel_below_source, exclude):
            continue
        path = _plain_markdown(discovered, source_root)
        canonical = PurePosixPath(skill, rel_below_source).as_posix()
        folded = canonical.casefold()
        if folded in seen:
            raise display_exception(InitError, 'campaign.validation.init.markdown_duplicate', path=capture(canonical))
        seen.add(folded)
        rows.append(
            {
                "bytes": path.stat().st_size,
                "file": canonical,
                "sha256": _sha256_file(path),
                "skill": skill,
            }
        )
    if not rows:
        raise display_exception(InitError, 'campaign.validation.init.markdown_empty', path=capture(source_root))
    return {"schema_version": 1, "count": len(rows), "entries": rows}


def _campaign(
    campaign_id: str,
    source_root: Path,
    skill: str,
    manifest_sha256: str,
    policy: Path,
    authoring_mode: str | None = None,
) -> dict[str, Any]:
    """Bind a campaign to its ID and to the digest of the engine packages that will process it."""

    tools = tool_identity.engine_tool_hashes()
    from .campaign.current_engine import _PROCESS_ENGINE
    value = {
        "schema_version": 1,
        "campaign_id": campaign_id,
        "skill": skill,
        "source_root": _stored_source(source_root),
        "source_manifest": MANIFEST_NAME,
        "source_manifest_sha256": manifest_sha256,
        "policy": POLICY_NAME,
        "policy_sha256": _sha256_file(policy),
        "parser_sha256": tools["parser"],
        "verifier_sha256": tools["verifier"],
        "engine_sha256": _PROCESS_ENGINE,
        "report_root": configuration_files.DEFAULT_REPORT_ROOT,
        "working_root": configuration.DEFAULT_WORKING_ROOT,
    }
    if authoring_mode is not None:
        value["authoring_mode"] = authoring_mode
    return value


def _checked_mode(authoring_mode: str | None) -> str | None:
    if authoring_mode is None:
        return None
    if authoring_mode not in configuration.AUTHORING_MODES:
        raise display_exception(
            InitError,
            'campaign.validation.init.mode',
            choices=capture(sorted(configuration.AUTHORING_MODES)),
            value=capture(authoring_mode, conversion='r'),
        )
    return authoring_mode


def _resolved_source(source_root: Path, skill: str) -> tuple[Path, tuple[str, ...]]:
    """Return the resolved source tree and its declared exclusions, refusing a bad skill."""

    if not skill or skill in {".", ".."} or "/" in skill or "\\" in skill:
        raise display_exception(InitError, 'campaign.validation.init.skill')
    try:
        source = source_root.resolve(strict=True)
    except OSError as exc:
        raise display_exception(
            InitError,
            'campaign.validation.init.source_unavailable',
            path=capture(paths.shown_path(source_root)),
            reason=capture(configuration.error_reason(exc)),
        ) from exc
    if not source.is_dir():
        raise display_exception(InitError, 'campaign.validation.init.source_directory', path=capture(paths.shown_path(source)))
    # A source campaign.json cannot store refuses here, before any folder is allocated.
    _stored_source(source)
    try:
        marker = subject_marker.load(source)
    except subject_marker.SubjectMarkerError as exc:
        raise display_exception(InitError, 'campaign.validation.forward', detail=capture(exc, conversion='s')) from exc
    # An unmarked tree enrolls every Markdown file it holds. That is the honest reading of a tree
    # that has declared nothing, and it is what makes the marker the place exclusions are stated.
    exclude = marker.manifest_exclude if marker is not None else ()
    return source, exclude


def _refuse_occupied(folder: Path) -> None:
    if (folder / MANIFEST_NAME).exists() or (folder / CAMPAIGN_NAME).exists():
        raise display_exception(InitError, 'campaign.validation.init.occupied', folder=capture(folder))


def _write_campaign_root(
    campaign_folder: Path,
    work_folder: Path,
    source: Path,
    skill: str,
    entries: list[dict[str, Any]],
    exclude: tuple[str, ...],
    authoring_mode: str | None,
    written: list[Path],
) -> dict[str, Any]:
    """Write one campaign holding exactly ``entries``, recording every file it creates.

    The configuration, manifest and policy go into the campaign-files folder; the content-template
    snapshot, working copies and reports go into the work folder.
    """

    campaign_folder.mkdir(parents=True, exist_ok=True)
    work_folder.mkdir(parents=True, exist_ok=True)
    manifest_path = campaign_folder / MANIFEST_NAME
    campaign_path = campaign_folder / CAMPAIGN_NAME
    policy_path = campaign_folder / POLICY_NAME
    _refuse_occupied(campaign_folder)
    if not DEFAULT_POLICY.is_file():
        raise display_exception(InitError, 'campaign.validation.init.policy_missing', path=capture(DEFAULT_POLICY))

    manifest = {"schema_version": 1, "count": len(entries), "entries": entries}
    manifest_raw = _canonical_json(manifest)
    if not policy_path.exists():
        _write_new(policy_path, DEFAULT_POLICY.read_bytes())
        written.append(policy_path)
    campaign = _campaign(
        campaign_layout.campaign_id(campaign_folder),
        source, skill, sha256(manifest_raw).hexdigest(), policy_path, authoring_mode,
    )
    from .classification.catalog import active_catalog
    from .classification import snapshots

    catalog = active_catalog()
    snapshot = work_folder / configuration_files.DEFAULT_REPORT_ROOT / snapshots.relative_path(catalog.digest)
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    _write_new(snapshot, _canonical_json(snapshots.payload(catalog)))
    written.append(snapshot)
    campaign["content_catalog_sha256"] = catalog.digest
    campaign["content_profile"] = catalog.profile
    _write_new(manifest_path, manifest_raw)
    written.append(manifest_path)
    _write_new(campaign_path, _canonical_json(campaign))
    written.append(campaign_path)

    for relative in (
        configuration.DEFAULT_WORKING_ROOT,
        configuration_files.DEFAULT_REPORT_ROOT,
    ):
        (work_folder / relative).mkdir(parents=True, exist_ok=True)
    return {
        "campaign": str(campaign_path),
        "campaign_id": campaign["campaign_id"],
        "campaign_folder": str(campaign_folder),
        "work_folder": str(work_folder),
        "manifest": str(manifest_path),
        "manifest_exclude": list(exclude),
        "markdown_files": len(entries),
        "policy": str(policy_path),
        "skill": skill,
        "source_root": str(source),
        "authoring_mode": authoring_mode or "file",
    }


def initialize(
    source_root: Path,
    skill: str,
    campaign_folder: Path,
    work_folder: Path,
    *,
    authoring_mode: str | None = None,
) -> dict[str, Any]:
    """Write a fresh manifest, policy and configuration into one empty campaign-files folder and the
    campaign's work tree into its work folder.

    On any failure the files written are removed and both folders are removed while they are empty.
    """

    folder, work = _require_allocated(campaign_folder, work_folder)
    mode = _checked_mode(authoring_mode)
    # Refused before the manifest is built, so an occupied folder costs no corpus hashing, and
    # before the rollback, so a refusal never touches an existing campaign.
    _refuse_occupied(folder)
    written: list[Path] = []
    try:
        source, exclude = _resolved_source(source_root, skill)
        manifest = _manifest(source, skill, exclude)
        return _write_campaign_root(
            folder, work, source, skill, manifest["entries"], exclude, mode, written
        )
    except Exception:
        _roll_back(written, folder, work)
        raise


def initialize_shards(
    source_root: Path,
    skill: str,
    campaign_folder: Path,
    work_folder: Path,
    shards: int,
    *,
    authoring_mode: str | None = None,
) -> dict[str, Any]:
    """Split one source tree into ``shards`` disjoint shards, shard-N below both folders.

    Every shard carries the campaign's one ID, so viewers group the fleet as one campaign worked
    in parallel, while each shard holds its own manifest slice and policy copy, and its author
    tasks carry its shard number, so controllers on different shards never contend for a claim.
    The corpus is scanned and hashed once; rows are dealt largest-first onto the lightest shard,
    balancing bytes rather than counts, and each written shard is proven by loading it.
    """

    folder, work = _require_allocated(campaign_folder, work_folder)
    if type(shards) is not int or shards < 1:
        raise display_exception(InitError, 'campaign.validation.init.shard_positive', value=capture(shards, conversion='r'))
    mode = _checked_mode(authoring_mode)
    pairs = [(folder / f"shard-{index}", work / f"shard-{index}") for index in range(shards)]
    for shard_folder, _shard_work in pairs:
        _refuse_occupied(shard_folder)
    written: list[Path] = []
    results: list[dict[str, Any]] = []
    try:
        source, exclude = _resolved_source(source_root, skill)
        manifest = _manifest(source, skill, exclude)
        rows = manifest["entries"]
        if len(rows) < shards:
            raise display_exception(
                InitError,
                'campaign.validation.init.shard_empty',
                files=capture(len(rows)),
                shards=capture(shards),
            )
        dealt: list[list[dict[str, Any]]] = [[] for _ in range(shards)]
        weights = [0] * shards
        for row in sorted(rows, key=lambda row: (-row["bytes"], row["file"])):
            index = min(range(shards), key=lambda i: (weights[i], len(dealt[i]), i))
            dealt[index].append(row)
            weights[index] += row["bytes"]
        if __debug__ and not (sum((len(piece) for piece in dealt)) == len(rows)):
            raise display_exception(AssertionError, 'campaign.validation.init.deal_integrity')
        for (shard_folder, shard_work), entries in zip(pairs, dealt):
            results.append(
                _write_campaign_root(shard_folder, shard_work, source, skill, entries, exclude, mode, written)
            )
            configuration.load_campaign(shard_folder / CAMPAIGN_NAME)
    except configuration.PipelineError as exc:
        _roll_back(written, folder, work)
        raise display_exception(InitError, 'campaign.validation.init.shard_load', error=capture(exc)) from exc
    except Exception:
        _roll_back(written, folder, work)
        raise
    return {
        "campaign_id": campaign_layout.campaign_id(folder),
        "skill": skill,
        "source_root": str(source),
        "campaign_folder": str(folder),
        "work_folder": str(work),
        "shards": results,
        "markdown_files": manifest["count"],
        "manifest_exclude": list(exclude),
        "authoring_mode": mode or "file",
    }


def _author_files(result: Mapping[str, Any]) -> list[tuple[int, str, str]]:
    """Every manifest file an initialization wrote, as (shard, path below the campaign root, source sha256), in
    manifest order within each shard; a campaign without shards keeps every file in shard 0."""

    shards = result.get("shards")
    manifests = [shard["manifest"] for shard in shards] if isinstance(shards, list) else [result["manifest"]]
    files: list[tuple[int, str, str]] = []
    for shard, manifest in enumerate(manifests):
        entries = json.loads(Path(manifest).read_bytes())["entries"]
        files.extend((shard, str(entry["file"]), str(entry["sha256"])) for entry in entries)
    return files


def _discard(*folders: Path) -> list[str]:
    """Remove the files below freshly allocated folders, then the folders while they are empty, and name any folder
    that stays. Allocation made each folder empty, so every file below it is one this creation wrote. A file that
    cannot be removed keeps its folder, which is then named."""

    for folder in folders:
        for current, _folders, files in os.walk(folder, topdown=False):
            for name in files:
                try:
                    (Path(current) / name).unlink(missing_ok=True)
                except OSError:
                    pass
        _remove_empty(folder)
    return [paths.stored_path(folder) for folder in folders if folder.exists()]


def create_campaign(
    name: str,
    source_root: Path,
    skill: str,
    *,
    shards: int | None = None,
    authoring_mode: str | None = None,
    now: datetime | None = None,
    database: Path | None = None,
) -> dict[str, Any]:
    """Create one campaign named ``name`` from a source tree and register it in the campaign database.

    The name, the mode, the shard count, the skill and the source tree are checked before any folder
    exists. On a failure after allocation both folders are removed while they are empty, and a folder
    still holding a file is named in the error. Registration records the campaign and one ready author
    task per manifest file in one transaction; a campaign the database refuses is removed with its
    folders, since no controller could join it. The answer is the initialization answer with the ID
    and the name.
    """

    try:
        subject = validate_subject(name)
    except ValueError as exc:
        raise display_exception(InitError, 'campaign.validation.init.name', error=capture(exc)) from exc
    mode = _checked_mode(authoring_mode)
    if shards is not None and (type(shards) is not int or shards < 1):
        raise display_exception(InitError, 'campaign.validation.init.shard_positive', value=capture(shards, conversion='r'))
    source, _exclude = _resolved_source(Path(source_root), skill)
    allocated = campaign_layout.allocate_campaign_pair(subject, now=now)
    try:
        if shards is None:
            result = initialize(source, skill, allocated.campaign_folder, allocated.work_folder, authoring_mode=mode)
        else:
            result = initialize_shards(
                source, skill, allocated.campaign_folder, allocated.work_folder, shards, authoring_mode=mode
            )
    except Exception as exc:
        kept = []
        for folder in (allocated.campaign_folder, allocated.work_folder):
            _remove_empty(folder)
            if folder.exists():
                kept.append(paths.stored_path(folder))
        if kept:
            raise display_exception(
                InitError,
                'campaign.validation.init.retained_folders',
                error=capture(exc),
                folders=capture(', '.join(kept)),
            ) from exc
        raise
    try:
        campaign_rows.register(allocated.campaign_id, subject, skill, shards, _author_files(result), path=database)
    except (DatabaseError, OSError, ValueError, KeyError) as exc:
        kept = _discard(allocated.campaign_folder, allocated.work_folder)
        if kept:
            raise display_exception(
                InitError,
                'campaign.validation.init.retained_folders',
                error=capture(exc),
                folders=capture(', '.join(kept)),
            ) from exc
        raise display_exception(
            InitError,
            'campaign.validation.init.registry',
            campaign=capture(allocated.campaign_id),
            error=capture(exc),
        ) from exc
    return {**result, "campaign_id": allocated.campaign_id, "name": subject}


def declared_skill(source_root: Path) -> str:
    """Return the skill a source tree declares, falling back to its directory name."""

    try:
        marker = subject_marker.load(source_root)
    except subject_marker.SubjectMarkerError:
        return source_root.name
    return marker.skill if marker is not None else source_root.name
