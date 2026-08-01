"""Bounded Claude runtime implementation functions."""

from __future__ import annotations

from ..claude_runtime_support import (
    CURRENT_FILE,
    ClaudeRuntimeError,
    NODE_TYPES_VERSION,
    Path,
    RUNTIME_RELATIVE,
    SDK_PACKAGE,
    SDK_VERSION,
    SOURCE_RELATIVE,
    TYPESCRIPT_VERSION,
    WORKER_PROTOCOL,
    ZOD_VERSION,
    _COMPILED_OUTPUT_FIELDS,
    _NATIVE_PACKAGES,
    base64,
    os,
    platform,
    stat,
    sys,
    urlsplit,
)
from .runtime_files import (
    _is_reparse,
    _read_json,
    _regular_file,
    _sha256,
)
def _runtime_root(repo_root_or_runtime_root: str | os.PathLike[str]) -> Path:
    candidate = Path(repo_root_or_runtime_root).expanduser().resolve()
    if candidate.name == "claude-agent" or (candidate / CURRENT_FILE).exists():
        return candidate
    if (candidate / "kaizen.py").is_file() or (candidate / "AI").is_dir():
        return (candidate / RUNTIME_RELATIVE).resolve()
    return candidate


def source_package_root() -> Path:
    return (Path(__file__).resolve().parent / SOURCE_RELATIVE).resolve()


def _require_non_system_runtime(root: Path) -> None:
    """On Windows, require a concrete drive distinct from the OS system drive."""
    if os.name != "nt":
        return
    system_drive = os.environ.get("SystemDrive", "").rstrip("\\/").casefold()
    drive = root.drive.rstrip("\\/").casefold()
    if not drive or (system_drive and drive == system_drive):
        raise ClaudeRuntimeError(field="runtime_root")


def _platform_id(system: str | None = None, machine: str | None = None) -> tuple[str, str]:
    raw_system = (system or sys.platform).casefold()
    if raw_system.startswith("win"):
        os_id = "win32"
    elif raw_system.startswith("linux"):
        os_id = "linux"
    elif raw_system.startswith("darwin") or raw_system.startswith("mac"):
        os_id = "darwin"
    else:
        raise ClaudeRuntimeError(field="platform")
    raw_machine = (machine or platform.machine()).casefold()
    if raw_machine in {"amd64", "x86_64", "x64"}:
        arch = "x64"
    elif raw_machine in {"aarch64", "arm64"}:
        arch = "arm64"
    else:
        raise ClaudeRuntimeError(field="architecture")
    return os_id, arch


def _source_manifest(source: Path) -> dict[str, Any]:
    manifest = _read_json(source / "runtime-manifest.json", "runtime_manifest")
    expected = {
        "schema": 1,
        "worker_protocol": WORKER_PROTOCOL,
        "sdk_package": SDK_PACKAGE,
        "sdk_version": SDK_VERSION,
        "zod_version": ZOD_VERSION,
        "worker_entry": "dist/worker.js",
        "native_binary_required": True,
        "lifecycle_scripts_allowed": False,
        "max_frame_bytes": 1_048_576,
        "max_delta_bytes": 32_768,
    }
    if any(manifest.get(key) != value for key, value in expected.items()):
        raise ClaudeRuntimeError(field="runtime_manifest")
    tools = manifest.get("tools")
    if tools != [
        "kaizen_read_file", "kaizen_list_files", "kaizen_search_text",
        "kaizen_run_process", "kaizen_propose_changes",
    ]:
        raise ClaudeRuntimeError(field="runtime_manifest.tools")
    if manifest.get("runtime_modules") != list(_COMPILED_OUTPUT_FIELDS):
        raise ClaudeRuntimeError(field="runtime_manifest.runtime_modules")
    return manifest


def _compiled_output_paths(root: Path, field: str) -> dict[str, Path]:
    """Return the exact flat compiled module set, rejecting missing, extra, nested, empty, or reparse artifacts."""
    dist = root / "dist"
    try:
        info = dist.lstat()
        entries = list(dist.iterdir())
    except OSError as error:
        raise ClaudeRuntimeError(field=field) from error
    if _is_reparse(dist, field=field, info=info) or not stat.S_ISDIR(info.st_mode):
        raise ClaudeRuntimeError(field=field)
    actual = {f"dist/{entry.name}" for entry in entries}
    if actual != set(_COMPILED_OUTPUT_FIELDS):
        raise ClaudeRuntimeError(field=field)
    return {
        relative: _regular_file(root / relative, field)
        for relative in _COMPILED_OUTPUT_FIELDS
    }


def _validate_lock_package(package_path: object, entry: object) -> dict[str, Any]:
    if not isinstance(package_path, str) or not isinstance(entry, dict):
        raise ClaudeRuntimeError(field="package_lock.packages")
    parts = package_path.split("/")
    if (
        not parts
        or parts[0] != "node_modules"
        or any(part in {"", ".", ".."} for part in parts)
        or "\\" in package_path
        or entry.get("link") is True
        or not isinstance(entry.get("version"), str)
    ):
        raise ClaudeRuntimeError(field="package_lock.source")
    resolved = entry.get("resolved")
    if not isinstance(resolved, str):
        raise ClaudeRuntimeError(field="package_lock.source")
    parsed = urlsplit(resolved)
    if (
        parsed.scheme != "https"
        or parsed.netloc != "registry.npmjs.org"
        or not parsed.path.startswith("/")
        or not parsed.path.endswith(".tgz")
        or parsed.query
        or parsed.fragment
    ):
        raise ClaudeRuntimeError(field="package_lock.source")
    integrity = entry.get("integrity")
    if not isinstance(integrity, str) or not integrity.startswith("sha512-") or len(integrity.split()) != 1:
        raise ClaudeRuntimeError(field="package_lock.integrity")
    try:
        digest = base64.b64decode(integrity.removeprefix("sha512-"), validate=True)
    except ValueError as error:
        raise ClaudeRuntimeError(field="package_lock.integrity") from error
    if len(digest) != 64:
        raise ClaudeRuntimeError(field="package_lock.integrity")
    return entry


def _lock_contract(source: Path) -> tuple[Path, str]:
    lock_path = source / "package-lock.json"
    lock = _read_json(lock_path, "package_lock")
    if lock.get("lockfileVersion") != 3:
        raise ClaudeRuntimeError(field="package_lock.version")
    if (
        lock.get("name") != "@agent-kaizen/claude-agent-worker"
        or lock.get("version") != "0.1.0"
        or lock.get("requires") is not True
    ):
        raise ClaudeRuntimeError(field="package_lock.root")
    packages = lock.get("packages")
    if not isinstance(packages, dict) or not isinstance(packages.get(""), dict):
        raise ClaudeRuntimeError(field="package_lock.packages")
    root = packages[""]
    if root.get("name") != "@agent-kaizen/claude-agent-worker" or root.get("version") != "0.1.0":
        raise ClaudeRuntimeError(field="package_lock.root")
    dependencies = root.get("dependencies")
    if dependencies != {SDK_PACKAGE: SDK_VERSION, "zod": ZOD_VERSION}:
        raise ClaudeRuntimeError(field="package_lock.dependencies")
    if root.get("devDependencies") != {"@types/node": NODE_TYPES_VERSION, "typescript": TYPESCRIPT_VERSION}:
        raise ClaudeRuntimeError(field="package_lock.dev_dependencies")
    for package_path, entry in packages.items():
        if package_path:
            _validate_lock_package(package_path, entry)
    for package_path, version in (
        ("node_modules/@anthropic-ai/claude-agent-sdk", SDK_VERSION),
        ("node_modules/zod", ZOD_VERSION),
        ("node_modules/typescript", TYPESCRIPT_VERSION),
        ("node_modules/@types/node", NODE_TYPES_VERSION),
    ):
        entry = packages.get(package_path)
        if not isinstance(entry, dict) or entry.get("version") != version:
            raise ClaudeRuntimeError(field="package_lock.packages")
    for package in _NATIVE_PACKAGES:
        entry = packages.get(f"node_modules/{package}")
        if not isinstance(entry, dict) or entry.get("version") != SDK_VERSION or entry.get("optional") is not True:
            raise ClaudeRuntimeError(field="package_lock.native_packages")
    return lock_path, _sha256(lock_path)


