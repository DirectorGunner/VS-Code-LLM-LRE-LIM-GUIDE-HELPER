"""Bounded Claude runtime implementation functions."""

from __future__ import annotations

from ..claude_runtime_support import (
    CURRENT_FILE,
    ClaudeRuntimeError,
    INTEGRITY_FILE,
    NODE_TYPES_VERSION,
    Path,
    RUNTIME_KIND,
    SDK_PACKAGE,
    SDK_VERSION,
    TYPESCRIPT_VERSION,
    WORKER_PROTOCOL,
    ZOD_VERSION,
    _COMPILED_OUTPUT_FIELDS,
    _INTEGRITY_SCHEMA,
    _NPM_REGISTRY,
    _public_value,
    _SOURCE_INPUTS,
    os,
    secrets,
    shutil,
    subprocess,
)
from .execution_cleanup import (
    _native_relative,
    _npm_environment,
    _run,
    _validate_target,
    cleanup_abandoned_partials,
)
from .manifest_lock import (
    _compiled_output_paths,
    _lock_contract,
    _platform_id,
    _require_non_system_runtime,
    _runtime_root,
    _source_manifest,
    source_package_root,
)
from .runtime_files import (
    _read_json,
    _regular_file,
    _sha256,
    _source_identity,
    _tree_sha256,
    _write_json_atomic,
)
from .validation import (
    _quarantine_corrupt_target,
    _read_pointer,
)
def _entry_exists(path: Path) -> bool:
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False
    except OSError as error:
        raise ClaudeRuntimeError(field="runtime_target") from error


def _install_runtime_locked(
    repo_root_or_runtime_root: str | os.PathLike[str],
    *,
    node_executable: str | os.PathLike[str],
    npm_executable: str | os.PathLike[str],
    source_root: str | os.PathLike[str] | None = None,
    runner: Runner = subprocess.run,
    system: str | None = None,
    machine: str | None = None,
) -> dict[str, object]:
    """Install while the caller holds _installer_lock; validate/quarantine a corrupt active target, roll current.json back to a valid previous target when possible, then stage and promote without package updates or lock generation."""

    write_json_atomic = _public_value("_write_json_atomic", _write_json_atomic)
    runtime_root = _runtime_root(repo_root_or_runtime_root)
    _require_non_system_runtime(runtime_root)
    runtime_root.mkdir(parents=True, exist_ok=True)
    cleanup_abandoned_partials(runtime_root)
    source = (Path(source_root).resolve() if source_root is not None else source_package_root())
    _source_manifest(source)
    lock_path, lock_hash = _lock_contract(source)
    package_json = _read_json(source / "package.json", "package_json")
    if package_json.get("dependencies") != {SDK_PACKAGE: SDK_VERSION, "zod": ZOD_VERSION}:
        raise ClaudeRuntimeError(field="package_json.dependencies")
    if package_json.get("devDependencies") != {"@types/node": NODE_TYPES_VERSION,
                                                "typescript": TYPESCRIPT_VERSION}:
        raise ClaudeRuntimeError(field="package_json.dev_dependencies")
    source_identity = _source_identity(source, field="runtime_source")
    node = _regular_file(Path(node_executable).expanduser().resolve(), "node_executable")
    npm = _regular_file(Path(npm_executable).expanduser().resolve(), "npm_executable")
    _require_non_system_runtime(node)
    _require_non_system_runtime(npm)
    os_id, arch = _platform_id(system, machine)
    target_name = f"{source_identity}-{os_id}-{arch}"
    target = runtime_root / target_name
    previous: str | None = None
    pointer: dict[str, Any] | None = None
    try:
        pointer = _read_pointer(runtime_root)
    except ClaudeRuntimeError:
        pass
    active_valid = False
    prior_target: Path | None = None
    valid_previous: str | None = None
    if pointer is not None:
        prior_target = (runtime_root / pointer["active"]).resolve()
        if prior_target.parent == runtime_root.resolve():
            try:
                _validate_target(prior_target)
                active_valid = True
            except ClaudeRuntimeError:
                pass
        prior_previous = pointer.get("previous")
        if isinstance(prior_previous, str):
            rollback_target = (runtime_root / prior_previous).resolve()
            if rollback_target.parent == runtime_root.resolve():
                try:
                    _validate_target(rollback_target)
                    valid_previous = prior_previous
                except ClaudeRuntimeError:
                    pass
        if active_valid:
            previous = pointer["active"] if pointer["active"] != target_name else valid_previous
        else:
            if valid_previous is not None:
                write_json_atomic(runtime_root / CURRENT_FILE, {
                    "schema": 1,
                    "active": valid_previous,
                    "previous": None,
                })
                previous = valid_previous
            if prior_target.parent == runtime_root.resolve():
                _quarantine_corrupt_target(runtime_root, prior_target)
    pointer_previous = previous if previous != target_name else None
    if _entry_exists(target):
        try:
            integrity = _validate_target(
                target, expected_lock_hash=lock_hash, expected_source_identity=source_identity,
            )
        except ClaudeRuntimeError:
            _quarantine_corrupt_target(runtime_root, target)
        else:
            write_json_atomic(runtime_root / CURRENT_FILE, {
                "schema": 1,
                "active": target_name,
                "previous": pointer_previous,
            })
            return {"status": "ready", "warm": True, "runtime": target_name,
                    "sdk_version": integrity["sdk_version"]}
    stage = runtime_root / f".partial-{os.getpid()}-{secrets.token_hex(8)}"
    stage.mkdir()
    for name in _SOURCE_INPUTS:
        _regular_file(source / name, f"source.{name}")
        shutil.copy2(source / name, stage / name)
    if _source_identity(stage, field="runtime_source") != source_identity:
        raise ClaudeRuntimeError(field="runtime_source")
    env = _npm_environment(runtime_root)
    inherited_path = env.get("PATH", "")
    env["PATH"] = str(node.parent) if not inherited_path else os.pathsep.join((str(node.parent), inherited_path))
    npm_argv = [
        str(npm), "ci", "--include=optional", "--ignore-scripts", "--no-audit", "--no-fund",
        f"--registry={_NPM_REGISTRY}", "--replace-registry-host=never",
    ]
    _run(runner, npm_argv, cwd=stage, env=env, timeout=900, field="npm_ci")
    compiler = stage / "node_modules" / "typescript" / "bin" / "tsc"
    if _read_json(stage / "node_modules" / "typescript" / "package.json",
                  "typescript_package").get("version") != TYPESCRIPT_VERSION:
        raise ClaudeRuntimeError(field="typescript_package")
    _regular_file(compiler, "typescript_compiler")
    _run(runner, [str(node), str(compiler), "-p", str(stage / "tsconfig.json")], cwd=stage,
         env=env, timeout=120, field="worker_build")
    compiled_outputs = _compiled_output_paths(stage, "worker_build")
    native_relative = _native_relative(os_id, arch)
    native = _regular_file(stage / native_relative, "native_binary")
    native_package = native.parent / "package.json"
    if _read_json(native_package, "native_package").get("version") != SDK_VERSION:
        raise ClaudeRuntimeError(field="native_package")
    import_script = (
        "import('@anthropic-ai/claude-agent-sdk').then(m=>{"
        "if(typeof m.query!=='function'||typeof m.createSdkMcpServer!=='function'||typeof m.tool!=='function')"
        "process.exit(3)}).catch(()=>process.exit(2))"
    )
    _run(runner, [str(node), "--input-type=module", "--eval", import_script], cwd=stage,
         env=env, timeout=30, field="sdk_import")
    _run(runner, [str(npm), "prune", "--omit=dev", "--ignore-scripts", "--no-audit", "--no-fund"],
         cwd=stage, env=env, timeout=300, field="npm_prune")
    if (stage / "node_modules" / "typescript").exists() or (stage / "node_modules" / "@types" / "node").exists():
        raise ClaudeRuntimeError(field="npm_prune")
    _regular_file(stage / native_relative, "native_binary")
    _compiled_output_paths(stage, "worker_build")
    _run(runner, [str(node), "--input-type=module", "--eval", import_script], cwd=stage,
         env=env, timeout=30, field="sdk_import")
    integrity = {
        "schema": _INTEGRITY_SCHEMA,
        "runtime_kind": RUNTIME_KIND,
        "sdk_version": SDK_VERSION,
        "zod_version": ZOD_VERSION,
        "worker_protocol": WORKER_PROTOCOL,
        "lock_sha256": _sha256(stage / lock_path.name),
        "manifest_sha256": _sha256(stage / "runtime-manifest.json"),
        "package_json_sha256": _sha256(stage / "package.json"),
        **{
            field: _sha256(compiled_outputs[relative])
            for relative, field in _COMPILED_OUTPUT_FIELDS.items()
        },
        "native_relative": native_relative.as_posix(),
        "native_sha256": _sha256(native),
        "node_modules_sha256": _tree_sha256(stage / "node_modules"),
        "node_executable": str(node),
        "node_sha256": _sha256(node),
    }
    write_json_atomic(stage / INTEGRITY_FILE, integrity)
    _validate_target(
        stage, expected_lock_hash=lock_hash, expected_source_identity=source_identity,
    )
    try:
        os.replace(stage, target)
    except OSError as error:
        raise ClaudeRuntimeError(field="runtime_finalize") from error
    _validate_target(
        target, expected_lock_hash=lock_hash, expected_source_identity=source_identity,
    )
    write_json_atomic(runtime_root / CURRENT_FILE, {
        "schema": 1,
        "active": target_name,
        "previous": pointer_previous,
    })
    return {"status": "ready", "warm": False, "runtime": target_name,
            "sdk_version": SDK_VERSION}


