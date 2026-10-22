"""Topic catalogs: the JSON lists of reference files and their "Open when" summaries a skill root's reference tree
carries.

The skill profile renders every catalog from the candidate's areas and outputs, under the file name its catalog path
gives (``topics.json``) beside selectors named as its language selector is (``languages.md``). A source catalog is
never copied, only read for what its records say. A catalog starts with its content, has no title, declares its
owner and holds one record per line:

    {
      "schema_version": 1,
      "owner": ".",
      "topics": [
        {"topic": "Guides", "file": "references/guides/setup.md", "summary": "Open when ...", "keywords": []},
        {"topic": "Reference Language Selection", "file": "references/languages.md", "summary": "Open when ...", ...}
      ]
    }

A record names its file from its catalog's owner: the skill root for ``references/topics.json`` and the area for a
focused catalog. The catalog declares that owner, the skill profile's ``.`` for the main root, a product root's path
or the focused catalog's area, since the owner's skill-drafting verifier resolves each record from a declared owner
alone and otherwise tries every folder from the catalog's up to its skill root, where a focused catalog's
``languages.md`` would also name the root's selector. A file's record carries the topic of the area
holding it and no keywords. Records follow the proposal's order, a generated file the root catalog names, such as the
product selector, comes right before the language selector, and the language selector's record, with the selector's
keywords, is always last. The root catalog lists every English reference file of its skill root while that
fits the line limit. Past the limit, each top-level area gets a focused catalog, ``<area>/topics.json``, and the root
lists the files directly in ``references``, then a record naming each focused catalog with its area's topic and
summary; a focused catalog past the limit splits the same way. A focused catalog ends with its area's own selector,
``<area>/languages.md``, which the skill profile writes. Translations are reached through the selectors, not the
catalogs.
"""

import json
import posixpath

from kaizen_components.json_text import json_text
from kaizen_components.paths import shown_error
from . import skill_profile
from .contracts import Failure, require, text

SCHEMA_VERSION = 1
# The lines around the records: the braces, the schema version, the owner and the topics list.
FRAME = 6


def render(owner, records):
    """A catalog's bytes: its declared owner and its records one per line, LF, with a final newline."""

    body = ",\n".join("    " + json_text(record, separators=(", ", ": ")) for record in records)
    topics = f"[\n{body}\n  ]" if records else "[]"
    return (f'{{\n  "schema_version": {SCHEMA_VERSION},\n  "owner": {json_text(owner)},\n  "topics": {topics}\n}}\n'
            .encode("utf-8"))


def _unique(pairs):
    found = {}
    for key, value in pairs:
        require(key not in found, "catalog", f"key {key} repeats")
        found[key] = value
    return found


def _constant(value):
    raise Failure("catalog", f"{value} is no JSON number")


def parse(raw, rel):
    """The records of a catalog: a JSON object whose ``topics`` list holds objects."""

    try:
        value = json.loads(text(raw), object_pairs_hook=_unique, parse_constant=_constant)
    except ValueError as exc:
        raise Failure("catalog", f"{rel}: {shown_error(exc)}") from exc
    require(isinstance(value, dict) and isinstance(value.get("topics"), list)
            and all(isinstance(record, dict) for record in value["topics"]), "catalog",
            f"{rel}: a catalog holds a topics list of records")
    return value["topics"]


def owner(path):
    """The folder a catalog's records name their files from: the skill root ("" for the main root) for a catalog
    directly in a ``references`` folder, otherwise the catalog's own area."""

    folder = posixpath.dirname(path)
    return posixpath.dirname(folder) if posixpath.basename(folder) == "references" else folder


def declared(path):
    """The owner a catalog declares: its ``owner`` folder, or the skill profile's main root owner for the main root."""

    return owner(path) or skill_profile.data()["catalog"]["owner"]


def catalogs(root, areas, files, language, max_lines, extra=()):
    """Every catalog of one skill root's reference tree, by path, and the areas that hold a focused catalog, which
    each need their own language selector.

    ``root`` is the skill root ("" for the main root), ``areas`` maps each area path to its ``topic`` and ``summary``
    in the proposal's order, ``files`` maps each English reference file's path to its summary in the proposal's
    order, and ``language`` holds the language selector's ``topic``, ``summary`` and ``keywords``. ``extra`` lists
    generated files the root catalog names right before the selector, each with its ``path``, ``topic``, ``summary``
    and ``keywords``, such as the product selector.
    """

    prefix = f"{root}/" if root else ""
    top = f"{prefix}references"
    name, selector = skill_profile.catalog_name(), skill_profile.selector_name()
    result, focused = {}, []

    def build(folder):
        base = owner(f"{folder}/{name}")
        start = len(base) + 1 if base else 0

        def record(topic, path, summary, keywords=()):
            return {"topic": topic, "file": path[start:], "summary": summary, "keywords": list(keywords)}

        def held(path):
            area = posixpath.dirname(path)
            require(area in areas, "catalog", f"{path} sits in no declared area")
            return record(areas[area]["topic"], path, files[path])

        last = [record(item["topic"], item["path"], item["summary"], item["keywords"])
                for item in (extra if folder == top else ())]
        last.append(record(language["topic"], f"{folder}/{selector}", language["summary"], language["keywords"]))
        inside = [path for path in files if path.startswith(f"{folder}/")]
        flat = [held(path) for path in inside] + last
        if len(flat) + FRAME <= max_lines:
            result[f"{folder}/{name}"] = render(declared(f"{folder}/{name}"), flat)
            return
        children = [path for path in areas if posixpath.dirname(path) == folder]
        result[f"{folder}/{name}"] = render(
            declared(f"{folder}/{name}"),
            [held(path) for path in inside if posixpath.dirname(path) == folder]
            + [record(areas[child]["topic"], f"{child}/{name}", areas[child]["summary"]) for child in children]
            + last)
        for child in children:
            focused.append(child)
            build(child)

    build(top)
    return result, focused
