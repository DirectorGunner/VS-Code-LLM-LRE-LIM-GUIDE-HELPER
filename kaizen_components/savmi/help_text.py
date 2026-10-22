"""Hierarchical SAVMI help, rendered from the leaf contract through the word catalogue. Every word a
person reads here comes from the active language pack; this module assembles layout only. Pure text
assembly: no database and no handler import, so every help path stays effect-free.

Root help lists the families with their purposes and every family area by name. Family help lists
each area with its short description and, beneath it, its verbs. Area help states the area's purpose
and lists its verbs with any declared descriptions. Leaf help states the purpose, flags, the declared payload body with its
required and optional fields, and one example.
"""

from __future__ import annotations

import os
import re
import sys
from textwrap import wrap
from typing import Callable

from .catalogue import (
    example_text,
    flag_key,
    has_word,
    surface,
    surface_flag,
    word,
)
from .contract import AREAS, DEFERRED_LEAVES, FAMILIES, LEAVES, VERBS
from .leaf_inputs import inputs_for

# Help wraps to this width so a description stays readable beside its name.
_WIDTH = 96

# A painter colors one selector name by its kind: family, area, or verb. The plain painter is the
# default everywhere, so rendered text carries no escape codes unless a terminal asked for them.
Painter = Callable[[str, str], str]
_ANSI = {"family": "\x1b[94m", "area": "\x1b[92m", "verb": "\x1b[93m"}
_RESET = "\x1b[0m"


def plain(_kind: str, text: str) -> str:
    return text


def terminal_painter() -> Painter:
    """The ANSI painter when stdout is an interactive terminal and NO_COLOR is unset, else plain."""

    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return plain
    if sys.platform == "win32":
        # Legacy conhost renders escapes only once virtual terminal processing is on; Windows
        # Terminal and the VS Code terminal already have it. Failure leaves the painter plain.
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                return plain
            if not kernel32.SetConsoleMode(handle, mode.value | 0x0004):
                return plain
        except (AttributeError, OSError):
            return plain
    return lambda kind, text: f"{_ANSI[kind]}{text}{_RESET}"


def _paint_commands(text: str, paint: Painter) -> str:
    """Color active selector phrases after wrapping, retaining every whitespace character."""

    if paint is plain:
        return text
    kinds = ("family", "area", "verb")
    paths = {tuple(surface(kind, name) for kind, name in zip(kinds, key)) for key in LEAVES}
    folded_paths = {tuple(name.casefold() for name in path) for path in paths}
    choices = ["|".join(re.escape(name) for name in sorted({path[index] for path in paths},
                                                        key=len, reverse=True)) for index in range(3)]
    space = r"(?:[ \t]+|[ \t]*\n[ \t]*)"
    groups = [f"({choice})" for choice in choices]
    phrase = re.compile(r"(?<![\w-])" + space.join(groups) + r"(?![\w-])", re.IGNORECASE)
    slots = [f"({choice}|<[^>\r\n]+>)" for choice in choices]
    command = re.compile(r"(?<![\w.])kaizen\.py" + space + slots[0]
                         + f"(?:{space}{slots[1]}(?:{space}{slots[2]})?)?" + r"(?![\w-])", re.IGNORECASE)
    spans = {}
    for pattern in (phrase, command):
        for match in pattern.finditer(text):
            if pattern is phrase and tuple(value.casefold() for value in match.groups()) not in folded_paths:
                continue
            for index, kind in enumerate(kinds, start=1):
                if match.group(index) is not None:
                    spans[match.span(index)] = kind
    for (start, end), kind in sorted(spans.items(), reverse=True):
        text = text[:start] + paint(kind, text[start:end]) + text[end:]
    return text


def _paragraph(text: str) -> list[str]:
    return wrap(text, width=_WIDTH) or [""]


def _guidance(key: str) -> list[str]:
    """Optional progressive detail: preserve example lines and wrap numbered prose separately."""

    if not has_word(key):
        return []
    lines = [""]
    for line in word(key).splitlines():
        if not line or line.startswith("    "):
            lines.append(line)
        else:
            hanging = "   " if line.partition(".")[0].isdigit() else ""
            lines += wrap(line, width=_WIDTH, subsequent_indent=hanging)
    return lines


def _leaf_purpose_key(family: str, area: str, verb: str) -> str:
    specific = f"help.leaf.{family}.{area}.{verb}.purpose"
    return specific if has_word(specific) else f"area.{family}.{area}.purpose"


def _columns(rows, indent: int = 2, gap: int = 3, *, kind: str | None = None, paint: Painter = plain) -> list[str]:
    """One wrapped `name   text` block per row, names column-aligned."""

    pad = " " * indent
    width = max((len(name) for name, _ in rows), default=0)
    lines: list[str] = []
    for name, text in rows:
        body = wrap(text, width=_WIDTH - indent - width - gap) or [""]
        label = paint(kind, name) if kind else name
        lines.append(f"{pad}{label}{' ' * (width - len(name) + gap)}{body[0]}".rstrip())
        lines += [f"{pad}{' ' * (width + gap)}{piece}" for piece in body[1:]]
    return lines


def field_rows(fields, leaf=None) -> list[tuple[str, str]]:
    from .choice_translation import describe_choices

    return [(surface("field", name), describe_choices(leaf, name, word(key)) if leaf else word(key))
            for name, key in fields]


def _input_lines(leaf) -> list[str]:
    """The declared payload body: its required and optional fields, or that no field is read."""

    if "--input_json" not in leaf.flags:
        return []
    flag = surface_flag("--input_json")
    declared = inputs_for(leaf.family, leaf.area, leaf.verb)
    if not declared.required and not declared.optional:
        return ["", word("help.input_empty", flag_input_json=flag)]
    lines = ["", word("help.input_body", flag_input_json=flag)]
    if declared.required:
        lines.append("  " + word("help.required_heading"))
        lines += _columns(field_rows(declared.required, leaf), indent=4)
    if declared.modes:
        lines += _guidance(declared.modes)
    if declared.optional:
        heading = "help.mode_fields_heading" if declared.modes else "help.optional_heading"
        lines.append("  " + word(heading))
        lines += _columns(field_rows(declared.optional, leaf), indent=4)
    return lines


def render_root(paint: Painter = plain) -> str:
    lines = [word("help.usage_root"), "", word("help.families_heading")]
    for family in FAMILIES:
        name = surface("family", family).upper()
        # Column layout measures the plain name; the color wraps it afterwards.
        block = _columns([(name, word(f"family.{family}.purpose"))], indent=2, gap=3)
        lines.append(block[0].replace(name, paint("family", name), 1))
        lines += block[1:]
    lines += ["", word("help.framework")]
    lines += ["", *word("help.hierarchy").split("\n"), "", word("help.family_areas_heading")]
    lines += [f"  {paint('family', surface('family', family).upper())} {paint('area', surface('area', area))}"
              for family in FAMILIES for area in AREAS[family]]
    return _paint_commands("\n".join(lines), paint)


def render_family(family: str, paint: Painter = plain) -> str:
    name = surface("family", family)
    lines = [word("help.usage_family", family=name), "", word("help.framework"), word("help.definitions"), "",
             *_paragraph(word(f"family.{family}.sentence")), "",
             word("help.areas_heading", family=paint("family", name.upper()))]
    for index, area in enumerate(AREAS[family]):
        area_name = surface("area", area)
        verbs = " ".join(paint("verb", surface("verb", verb)) for verb in VERBS[(family, area)])
        lines += [""] if index else []
        lines += [f"{paint('area', area_name)}: {word(f'area.{family}.{area}.short')}",
                  word("help.area_verbs", area=paint("area", area_name), verbs=verbs)]
    return _paint_commands("\n".join(lines), paint)


def _verb_row(leaf) -> tuple[str, str]:
    purpose = f"help.leaf.{leaf.family}.{leaf.area}.{leaf.verb}.purpose"
    description = word(purpose) if has_word(purpose) else ""
    return surface("verb", leaf.verb), description


def render_area(family: str, area: str, paint: Painter = plain) -> str:
    names = {"family": surface("family", family), "area": surface("area", area)}
    lines = [word("help.usage_area", **names), "", *_paragraph(word(f"area.{family}.{area}.purpose"))]
    lines += _guidance(f"help.area.{family}.{area}")
    lines += ["", word("help.verbs_heading")]
    lines += _columns([_verb_row(LEAVES[(family, area, verb)]) for verb in VERBS[(family, area)]],
                      kind="verb", paint=paint)
    lines += ["", word("help.details_verb", **names)]
    return _paint_commands("\n".join(lines), paint)


def flag_help(leaf, flag: str) -> str:
    """The flag's help for this leaf: its own line when the pack declares one, else the shared line.

    A leaf's own line is keyed by family as well where two families declare the same area and verb
    and the flag means something different on each.
    """

    from .choice_translation import describe_choices

    key = flag_key(flag)
    for specific in (f"flag.{key}.{leaf.family}.{leaf.area}.{leaf.verb}.help", f"flag.{key}.{leaf.area}.{leaf.verb}.help"):
        if has_word(specific):
            return describe_choices(leaf, flag, word(specific), flag=True)
    return describe_choices(leaf, flag, word(f"flag.{key}.help"), flag=True)


def flag_metavar(leaf, flag: str) -> str:
    """Optional leaf-specific value syntax; absence preserves the existing flag presentation."""

    key = f"flag.{flag_key(flag)}.{leaf.family}.{leaf.area}.{leaf.verb}.metavar"
    return word(key) if has_word(key) else ""


def render_leaf(family: str, area: str, verb: str, paint: Painter = plain) -> str:
    leaf = LEAVES[(family, area, verb)]
    names = {"family": surface("family", family), "area": surface("area", area), "verb": surface("verb", verb)}
    lines = [word("help.usage_leaf", **names), "", *_paragraph(word(_leaf_purpose_key(family, area, verb)))]
    if (family, area, verb) in DEFERRED_LEAVES:
        lines += _paragraph(word("help.deferred"))
    lines += _guidance(f"help.leaf.{family}.{area}.{verb}")
    lines += ["", word("help.flags_heading")]
    lines += _columns([((surface_flag(flag) + " " + flag_metavar(leaf, flag)).rstrip(), flag_help(leaf, flag))
                       for flag in leaf.flags])
    lines += _input_lines(leaf)
    lines += ["", word("help.example", example=example_text(leaf))]
    return _paint_commands("\n".join(lines), paint)


def render_all(paint: Painter = plain) -> str:
    """Every help page of the surface in order: the root, each family, its areas, their verbs."""
    def titled(page: str, *names: str) -> str:
        # Each page after the root opens with its selectors capitalized on their own line.
        return " ".join(paint(kind, name.upper()) for kind, name in zip(("family", "area", "verb"), names)) + "\n\n" + page

    pages = [render_root(paint)]
    for family in FAMILIES:
        family_name = surface("family", family)
        pages.append(titled(render_family(family, paint), family_name))
        for area in AREAS[family]:
            area_name = surface("area", area)
            pages.append(titled(render_area(family, area, paint), family_name, area_name))
            pages.extend(titled(render_leaf(family, area, verb, paint), family_name, area_name, surface("verb", verb))
                         for verb in VERBS[(family, area)])
    return "\n\n".join(pages)


def render(family: str | None, area: str | None, verb: str | None, paint: Painter = plain) -> str:
    if family is None:
        return render_root(paint)
    if area is None:
        return render_family(family, paint)
    if verb is None:
        return render_area(family, area, paint)
    return render_leaf(family, area, verb, paint)
