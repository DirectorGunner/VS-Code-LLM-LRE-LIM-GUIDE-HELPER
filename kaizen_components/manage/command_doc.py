"""The rendered command reference, the page tree under docs/CLI/, from the leaf contract and the catalogue.

Four tiers, each a file a model opens whole: CLI_KAIZEN.md routes to <FAMILY>/CLI_<FAMILY>.md, then
<FAMILY>/<area>/CLI_<FAMILY>_<area>.md holds shared guidance and routes to one complete page per verb.
Tables come from the contract the parser enforces and every sentence from the language pack, so help
and the pages say the same thing. `render_tree` is pure. `report` compares the rendering with the files on
disk, the read behind `manage cli commands --check`. `write` is the effect behind `manage cli commands
--regenerate` and owns the selected language directory, preserving all other language trees. A hand edit
of a page is drift, never content. Every owned path is checked before generation can mutate files."""

from __future__ import annotations

import re
import stat
import unicodedata
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import quote

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.catalogue import active_language, example_text, flag_key, has_word, surface, surface_flag, word
from kaizen_components.savmi.contract import AREAS, FAMILIES, LEAVES, VERBS
from kaizen_components.savmi.help_text import field_rows, flag_help, flag_metavar
from kaizen_components.savmi.leaf_inputs import inputs_for

# The page tree: root, family folders, then area folders holding indexes and complete verb pages.
DIRECTORY = "docs/CLI"


def _deny(kind: str, language: str, path: str, **fields: Any) -> NoReturn:
    values = {"language": language, "path": path, **fields}
    raise KaizenDenied(f"DENIED_CLI_REFERENCE_{kind.upper()}", {
        **values, "message": word(f"reference.error.{kind}", **values),
        "required_action": word(f"reference.action.{kind}", **values),
    }, exit_code=2)


def _safe_component(value: str) -> bool:
    """Portable Windows filename constraints also apply when generation runs on another platform."""

    device = value.split(".", 1)[0].upper()
    reserved = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    return bool(value and value not in {".", ".."} and value[-1] not in ". "
                and not any(ord(char) < 32 or char in '<>:"/\\|?*' for char in value)
                and device not in reserved and not re.fullmatch(r"(?:COM|LPT)[1-9¹²³]", device))


def _directory(language: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", language) or not _safe_component(language):
        _deny("language", language, f"{DIRECTORY}/languages/{language}")
    return DIRECTORY if language == "english" else f"{DIRECTORY}/languages/{language}"


def reference_directory() -> str:
    """The destination belonging to the same resolved pack that supplies page text."""

    return _directory(active_language())


def _path_key(path: str) -> str:
    return unicodedata.normalize("NFC", path).casefold()


def _claim_path(seen: dict[str, tuple[str, str]], path: str, kind: str, language: str,
                *, unique: bool = False) -> None:
    previous = seen.get(_path_key(path))
    if previous is not None and (previous != (path, kind) or unique):
        _deny("collision", language, path, other_path=previous[0])
    seen[_path_key(path)] = (path, kind)


def _validate_selectors(language: str) -> None:
    for kind, names in (("family", FAMILIES), ("area", {area for areas in AREAS.values() for area in areas}),
                        ("verb", {verb for verbs in VERBS.values() for verb in verbs})):
        for name in names:
            value = surface(kind, name)
            if not _safe_component(value):
                _deny("path", language, value, reason=word("reference.reason.selector"), selector=f"{kind}.{name}")


# The reprose action flags the engine section details, in table order.
ENGINE_ARGUMENTS = ("--create_campaign", "--shards", "--mode", "--rename_campaign", "--delete_campaign",
                    "--list_campaigns", "--search_campaigns", "--limit",
                    "--campaign", "--provider", "--workers", "--background", "--controllers", "--max_files", "--dry_run",
                    "--recover_launches", "--shutdown", "--stop", "--list_templates", "--validate_templates",
                    "--explain_content", "--preview_templates", "--activate_templates", "--rel",
    "--baseline_report", "--preview_sha256", "--catalog_sha256")


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _table(columns: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    lines = ["| " + " | ".join(word(key) for key in columns) + " |", "|" + " --- |" * len(columns)]
    lines += ["| " + " | ".join(_cell(cell) for cell in row) + " |" for row in rows]
    return lines


def _engine_detail() -> list[str]:
    rows = [(f"`{surface_flag(flag)}`", word(f"doc.engine.{flag_key(flag)}.requires"),
             word(f"doc.engine.{flag_key(flag)}.purpose")) for flag in ENGINE_ARGUMENTS]
    lines = [word("doc.engine.lead"), ""]
    lines += _table(("doc.column.argument", "doc.column.requires", "doc.column.purpose"), rows) + [""]
    lines += [f"### {word('doc.engine.configuration.heading')}", "", word("doc.engine.configuration.settings"), "",
              word("doc.engine.configuration.failure"), "", word("doc.engine.configuration.resume"), ""]
    lines += [f"### {word('doc.engine.reprocessing.heading')}", "", word("doc.engine.reprocessing.preview"), "",
              word("doc.engine.reprocessing.evidence"), ""]
    return lines


def page_name(family: str | None = None, area: str | None = None, verb: str | None = None) -> str:
    """The root filename or CLI_<FAMILY>[_<area>[_<verb>]].md, using public selector names."""

    if family is None:
        return "CLI_KAIZEN.md"
    name = f"CLI_{surface('family', family).upper()}"
    if area is not None:
        name += f"_{surface('area', area)}"
    if verb is not None:
        name += f"_{surface('verb', verb)}"
    return f"{name}.md"


def page_path(family: str | None = None, area: str | None = None, verb: str | None = None) -> str:
    """The path below the selected directory: family pages in family folders; area and verb pages in area folders."""

    name = page_name(family, area, verb)
    if family is None:
        return name
    folder = surface('family', family).upper()
    if area is not None:
        folder += f"/{surface('area', area)}"
    return f"{folder}/{name}"


def _label(text: str) -> str:
    return text.replace("[", "\\[").replace("]", "\\]")


def _link(target: str) -> str:
    """A link labelled with the page's file name, to a target relative to the linking page."""

    return f"[{_label(target.rsplit('/', 1)[-1])}]({quote(target, safe='/')})"


def _paragraphs(key: str) -> list[str]:
    """A declared word as page lines followed by a blank line, or nothing when the pack has no such word."""

    return [*word(key).splitlines(), ""] if has_word(key) else []


def _root_page() -> list[str]:
    lines = [f"# {word('doc.title')}", "", word("doc.intro"), "", word("doc.page.routes"), ""]
    rows = [(f"`{surface('family', family)}`", word(f"doc.family.{family}.role"), _link(page_path(family)))
            for family in FAMILIES]
    lines += _table(("doc.column.family", "doc.column.use_for", "doc.column.open"), rows) + [""]
    for family in FAMILIES:
        lines += [f"## {_label(surface('family', family).upper())}", ""]
        lines += [f"- [{_label(surface('area', area))}]({quote(page_path(family, area), safe='/')})"
                  for area in AREAS[family]] + [""]
    return lines


def _family_page(family: str) -> list[str]:
    name = surface("family", family)
    lines = [f"# {_label(word('doc.page.family_title', family=name))}", "", word(f"family.{family}.sentence"), ""]
    rows = [(f"`{surface('area', area)}`", word(f"area.{family}.{area}.short"),
             _link(f"{surface('area', area)}/{page_name(family, area)}")) for area in AREAS[family]]
    lines += _table(("doc.column.area", "doc.column.use_for", "doc.column.open"), rows) + [""]
    # One verb link per line, so an area with many verbs never makes a line longer than the document bound.
    for area in AREAS[family]:
        folder = surface('area', area)
        lines += [f"## `{surface('area', area)}`", ""]
        lines += [f"- [`{surface('verb', verb)}`]({quote(f'{folder}/{page_name(family, area, verb)}', safe='/')})"
                  for verb in VERBS[(family, area)]] + [""]
    return lines


def _argument_rows(leaf) -> list[tuple[str, str, str]]:
    """Every flag with its line for this leaf, then every declared body field, required before optional."""

    rows = []
    for flag in leaf.flags:
        metavar = flag_metavar(leaf, flag)
        requirement = f"`{metavar}`" if metavar else word("doc.requires.flag")
        rows.append((f"`{surface_flag(flag)}`", requirement, flag_help(leaf, flag)))
    if "--input_json" in leaf.flags:
        declared = inputs_for(leaf.family, leaf.area, leaf.verb)
        rows += [(f"`{name}`", word("doc.requires.required"), text) for name, text in field_rows(declared.required, leaf)]
        rows += [(f"`{name}`", word("doc.requires.optional"), text) for name, text in field_rows(declared.optional, leaf)]
    return rows


def _purpose_key(leaf) -> str | None:
    """The key of the verb's own sentence, or None when the pack declares none for it."""

    key = f"help.leaf.{leaf.family}.{leaf.area}.{leaf.verb}.purpose"
    return key if has_word(key) else None


def verbs_without_purpose() -> int:
    return sum(1 for leaf in LEAVES.values() if _purpose_key(leaf) is None)


def _shared_guidance(family: str, area: str) -> list[str]:
    """Area-wide workflow is kept once, with explicit prerequisite links from its verb pages."""

    return _paragraphs(f"help.area.{family}.{area}") + _paragraphs(f"doc.{family}.{area}.detail")


def _verb_page(leaf) -> list[str]:
    """The complete command guide with a route to its area's shared prerequisites and sibling verbs."""

    names = {"family": surface("family", leaf.family), "area": surface("area", leaf.area),
             "verb": surface("verb", leaf.verb)}
    lines = [f"# {_label(word('doc.page.verb_title', **names))}", ""]
    route = "doc.page.prerequisites" if _shared_guidance(leaf.family, leaf.area) else "doc.page.area_route"
    lines += [word(route, page=quote(page_name(leaf.family, leaf.area), safe='/')), ""]
    purpose = _purpose_key(leaf)
    if purpose is not None:
        lines += [word(purpose), ""]
    lines += _paragraphs(f"help.leaf.{leaf.family}.{leaf.area}.{leaf.verb}")
    lines += [word("doc.page.usage", **names), ""]
    lines += _table(("doc.column.argument", "doc.column.requires", "doc.column.meaning"), _argument_rows(leaf)) + [""]
    if "--input_json" in leaf.flags:
        lines += _paragraphs(inputs_for(leaf.family, leaf.area, leaf.verb).modes)
    lines += [word("doc.page.example", example=example_text(leaf)), ""]
    if (leaf.family, leaf.area, leaf.verb) == ("manage", "engines", "reprose"):
        lines += _engine_detail()
    return lines


def _area_page(family: str, area: str) -> list[str]:
    names = {"family": surface("family", family), "area": surface("area", area)}
    lines = [f"# {_label(word('doc.page.area_title', **names))}", "", word(f"area.{family}.{area}.purpose"), ""]
    lines += [word("doc.page.verb_routes"), ""]
    rows = []
    for verb in VERBS[(family, area)]:
        purpose = _purpose_key(LEAVES[(family, area, verb)])
        rows.append((f"`{surface('verb', verb)}`", word(purpose) if purpose else "",
                     _link(page_name(family, area, verb))))
    lines += _table(("doc.column.verb", "doc.column.purpose", "doc.column.open"), rows) + [""]
    lines += _shared_guidance(family, area)
    return lines


def _page(lines: list[str]) -> str:
    return "\n".join(lines).rstrip("\n") + "\n"


def render_tree() -> dict[str, str]:
    """Every page keyed by its root-relative path: root, families, area indexes, and verb pages; LF text."""

    language = active_language()
    return _render_tree(_directory(language), language)


def _render_tree(directory: str, language: str) -> dict[str, str]:
    _validate_selectors(language)
    pages: dict[str, str] = {}
    seen: dict[str, tuple[str, str]] = {}
    if directory == DIRECTORY:
        _claim_path(seen, f"{DIRECTORY}/languages", "directory", language)

    def add(relative: str, lines: list[str]) -> None:
        path = f"{directory}/{relative}"
        parts = path.split("/")
        for end in range(1, len(parts)):
            _claim_path(seen, "/".join(parts[:end]), "directory", language)
        _claim_path(seen, path, "file", language, unique=True)
        pages[path] = _page(lines)
        if language != 'english':
            from kaizen_components.language_metadata import header
            pages[path] = header(language, 'documentation', '.md') + pages[path]

    add(page_path(), _root_page())
    for family in FAMILIES:
        add(page_path(family), _family_page(family))
        for area in AREAS[family]:
            add(page_path(family, area), _area_page(family, area))
            for verb in VERBS[(family, area)]:
                leaf = LEAVES[(family, area, verb)]
                add(page_path(family, area, verb), _verb_page(leaf))
    _check_tree(pages, directory)
    return pages


def _check_tree(pages: dict[str, str], directory: str) -> None:
    """A contract change the tree does not cover stops the render rather than leaving a page stale."""

    expected = 1 + len(FAMILIES) + sum(len(AREAS[family]) for family in FAMILIES) + len(LEAVES)
    if len(pages) != expected:
        raise LookupError(f"pages {len(pages)} do not match the root, families, areas, and verbs {expected}")
    for family in FAMILIES:
        for area in AREAS[family]:
            page = pages[f"{directory}/{page_path(family, area)}"]
            for verb in VERBS[(family, area)]:
                if _link(page_name(family, area, verb)) not in page:
                    raise LookupError(f"{page_name(family, area)} does not route to {verb}")
    for leaf in LEAVES.values():
        path = f"{directory}/{page_path(leaf.family, leaf.area, leaf.verb)}"
        absent = [surface_flag(flag) for flag in leaf.flags if f"`{surface_flag(flag)}`" not in pages[path]]
        if absent:
            raise LookupError(f"declared flags absent from {path}: {absent}")
    engine = LEAVES[("manage", "engines", "reprose")].flags
    if not set(ENGINE_ARGUMENTS) <= set(engine):
        raise LookupError(f"engine detail names flags the leaf does not declare: {sorted(set(ENGINE_ARGUMENTS) - set(engine))}")


def _is_redirect(path: Path) -> bool:
    """Reject aliases even when their destination stays inside the repository."""

    if path.is_symlink() or path.is_junction() or path.resolve() != path.absolute():
        return True
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    return bool(getattr(metadata, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or (stat.S_ISREG(metadata.st_mode) and metadata.st_nlink > 1))


def _inspect_path(path: Path, language: str, kind: str | None = None) -> None:
    if _is_redirect(path):
        _deny("path", language, str(path), reason=word("reference.reason.redirect"))
    if path.exists() and kind is not None:
        matches = path.is_dir() if kind == "directory" else path.is_file()
        if not matches:
            _deny("path", language, str(path), reason=word(f"reference.reason.{kind}"))


def _preflight(root: Path, directory: str, pages: dict[str, str], language: str) -> tuple[list[str], list[Path]]:
    """Check every future write and deletion; excluded language trees are never inspected."""

    expected: dict[str, tuple[str, str]] = {}
    for relative in pages:
        parts = relative.split("/")
        for end in range(1, len(parts)):
            _claim_path(expected, "/".join(parts[:end]), "directory", language)
        _claim_path(expected, relative, "file", language)
    _inspect_path(root, language, "directory")
    for relative, kind in expected.values():
        _inspect_path(root / relative, language, kind)
    # Check the selected root's ancestors without descending into any sibling language tree.
    target = root
    for component in directory.split("/"):
        if target.is_dir():
            for sibling in target.iterdir():
                if _path_key(sibling.name) == _path_key(component) and sibling.name != component:
                    _deny("collision", language, str(target / component), other_path=str(sibling))
        target /= component
    files: list[str] = []
    folders: list[Path] = []
    pending = [root / directory] if (root / directory).is_dir() else []
    while pending:
        folder = pending.pop()
        for item in sorted(folder.iterdir()):
            if directory == DIRECTORY and folder == root / directory and _path_key(item.name) == "languages":
                continue
            relative = item.relative_to(root).as_posix()
            _inspect_path(item, language)
            kind = "directory" if item.is_dir() else "file"
            _inspect_path(item, language, kind)
            _claim_path(expected, relative, kind, language)
            if kind == "directory":
                folders.append(item)
                pending.append(item)
            else:
                files.append(relative)
    return files, folders


def _state(root: Path, directory: str, pages: dict[str, str], language: str) -> tuple[dict[str, Any], list[Path]]:
    """The selected rendering against its preflighted files: changed, missing, and owned stray pages."""

    files, folders = _preflight(root, directory, pages, language)
    drifted: list[str] = []
    missing: list[str] = []
    for path, text in pages.items():
        file = root / path
        if not file.is_file():
            missing.append(path)
        elif file.read_bytes() != text.encode("utf-8"):
            drifted.append(path)
    stray = sorted(path for path in files if path not in pages)
    state: dict[str, Any] = {"directory": directory, "pages": len(pages),
                             "verbs_without_purpose": verbs_without_purpose(),
                             "drift": bool(drifted or missing or stray)}
    for key, paths in (("drifted", drifted), ("missing", missing), ("stray", stray)):
        if paths:
            state[key] = paths
    return state, folders


def report(root: Path) -> dict[str, Any]:
    """The rendering against the files beneath root, reading only."""

    language = active_language()
    directory = _directory(language)
    return _state(root, directory, _render_tree(directory, language), language)[0]


def write(root: Path) -> dict[str, Any]:
    """Write the selected tree, remove its owned stray files and empty folders, and report remaining drift."""

    language = active_language()
    directory = _directory(language)
    pages = _render_tree(directory, language)
    before, folders = _state(root, directory, pages, language)
    (root / directory).mkdir(parents=True, exist_ok=True)
    for path, text in pages.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(text.encode("utf-8"))
    for path in before.get("stray", []):
        (root / path).unlink()
    for folder in sorted(folders, key=lambda path: len(path.parts), reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()
    changed = len(before.get("drifted", [])) + len(before.get("missing", []))
    return {**_state(root, directory, pages, language)[0], "written": len(pages), "changed": changed,
            "removed": len(before.get("stray", []))}
