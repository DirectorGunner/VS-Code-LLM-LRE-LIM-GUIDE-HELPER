"""Cross-platform reentrant byte-range lock for cooperating local processes."""

from __future__ import annotations

from kaizen_components.message_display import capture, exception as display_exception

import errno
import os
from pathlib import Path
import threading
import time
from typing import Any, BinaryIO


class FileLockError(RuntimeError):
    """The lock could not be acquired or released safely."""


class FileLockTimeout(FileLockError):
    """The lock remained owned for the caller's entire bounded wait."""


class ByteRangeFileLock:
    """Lock byte zero with bounded retries across processes and local threads."""

    _registry_guard = threading.Lock()
    _registry: dict[str, tuple[Any, int]] = {}
    _local = threading.local()

    def __init__(
        self,
        path: Path,
        *,
        timeout: float = 10.0,
        poll_interval: float = 0.05,
    ) -> None:
        if timeout < 0 or poll_interval <= 0:
            raise display_exception(ValueError, 'campaign.helper.lock.timing')
        self.path = path
        self.timeout = timeout
        self.poll_interval = poll_interval
        self._handle: BinaryIO | None = None
        self._thread_key: str | None = None
        self._thread_lock: Any | None = None
        self._reentrant = False

    @staticmethod
    def _contended(exc: OSError) -> bool:
        return exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}

    @classmethod
    def _register_thread_lock(cls, key: str) -> Any:
        with cls._registry_guard:
            lock, references = cls._registry.get(key, (threading.RLock(), 0))
            cls._registry[key] = (lock, references + 1)
            return lock

    @classmethod
    def _unregister_thread_lock(cls, key: str, lock: Any) -> None:
        with cls._registry_guard:
            current, references = cls._registry[key]
            if current is not lock:
                raise display_exception(FileLockError, 'campaign.helper.lock.registry', identity=capture(key))
            if references == 1:
                del cls._registry[key]
            else:
                cls._registry[key] = (current, references - 1)

    @classmethod
    def _depths(cls) -> dict[str, int]:
        depths = getattr(cls._local, "depths", None)
        if depths is None:
            depths = {}
            cls._local.depths = depths
        return depths

    def _try_acquire(self, handle: BinaryIO) -> None:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.lockf(
                handle.fileno(),
                fcntl.LOCK_EX | fcntl.LOCK_NB,
                1,
                0,
                os.SEEK_SET,
            )

    def _release(self, handle: BinaryIO) -> None:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.lockf(handle.fileno(), fcntl.LOCK_UN, 1, 0, os.SEEK_SET)

    def __enter__(self) -> "ByteRangeFileLock":
        if self._thread_key is not None or self._thread_lock is not None:
            raise display_exception(FileLockError, 'campaign.helper.lock.reentered', path=capture(self.path))
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise display_exception(
                FileLockError,
                'campaign.helper.lock.directory',
                path=capture(self.path),
                error=capture(exc),
            ) from exc
        key = str(self.path.resolve(strict=False))
        deadline = time.monotonic() + self.timeout
        lock = self._register_thread_lock(key)
        if not lock.acquire(timeout=max(0.0, deadline - time.monotonic())):
            self._unregister_thread_lock(key, lock)
            raise display_exception(FileLockTimeout, 'campaign.helper.lock.timeout', path=capture(self.path))
        self._thread_key = key
        self._thread_lock = lock
        depths = self._depths()
        if depths.get(key, 0):
            depths[key] += 1
            self._reentrant = True
            return self
        handle = None
        try:
            handle = self.path.open("a+b")
            if os.fstat(handle.fileno()).st_size == 0:
                handle.write(b"\0")
                handle.flush()
            while True:
                try:
                    self._try_acquire(handle)
                    self._handle = handle
                    depths[key] = 1
                    return self
                except OSError as exc:
                    if not self._contended(exc):
                        raise display_exception(
                            FileLockError,
                            'campaign.helper.lock.acquire',
                            path=capture(self.path),
                            error=capture(exc),
                        ) from exc
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise display_exception(FileLockTimeout, 'campaign.helper.lock.timeout', path=capture(self.path)) from exc
                    time.sleep(min(self.poll_interval, remaining))
        except Exception as exc:
            if handle is not None:
                handle.close()
            lock.release()
            self._unregister_thread_lock(key, lock)
            self._thread_key = None
            self._thread_lock = None
            if isinstance(exc, OSError):
                raise display_exception(
                    FileLockError,
                    'campaign.helper.lock.access',
                    path=capture(self.path),
                    error=capture(exc),
                ) from exc
            raise

    def __exit__(self, exc_type, exc, traceback) -> None:
        key = self._thread_key
        lock = self._thread_lock
        self._thread_key = None
        self._thread_lock = None
        if key is None or lock is None:
            return
        depths = self._depths()
        if self._reentrant:
            depths[key] -= 1
            self._reentrant = False
            lock.release()
            self._unregister_thread_lock(key, lock)
            return
        handle = self._handle
        self._handle = None
        try:
            if handle is not None:
                self._release(handle)
        except OSError as release_error:
            raise display_exception(
                FileLockError,
                'campaign.helper.lock.release',
                path=capture(self.path),
                error=capture(release_error),
            ) from release_error
        finally:
            if handle is not None:
                handle.close()
            depths.pop(key, None)
            lock.release()
            self._unregister_thread_lock(key, lock)
