"""Digest the engine packages a completion record is bound to.

A completion record names the exact bytes that produced it, so a campaign records the digest of each engine
package it authenticates: the parser and the verifier. A package digest is a
deterministic fold over every authored module in it, taking each module's package-relative name and
its content hash in sorted order. One changed byte anywhere in a package changes that package's
digest, and a campaign bound to the previous digest is refused rather than silently accepted.
"""

from __future__ import annotations

import hashlib
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent

# Campaign key -> the package whose bytes that key authenticates. The keys are the ones a campaign
# configuration already records, so an existing configuration keeps its shape.
TOOL_PACKAGES = {
    "parser": "markdown",
    "verifier": "verification",
}

_DIGEST_CACHE: dict[tuple[str, str], str] = {}


class ToolIdentityError(RuntimeError):
    """An engine package that cannot be digested, so no completion record may claim it."""


def package_digest(package: str, *, fresh: bool = False) -> str:
    """Digest authored package modules; fresh reads bypass the cache without replacing it."""

    from .classification.catalog import identity_catalog

    catalog = identity_catalog(fresh=fresh)
    cache_key = (package, catalog.digest)
    cached = None if fresh else _DIGEST_CACHE.get(cache_key)
    if cached is not None:
        return cached
    directory = PACKAGE_ROOT / package
    if not directory.is_dir():
        raise ToolIdentityError(f"engine package is missing: {package}")
    modules = sorted(
        path
        for path in directory.rglob("*.py")
        if "__pycache__" not in path.parts and path.is_file()
    )
    if not modules:
        raise ToolIdentityError(f"engine package holds no module: {package}")
    accumulator = hashlib.sha256()
    for path in modules:
        relative = path.relative_to(PACKAGE_ROOT).as_posix()
        accumulator.update(relative.encode("utf-8"))
        accumulator.update(b"\x00")
        accumulator.update(hashlib.sha256(path.read_bytes()).hexdigest().encode("ascii"))
        accumulator.update(b"\x00")
    for path in sorted((PACKAGE_ROOT / "classification").glob("*.py")):
        accumulator.update(path.relative_to(PACKAGE_ROOT).as_posix().encode("utf-8") + b"\x00")
        accumulator.update(hashlib.sha256(path.read_bytes()).digest())
    accumulator.update(catalog.digest.encode("ascii"))
    digest = accumulator.hexdigest()
    if not fresh:
        _DIGEST_CACHE[cache_key] = digest
    return digest


def engine_tool_hashes(*, fresh: bool = False) -> dict[str, str]:
    """Return the digest of every engine package a campaign authenticates, keyed as it records them."""

    return {key: package_digest(package, fresh=fresh) for key, package in TOOL_PACKAGES.items()}
