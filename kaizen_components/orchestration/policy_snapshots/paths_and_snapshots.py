"""Bounded top-level function fragments for kaizen_components.orchestration.policy."""

from __future__ import annotations

from ..policy_support import (
    PERMISSION_MODE_VERSION,
    PROTECTED_PATH_VERSION,
    PolicyEngine,
    PolicySnapshot,
    _DRIVE_RE,
    _LONG_PREFIX,
    _LONG_PREFIX_FWD,
    _LONG_UNC,
    _LONG_UNC_FWD,
    _MNT_RE,
    _MUTATOR_TOKENS,
    _REDIRECT_RE,
    _SHIPPED_OS_ROOTS,
    fetch_all,
    json,
    load_rules,
    new_id,
    now,
    ntpath,
    os,
    posixpath,
    shlex,
    utc_text_hash,
    validate_record,
    write_tx,
)
from ...legacy_test_rows import reject_legacy_test_write
def canonicalize_path(raw: str | None, cwd: str | None = None) -> str | None:
    r"""Canonical comparison form of a raw path token, platform-independent.

    Windows-origin forms (drive-letter, UNC, ``\\?\`` long-path, ``\\?\UNC\``, WSL ``/mnt/<letter>/``)
    normalize to a casefolded backslash form via ``ntpath`` (case-insensitive, so ``C:\X`` == ``c:/x``).
    Pure POSIX absolute paths (a leading ``/`` that is not ``/mnt/<letter>`` and carries no backslash or
    drive) normalize via ``posixpath`` and KEEP case (POSIX is case-sensitive). A relative path resolves
    against ``cwd`` when given, else is returned normalized-but-non-canonical (it can never match an
    allow rule; protected-prefix scanning still sees it best-effort). ``ntpath``/``posixpath`` are used
    explicitly rather than ``os.path`` so behavior does not depend on the running OS.
    """
    if raw is None:
        return None
    s = str(raw).strip().strip('"').strip("'")
    if not s:
        return s

    # WSL drive mount -> Windows drive path (checked before the generic POSIX branch, since it maps to
    # a case-insensitive Windows volume). /mnt/c/x -> c:\x.
    mnt = _MNT_RE.match(s)
    if mnt:
        drive, rest = mnt.group(1), (mnt.group(2) or "")
        return ntpath.normpath(f"{drive}:{rest}").casefold()

    # Strip \\?\ long-path and \\?\UNC\ prefixes to their plain form before normalizing.
    if s.startswith(_LONG_UNC) or s.startswith(_LONG_UNC_FWD):
        s = "\\\\" + s[len(_LONG_UNC):]
    elif s.startswith(_LONG_PREFIX) or s.startswith(_LONG_PREFIX_FWD):
        s = s[len(_LONG_PREFIX):]

    looks_windows = bool(_DRIVE_RE.match(s)) or s.startswith("\\\\") or "\\" in s and not s.startswith("/")
    if s.startswith("/") and not looks_windows:
        # Pure POSIX absolute: case-sensitive normalize, keep case.
        return posixpath.normpath(s)

    if not (s.startswith("/") or _DRIVE_RE.match(s) or s.startswith("\\\\")):
        # Relative path. Resolve against cwd when we have one (so it can canonicalize to an absolute
        # comparable form); otherwise leave it non-canonical (never allow-matchable, still scannable).
        if cwd:
            base = canonicalize_path(cwd)
            if base is not None:
                joined = ntpath.join(base, s.replace("/", "\\")) if "\\" in base else posixpath.join(base, s)
                return canonicalize_path(joined)
        # Non-canonical: casefold the ntpath form so best-effort prefix scans are stable.
        return ntpath.normpath(s).casefold()

    return ntpath.normpath(s).casefold()
def _prefix_sep(prefix: str) -> str:
    """Pick the separator (`\\` or `/`) implied by an already-canonical prefix."""
    return "\\" if "\\" in prefix else "/"
def prefix_match(target: str | None, prefix: str | None) -> bool:
    r"""Boundary-aware prefix test: ``c:\foo`` matches ``c:\foo\bar`` and ``c:\foo`` itself, but NOT
    ``c:\foobar``. Both operands are already-canonical strings."""
    if not target or not prefix:
        return False
    if target == prefix:
        return True
    sep = _prefix_sep(prefix)
    anchored = prefix if prefix.endswith(sep) else prefix + sep
    return target.startswith(anchored)
def split_segments(command: str) -> list[str]:
    """Split a shell string into command segments on ``; && || | &`` and newlines. Coarse and
    conservative -- it over-splits harmlessly (an operator inside a quoted string still splits), which
    only ever makes the invariant scan MORE eager to deny."""
    tmp = command.replace("&&", "\n").replace("||", "\n").replace("|", "\n").replace(";", "\n").replace("&", "\n")
    return [seg.strip() for seg in tmp.splitlines() if seg.strip()]
def _segment_token_lists(segment: str) -> tuple[list[str], list[str]]:
    """Two token views of one segment: shlex(posix=True) per the contract, plus a raw ``str.split()``.
    The raw split is the documented fallback for backslash paths that posix-shlex mangles (``D:\tools\
    git.exe`` -> the basename check would otherwise miss it); both views are scanned so a git/mutator
    token is caught in whichever survives."""
    try:
        shlex_toks = shlex.split(segment, posix=True)
    except ValueError:
        shlex_toks = segment.split()
    return shlex_toks, segment.split()
def _basename_low(token: str) -> str:
    # ntpath.basename so a full path (any separator) reduces to its command name.
    """Brief docstring: casefolded ntpath basename for verb/command-name matching across separators. (audit-confirmed)."""
    return ntpath.basename(token).casefold()
def _tokens_have_git_push(tokens: list[str]) -> bool:
    """A ``git``/``git.exe`` token (basename match) followed LATER in the same token list by a bare
    ``push`` token."""
    git_at = None
    for i, tok in enumerate(tokens):
        if _basename_low(tok) in ("git", "git.exe"):
            git_at = i
            break
    if git_at is None:
        return False
    return any(tok.casefold() == "push" for tok in tokens[git_at + 1:])
def command_has_git_push(command: str) -> bool:
    """True when any segment is a git-push invocation. Conservative OVER-deny by design (e.g.
    ``echo git push`` denies): a false git-push denial is safe; a missed one is not."""
    for segment in split_segments(command):
        shlex_toks, raw_toks = _segment_token_lists(segment)
        if _tokens_have_git_push(shlex_toks) or _tokens_have_git_push(raw_toks):
            return True
    return False
def _segment_write_targets(segment: str) -> tuple[list[str], bool]:
    """Return (redirect-target tokens, has-mutator-token) for one segment. Redirect targets come from
    ``>``/``>>``; the mutator flag is any _MUTATOR_TOKENS basename in the segment."""
    redirects = [m.group(1) for m in _REDIRECT_RE.finditer(segment)]
    shlex_toks, raw_toks = _segment_token_lists(segment)
    has_mutator = any(
        _basename_low(tok) in _MUTATOR_TOKENS for tok in (*shlex_toks, *raw_toks)
    )
    return redirects, has_mutator
def _segment_path_tokens(segment: str) -> list[str]:
    """Candidate path tokens in a segment: every token that looks like a path (drive/UNC/absolute/
    contains a separator), from both token views, plus redirect targets."""
    shlex_toks, raw_toks = _segment_token_lists(segment)
    out: list[str] = []
    for tok in (*shlex_toks, *raw_toks):
        if _DRIVE_RE.match(tok) or tok.startswith("\\\\") or tok.startswith("/") or "\\" in tok or "/" in tok:
            out.append(tok)
    out.extend(m.group(1) for m in _REDIRECT_RE.finditer(segment))
    return out
def _shipped_user_protected() -> list[str]:
    """Per-user protected floor entries expanded via env/home at build time (never a hardcoded user
    path). Windows: the Startup FOLDER + PowerShell profile locations. Unix: shell rc FILES. Narrow by
    design -- only these specific files/folders, so a generic AppData/home/temp write is NOT caught."""
    out: list[str] = []
    home = os.path.expanduser("~")
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        documents = ntpath.join(home, "Documents") if home else None
        roaming = appdata or (ntpath.join(home, "AppData", "Roaming") if home else None)
        if roaming:
            out.append(ntpath.join(roaming, "Microsoft", "Windows", "Start Menu", "Programs", "Startup"))
        if documents:
            out.append(ntpath.join(documents, "WindowsPowerShell", "Microsoft.PowerShell_profile.ps1"))
            out.append(ntpath.join(documents, "PowerShell", "Microsoft.PowerShell_profile.ps1"))
    elif os.name == "posix" and home:
        for rc in (".bashrc", ".profile", ".zshrc", ".bash_profile", ".zprofile"):
            out.append(posixpath.join(home, rc))
    return out
def shipped_protected_paths() -> list[str]:
    """The canonical shipped protected floor: OS roots + per-user startup/profile files. Merged into
    every engine at construction so a rule-less engine still enforces INV_PROTECTED_PATH on them."""
    raw = [*_SHIPPED_OS_ROOTS, *_shipped_user_protected()]
    return [p for p in (canonicalize_path(x) for x in raw) if p]
def load_protected_paths() -> list[str]:
    """Canonical protected-path prefixes = active ``private_policy`` rows WHERE trigger='protected-path'
    (body = one path prefix per line). CONNECT-PER-CALL via fetch_all; the daemon loads these once at
    boot. Never hardcodes a real path -- the operator mints them through the X1 CLI op."""
    rows = fetch_all(
        "SELECT body FROM private_policy "
        "WHERE status = 'active' AND trigger = 'protected-path' AND is_test = 0"
    )
    prefixes: list[str] = []
    for (body,) in rows:
        for line in (body or "").splitlines():
            canon = canonicalize_path(line)
            if canon:
                prefixes.append(canon)
    return prefixes
def _rule_from_row(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "rule_type": row[1],
        "verb": row[2],
        "match_kind": row[3],
        "pattern": row[4],
        "engine": row[5],
        "enabled": int(row[6]) if row[6] is not None else 1,
    }
def _load_rules_with_count() -> tuple[list[dict[str, Any]], int]:
    """Load enabled authority rules and return valid rows plus the skipped-row count."""
    rows = fetch_all(
        "SELECT id, rule_type, verb, match_kind, pattern, engine, enabled FROM authority_rules "
        "WHERE enabled = 1 AND is_test = 0 ORDER BY created_at"
    )
    loaded: list[dict[str, Any]] = []
    skipped = 0
    for row in rows:
        rule = _rule_from_row(row)
        try:
            validate_record(
                "authority_rule",
                {
                    "rule_type": rule["rule_type"],
                    "verb": rule["verb"],
                    "match_kind": rule["match_kind"],
                    "pattern": rule["pattern"],
                    "engine": rule["engine"],
                    "summary": "loaded authority rule",
                },
            )
        except Exception:  # noqa: BLE001 -- a malformed rule row is dropped, not fatal
            skipped += 1
            continue
        loaded.append(rule)
    return loaded, skipped
def store_rule(rule: dict[str, Any], is_test: bool = False) -> str:
    """Persist one authority rule (validate_record + write_tx insert). Returns the new id."""
    test_flag = reject_legacy_test_write(is_test)
    clean = {
        "rule_type": rule["rule_type"],
        "verb": rule["verb"],
        "match_kind": rule["match_kind"],
        "pattern": rule["pattern"],
        "engine": rule.get("engine"),
        "summary": rule.get("summary", "authority rule"),
    }
    validate_record("authority_rule", {k: v for k, v in clean.items() if v not in (None, "")})
    record_id = new_id("aurule")
    created = now()
    enabled = 0 if rule.get("enabled") is False else 1
    content_hash = utc_text_hash({"id": record_id, **clean})
    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT INTO authority_rules "
            "(id, created_at, updated_at, rule_type, verb, match_kind, pattern, engine, enabled, "
            "summary, content_hash, is_test) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record_id, created, created, clean["rule_type"], clean["verb"], clean["match_kind"],
                clean["pattern"], clean["engine"], enabled, clean["summary"], content_hash, test_flag,
            ),
        )

    write_tx(op)
    return record_id
def _approval_payload(correlation_id: str) -> str:
    return json.dumps({"request_type": "tool_approval", "correlation_id": correlation_id})
def _open_approval_id(session_id: str, correlation_id: str) -> str | None:
    return next(iter(_approval_ids(session_id, correlation_id, state="open")), None)
def _approval_ids(session_id: str, correlation_id: str, *, state: str | None = None) -> list[str]:
    """Newest-first C4 ids scoped to the public approval alternate key."""

    sql = "SELECT id FROM approval_requests WHERE session_id = ? AND correlation_id = ? AND is_test = 0"
    params: tuple[str, ...] = (session_id, correlation_id)
    if state is not None:
        sql += " AND state = ?"
        params += (state,)
    rows = fetch_all(sql + " ORDER BY created_at DESC, id DESC", params)
    return [str(row[0]) for row in rows]
def default_vendor_config_paths() -> list[str]:
    """The two vendor global-config files, resolved via expanduser (both files, canonicalized in the
    engine): ``~/.claude/settings.json`` and ``~/.codex/config.toml``."""
    return [
        os.path.expanduser("~/.claude/settings.json"),
        os.path.expanduser("~/.codex/config.toml"),
    ]
def build_engine_from_db() -> PolicyEngine:
    """Factory: a PolicyEngine loaded from the DB (protected paths + authority rules) with the default
    vendor-config paths. The supervisor calls this at boot so protected prefixes load at daemon start."""
    return PolicyEngine(
        protected_paths=load_protected_paths(),
        rules=load_rules(),
        vendor_config_paths=default_vendor_config_paths(),
    )
def _rule_identity(rule: Mapping[str, Any]) -> tuple[str, str, str]:
    """The hash-relevant identity of one applicable rule: (id, rule_type, pattern). Two profiles differ
    when any applicable rule's id/type/pattern differs; ordering is normalized away (sorted) upstream."""
    return (str(rule.get("id", "")), str(rule.get("rule_type", "")), str(rule.get("pattern", "")))
def compute_profile_hash(
    engine: str,
    permission_mode: str,
    workspace_root: str | None,
    designated_write_roots: list[str] | tuple[str, ...],
    rules: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    *,
    permission_mode_version: int = PERMISSION_MODE_VERSION,
    protected_path_version: int = PROTECTED_PATH_VERSION,
) -> str:
    """Stable sha256 identity of a policy profile over the canonical JSON of:
    (engine, permission_mode, permission-mode version, canonical workspace_root, sorted normalized
    designated roots, sorted applicable rule ids+type+pattern, protected-path version).

    Order-INSENSITIVE (roots + rule identities are sorted) so two constructions with differently ordered
    inputs hash equal; changing ANY of those inputs changes the hash. ``args``: designated_write_roots and
    rules are canonicalized/normalized here so a caller may pass raw or pre-normalized forms."""
    norm_roots = sorted({p for p in (canonicalize_path(r) for r in designated_write_roots) if p})
    rule_ids = sorted(_rule_identity(r) for r in rules)
    payload = {
        "engine": engine,
        "permission_mode": permission_mode,
        "permission_mode_version": permission_mode_version,
        "workspace_root": canonicalize_path(workspace_root) if workspace_root else None,
        "designated_write_roots": norm_roots,
        "rules": rule_ids,
        "protected_path_version": protected_path_version,
    }
    return utc_text_hash(payload)
def build_policy_snapshot(
    engine: str,
    permission_mode: str,
    workspace_root: str | None,
    designated_write_roots: list[str],
    rules: list[dict[str, Any]],
    protected_paths: list[str] | None = None,
    vendor_config_paths: list[str] | None = None,
) -> PolicySnapshot:
    """Cut an immutable :class:`PolicySnapshot` for a session.

    ``rules`` is the applicable authority-rule set (already engine-filtered by the caller if desired;
    the snapshot materializes a copy so later DB edits cannot leak in). ``protected_paths`` defaults to
    the DB-loaded prefixes; the shipped floor is always merged in by the engine, so the snapshot captures
    the FULL protected set (floor + DB + operator) for hash stability. ``vendor_config_paths`` defaults
    to :func:`default_vendor_config_paths`. ``permission_mode`` unknown -> falls to the engine's 'ask'.

    Wave-2 supervisor consumes this: it filters rules for the engine, resolves the mode profile's
    designated roots, then calls this once per session and stores ``snapshot.profile_hash`` on the T5 row.
    """
    prot_in = protected_paths if protected_paths is not None else load_protected_paths()
    vendor_in = vendor_config_paths if vendor_config_paths is not None else default_vendor_config_paths()
    # Build a transient engine to materialize the CANONICAL, floor-merged, deduped forms exactly as the
    # decider will see them -- the snapshot then captures those canonical forms verbatim.
    tmp = PolicyEngine(
        protected_paths=list(prot_in),
        rules=[dict(r) for r in rules],
        vendor_config_paths=list(vendor_in),
        permission_mode=permission_mode,
        workspace_root=workspace_root,
        designated_write_roots=list(designated_write_roots),
    )
    frozen_rules = tuple(tuple(sorted(dict(rule).items())) for rule in tmp.rules)
    profile_hash = compute_profile_hash(
        engine=engine,
        permission_mode=tmp.permission_mode,
        workspace_root=tmp.workspace_root,
        designated_write_roots=tmp.designated_write_roots,
        rules=tmp.rules,
    )
    return PolicySnapshot(
        engine=engine,
        permission_mode=tmp.permission_mode,
        workspace_root=tmp.workspace_root,
        designated_write_roots=tuple(tmp.designated_write_roots),
        rules=frozen_rules,
        protected_paths=tuple(tmp.protected_paths),
        vendor_config_paths=tuple(tmp.vendor_config_paths),
        permission_mode_version=PERMISSION_MODE_VERSION,
        protected_path_version=PROTECTED_PATH_VERSION,
        profile_hash=profile_hash,
    )
def snapshot_to_json(snapshot: PolicySnapshot) -> str:
    """Serialize an immutable PolicySnapshot for durable storage on the C1 session row (conversation
    continuation across daemon restarts): rehydration must decide from the ORIGINAL captured inputs,
    never re-read live rules. Round-trips exactly through :func:`snapshot_from_json`."""
    return json.dumps({
        "engine": snapshot.engine,
        "permission_mode": snapshot.permission_mode,
        "workspace_root": snapshot.workspace_root,
        "designated_write_roots": list(snapshot.designated_write_roots),
        "rules": snapshot.rule_dicts(),
        "protected_paths": list(snapshot.protected_paths),
        "vendor_config_paths": list(snapshot.vendor_config_paths),
        "permission_mode_version": snapshot.permission_mode_version,
        "protected_path_version": snapshot.protected_path_version,
        "profile_hash": snapshot.profile_hash,
    }, ensure_ascii=True, sort_keys=True)
def snapshot_from_json(text: str) -> PolicySnapshot:
    """Rehydrate a stored PolicySnapshot verbatim (no re-canonicalization, no live DB reads -- the
    stored form IS the canonical materialized capture). Raises ValueError/KeyError on a malformed
    payload; callers fail closed (a conversation without a valid snapshot is not resumable)."""
    data = json.loads(text)
    return PolicySnapshot(
        engine=str(data["engine"]),
        permission_mode=str(data["permission_mode"]),
        workspace_root=data["workspace_root"],
        designated_write_roots=tuple(data["designated_write_roots"]),
        rules=tuple(tuple(sorted(dict(rule).items())) for rule in data["rules"]),
        protected_paths=tuple(data["protected_paths"]),
        vendor_config_paths=tuple(data["vendor_config_paths"]),
        permission_mode_version=int(data["permission_mode_version"]),
        protected_path_version=int(data["protected_path_version"]),
        profile_hash=str(data["profile_hash"]),
    )
