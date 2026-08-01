"""Bounded Claude runtime implementation functions."""

from __future__ import annotations

from ..child_environment import is_secret_env_key
from ..claude_runtime_support import (
    ClaudeRuntimeError,
    MAX_JSON_BYTES,
    _BLOCKED_NPM_ENV_EXACT,
    _BLOCKED_RUNTIME_ENV_EXACT,
    _INSTALLER_LOCK_TIMEOUT_SECONDS,
    _INSTALLER_THREAD_LOCKS,
    _INSTALLER_THREAD_LOCKS_GUARD,
    _SOURCE_IDENTITY_DOMAIN,
    _SOURCE_INPUTS,
    contextmanager,
    errno,
    hashlib,
    json,
    os,
    stat,
    threading,
    time,
)
def _blocked_runtime_env_key(key: str) -> bool:
    """Defer to the one shared classifier; the local exact set stays as this lane's policy record."""
    return is_secret_env_key(key) or key.upper() in _BLOCKED_RUNTIME_ENV_EXACT


def _blocked_npm_env_key(key: str) -> bool:
    upper = key.upper()
    return (
        _blocked_runtime_env_key(key)
        or upper in _BLOCKED_NPM_ENV_EXACT
        or upper.startswith("NPM_CONFIG_")
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source_identity(source: Path, *, field: str) -> str:
    """Content-address every allowlisted input that can change the built worker."""
    digest = hashlib.sha256(_SOURCE_IDENTITY_DOMAIN)
    for name in _SOURCE_INPUTS:
        path = _regular_file(source / name, field)
        digest.update(name.encode("utf-8") + b"\0" + bytes.fromhex(_sha256(path)))
    return digest.hexdigest()


def _tree_sha256(root: Path) -> str:
    """Hash names, types, link-target text, and bytes; reject escaping symlink targets and every unsupported entry type."""

    if not root.is_dir() or _is_reparse(root, field="installed_packages"):
        raise ClaudeRuntimeError(field="installed_packages")
    resolved_root = root.resolve()
    digest = hashlib.sha256()
    try:
        entries = sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix())
    except OSError as error:
        raise ClaudeRuntimeError(field="installed_packages") from error
    for entry in entries:
        relative = entry.relative_to(root).as_posix().encode("utf-8")
        try:
            info = entry.lstat()
        except OSError as error:
            raise ClaudeRuntimeError(field="installed_packages") from error
        if entry.is_symlink():
            resolved = entry.resolve()
            if not _contained(resolved, resolved_root):
                raise ClaudeRuntimeError(field="installed_packages")
            digest.update(b"L\0" + relative + b"\0" + os.readlink(entry).encode("utf-8") + b"\0")
        elif stat.S_ISDIR(info.st_mode):
            digest.update(b"D\0" + relative + b"\0")
        elif stat.S_ISREG(info.st_mode):
            digest.update(b"F\0" + relative + b"\0" + str(info.st_size).encode("ascii") + b"\0")
            digest.update(_sha256(entry).encode("ascii") + b"\0")
        else:
            raise ClaudeRuntimeError(field="installed_packages")
    return digest.hexdigest()


def _is_reparse(path: Path, *, field: str = "runtime_integrity", info: os.stat_result | None = None) -> bool:
    try:
        info = info or path.lstat()
    except OSError as error:
        raise ClaudeRuntimeError(field=field) from error
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _regular_file(path: Path, field: str, *, nonempty: bool = True) -> Path:
    try:
        info = path.lstat()
    except OSError as error:
        raise ClaudeRuntimeError(field=field) from error
    if _is_reparse(path, field=field, info=info) or not stat.S_ISREG(info.st_mode) or (nonempty and info.st_size < 1):
        raise ClaudeRuntimeError(field=field)
    return path


def _read_json(path: Path, field: str) -> dict[str, Any]:
    _regular_file(path, field)
    try:
        raw = path.read_bytes()
        if len(raw) > MAX_JSON_BYTES:
            raise ClaudeRuntimeError(field=field)
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ClaudeRuntimeError(field=field) from error
    if not isinstance(value, dict):
        raise ClaudeRuntimeError(field=field)
    return value


def _write_json_atomic(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    payload = json.dumps(dict(value), ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n"
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        try:
            descriptor = os.open(path.parent, os.O_RDONLY)
        except OSError:
            pass
        else:
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _contained(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _installer_thread_lock(root: Path) -> threading.Lock:
    key = str(root.resolve())
    if os.name == "nt":
        key = key.casefold()
    with _INSTALLER_THREAD_LOCKS_GUARD:
        return _INSTALLER_THREAD_LOCKS.setdefault(key, threading.Lock())


def _try_file_lock(handle: Any) -> None:
    handle.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _release_file_lock(handle: Any) -> None:
    handle.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def _installer_lock(root: Path, *, timeout: float = _INSTALLER_LOCK_TIMEOUT_SECONDS):
    """Hold per-root thread and process locks or raise a runtime_lock denial on timeout."""
    deadline = time.monotonic() + timeout
    thread_lock = _installer_thread_lock(root)
    if not thread_lock.acquire(timeout=max(0.0, timeout)):
        raise ClaudeRuntimeError(field="runtime_lock")
    handle = None
    descriptor: int | None = None
    locked = False
    try:
        lock_path = root / ".install.lock"
        flags = os.O_RDWR | os.O_CREAT
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            descriptor = os.open(lock_path, flags, 0o600)
            handle = os.fdopen(descriptor, "r+b", buffering=0)
            descriptor = None
            path_info = lock_path.lstat()
            if (
                _is_reparse(lock_path, field="runtime_lock", info=path_info)
                or not stat.S_ISREG(path_info.st_mode)
                or not os.path.samestat(os.fstat(handle.fileno()), path_info)
            ):
                raise ClaudeRuntimeError(field="runtime_lock")
            if path_info.st_size < 1:
                handle.write(b"\0")
                handle.flush()
                os.fsync(handle.fileno())
        except (OSError, ValueError) as error:
            raise ClaudeRuntimeError(field="runtime_lock") from error
        while True:
            try:
                _try_file_lock(handle)
                locked = True
                break
            except OSError as error:
                if error.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                    raise ClaudeRuntimeError(field="runtime_lock") from error
                if time.monotonic() >= deadline:
                    raise ClaudeRuntimeError(field="runtime_lock") from error
                time.sleep(0.05)
        yield
    finally:
        if handle is not None:
            if locked:
                try:
                    _release_file_lock(handle)
                except OSError:
                    pass
            handle.close()
        elif descriptor is not None:
            os.close(descriptor)
        thread_lock.release()


