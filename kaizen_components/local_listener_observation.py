"""Read OS TCP listener ownership without connecting to a port."""

from __future__ import annotations

import ctypes
import ipaddress
import os
import socket
import sys
from pathlib import Path


class _Tcp4(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint32) for name in (
        "state", "address", "port", "remote_address", "remote_port", "pid",
    )]


class _Tcp6(ctypes.Structure):
    _fields_ = [
        ("address", ctypes.c_ubyte * 16), ("scope", ctypes.c_uint32),
        ("port", ctypes.c_uint32), ("remote_address", ctypes.c_ubyte * 16),
        ("remote_scope", ctypes.c_uint32), ("remote_port", ctypes.c_uint32),
        ("state", ctypes.c_uint32), ("pid", ctypes.c_uint32),
    ]


def _windows_listeners() -> list[tuple[str, int, int]]:
    api = ctypes.WinDLL("iphlpapi", use_last_error=True)
    query = api.GetExtendedTcpTable
    query.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_int,
                      ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
    query.restype = ctypes.c_uint32
    found = []
    for family, row_type in ((socket.AF_INET, _Tcp4), (socket.AF_INET6, _Tcp6)):
        size = ctypes.c_uint32()
        status = query(None, ctypes.byref(size), False, family, 3, 0)
        if status not in (0, 122):
            raise OSError(f"listener table unavailable: {status}")
        buffer = None
        for _attempt in range(3):
            if size.value > 16 * 1024 * 1024:
                raise OSError("listener table exceeds observation bound")
            buffer = ctypes.create_string_buffer(max(size.value, 4))
            status = query(buffer, ctypes.byref(size), False, family, 3, 0)
            if status != 122:
                break
        if status != 0:
            raise OSError(f"listener table unavailable: {status}")
        assert buffer is not None
        count = ctypes.c_uint32.from_buffer(buffer).value
        if 4 + count * ctypes.sizeof(row_type) > len(buffer):
            raise OSError("listener table is incomplete")
        for index in range(count):
            row = row_type.from_buffer_copy(buffer, 4 + index * ctypes.sizeof(row_type))
            packed = (int(row.address).to_bytes(4, "little")
                      if family == socket.AF_INET else bytes(row.address))
            found.append((socket.inet_ntop(family, packed), socket.ntohs(row.port & 65535), int(row.pid)))
    return found


def _linux_rows() -> list[tuple[str, int, str]]:
    found = []
    for name, family in (("tcp", socket.AF_INET), ("tcp6", socket.AF_INET6)):
        source = Path("/proc/net") / name
        try:
            lines = source.read_text().splitlines()[1:]
        except FileNotFoundError:
            if name == "tcp6":
                continue
            raise
        for line in lines:
            fields = line.split()
            if fields[3] != "0A":
                continue
            address, port = fields[1].split(":")
            raw = bytes.fromhex(address)
            packed = b"".join(raw[start:start + 4][::-1] for start in range(0, len(raw), 4))
            found.append((socket.inet_ntop(family, packed), int(port, 16), fields[9]))
    return found


def _accepts(address: str, host: str) -> bool:
    accepted = {"127.0.0.1", "::1"} if host == "localhost" else {host}
    parsed = ipaddress.ip_address(address)
    if address in accepted:
        return True
    return parsed.is_unspecified and any(ipaddress.ip_address(item).version == parsed.version for item in accepted)


def listener_pids(host: str, port: int, candidates: tuple[int, ...]) -> frozenset[int]:
    """Return matching candidate owners; do not inspect listeners until callers found a process."""

    if os.name == "nt":
        owners = frozenset(pid for address, number, pid in _windows_listeners()
                           if number == port and _accepts(address, host))
        if owners - set(candidates):
            raise OSError("configured listener also belongs to an unverified process")
        return owners
    if sys.platform != "linux":
        raise OSError("listener observation supports Windows and Linux")
    inodes = {inode for address, number, inode in _linux_rows() if number == port and _accepts(address, host)}
    if not inodes:
        return frozenset()
    found = set()
    observed = set()
    for pid in candidates:
        try:
            entries = tuple((Path("/proc") / str(pid) / "fd").iterdir())
        except FileNotFoundError:
            continue
        for entry in entries:
            try:
                target = os.readlink(entry)
            except FileNotFoundError:
                continue
            if target.startswith("socket:[") and target[8:-1] in inodes:
                found.add(pid)
                observed.add(target[8:-1])
    if inodes - observed:
        raise OSError("configured listener ownership is not fully verified")
    return frozenset(found)
