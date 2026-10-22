"""The language pack check, run only when the packs or what they are checked against change.

Every check of the English pack and of the active pack runs with a fail that records, so all problems are found
together. A problem never refuses a command: it names keys. An English text a problem names falls to its last
resort, and a translation a problem names is dropped so its English text serves. The result is kept in
runtime/language_check.json against a SHA-256 of the language, both packs' texts, the command declarations the packs
are checked against, and the source files of the format key modules and the engine checks, so a command whose packs
and declarations are unchanged reads the result instead of checking again. A cache that cannot be read or written is
ignored, so it never stops a command.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kaizen_components.language_pack_data import ROOT
from kaizen_components.workspace_allocation import TEST_TEMP_ROOT_ENV

# The CLI owns the runtime folder. A test child keeps its cache in its run root, where the test environment confines
# every common writer, and a test may point this elsewhere.
_TEST_ROOT = os.environ.get(TEST_TEMP_ROOT_ENV)
CACHE_PATH = (Path(_TEST_ROOT) if _TEST_ROOT else ROOT / "runtime") / "language_check.json"
_CATALOGUE = Path(__file__).resolve().parent
# Each round drops the translations the previous round named; a pack converges long before this bound.
_ROUNDS = 10


@dataclass(frozen=True)
class Declarations:
    """What the packs are checked against: the command grammar, the token domains, the other engines' checks, and a
    text that changes whenever any of them does.

    Each engine check is named by its module and function, imported only when a check runs, so a command whose packs
    are unchanged never loads the daemon or the Reprose engine. The cache key covers those modules by their source
    files instead."""

    families: tuple[str, ...]
    areas: Mapping[str, tuple[str, ...]]
    verbs: Mapping[tuple[str, str], tuple[str, ...]]
    leaves: Mapping
    finite_domains: Mapping[str, tuple[str, ...]]
    field_domains: Mapping[str, tuple[str, ...]]
    checks: tuple[tuple[str, str], ...]
    fingerprint: str


@dataclass(frozen=True)
class CheckResult:
    problems: tuple[dict[str, Any], ...]
    dropped: frozenset[str]
    last_resort: frozenset[str]


def checked(name: str, english: Mapping[str, str], translations: Mapping[str, str],
            declarations: Declarations) -> CheckResult:
    """The check result for one language: read from the cache when nothing it depends on changed, else computed and
    kept."""

    digest = _digest(name, english, translations, declarations)
    cached = _read(name, digest)
    if cached is not None:
        return cached
    result = _check(name, english, translations, declarations)
    _write(name, digest, result)
    return result


def _source_files(declarations: Declarations) -> tuple[tuple[str, int, int], ...]:
    """The path, size and modification time of each format key module, which declare the keys a template fills, and of
    each engine check's module, which declares that engine's token domains."""

    paths = sorted(_CATALOGUE.glob("*formats*.py"))
    paths += [ROOT.joinpath(*module.split(".")).with_suffix(".py") for module, _function in declarations.checks]
    rows = []
    for path in paths:
        try:
            facts = path.stat()
        except OSError:
            continue
        rows.append((path.relative_to(ROOT).as_posix(), facts.st_size, facts.st_mtime_ns))
    return tuple(rows)


def _digest(name: str, english: Mapping[str, str], translations: Mapping[str, str],
            declarations: Declarations) -> str:
    hasher = hashlib.sha256()
    for part in (name, sorted(english.items()), sorted(translations.items()), declarations.fingerprint,
                 _source_files(declarations)):
        hasher.update(repr(part).encode("utf-8"))
        hasher.update(b"\0")
    return hasher.hexdigest()


def _keys(problem: Mapping[str, Any]) -> set[str]:
    return {problem[field] for field in ("key", "other_key") if isinstance(problem.get(field), str)}


def _run(pack: Mapping[str, str], reference: Mapping[str, str], declarations: Declarations) -> list[dict[str, Any]]:
    """Every problem of one pack against one reference: the command grammar's check, then each engine's own."""

    from .validation import validate_merged

    found: list[dict[str, Any]] = []

    def record(reason: str, **fields: Any) -> None:
        found.append({"reason": reason, **fields})

    validate_merged(pack, reference, families=declarations.families, areas=declarations.areas,
                    verbs=declarations.verbs, leaves=declarations.leaves,
                    finite_domains=declarations.finite_domains, field_domains=declarations.field_domains,
                    fail=record)
    for module, function in declarations.checks:
        getattr(importlib.import_module(module), function)(pack, fail=record)
    return found


def _named(problems: Iterable[Mapping[str, Any]]) -> set[str]:
    named: set[str] = set()
    for problem in problems:
        named |= _keys(problem)
    return named


def _check(name: str, english: Mapping[str, str], translations: Mapping[str, str],
           declarations: Declarations) -> CheckResult:
    problems: list[dict[str, Any]] = []
    english_problems = _run(english, english, declarations)
    problems += [{"language": "english", **problem} for problem in english_problems]
    last_resort = _named(english_problems)
    usable = {key: text for key, text in english.items() if key not in last_resort}
    dropped: set[str] = set()
    if translations:
        for _ in range(_ROUNDS):
            merged = dict(usable)
            merged.update({key: text for key, text in translations.items() if key not in dropped})
            found = [problem for problem in _run(merged, usable, declarations)
                     if not _keys(problem) or not _keys(problem) <= last_resort]
            fresh = {key for key in _named(found) if key in translations and key not in dropped}
            if not fresh:
                # What remains names no translation: English texts that only clash once a translation sits beside
                # them, which fall to their last resort like any other English problem.
                problems += [{"language": name, **problem} for problem in found]
                last_resort |= _named(found) - dropped
                break
            problems += [{"language": name, **problem} for problem in found if _keys(problem) & fresh]
            dropped |= fresh
    return CheckResult(tuple(problems), frozenset(dropped), frozenset(last_resort))


def _read(name: str, digest: str) -> CheckResult | None:
    try:
        entry = json.loads(CACHE_PATH.read_text(encoding="utf-8"))[name]
        if entry["digest"] != digest:
            return None
        return CheckResult(tuple(entry["problems"]), frozenset(entry["dropped"]), frozenset(entry["last_resort"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write(name: str, digest: str, result: CheckResult) -> None:
    try:
        try:
            data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        data[name] = {"digest": digest, "problems": list(result.problems), "dropped": sorted(result.dropped),
                      "last_resort": sorted(result.last_resort)}
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        temporary = CACHE_PATH.with_name(f"{CACHE_PATH.name}.{os.getpid()}.tmp")
        temporary.write_bytes((json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
        os.replace(temporary, CACHE_PATH)
    except (OSError, TypeError, ValueError):
        return
