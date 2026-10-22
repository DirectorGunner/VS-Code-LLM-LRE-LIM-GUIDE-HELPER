"""Provision the reusable outside-file sentinel and this checkout's directory link."""
import json
import os
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from installer_language import SetupParser, language_arguments  # noqa: E402
from kaizen_components.savmi.catalogue import word  # noqa: E402

CONTENT = b"# File symlink escape sentinel\n\nThis shared test file is outside repository boundaries.\n"
TEXT = {
    "missing_directory": "Missing fixture directory: {path}",
    "directory_type": "Fixture directory must be an ordinary directory: {path}",
    "devroot": "Set DEVROOT to the existing absolute development-root directory.",
    "topology": "The checkout must be beneath DEVROOT and separate from DEVROOT/test.",
    "missing_sentinel": "Missing shared sentinel: {path}",
    "sentinel_type": "Shared sentinel must be an ordinary file: {path}",
    "sentinel_content": "Existing sentinel has different content; preserved without overwrite: {path}",
    "link_target": "Expected a directory link to {outside}; existing object preserved: {link}",
}


def directory_chain(base, target, create):
    """Refuse linked parent directories before writing any fixture object."""
    current = base
    for part in (None, *target.relative_to(base).parts):
        if part is not None:
            current /= part
        try:
            details = current.lstat()
        except FileNotFoundError:
            if not create:
                raise RuntimeError(TEXT["missing_directory"].format(path=current)) from None
            current.mkdir()
            details = current.lstat()
        if (not stat.S_ISDIR(details.st_mode)
                or getattr(details, "st_file_attributes", 0) & 0x400):
            raise RuntimeError(TEXT["directory_type"].format(path=current))


def provision(check=False):
    declared = os.environ.get("DEVROOT")
    if not declared or not Path(declared).is_absolute():
        raise RuntimeError(TEXT["devroot"])
    devroot = Path(declared).resolve(strict=True)
    outside = devroot / "test/file_symlink_escape/test_outside_repo.md"
    link = ROOT / "tests/fixtures/file_symlink_escape/OUTSIDE"
    if not ROOT.is_relative_to(devroot) or outside.is_relative_to(ROOT):
        raise RuntimeError(TEXT["topology"])
    directory_chain(devroot, outside.parent, not check)
    directory_chain(ROOT, link.parent, not check)
    created = []
    if not os.path.lexists(outside) and not check:
        with outside.open("xb") as stream:
            stream.write(CONTENT)
        created.append(str(outside))
    if not os.path.lexists(outside):
        raise RuntimeError(TEXT["missing_sentinel"].format(path=outside))
    details = outside.lstat()
    if (not stat.S_ISREG(details.st_mode)
            or getattr(details, "st_file_attributes", 0) & 0x400):
        raise RuntimeError(TEXT["sentinel_type"].format(path=outside))
    if outside.read_bytes() != CONTENT:
        raise RuntimeError(TEXT["sentinel_content"].format(path=outside))
    if not os.path.lexists(link) and not check:
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(outside.parent), str(link))
        else:
            link.symlink_to(outside.parent, target_is_directory=True)
        created.append(str(link))
    linked = link.is_junction() if os.name == "nt" else link.is_symlink()
    if not linked or link.resolve(strict=True) != outside.parent:
        raise RuntimeError(TEXT["link_target"].format(outside=outside.parent, link=link))
    return {"status": "OK", "outside": str(outside), "link": str(link),
            "link_kind": "junction" if os.name == "nt" else "directory_symlink",
            "created": created, "check_only": check}


def _main(argv):
    parser = SetupParser(description=word('runtime.manage.setup.fixture_description'))
    parser.public_flag('--check', word('setup.flag.check'), dest='check', action='store_true',
                       help=word('runtime.manage.setup.check_help'))
    args = parser.parse_args(argv)
    try:
        result = provision(args.check)
    except (OSError, RuntimeError) as error:
        print(json.dumps({"status": "ERROR", "error": str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


def main(argv=None):
    with language_arguments(argv) as remaining:
        return _main(remaining)


if __name__ == "__main__":
    raise SystemExit(main())
