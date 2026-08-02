"""Deterministic, filesystem-only allocation for work and inherited test runs."""

from __future__ import annotations

import os
import re
import shutil
import stat
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Mapping


RUN_ID_FORMAT = "%Y%m%dT%H%M%S%fZ"
RUN_ID_PATTERN = re.compile(r"^\d{8}T\d{12}Z$", re.ASCII)
SUBJECT_PATTERN = re.compile(r"^[a-z]+(?:_[a-z]+){0,3}$", re.ASCII)
MAX_SUBJECT_LENGTH = 32
MAX_COLLISION_MICROSECONDS = 999_999
TEST_RUN_ID_ENV = "KAIZEN_TEST_RUN_ID"
TEST_TEMP_ROOT_ENV = "KAIZEN_TEST_TEMP_ROOT"
TEST_COMPONENT_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", re.ASCII)
TEST_OUTPUT_DIRECTORY_ENV = (
    "SQLITE_TMPDIR",
    "PYTHONPYCACHEPREFIX",
    "PIP_CACHE_DIR",
    "UV_CACHE_DIR",
    "NPM_CONFIG_CACHE",
    "NPM_CONFIG_LOGS_DIR",
    "NODE_COMPILE_CACHE",
    "XDG_CACHE_HOME",
    "CARGO_TARGET_DIR",
    "DOTNET_CLI_HOME",
    "NUGET_PACKAGES",
    "KAIZEN_TEST_FIXTURE_ROOT",
    "KAIZEN_TEST_SOCKET_ROOT",
    "KAIZEN_TEST_DATABASE_ROOT",
    "KAIZEN_TEST_JOURNAL_ROOT",
    "KAIZEN_TEST_INSTALLER_ROOT",
    "KAIZEN_TEST_BENCHMARK_ROOT",
    "KAIZEN_TEST_LOG_ROOT",
)

_WINDOWS_DEVICE_NAMES = frozenset({"con", "prn", "aux", "nul"}) | frozenset(
    f"{prefix}{number}" for prefix in ("com", "lpt") for number in range(1, 10)
)


@dataclass(frozen=True)
class WorkAllocation:
    """One newly allocated ordinary work directory."""

    run_id: str
    subject: str
    path: Path


@dataclass(frozen=True)
class TestRunContext:
    """A validated test run root and whether this process allocated it."""

    run_id: str
    root: Path
    outer: bool


def format_run_id(value: datetime) -> str:
    """Format one timezone-aware instant as the exact UTC run-id grammar."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("run-id time must be timezone-aware")
    return value.astimezone(timezone.utc).strftime(RUN_ID_FORMAT)


def parse_run_id(value: str) -> datetime:
    """Strictly parse a run ID and prove an exact Gregorian round trip."""
    if not isinstance(value, str) or RUN_ID_PATTERN.fullmatch(value) is None:
        raise ValueError("run ID must match yyyyMMddTHHmmssffffffZ exactly")
    try:
        parsed = datetime.strptime(value, RUN_ID_FORMAT).replace(tzinfo=timezone.utc)
    except ValueError as error:
        raise ValueError("run ID must contain a valid Gregorian UTC timestamp") from error
    if format_run_id(parsed) != value:
        raise ValueError("run ID did not round-trip exactly")
    return parsed


def validate_subject(subject: str) -> str:
    """Accept an exact lowercase ASCII one-to-four-word work subject; never normalize it."""
    if not isinstance(subject, str):
        raise ValueError("work subject must be a string")
    if len(subject) > MAX_SUBJECT_LENGTH:
        raise ValueError("work subject must be at most 32 characters")
    if SUBJECT_PATTERN.fullmatch(subject) is None:
        raise ValueError("work subject must be 1-4 lowercase ASCII words joined by single underscores")
    if subject in _WINDOWS_DEVICE_NAMES:
        raise ValueError("work subject must not be a Windows device name")
    return subject


def _absolute(path: str | os.PathLike[str]) -> Path:
    return Path(os.path.abspath(os.fspath(path)))


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(os.fspath(_absolute(left))) == os.path.normcase(os.fspath(_absolute(right)))


def _strict_descendant(parent: Path, child: Path) -> bool:
    try:
        return os.path.commonpath((_absolute(parent), _absolute(child))) == os.fspath(_absolute(parent)) and not _same_path(parent, child)
    except ValueError:
        return False


def _is_reparse(path: Path) -> bool:
    if not os.path.lexists(path):
        return False
    if path.is_symlink():
        return True
    return bool(getattr(path, "is_junction", lambda: False)())


def _assert_physical_directory(path: Path, label: str) -> None:
    if not path.is_dir() or _is_reparse(path):
        raise RuntimeError(f"{label} must be a physical directory: {path}")
    if not _same_path(Path(os.path.realpath(path)), path):
        raise RuntimeError(f"{label} must not traverse a link or junction: {path}")


def _reject_system_drive(path: Path) -> None:
    if os.name != "nt":
        return
    drive = path.drive.rstrip("\\/")
    if drive.startswith("\\"):
        raise RuntimeError(f"test root must use a local Windows drive, not UNC storage: {path}")
    system_drive = os.environ.get("SystemDrive", "C:").rstrip("\\/")
    if drive.casefold() == system_drive.casefold():
        raise RuntimeError(f"test root must not use the Windows system drive: {path}")


def _validated_work_root(work_root: str | os.PathLike[str]) -> Path:
    root = _absolute(work_root)
    if not root.is_absolute():
        raise RuntimeError("AI/work root must be absolute")
    _assert_physical_directory(root, "AI/work root")
    return root


def allocate_run_directory(
    work_root: str | os.PathLike[str],
    *,
    now: datetime | None = None,
) -> tuple[str, Path]:
    """Atomically allocate ``AI/work/<run-id>`` within one logical UTC second."""
    root = _validated_work_root(work_root)
    logical_start = now or datetime.now(timezone.utc)
    if logical_start.tzinfo is None or logical_start.utcoffset() is None:
        raise ValueError("allocation time must be timezone-aware")
    logical_start = logical_start.astimezone(timezone.utc)
    for offset in range(MAX_COLLISION_MICROSECONDS + 1):
        try:
            candidate_time = logical_start + timedelta(microseconds=offset)
        except OverflowError as error:
            raise FileExistsError("collision window exceeded the valid Gregorian run-ID range") from error
        run_id = format_run_id(candidate_time)
        candidate = root / run_id
        try:
            candidate.mkdir(exist_ok=False)
        except FileExistsError:
            continue
        _assert_physical_directory(candidate, "allocated run root")
        return run_id, candidate
    raise FileExistsError("no free run ID remained in the bounded one-second logical allocation window")


def allocate_work_directory(
    work_root: str | os.PathLike[str],
    subject: str,
    *,
    now: datetime | None = None,
) -> WorkAllocation:
    """Allocate ``AI/work/<run-id>/<subject>`` without slugification, reuse, or randomness."""
    exact_subject = validate_subject(subject)
    run_id, run_root = allocate_run_directory(work_root, now=now)
    destination = run_root / exact_subject
    try:
        destination.mkdir(exist_ok=False)
    except BaseException:
        run_root.rmdir()
        raise
    _assert_physical_directory(destination, "allocated work directory")
    return WorkAllocation(run_id=run_id, subject=exact_subject, path=destination)


def _validate_inherited_context(work_root: Path, run_id: str, raw_root: str) -> TestRunContext:
    parse_run_id(run_id)
    configured = Path(raw_root)
    if not configured.is_absolute():
        raise RuntimeError(f"{TEST_TEMP_ROOT_ENV} must be absolute")
    candidate = _absolute(configured)
    _reject_system_drive(candidate)
    if candidate.name != run_id:
        raise RuntimeError(f"{TEST_TEMP_ROOT_ENV} leaf must exactly equal {TEST_RUN_ID_ENV}")
    expected = work_root / run_id
    if not _same_path(candidate, expected) or not _strict_descendant(work_root, candidate):
        raise RuntimeError(f"inherited test root escaped AI/work: {candidate}")
    _assert_physical_directory(candidate, "inherited test root")
    return TestRunContext(run_id=run_id, root=candidate, outer=False)


def resolve_inherited_test_context(
    repo_root: str | os.PathLike[str],
    *,
    environment: Mapping[str, str] | None = None,
) -> TestRunContext | None:
    """Return one validated inherited context, or ``None`` only when both variables are absent."""
    source = os.environ if environment is None else environment
    run_id = source.get(TEST_RUN_ID_ENV)
    temp_root = source.get(TEST_TEMP_ROOT_ENV)
    if run_id is None and temp_root is None:
        return None
    if run_id is None or temp_root is None:
        raise RuntimeError(f"{TEST_RUN_ID_ENV} and {TEST_TEMP_ROOT_ENV} must be supplied together")
    if run_id == "" or temp_root == "":
        raise RuntimeError(f"{TEST_RUN_ID_ENV} and {TEST_TEMP_ROOT_ENV} must not be empty")
    work_root = _validated_work_root(_absolute(repo_root) / "AI" / "work")
    _reject_system_drive(work_root)
    return _validate_inherited_context(work_root, run_id, temp_root)


def resolve_test_context(
    repo_root: str | os.PathLike[str],
    *,
    environment: Mapping[str, str] | None = None,
    now: datetime | None = None,
) -> TestRunContext:
    """Validate and inherit a complete test context, or atomically allocate the outer context."""
    repo = _absolute(repo_root)
    inherited = resolve_inherited_test_context(repo, environment=environment)
    if inherited is not None:
        return inherited
    work_root = _validated_work_root(repo / "AI" / "work")
    _reject_system_drive(work_root)
    allocated_id, allocated_root = allocate_run_directory(work_root, now=now)
    return TestRunContext(run_id=allocated_id, root=allocated_root, outer=True)


def test_child_environment(
    context: TestRunContext,
    *,
    base: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Return a child-only environment overlay that confines common test writers to the run root."""
    env = dict(os.environ if base is None else base)
    root = os.fspath(context.root)
    routed = {
        TEST_RUN_ID_ENV: context.run_id,
        TEST_TEMP_ROOT_ENV: root,
        "TEMP": root,
        "TMP": root,
        "TMPDIR": root,
        "SQLITE_TMPDIR": os.fspath(context.root / "sqlite"),
        "PYTHONPYCACHEPREFIX": os.fspath(context.root / "pycache"),
        "PIP_CACHE_DIR": os.fspath(context.root / "pip-cache"),
        "UV_CACHE_DIR": os.fspath(context.root / "uv-cache"),
        "NPM_CONFIG_CACHE": os.fspath(context.root / "npm-cache"),
        "NPM_CONFIG_LOGS_DIR": os.fspath(context.root / "npm-logs"),
        "NODE_COMPILE_CACHE": os.fspath(context.root / "node-compile-cache"),
        "XDG_CACHE_HOME": os.fspath(context.root / "cache"),
        "CARGO_TARGET_DIR": os.fspath(context.root / "cargo-target"),
        "DOTNET_CLI_HOME": os.fspath(context.root / "dotnet-home"),
        "NUGET_PACKAGES": os.fspath(context.root / "nuget-packages"),
        "KAIZEN_TEST_FIXTURE_ROOT": os.fspath(context.root / "fixtures"),
        "KAIZEN_TEST_SOCKET_ROOT": os.fspath(context.root / "sockets"),
        "KAIZEN_TEST_DATABASE_ROOT": os.fspath(context.root / "databases"),
        "KAIZEN_TEST_JOURNAL_ROOT": os.fspath(context.root / "journals"),
        "KAIZEN_TEST_INSTALLER_ROOT": os.fspath(context.root / "installers"),
        "KAIZEN_TEST_BENCHMARK_ROOT": os.fspath(context.root / "benchmarks"),
        "KAIZEN_TEST_LOG_ROOT": os.fspath(context.root / "logs"),
    }
    env.update(routed)
    for name in TEST_OUTPUT_DIRECTORY_ENV:
        directory = _absolute(env[name])
        if not _strict_descendant(context.root, directory):
            raise RuntimeError(f"routed test directory escaped its run root: {name}={directory}")
        try:
            directory.mkdir(exist_ok=False)
        except FileExistsError:
            _assert_physical_directory(directory, f"routed test directory {name}")
    return env


def allocate_test_component(context: TestRunContext, category: str, prefix: str = "case-") -> Path:
    """Atomically allocate a deterministic numbered component beneath an inherited run root."""
    validate_subject(category)
    if TEST_COMPONENT_PATTERN.fullmatch(prefix) is None or prefix in {".", ".."}:
        raise ValueError("test component prefix must be a safe filename prefix")
    _assert_physical_directory(context.root, "test run root")
    category_root = context.root / category
    try:
        category_root.mkdir(exist_ok=False)
    except FileExistsError:
        _assert_physical_directory(category_root, "test component category")
    for sequence in range(1, 1_000_001):
        candidate = category_root / f"{prefix}{sequence:06d}"
        try:
            candidate.mkdir(exist_ok=False)
        except FileExistsError:
            continue
        _assert_physical_directory(candidate, "allocated test component")
        return candidate
    raise FileExistsError("test component sequence space is exhausted")


def cleanup_test_component(context: TestRunContext, component: str | os.PathLike[str]) -> None:
    """Strictly remove one owned physical component without touching the enclosing run root."""
    candidate = _absolute(component)
    if not _strict_descendant(context.root, candidate):
        raise RuntimeError(f"test component cleanup escaped its run root: {candidate}")
    if not os.path.lexists(candidate):
        raise RuntimeError(f"test component disappeared before cleanup: {candidate}")
    _assert_physical_directory(candidate, "test component cleanup target")
    shutil.rmtree(candidate, onexc=_cleanup_error_handler(candidate))
    if os.path.lexists(candidate):
        raise RuntimeError(f"test component cleanup left the directory behind: {candidate}")


def _unlink_readonly_windows(path: Path) -> None:
    import ctypes
    from ctypes import wintypes

    delete = 0x00010000
    read_attributes = 0x00000080
    share_all = 0x00000001 | 0x00000002 | 0x00000004
    open_existing = 3
    normal = 0x00000080
    open_reparse = 0x00200000
    disposition_info_ex = 21
    disposition_flags = 0x00000001 | 0x00000002 | 0x00000010
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    set_information = kernel32.SetFileInformationByHandle
    set_information.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    set_information.restype = wintypes.BOOL
    close = kernel32.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    handle = create_file(str(path), delete | read_attributes, share_all, None, open_existing, normal | open_reparse, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        flags = wintypes.DWORD(disposition_flags)
        if not set_information(handle, disposition_info_ex, ctypes.byref(flags), ctypes.sizeof(flags)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        close(handle)


def _cleanup_error_handler(root: Path):
    def recover(function: object, raw_path: str, error: BaseException) -> None:
        path = _absolute(raw_path)
        if not isinstance(error, PermissionError) or not (_same_path(root, path) or _strict_descendant(root, path)):
            raise error
        if _is_reparse(path):
            raise error
        physical = Path(os.path.realpath(path))
        if not (_same_path(root, physical) or _strict_descendant(root, physical)):
            raise error
        details = os.lstat(path)
        if stat.S_ISREG(details.st_mode) and os.name == "nt":
            _unlink_readonly_windows(path)
            return
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
        function(raw_path)  # type: ignore[operator]

    return recover


def cleanup_test_context(context: TestRunContext) -> None:
    """Remove exactly an outer-owned run root; every cleanup error is a test failure."""
    if not context.outer:
        raise RuntimeError("nested test runners must not remove the inherited run root")
    parse_run_id(context.run_id)
    if context.root.name != context.run_id:
        raise RuntimeError("test cleanup target leaf no longer matches its run ID")
    if not os.path.lexists(context.root):
        raise RuntimeError(f"outer test run root disappeared before cleanup: {context.root}")
    _assert_physical_directory(context.root, "test cleanup target")
    shutil.rmtree(context.root, onexc=_cleanup_error_handler(context.root))
    if os.path.lexists(context.root):
        raise RuntimeError(f"test cleanup left the run root behind: {context.root}")
