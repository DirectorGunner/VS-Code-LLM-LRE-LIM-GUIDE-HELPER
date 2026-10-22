"""Skill profile: the owner's skill conventions, rendered into a candidate's generated files and checked on it.

The conventions are data in ``skill_profile.toml``, loaded once per process: the entrypoint's front matter and its
exact three headings, the area routers, the language selector, the topic catalogs, the template folders, the path
limits and names, and the line limit. They are this program's conventions, not Agent Skills requirements, and reprose
work on documentation that is no skill needs none of them. Every conformance module that needs one of them reads it
here, through ``data`` and the accessors below, and none holds a copy; ``SKILL.md`` is the Agent Skills format every
skill profile shares, so the modules name it as such.

For each skill root, the main root and every separate product root the proposal declares, ``generate`` renders:

- ``SKILL.md``: front matter with the skill's name (the campaign's skill, or a product root's folder name), the
  proposed description, the license, compatibility and allowed tools its source entrypoint held, and metadata with,
  at the main root of a skill with product roots, ``skill-type: "collection"`` first, as the owner's skill-drafting
  standard declares a collection, then the quoted ``last-updated`` date; then exactly ``# Context Router``, a route
  to each of the root's top areas (the root area ``references`` first when declared) and, at the main root, to each
  product root through the product selector, since the Context Router links only into ``references``, in the
  proposal's order, then the catalog route; ``# Language Translations`` with only the selector line; and
  ``# Context For Open Source`` with the footer naming the official documentation. A route is one line,
  ``- {summary} [{label}]({path}).``, its "Open when" summary and a link labelled with its target's topic, as the
  skill-drafting renderer writes routes.
- ``references/languages.md``: a level-one heading of the language topic, ``# Reference Language Selection``, the
  mark by which the owner's skill-drafting verifier tells the selector from a page about a languages property, then
  the routing rules and a row for each translated file present beside its English counterpart, or the sentence that
  only English is bundled.
- the topic catalogs (``catalog.catalogs``), each declaring its owner, the language entry last, and for each area
  holding a focused catalog its own ``languages.md``, the selector of that area's translations, which its catalog
  names last.
- each area's router at its declared path: no title, a route to each English file directly in the area, labelled with
  its filename, and to each sub-area, both in the proposal's order, then the route to the nearest selector at or above
  the area (its sibling ``languages.md`` for a router directly in ``references``).
- ``references/products.md`` at the main root of a skill with product roots: no title, a route to each product's
  ``SKILL.md``; the root catalog names it right before the language selector.
- ``.gitkeep`` in each template folder of every skill root that holds no file, as the skill-drafting renderer writes
  them; a product root keeps the template files its source holds.

``findings`` checks the staged files and the proposed values the profile rendered: each entrypoint's front matter
(only supported fields, no ``covers`` or top-level ``triggers``, the expected name, a one-line description under
1,024 characters, string metadata with a quoted ``YYYY-MM-DD`` date that the profile owns, and the collection value,
which the profile owns too, at the main root exactly when the skill has product roots), its exact body, its
official documentation URL, a source entrypoint whose front matter cannot be read and names a field the profile
carries over at the start of a line (so a license it held is never dropped unseen), and every skill root's template
folders. A front matter that is no YAML and names none of those fields loses nothing, since the profile writes the
rest of the entrypoint, so it gives no finding.
"""

import datetime
import functools
import json
import posixpath
import re
import tomllib
from pathlib import Path
from urllib.parse import quote

from . import catalog, navigation, templates
from .contracts import Failure, lf, require, text
from .markdown import front_matter_lines

PATH = Path(__file__).with_name("skill_profile.toml")
SECTIONS = {
    "paths": ("name_limit", "path_limit", "depth", "nested_depth", "name", "extension", "conventional"),
    "front_matter": ("name", "name_limit", "fields", "kept", "refused", "description_under", "date", "collection_key",
                     "collection"),
    "entrypoint": ("headings", "catalog", "footer"),
    "language": ("selector", "topic", "summary", "keywords", "rules", "columns", "available", "none"),
    "catalog": ("path", "owner"),
    "products": ("path", "topic", "summary", "keywords"),
    "templates": ("folders", "placeholder"),
    "summary": ("start", "route"),
}
# The profile values that count characters or folder levels.
COUNTS = (("paths", "name_limit"), ("paths", "path_limit"), ("paths", "depth"), ("paths", "nested_depth"),
          ("front_matter", "name_limit"))
FIELDS = re.compile(r"\{(summary|label|path)\}")
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
URL = re.compile(r"https?://[^\s()<>]+")


@functools.lru_cache(maxsize=1)
def data():
    """The profile's conventions, checked for their shape and for the values that must agree with one another."""

    try:
        value = tomllib.loads(PATH.read_text(encoding="utf-8"))
        shaped = set(value) == {"schema_version", "max_lines", *SECTIONS} and all(
            set(value[name]) == set(keys) for name, keys in SECTIONS.items())
        language, entrypoint = value["language"], value["entrypoint"]
        summary = re.compile(re.escape(value["summary"]["start"]) + r"\S.*")
        agreed = (value["schema_version"] == 1
                  and summary.fullmatch(language["summary"]) is not None
                  and summary.fullmatch(value["products"]["summary"]) is not None
                  and sorted(FIELDS.findall(value["summary"]["route"])) == ["label", "path", "summary"]
                  and len(entrypoint["headings"]) == 3 and entrypoint["footer"].count("{url}") == 1
                  and value["front_matter"]["collection_key"] != value["front_matter"]["date"]
                  and KEY.fullmatch(value["front_matter"]["collection_key"]) is not None
                  and all(type(value[section][key]) is int and value[section][key] > 0 for section, key in COUNTS))
        for section, key in (("paths", "name"), ("paths", "extension"), ("front_matter", "name")):
            re.compile(value[section][key])
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, KeyError, TypeError, AttributeError,
            re.error) as exc:
        raise Failure("profile", f"{PATH.name}: {exc}") from exc
    require(shaped and agreed, "profile", f"{PATH.name} lacks a value or holds one of the wrong form")
    return value


@functools.lru_cache(maxsize=None)
def pattern(section, key):
    """The profile's regular expression ``key`` of ``section``, compiled."""

    return re.compile(data()[section][key])


@functools.lru_cache(maxsize=1)
def _summary():
    return re.compile(re.escape(data()["summary"]["start"]) + r"\S.*")


def is_summary(value):
    """Whether a text says when to open its target: the profile's summary start and then words."""

    return _summary().fullmatch(value) is not None


def template_folders():
    """The template folders every skill root holds."""

    return tuple(data()["templates"]["folders"])


def generated():
    """The paths the profile renders at each skill root: the entrypoint, the language selector and the root catalog."""

    value = data()
    return ("SKILL.md", value["language"]["selector"], value["catalog"]["path"])


def catalog_name():
    """The file name of every topic catalog."""

    return posixpath.basename(data()["catalog"]["path"])


def selector_name():
    """The file name of every language selector."""

    return posixpath.basename(data()["language"]["selector"])


def _finding(code, path, detail):
    return {"code": code, "path": path, "detail": detail}


def _yaml(source):
    """The mapping a front matter block holds, with a repeated key refused."""

    try:
        import yaml
    except ImportError as exc:
        raise Failure("front_matter", "reading front matter needs PyYAML") from exc

    class Loader(yaml.SafeLoader):
        pass

    def mapping(loader, node):
        loader.flatten_mapping(node)
        keys = [loader.construct_object(key, deep=True) for key, _value in node.value]
        repeated = sorted({str(key) for key in keys if keys.count(key) > 1})
        require(not repeated, "front_matter", f"repeated keys: {', '.join(repeated)}")
        return loader.construct_mapping(node, deep=True)

    Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    try:
        value = yaml.load(source, Loader=Loader)
    except yaml.YAMLError as exc:
        raise Failure("front_matter", f"the front matter is no YAML: {' '.join(str(exc).split())}") from exc
    require(isinstance(value, dict), "front_matter", "the front matter is no mapping")
    return value


def _split(value):
    """An entrypoint's front matter source and the lines after it, or None and every line when it has none."""

    lines = value.split("\n")
    count = front_matter_lines(lines)
    if not count:
        return None, lines
    return "\n".join(lines[1:count - 1]), lines[count:]


def _source(inventory, root):
    """The kept fields of a root's source entrypoint front matter, and why it cannot be read, if it cannot."""

    from .inventory import source_bytes

    path = f"{root}/SKILL.md" if root else "SKILL.md"
    source = next((item for item in inventory["sources"] if item["path"] == path and item["role"] == "entrypoint"),
                  None)
    if source is None:
        return {}, None
    names, front = data()["front_matter"]["kept"], None
    try:
        front, _body = _split(text(lf(source_bytes(source))))
        held = _yaml(front) if front is not None else {}
    except Failure as exc:
        named = front is None or any(re.search(rf"(?m)^{re.escape(key)}[ \t]*:", front) for key in names)
        return {}, str(exc.detail) if named else None
    kept = {key: held[key] for key in names if key in held}
    wrong = sorted(key for key, item in kept.items() if not isinstance(item, str))
    return ({key: item for key, item in kept.items() if isinstance(item, str)},
            f"{', '.join(wrong)} must be text to carry over" if wrong else None)


def _string(value):
    """A YAML double-quoted scalar: the JSON string form, which YAML reads the same."""

    return json.dumps(value, ensure_ascii=False)


def _cell(value):
    return value.replace("|", "\\|")


def _link(label, target):
    shown = _cell(label.replace("[", "\\[").replace("]", "\\]"))
    return f"[{shown}]({quote(target, safe=navigation.SAFE_PATH)})"


def _table(columns, rows):
    return ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |",
            *("| " + " | ".join(row) + " |" for row in rows)]


def retired_metadata():
    """Metadata keys the selected content policy excludes from generated skill front matter."""

    return templates.word_set("common.skill_metadata.retired")


def _front(name, description, kept, metadata, date, collection):
    """An entrypoint's front matter lines; ``collection`` is whether it declares a skill holding product skills."""

    front = data()["front_matter"]
    shown = name if pattern("front_matter", "name").fullmatch(name) else _string(name)
    lines = ["---", f"name: {shown}", f"description: {_string(description)}"]
    lines += [f"{key}: {_string(kept[key])}" for key in front["kept"] if key in kept]
    lines.append("metadata:")
    if collection:
        lines.append(f"  {front['collection_key']}: {_string(front['collection'])}")
    lines.append(f"  {front['date']}: {_string(date)}")
    excluded = {front["date"], front["collection_key"], *retired_metadata()}
    lines += [f"  {key if KEY.fullmatch(key) else _string(key)}: {_string(value)}" for key, value in metadata.items()
              if key not in excluded]
    return lines + ["---"]


def _route(summary, label, target):
    """One route line: its "Open when" summary, then a link labelled with its target's topic."""

    shown = label.replace("[", "\\[").replace("]", "\\]")
    values = {"summary": summary, "label": shown, "path": quote(target, safe=navigation.SAFE_PATH)}
    return FIELDS.sub(lambda match: values[match.group(1)], data()["summary"]["route"])


def _body(routes, url):
    entry, language = data()["entrypoint"], data()["language"]
    first, second, third = entry["headings"]
    return ["", f"# {first}", "", *routes, entry["catalog"], "", f"# {second}", "",
            _link(language["topic"], language["selector"]), "", f"# {third}", "",
            entry["footer"].replace("{url}", url or "")]


def _router(area, files, subareas, selector):
    language = data()["language"]
    lines = [_route(summary, posixpath.basename(path), posixpath.basename(path)) for path, summary in files]
    lines += [_route(item["summary"], item["topic"], posixpath.relpath(item["router"], area)) for item in subareas]
    lines.append(_route(language["summary"], language["topic"], posixpath.relpath(selector, area)))
    return "\n".join(lines) + "\n"


def _selector(folder, area, translations, records):
    """A selector in ``area`` of the translations of the English files below it; ``folder`` is the skill root's
    ``references`` folder, where each translation's tree sits under its tag."""

    language = data()["language"]
    rows = []
    for item in translations:
        top = f"{folder}/{item['tag']}/"
        for path in sorted(record["path"] for record in records
                           if record["role"] == "markdown" and record["path"].startswith(top)):
            english = f"{folder}/{path[len(top):]}"
            if area != folder and not english.startswith(f"{area}/"):
                continue
            translated, original = posixpath.relpath(path, area), posixpath.relpath(english, area)
            rows.append([_cell(f"{item['name']} (`{item['tag']}`)"), _link(translated, translated),
                         _link(original, original)])
    lines = [f"# {language['topic']}", "", language["rules"], ""]
    lines += [*_table(language["columns"], rows), "", language["available"]] if rows else [language["none"]]
    return "\n".join(lines) + "\n"


def _roots(inventory, values):
    """Each skill root with its name, description, metadata and documentation URL."""

    return [("", inventory["skill"], values)] + [(item["path"], item["path"], item) for item in values["product_roots"]]


def generate(inventory, proposal, records):
    """Every generated file of a candidate by path, as (kind, bytes); ``records`` are the candidate's outputs."""

    profile, values = data(), proposal["profile"]
    positions = {item["path"]: index for index, item in enumerate(proposal["outputs"])}
    english = sorted((record for record in records if record["role"] == "markdown" and record["summary"] is not None),
                     key=lambda record: positions[record["path"]])
    language, products = profile["language"], profile["products"]
    out = {}
    for root, name, own in _roots(inventory, values):
        prefix = f"{root}/" if root else ""
        folder, selector = f"{prefix}references", f"{prefix}{language['selector']}"
        areas = [item for item in proposal["areas"] if item["path"] == folder or item["path"].startswith(folder + "/")]
        tops = ([item for item in areas if item["path"] == folder]
                + [item for item in areas if posixpath.dirname(item["path"]) == folder])
        routes = [_route(item["summary"], item["topic"], item["router"][len(prefix):]) for item in tops]
        extra = []
        if not root and values["product_roots"]:
            # The Context Router links only into references, so each product root is reached through the product
            # selector, a route to each product's SKILL.md, which the root catalog names too.
            routes += [_route(item["summary"], item["topic"], products["path"]) for item in values["product_roots"]]
            out[products["path"]] = ("router", "".join(
                _route(item["summary"], item["topic"],
                       posixpath.relpath(f"{item['path']}/SKILL.md", posixpath.dirname(products["path"]))) + "\n"
                for item in values["product_roots"]).encode("utf-8"))
            extra = [{key: products[key] for key in ("path", "topic", "summary", "keywords")}]
        kept, _problem = _source(inventory, root)
        lines = _front(name, own["description"], kept, own["metadata"], values["last_updated"],
                       not root and bool(values["product_roots"]))
        lines += _body(routes, own["documentation_url"])
        out[f"{prefix}SKILL.md"] = ("entrypoint", ("\n".join(lines) + "\n").encode("utf-8"))
        out[selector] = ("selector", _selector(folder, folder, values["translations"], records).encode("utf-8"))
        summaries = {record["path"]: record["summary"] for record in english if record["path"].startswith(folder + "/")}
        entry = {key: language[key] for key in ("topic", "summary", "keywords")}
        found, focused = catalog.catalogs(root, {item["path"]: item for item in areas}, summaries, entry,
                                          inventory["policy"]["max_lines"], extra)
        for path, raw in found.items():
            out[path] = ("catalog", raw)
        # A focused catalog ends with its area's own selector, and each router links the nearest selector above it.
        selectors = {folder: selector}
        for area in focused:
            selectors[area] = f"{area}/{selector_name()}"
            out[selectors[area]] = ("selector", _selector(folder, area, values["translations"], records).encode(
                "utf-8"))
        for item in areas:
            files = [(record["path"], record["summary"]) for record in english
                     if posixpath.dirname(record["path"]) == item["path"]]
            subareas = [sub for sub in areas if posixpath.dirname(sub["path"]) == item["path"]]
            nearest = item["path"]
            while nearest != folder and nearest not in selectors:
                nearest = posixpath.dirname(nearest)
            out[item["router"]] = ("router", _router(item["path"], files, subareas, selectors[nearest]).encode(
                "utf-8"))
    for root in ["", *(item["path"] for item in values["product_roots"])]:
        for folder in (f"{root}/{name}" if root else name for name in profile["templates"]["folders"]):
            if not any(record["path"].startswith(f"{folder}/") for record in records):
                out[f"{folder}/{profile['templates']['placeholder']}"] = ("placeholder", b"")
    return out


def _front_findings(path, held, name, collection):
    """The front matter rules one entrypoint breaks; ``collection`` is whether it declares a skill holding product
    skills."""

    front, found = data()["front_matter"], []
    keys = {str(key) for key in held}
    if keys & set(front["refused"]):
        found.append(f"retired fields: {', '.join(sorted(keys & set(front['refused'])))}")
    if keys - set(front["fields"]) - set(front["refused"]):
        found.append(f"unsupported fields: {', '.join(sorted(keys - set(front['fields']) - set(front['refused'])))}")
    limit = front["name_limit"]
    if held.get("name") != name or not pattern("front_matter", "name").fullmatch(name) or len(name) > limit:
        found.append(f"the name is {name!r}: lowercase letters, digits and single hyphens, at most {limit}")
    description = held.get("description")
    if not isinstance(description, str) or not description.strip() or "\n" in description or len(
            description) >= front["description_under"]:
        found.append(f"the description is one line of text under {front['description_under']} characters")
    if any(not isinstance(held[key], str) for key in front["kept"] if key in held):
        found.append(f"{', '.join(front['kept'])} are text")
    metadata = held.get("metadata")
    if isinstance(metadata, dict) and set(metadata) & retired_metadata():
        found.append("retired metadata: " + ", ".join(sorted(set(metadata) & retired_metadata())))
    if not isinstance(metadata, dict) or not all(isinstance(key, str) and isinstance(value, str)
                                                 for key, value in metadata.items() if key != front["date"]):
        found.append("metadata maps text to text")
    if not isinstance(metadata, dict) or not _date(metadata.get(front["date"])):
        found.append(f"metadata {front['date']} is a quoted YYYY-MM-DD date")
    key, value = front["collection_key"], front["collection"]
    if isinstance(metadata, dict) and (metadata.get(key) != value if collection else key in metadata):
        found.append(f"metadata {key} is {value} exactly at the main root of a skill with product roots")
    return [_finding("front_matter", path, detail) for detail in found]


def _date(value):
    if not isinstance(value, str) or not DATE.fullmatch(value):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _body_findings(path, body, url):
    """The entrypoint body rules one entrypoint breaks: the three headings alone, the selector line alone, the exact
    footer with an official documentation URL, and at least one route."""

    entry, language = data()["entrypoint"], data()["language"]
    headings = [f"# {item}" for item in entry["headings"]]
    found = []
    marks = [line for line in body if line.lstrip().startswith("#")]
    if marks != headings or not body or body[0] != "" or body[1] != headings[0]:
        found.append(_finding("entrypoint_shape", path, f"the body holds exactly {', '.join(headings)}, in order, "
                              "immediately under the front matter"))
        return found
    sections, current = {}, None
    for line in body:
        if line in headings:
            current = line
            sections[current] = []
        elif line.strip():
            sections[current].append(line)
    if sections[headings[1]] != [_link(language["topic"], language["selector"])]:
        found.append(_finding("entrypoint_shape", path, f"{headings[1]} holds only the language selector line"))
    footer = entry["footer"].split("{url}")
    lines = sections[headings[2]]
    if len(lines) != 1 or not lines[0].startswith(footer[0]) or not lines[0].endswith(footer[1]):
        found.append(_finding("entrypoint_shape", path, f"{headings[2]} holds exactly the footer"))
    if url is None or not URL.fullmatch(url):
        found.append(_finding("documentation_url", path, "the footer names the official documentation by its http "
                              "or https URL"))
    routes = [line for line in sections[headings[0]] if line.startswith("- ") and line != entry["catalog"]]
    if not routes:
        found.append(_finding("entrypoint_shape", path, f"{headings[0]} routes to at least one area or product root"))
    return found


def findings(inventory, proposal, files):
    """The profile's findings on the staged files and the values it rendered, each ``{code, path, detail}``."""

    profile, values, found = data(), proposal["profile"], []
    date, key = profile["front_matter"]["date"], profile["front_matter"]["collection_key"]
    if not _date(values["last_updated"]):
        found.append(_finding("front_matter", "SKILL.md", "last_updated is a YYYY-MM-DD date"))
    for root, name, own in _roots(inventory, values):
        path = f"{root}/SKILL.md" if root else "SKILL.md"
        if date in own["metadata"]:
            found.append(_finding("front_matter", path, f"the profile's last_updated is the metadata {date}"))
        if key in own["metadata"]:
            found.append(_finding("front_matter", path, f"the profile writes the metadata {key} of a skill with "
                                  "product roots, so a proposal gives none"))
        problem = _source(inventory, root)[1]
        if problem is not None:
            found.append(_finding("front_matter_source", path, f"the source entrypoint's front matter: {problem}"))
        raw = files.get(path)
        if raw is None:
            continue
        try:
            front, body = _split(text(raw))
            require(front is not None, "front_matter", "the entrypoint starts with front matter")
            held = _yaml(front)
        except Failure as exc:
            found.append(_finding("front_matter", path, str(exc.detail)))
            continue
        found += _front_findings(path, held, name, not root and bool(values["product_roots"]))
        found += _body_findings(path, body, own["documentation_url"])
    for root in ["", *(item["path"] for item in values["product_roots"])]:
        for folder in (f"{root}/{name}" if root else name for name in profile["templates"]["folders"]):
            if not any(path.startswith(f"{folder}/") for path in files):
                found.append(_finding("template_missing", folder, "a skill root's template folder holds a file or "
                                      "its placeholder"))
    return sorted(found, key=lambda item: (item["path"], item["code"], item["detail"]))
