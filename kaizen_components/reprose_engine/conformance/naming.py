"""Naming rules for conformance outputs.

A model always receives a reference file with its path, so the path is the file's title: folder names name subject
areas and the filename names what the file holds within its folder. These deterministic checks refuse names that
cannot say that. They return findings rather than raising, so one verification lists every naming problem:

- ``hash_name``: a name token that is a hash or an opaque identifier: eight or more hexadecimal characters mixing
  digits and letters, or eight or more digits that are not a YYYYMMDD date;
- ``counter_name``: a file named for a part (``calling-rust-part-2.md``), sibling files that differ only by a trailing
  hash, numbered copies of a name beside it counted from 2 (``using-transitions.md`` and
  ``using-transitions-2.md``), and topic names of the form "(part N)";
- ``repeated_ancestor``: a folder name repeated anywhere in its ancestor chain, adjacent or separated, compared
  case-insensitively, which also covers nested ``references`` layers, or repeated as an ancestor's singular or plural
  (``plugins/plugin``), token by token across hyphens and underscores, as the owner's skill-drafting verifier reads
  names. The same name in unrelated sibling branches is allowed;
- ``case_collision`` and ``prefix_collision``: two paths that differ only by case, and a file whose path another path
  uses as a folder;
- ``reserved_name``: a part a Windows file system reserves;
- ``kebab_case``: a folder or Markdown file name under ``references/`` that is not lowercase kebab case, where a dot
  may separate digits, as in ``release-0.1.0``. Other files keep the names their content or tools need, such as a
  Python module's;
- ``conventional_name``: a conventional name of the skill profile (``SKILL.md``, ``INDEX.md``, ``README.md`` and
  ``LICENSE``) outside its role (``entrypoint``, ``router``, ``readme`` and ``license``) or spelled another way, or an
  entrypoint under another name. A ``template`` file keeps its name;
- ``name_limit``, ``path_limit`` and ``depth_limit``: the owner's path limits, which the skill profile holds, in
  Unicode code points from the skill root, which is also the package's root: a file or folder name over 64, a path
  over 160, and more directory levels below the root than 4 in a single skill or 6 in a nested one, a skill holding
  product skills of its own. The targets are 48 a name and 100 a path, which the decompose instructions give; only a
  limit is a finding.

The kebab case form, the extension form, the conventional names and the limits are the skill profile's, and the part
counters of names and topics and the English inflections of singular and plural names the content templates'
(``common/file_names.toml``).

Any other trailing number stays, because it usually names something: ``peek-16.md`` beside ``peek.md``,
``us-east-1.md`` beside ``us-east-2.md`` and ``utf-8.md`` beside ``utf-16.md`` each say what their file holds.
Whether a name says what its file holds is a review question, so there is no filename word cap here either.
Counters are checked among files only, so version folders stay possible. Folder names are checked once each.
"""

import datetime
import posixpath
import re
from collections.abc import Iterable

from . import skill_profile, templates
from .paths import RESERVED

TOKEN = re.compile(r"[0-9a-z]+", re.IGNORECASE)
HEX_TOKEN = re.compile(r"(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{8,}", re.IGNORECASE)
DIGITS = re.compile(r"[0-9]{8,}")
LAST_TOKEN = re.compile(r"(?:^|[-_ ])([0-9a-z]+)$", re.IGNORECASE)
NUMBER_TAIL = re.compile(r"(?:^|[-_ ])([0-9]+)$")
# A folder name's tokens and the hyphens and underscores between them, compared pair by pair.
SEPARATED = re.compile(r"([-_])")


def _finding(code, path, detail):
    return {"code": code, "path": path, "detail": detail}


def kebab(name):
    """Whether a name is the skill profile's name form, lowercase kebab case where a dot may separate digits."""

    return skill_profile.pattern("paths", "name").fullmatch(name) is not None


def _spelled():
    """The skill profile's conventional names by their case-folded spelling."""

    return {name.casefold(): name for name in skill_profile.data()["paths"]["conventional"]}


def _split(name, folder):
    """A name's stem and extension; a folder name, or a dot file, is all stem."""

    if folder or "." not in name[1:]:
        return name, ""
    return posixpath.splitext(name)


def _date(token):
    """Whether eight digits are a YYYYMMDD date."""

    if len(token) != 8 or not 1900 <= int(token[:4]) <= 2100:
        return False
    try:
        datetime.date(int(token[:4]), int(token[4:6]), int(token[6:]))
    except ValueError:
        return False
    return True


def hashed(token):
    """Whether one name token is a hash or an opaque identifier rather than a word, a number or a date."""

    return bool(HEX_TOKEN.fullmatch(token)) or bool(DIGITS.fullmatch(token)) and not _date(token)


def _name(path, folder, role=None):
    """The hash, reserved-name and kebab-case findings of the last part of one path."""

    name = path.rsplit("/", 1)[-1]
    stem, extension = _split(name, folder)
    found = []
    if any(hashed(token) for token in TOKEN.findall(stem)):
        found.append(_finding("hash_name", path, f"{name} holds a hash or an opaque identifier"))
    if name.split(".")[0].upper() in RESERVED:
        found.append(_finding("reserved_name", path, f"{name} is a reserved name"))
    # A conventional name answers to its own rule.
    named = folder or (extension.casefold() == ".md" and name.casefold() not in _spelled())
    if path.startswith("references/") and named and (not kebab(stem) or (
            extension and not skill_profile.pattern("paths", "extension").fullmatch(extension))):
        found.append(_finding("kebab_case", path, f"{name} is not lowercase kebab case"))
    return found


def _conventional(path, role):
    name = path.rsplit("/", 1)[-1]
    spelled = _spelled().get(name.casefold())
    if role == "entrypoint" and name != "SKILL.md":
        return [_finding("conventional_name", path, "an entrypoint is named SKILL.md")]
    if spelled is None or role == "template":
        return []
    if role != skill_profile.data()["paths"]["conventional"][spelled]:
        return [_finding("conventional_name", path, f"{name} is reserved for its role")]
    if name != spelled:
        return [_finding("conventional_name", path, f"{name} is spelled {spelled}")]
    return []


def folders(paths):
    """Every folder the paths sit in, each once."""

    found = set()
    for path in paths:
        current = posixpath.dirname(path)
        while current:
            found.add(current)
            current = posixpath.dirname(current)
    return sorted(found)


def _plural(singular, plural):
    """Whether ``plural`` is the plural of ``singular`` by the content templates' English inflections: an irregular
    plural, or the one regular plural of a long enough singular of letters that takes a regular plural."""

    if templates.mapping("common.file_names.irregular_plurals").get(singular) == plural:
        return True
    if (len(singular) < templates.number("common.file_names.plural_stem") or not singular.isalpha()
            or not plural.isalpha() or plural in templates.word_set("common.file_names.not_plurals")
            or singular in templates.word_set("common.file_names.irregular_singulars")):
        return False
    for key, ending in templates.mapping("common.file_names.plural_endings").items():
        match = templates.pattern(key).fullmatch(singular)
        if match is not None:
            return match.group(1) + ending == plural
    return False


def _alike(left, right):
    """Whether two folder names name one thing: as many tokens and separators, each pair equal or one the other's
    singular or plural."""

    first, second = SEPARATED.split(left.casefold()), SEPARATED.split(right.casefold())
    return len(first) == len(second) and all(a == b or _plural(a, b) or _plural(b, a) for a, b in zip(first, second))


def repeated_ancestor(folder):
    parts = folder.split("/")
    leaf = parts[-1]
    if leaf.casefold() in (part.casefold() for part in parts[:-1]):
        return [_finding("repeated_ancestor", folder, f"{leaf} repeats in its ancestor chain")]
    alike = next((part for part in parts[:-1] if _alike(part, leaf)), None)
    if alike is not None:
        return [_finding("repeated_ancestor", folder, f"{leaf} repeats {alike}, its singular or plural, in its "
                         "ancestor chain")]
    return []


def collisions(paths):
    """Paths that differ only by case, and a file whose path another path uses as a folder."""

    found, seen = [], {}
    for path in sorted(paths):
        key = path.casefold()
        if key in seen:
            found.append(_finding("case_collision", path, f"collides with {seen[key]}"))
        else:
            seen[key] = path
    for path in sorted(paths):
        current = posixpath.dirname(path)
        while current:
            if current.casefold() in seen:
                found.append(_finding("prefix_collision", path, f"{seen[current.casefold()]} is a file"))
            current = posixpath.dirname(current)
    return found


def _tail(stem):
    """A stem's base, its trailing counter kind ("part", "hash", "number" or None) and the number."""

    match = templates.pattern("common.file_names.part_tail").search(stem)
    if match:
        return stem[:match.start()], "part", None
    match = LAST_TOKEN.search(stem)
    if match and hashed(match.group(1)):
        return stem[:match.start()], "hash", None
    match = NUMBER_TAIL.search(stem)
    if match:
        return stem[:match.start()], "number", int(match.group(1))
    return stem, None, None


def counters(paths):
    """Files named for a part, siblings that differ only by a trailing hash, and numbered copies counted from 2."""

    groups: dict[tuple[str, str, str], list[tuple[str, str | None, int | None]]] = {}
    for path in sorted(set(paths)):
        parent, name = posixpath.split(path)
        stem, extension = _split(name, False)
        base, kind, number = _tail(stem)
        groups.setdefault((parent.casefold(), base.casefold(), extension.casefold()), []).append((path, kind, number))
    found = []
    for members in groups.values():
        kinds = {kind for _path, kind, _number in members}
        numbers = {number for _path, kind, number in members if kind == "number" and number is not None}
        hashes = "hash" in kinds and len(members) > 1
        copies = None in kinds and 2 in numbers and min(numbers) >= 2
        for path, kind, _number in members:
            name = posixpath.basename(path)
            if kind == "part":
                found.append(_finding("counter_name", path, f"{name} is named for a part"))
            elif kind and (hashes or copies):
                others = ", ".join(other for other, _kind, _number in members if other != path)
                found.append(_finding("counter_name", path, f"{name} differs from {others} only by a counter"))
    return found


def topics(entries):
    """Topic names of the form "(part N)"."""

    return [_finding("counter_name", path, f"topic {topic!r} is counter differentiated")
            for path, topic in entries if templates.pattern("common.file_names.part_topic").search(topic)]


def limits(paths, nested=False):
    """The names, paths and depths over the owner's path limits, each folder's name once."""

    value = skill_profile.data()["paths"]
    found, depth, name_limit, path_limit = [], value["nested_depth" if nested else "depth"], value["name_limit"], value[
        "path_limit"]
    for folder in folders(paths):
        name = posixpath.basename(folder)
        if len(name) > name_limit:
            found.append(_finding("name_limit", folder, f"{name} is {len(name)} characters, over {name_limit}"))
    for path in paths:
        name = posixpath.basename(path)
        if len(name) > name_limit:
            found.append(_finding("name_limit", path, f"{name} is {len(name)} characters, over {name_limit}"))
        if len(path) > path_limit:
            found.append(_finding("path_limit", path, f"the path is {len(path)} characters, over {path_limit}"))
        if path.count("/") > depth:
            found.append(_finding("depth_limit", path, f"the path is {path.count('/')} folders deep, over {depth} in "
                                  f"{'a nested' if nested else 'a single'} skill"))
    return found


def findings(entries: Iterable[tuple[str, str]], topic_entries: Iterable[tuple[str, str]] = (), nested=False):
    """Every naming finding for (path, role) file entries and (area path, topic) entries; ``nested`` is whether the
    skill holds product skills of its own."""

    files = list(entries)
    paths = [path for path, _role in files]
    found = []
    for folder in folders(paths):
        found += _name(folder, True) + repeated_ancestor(folder)
    for path, role in files:
        found += _name(path, False, role) + _conventional(path, role)
    return found + collisions(paths) + counters(paths) + topics(topic_entries) + limits(paths, nested)
