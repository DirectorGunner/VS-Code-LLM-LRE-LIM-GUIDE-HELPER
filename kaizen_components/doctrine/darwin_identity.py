"""Read macOS host and installation-volume UUIDs without creating local identity state."""

import ctypes
import ctypes.util
from pathlib import Path
import uuid

# ABI and masks: apple-oss-distributions/xnu, bsd/sys/attr.h and bsd/man/man2/getattrlist.2.
ATTR_VOL_INFO = 0x80000000
ATTR_VOL_UUID = 0x00040000


class AttributeList(ctypes.Structure):
    _fields_ = [("bitmapcount", ctypes.c_uint16), ("reserved", ctypes.c_uint16),
                ("commonattr", ctypes.c_uint32), ("volattr", ctypes.c_uint32),
                ("dirattr", ctypes.c_uint32), ("fileattr", ctypes.c_uint32), ("forkattr", ctypes.c_uint32)]


class VolumeIdentity(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("value", ctypes.c_ubyte * 16)]


def _library():
    name = ctypes.util.find_library("c")
    if not name:
        raise OSError("macOS system library unavailable")
    return ctypes.CDLL(name, use_errno=True)


def _uuid(raw):
    value = uuid.UUID(bytes=bytes(raw))
    if value.int == 0:
        raise OSError("macOS identity source returned an empty UUID")
    return str(value)


def host_uuid():
    function = _library().gethostuuid
    function.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    function.restype = ctypes.c_int
    value = (ctypes.c_ubyte * 16)()
    timeout = (ctypes.c_int64 * 2)(5, 0)
    if function(value, timeout) != 0:
        raise OSError(ctypes.get_errno(), "macOS host identity unavailable")
    return _uuid(value)


def volume_uuid(path):
    function = _library().getattrlist
    function.argtypes = [ctypes.c_char_p, ctypes.POINTER(AttributeList), ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong]
    function.restype = ctypes.c_int
    attributes = AttributeList(bitmapcount=5, volattr=ATTR_VOL_INFO | ATTR_VOL_UUID)
    result = VolumeIdentity()
    if function(path.encode("utf-8"), ctypes.byref(attributes), ctypes.byref(result), ctypes.sizeof(result), 0) != 0:
        raise OSError(ctypes.get_errno(), "macOS installation volume identity unavailable")
    if result.length != ctypes.sizeof(result):
        raise OSError("macOS installation volume returned incomplete identity data")
    return _uuid(result.value)


def installation_identity():
    """Use the writable system data volume; unified installations use the root volume."""
    data_volume = Path("/System/Volumes/Data")
    try:
        data_volume.stat()
    except FileNotFoundError:
        path = "/"
    else:
        path = data_volume.as_posix()
    # Apple's APFS model pairs each system with a data volume. Repairs retaining that
    # volume retain this identity; a cloned host and volume cannot be distinguished.
    return "darwin-installation-v1:" + host_uuid() + ":" + volume_uuid(path)
