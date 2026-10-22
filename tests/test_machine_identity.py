"""Installation identity boundaries, native buffer validation and digest-only exposure."""

import ctypes
import hashlib
import unittest
import uuid
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import darwin_identity as darwin, machine_identity as identity


class NativeFunction:
    def __init__(self, operation):
        self.operation = operation

    def __call__(self, *args):
        return self.operation(*args)


class MachineIdentityChecks(unittest.TestCase):
    def test_existing_windows_and_linux_digest_contract_is_unchanged(self):
        for platform in ("win32", "linux", "linux2"):
            with self.subTest(platform=platform):
                self.assertEqual(identity.machine_id_hash(platform_key=platform, reader=lambda: "  fixture-id\n"),
                                 hashlib.sha256(b"fixture-id").hexdigest())

    def test_installations_on_same_mac_have_distinct_digests(self):
        with patch.object(darwin.Path, "stat"), patch.object(darwin, "host_uuid", return_value="host-fixture"), \
                patch.object(darwin, "volume_uuid", side_effect=["volume-one", "volume-two", "volume-one"]) as volume:
            values = [identity.machine_id_hash(platform_key="darwin") for _ in range(3)]
        self.assertNotEqual(values[0], values[1])
        self.assertEqual(values[0], values[2])
        self.assertEqual({call.args[0] for call in volume.call_args_list}, {"/System/Volumes/Data"})
        self.assertTrue(all(len(value) == 64 and "host-fixture" not in value for value in values))

    def test_unified_system_uses_root_and_unreadable_data_volume_never_falls_back(self):
        with patch.object(darwin.Path, "stat", side_effect=FileNotFoundError), \
                patch.object(darwin, "host_uuid", return_value="host"), patch.object(darwin, "volume_uuid", return_value="volume") as volume:
            darwin.installation_identity()
            volume.assert_called_once_with("/")
        with patch.object(darwin.Path, "stat", side_effect=PermissionError("fixture")), \
                patch.object(darwin, "host_uuid") as host, self.assertRaises(KaizenDenied) as denied:
            identity.machine_id_hash(platform_key="darwin")
        self.assertEqual(denied.exception.code, "DENIED_MACHINE_ID_UNAVAILABLE")
        host.assert_not_called()

    def test_volume_native_contract_returns_only_a_valid_complete_uuid(self):
        expected = uuid.UUID("12345678-1234-5678-9123-123456789abc")

        def native(path, attributes, result, size, options):
            self.assertEqual(path, b"/System/Volumes/Data")
            selected = ctypes.cast(attributes, ctypes.POINTER(darwin.AttributeList)).contents
            self.assertEqual((selected.bitmapcount, selected.reserved, selected.commonattr, selected.volattr),
                             (5, 0, 0, 0x80040000))
            self.assertEqual((size, options), (20, 0))
            output = ctypes.cast(result, ctypes.POINTER(darwin.VolumeIdentity)).contents
            output.length = size
            output.value[:] = expected.bytes
            return 0

        class Library:
            getattrlist = NativeFunction(native)

        with patch.object(darwin, "_library", return_value=Library()):
            self.assertEqual(darwin.volume_uuid("/System/Volumes/Data"), str(expected))
        for length, raw in ((4, expected.bytes), (20, bytes(16))):
            def invalid(path, attributes, result, size, options):
                output = ctypes.cast(result, ctypes.POINTER(darwin.VolumeIdentity)).contents
                output.length = length
                output.value[:] = raw
                return 0
            class InvalidLibrary:
                getattrlist = NativeFunction(invalid)
            with self.subTest(length=length), patch.object(darwin, "_library", return_value=InvalidLibrary()), self.assertRaises(OSError):
                darwin.volume_uuid("/System/Volumes/Data")

    def test_empty_failed_and_unsupported_sources_are_typed_denials(self):
        for reader in (lambda: "", lambda: (_ for _ in ()).throw(OSError("unavailable"))):
            with self.assertRaises(KaizenDenied) as denied:
                identity.machine_id_hash(platform_key="linux", reader=reader)
            self.assertEqual(denied.exception.code, "DENIED_MACHINE_ID_UNAVAILABLE")
        with self.assertRaises(KaizenDenied) as denied:
            identity.machine_id_hash(platform_key="unsupported")
        self.assertEqual(denied.exception.code, "DENIED_MACHINE_ID_UNSUPPORTED_PLATFORM")


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.doctrine.machine_identity", "kaizen_components.doctrine.darwin_identity"]}
