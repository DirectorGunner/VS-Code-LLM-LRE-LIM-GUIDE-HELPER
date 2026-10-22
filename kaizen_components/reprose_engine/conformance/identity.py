"""Identity: the digest of the running conformance implementation, which every artifact carries.

An artifact another implementation made is stale, never trusted, so the digest covers everything that decides what
an artifact holds: the package's Python modules, the skill profile data (``*.toml``), the model instructions
(``model_instructions/*.md``), the content template catalog, which holds the authoring classification behind the
code-in-prose findings and every conformance rule that holds for some languages, documents or profiles only
(``templates``), the Python version (``ast`` and ``tomllib`` parse by its rules) and the versions of the libraries:
markdown-it-py, regex, which runs the catalog's patterns, and PyYAML and Pygments where installed, since without them
those languages stay unparsed. A process loads its code, profile, instructions and catalog once, so it computes the
digest once.
"""

import functools
import platform
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .contracts import canonical, require, sha

ROOT = Path(__file__).parent
LIBRARIES = ("markdown-it-py", "regex", "PyYAML", "Pygments")


def _version(name):
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def _files():
    """Every covered file's SHA-256 by its path inside the package."""

    found = [*ROOT.rglob("*.py"), *ROOT.rglob("*.toml"), *ROOT.glob("model_instructions/*.md")]
    return {path.relative_to(ROOT).as_posix(): sha(path.read_bytes())
            for path in sorted(found) if "__pycache__" not in path.relative_to(ROOT).parts}


_PROCESS_FILES = _files()


def assert_current():
    """Stop mixed-code execution; a fresh worker continues the same campaign with current files."""

    require(_files() == _PROCESS_FILES, "engine_changed", "Continue this campaign with a fresh engine worker")


@functools.lru_cache(maxsize=1)
def current():
    """The implementation digest of this process."""

    from . import templates

    return sha(canonical({"files": _PROCESS_FILES, "python": platform.python_version(),
                          "libraries": {name: _version(name) for name in LIBRARIES},
                          "catalog": templates.catalog().digest}))
