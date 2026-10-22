#!/usr/bin/env python3
"""Declare where local model assets live, as the ascending DEVMODELS<n> variables.

Kaizen finds a model by searching the declared roots in ascending numeric order. The declarations
are ordinary environment variables rather than configuration.toml settings, because a path that
must change when a disk fills belongs to the machine, not to a file that travels with the
repository.

With no directories named, the current declaration is reported and nothing is written. With
directories named, the assignment is checked against the same enumeration Kaizen itself uses, and
is only written when ``--apply`` is given.

Writes user-scope variables only, and only on ``--apply``. Machine scope and PATH are never
touched.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

TOOL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL_ROOT))

from installer_language import SetupParser, language_arguments  # noqa: E402
from kaizen_components.denial_display import render_denial  # noqa: E402
from kaizen_components.savmi.catalogue import word  # noqa: E402
from kaizen_components.denials import KaizenDenied  # noqa: E402
from kaizen_components.model_roots import (  # noqa: E402
    VARIABLE_PREFIX,
    ModelRoot,
    model_roots,
)


def _report_current() -> int:
    """Print the declaration as it stands, whether or not it is usable."""

    try:
        roots = model_roots()
    except KaizenDenied as denied:
        print(word('runtime.manage.setup.current_invalid'))
        print(f"  {denied.code}")
        shown = render_denial(denied)
        for key in denied.fields:
            print(f"  {key}: {shown[key]}")
        return 2
    print(word('runtime.manage.setup.current'))
    for root in roots:
        print(f"  {root.variable} = {root.path}")
    return 0


def _proposed(directories: list[str]) -> dict[str, str]:
    """Assign the named directories to a gapless ascending sequence starting at one."""

    return {
        f"{VARIABLE_PREFIX}{number}": str(Path(directory).expanduser())
        for number, directory in enumerate(directories, 1)
    }


def _checked(proposal: dict[str, str]) -> tuple[ModelRoot, ...]:
    """Run the proposal through Kaizen's own enumeration before anything is written.

    Checking against the real law rather than a copy of it is the point: a proposal this accepts is
    a proposal Kaizen will accept, and a second implementation of the same rules could drift from
    the first without either being obviously wrong.
    """

    return model_roots(proposal)


def _persist(proposal: dict[str, str], existing: tuple[str, ...]) -> None:
    """Write the proposal to user scope and clear any declaration it leaves behind.

    A shortened sequence must not leave a stray higher-numbered variable, because that is exactly
    the gap the enumeration refuses on.
    """

    if os.name != "nt":
        print(word('runtime.manage.setup.posix_instructions'))
        for name, value in proposal.items():
            print(f"  export {name}=\"{value}\"")
        return
    for name, value in proposal.items():
        subprocess.run(["setx", name, value], check=True, capture_output=True, text=True)
        print(word('runtime.manage.setup.set', name=name, value=value))
    for name in existing:
        if name not in proposal:
            subprocess.run(
                ["reg", "delete", "HKCU\\Environment", "/v", name, "/f"],
                check=True, capture_output=True, text=True,
            )
            print(word('runtime.manage.setup.cleared', name=name))
    print(word('runtime.manage.setup.restart'))


def _declared_names() -> tuple[str, ...]:
    """Every DEVMODELS variable currently in this process's environment."""

    return tuple(sorted(name for name in os.environ if name.startswith(VARIABLE_PREFIX)))


def _main(argv: list[str]) -> int:
    parser = SetupParser(description=word('runtime.manage.setup.roots_description', apply=word('flag.apply')))
    parser.add_argument('directory', nargs='*', metavar=word('setup.metavar.directory'),
                        help=word('runtime.manage.setup.directory_help'))
    parser.public_flag('--apply', word('flag.apply'), dest='apply', action='store_true',
                       help=word('runtime.manage.setup.apply_help'))
    arguments = parser.parse_args(argv)

    if not arguments.directory:
        return _report_current()

    proposal = _proposed(arguments.directory)
    try:
        roots = _checked(proposal)
    except KaizenDenied as denied:
        print(word('runtime.manage.setup.refused', code=denied.code))
        shown = render_denial(denied)
        for key in denied.fields:
            print(f"  {key}: {shown[key]}")
        return 2

    print(word('runtime.manage.setup.declaration'))
    for root in roots:
        print(f"  {root.variable} = {root.path}")
    if not arguments.apply:
        print(word('runtime.manage.setup.unwritten', apply=word('flag.apply')))
        return 0
    print(word('runtime.manage.setup.writing'))
    _persist(proposal, _declared_names())
    return 0


def main(argv: list[str] | None = None) -> int:
    with language_arguments(argv) as remaining:
        return _main(remaining)


if __name__ == "__main__":
    sys.exit(main())
