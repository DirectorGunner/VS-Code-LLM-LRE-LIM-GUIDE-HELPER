"""Load and authenticate one campaign, its manifest, and every path it declares."""

from __future__ import annotations

from kaizen_components.message_display import (
    Message, capture, exception as display_exception, text as display_text,
    attach,
)
from ... import paths
from ...denials import KaizenDenied
from .. import campaign_layout
from .. import tool_identity
from .configuration_files import (
    DEFAULT_WORKING_ROOT,
    REPORTS_DIRECTORY,
    PipelineError,
    _configured_directory,
    _configured_file,
    _existing_directory,
    _is_within,
    _load_json,
    _plain_file,
    _sha256_file,
    error_reason,
    shown_location,
)

import json
import os
from dataclasses import dataclass
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any
from types import MappingProxyType
from typing import Mapping
from typing import Sequence


SCHEMA_VERSION = 1


ENGINE_COMPLETION_KIND = "reprose-completed-reference"


EXIT_INCOMPLETE = 1


EXIT_USAGE = 2


EXIT_ERROR = 3


_HASH_CHARS = frozenset("0123456789abcdef")


class VerificationRejected(PipelineError):
    """A structurally valid submission failed deterministic verification."""

    def __init__(
        self,
        blocking_codes: Sequence[str],
        findings: Sequence[Mapping[str, Any]] = (),
    ):
        self.blocking_codes = tuple(blocking_codes)
        # The verifier knows the span and the sentence behind each code. Keeping them here is
        # what lets a repair round aim at one span rather than re-author a whole document.
        self.findings = tuple(dict(item) for item in findings)
        message = display_text('campaign.validation.verification.rejected', codes=capture(",".join(self.blocking_codes)))
        super().__init__(message.canonical)
        attach(self, message)


# A rejection is rendered as at most 32 findings of at most 240 characters each, so the repair packet a runner
# receives and the rejection a task row keeps stay bounded however many findings the verifier raised.
MAX_RENDERED_FINDINGS = 32
MAX_FINDING_MESSAGE = 240


def span_source_ref(rel: str, line_index: Any, span_id: str) -> str:
    """Name a span's source file, line, and identity in the canonical spelling."""

    line = line_index if type(line_index) is int and line_index >= 0 else -1
    return f"{rel}:{line}:{span_id}"


def render_findings(items: Sequence[Mapping[str, Any]]) -> list[str]:
    """Render findings as bounded span_id:code:detail compatibility strings."""

    rendered: list[str] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        span_id = item.get("span_id")
        head = span_id if type(span_id) is str and span_id else "deterministic"
        code = str(item.get("code") or "REJECT")
        detail = item.get("message") or item.get("detail") or ""
        message = " ".join(str(detail).split())[:MAX_FINDING_MESSAGE]
        rendered.append(f"{head}:{code}:{message}")
    return rendered[:MAX_RENDERED_FINDINGS]


def rejection_findings(exc: VerificationRejected) -> list[str]:
    """Render one rejection, falling back to its codes when nothing could be attributed."""

    rendered = render_findings(exc.findings)
    if not rendered:
        rendered = [f"deterministic:{code}:" for code in exc.blocking_codes]
    return rendered[:MAX_RENDERED_FINDINGS]


# How a campaign asks for its spans to be authored. "file" sends every span of a
# document in one request. "span" sends one span per request and banks each
# acceptance, so a document resumes mid-way after a restart rather than being
# re-authored whole.
AUTHORING_MODES = frozenset({"file", "span"})


@dataclass(frozen=True, slots=True)
class Campaign:
    root: Path
    config_path: Path
    raw: Mapping[str, Any]
    skill: str
    source_root: Path
    source_manifest: Path
    policy_path: Path
    report_root: Path
    working_root: Path
    tool_hashes: Mapping[str, str]
    superseded_tool_hashes: tuple[Mapping[str, str], ...] = ()
    accepted_completions: Mapping[str, AcceptedCompletion] = MappingProxyType({})
    authoring_mode: str = "file"
    content_catalog: Any = None

    @property
    def config_root(self) -> Path:
        """The campaign-files folder holding campaign.json, the manifest and the policy; root is the work folder."""

        return self.config_path.parent


@dataclass(frozen=True, slots=True)
class AcceptedCompletion:
    """Completed-evidence shape and any authenticated former working roots."""

    kind: str
    working_root: Path
    binds_policy: bool
    binds_tool_hashes: bool
    superseded_working_roots: tuple[Path, ...] = ()


@dataclass(frozen=True, slots=True)
class PreparedSource:
    """Immutable parser output bound to freshly read source authority."""

    rel: str
    source_raw: bytes
    source_sha256: str
    document: Any
    required_spans: tuple[Any, ...]
    # The digest the source had before mojibake repair, or None when it was read as written. The
    # repair moves the hash the campaign authenticates against, so the displaced value is kept
    # where the displacement happened rather than left to be re-derived.
    mojibake_repaired: str | None = None
    content_catalog: Any = None


@dataclass(frozen=True, slots=True)
class PatchSubmission:
    """Strictly parsed patch evidence derived from one immutable byte read."""

    raw_bytes: bytes
    raw_sha256: str
    patches: tuple[Mapping[str, Any], ...]


def stored_source_root(declared: Any) -> Path:
    """Read a campaign's stored source_root back to its absolute path, which need not exist yet.

    campaign_init stores it in paths.stored_path's form: tool-root-relative, or $SOURCE_ROOT/<path> for a source in
    the selected project folder on another volume than the tool root, read against the selected project folder.
    paths.resolve_user_path reads either form back, and an absolute value too, so existing campaign.json files read
    unchanged. A source outside every declared root refuses and is named in its shown form.
    """

    if type(declared) is not str or not declared:
        raise display_exception(PipelineError, 'campaign.validation.source.nonempty')
    try:
        return paths.resolve_user_path(declared, require_file=False)
    except (KaizenDenied, OSError, RuntimeError, ValueError) as exc:
        reason = exc.code if isinstance(exc, KaizenDenied) else display_text('campaign.validation.source.unresolvable')
        raise display_exception(
            PipelineError,
            'campaign.validation.source.refused',
            reason=capture(reason),
            path=capture(declared),
        ) from exc


def _required_hash(value: Any, *, label: str | Message) -> str:
    if (
        type(value) is not str
        or len(value) != 64
        or any(character not in _HASH_CHARS for character in value)
    ):
        raise display_exception(PipelineError, 'campaign.validation.hash.lowercase', label=capture(label))
    return value


def _superseded_tool_hashes(
    raw: Mapping[str, Any], current: Mapping[str, str]
) -> tuple[Mapping[str, str], ...]:
    """Read the tool-hash sets this campaign accepted before its current pins.

    An engine edit moves a package digest, and a completion integrated before that edit still
    names the digests that produced it. Recording each retired set here is what lets the audit
    keep accepting that completion record while every new completion binds the current pins. An entry
    equal to the current pins is refused because nothing has superseded it.
    """

    declared = raw.get("superseded_tool_hashes")
    if declared is None:
        return ()
    if not isinstance(declared, list):
        raise display_exception(PipelineError, 'campaign.validation.pins.array')
    entries: list[Mapping[str, str]] = []
    seen: list[dict[str, str]] = []
    for row in declared:
        if not isinstance(row, Mapping) or set(row) != set(current):
            raise display_exception(
                PipelineError,
                'campaign.validation.pins.fields',
                fields=capture(", ".join(sorted(current))),
            )
        entry = {
            name: _required_hash(row[name], label=display_text('campaign.validation.label.superseded_hash', name=capture(name)))
            for name in sorted(current)
        }
        if entry == dict(current):
            raise display_exception(PipelineError, 'campaign.validation.pins.current')
        if entry in seen:
            raise display_exception(PipelineError, 'campaign.validation.pins.duplicate')
        seen.append(entry)
        entries.append(MappingProxyType(entry))
    return tuple(entries)


_ACCEPTED_COMPLETION_KEYS = frozenset(
    {"kind", "working_root", "binds_policy", "binds_tool_hashes"}
)


_ACCEPTED_COMPLETION_OPTIONAL_KEYS = frozenset({"superseded_working_roots"})


def _superseded_working_roots(row: Mapping[str, Any], *, kind: str) -> tuple[Path, ...]:
    """Read the former homes one completion shape declares for its recorded paths.

    A former home no longer needs to exist; it is compared against recorded paths, never
    read. An entry is refused when it cannot be compared deterministically, repeats, or
    names the current working root, which nothing has superseded.
    """

    declared = row.get("superseded_working_roots")
    if declared is None:
        return ()
    if not isinstance(declared, list):
        raise display_exception(PipelineError, 'campaign.validation.roots.array', kind=capture(kind))
    roots: list[Path] = []
    for value in declared:
        if type(value) is not str or not value or not Path(value).is_absolute():
            raise display_exception(PipelineError, 'campaign.validation.roots.absolute', kind=capture(kind))
        resolved = Path(value).resolve(strict=False)
        if resolved in roots:
            raise display_exception(
                PipelineError,
                'campaign.validation.roots.duplicate',
                kind=capture(kind),
                value=capture(value),
            )
        roots.append(resolved)
    return tuple(roots)


def _accepted_completions(
    root: Path, raw: Mapping[str, Any]
) -> Mapping[str, AcceptedCompletion]:
    """Read the completion shapes this campaign declares, keyed by completion record kind."""

    declared = raw.get("accepted_completions")
    if declared is None:
        return MappingProxyType({})
    if not isinstance(declared, list):
        raise display_exception(PipelineError, 'campaign.validation.completion.array')
    accepted: dict[str, AcceptedCompletion] = {}
    for row in declared:
        if not isinstance(row, Mapping) or not (
            _ACCEPTED_COMPLETION_KEYS
            <= set(row)
            <= _ACCEPTED_COMPLETION_KEYS | _ACCEPTED_COMPLETION_OPTIONAL_KEYS
        ):
            raise display_exception(
                PipelineError,
                'campaign.validation.completion.fields',
                required=capture(", ".join(sorted(_ACCEPTED_COMPLETION_KEYS))),
                optional=capture(", ".join(sorted(_ACCEPTED_COMPLETION_OPTIONAL_KEYS))),
            )
        kind = row["kind"]
        if type(kind) is not str or not kind or kind == ENGINE_COMPLETION_KIND:
            raise display_exception(
                PipelineError,
                'campaign.validation.completion.kind',
                reserved_kind=capture(ENGINE_COMPLETION_KIND),
            )
        if kind in accepted:
            raise display_exception(PipelineError, 'campaign.validation.completion.duplicate', kind=capture(kind))
        for flag in ("binds_policy", "binds_tool_hashes"):
            if type(row[flag]) is not bool:
                raise display_exception(
                    PipelineError,
                    'campaign.validation.completion.boolean',
                    flag=capture(flag),
                    kind=capture(kind),
                )
        working_root = _configured_directory(
            root, row["working_root"], label=display_text('campaign.validation.label.working_root', kind=capture(kind))
        )
        superseded = _superseded_working_roots(row, kind=kind)
        if working_root in superseded:
            raise display_exception(PipelineError, 'campaign.validation.roots.current', kind=capture(kind))
        accepted[kind] = AcceptedCompletion(
            kind=kind,
            working_root=working_root,
            binds_policy=row["binds_policy"],
            binds_tool_hashes=row["binds_tool_hashes"],
            superseded_working_roots=superseded,
        )
    return MappingProxyType(accepted)


def declared_authoring_mode(config_path: str | os.PathLike[str]) -> str:
    """Return the authoring mode a campaign declares, without authenticating the campaign.

    The value may be the campaign.json, either folder, or a shard of either. Telemetry labels a
    lane with the mode that produced it. Full authentication would withhold that label for reasons
    which have nothing to do with it, and a measurement is worth less unlabelled than mislabelled,
    so an unreadable or unknown declaration, or a location outside the campaign folders, reads as
    the default.
    """

    try:
        raw = json.loads(campaign_layout.config_for(config_path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return "file"
    mode = raw.get("authoring_mode", "file") if isinstance(raw, Mapping) else "file"
    return mode if type(mode) is str and mode in AUTHORING_MODES else "file"


def _campaign_folders(config_path: str | os.PathLike[str]) -> tuple[Path, Path]:
    """Return the campaign.json a path names and the campaign's work folder, through the layout.

    The value may be the campaign.json, either folder, or a shard of either. A campaign.json outside
    the campaigns folder does not load, so a configuration in a work folder is never read.
    """

    try:
        located = campaign_layout.config_for(config_path)
        work = campaign_layout.work_folder(located.parent)
    except campaign_layout.CampaignLayoutError as exc:
        raise display_exception(PipelineError, 'campaign.validation.config.refused', error=capture(exc)) from exc
    path = _plain_file(located, label=display_text('campaign.validation.label.config'))
    try:
        root = work.resolve(strict=True)
    except OSError as exc:
        raise display_exception(
            PipelineError,
            'campaign.validation.work.unavailable',
            path=capture(shown_location(work)),
            reason=capture(error_reason(exc)),
        ) from exc
    if not root.is_dir():
        raise display_exception(PipelineError, 'campaign.validation.work.directory', path=capture(shown_location(root)))
    return path, root


def _load_campaign(
    config_path: str | os.PathLike[str], *, replay_tool_drift: bool
) -> Campaign:
    path, root = _campaign_folders(config_path)
    config_root = path.parent
    raw = _load_json(path)
    if not isinstance(raw, Mapping):
        raise display_exception(PipelineError, 'campaign.validation.config.object')
    if raw.get("schema_version") != 1:
        raise display_exception(PipelineError, 'campaign.validation.config.version')
    skill = raw.get("skill")
    if type(skill) is not str or not skill or "/" in skill or "\\" in skill:
        raise display_exception(PipelineError, 'campaign.validation.config.skill')
    authoring_mode = raw.get("authoring_mode", "file")
    if type(authoring_mode) is not str or authoring_mode not in AUTHORING_MODES:
        raise display_exception(PipelineError, 'campaign.validation.config.mode')

    # The source is stored in paths.stored_path's form, the manifest and policy relative to the
    # campaign-files folder, and the working and report roots relative to the work folder.
    source_root = _existing_directory(stored_source_root(raw.get("source_root")), label=display_text('campaign.validation.label.source_root'))
    source_manifest = _configured_file(
        config_root, raw.get("source_manifest"), label=display_text('campaign.validation.label.manifest')
    )
    policy_path = _configured_file(config_root, raw.get("policy"), label=display_text('campaign.validation.label.policy'))
    working_value = raw.get("working_root", DEFAULT_WORKING_ROOT)
    if type(working_value) is not str or not working_value:
        raise display_exception(PipelineError, 'campaign.validation.work.relative')
    working_root = (root / working_value).resolve(strict=False)
    if Path(working_value).is_absolute() or not _is_within(working_root, root):
        raise display_exception(PipelineError, 'campaign.validation.work.contained')
    # A campaign that moves its working output takes its packet and verification reports with it.
    report_value = raw.get("report_root", f"{working_value}/{REPORTS_DIRECTORY}")
    if type(report_value) is not str or not report_value:
        raise display_exception(PipelineError, 'campaign.validation.report.relative')
    report_root = (root / report_value).resolve(strict=False)
    if Path(report_value).is_absolute() or not _is_within(report_root, working_root):
        raise display_exception(PipelineError, 'campaign.validation.report.contained')

    # Campaign pins authenticate the parser and verifier package bytes.
    configured_tools = {
        name: _required_hash(raw.get(f"{name}_sha256"), label=f"{name}_sha256")
        for name in ("parser", "verifier")
    }
    from ..classification.catalog import using_catalog
    from ..classification.snapshots import read_campaign_catalog

    content_catalog = read_campaign_catalog(root, raw, current=replay_tool_drift)
    with using_catalog(content_catalog):
        running_tools = tool_identity.engine_tool_hashes()
    tool_hashes: dict[str, str] = dict(running_tools)
    for name, expected in configured_tools.items():
        actual = running_tools[name]
        if actual != expected and not replay_tool_drift:
            raise display_exception(
                PipelineError,
                'campaign.validation.pins.mismatch',
                name=capture(name),
                expected=capture(expected),
                actual=capture(actual),
            )
    superseded_tool_hashes = _superseded_tool_hashes(raw, configured_tools)
    if replay_tool_drift and configured_tools != tool_hashes:
        superseded_tool_hashes = (
            MappingProxyType(dict(configured_tools)), *superseded_tool_hashes
        )

    manifest_expected = _required_hash(
        raw.get("source_manifest_sha256"),
        label="source_manifest_sha256",
    )
    manifest_actual = _sha256_file(source_manifest)
    if manifest_actual != manifest_expected:
        raise display_exception(
            PipelineError,
            'campaign.validation.manifest.mismatch',
            expected=capture(manifest_expected),
            actual=capture(manifest_actual),
        )
    policy_expected = _required_hash(raw.get("policy_sha256"), label="policy_sha256")
    policy_actual = _sha256_file(policy_path)
    if policy_actual != policy_expected:
        raise display_exception(
            PipelineError,
            'campaign.validation.policy.mismatch',
            expected=capture(policy_expected),
            actual=capture(policy_actual),
        )

    return Campaign(
        root=root,
        config_path=path,
        raw=raw,
        skill=skill,
        source_root=source_root,
        source_manifest=source_manifest,
        policy_path=policy_path,
        report_root=report_root,
        working_root=working_root,
        tool_hashes=tool_hashes,
        superseded_tool_hashes=superseded_tool_hashes,
        accepted_completions=_accepted_completions(root, raw),
        authoring_mode=authoring_mode,
        content_catalog=content_catalog,
    )


def load_campaign(config_path: str | os.PathLike[str]) -> Campaign:
    """Load campaign authority and require its tool pins to match the engine."""

    return _load_campaign(config_path, replay_tool_drift=False)


def load_campaign_for_replay(config_path: str | os.PathLike[str]) -> Campaign:
    """Authenticate campaign authority while allowing reported tool-pin drift."""

    return _load_campaign(config_path, replay_tool_drift=True)


def _normalise_rel(value: object, skill: str) -> str:
    if type(value) is not str or not value or "\\" in value:
        raise display_exception(PipelineError, 'campaign.validation.rel.nonempty')
    # Manifest rows emitted by this tool are already canonical. Avoid creating
    # thousands of PurePosixPath objects for that overwhelmingly common case;
    # ambiguous inputs still use the original path parser below.
    if (
        value[0] != "/"
        and "//" not in value
        and value[-1] != "/"
        and "." not in value.split("/")
        and ".." not in value.split("/")
    ):
        head, separator, _tail = value.partition("/")
        if separator and head == skill:
            return value
    pure = PurePosixPath(value)
    if pure.is_absolute() or any(part in {"", ".", ".."} for part in pure.parts):
        raise display_exception(PipelineError, 'campaign.validation.rel.canonical', value=capture(value))
    if not pure.parts or pure.parts[0] != skill:
        raise display_exception(PipelineError, 'campaign.validation.rel.skill', skill=capture(skill))
    return pure.as_posix()


_MANIFEST_MEMO: dict[tuple[str, str, str], tuple[str, ...]] = {}


_MANIFEST_REL_SET_MEMO: dict[tuple[str, str, str], frozenset[str]] = {}


_PREPARED_SOURCE_MEMO: dict[tuple[str, ...], PreparedSource] = {}


_VERIFICATION_MEMO: dict[tuple[str, ...], Any] = {}


_EPHEMERAL_MEMO_LIMIT = 8


def _manifest_rels(campaign: Campaign) -> tuple[str, ...]:
    expected_digest = campaign.raw.get("source_manifest_sha256")
    memo_key = (str(campaign.source_manifest), str(expected_digest), campaign.skill)
    memoized = _MANIFEST_MEMO.get(memo_key)
    if memoized is not None:
        return memoized
    value = _load_json(campaign.source_manifest)
    if not isinstance(value, Mapping) or not isinstance(value.get("entries"), list):
        raise display_exception(PipelineError, 'campaign.validation.manifest.entries')
    rels: list[str] = []
    folded: set[str] = set()
    for row in value["entries"]:
        if not isinstance(row, Mapping) or row.get("skill") != campaign.skill:
            continue
        rel = _normalise_rel(row.get("file"), campaign.skill)
        key = rel.casefold()
        if key in folded:
            raise display_exception(PipelineError, 'campaign.validation.manifest.duplicate', rel=capture(rel))
        folded.add(key)
        rels.append(rel)
    if not rels:
        raise display_exception(PipelineError, 'campaign.validation.manifest.empty', skill=capture(campaign.skill))
    result = tuple(rels)
    _MANIFEST_MEMO[memo_key] = result
    return result


def _manifest_rel_set(campaign: Campaign) -> frozenset[str]:
    expected_digest = campaign.raw.get("source_manifest_sha256")
    memo_key = (str(campaign.source_manifest), str(expected_digest), campaign.skill)
    memoized = _MANIFEST_REL_SET_MEMO.get(memo_key)
    if memoized is not None:
        return memoized
    if len(_MANIFEST_REL_SET_MEMO) >= _EPHEMERAL_MEMO_LIMIT:
        _MANIFEST_REL_SET_MEMO.clear()
    result = frozenset(_manifest_rels(campaign))
    _MANIFEST_REL_SET_MEMO[memo_key] = result
    return result


def _bounded_memo_store(target: dict, key: tuple[str, ...], value: Any) -> None:
    if len(target) >= _EPHEMERAL_MEMO_LIMIT and key not in target:
        target.clear()
    target[key] = value


def _campaign_authority_key(campaign: Campaign) -> tuple[str, ...]:
    return (
        str(campaign.root),
        campaign.skill,
        str(campaign.raw.get("source_manifest_sha256")),
        str(campaign.raw.get("policy_sha256")),
        str(campaign.tool_hashes.get("parser")),
        str(campaign.tool_hashes.get("verifier")),
    )
