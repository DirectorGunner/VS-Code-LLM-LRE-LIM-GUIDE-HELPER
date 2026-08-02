"""Bounded Claude runtime implementation functions."""

from __future__ import annotations

from ..claude_runtime_support import (
    ClaudeRuntimeError,
    INTEGRITY_FILE,
    PARTIAL_MAX_AGE_SECONDS,
    Path,
    RUNTIME_KIND,
    SDK_PACKAGE,
    SDK_VERSION,
    WORKER_PROTOCOL,
    ZOD_VERSION,
    _COMPILED_OUTPUT_FIELDS,
    _INTEGRITY_SCHEMA,
    _NPM_REGISTRY,
    _TARGET_NAME_RE,
    os,
    shutil,
    subprocess,
    time,
)
from .manifest_lock import (
    _compiled_output_paths,
    _require_non_system_runtime,
    _runtime_root,
)
from .runtime_files import (
    _blocked_npm_env_key,
    _contained,
    _is_reparse,
    _read_json,
    _regular_file,
    _sha256,
    _source_identity,
    _tree_sha256,
)
def _native_relative(os_id: str, arch: str) -> Path:
    package = f"claude-agent-sdk-{os_id}-{arch}"
    executable = "claude.exe" if os_id == "win32" else "claude"
    return Path("node_modules") / "@anthropic-ai" / package / executable


def _run(runner: Runner, argv: list[str], *, cwd: Path, env: Mapping[str, str], timeout: int,
         field: str) -> None:
    try:
        result = runner(argv, cwd=str(cwd), env=dict(env), capture_output=True, text=True,
                        timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        raise ClaudeRuntimeError(field=field) from error
    if not isinstance(result, subprocess.CompletedProcess) or result.returncode != 0:
        raise ClaudeRuntimeError(field=field)


def _npm_environment(runtime_root: Path) -> dict[str, str]:
    npm_root = runtime_root / "_npm"
    cache, temporary, config, prefix = (
        npm_root / "cache", npm_root / "temp", npm_root / "config", npm_root / "prefix",
    )
    for directory in (cache, temporary, config, prefix):
        directory.mkdir(parents=True, exist_ok=True)
    env = {str(key): str(value) for key, value in os.environ.items()
           if not _blocked_npm_env_key(str(key))}
    inherited_path = next((value for key, value in env.items() if key == "PATH"), None)
    if inherited_path is None:
        inherited_path = next((value for key, value in env.items() if key.casefold() == "path"), "")
    env = {key: value for key, value in env.items() if key.casefold() != "path"}
    if inherited_path:
        env["PATH"] = inherited_path
    env.update({
        "TEMP": str(temporary),
        "TMP": str(temporary),
        "TMPDIR": str(temporary),
        "SQLITE_TMPDIR": str(temporary),
        "NPM_CONFIG_CACHE": str(cache),
        "NPM_CONFIG_USERCONFIG": str(config / "user.npmrc"),
        "NPM_CONFIG_GLOBALCONFIG": str(config / "global.npmrc"),
        "NPM_CONFIG_PREFIX": str(prefix),
        "NPM_CONFIG_REGISTRY": _NPM_REGISTRY,
        "NPM_CONFIG_REPLACE_REGISTRY_HOST": "never",
        "NPM_CONFIG_STRICT_SSL": "true",
        "NPM_CONFIG_IGNORE_SCRIPTS": "true",
        "NPM_CONFIG_UPDATE_NOTIFIER": "false",
        "NPM_CONFIG_FUND": "false",
        "NPM_CONFIG_AUDIT": "false",
        "NODE_REPL_HISTORY": str(temporary / "node_repl_history"),
    })
    return env


def cleanup_abandoned_partials(repo_root_or_runtime_root: str | os.PathLike[str], *,
                               now: float | None = None) -> list[str]:
    """Remove only direct, older-than-24h installer stages from the selected runtime root."""

    root = _runtime_root(repo_root_or_runtime_root)
    if not root.exists():
        return []
    root = root.resolve()
    removed: list[str] = []
    cutoff = (time.time() if now is None else now) - PARTIAL_MAX_AGE_SECONDS
    for entry in root.iterdir():
        if not entry.name.startswith(".partial-") or _is_reparse(entry, field="runtime_cleanup"):
            continue
        try:
            modified = entry.stat().st_mtime
        except OSError:
            continue
        resolved = entry.resolve()
        if modified < cutoff and resolved.parent == root and _contained(resolved, root):
            if entry.is_dir():
                shutil.rmtree(entry)
            elif entry.is_file():
                entry.unlink()
            removed.append(entry.name)
    return sorted(removed)


def _validate_target(
    target: Path,
    *,
    expected_lock_hash: str | None = None,
    expected_source_identity: str | None = None,
) -> dict[str, Any]:
    """Verify schema/version pins, file and tree hashes, node identity, and source-derived target name."""
    if _is_reparse(target, field="runtime_target") or not target.is_dir():
        raise ClaudeRuntimeError(field="runtime_target")
    integrity = _read_json(target / INTEGRITY_FILE, "runtime_integrity")
    required = {
        "schema", "runtime_kind", "sdk_version", "zod_version", "worker_protocol",
        "lock_sha256", "manifest_sha256", "package_json_sha256", *_COMPILED_OUTPUT_FIELDS.values(),
        "native_relative", "native_sha256", "node_modules_sha256", "node_executable", "node_sha256",
    }
    if set(integrity) != required or integrity.get("schema") != _INTEGRITY_SCHEMA:
        raise ClaudeRuntimeError(field="runtime_integrity")
    if integrity.get("runtime_kind") != RUNTIME_KIND or integrity.get("sdk_version") != SDK_VERSION:
        raise ClaudeRuntimeError(field="runtime_integrity")
    if integrity.get("zod_version") != ZOD_VERSION or integrity.get("worker_protocol") != WORKER_PROTOCOL:
        raise ClaudeRuntimeError(field="runtime_integrity")
    if expected_lock_hash is not None and integrity.get("lock_sha256") != expected_lock_hash:
        raise ClaudeRuntimeError(field="runtime_integrity")
    source_identity = _source_identity(target, field="runtime_integrity")
    if expected_source_identity is not None and source_identity != expected_source_identity:
        raise ClaudeRuntimeError(field="runtime_integrity")
    if _TARGET_NAME_RE.fullmatch(target.name) is not None and target.name[:64] != source_identity:
        raise ClaudeRuntimeError(field="runtime_integrity")
    _compiled_output_paths(target, "runtime_integrity")
    recorded = {
        "package-lock.json": integrity["lock_sha256"],
        "runtime-manifest.json": integrity["manifest_sha256"],
        "package.json": integrity["package_json_sha256"],
        **{relative: integrity[field] for relative, field in _COMPILED_OUTPUT_FIELDS.items()},
        str(integrity["native_relative"]): integrity["native_sha256"],
    }
    for relative, digest in recorded.items():
        if not isinstance(digest, str) or len(digest) != 64:
            raise ClaudeRuntimeError(field="runtime_integrity")
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise ClaudeRuntimeError(field="runtime_integrity")
        candidate = (target / relative_path).resolve()
        if not _contained(candidate, target.resolve()):
            raise ClaudeRuntimeError(field="runtime_integrity")
        path = _regular_file(candidate, "runtime_integrity")
        if _sha256(path) != digest:
            raise ClaudeRuntimeError(field="runtime_integrity")
    node_path = Path(str(integrity["node_executable"]))
    _require_non_system_runtime(node_path)
    node = _regular_file(node_path, "node_executable")
    if not node.is_absolute() or _sha256(node) != integrity["node_sha256"]:
        raise ClaudeRuntimeError(field="node_executable")
    node_modules_digest = integrity.get("node_modules_sha256")
    if not isinstance(node_modules_digest, str) or _tree_sha256(target / "node_modules") != node_modules_digest:
        raise ClaudeRuntimeError(field="installed_packages")
    for package_name, expected in ((SDK_PACKAGE, SDK_VERSION), ("zod", ZOD_VERSION)):
        package_json = target / "node_modules" / Path(package_name) / "package.json"
        if _read_json(package_json, "installed_package").get("version") != expected:
            raise ClaudeRuntimeError(field="installed_package")
    return integrity


