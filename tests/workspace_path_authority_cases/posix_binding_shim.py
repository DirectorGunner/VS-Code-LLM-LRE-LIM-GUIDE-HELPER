"""Filesystem-free POSIX dir-fd surface used by Windows-hosted contract tests."""

from __future__ import annotations

import os
import stat


class PosixDirFdOs:
    """A stand-in for ``os`` that presents the POSIX dir-fd surface the root binding requires.

    Only the calls ``_bind_posix_root`` makes are modelled; every other attribute defers to the real
    module. Binding this over the ``os`` name inside ``workspace_path_io.binding_reads`` runs the
    shipped POSIX branch on a Windows host, so a POSIX-only contract failure is observable here
    rather than only under WSL. It never touches the filesystem.
    """

    name = "posix"
    sep = "/"
    O_RDONLY = 0
    O_DIRECTORY = 0x10000
    O_NOFOLLOW = 0x20000
    O_CLOEXEC = 0x80000

    def __init__(self, redirected: str | None = None) -> None:
        self.redirected = redirected
        self.opened: list[tuple[str, int | None]] = []
        self.live: set[int] = set()
        self._next = 500
        self.supports_dir_fd = frozenset(
            {self.open, self.stat, self.unlink, self.link, self.rename, self.mkdir}
        )
        self.supports_follow_symlinks = frozenset({self.stat, self.link})

    def __getattr__(self, attribute: str):
        return getattr(os, attribute)

    def open(self, path, flags, *, dir_fd=None):
        del flags
        self.opened.append((str(path), dir_fd))
        if self.redirected is not None and str(path) == self.redirected:
            # What ``O_DIRECTORY|O_NOFOLLOW`` yields on a symlinked component.
            raise NotADirectoryError(20, "Not a directory", str(path))
        self._next += 1
        self.live.add(self._next)
        return self._next

    def close(self, descriptor: int) -> None:
        self.live.discard(descriptor)

    def fstat(self, descriptor: int) -> os.stat_result:
        # ``st_file_attributes`` is supplied explicitly: on Windows it is ``None`` on a
        # ``stat_result`` built from a bare sequence, and ``_directory`` reads it.
        return os.stat_result(
            (stat.S_IFDIR | 0o755, descriptor, 1, 1, 0, 0, 0, 0, 0, 0), {"st_file_attributes": 0},
        )

    def stat(self, *args, **kwargs):
        raise AssertionError("stat is not part of the root binding")

    def unlink(self, *args, **kwargs):
        raise AssertionError("unlink is not part of the root binding")

    def link(self, *args, **kwargs):
        raise AssertionError("link is not part of the root binding")

    def rename(self, *args, **kwargs):
        raise AssertionError("rename is not part of the root binding")

    def mkdir(self, *args, **kwargs):
        raise AssertionError("mkdir is not part of the root binding")
