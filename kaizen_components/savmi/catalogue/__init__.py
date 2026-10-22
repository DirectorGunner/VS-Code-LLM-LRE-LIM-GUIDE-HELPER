"""The SAVMI word catalogue serves text from each feature's languages/<language>/.

A key is canonical and never translated: families, areas, verbs, flags, and payload field names are
keyed by their own English identifiers, and every sentence is keyed by a short slug of its words. The
english is the reference language and holds every key. Each language package exposes PARTS, a tuple
of key-to-text mappings. The data reader merges registered owners without importing feature code,
then overlays another language's translations while English fills the rest. The active language is the one configuration.toml declares
under cli.language_pack; it is resolved on first use, never at import, so importing the contract and
rendering help stay free of effects.

Each owner's texts load on their own, so a broken pack file costs only its own owner's texts. A problem in a pack
never refuses a command: pack_check names the keys it affects, a translation with a problem falls back to English,
and an English text with a problem falls to its last resort, the canonical name of a selector or the key itself. A
command that shows a text that fell back carries a warning naming it. Only an invalid pack name and a pack no owner
has are refused, because those are configuration errors.

Selectors and flags reach the parser as surface forms and are matched back to their canonical keys
here, which is what makes the command line itself translatable rather than only its help.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from threading import Thread, current_thread
from typing import Any, Iterable, Mapping

from kaizen_components.denials import KaizenDenied
from kaizen_components.language_pack_data import PackDataError, declaring_file, load_parts
from .owners import OWNERS
from .validation import merge_translations, normalize_token, validate_name

LANGUAGE_PACK_KEY = "cli.language_pack"
ENGLISH = "english"
_SELECTOR_KINDS = ("family", "area", "verb", "field")
_FORMAT_ERRORS = (KeyError, IndexError, ValueError, AttributeError)
# The other engines' own checks of their words, each a module and the function in it.
_ENGINE_CHECKS = (("kaizen_components.orchestration.daemon_language", "validate_catalogue"),
                  ("kaizen_components.reprose_engine.campaign.campaign_language", "validate_catalogue"))


class _Pack(dict):
    """One language's usable texts, with each key whose text fell back and the problem behind it, every problem
    found, and the owner each text came from per language."""

    def __init__(self, texts: Mapping[str, str], *, language: str, fallbacks: Mapping[str, dict[str, Any]],
                 problems: Iterable[dict[str, Any]], owners: Mapping[str, Mapping[str, str]]) -> None:
        super().__init__(texts)
        self.language = language
        self.fallbacks = dict(fallbacks)
        self.problems = tuple(problems)
        self.owners = dict(owners)


def _load_problem(language: str, owner: str, error: Exception) -> dict[str, Any]:
    if isinstance(error, PackDataError):
        return {"language": language, "reason": error.reason, "component": owner, **error.fields}
    return {"language": language, "reason": "parts", "component": owner, "issue": "missing"}


def _english() -> tuple[dict[str, str], dict[str, str], list[dict[str, Any]]]:
    """The English texts owner by owner, the owner of each, and each owner that did not load or key declared twice."""

    texts: dict[str, str] = {}
    owners: dict[str, str] = {}
    problems: list[dict[str, Any]] = []
    for owner in OWNERS:
        try:
            parts = load_parts(owner, ENGLISH)
        except (PackDataError, ModuleNotFoundError) as error:
            problems.append(_load_problem(ENGLISH, owner, error))
            continue
        for part in parts:
            for key, value in part.items():
                if key in texts:
                    problems.append({"language": ENGLISH, "reason": "duplicate_key", "key": key,
                                     "component": owner, "first_component": owners[key]})
                    continue
                texts[key] = value
                owners[key] = owner
    return texts, owners, problems


ENGLISH_PACK, _ENGLISH_OWNERS, _ENGLISH_LOAD_PROBLEMS = _english()

_ACTIVE: dict[str, Any] = {"name": None, "pack": None}
_OVERRIDE: ContextVar[tuple[str, Mapping[str, str], Thread | None] | None] = ContextVar("catalogue_language", default=None)
# Each key whose text fell back while this process answered, with the problem behind it, in the order first shown.
_WARNINGS: dict[str, dict[str, Any]] = {}


def pack_name() -> str:
    """The declared language pack, read from configuration.toml on each call."""

    from kaizen_components import configuration_settings

    return configuration_settings.text(LANGUAGE_PACK_KEY, leaf="help")


def _english_text(key: str) -> str:
    return ENGLISH_PACK.get(key, key)


def _refusal(name: object):
    def fail(reason: str, **fields: Any) -> None:
        raise KaizenDenied(
            "DENIED_LANGUAGE_PACK_INVALID",
            {"setting": LANGUAGE_PACK_KEY, "language": name if isinstance(name, str) else type(name).__name__,
             **fields, "validation_reason": reason,
             "message": _english_text("error.language_pack_invalid"),
             "reason": _english_text(f"language_pack.reason.{reason}"),
             "required_action": _english_text(f"language_pack.action.{reason}")}, exit_code=2,
        )
    return fail


def _declarations():
    """What the packs are checked against: the command grammar every command loads, and the daemon's and the
    campaign's checks named by module, so neither engine loads unless a check runs."""

    # Contract imports stay lazy so declaration assembly never resolves a configured language.
    from kaizen_components.savmi.choice_contract import catalogue_domains
    from kaizen_components.savmi.contract import AREAS, FAMILIES, LEAVES, VERBS
    from kaizen_components.savmi.input_translation import field_domains
    from .pack_check import Declarations

    finite = {**catalogue_domains(), "unanswered_order": ("unanswered_order.current", "unanswered_order.oldest")}
    fields = field_domains()
    leaves = sorted((path, leaf.flags, leaf.effect, leaf.example, leaf.remedy) for path, leaf in LEAVES.items())
    fingerprint = repr((FAMILIES, sorted(AREAS.items()), sorted(VERBS.items()), leaves, sorted(finite.items()),
                        sorted(fields.items())))
    return Declarations(FAMILIES, AREAS, VERBS, LEAVES, finite, fields, _ENGINE_CHECKS, fingerprint)


def _load(name: str) -> _Pack:
    validate_name(name, fail=_refusal(name))
    problems = list(_ENGLISH_LOAD_PROBLEMS)
    translations: dict[str, str] = {}
    translation_owners: dict[str, str] = {}
    fell: list[dict[str, Any]] = []
    if name != ENGLISH:
        components: list[tuple[str, object]] = []
        found = False
        for owner in OWNERS:
            package = f"{owner}.languages.{name}"
            try:
                parts = load_parts(owner, name)
            except ModuleNotFoundError as error:
                if error.name != package:
                    raise
                continue
            except PackDataError as error:
                found = True
                fell.append(_load_problem(name, owner, error))
                continue
            found = True
            components.append((owner, parts))
        if not found:
            raise KaizenDenied(
                "DENIED_LANGUAGE_PACK_UNKNOWN",
                {"setting": LANGUAGE_PACK_KEY, "value": name,
                 "required_action": _english_text("deny.language_pack_unknown")},
                exit_code=2,
            ) from None
        merged: list[dict[str, Any]] = []

        def record(reason: str, **fields: Any) -> None:
            merged.append({"language": name, "reason": reason, **fields})

        translations = merge_translations(components, ENGLISH_PACK, fail=record)
        for owner, parts in components:
            for part in parts if isinstance(parts, tuple) else ():
                for key in part if isinstance(part, Mapping) else ():
                    if key in translations:
                        translation_owners.setdefault(key, owner)
        problems += fell + merged
    from .pack_check import checked

    result = checked(name, ENGLISH_PACK, translations, _declarations())
    texts = {key: text for key, text in ENGLISH_PACK.items() if key not in result.last_resort}
    texts.update({key: text for key, text in translations.items() if key not in result.dropped})
    return _Pack(texts, language=name, fallbacks=_fallbacks(problems, result, fell),
                 problems=[*problems, *result.problems], owners={ENGLISH: _ENGLISH_OWNERS, name: translation_owners})


def _fallbacks(loaded: list[dict[str, Any]], result, fell: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each key whose served text a problem touches, with the first problem naming it: a key a load or merge problem
    names, such as the second of two declarations, a dropped translation, an English text at its last resort, and
    every key of an owner whose translation did not load."""

    fallen = set(result.dropped) | set(result.last_resort)
    named: dict[str, dict[str, Any]] = {}
    for problems, touched in ((loaded, None), (result.problems, fallen)):
        for problem in problems:
            for field in ("key", "other_key"):
                key = problem.get(field)
                if isinstance(key, str) and (touched is None or key in touched):
                    named.setdefault(key, problem)
    for problem in fell:
        for key, owner in _ENGLISH_OWNERS.items():
            if owner == problem["component"]:
                named.setdefault(key, problem)
    return named


def _effective_override():
    selected = _OVERRIDE.get()
    if selected is not None and (selected[2] is None or selected[2] is current_thread()):
        return selected
    return None


def _pack() -> Mapping[str, str]:
    selected = _effective_override()
    if selected is not None:
        return selected[1]
    pack = _ACTIVE["pack"]
    if pack is None:
        name = pack_name()
        pack = _load(name)
        _ACTIVE.update(name=name, pack=pack)
    return pack


@contextmanager
def using_language(name: str, *, thread_bound: bool = False):
    """Select one checked context; thread-bound requests do not affect inherited worker contexts."""

    pack = _load(name)
    token = _OVERRIDE.set((name, pack, current_thread() if thread_bound else None))
    try:
        yield
    finally:
        _OVERRIDE.reset(token)


def active_language() -> str:
    """The language identity resolved together with the cached catalogue text."""

    _pack()
    selected = _effective_override()
    return selected[0] if selected is not None else _ACTIVE["name"]


def forget() -> None:
    """Drop the resolved pack and the recorded warnings so the next word re-reads the declaration. For tests that
    switch packs."""

    _ACTIVE.update(name=None, pack=None)
    _WARNINGS.clear()


def _warn(key: str, problem: Mapping[str, Any]) -> None:
    _WARNINGS.setdefault(key, dict(problem))


def _short_flag(name: str) -> bool:
    from kaizen_components.savmi.contract import LEAVES

    return any(flag == "-" + name for leaf in LEAVES.values() for flag in leaf.flags)


def _last_resort(key: str, values: Mapping[str, Any]) -> str:
    """What a key shows when no pack has a usable text: a selector's canonical name, a flag as declared, else the key
    with its values."""

    kind, _, name = key.partition(".")
    if name and "." not in name:
        if kind in _SELECTOR_KINDS:
            return name
        if kind == "flag":
            return ("-" if _short_flag(name) else "--") + name
    if not values:
        return key
    return key + " (" + ", ".join(f"{field}={value}" for field, value in values.items()) + ")"


def word(key: str, **values: Any) -> str:
    """The active pack's text for one key, with named placeholders filled when values are given.

    A key whose text fell back, that no pack declares, or whose text cannot take the values given answers the
    English text or the key's last resort, and records a warning.
    """

    pack = _pack()
    fallbacks = getattr(pack, "fallbacks", None) or {}
    language = getattr(pack, "language", ENGLISH)
    text = pack.get(key)
    if key in fallbacks:
        _warn(key, fallbacks[key])
    if text is None:
        if key not in fallbacks:
            _warn(key, {"language": language, "reason": "missing_key", "key": key})
        return _last_resort(key, values)
    if not values:
        return text
    try:
        return text.format(**values)
    except _FORMAT_ERRORS:
        pass
    _warn(key, {"language": language, "reason": "template", "key": key, "issue": "values"})
    english = ENGLISH_PACK.get(key)
    if english is not None and english != text:
        try:
            return english.format(**values)
        except _FORMAT_ERRORS:
            pass
    return _last_resort(key, values)


def has_word(key: str) -> bool:
    return key in _pack()


def keys() -> frozenset[str]:
    return frozenset(ENGLISH_PACK)


def _owner(pack: Mapping[str, str], language: str, key: str | None) -> str | None:
    if key is None:
        return None
    owners = getattr(pack, "owners", {})
    return owners.get(language, {}).get(key) or _ENGLISH_OWNERS.get(key)


def _problem_file(pack: Mapping[str, str], problem: Mapping[str, Any]) -> str | None:
    """The pack file a problem names: its own path, the file declaring its key, or its owner's language folder."""

    if isinstance(problem.get("path"), str):
        return problem["path"]
    language = problem.get("language", ENGLISH)
    key = problem.get("key") if isinstance(problem.get("key"), str) else None
    owner = problem.get("component") if isinstance(problem.get("component"), str) else _owner(pack, language, key)
    if owner is None:
        return None
    if key is not None:
        found = declaring_file(owner, language, key)
        if found is not None:
            return found
    return "/".join(owner.split(".")) + f"/languages/{language}"


def _repair(reason: str) -> str:
    try:
        text = _pack().get(f"language_pack.action.{reason}")
    except Exception:  # noqa: BLE001 - a refused pack still names its repair in English
        text = None
    return text or _english_text(f"language_pack.action.{reason}")


def language_warnings() -> list[dict[str, Any]]:
    """Each text this process showed that fell back: its key, language, reason, pack file and repair, once each."""

    if not _WARNINGS:
        return []
    try:
        pack = _pack()
    except Exception:  # noqa: BLE001 - the warnings were recorded against a pack that resolved
        pack = {}
    return [{"key": key, "language": problem.get("language", ENGLISH), "reason": problem.get("reason", "missing_key"),
             "file": _problem_file(pack, problem), "repair": _repair(problem.get("reason", "missing_key"))}
            for key, problem in list(_WARNINGS.items())]


def language_problems() -> tuple[list[str], list[str]]:
    """The active packs' problems as the pack files that hold them, and the keys no pack file declares."""

    pack = _pack()
    files: set[str] = set()
    undeclared: set[str] = set()
    for problem in getattr(pack, "problems", ()):
        found = _problem_file(pack, problem)
        if found is not None:
            files.add(found)
        elif isinstance(problem.get("key"), str):
            undeclared.add(problem["key"])
    return sorted(files), sorted(undeclared)


def surface(kind: str, name: str) -> str:
    """The surface form of one canonical selector: kind is family, area, verb, or field."""

    return word(f"{kind}.{name}")


def canonical(kind: str, token: str, allowed: Iterable[str]) -> str | None:
    """Resolve an admitted canonical identifier or its translated spelling, or return None."""

    folded = normalize_token(token)
    for name in allowed:
        if folded in {normalize_token(surface(kind, name)), normalize_token(name)}:
            return name
    return None


def flag_key(flag: str) -> str:
    return flag.lstrip("-")


def surface_flag(flag: str) -> str:
    return word(f"flag.{flag_key(flag)}")


def canonical_flag(token: str, allowed: Iterable[str]) -> str | None:
    folded = normalize_token(token)
    for flag in allowed:
        if folded in {normalize_token(surface_flag(flag)), normalize_token(flag)}:
            return flag
    return None


def _template_words(prefix: str) -> dict[str, str]:
    """Every <prefix>.<name> surface form as a template value named <prefix>_<name>."""

    return {
        f"{prefix}_{key[len(prefix) + 1:].replace('-', '_')}": value
        for key, value in _pack().items()
        if key.startswith(prefix + ".") and key.count(".") == 1
    }


def flag_words() -> dict[str, str]:
    """Every flag's surface form as a template value: flag_<name>, hyphens written as underscores."""

    return _template_words("flag")


def fallback_word(key: str, **values: Any) -> str:
    """The active pack's text, or the English pack's when the active one cannot be resolved.

    The front end's own error envelope uses this, because a refused pack declaration must not hide
    the denial that explains it.
    """

    try:
        return word(key, **values)
    except Exception:  # noqa: BLE001 - see the docstring
        text = ENGLISH_PACK.get(key)
        if text is None:
            return _last_resort(key, values)
        try:
            return text.format(**values) if values else text
        except _FORMAT_ERRORS:
            return _last_resort(key, values)


def json_requested(argv: Iterable[str]) -> bool:
    """Whether the output flag is present, answered from the English pack when the active one fails."""

    wanted = {normalize_token(fallback_word("flag.output_json")), "--output_json"}
    return any(normalize_token(token) in wanted for token in argv)


def _selector_words(leaf) -> dict[str, str]:
    return {"family": surface("family", leaf.family), "area": surface("area", leaf.area),
            "verb": surface("verb", leaf.verb)}


def effect_text(leaf) -> str:
    return word(leaf.effect, verb=surface("verb", leaf.verb), area=surface("area", leaf.area))


def remedy_text(leaf) -> str:
    return word(leaf.remedy, **_selector_words(leaf), **flag_words())


def example_text(leaf) -> str:
    return word(leaf.example, **_selector_words(leaf), identifier=word(leaf.identifier), **flag_words())


def leaf_phrase(leaf) -> str:
    """The leaf's three selectors as a person types them."""

    return " ".join(_selector_words(leaf).values())
